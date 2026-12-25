# -*- coding: utf-8 -*-
"""
Deterministic Offline Auditor for SeriesBible JSON files (Standard 14.x-0m / F4).

Strictly read-only on `--bibles-dir`: copies each bible JSON into an isolated
temporary directory before instantiating `SeriesBible` to verify RAM-only
auto-healing (`F3`) without ever writing to `series_memory/*_bible.json`.
Generates `raport_biblii_zatruc.md` and `bible_audit_findings.json` in `--out-dir`.
"""

from __future__ import annotations

import argparse
import datetime as _dt
import json
import re
import sys
import tempfile
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple

_REPO_ROOT = Path(__file__).resolve().parent.parent
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

import series_memory as sm  # noqa: E402


AUDIT_CLASSES: Tuple[Tuple[str, str], ...] = (
    ("P0_REL_ADDRESSEE_GENDER_CONFLICT", "P0"),
    ("P0_CHAR_DESC_GENDER_CONFLICT", "P0"),
    ("P0_WHISPER_SUSPICIOUS_GENDER", "P0"),
    ("P0_WHISPER_PROMOTED", "P0"),
    ("P1_DECL_PALATAL_APOSTROPHE", "P1"),
    ("P1_DECL_PAREN_SUFFIX", "P1"),
    ("P1_DECL_CORRUPT_MORPH", "P1"),
    ("P2_NON_CHAR_OR_NOISE_IN_CHARACTERS", "P2"),
    ("P3_UNKNOWN_GENDER_CHARACTERS", "P3"),
)

EXTENDED_AUDIT_CLASSES: Tuple[Tuple[str, str], ...] = (
    ("P1_TRUNCATED_RECURRING_SIGN", "P1"),
)

_ALL_AUDIT_CLASSES: Tuple[Tuple[str, str], ...] = AUDIT_CLASSES + EXTENDED_AUDIT_CLASSES
_CLASS_PRIORITY: Dict[str, str] = dict(_ALL_AUDIT_CLASSES)

_PALATAL_APO_RE = re.compile(r"'(?:cie|dzie|tzie)\b", re.IGNORECASE)
_PAREN_SUFFIX_RE = re.compile(r"\)[a-ząćęłńóśźż]+", re.IGNORECASE)
_CORRUPT_MORPH_RE = re.compile(
    r"(?:eej\b|ń[aeo]|ńie|ńowi|ńem|'em'em|Promienii|\b(?:wice|mar|land|bur)?(?:hrabii|grabii)\b)",
    re.IGNORECASE,
)
_ROMAJI_E_APO_RE = re.compile(r"\b([A-Za-z]+e)'(?:a|owi|em)\b")

_WHISPER_SOURCE_RE = re.compile(r"(?:zweryfikowano\s+z\s+audio\s+seiy[uū]|whisper)", re.IGNORECASE)
_WHISPER_OR_F0_SOURCE_RE = re.compile(r"(?:zweryfikowano\s+z\s+audio|audio\s+seiy[uū]|whisper|f0_audio)", re.IGNORECASE)
_NON_CHAR_DESC_RE = re.compile(
    r"(?:nie-?posta[ćc]|toponim|toponym|\bloka(?:cja|lizacja)\b|nazwa\s+(?:miejsca|krainy|miasta|organizacji)|"
    r"obiekt\s+geograficzny|pojęcie\s+geograficzne|nie\s+jest\s+postacią)",
    re.IGNORECASE,
)
_NUMBERED_EXTRA_RE = re.compile(
    r"^(?:[A-Za-zĄĆĘŁŃÓŚŹŻąćęłńóśźż\-]+(?:\s+[A-Za-zĄĆĘŁŃÓŚŹŻąćęłńóśźż\-]+){0,3})\s+(?:[A-Z]|\d+)$"
)
_EXPLICIT_NOISE_EXACT: Set[str] = {
    "sfx", "bgm", "sign", "signs", "title", "titles", "caption", "subtitle",
    "narrator", "narration", "announcer", "voice", "voiceover", "radio", "tv", "phone",
    "crowd", "chorus", "all", "everyone", "both", "group", "staff", "students", "soldiers",
    "guards", "villagers", "citizens", "audience", "passengers", "customers", "reporters",
    "alien", "monster", "creature", "beast", "dragon", "spirit", "ghost", "robot", "cat", "dog",
    "mother", "father", "mom", "dad", "brother", "sister", "boyfriend", "girlfriend",
    "wife", "husband", "son", "daughter", "parent", "parents", "grandma", "grandpa",
    "man", "woman", "boy", "girl", "kid", "child", "lady", "gentleman", "stranger", "person",
    "matka", "ojciec", "mama", "tata", "brat", "siostra", "chłopak", "dziewczyna",
    "mężczyzna", "kobieta", "dziecko", "głos", "tłum", "narrator", "lektor",
    "dworzanin", "doradca", "strażnik", "żołnierz", "rycerz", "sługa", "służąca",
    "posłaniec", "kupiec", "lekarz", "uczeń", "uczennica", "nauczyciel", "nauczycielka",
    "rekrut", "najemnik", "bandyta", "więzień", "obywatel", "mieszkaniec",
}
_JP_MALE_SUFFIX_HINTS: Tuple[str, ...] = (
    "taro", "tarou", "jiro", "jirou", "saburou", "suke", "nosuke", "hiko",
    "kichi", "maru", "yuki", "hiro", "kazu", "masa", "hide", "taka", "nobu",
    "katsu", "shige", "yoshi", "toshi", "tsugu", "mori", "nori",
)

_UNAMBIGUOUS_ROLE_MALE_HEADS: Set[str] = {
    "dworzanin", "doradca", "mężczyzna", "chłopak", "chłopiec", "ojciec", "tata",
    "brat", "syn", "dziadek", "wujek", "stryj", "kuzyn", "mąż", "narzeczony", "boyfriend",
    "father", "dad", "brother", "son", "man", "boy", "guy", "king", "prince", "emperor",
    "duke", "knight", "wizard", "lord", "gentleman", "król", "książę", "królewicz",
    "cesarz", "hrabia", "wicehrabia", "margrabia", "burgrabia", "baron", "markiz",
    "szlachcic", "bohater", "wojownik", "rycerz", "kapłan", "czarodziej", "czarnoksiężnik",
    "kapitan", "generał", "dowódca", "komendant", "strażnik", "żołnierz", "trener",
    "uczeń", "student", "nauczyciel", "dyrektor", "prezes", "lokaj", "kamerdyner",
    "służący", "posłaniec", "herold", "apostoł", "protagonista", "antagonista",
}
_UNAMBIGUOUS_ROLE_FEMALE_HEADS: Set[str] = {
    "kobieta", "dziewczyna", "dziewczynka", "matka", "mama", "siostra", "córka",
    "babcia", "ciocia", "ciotka", "kuzynka", "żona", "małżonka", "narzeczona", "girlfriend",
    "mother", "mom", "sister", "daughter", "woman", "girl", "lady", "queen", "princess",
    "empress", "duchess", "witch", "sorceress", "heroine", "waitress", "maid",
    "królowa", "księżniczka", "księżna", "cesarzowa", "hrabina", "wicehrabina",
    "baronowa", "margrabina", "markiza", "szlachcianka", "damą", "dama", "dwórka",
    "bohaterka", "wojowniczka", "kapłanka", "czarownica", "czarodziejka", "wiedźma",
    "mistrzyni", "władczyni", "bogini", "służąca", "służka", "pokojówka", "uczennica",
    "studentka", "nauczycielka", "dyrektorka", "apostołka", "protagonistka", "antagonistka",
    "panienka", "panna", "niewiasta", "wdowa",
}


def _extract_rel_tag_gender(desc_val: str) -> Optional[str]:
    if re.search(r"\[MĘŻCZYZNA\s+\(Adresat[^\]]*\]", desc_val, re.IGNORECASE):
        return "MALE"
    if re.search(r"\[KOBIETA\s+\(Adresat[^\]]*\]", desc_val, re.IGNORECASE):
        return "FEMALE"
    return None


def _extract_head_clause_gender(desc: str) -> Optional[str]:
    """
    Infers unambiguous gender from the opening/head clause of a character description
    (before subordinate commas/parentheses/genitive relations about other people).
    """
    if not desc or not isinstance(desc, str):
        return None
    # Boilerplate protagonist slot 'Główny bohater (kobieta...)' explicitly marks FEMALE
    if re.match(r"^\s*główny\s+bohater\s*\(\s*(?:kobieta|dziewczyna)\b", desc, re.IGNORECASE):
        return "FEMALE"
    # Strip bracketed system tags and parenthetical notes
    cleaned = re.sub(r"\[[^\]]*\]", " ", desc)
    cleaned = re.sub(r"\([^)]*\)", " ", cleaned)
    # Ignore auto-extracted placeholders
    if "wyodrębniono z relacji serii" in cleaned.lower():
        return None

    # Take opening head phrase before punctuation / conjunction introducing another person
    head_clause = re.split(r"[,;:.!?/]|(?:\b(?:któr[ay]|wobec|wobec|dla|od|z|ze|i|oraz)\b)", cleaned, maxsplit=1, flags=re.IGNORECASE)[0]
    head_tokens = [t.lower() for t in re.findall(r"[A-Za-zĄĆĘŁŃÓŚŹŻąćęłńóśźż]+", head_clause)]
    if not head_tokens:
        return None

    # Inspect up to first 4 nominative/head tokens (skip genitive objects after 'of' or already-seen head)
    fem_hits = 0
    male_hits = 0
    for idx, tok in enumerate(head_tokens[:4]):
        if tok in ("of", "to", "from"):
            break
        if tok in _UNAMBIGUOUS_ROLE_FEMALE_HEADS:
            fem_hits += 1
        elif tok in _UNAMBIGUOUS_ROLE_MALE_HEADS:
            male_hits += 1
        elif idx == 0 and tok in ("młoda", "starsza", "główna", "tajemnicza", "piękna", "cicha", "wesoła", "dumna"):
            fem_hits += 1
        elif idx == 0 and tok in ("młody", "starszy", "główny", "tajemniczy", "wysoki", "cichy", "wesoły", "dumny"):
            male_hits += 1

    if fem_hits > 0 and male_hits == 0:
        return "FEMALE"
    if male_hits > 0 and fem_hits == 0:
        return "MALE"
    return None


def _extract_name_role_gender(name: str) -> Optional[str]:
    """Returns unambiguous gender if the character key itself is a gendered role noun."""
    clean = sm.extract_clean_speaker_name(name).strip()
    if not clean:
        return None
    toks = [t.lower() for t in re.findall(r"[A-Za-zĄĆĘŁŃÓŚŹŻąćęłńóśźż]+", clean)]
    if not toks:
        return None
    # Check exact single-word role or opening titular/role word (e.g. 'Dworzanin A', 'Doradca 1')
    head = toks[0]
    if head in _UNAMBIGUOUS_ROLE_FEMALE_HEADS and head not in sm._NEUTRAL_EPICENE_ROLE_EXCLUSIONS:
        return "FEMALE"
    if head in _UNAMBIGUOUS_ROLE_MALE_HEADS and head not in sm._NEUTRAL_EPICENE_ROLE_EXCLUSIONS:
        return "MALE"
    return None


def _is_non_char_or_noise_key(name: str, rec: Any) -> Tuple[bool, str]:
    """Checks whether a `characters` entry is a toponym, chrematonym, or technical/extra noise."""
    if isinstance(rec, dict):
        ent_cat = str(rec.get("entity_category") or "").upper()
        if ent_cat in ("TOPONYM", "CHREMATONYM"):
            return True, f"entity_category={ent_cat}"
        desc = str(rec.get("description") or "")
        if _NON_CHAR_DESC_RE.search(desc):
            return True, "non_char_description_marker"
    elif isinstance(rec, str) and _NON_CHAR_DESC_RE.search(rec):
        return True, "non_char_description_marker"

    clean = sm.extract_clean_speaker_name(name).strip()
    low = clean.lower()
    if not clean or sm.is_sign_entity(name):
        return True, "sign_or_empty_entity"
    if not sm.is_valid_anthroponymic_phonotactics(clean):
        return True, "invalid_anthroponymic_phonotactics"
    if low in _EXPLICIT_NOISE_EXACT:
        return True, f"generic_or_technical_label('{clean}')"
    if sm.is_generic_actor_or_category(clean):
        return True, "generic_actor_or_category"
    if _NUMBERED_EXTRA_RE.match(clean):
        # Single-letter or numbered extra label such as 'Recruit A', 'Guard 1'
        prefix_toks = [t.lower() for t in re.findall(r"[A-Za-zĄĆĘŁŃÓŚŹŻąćęłńóśźż]+", clean[:-1])]
        if any(t in _EXPLICIT_NOISE_EXACT or sm.is_generic_actor_or_category(t) for t in prefix_toks):
            return True, f"numbered_or_lettered_extra('{clean}')"
    return False, ""


def _check_whisper_suspicious(name: str, rec: Dict[str, Any]) -> Optional[str]:
    """Flags suspicious Whisper-audio gender assignments on generic/noise or counter-gendered names."""
    desc = str(rec.get("description") or "")
    source = str(rec.get("source") or "")
    notes = str(rec.get("notes") or "")
    combined = f"{desc} {source} {notes}"
    if not _WHISPER_SOURCE_RE.search(combined):
        return None

    g = str(rec.get("gender") or "").upper()
    is_noise, noise_reason = _is_non_char_or_noise_key(name, rec)
    if is_noise:
        return f"whisper_on_noise_or_generic({noise_reason}, gender={g})"

    role_g = _extract_name_role_gender(name)
    if role_g and g in ("MALE", "FEMALE") and role_g != g:
        return f"whisper_vs_role_noun(name_role={role_g}, whisper={g})"

    clean = sm.extract_clean_speaker_name(name).strip()
    toks = [t.lower() for t in re.findall(r"[A-Za-zĄĆĘŁŃÓŚŹŻąćęłńóśźż]+", clean)]
    if not toks:
        return None
    first_tok = toks[0]

    if g == "FEMALE":
        if sm.has_japanese_male_name_suffix(clean) or any(sm.has_japanese_male_name_suffix(t) for t in toks):
            return f"whisper_FEMALE_vs_jp_male_suffix('{clean}')"
        if first_tok in sm.CANONICAL_MALE_NAMES:
            return f"whisper_FEMALE_vs_canonical_male_name('{first_tok}')"
        if any(len(t) >= 5 and t.endswith(_JP_MALE_SUFFIX_HINTS) for t in toks):
            return f"whisper_FEMALE_vs_jp_male_stem('{clean}')"
    elif g == "MALE":
        if (
            first_tok in sm.POLISH_FEMALE_NAMES
            or first_tok in sm.UNIVERSAL_FEMALE_NAMES_ON_A
            or first_tok in sm.INVARIABLE_JAPANESE_FEMALE_NAMES
            or sm.is_inherently_female_name(first_tok)
        ):
            return f"whisper_MALE_vs_known_female_name('{first_tok}')"
    elif g in ("", "UNKNOWN", "AMBIGUOUS"):
        return f"whisper_unresolved_gender(gender={g or 'EMPTY'})"

    return None


def _is_audio_whisper_or_f0_record(rec: Any) -> bool:
    """Returns True if record originates from Whisper or F0 audio heuristics."""
    if not isinstance(rec, dict):
        return bool(_WHISPER_OR_F0_SOURCE_RE.search(str(rec or "")))
    g_src = str(rec.get("gender_source") or "").strip().lower()
    src = str(rec.get("source") or "").strip().lower()
    if g_src in ("whisper_audio", "f0_audio", "whisper") or src in ("whisper_audio", "f0_audio", "whisper"):
        return True
    combined = f"{rec.get('description', '')} {src} {rec.get('notes', '')}"
    return bool(_WHISPER_OR_F0_SOURCE_RE.search(combined))


def _check_whisper_p0_promoted(rec: Dict[str, Any]) -> Optional[str]:
    """Standard 16.0b: Flags ANY audio/Whisper/f0_audio character entry marked as P0 or has_verified_gender=True."""
    if not _is_audio_whisper_or_f0_record(rec):
        return None
    prio = str(rec.get("priority") or "").strip().upper()
    has_ver = bool(rec.get("has_verified_gender", False))
    if prio == "P0" or has_ver:
        return (
            f"audio_source_promoted_p0(priority={prio or 'NONE'}, "
            f"has_verified_gender={has_ver}, confidence={rec.get('confidence')}, "
            f"gender={rec.get('gender') or 'EMPTY'})"
        )
    return None


def _check_declension_morph_corrupt(
    decl_k: str,
    decl_cases: Dict[str, Any],
    resolved_gender: str,
) -> Optional[str]:
    """Checks P1_DECL_CORRUPT_MORPH (hrabii/grabii, eej, ńa/ńe, 'em'em, JP mora-e apostrophe, female non-a)."""
    for ck in ("D", "C", "B", "N", "Ms", "W"):
        val = str(decl_cases.get(ck, "") or "")
        if not val:
            continue
        m_morph = _CORRUPT_MORPH_RE.search(val)
        if m_morph:
            return f"{ck}='{val}' (pattern='{m_morph.group(0)}')"
        for m_apo in _ROMAJI_E_APO_RE.finditer(val):
            stem_e = m_apo.group(1)
            if sm.is_japanese_cv_mora_e_name(stem_e):
                return f"{ck}='{val}' (jp_mora_e_apostrophe='{m_apo.group(0)}')"

    g_up = str(resolved_gender or decl_cases.get("gender") or "").upper()
    if (
        g_up == "FEMALE"
        and len(decl_k.split()) == 1
        and not decl_k.endswith(("a", "A"))
        and decl_k.lower() not in sm.KNOWN_HEAD_NOUN_DECLENSIONS
    ):
        for ck in ("D", "C", "B", "N", "Ms"):
            if ck in decl_cases and str(decl_cases.get(ck, "")) != decl_k:
                return f"invariable_female_declined({ck}='{decl_cases.get(ck)}' != '{decl_k}')"
    return None


def _load_bible_readonly_in_ram(bible_path: Path, raw_data: Dict[str, Any]) -> sm.SeriesBible:
    """Loads a bible via SeriesBible in an isolated temp copy (100% offline, 0 B writes to source)."""
    title = str(raw_data.get("anime_title") or bible_path.stem.removesuffix("_bible") or "AuditSeries")
    prev_circuit: Optional[bool] = None
    ext_resolver = None
    try:
        import metadata as _md  # local lazy import to force strict offline mode
        ext_resolver = getattr(_md, "ExternalGenderResolver", None)
        if ext_resolver is not None:
            prev_circuit = getattr(ext_resolver, "_CIRCUIT_OPEN", False)
            ext_resolver._CIRCUIT_OPEN = True
    except Exception:
        ext_resolver = None

    try:
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp_dir_p = Path(tmpdir)
            tmp_file = tmp_dir_p / bible_path.name
            tmp_file.write_bytes(bible_path.read_bytes())
            # Point SeriesBible explicitly at the temporary copy (0 writes to source dir)
            bible = sm.SeriesBible.__new__(sm.SeriesBible)
            bible.anime_title = title
            bible.storage_dir = tmp_dir_p
            bible.file_path = tmp_file
            bible.db_path = ":memory:"
            bible._lock = sm.threading.RLock()
            bible._actor_aliases_index = {}
            bible.data = {
                "anime_title": title,
                "episodes_processed": [],
                "characters": {},
                "relations": {},
                "relationships": {},
                "glossary": {},
                "declensions": {},
                "plot_anchors": {},
                "entity_categories": {},
                "speaker_personas": {},
                "fansub_canon": {},
            }
            bible.load()
            return bible
    finally:
        if ext_resolver is not None and prev_circuit is not None:
            ext_resolver._CIRCUIT_OPEN = prev_circuit


def _lookup_ram_decl(ram_decls: Dict[str, Any], raw_key: str) -> Optional[Dict[str, Any]]:
    if raw_key in ram_decls and isinstance(ram_decls[raw_key], dict):
        return ram_decls[raw_key]
    clean_k = sm.extract_clean_speaker_name(raw_key).strip()
    if clean_k in ram_decls and isinstance(ram_decls[clean_k], dict):
        return ram_decls[clean_k]
    norm_k, _ = sm.normalize_actor_tag(raw_key)
    norm_k = norm_k.strip()
    if norm_k in ram_decls and isinstance(ram_decls[norm_k], dict):
        return ram_decls[norm_k]
    return None


def _lookup_ram_char(ram_chars: Dict[str, Any], raw_key: str) -> Optional[Dict[str, Any]]:
    if raw_key in ram_chars and isinstance(ram_chars[raw_key], dict):
        return ram_chars[raw_key]
    clean_k = sm.extract_clean_speaker_name(raw_key).strip()
    if clean_k in ram_chars and isinstance(ram_chars[clean_k], dict):
        return ram_chars[clean_k]
    norm_k, _ = sm.normalize_actor_tag(raw_key)
    norm_k = norm_k.strip()
    if norm_k in ram_chars and isinstance(ram_chars[norm_k], dict):
        return ram_chars[norm_k]
    return None


def audit_single_bible(bible_path: Path) -> Dict[str, Any]:
    """Audits one `*_bible.json` file (strictly read-only) across all 8 audit classes."""
    raw_bytes = bible_path.read_bytes()
    raw_data = json.loads(raw_bytes.decode("utf-8"))
    ram_bible = _load_bible_readonly_in_ram(bible_path, raw_data)

    ram_chars = ram_bible.data.get("characters", {}) if isinstance(ram_bible.data.get("characters"), dict) else {}
    ram_rels = ram_bible.data.get("relations", {}) if isinstance(ram_bible.data.get("relations"), dict) else {}
    ram_decls = ram_bible.data.get("declensions", {}) if isinstance(ram_bible.data.get("declensions"), dict) else {}

    raw_chars = raw_data.get("characters", {}) if isinstance(raw_data.get("characters"), dict) else {}
    raw_decls = raw_data.get("declensions", {}) if isinstance(raw_data.get("declensions"), dict) else {}

    # Merge unique relations from 'relations' and 'relationships'
    raw_rels: Dict[str, Any] = {}
    for container_name in ("relations", "relationships"):
        cont = raw_data.get(container_name)
        if isinstance(cont, dict):
            for rk, rv in cont.items():
                if rk not in raw_rels:
                    raw_rels[rk] = rv

    # Helper lookup of character gender in raw JSON
    raw_char_gender_low: Dict[str, str] = {}
    for ck, cv in raw_chars.items():
        if "->" in ck or not isinstance(cv, dict):
            continue
        cg = str(cv.get("gender") or "").upper()
        if cg in ("MALE", "FEMALE"):
            raw_char_gender_low[ck.strip().lower()] = cg
            clean_ck = sm.extract_clean_speaker_name(ck).strip().lower()
            if clean_ck:
                raw_char_gender_low.setdefault(clean_ck, cg)

    findings: List[Dict[str, Any]] = []

    def _add_finding(
        code: str,
        section: str,
        key: str,
        detail: str,
        auto_healed: bool,
        ram_state: str = "",
    ) -> None:
        findings.append({
            "bible": bible_path.name,
            "priority": _CLASS_PRIORITY[code],
            "code": code,
            "section": section,
            "key": key,
            "detail": detail,
            "auto_healed_in_ram": bool(auto_healed),
            "ram_state": ram_state,
        })

    # 1. P0_REL_ADDRESSEE_GENDER_CONFLICT
    for rk, rv in raw_rels.items():
        desc_val = rv.get("description", "") if isinstance(rv, dict) else str(rv or "")
        tag_g = _extract_rel_tag_gender(desc_val)
        if not tag_g:
            continue
        inferred_g = sm.infer_relation_addressee_gender_from_description(desc_val)
        target_char = rk.split("->")[-1].strip() if "->" in rk else ""
        ch_g = raw_char_gender_low.get(target_char.lower()) or raw_char_gender_low.get(
            sm.extract_clean_speaker_name(target_char).strip().lower()
        )

        conflict_reasons: List[str] = []
        expected_g: Optional[str] = None
        if inferred_g and inferred_g != tag_g:
            conflict_reasons.append(f"tag={tag_g} vs zwrot/role={inferred_g}")
            expected_g = inferred_g
        if ch_g and ch_g != tag_g:
            conflict_reasons.append(f"tag={tag_g} vs characters[{target_char}]={ch_g}")
            if expected_g is None:
                expected_g = ch_g

        if conflict_reasons:
            ram_rv = ram_rels.get(rk)
            ram_desc = ram_rv.get("description", "") if isinstance(ram_rv, dict) else str(ram_rv or "")
            ram_tag_g = _extract_rel_tag_gender(ram_desc) if ram_desc else None
            healed = (ram_rv is None) or (expected_g is not None and ram_tag_g == expected_g)
            _add_finding(
                "P0_REL_ADDRESSEE_GENDER_CONFLICT",
                "relations",
                rk,
                "; ".join(conflict_reasons) + f" | raw='{desc_val[:140]}'",
                auto_healed=healed,
                ram_state=f"ram_tag={ram_tag_g}" if ram_rv is not None else "removed_in_ram",
            )

    # 2, 3, 7, 8: Inspect characters
    for ck, cv in raw_chars.items():
        if "->" in ck:
            continue
        rec = cv if isinstance(cv, dict) else {"description": str(cv or ""), "gender": "UNKNOWN"}
        g = str(rec.get("gender") or "").upper()
        desc = str(rec.get("description") or "")
        ram_rec = _lookup_ram_char(ram_chars, ck)
        ram_g = str(ram_rec.get("gender") or "").upper() if isinstance(ram_rec, dict) else None

        # 2. P0_CHAR_DESC_GENDER_CONFLICT
        if g in ("MALE", "FEMALE"):
            name_role_g = _extract_name_role_gender(ck)
            desc_head_g = _extract_head_clause_gender(desc)
            char_conflicts: List[str] = []
            expected_char_g: Optional[str] = None
            if name_role_g and name_role_g != g:
                char_conflicts.append(f"name_role={name_role_g} vs gender={g}")
                expected_char_g = name_role_g
            if desc_head_g and desc_head_g != g:
                char_conflicts.append(f"desc_head={desc_head_g} vs gender={g}")
                if expected_char_g is None:
                    expected_char_g = desc_head_g
            if char_conflicts:
                healed = (ram_rec is None) or (expected_char_g is not None and ram_g == expected_char_g)
                _add_finding(
                    "P0_CHAR_DESC_GENDER_CONFLICT",
                    "characters",
                    ck,
                    "; ".join(char_conflicts) + f" | desc='{desc[:120]}'",
                    auto_healed=healed,
                    ram_state=f"ram_gender={ram_g}" if ram_rec is not None else "removed_in_ram",
                )

        # 3. P0_WHISPER_SUSPICIOUS_GENDER
        whisper_reason = _check_whisper_suspicious(ck, rec)
        if whisper_reason:
            healed = (ram_rec is None) or (ram_g in ("MALE", "FEMALE") and ram_g != g)
            _add_finding(
                "P0_WHISPER_SUSPICIOUS_GENDER",
                "characters",
                ck,
                f"{whisper_reason} | desc='{desc[:120]}'",
                auto_healed=healed,
                ram_state=f"ram_gender={ram_g}" if ram_rec is not None else "removed_in_ram",
            )

        # 3b. P0_WHISPER_PROMOTED (Standard 16.0b: ANY Whisper/F0 entry promoted to P0 or has_verified_gender=True)
        whisper_p0_reason = _check_whisper_p0_promoted(rec)
        if whisper_p0_reason:
            ram_is_healed = (ram_rec is None) or (
                str(ram_rec.get("priority") or "").strip().upper() != "P0"
                and not bool(ram_rec.get("has_verified_gender", False))
            )
            ram_p0_st = (
                f"ram_prio={ram_rec.get('priority')}, ram_ver={ram_rec.get('has_verified_gender')}, ram_conf={ram_rec.get('confidence')}"
                if isinstance(ram_rec, dict)
                else "removed_in_ram"
            )
            _add_finding(
                "P0_WHISPER_PROMOTED",
                "characters",
                ck,
                f"{whisper_p0_reason} | desc='{desc[:120]}'",
                auto_healed=ram_is_healed,
                ram_state=ram_p0_st,
            )

        # 7. P2_NON_CHAR_OR_NOISE_IN_CHARACTERS
        is_noise, noise_reason = _is_non_char_or_noise_key(ck, rec)
        if is_noise:
            healed = ram_rec is None
            _add_finding(
                "P2_NON_CHAR_OR_NOISE_IN_CHARACTERS",
                "characters",
                ck,
                f"{noise_reason} | gender={g or 'EMPTY'} | desc='{desc[:100]}'",
                auto_healed=healed,
                ram_state="removed_in_ram" if ram_rec is None else f"present_in_ram(gender={ram_g})",
            )

        # 8. P3_UNKNOWN_GENDER_CHARACTERS
        if g in ("", "UNKNOWN", "AMBIGUOUS", "NONE"):
            healed = (ram_rec is None) or (ram_g in ("MALE", "FEMALE"))
            _add_finding(
                "P3_UNKNOWN_GENDER_CHARACTERS",
                "characters",
                ck,
                f"gender={g or 'EMPTY'} | desc='{desc[:100]}'",
                auto_healed=healed,
                ram_state=f"ram_gender={ram_g}" if ram_rec is not None else "removed_in_ram",
            )

    # 4, 5, 6: Inspect declensions
    for dk, dv in raw_decls.items():
        if not isinstance(dv, dict):
            continue
        ram_d = _lookup_ram_decl(ram_decls, dk)
        ch_g = raw_char_gender_low.get(dk.strip().lower()) or raw_char_gender_low.get(
            sm.extract_clean_speaker_name(dk).strip().lower()
        ) or str(dv.get("gender") or "UNKNOWN").upper()

        # 4. P1_DECL_PALATAL_APOSTROPHE
        pal_hits = [
            f"{ck}='{dv.get(ck)}'"
            for ck in ("D", "C", "B", "N", "Ms", "W")
            if _PALATAL_APO_RE.search(str(dv.get(ck, "") or ""))
        ]
        if pal_hits:
            if ram_d is None:
                healed = True
                ram_st = "removed_in_ram"
            else:
                ram_still_bad = any(
                    _PALATAL_APO_RE.search(str(ram_d.get(ck, "") or ""))
                    for ck in ("D", "C", "B", "N", "Ms", "W")
                )
                healed = not ram_still_bad
                ram_st = f"Ms='{ram_d.get('Ms', '')}'"
            _add_finding(
                "P1_DECL_PALATAL_APOSTROPHE",
                "declensions",
                dk,
                ", ".join(pal_hits),
                auto_healed=healed,
                ram_state=ram_st,
            )

        # 5. P1_DECL_PAREN_SUFFIX
        paren_hits = [
            f"{ck}='{dv.get(ck)}'"
            for ck in ("M", "D", "C", "B", "N", "Ms", "W")
            if _PAREN_SUFFIX_RE.search(str(dv.get(ck, "") or ""))
        ]
        if paren_hits:
            if ram_d is None:
                healed = True
                ram_st = "removed_in_ram"
            else:
                ram_still_bad = any(
                    _PAREN_SUFFIX_RE.search(str(ram_d.get(ck, "") or ""))
                    for ck in ("M", "D", "C", "B", "N", "Ms", "W")
                )
                healed = not ram_still_bad
                ram_st = f"D='{ram_d.get('D', '')}'"
            _add_finding(
                "P1_DECL_PAREN_SUFFIX",
                "declensions",
                dk,
                ", ".join(paren_hits),
                auto_healed=healed,
                ram_state=ram_st,
            )

        # 6. P1_DECL_CORRUPT_MORPH
        morph_hit = _check_declension_morph_corrupt(dk, dv, ch_g)
        if morph_hit:
            if ram_d is None:
                healed = True
                ram_st = "removed_in_ram"
            else:
                ram_key_eff = dk if dk in ram_decls else sm.extract_clean_speaker_name(dk).strip()
                ram_ch = _lookup_ram_char(ram_chars, dk)
                ram_eff_g = str(
                    (ram_ch.get("gender") if isinstance(ram_ch, dict) else None)
                    or ram_d.get("gender")
                    or ch_g
                ).upper()
                ram_still_bad = _check_declension_morph_corrupt(ram_key_eff, ram_d, ram_eff_g) is not None
                healed = not ram_still_bad
                ram_st = f"D='{ram_d.get('D', '')}', Ms='{ram_d.get('Ms', '')}'"
            _add_finding(
                "P1_DECL_CORRUPT_MORPH",
                "declensions",
                dk,
                morph_hit,
                auto_healed=healed,
                ram_state=ram_st,
            )

    # 9. P1_TRUNCATED_RECURRING_SIGN (Standard 16.0e: truncated cached signs in recurring_signs)
    raw_recurring_signs = raw_data.get("recurring_signs")
    if isinstance(raw_recurring_signs, dict):
        for rs_key, rs_val in raw_recurring_signs.items():
            if not isinstance(rs_key, str) or not isinstance(rs_val, str):
                continue
            if sm.SeriesBible._is_truncated_recurring_sign(rs_key, rs_val):
                is_caps_rs = rs_key.endswith("|CAPS")
                en_base_rs = re.sub(r"\|CAPS$", "", rs_key)
                en_al_rs = len(re.findall(r"[A-Za-z0-9ĄĆĘŁŃÓŚŹŻąćęłńóśźż]", re.sub(r"\{[^}]*\}", "", en_base_rs)))
                pl_al_rs = len(re.findall(r"[A-Za-z0-9ĄĆĘŁŃÓŚŹŻąćęłńóśźż]", re.sub(r"\{[^}]*\}", "", rs_val)))
                ram_blocked = ram_bible.get_recurring_sign(en_base_rs, is_all_caps=is_caps_rs) is None
                _add_finding(
                    "P1_TRUNCATED_RECURRING_SIGN",
                    "recurring_signs",
                    rs_key,
                    f"en_alnum={en_al_rs}, pl_alnum={pl_al_rs} | pl='{rs_val[:100]}'",
                    auto_healed=ram_blocked,
                    ram_state="blocked_in_ram" if ram_blocked else "served_in_ram",
                )

    prio_counts = Counter(f["priority"] for f in findings)
    healed_count = sum(1 for f in findings if f["auto_healed_in_ram"])
    return {
        "bible": bible_path.name,
        "anime_title": str(raw_data.get("anime_title") or ""),
        "characters_count": sum(1 for k in raw_chars if "->" not in k),
        "relations_count": len(raw_rels),
        "declensions_count": len(raw_decls),
        "counts": {
            "P0": prio_counts.get("P0", 0),
            "P1": prio_counts.get("P1", 0),
            "P2": prio_counts.get("P2", 0),
            "P3": prio_counts.get("P3", 0),
            "total": len(findings),
            "auto_healed_in_ram": healed_count,
            "not_healed_in_ram": len(findings) - healed_count,
        },
        "findings": findings,
    }


def render_markdown_report(result: Dict[str, Any]) -> str:
    """Renders human-readable Polish Markdown audit report (`raport_biblii_zatruc.md`)."""
    s = result["summary"]
    lines: List[str] = [
        "# Raport Audytu Biblii Serii (`series_memory/*_bible.json` — Standard 14.x-0m F4)",
        "",
        f"- **Data generacji (UTC):** `{result['generated_at_utc']}`",
        f"- **Katalog źródłowy (read-only):** `{result['bibles_dir']}`",
        f"- **Przeskanowane biblie:** `{s['bibles_scanned']}` (z wykryciami: `{s['bibles_with_findings']}`, czyste: `{s['bibles_clean']}`)",
        f"- **Łącznie wykryć:** `{s['total_findings']}` (`P0={s['P0']}`, `P1={s['P1']}`, `P2={s['P2']}`, `P3={s['P3']}`)",
        f"- **Auto-leczone przez F3 w RAM:** **`{s['auto_healed_in_ram']}` TAK** / **`{s['not_healed_in_ram']}` NIE** (koszt API: `0,00 PLN`, zapis na dysk biblii: `0 B`)",
        "",
        "## 1. Podsumowanie według 8 klas audytu",
        "",
        "| Klasa audytu | Priorytet | Trafienia | Dotknięte biblie | Auto-leczone F3 w RAM (TAK / NIE) |",
        "|---|:---:|---:|---:|:---:|",
    ]
    for code, prio in _ALL_AUDIT_CLASSES:
        cs = result["class_summary"].get(code)
        if cs is None:
            continue
        lines.append(
            f"| `{code}` | **{prio}** | {cs['count']} | {cs['bibles']} | {cs['healed']} / {cs['not_healed']} |"
        )

    lines.extend([
        "",
        "## 2. Tabela zbiorcza wszystkich przeskanowanych biblii",
        "",
        "| Biblia | Postacie | Relacje | Deklinacje | P0 | P1 | P2 | P3 | Łącznie | Auto-leczone F3 w RAM (TAK/NIE) |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|:---:|",
    ])
    for b in result["per_bible"]:
        c = b["counts"]
        if c["total"] == 0:
            heal_lbl = "CZYSTA"
        elif c["not_healed_in_ram"] == 0:
            heal_lbl = f"TAK ({c['auto_healed_in_ram']}/{c['total']})"
        elif c["auto_healed_in_ram"] == 0:
            heal_lbl = f"NIE (0/{c['total']})"
        else:
            heal_lbl = f"CZĘŚCIOWO ({c['auto_healed_in_ram']} TAK / {c['not_healed_in_ram']} NIE)"
        lines.append(
            f"| `{b['bible']}` | {b['characters_count']} | {b['relations_count']} | {b['declensions_count']} "
            f"| {c['P0']} | {c['P1']} | {c['P2']} | {c['P3']} | {c['total']} | {heal_lbl} |"
        )

    lines.extend([
        "",
        "## 3. Pełna lista konkretnych wpisów (według priorytetu)",
        "",
    ])
    for prio in ("P0", "P1", "P2", "P3"):
        p_findings = [f for f in result["findings"] if f["priority"] == prio]
        lines.append(f"### Priorytet `{prio}` (`{len(p_findings)}` wykryć)")
        lines.append("")
        if not p_findings:
            lines.append("*(brak wykryć)*")
            lines.append("")
            continue
        lines.append("| Biblia | Klasa | Sekcja | Klucz | Auto-leczone F3 w RAM | Szczegóły i stan RAM |")
        lines.append("|---|---|---|---|:---:|---|")
        for f in p_findings:
            heal_str = "**TAK**" if f["auto_healed_in_ram"] else "**NIE**"
            detail_esc = f["detail"].replace("|", "\\|").replace("\n", " ")
            ram_esc = f["ram_state"].replace("|", "\\|").replace("\n", " ")
            key_esc = f["key"].replace("|", "\\|").replace("\n", " ")
            info = f"{detail_esc} `[RAM: {ram_esc}]`" if ram_esc else detail_esc
            lines.append(
                f"| `{f['bible']}` | `{f['code']}` | `{f['section']}` | `{key_esc}` | {heal_str} | {info} |"
            )
        lines.append("")

    return "\n".join(lines).rstrip() + "\n"


def run_bible_audit(bibles_dir: Path, out_dir: Path) -> Dict[str, Any]:
    """Scans all `*_bible.json` in `bibles_dir` (read-only) and writes JSON + MD reports to `out_dir`."""
    bible_files = sorted(bibles_dir.glob("*_bible.json"))
    per_bible: List[Dict[str, Any]] = []
    all_findings: List[Dict[str, Any]] = []

    for bp in bible_files:
        res_b = audit_single_bible(bp)
        per_bible.append({k: v for k, v in res_b.items() if k != "findings"})
        all_findings.extend(res_b["findings"])

    prio_tot = Counter(f["priority"] for f in all_findings)
    healed_tot = sum(1 for f in all_findings if f["auto_healed_in_ram"])
    bibles_with = sum(1 for b in per_bible if b["counts"]["total"] > 0)

    class_summary: Dict[str, Dict[str, int]] = {}
    for code, _ in _ALL_AUDIT_CLASSES:
        cf = [f for f in all_findings if f["code"] == code]
        healed_c = sum(1 for f in cf if f["auto_healed_in_ram"])
        class_summary[code] = {
            "count": len(cf),
            "bibles": len({f["bible"] for f in cf}),
            "healed": healed_c,
            "not_healed": len(cf) - healed_c,
        }

    result: Dict[str, Any] = {
        "schema_version": "14.x-0m-f4-v1",
        "generated_at_utc": _dt.datetime.now(_dt.timezone.utc).isoformat(),
        "bibles_dir": str(bibles_dir),
        "summary": {
            "bibles_scanned": len(bible_files),
            "bibles_with_findings": bibles_with,
            "bibles_clean": len(bible_files) - bibles_with,
            "total_findings": len(all_findings),
            "P0": prio_tot.get("P0", 0),
            "P1": prio_tot.get("P1", 0),
            "P2": prio_tot.get("P2", 0),
            "P3": prio_tot.get("P3", 0),
            "auto_healed_in_ram": healed_tot,
            "not_healed_in_ram": len(all_findings) - healed_tot,
        },
        "class_summary": class_summary,
        "per_bible": per_bible,
        "findings": all_findings,
    }

    out_dir.mkdir(parents=True, exist_ok=True)
    json_path = out_dir / "bible_audit_findings.json"
    md_path = out_dir / "raport_biblii_zatruc.md"
    json_path.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    md_path.write_text(render_markdown_report(result), encoding="utf-8")
    return result


def plan_whisper_p0_fixes(bibles_dir: Path, apply: bool = False) -> Dict[str, Any]:
    """
    Standard 16.0b: Inspects all `*_bible.json` in `bibles_dir` and plans remediation for:
    1. Technical/noise labels carrying a gender/P0 tag (e.g. SFX, Alien, Sound, Sign, title) -> UNKNOWN / P2 / has_verified_gender=False.
    2. Audio/Whisper/f0_audio records falsely promoted to P0 or has_verified_gender=True -> P1 / has_verified_gender=False / confidence <= 0.80.

    Strictly read-only unless `apply=True`, in which case modified bibles are persisted atomically via `sm._write_json_atomic`.
    """
    bible_files = sorted(bibles_dir.glob("*_bible.json"))
    actions: List[Dict[str, Any]] = []
    affected_bibles: Set[str] = set()
    files_written = 0
    degraded_cnt = 0
    cleared_cnt = 0

    tech_labels = getattr(sm, "_EXPLICIT_TECHNICAL_NOISE_LABELS", frozenset())

    for bp in bible_files:
        raw_data = json.loads(bp.read_text(encoding="utf-8"))
        raw_chars = raw_data.get("characters", {})
        if not isinstance(raw_chars, dict):
            continue
        file_dirty = False

        for ck, cv in list(raw_chars.items()):
            if "->" in str(ck) or not isinstance(cv, dict):
                continue
            clean_ck = sm.extract_clean_speaker_name(str(ck)).strip()
            low_ck = clean_ck.lower()
            cur_g = str(cv.get("gender") or "").strip().upper()
            cur_prio = str(cv.get("priority") or "").strip().upper()
            cur_ver = bool(cv.get("has_verified_gender", False))
            try:
                cur_conf = float(cv.get("confidence") if cv.get("confidence") is not None else 0.0)
            except (TypeError, ValueError):
                cur_conf = 0.0
            is_audio_rec = _is_audio_whisper_or_f0_record(cv)

            is_tech_noise = (
                low_ck in tech_labels
                or str(ck).strip().lower() in tech_labels
                or sm.is_technical_non_person_label(str(ck))
            )

            if is_tech_noise and (cur_g in ("MALE", "FEMALE") or cur_ver or cur_prio == "P0"):
                before_str = f"gender={cur_g or 'EMPTY'}, prio={cur_prio or 'NONE'}, ver={cur_ver}, conf={cur_conf:.2f}"
                after_str = "gender=UNKNOWN, prio=P2, ver=False, conf=0.50"
                actions.append({
                    "bible": bp.name,
                    "key": str(ck),
                    "action": "CLEAR_TECHNICAL_NOISE_GENDER",
                    "whisper_origin": is_audio_rec,
                    "before": before_str,
                    "after": after_str,
                    "description": str(cv.get("description") or "")[:120],
                })
                affected_bibles.add(bp.name)
                cleared_cnt += 1
                if apply:
                    cv["gender"] = "UNKNOWN"
                    cv["grammatical_gender"] = "UNKNOWN"
                    cv["priority"] = "P2"
                    cv["has_verified_gender"] = False
                    cv["confidence"] = 0.50
                    file_dirty = True
                continue

            if is_audio_rec and (cur_prio == "P0" or cur_ver or cur_conf > 0.80):
                combined_src = f"{cv.get('gender_source', '')} {cv.get('source', '')} {cv.get('description', '')}".lower()
                new_src = "f0_audio" if "f0_audio" in combined_src else "whisper_audio"
                new_conf = min(cur_conf if cur_conf > 0.0 else 0.80, 0.80)
                before_str = f"gender={cur_g or 'EMPTY'}, prio={cur_prio or 'NONE'}, ver={cur_ver}, conf={cur_conf:.2f}"
                after_str = f"gender={cur_g or 'EMPTY'}, prio=P1, ver=False, conf={new_conf:.2f}, src={new_src}"
                actions.append({
                    "bible": bp.name,
                    "key": str(ck),
                    "action": "DEGRADE_WHISPER_P0_TO_P1",
                    "whisper_origin": True,
                    "before": before_str,
                    "after": after_str,
                    "description": str(cv.get("description") or "")[:120],
                })
                affected_bibles.add(bp.name)
                degraded_cnt += 1
                if apply:
                    cv["priority"] = "P1"
                    cv["has_verified_gender"] = False
                    cv["confidence"] = new_conf
                    cv["gender_source"] = new_src
                    file_dirty = True

        if apply and file_dirty:
            sm._write_json_atomic(bp, raw_data)
            files_written += 1

    return {
        "bibles_dir": str(bibles_dir),
        "mode": "apply" if apply else "dry-run",
        "bibles_scanned": len(bible_files),
        "bibles_affected": len(affected_bibles),
        "files_written": files_written,
        "total_actions": len(actions),
        "degraded_whisper_p0": degraded_cnt,
        "cleared_technical_noise": cleared_cnt,
        "actions": actions,
    }


def render_whisper_p0_fix_table(plan: Dict[str, Any]) -> str:
    """Renders Markdown table of planned or applied Whisper-P0 / technical-noise fixes."""
    lines: List[str] = [
        f"[WHISPER-P0 REMEDIATION | mode={plan['mode']}] "
        f"bibles_scanned={plan['bibles_scanned']} | affected={plan['bibles_affected']} | "
        f"total_actions={plan['total_actions']} "
        f"(degrade_p0_to_p1={plan['degraded_whisper_p0']}, clear_tech_noise={plan['cleared_technical_noise']}) | "
        f"files_written={plan['files_written']}",
        "",
    ]
    if not plan["actions"]:
        lines.append("*(brak rekordów wymagających degradacji lub czyszczenia)*")
        return "\n".join(lines)

    lines.append("| Biblia | Klucz | Akcja | Stan przed | Stan po |")
    lines.append("|---|---|---|---|---|")
    for act in plan["actions"]:
        b_esc = act["bible"].replace("|", "\\|")
        k_esc = act["key"].replace("|", "\\|")
        lines.append(
            f"| `{b_esc}` | `{k_esc}` | `{act['action']}` | `{act['before']}` | `{act['after']}` |"
        )
    return "\n".join(lines)


def plan_truncated_sign_fixes(bibles_dir: Path, apply: bool = False) -> Dict[str, Any]:
    """
    Standard 16.0e: Inspects `recurring_signs` in all `*_bible.json` under `bibles_dir`
    and plans removal of truncated sign cache entries (`SeriesBible._is_truncated_recurring_sign`).

    Strictly read-only unless `apply=True`, in which case modified bibles are persisted
    atomically via `sm._write_json_atomic` (dropping empty `recurring_signs` dicts).
    """
    bible_files = sorted(bibles_dir.glob("*_bible.json"))
    actions: List[Dict[str, Any]] = []
    affected_bibles: Set[str] = set()
    files_written = 0

    for bp in bible_files:
        raw_data = json.loads(bp.read_text(encoding="utf-8"))
        rs_map = raw_data.get("recurring_signs")
        if not isinstance(rs_map, dict) or not rs_map:
            continue
        file_dirty = False

        for rs_key, rs_val in list(rs_map.items()):
            if not isinstance(rs_key, str) or not isinstance(rs_val, str):
                continue
            if sm.SeriesBible._is_truncated_recurring_sign(rs_key, rs_val):
                en_base = re.sub(r"\|CAPS$", "", rs_key)
                en_alnum = len(re.findall(r"[A-Za-z0-9ĄĆĘŁŃÓŚŹŻąćęłńóśźż]", re.sub(r"\{[^}]*\}", "", en_base)))
                pl_alnum = len(re.findall(r"[A-Za-z0-9ĄĆĘŁŃÓŚŹŻąćęłńóśźż]", re.sub(r"\{[^}]*\}", "", rs_val)))
                actions.append({
                    "bible": bp.name,
                    "key": rs_key,
                    "pl_val": rs_val,
                    "en_alnum": en_alnum,
                    "pl_alnum": pl_alnum,
                    "ratio": round(pl_alnum / max(1, en_alnum), 3),
                    "action": "REMOVE_TRUNCATED_RECURRING_SIGN",
                })
                affected_bibles.add(bp.name)
                if apply:
                    del rs_map[rs_key]
                    file_dirty = True

        if apply and file_dirty:
            if not rs_map:
                raw_data.pop("recurring_signs", None)
            sm._write_json_atomic(bp, raw_data)
            files_written += 1

    return {
        "bibles_dir": str(bibles_dir),
        "mode": "apply" if apply else "dry-run",
        "bibles_scanned": len(bible_files),
        "bibles_affected": len(affected_bibles),
        "files_written": files_written,
        "total_actions": len(actions),
        "removed_truncated_signs": len(actions),
        "actions": actions,
    }


def render_truncated_sign_fix_table(plan: Dict[str, Any]) -> str:
    """Renders Markdown table of planned or applied truncated `recurring_signs` removals."""
    lines: List[str] = [
        f"[TRUNCATED-SIGNS REMEDIATION | mode={plan['mode']}] "
        f"bibles_scanned={plan['bibles_scanned']} | affected={plan['bibles_affected']} | "
        f"total_actions={plan['total_actions']} | files_written={plan['files_written']}",
        "",
    ]
    if not plan["actions"]:
        lines.append("*(brak uciętych wpisów w recurring_signs)*")
        return "\n".join(lines)

    lines.append("| Biblia | Klucz EN (`recurring_signs`) | Ucięty przekład PL | EN / PL alnum | Akcja |")
    lines.append("|---|---|---|---:|---|")
    for act in plan["actions"]:
        b_esc = act["bible"].replace("|", "\\|")
        k_esc = act["key"].replace("|", "\\|").replace("\n", " ")
        p_esc = act["pl_val"].replace("|", "\\|").replace("\n", " ")
        ratio_pct = int(round(act["ratio"] * 100))
        lines.append(
            f"| `{b_esc}` | `{k_esc}` | `{p_esc}` | `{act['en_alnum']} -> {act['pl_alnum']} ({ratio_pct}%)` | `{act['action']}` |"
        )
    return "\n".join(lines)


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="Read-only deterministic auditor & optional remediation planner for SeriesBible JSON files."
    )
    parser.add_argument(
        "--bibles-dir",
        type=Path,
        default=Path("series_memory"),
        help="Directory containing *_bible.json files (read-only by default).",
    )
    parser.add_argument(
        "--out-dir",
        type=Path,
        default=Path(r"E:\corpus_analysis"),
        help="Output directory for raport_biblii_zatruc.md and bible_audit_findings.json.",
    )
    parser.add_argument(
        "--fix-whisper-p0",
        action="store_true",
        help="Plan remediation of false Whisper/audio P0 promotions and technical-noise genders (dry-run by default).",
    )
    parser.add_argument(
        "--fix-truncated-signs",
        action="store_true",
        help="Plan removal of truncated on-screen sign entries in recurring_signs (dry-run by default).",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Force read-only preview without modifying any JSON files on disk.",
    )
    parser.add_argument(
        "--apply",
        action="store_true",
        help="Persist planned remediation changes atomically on disk (ignored when --dry-run is set).",
    )
    args = parser.parse_args(argv)
    if args.fix_whisper_p0 or args.fix_truncated_signs:
        do_apply = bool(args.apply and not args.dry_run)
        if args.fix_whisper_p0:
            plan = plan_whisper_p0_fixes(args.bibles_dir, apply=do_apply)
            print(render_whisper_p0_fix_table(plan))
        if args.fix_truncated_signs:
            plan_rs = plan_truncated_sign_fixes(args.bibles_dir, apply=do_apply)
            print(render_truncated_sign_fix_table(plan_rs))
        return 0

    res = run_bible_audit(args.bibles_dir, args.out_dir)
    s = res["summary"]
    print(
        f"[BIBLE AUDIT COMPLETE] bibles={s['bibles_scanned']} "
        f"(with_findings={s['bibles_with_findings']}, clean={s['bibles_clean']}) | "
        f"total={s['total_findings']} (P0={s['P0']}, P1={s['P1']}, P2={s['P2']}, P3={s['P3']}) | "
        f"auto_healed_in_ram={s['auto_healed_in_ram']} TAK / {s['not_healed_in_ram']} NIE"
    )
    print(f"  json:   {args.out_dir / 'bible_audit_findings.json'}")
    print(f"  report: {args.out_dir / 'raport_biblii_zatruc.md'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

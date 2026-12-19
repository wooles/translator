# -*- coding: utf-8 -*-
"""
Standard 15.1 deterministic offline corpus verifier (DOM-1..DOM-7, 0.00 PLN, read-only).

Scans BOTH:
  - Corpus A: Artefakty/Tlumaczenia (all complete events.jsonl + .ass + .en.ass triples)
  - Corpus B: E:/corpus_analysis/corpus_index.jsonl + extracted/ (all PL & EN-PL aligned episodes)

Writes:
  - <out-dir>/standard_15_1_corpus_verification.json
  - <out-dir>/standard_15_1_corpus_verification.md
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path
import re
import sys
import threading
import time
from typing import Any, Dict, List, Optional, Tuple
import warnings

try:
    from pysubs2.exceptions import SubtitleAttributeWarning  # type: ignore
    warnings.filterwarnings("ignore", category=SubtitleAttributeWarning)
except Exception:
    pass

_THIS_DIR = Path(__file__).resolve().parent
_REPO_ROOT = _THIS_DIR.parent
for _p in (str(_REPO_ROOT), str(_THIS_DIR)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import avt_formatter
import avt_linter
import corpus_audit_code as cac
import corpus_index as cidx
import corpus_litmus_audit as cla
import metadata as md
import profiler as prof
import scene_discourse as sd
import series_memory as sm
import translator as tr
import verifier as ver
import verify_historical_corpus as vhc
from whisper_disambiguator import WhisperDisambiguator

if sys.stdout and hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
if sys.stderr and hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8")

# Strictly offline (0.00 PLN)
md.ExternalGenderResolver._CIRCUIT_OPEN = True

_ASS_TAG_RE = re.compile(r"\{[^}]*\}")
_HYBRID_ALLCAPS_RE = re.compile(r"\b[A-ZĄĆĘŁŃÓŚŹŻ]{2,}[a-ząćęłńóśźż]+\b")
_ORPHAN_PIPE_RE = re.compile(r"\\N\s*\|\s*|\s*\|\s*\\N")
_NON_VOWELS = frozenset("bcdfghjklmnpqrstvwxzćłńśźż")
_EA_VOWEL_TAILS = ("ia", "ua", "ao", "ou", "iu", "ei", "ai", "ui", "ue", "i", "u", "o", "e", "a")
_COMMON_EUR_GIVEN = frozenset({
    "jan", "ben", "dan", "don", "jon", "ken", "ron", "sam", "tom", "ren", "zen", "jin", "shin",
    "ryan", "sean", "finn", "glen", "stan", "leon", "ivan", "alan", "joe", "leo", "luka", "luca",
    "noah", "theo", "nico", "otto", "hugo", "enzo", "kyle", "jake", "mike", "luke", "rain", "rein",
})
_STRONG_DIALECT_JP = (
    "ほんま", "あかん", "ばってん", "めんそーれ", "なんくるないさ",
    "でごわす", "おいでやす", "じゃけん", "たいぎい", "なまら",
    "しばれる", "したっけ", "だっちゃ", "どうじゃ", "のじゃ",
)
_SAFE_Z_PHRASES = (
    "z szacunkiem", "z czasem", "z rzeką", "z salonu", "z zamku", "z sali",
    "z szansą", "z życiem", "z szefem",
)
_SAFE_W_PHRASES = ("w Warszawie", "w WWE", "w F1", "w filmie", "w walce", "w formie")
_VOC_W_CHECK_RE = re.compile(
    r"(?:^|(?<=[\s(\[„\"«—–\-])|(?<=\\N))([Ww])[ \t]+([A-Za-zĄĆĘŁŃÓŚŹŻąćęłńóśźż]{3,})(?![A-Za-zĄĆĘŁŃÓŚŹŻąćęłńóśźż0-9])"
)
_VOC_Z_CHECK_RE = re.compile(
    r"(?:^|(?<=[\s(\[„\"«—–\-])|(?<=\\N))([Zz])[ \t]+([A-Za-zĄĆĘŁŃÓŚŹŻąćęłńóśźż]{3,})(?![A-Za-zĄĆĘŁŃÓŚŹŻąćęłńóśźż0-9])"
)
_QUOTE_OR_TAG_RE = re.compile(r"(\{[^}]*\}|„[^”\n]*”|\"[^\"\n]*\"|«[^»\n]*»)")
_CLEAN_FORMAL_PL_RE = re.compile(
    r"\b(?:proszę\s+pan[ia]|czy\s+pan(?:i)?(?!\s+[A-ZĄĆĘŁŃÓŚŹŻ])|jak\s+pan(?:i)?(?!\s+[A-ZĄĆĘŁŃÓŚŹŻ])|co\s+pan(?:i)?(?!\s+[A-ZĄĆĘŁŃÓŚŹŻ])|"
    r"wasz(?:a|ą|ej)\s+(?:wysokość|wysokości|miłość|miłości|królewska\s+mość|cesarska\s+mość))\b",
    re.IGNORECASE,
)


def _strip_tags_and_quotes(txt: str) -> str:
    return "".join(
        "" if (p and p[0] in ("{", "„", "\"", "«")) else p
        for p in _QUOTE_OR_TAG_RE.split(str(txt or ""))
    )


def _strip_tags_and_quotes_barrier(txt: str) -> str:
    """Replaces ASS tags and quoted spans with a barrier sentinel so adjacency checks never fuse across them."""
    return "".join(
        "\x01" if (p and p[0] in ("{", "„", "\"", "«")) else p
        for p in _QUOTE_OR_TAG_RE.split(str(txt or ""))
    )


def _is_voc_w_error_token(tok: str) -> bool:
    if tok.isupper():
        return False
    tl = tok.lower()
    if tl in {"śnie", "krwi", "łzach", "mgle", "mnie"}:
        return True
    if tl.startswith("wh") and (len(tl) < 3 or tl[2] not in _NON_VOWELS):
        return False
    return len(tl) >= 3 and tl[0] in ("w", "f") and tl[1] in _NON_VOWELS


def _is_voc_z_error_token(tok: str) -> bool:
    if tok.isupper():
        return False
    tl = tok.lower()
    if tl in {"sobą", "mną", "względu", "względem", "łzami", "dna"} or tl.startswith(("wszystki", "wzruszeni")):
        return True
    if tl.startswith("sci"):
        return False
    if tl.startswith("sch") and tok[0].isupper():
        return False
    for dg in ("sz", "rz"):
        if tl.startswith(dg):
            return len(tl) >= 4 and tl[2] in _NON_VOWELS
    if tl.startswith(("cz", "sh", "zh")):
        return False
    return len(tl) >= 3 and tl[0] in ("s", "z", "ż", "ś", "ź") and tl[1] in _NON_VOWELS


def _is_ea_surname_given(name: str) -> bool:
    parts = str(name or "").strip().split()
    if len(parts) != 2:
        return False
    w1, w2 = parts[0], parts[1]
    if not (w1.isalpha() and w2.isalpha()) or len(w1) > 5 or len(w2) < 2:
        return False
    w1l = w1.lower()
    if w1l in sm.KNOWN_HEAD_NOUNS or w1l in sm.KNOWN_HEAD_NOUN_DECLENSIONS or w1l in _COMMON_EUR_GIVEN:
        return False
    if w1l in {"pan", "pani", "lord", "lady", "sir", "dr", "doc", "mr", "mrs", "ms", "king", "queen", "young", "old", "little", "big", "black", "white", "red", "blue", "dark", "third", "first", "second", "big", "great", "grand", "teitoku"}:
        return False
    if sm.is_polish_adjective(w1) or sm.is_polish_adjective(w2):
        return False
    vg = len(re.findall(r"[aeiouy]+", w1l))
    if any(w1l.endswith(t) for t in _EA_VOWEL_TAILS) and not (len(w1l) >= 3 and w1l.endswith(("ta", "to", "ro", "ko", "no"))):
        return True
    if w1l.endswith(("n", "ng")) and vg == 1 and len(w1l) <= 5:
        return True
    return False


def _load_episode_events(ev_path: Path) -> Dict[str, Any]:
    data: Dict[str, Any] = {
        "profile": {},
        "profile_brief": "",
        "bible_chars": {},
        "bible_decl": {},
        "bible_rels": {},
        "line_evolutions": [],
        "scene_boundaries": [],
    }
    with ev_path.open("r", encoding="utf-8", errors="replace") as f:
        for ln in f:
            if not ln.strip():
                continue
            try:
                obj = json.loads(ln)
            except Exception:
                continue
            st = obj.get("stage")
            pl = obj.get("payload") or {}
            if st == "profile_prepass":
                if isinstance(pl.get("profile"), dict):
                    data["profile"] = pl["profile"]
                data["profile_brief"] = str(pl.get("profile_brief") or "")
            elif st == "series_bible":
                if isinstance(pl.get("character_registry"), dict):
                    data["bible_chars"] = pl["character_registry"]
                if isinstance(pl.get("declensions"), dict):
                    data["bible_decl"] = pl["declensions"]
                if isinstance(pl.get("relations"), dict):
                    data["bible_rels"] = pl["relations"]
            elif st == "scene_discourse":
                sb = pl.get("scene_boundaries")
                if isinstance(sb, list):
                    data["scene_boundaries"] = sb
            elif st == "line_evolution":
                data["line_evolutions"].append(pl)
    return data


def _build_mem_bible(ev_data: Dict[str, Any]) -> sm.SeriesBible:
    sb = sm.SeriesBible.__new__(sm.SeriesBible)
    sb._lock = threading.RLock()
    sb.file_path = None
    sb.series_slug = "replay_15_1"
    sb.data = {
        "characters": sm.CharacterRegistryDict(json.loads(json.dumps(ev_data["bible_chars"]))),
        "declensions": json.loads(json.dumps(ev_data["bible_decl"])),
        "relations": json.loads(json.dumps(ev_data["bible_rels"])),
        "relationships": json.loads(json.dumps(ev_data["bible_rels"])),
        "glossary": {},
        "entity_categories": {},
    }
    sb.data["characters"].bible_data = sb.data
    sb.glossary = {}
    sb.characters = sb.data["characters"]
    sb.relations = sb.data["relations"]
    sb.declensions = sb.data["declensions"]
    sb.scene_boundaries = ev_data["scene_boundaries"]
    return sb


def _is_degraded_en_skip(txt: str) -> bool:
    plain_all = _ASS_TAG_RE.sub("", txt)
    ws = [w.lower() for w in re.findall(r"\b[a-zA-Z]+\b", plain_all)]
    en_stop = {"the", "and", "you", "that", "this", "with", "have", "from", "what", "there", "they", "would", "about", "could", "should", "their", "will", "were", "been"}
    return len(ws) >= 4 and sum(1 for w in ws if w in en_stop) >= 2 and not any(c in plain_all for c in "ąćęłńóśźżĄĆĘŁŃÓŚŹŻ")


def _audit_corpus_a(corpus_dir: Path) -> Dict[str, Any]:
    ep_dirs = vhc._discover_episode_dirs(corpus_dir)
    triples: List[Tuple[Path, Tuple[Path, Path, Path]]] = []
    for item in ep_dirs:
        d = item[2] if isinstance(item, tuple) else item
        t = vhc._find_triple_in_dir(d)
        if t:
            triples.append((d, t))

    dom1 = Counter()
    dom1_samples: Dict[str, List[str]] = defaultdict(list)
    dom2 = Counter()
    dom2_samples: Dict[str, List[str]] = defaultdict(list)
    dom3 = Counter()
    dom4 = Counter()
    dom5 = Counter()
    dom6 = Counter()
    dom7 = Counter()

    for ep_dir, (ev_path, pl_path, en_path) in triples:
        rel_ep = str(ep_dir.relative_to(corpus_dir))
        ev_data = _load_episode_events(ev_path)
        profile = ev_data["profile"]
        setting_era = f"{profile.get('setting_and_era') or ''} | {profile.get('tone_and_genre') or ''}".strip(" |")
        dossiers = profile.get("character_dossiers") or []
        bible_chars = ev_data["bible_chars"]
        bible_decl = ev_data["bible_decl"]
        era_low = setting_era.lower()
        is_hist = bool(re.search(r"historyczn|feudal|średniowiecz|sredniowiecz|medieval|dwór|dwor|dworsk|cesar|dynasti|starożytn|fantasy|królestw|pałac|kingdom|court|imperial", era_low))
        is_modern = (not is_hist) and bool(re.search(r"współczesn|wspolczesn|liceum|szkoł|szkoln|szkol|gimnazj|slice of life|okruchy życia|komedia romantyczna|tokio|tokyo|biur|modern|office|high school|school", era_low))

        sb_mem = _build_mem_bible(ev_data)
        sb_mem._sanitize_loaded_bible_in_ram()
        snap = sb_mem.data.get("characters", {})
        for ck, cv in list(snap.items()):
            if "->" in str(ck):
                continue
            if sm.is_technical_non_person_label(str(ck)):
                dom7["bible_non_person_remaining"] += 1
            if isinstance(cv, dict) and (cv.get("has_verified_gender") or str(cv.get("priority") or "").upper() == "P0"):
                continue
            if sm.find_unique_p0_typo_match(str(ck), snap) is not None:
                dom7["bible_typo_dup_remaining"] += 1

        # DOM-7a: Q&A backward-binding replay on episode EN subtitles
        try:
            en_subs, _, _ = cidx.load_subtitles_with_fallback(en_path)
        except Exception:
            en_subs = None
        if en_subs and en_subs.events:
            en_dlg = [ev for ev in en_subs.events if not getattr(ev, "is_comment", False)]
            turns = sd.group_speaker_turns(en_dlg, series_bible=sb_mem)
            sd.resolve_all_speaker_turns(turns, series_bible=sb_mem, scene_boundaries=ev_data["scene_boundaries"])
            for i in range(len(turns) - 1):
                tc, tn = turns[i], turns[i + 1]
                if getattr(tc, "vocative_lock", False):
                    continue
                if not sd._turn_is_qa_eligible_dialogue(tc) or not sd._turn_is_qa_eligible_dialogue(tn):
                    continue
                if sd._is_same_character(tc.speaker, tn.speaker, series_bible=sb_mem):
                    continue
                gap = int(tn.start) - int(tc.end)
                if not (0 <= gap <= 2500) or sd._is_scene_cut_or_long_gap(tc.end, tn.start, ev_data["scene_boundaries"]):
                    continue
                c_txt = sd._turn_plain_text(tc)
                if not c_txt or not sd._QA_2P_MARKER_RE.search(c_txt):
                    continue
                n_raw = str(getattr(tn.events[0], "text", "") or "") if tn.events else ""
                n_clean = re.sub(r"^[-–—\"„«'(\s]+", "", _ASS_TAG_RE.sub("", n_raw).replace(r"\N", " ").strip())
                if not n_clean or not sd._QA_DIRECT_REPLY_RE.match(n_clean):
                    continue
                if sd._resolve_verified_p0_speaker_gender(tn.speaker, sb_mem) not in ("MALE", "FEMALE"):
                    continue
                dom7["qa_eligible_pairs"] += 1
                if str(tc.target_speaker or "").strip().upper() not in ("", "UNSPECIFIED", "UNKNOWN", "NONE"):
                    dom7["qa_bound_pairs"] += 1
                else:
                    dom7["qa_unbound_pairs"] += 1

        # DOM-1 replay
        for le in ev_data["line_evolutions"]:
            jp_audio = str(le.get("jp_audio") or "").strip()
            if not jp_audio:
                continue
            raw_reg = tr.detect_japanese_pragmatic_register(jp_audio)
            if not raw_reg:
                continue
            actor = str(le.get("actor") or "").strip()
            val_reg = WhisperDisambiguator.validate_pragmatic_register_against_speaker(
                register=raw_reg,
                speaker_name=actor,
                character_dossiers=dossiers,
                character_registry=bible_chars,
                audio_jp=jp_audio,
                clean_en=str(le.get("en_text") or ""),
                prosody_tags=str(le.get("whisper_tags") or ""),
                setting_era=setting_era,
                series_bible=sb_mem,
            )
            if not val_reg:
                dom1["suppressed"] += 1
                continue
            dom1["emitted"] += 1
            reg_low = val_reg.lower()
            sp_g = None
            sp_d = None
            act_lk = re.sub(r"[/\\](?:i|os|o)$", "", re.sub(r"\s*\([^)]*\)", "", actor).strip(), flags=re.IGNORECASE).strip().lower()
            for d in dossiers:
                dn = str(d.get("name") or "").strip().lower()
                if dn and act_lk and (dn == act_lk or act_lk in dn.split()):
                    sp_d = d
                    sp_g = d.get("gender") or d.get("apparent_gender")
                    break
            if not sp_g and actor:
                rec = bible_chars.get(actor) or next((v for k, v in bible_chars.items() if str(k).lower() == act_lk and isinstance(v, dict)), None)
                if isinstance(rec, dict):
                    sp_g = rec.get("gender")
            gu = str(sp_g or "").upper()
            st_notes = (str((sp_d or {}).get("speech_style_pl") or "") + " " + str((sp_d or {}).get("age_and_role") or "")).lower()
            if gu in ("FEMALE", "FEMININE") and any(k in reg_low for k in ("rodzaj męski", "chłopięcy", "młodzieńczy / chłopięcy")):
                dom1["gender_conflict"] += 1
                if len(dom1_samples["gender_conflict"]) < 5:
                    dom1_samples["gender_conflict"].append(f"{rel_ep} {actor}(F): {val_reg[:45]}")
            if gu in ("MALE", "MASCULINE") and any(k in reg_low for k in ("rodzaj żeński", "dziewczęcy", "wojowniczki", "ojou", "damy")):
                dom1["gender_conflict"] += 1
                if len(dom1_samples["gender_conflict"]) < 5:
                    dom1_samples["gender_conflict"].append(f"{rel_ep} {actor}(M): {val_reg[:45]}")
            if is_modern and "feudalny" in reg_low:
                dom1["feudal_in_modern"] += 1
            if is_hist and ("młodzieżow" in reg_low or "mlodziezow" in reg_low):
                has_slang = bool(re.search(r"slang|uliczn|młodzieżow|mlodziezow|potoczn|buntowni|łobuz|lobuz|street|colloquial", st_notes))
                if not has_slang:
                    dom1["youth_in_hist"] += 1
            if any(k in reg_low for k in ("żołnierski", "bojowy")):
                pros_l = str(le.get("whisper_tags") or "").lower()
                has_bc = any(w in pros_l for w in ("krzyk bojowy", "silne wzburzenie", "krzyk", "shout", "battle cry"))
                has_mil = bool(re.search(r"żołnier|zolnier|wojsk|wojown|najemni|delinkw|gang|yakuza|szorstk|bojow|rycerz|gladiator|bandyt|pirat|ochroniarz|soldier|warrior|mercenary|knight|fighter|delinquent|rough", st_notes))
                if not has_bc and not has_mil:
                    dom1["soldier_non_combat"] += 1
                    if len(dom1_samples["soldier_non_combat"]) < 5:
                        dom1_samples["soldier_non_combat"].append(f"{rel_ep} {actor}: {jp_audio[:40]}")
            if re.search(r"gwarowy|półświatka", reg_low):
                ds = str((sp_d or {}).get("dialect_category") or "").strip().lower()
                if ds in ("", "brak", "none", "standard", "standardowa polszczyzna literacka", "polszczyzna literacka", "dworska", "archaizowana polszczyzna dworska"):
                    if not any(m in jp_audio for m in _STRONG_DIALECT_JP):
                        dom1["false_dialect"] += 1
                        if len(dom1_samples["false_dialect"]) < 5:
                            dom1_samples["false_dialect"].append(f"{rel_ep} {actor}: {jp_audio[:40]}")

        # DOM-2 replay
        for cname, creq in bible_chars.items():
            if "->" in str(cname) or not isinstance(creq, dict):
                continue
            cg = str(creq.get("gender") or "UNKNOWN").upper()
            if cg not in ("MALE", "FEMALE"):
                continue
            decl = sm.generate_polish_name_declension(str(cname), cg)
            vals = [str(decl.get(k) or "") for k in ("M", "D", "C", "B", "N", "Ms", "W")]
            if any(_HYBRID_ALLCAPS_RE.search(v) for v in vals) and not _HYBRID_ALLCAPS_RE.search(str(cname)):
                dom2["allcaps_hybrid"] += 1
                if len(dom2_samples["allcaps_hybrid"]) < 5:
                    dom2_samples["allcaps_hybrid"].append(f"{cname}: {decl.get('D')}")
            if cg == "MALE" and _is_ea_surname_given(str(cname)):
                w1 = str(cname).strip().split()[0]
                if any(v.split()[0].lower() != w1.lower() for v in vals if len(v.split()) == 2):
                    dom2["ea_first_token_inflected"] += 1
                    if len(dom2_samples["ea_first_token_inflected"]) < 5:
                        dom2_samples["ea_first_token_inflected"].append(f"{cname} -> {decl.get('D')}")
            if cg == "MALE" and len(str(cname).split()) == 1 and str(cname).lower().endswith("a") and len(str(cname)) >= 4 and not str(cname).lower().endswith(("ia", "ua")):
                if not re.search(r"[a-z][A-Z]$", str(cname)) and not re.match(r"^[A-Z](?:-[A-Z])+$", str(cname)):  # skip camelCase & hyphenated initialisms (e.g. U-S-A)
                    if decl.get("D") == decl.get("M"):
                        dom2["male_a_frozen"] += 1
                        if len(dom2_samples["male_a_frozen"]) < 5:
                            dom2_samples["male_a_frozen"].append(f"{cname}: {decl}")
        for d in dossiers:
            dn = str(d.get("name") or "").strip()
            ps = str(d.get("declension_summary") or "").strip()
            if dn and ps and dn in bible_decl and isinstance(bible_decl[dn], dict):
                bd = bible_decl[dn]
                res = prof._sanitize_brief_declension_summary(dn, ps, bible_declensions=bible_decl)
                if prof._is_degraded_bible_declension(dn, bd, ps) and res != prof._clean_brief_declension_glyphs(dn, ps):
                    dom2["brief_overwritten_degraded"] += 1

        # DOM-3 replay (real + synthetic mouth-pacing drop)
        for cp in (profile.get("character_catchphrases") or []):
            if not isinstance(cp, dict):
                continue
            cpl = str(cp.get("canonical_pl") or "").strip()
            orig_p = str(cp.get("original_phrase") or "").strip()
            if not cpl or not orig_p:
                continue
            for le in ev_data["line_evolutions"]:
                en_l = str(le.get("en_text") or "")
                f1 = str(le.get("phase1_pl") or "")
                f2 = str(le.get("phase2_pl") or "")
                if orig_p.lower() in en_l.lower() and cpl.lower() in f1.lower():
                    dom3["catchphrase_lines"] += 1
                    g_syn = ver._guard_phase2_regressions(f1_pl=f1, refined_pl="Skrócona kwestia.", source_en=en_l, locked_catchphrase=cpl)
                    if ver._normalize_catchphrase_for_compare(cpl) not in ver._normalize_catchphrase_for_compare(g_syn):
                        dom3["synthetic_drop_unprotected"] += 1
                    if f2:
                        g_real = ver._guard_phase2_regressions(f1_pl=f1, refined_pl=f2, source_en=en_l, locked_catchphrase=cpl)
                        if ver._normalize_catchphrase_for_compare(cpl) not in ver._normalize_catchphrase_for_compare(g_real):
                            dom3["real_drop_unprotected"] += 1

        # DOM-4 replay
        for le in ev_data["line_evolutions"]:
            nm = le.get("notes_meta") or {}
            hint = str(nm.get("a3_tv_hint") or "").strip()
            hl = hint.lower()
            pl_l = str(le.get("linter_pl") or le.get("phase1_pl") or "")
            if "dworski" in hl and "na ty" not in hl:
                dom4["dworski_lines"] += 1
                clean_nq = _strip_tags_and_quotes(pl_l)
                if tr._PL_DWORSKI_TY_DRIFT_RE.search(clean_nq):
                    # Skip sentence-initial capitalized demonstrative 'Ci'
                    has_real_ty = any(not (m.group(0).lower() == "ci" and m.start() == 0 and m.group(0)[0].isupper()) for m in tr._PL_DWORSKI_TY_DRIFT_RE.finditer(clean_nq))
                    if has_real_ty:
                        dom4["dworski_informal_actual"] += 1
                        if tr._has_formal_tv_drift_in_pl(pl_l, f"[Zwrot T-V: {hint}]"):
                            dom4["dworski_detected"] += 1
                        else:
                            dom4["dworski_missed"] += 1
            elif "pan/pani" in hl and "na ty" not in hl:
                dom4["pan_pani_lines"] += 1
                if tr._has_formal_tv_drift_in_pl(pl_l, f"[Zwrot T-V: {hint}]"):
                    dom4["pan_pani_detected"] += 1

        # DOM-5 replay on Corpus A
        for le in ev_data["line_evolutions"]:
            en_l = str(le.get("en_text") or "")
            pl_l = str(le.get("linter_pl") or le.get("phase1_pl") or "")
            if re.search(r"\bI\s+(?:shall|will|'ll)\s+\w+", en_l) and re.match(r"^[A-ZĄĆĘŁŃÓŚŹŻ][a-ząćęłńóśźż]+ą\b", _ASS_TAG_RE.sub("", pl_l).strip()):
                dom5["candidate_1p_en_3p_pl"] += 1
                if tr._detect_en_1p_pl_3p_verb_mismatch(en_l, pl_l):
                    dom5["detected_1p_en_3p_pl"] += 1
                else:
                    dom5["missed_1p_en_3p_pl"] += 1

        # DOM-6 replay on Corpus A .ass
        try:
            subs, _, _ = cidx.load_subtitles_with_fallback(pl_path)
        except Exception:
            subs = None
        if subs:
            for ev in subs.events:
                if getattr(ev, "is_comment", False):
                    continue
                txt = str(ev.text or "")
                is_sign = bool(re.search(r"sign|title|caption|plansza|szyld", str(getattr(ev, "style", "") or ""), re.IGNORECASE))
                if not is_sign and not _is_degraded_en_skip(txt):
                    v1 = avt_linter.sanitize_polish_preposition_vocalization(txt)
                    v2 = avt_linter.sanitize_polish_preposition_vocalization(v1)
                    if v1 != v2:
                        dom6["voc_idem_fail"] += 1
                    nt_after = _strip_tags_and_quotes_barrier(v1)
                    if not avt_formatter.is_ass_vector_drawing(v1):
                        for m in _VOC_W_CHECK_RE.finditer(nt_after):
                            if _is_voc_w_error_token(m.group(2)):
                                dom6["voc_w_after"] += 1
                        for m in _VOC_Z_CHECK_RE.finditer(nt_after):
                            if _is_voc_z_error_token(m.group(2)):
                                dom6["voc_z_after"] += 1
                    nt_before = _strip_tags_and_quotes_barrier(txt)
                    if not avt_formatter.is_ass_vector_drawing(txt):
                        for m in _VOC_W_CHECK_RE.finditer(nt_before):
                            if _is_voc_w_error_token(m.group(2)):
                                dom6["voc_w_before"] += 1
                        for m in _VOC_Z_CHECK_RE.finditer(nt_before):
                            if _is_voc_z_error_token(m.group(2)):
                                dom6["voc_z_before"] += 1
                if r"\N" in txt and "|" in txt:
                    sp = avt_formatter.split_subtitle_syntactically(txt, max_line_len=38, is_ass=True, is_sign=is_sign)
                    if _ORPHAN_PIPE_RE.search(_ASS_TAG_RE.sub("", sp)):
                        dom6["orphan_pipe_after"] += 1
                if not is_sign and not avt_formatter.is_ass_vector_drawing(txt) and r"\N" in txt:
                    parts = [_ASS_TAG_RE.sub("", p).strip() for p in txt.split(r"\N")]
                    if len(parts) == 2 and parts[0] and parts[1] and max(len(parts[0]), len(parts[1])) > 42 and (len(parts[0]) + len(parts[1]) + 1) <= 84:
                        dom6["rebal_cpl_over_42_before"] += 1
                        rb = avt_linter._hard_rebalance_two_lines_cpl42(txt)
                        rbp = [_ASS_TAG_RE.sub("", p).strip() for p in rb.split(r"\N")]
                        if len(rbp) == 2 and max(len(rbp[0]), len(rbp[1])) > 42:
                            body_nt = re.sub(r"^((?:\{[^}]+\})+)", "", txt)
                            is_dual = bool(re.match(r"^(?:\{[^}]*\})*\s*[-–—]", parts[0]) or re.match(r"^(?:\{[^}]*\})*\s*[-–—]", parts[1]))
                            has_inline = bool(re.search(r"\{[^}]*\}", body_nt))
                            ws_rb = re.sub(r"\s+", " ", f"{parts[0]} {parts[1]}").strip().split()
                            feasible = any(
                                max(len(" ".join(ws_rb[:k])), len(" ".join(ws_rb[k:]))) <= 42
                                and re.sub(r"[^\w]", "", ws_rb[k - 1].lower()) not in {"w", "z", "i", "a", "o", "u"}
                                for k in range(1, len(ws_rb))
                            )
                            if is_dual or has_inline or not feasible:
                                dom6["rebal_cpl_skipped_infeasible_or_dual"] += 1
                            else:
                                dom6["rebal_cpl_over_42_after"] += 1
                        if avt_linter._hard_rebalance_two_lines_cpl42(rb) != rb:
                            dom6["cpl_idem_fail"] += 1

    # Synthetic degradation guard check on canonical safe phrases
    for ph in _SAFE_Z_PHRASES + _SAFE_W_PHRASES:
        if avt_linter.sanitize_polish_preposition_vocalization(ph) != ph:
            dom6["safe_phrase_degradations"] += 1

    return {
        "triples": len(triples),
        "dom1": dict(dom1),
        "dom1_samples": dict(dom1_samples),
        "dom2": dict(dom2),
        "dom2_samples": dict(dom2_samples),
        "dom3": dict(dom3),
        "dom4": dict(dom4),
        "dom5": dict(dom5),
        "dom6": dict(dom6),
        "dom7": dict(dom7),
    }


def _audit_corpus_b(index_path: Path, extracted_dir: Path, limit_episodes: int = 0) -> Dict[str, Any]:
    ext_map = cac._load_extracted_map(extracted_dir)
    dom2 = Counter()
    dom2_samples: Dict[str, List[str]] = defaultdict(list)
    dom4 = Counter()
    dom4_samples: List[str] = []
    dom5 = Counter()
    dom5_samples: List[str] = []
    dom6 = Counter()
    dom6_samples: Dict[str, List[str]] = defaultdict(list)
    seen_actors: Counter = Counter()
    ep_pl = 0
    ep_pairs = 0
    lines_pl = 0
    pairs_checked = 0
    t_start = time.time()

    records: List[Dict[str, Any]] = []
    with index_path.open("r", encoding="utf-8") as f:
        for ln in f:
            if ln.strip():
                records.append(json.loads(ln))

    for rec in records:
        if limit_episodes > 0 and ep_pl >= limit_episodes:
            break
        pl_sub, en_sub = cla._resolve_episode_sub_paths(rec, ext_map)
        if not pl_sub:
            continue
        try:
            pl_subs, _, _ = cidx.load_subtitles_with_fallback(Path(pl_sub))
        except Exception:
            continue
        if not pl_subs:
            continue
        ep_pl += 1
        if ep_pl % 500 == 0:
            elapsed = time.time() - t_start
            print(f"[15.1 Corpus B] {ep_pl} PL episodes, {lines_pl} lines, {pairs_checked} EN-PL pairs ({elapsed:.1f}s)", flush=True)

        for ev in pl_subs.events:
            if getattr(ev, "is_comment", False):
                continue
            txt = str(ev.text or "")
            lines_pl += 1
            act = str(getattr(ev, "name", "") or "").strip()
            if act:
                seen_actors[act] += 1

            is_sign = bool(re.search(r"sign|title|caption|plansza|szyld", str(getattr(ev, "style", "") or ""), re.IGNORECASE))
            if not is_sign and not avt_formatter.is_ass_vector_drawing(txt) and not _is_degraded_en_skip(txt):
                nt_orig = _strip_tags_and_quotes(txt)
                nt_orig_bar = _strip_tags_and_quotes_barrier(txt)
                if nt_orig_bar and re.search(r"(?:\b|(?<=\\[Nnh]))[WwZz][ \t]+[A-Za-zĄĆĘŁŃÓŚŹŻąćęłńóśźż]{3,}", nt_orig_bar):
                    for m in _VOC_W_CHECK_RE.finditer(nt_orig_bar):
                        if _is_voc_w_error_token(m.group(2)):
                            dom6["voc_w_before"] += 1
                    for m in _VOC_Z_CHECK_RE.finditer(nt_orig_bar):
                        if _is_voc_z_error_token(m.group(2)):
                            dom6["voc_z_before"] += 1
                    v1 = avt_linter.sanitize_polish_preposition_vocalization(txt)
                    nt_after = _strip_tags_and_quotes_barrier(v1)
                    for m in _VOC_W_CHECK_RE.finditer(nt_after):
                        if _is_voc_w_error_token(m.group(2)):
                            dom6["voc_w_after"] += 1
                    for m in _VOC_Z_CHECK_RE.finditer(nt_after):
                        if _is_voc_z_error_token(m.group(2)):
                            dom6["voc_z_after"] += 1
                    if v1 != txt:
                        v2 = avt_linter.sanitize_polish_preposition_vocalization(v1)
                        if v1 != v2:
                            dom6["voc_idem_fail"] += 1
                            if len(dom6_samples["voc_idem_fail"]) < 5:
                                dom6_samples["voc_idem_fail"].append(f"{v1[:60]} -> {v2[:60]}")
                        for sp_ph in _SAFE_Z_PHRASES + _SAFE_W_PHRASES:
                            if sp_ph.lower() in nt_orig.lower() and sp_ph.lower() not in nt_after.lower():
                                dom6["safe_phrase_degradations"] += 1
                                if len(dom6_samples["safe_phrase_degradations"]) < 5:
                                    dom6_samples["safe_phrase_degradations"].append(f"{sp_ph}: {txt[:50]} -> {v1[:50]}")
                # Clean formal line FP check (DOM-4): exclude dual-speaker turns and genuine informal 'ci'/'ty' drift lines
                is_dual_tv = bool(re.search(r"(?:^|\\N)\s*[-–—]", _ASS_TAG_RE.sub("", txt).strip()))
                if (
                    not is_dual_tv
                    and _CLEAN_FORMAL_PL_RE.search(nt_orig)
                    and not re.search(r"\b(?:ty|cię|ci|tobą|tobie|twój|twoj\w*|[a-ząćęłńóśźż]{2,}(?:łeś|łaś|łbyś|łabyś))\b", nt_orig, re.IGNORECASE)
                ):
                    dom4["clean_formal_checked"] += 1
                    if tr._has_formal_tv_drift_in_pl(txt, "[Zwrot T-V: pan/pani]") or tr._has_formal_tv_drift_in_pl(txt, "[Zwrot T-V: dworski]"):
                        dom4["clean_formal_fp"] += 1
                        if len(dom4_samples) < 10:
                            dom4_samples.append(nt_orig[:80])

            no_tags = _ASS_TAG_RE.sub("", txt)
            if " | " in no_tags:
                sp = avt_formatter.split_subtitle_syntactically(txt, max_line_len=38, is_ass=True, is_sign=True)
                if _ORPHAN_PIPE_RE.search(_ASS_TAG_RE.sub("", sp)):
                    dom6["split_created_orphan_pipe"] += 1
                    if len(dom6_samples["split_created_orphan_pipe"]) < 5:
                        dom6_samples["split_created_orphan_pipe"].append(sp[:80])
                if avt_formatter.split_subtitle_syntactically(sp, max_line_len=38, is_ass=True, is_sign=True) != sp:
                    dom6["pipe_idem_fail"] += 1
            elif _ORPHAN_PIPE_RE.search(no_tags):
                dom6["orphan_pipe_before"] += 1
                sp = avt_formatter.split_subtitle_syntactically(txt, max_line_len=38, is_ass=True, is_sign=True)
                if _ORPHAN_PIPE_RE.search(_ASS_TAG_RE.sub("", sp)):
                    cl_p = avt_formatter._strip_orphan_pipes_around_breaks(sp, is_ass=True)
                    if _ORPHAN_PIPE_RE.search(_ASS_TAG_RE.sub("", cl_p)):
                        dom6["orphan_pipe_after"] += 1

            is_pos_geom = bool(re.search(r"\\(?:pos|move|clip|iclip)\(", txt))
            if not is_sign and not is_pos_geom and not avt_formatter.is_ass_vector_drawing(txt) and r"\N" in txt:
                parts = [avt_formatter.clean_text_for_len(p) for p in txt.split(r"\N")]
                if len(parts) == 2 and parts[0] and parts[1] and max(len(parts[0]), len(parts[1])) > 42 and (len(parts[0]) + len(parts[1]) + 1) <= 84:
                    dom6["rebal_cpl_over_42_before"] += 1
                    rb = avt_linter._hard_rebalance_two_lines_cpl42(txt)
                    rbp = [avt_formatter.clean_text_for_len(p) for p in rb.split(r"\N")]
                    if len(rbp) == 2 and max(len(rbp[0]), len(rbp[1])) > 42:
                        # Check whether a mathematically feasible split <= 42 without single-letter orphan exists
                        body_nt = re.sub(r"^((?:\{[^}]+\})+)", "", txt)
                        is_dual = bool(re.match(r"^(?:\{[^}]*\})*\s*[-–—]", parts[0]) or re.match(r"^(?:\{[^}]*\})*\s*[-–—]", parts[1]))
                        has_inline = bool(re.search(r"\{[^}]*\}", body_nt))
                        flat_rb = re.sub(r"\s+", " ", f"{parts[0]} {parts[1]}").strip()
                        ws_rb = flat_rb.split()
                        feasible = any(
                            max(len(" ".join(ws_rb[:k])), len(" ".join(ws_rb[k:]))) <= 42
                            and re.sub(r"[^\w]", "", ws_rb[k - 1].lower()) not in {"w", "z", "i", "a", "o", "u"}
                            for k in range(1, len(ws_rb))
                        )
                        if is_dual or has_inline or not feasible:
                            dom6["rebal_cpl_skipped_infeasible_or_dual"] += 1
                        else:
                            dom6["rebal_cpl_over_42_after"] += 1
                    if avt_linter._hard_rebalance_two_lines_cpl42(rb) != rb:
                        dom6["cpl_idem_fail"] += 1

        # Aligned EN-PL pairs for DOM-5 FP audit
        if en_sub:
            try:
                en_subs, _, _ = cidx.load_subtitles_with_fallback(Path(en_sub))
            except Exception:
                en_subs = None
            if en_subs:
                ep_pairs += 1
                pl_dlg = [ev for ev in pl_subs.events if not getattr(ev, "is_comment", False)]
                en_dlg = [ev for ev in en_subs.events if not getattr(ev, "is_comment", False)]
                aligned = cac._align_en_pl_dialogues(pl_dlg, en_dlg, tol_ms=500)
                for pl_ev, en_ev in aligned:
                    en_t = str(getattr(en_ev, "text", "") or "")
                    pl_t = str(getattr(pl_ev, "text", "") or "")
                    pairs_checked += 1
                    hit = tr._detect_en_1p_pl_3p_verb_mismatch(en_t, pl_t)
                    if hit:
                        dom5["hits"] += 1
                        if len(dom5_samples) < 30:
                            dom5_samples.append(f"EN={_ASS_TAG_RE.sub('', en_t)[:60]} | PL={_ASS_TAG_RE.sub('', pl_t)[:60]} | verb={hit}")

    # DOM-2 on unique actors freq >= 3
    actors_ge3 = 0
    for act, freq in seen_actors.items():
        if freq < 3 or sm.is_technical_non_person_label(act):
            continue
        clean_a = sm.extract_clean_speaker_name(act).strip()
        if not clean_a or len(clean_a) < 2:
            continue
        actors_ge3 += 1
        decl = sm.generate_polish_name_declension(clean_a, "MALE")
        vals = [str(decl.get(k) or "") for k in ("M", "D", "C", "B", "N", "Ms", "W")]
        if any(_HYBRID_ALLCAPS_RE.search(v) for v in vals) and not _HYBRID_ALLCAPS_RE.search(clean_a):
            dom2["allcaps_hybrid"] += 1
            if len(dom2_samples["allcaps_hybrid"]) < 5:
                dom2_samples["allcaps_hybrid"].append(f"{clean_a}: {decl.get('D')}")
        if _is_ea_surname_given(clean_a):
            w1 = clean_a.split()[0]
            if any(len(v.split()) == 2 and v.split()[0].lower() != w1.lower() for v in vals):
                dom2["ea_first_token_inflected"] += 1
                if len(dom2_samples["ea_first_token_inflected"]) < 10:
                    dom2_samples["ea_first_token_inflected"].append(f"{clean_a} -> {decl.get('D')}")

    dom4["fp_rate_pct"] = round(100.0 * dom4["clean_formal_fp"] / max(1, dom4["clean_formal_checked"]), 4)
    dom5["hit_rate_pct"] = round(100.0 * dom5["hits"] / max(1, pairs_checked), 4)

    return {
        "pl_episodes": ep_pl,
        "en_pl_episode_pairs": ep_pairs,
        "lines_pl": lines_pl,
        "en_pl_aligned_pairs": pairs_checked,
        "unique_actors_ge3": actors_ge3,
        "dom2": dict(dom2),
        "dom2_samples": dict(dom2_samples),
        "dom4": dict(dom4),
        "dom4_samples": dom4_samples,
        "dom5": dict(dom5),
        "dom5_samples": dom5_samples,
        "dom6": dict(dom6),
        "dom6_samples": dict(dom6_samples),
    }


def _evaluate_verdict(res_a: Dict[str, Any], res_b: Dict[str, Any]) -> Tuple[str, List[str]]:
    fails: List[str] = []
    d1 = res_a["dom1"]
    for k in ("gender_conflict", "feudal_in_modern", "youth_in_hist", "soldier_non_combat", "false_dialect"):
        if d1.get(k, 0) > 0:
            fails.append(f"DOM-1 {k}={d1.get(k, 0)}")
    for lbl, d2 in (("A", res_a["dom2"]), ("B", res_b["dom2"])):
        for k in ("allcaps_hybrid", "ea_first_token_inflected", "male_a_frozen", "brief_overwritten_degraded"):
            if d2.get(k, 0) > 0:
                fails.append(f"DOM-2({lbl}) {k}={d2.get(k, 0)}")
    if res_a["dom3"].get("synthetic_drop_unprotected", 0) > 0 or res_a["dom3"].get("real_drop_unprotected", 0) > 0:
        fails.append(f"DOM-3 unprotected={res_a['dom3']}")
    if res_a["dom4"].get("dworski_missed", 0) > 0:
        fails.append(f"DOM-4(A) dworski_missed={res_a['dom4'].get('dworski_missed', 0)}")
    if res_b["dom4"].get("fp_rate_pct", 0.0) >= 0.5:
        fails.append(f"DOM-4(B) fp_rate_pct={res_b['dom4'].get('fp_rate_pct', 0.0)}%")
    if res_a["dom5"].get("missed_1p_en_3p_pl", 0) > 0:
        fails.append(f"DOM-5(A) missed={res_a['dom5'].get('missed_1p_en_3p_pl', 0)}")
    if res_b["dom5"].get("hit_rate_pct", 0.0) >= 0.2:
        fails.append(f"DOM-5(B) hit_rate_pct={res_b['dom5'].get('hit_rate_pct', 0.0)}%")
    for lbl, d6 in (("A", res_a["dom6"]), ("B", res_b["dom6"])):
        for k in ("voc_w_after", "voc_z_after", "voc_idem_fail", "safe_phrase_degradations", "orphan_pipe_after", "split_created_orphan_pipe", "pipe_idem_fail", "cpl_idem_fail", "rebal_cpl_over_42_after"):
            if d6.get(k, 0) > 0:
                fails.append(f"DOM-6({lbl}) {k}={d6.get(k, 0)}")
    d7 = res_a["dom7"]
    if d7.get("bible_non_person_remaining", 0) > 0 or d7.get("bible_typo_dup_remaining", 0) > 0 or d7.get("qa_unbound_pairs", 0) > 0:
        fails.append(f"DOM-7 {d7}")
    return ("PASS" if not fails else "FAIL"), fails


def main() -> int:
    parser = argparse.ArgumentParser(description="Standard 15.1 full corpus verifier (DOM-1..DOM-7, 0.00 PLN).")
    parser.add_argument("--index", required=True, help="Path to corpus_index.jsonl")
    parser.add_argument("--extracted-dir", required=True, help="Path to extracted/ directory")
    parser.add_argument("--corpus-dir", required=True, help="Path to Artefakty/Tłumaczenia")
    parser.add_argument("--out-dir", required=True, help="Output directory for JSON and Markdown reports")
    parser.add_argument("--limit-episodes", type=int, default=0, help="Optional limit for Corpus B (0=all)")
    args = parser.parse_args()

    t0 = time.time()
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    baseline_path = out_dir / "standard_15_1_baseline_e4ce643.json"
    baseline = json.loads(baseline_path.read_text(encoding="utf-8")) if baseline_path.exists() else {}

    print("[15.1] Auditing Corpus A (Artefakty/Tłumaczenia)...", flush=True)
    res_a = _audit_corpus_a(Path(args.corpus_dir))
    print(f"[15.1] Corpus A done: triples={res_a['triples']} ({time.time() - t0:.1f}s)", flush=True)

    print("[15.1] Auditing Corpus B (E:\\)...", flush=True)
    res_b = _audit_corpus_b(Path(args.index), Path(args.extracted_dir), limit_episodes=args.limit_episodes)
    verdict, fails = _evaluate_verdict(res_a, res_b)

    payload = {
        "verdict": verdict,
        "fails": fails,
        "corpus_a": res_a,
        "corpus_b": res_b,
        "baseline_e4ce643": baseline,
        "elapsed_s": round(time.time() - t0, 1),
    }
    json_out = out_dir / "standard_15_1_corpus_verification.json"
    json_out.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    md_lines = [
        "# Raport weryfikacji korpusowej Standard 15.1 (`DOM-1`..`DOM-7`)",
        "",
        f"- **WERDYKT:** `CORPUS 15.1 VERDICT: {verdict}`",
        f"- **Czas:** `{payload['elapsed_s']}s`",
        f"- **Korpus A (`Artefakty\\Tłumaczenia`):** `{res_a['triples']}` trójek",
        f"- **Korpus B (`E:\\`):** `{res_b['pl_episodes']}` odcinków PL (`{res_b['lines_pl']}` linii), `{res_b['en_pl_aligned_pairs']}` wyrównanych par EN–PL, `{res_b['unique_actors_ge3']}` aktorów (`freq >= 3`)",
        "",
        "## Tabela PRZED (`e4ce643`) vs PO (`HEAD`)",
        "",
        "| Domena / Metryka | PRZED (`e4ce643`) | PO (`HEAD`) |",
        "| :--- | ---: | ---: |",
        f"| DOM-1 gender_conflict (A) | {baseline.get('dom1', {}).get('gender_conflict', '-')} | {res_a['dom1'].get('gender_conflict', 0)} |",
        f"| DOM-1 false_dialect (A) | {baseline.get('dom1', {}).get('false_dialect', '-')} | {res_a['dom1'].get('false_dialect', 0)} |",
        f"| DOM-1 soldier_non_combat (A) | {baseline.get('dom1', {}).get('soldier_non_combat', '-')} | {res_a['dom1'].get('soldier_non_combat', 0)} |",
        f"| DOM-1 youth_in_hist (A) | {baseline.get('dom1', {}).get('youth_in_hist', '-')} | {res_a['dom1'].get('youth_in_hist', 0)} |",
        f"| DOM-2 allcaps_hybrid (A / B) | {baseline.get('dom2_a', {}).get('allcaps_hybrid', '-')} / {baseline.get('dom2_b', {}).get('allcaps_hybrid', '-')} | {res_a['dom2'].get('allcaps_hybrid', 0)} / {res_b['dom2'].get('allcaps_hybrid', 0)} |",
        f"| DOM-2 ea_first_token_inflected (A / B) | {baseline.get('dom2_a', {}).get('ea_first_token_inflected', '-')} / {baseline.get('dom2_b', {}).get('ea_first_token_inflected', '-')} | {res_a['dom2'].get('ea_first_token_inflected', 0)} / {res_b['dom2'].get('ea_first_token_inflected', 0)} |",
        f"| DOM-2 male_a_frozen (A) | {baseline.get('dom2_a', {}).get('male_a_frozen', '-')} | {res_a['dom2'].get('male_a_frozen', 0)} |",
        f"| DOM-3 catchphrase drop unprotected (A) | {baseline.get('dom3', {}).get('synthetic_drop_unprotected', '-')} | {res_a['dom3'].get('synthetic_drop_unprotected', 0)} |",
        f"| DOM-4 dworski missed (A) | {baseline.get('dom4_a', {}).get('dworski_missed_by_detector', '-')} | {res_a['dom4'].get('dworski_missed', 0)} |",
        f"| DOM-4 clean formal FP% (B) | - | {res_b['dom4'].get('fp_rate_pct', 0)}% ({res_b['dom4'].get('clean_formal_fp', 0)}/{res_b['dom4'].get('clean_formal_checked', 0)}) |",
        f"| DOM-5 1P->3P missed (A) | {baseline.get('dom5_a', {}).get('missed_1p_en_3p_pl', '-')} | {res_a['dom5'].get('missed_1p_en_3p_pl', 0)} |",
        f"| DOM-5 hit_rate% (B) | - | {res_b['dom5'].get('hit_rate_pct', 0)}% ({res_b['dom5'].get('hits', 0)}/{res_b['en_pl_aligned_pairs']}) |",
        f"| DOM-6a voc_w after (A / B) | {baseline.get('dom6_a', {}).get('voc_w_before', '-')} / {baseline.get('dom6_b', {}).get('voc_w_before', '-')} | {res_a['dom6'].get('voc_w_after', 0)} / {res_b['dom6'].get('voc_w_after', 0)} |",
        f"| DOM-6a voc_z after (A / B) | {baseline.get('dom6_a', {}).get('voc_z_before', '-')} / {baseline.get('dom6_b', {}).get('voc_z_before', '-')} | {res_a['dom6'].get('voc_z_after', 0)} / {res_b['dom6'].get('voc_z_after', 0)} |",
        f"| DOM-6a idem_fail / degradations (B) | - | {res_b['dom6'].get('voc_idem_fail', 0)} / {res_b['dom6'].get('safe_phrase_degradations', 0)} |",
        f"| DOM-6b split_created_orphan_pipe (B) | {baseline.get('dom6_b', {}).get('split_created_orphan_pipe', '-')} | {res_b['dom6'].get('split_created_orphan_pipe', 0)} |",
        f"| DOM-6c rebal_cpl_over_42 after (A / B) | {baseline.get('dom6_a', {}).get('rebal_cpl_over_42_before', '-')} / {baseline.get('dom6_b', {}).get('rebal_cpl_over_42_before', '-')} | {res_a['dom6'].get('rebal_cpl_over_42_after', 0)} / {res_b['dom6'].get('rebal_cpl_over_42_after', 0)} |",
        f"| DOM-7 bible_non_person / typo_dup (A) | 0 / {baseline.get('dom7_a', {}).get('bible_typo_dup_remaining', '-')} | {res_a['dom7'].get('bible_non_person_remaining', 0)} / {res_a['dom7'].get('bible_typo_dup_remaining', 0)} |",
        f"| DOM-7 Q&A bound / eligible (A) | - | {res_a['dom7'].get('qa_bound_pairs', 0)} / {res_a['dom7'].get('qa_eligible_pairs', 0)} |",
        "",
    ]
    if fails:
        md_lines.append("## Wykryte uchybienia do domknięcia")
        for fl in fails:
            md_lines.append(f"- {fl}")
    md_out = out_dir / "standard_15_1_corpus_verification.md"
    md_out.write_text("\n".join(md_lines) + "\n", encoding="utf-8")

    print(f"\nCORPUS 15.1 VERDICT: {verdict}", flush=True)
    if fails:
        print("FAILS:", fails, flush=True)
    print(f"JSON: {json_out}", flush=True)
    print(f"MD:   {md_out}", flush=True)
    return 0 if verdict == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())

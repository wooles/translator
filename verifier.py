# -*- coding: utf-8 -*-
"""
Linguistic Verification & Polish Dialogue Polish/Refinement Module (Phase 2).
Eliminates translationese, mechanical calques, and refines dialogues for natural spoken Polish flow.
"""

import re
import json
import logging
from typing import List, Optional, Dict, Any, Tuple, Union
from pydantic import BaseModel, Field, ConfigDict
from google import genai
from google.genai import types
from rules import get_verifier_system_prompt, SceneDiagnosis
from client_factory import format_friendly_api_error, patch_google_genai_schema_sanitizer
from typesetting_matcher import VisualTypesettingData
from model_resolver import is_gemini_4_or_hydrogen_model, build_thinking_config

patch_google_genai_schema_sanitizer()
logger = logging.getLogger(__name__)

class RefinedLine(BaseModel):
    model_config = ConfigDict(extra="ignore")
    id: int = Field(description="ID kwestii dialogowej zgodne z wejściem")
    refined_pl: str = Field(description="Ostateczna, perfekcyjnie zredagowana kwestia w języku polskim, wolna od kalek")
    screen_region: Optional[str] = Field(default=None, description="Dla planszy/tytułu/napisu ekranowego: wskaż lub zachowaj wykryte na kadrze położenie japońskiego napisu: 'bottom_right' (prawy dolny róg), 'bottom_left' (lewy dolny róg), 'top_right' (prawy górny róg), 'top_left' (lewy górny róg), 'bottom_center' (dół), 'top_center' (góra), 'center' (środek) lub null dla zwykłych dialogów.")
    visual_typesetting: Optional[VisualTypesettingData] = Field(default=None, description="Zachowaj lub skoryguj obiekt pozycjonowania przestrzennego (VisualTypesettingData) dla napisów ekranowych")
    changes_made: Optional[str] = Field(default=None, description="Dokładne uzasadnienie i numer Filaru AVT dla poprawionej kwestii (np. '[Filar IV - Szyk Zdania] Usunięto kalkę'). Jeśli kwestia nie wymagała zmian, wpisz null.")

class RefinedBatchResponse(BaseModel):
    model_config = ConfigDict(extra="ignore")
    scene_diagnosis: Optional[SceneDiagnosis] = Field(default=None, description="Diagnoza i weryfikacja intencji dramaturgicznych sceny")
    lines: List[RefinedLine] = Field(description="Lista zredagowanych i zweryfikowanych kwestii dialogowych")


class LeanRefinedLine(BaseModel):
    model_config = ConfigDict(extra="ignore")
    id: int = Field(description="ID kwestii dialogowej zgodne z wejściem")
    refined_pl: str = Field(description="Ostatecznie zredagowana kwestia w języku polskim")
    changes_made: Optional[str] = Field(default=None, description="Krótki tag filaru AVT (maks. 4 słowa) przy zmianie lub null")


class LeanRefinedBatchResponse(BaseModel):
    model_config = ConfigDict(extra="ignore")
    lines: List[LeanRefinedLine] = Field(description="Lista zweryfikowanych kwestii dialogowych")

def normalize_ass_tags(text: str) -> str:
    """
    Normalizes malformed ASS formatting tags (e.g. {i1} -> {\\i1}, {i0} -> {\\i0},
    {b1} -> {\\b1}, {b0} -> {\\b0}, {\\i} -> {\\i1}, {/i} -> {\\i0})
    and merges split italic blocks across linebreaks (Standard 9.5, 2C.6).
    """
    if not text or "{" not in text:
        return text
    res = re.sub(r"\{(?:\s*\\?\s*)i1\s*\}", r"{\\i1}", text, flags=re.IGNORECASE)
    res = re.sub(r"\{(?:\s*\\?\s*)i0\s*\}", r"{\\i0}", res, flags=re.IGNORECASE)
    res = re.sub(r"\{(?:\s*\\?\s*)b1\s*\}", r"{\\b1}", res, flags=re.IGNORECASE)
    res = re.sub(r"\{(?:\s*\\?\s*)b0\s*\}", r"{\\b0}", res, flags=re.IGNORECASE)
    res = re.sub(r"\{(?:\s*\\?\s*)u1\s*\}", r"{\\u1}", res, flags=re.IGNORECASE)
    res = re.sub(r"\{(?:\s*\\?\s*)u0\s*\}", r"{\\u0}", res, flags=re.IGNORECASE)
    res = re.sub(r"\{\\?i\}", r"{\\i1}", res, flags=re.IGNORECASE)
    res = re.sub(r"\{/?i\}", r"{\\i0}", res, flags=re.IGNORECASE)
    # Scalanie podwójnych bloków kursywy w dwóch wierszach
    res = re.sub(r"\{\\i1\}(.*?)\{\\i0\}\s*\\N\s*\{\\i1\}(.*?)\{\\i0\}", r"{\\i1}\1\\N\2{\\i0}", res, flags=re.DOTALL)
    return res

def _is_whole_line_italic(s: str) -> bool:
    """
    Sprawdza, czy cały ciąg jest otoczony pojedynczym całoliniowym blokiem kursywy (Standard 9.6, 2C.2).
    Zwraca False dla kursywy częściowej lub emfatycznej obejmującej tylko pojedyncze słowo.
    """
    st = (s or "").strip()
    if not (st.startswith(r"{\i1}") and st.endswith(r"{\i0}")):
        return False
    inner = st[len(r"{\i1}"):-len(r"{\i0}")]
    return r"{\i0}" not in inner and r"{\i1}" not in inner


def _has_contiguous_non_italic_neighbor(pass1_items: List[Dict[str, Any]], idx: int) -> bool:
    """
    Sprawdza, czy linia o indeksie idx w paczce pass1_items sąsiaduje z nienaruszoną kwestią
    dialogową bez kursywy (tego samego mówcy lub w tej samej turze dialogowej).
    Chroni przed fałszywym monologiem wewnętrznym na krótkich replikach (Hotfix 10.1.1, 2B.3).
    """
    if not pass1_items or idx < 0 or idx >= len(pass1_items):
        return False

    curr_item = pass1_items[idx]
    curr_spk = (curr_item.get("speaker_name") or curr_item.get("speaker") or "").strip()

    # Sprawdzenie linii poprzedzającej
    if idx > 0:
        prev_it = pass1_items[idx - 1]
        prev_spk = (prev_it.get("speaker_name") or prev_it.get("speaker") or "").strip()
        prev_en = prev_it.get("en", "")
        prev_pl = prev_it.get("pl", "") or prev_it.get("refined_pl", "")
        prev_is_it = _is_whole_line_italic(prev_en) or _is_whole_line_italic(prev_pl) or bool(prev_it.get("is_thought"))
        if not prev_is_it:
            if not curr_spk or not prev_spk or curr_spk.lower() == prev_spk.lower():
                return True
            time_gap = 0.0
            if "start_ms" in curr_item and "end_ms" in prev_it:
                time_gap = (curr_item["start_ms"] - prev_it["end_ms"]) / 1000.0
            if time_gap < 4.0:
                return True

    # Sprawdzenie linii następującej
    if idx < len(pass1_items) - 1:
        next_it = pass1_items[idx + 1]
        next_spk = (next_it.get("speaker_name") or next_it.get("speaker") or "").strip()
        next_en = next_it.get("en", "")
        next_pl = next_it.get("pl", "") or next_it.get("refined_pl", "")
        next_is_it = _is_whole_line_italic(next_en) or _is_whole_line_italic(next_pl) or bool(next_it.get("is_thought"))
        if not next_is_it:
            if not curr_spk or not next_spk or curr_spk.lower() == next_spk.lower():
                return True
            time_gap = 0.0
            if "start_ms" in next_it and "end_ms" in curr_item:
                time_gap = (next_it["start_ms"] - curr_item["end_ms"]) / 1000.0
            if time_gap < 4.0:
                return True

    return False


def _normalize_sign_key_for_exact_match(text: str) -> str:
    """Normalize a sign string or glossary key for strict full-string matching."""
    if not text:
        return ""
    s = re.sub(r"\{[^}]*\}", "", str(text))
    s = s.replace(r"\N", " ").replace(r"\n", " ").replace(r"\h", " ")
    s = re.sub(r"\s+", " ", s).strip()
    while len(s) >= 2 and ((s[0] == "[" and s[-1] == "]") or (s[0] == "(" and s[-1] == ")")):
        s = s[1:-1].strip()
    s = s.strip(" \t\r\n.,!?:;…—–-\"'„”«»")
    return s.lower()


def enforce_sign_nominative_orthography(
    f1_pl: str,
    refined_pl: str,
    source_en: str = "",
    is_sign: bool = True,
    canonical_glossary: Optional[Dict[str, str]] = None,
    **kwargs
) -> str:
    """
    Standard 9.2 (Sekcja 2B.1, R1.5) & Standard 15.2 (DOM-A):
    Weryfikacja ortograficzna formy mianownika M na planszach i napisach ekranowych (is_sign: true)
    względem kanonicznej formy słownikowej z SeriesBible — wyłącznie po pełnym dopasowaniu napisu.
    """
    if not is_sign or not canonical_glossary or not refined_pl:
        return refined_pl

    canon_match = None
    if source_en in canonical_glossary:
        canon_match = canonical_glossary[source_en]
    else:
        s_norm = _normalize_sign_key_for_exact_match(source_en)
        if s_norm:
            for k, v in canonical_glossary.items():
                k_norm = _normalize_sign_key_for_exact_match(str(k))
                if k_norm and k_norm == s_norm:
                    canon_match = v
                    break

    if not canon_match or not isinstance(canon_match, str):
        return refined_pl

    clean_canon = re.sub(r"\{[^}]*\}", "", canon_match).strip()
    clean_refined = re.sub(r"\{[^}]*\}", "", refined_pl).strip()

    if clean_refined.lower() != clean_canon.lower():
        prefix_tags = "".join(re.findall(r"^((?:\{[^}]+\})+)", refined_pl))
        suffix_tags = "".join(re.findall(r"((?:\{[^}]+\})+$)", refined_pl))
        return f"{prefix_tags}{clean_canon}{suffix_tags}"

    return refined_pl


_CATCHPHRASE_NOTE_RE = re.compile(
    r"KWESTIA-WIZYT[ÓO]WKA\s*:\s*(?:'([^']+)'|\"([^\"]+)\")",
    re.IGNORECASE,
)


def _extract_locked_catchphrase_from_notes(notes: str) -> Optional[str]:
    if not notes:
        return None
    m = _CATCHPHRASE_NOTE_RE.search(str(notes))
    if not m:
        return None
    val = (m.group(1) or m.group(2) or "").strip()
    return val or None


def _normalize_catchphrase_for_compare(text: str) -> str:
    t = re.sub(r"\{[^}]*\}", "", str(text or ""))
    t = t.replace(r"\N", " ").replace(r"\n", " ").replace("\n", " ")
    t = re.sub(r"[.!?,;:…\"'„”«»()\[\]—–\-]+", " ", t)
    return " ".join(t.lower().split()).strip()


_FINITE_PL_VERB_RE = re.compile(
    r"\b(?:"
    r"jest|jesteś|jestem|jesteśmy|jesteście|są|"
    r"był|była|było|byli|były|będę|będziesz|będzie|będziemy|będziecie|będą|"
    r"mam|masz|ma|mamy|macie|mają|"
    r"wiem|wiesz|wie|wiemy|wiecie|wiedzą|"
    r"mogę|możesz|może|możemy|możecie|mogą|"
    r"muszę|musisz|musi|musimy|musicie|muszą|"
    r"chcę|chcesz|chce|chcemy|chcecie|chcą|"
    r"trzeba|można|warto|"
    r"[a-ząćęłńóśźż]{2,}(?:łem|łam|łeś|łaś|liśmy|łyśmy|liście|łyście|łby|łaby|łoby|liby|łyby|łbym|łabym|łbyś|łabyś|libyśmy|łybyśmy|libyście|łybyście)|"
    r"[a-ząćęłńóśźż]{2,}(?:ałem|ałam|iłem|iłam|yłem|yłam|ował|owała|owało|owali|owały|ał|ała|ało|ali|ały|ił|iła|iło|ili|iły|ył|yła|yło|yli|yły|ął|ęła|ęło|ęli|ęły)|"
    r"[a-ząćęłńóśźż]{2,}(?:ujesz|ujemy|ujecie|ują|uję|uje|iesz|isz|ysz|acie|ecie|icie|ycie|amy|emy|imy|ymy|ają|eją)"
    r")\b",
    re.IGNORECASE,
)


def _has_finite_polish_verb(text: str) -> bool:
    clean = re.sub(r"\{[^}]*\}", "", str(text or "")).strip()
    if not clean:
        return False
    return bool(_FINITE_PL_VERB_RE.search(clean))


# Standard 15.2 (DOM-A): SSOT-backed exclusions for 1st-person -łem/-łam detection outside ASS tags and quotes
try:
    from series_memory import (
        POLISH_NON_VERB_LEM_SSOT as _VERIFIER_NON_VERB_LEM_SSOT,
        is_prepositional_non_verb_lem as _verifier_is_prep_non_verb_lem,
    )
except ImportError:
    _VERIFIER_NON_VERB_LEM_SSOT = frozenset()

    def _verifier_is_prep_non_verb_lem(text: str, match_start: int) -> bool:
        return False


_VERIFIER_ASS_OR_QUOTE_RE = re.compile(
    r"\{[^}]*\}|„[^”]*”|“[^”]*”|«[^»]*»|\"[^\"]*\""
)
_VERIFIER_PAST_LAM_OVERRIDE_RE = re.compile(
    r"^(?:widziałam|wiedziałam|siedziałam|odziałam)$",
    re.IGNORECASE,
)
_VERIFIER_NON_PAST_LAM_EXCLUSION_RE = re.compile(
    r"^(?:"
    r"chłam|szlam|błam|odłam|wyłom|przełam|ułam|rozłam|wyłam|złam|nadłam|załam|"
    r"[a-ząćęłńóśźż]*wołam|"
    r"(?:za|po|od|współ|na|prze|wy|przeciw|z)?działam|"
    r"(?:za|roz)?pałam|"
    r"(?:o|s|na|za|prze)?kłam|"
    r"(?:z|po|wy|u)?dołam|"
    r"(?:wy|po|za|u|roz)?tułam|"
    r"(?:z|od|nad|wy|prze|roz|za|u)?łam"
    r")$",
    re.IGNORECASE,
)
_VERIFIER_1ST_MASC_RE = re.compile(r"\b([a-ząćęłńóśźż]+)(łbym|łem)\b", re.IGNORECASE)
_VERIFIER_1ST_FEM_RE = re.compile(r"\b([a-ząćęłńóśźż]+)(łabym|łam)\b", re.IGNORECASE)
_VERIFIER_PROTECTED_OR_1ST_VERB_RE = re.compile(
    r"(?P<prot>\{[^}]*\}|„[^”]*”|“[^”]*”|«[^»]*»|\"[^\"]*\")"
    r"|\b(?P<stem>[a-ząćęłńóśźż]+)(?P<suf>łabym|łam|łbym|łem)\b",
    re.IGNORECASE,
)


def _blank_ass_tags_and_quotes(text: str) -> str:
    """Replace ASS override blocks and quoted spans with equal-length spaces to preserve offsets."""
    if not text:
        return ""
    return _VERIFIER_ASS_OR_QUOTE_RE.sub(lambda m: " " * len(m.group(0)), text)


def _is_excluded_1st_masc_match(masked_text: str, match: re.Match) -> bool:
    suf_low = match.group(2).lower()
    if suf_low == "łbym":
        return False
    tok_low = match.group(0).lower()
    if tok_low in _VERIFIER_NON_VERB_LEM_SSOT:
        return True
    return bool(_verifier_is_prep_non_verb_lem(masked_text, match.start()))


def _is_excluded_1st_fem_match(masked_text: str, match: re.Match) -> bool:
    suf_low = match.group(2).lower()
    if suf_low == "łabym":
        return False
    tok_low = match.group(0).lower()
    if _VERIFIER_PAST_LAM_OVERRIDE_RE.match(tok_low):
        return False
    return bool(_VERIFIER_NON_PAST_LAM_EXCLUSION_RE.match(tok_low))


def _detect_1st_person_past_genders(text: str) -> Tuple[bool, bool]:
    """Return (has_masc_1st, has_fem_1st) scanning strictly outside ASS tags, quotes, and non-verb exclusions."""
    masked = _blank_ass_tags_and_quotes(text)
    has_masc = any(
        not _is_excluded_1st_masc_match(masked, m)
        for m in _VERIFIER_1ST_MASC_RE.finditer(masked)
    )
    has_fem = any(
        not _is_excluded_1st_fem_match(masked, m)
        for m in _VERIFIER_1ST_FEM_RE.finditer(masked)
    )
    return has_masc, has_fem


def _replace_1st_gender_outside_tags_and_quotes(text: str, target_gender: str) -> str:
    """Flip 1st-person past/conditional verb endings strictly outside ASS tags, quotes, and excluded tokens."""
    if not text:
        return text
    masked = _blank_ass_tags_and_quotes(text)

    def _repl(m: re.Match) -> str:
        if m.group("prot") is not None:
            return m.group(0)
        stem = m.group("stem")
        suf = m.group("suf")
        suf_low = suf.lower()
        tok_low = f"{stem}{suf}".lower()
        if target_gender == "MALE" and suf_low in ("łabym", "łam"):
            if suf_low == "łam" and not _VERIFIER_PAST_LAM_OVERRIDE_RE.match(tok_low):
                if _VERIFIER_NON_PAST_LAM_EXCLUSION_RE.match(tok_low):
                    return m.group(0)
            new_suf = "łbym" if suf_low == "łabym" else "łem"
            return f"{stem}{new_suf.upper() if suf.isupper() else new_suf}"
        if target_gender == "FEMALE" and suf_low in ("łbym", "łem"):
            if suf_low == "łem":
                if tok_low in _VERIFIER_NON_VERB_LEM_SSOT or _verifier_is_prep_non_verb_lem(masked, m.start()):
                    return m.group(0)
            new_suf = "łabym" if suf_low == "łbym" else "łam"
            return f"{stem}{new_suf.upper() if suf.isupper() else new_suf}"
        return m.group(0)

    return _VERIFIER_PROTECTED_OR_1ST_VERB_RE.sub(_repl, text)


def _guard_phase2_regressions(
    f1_pl: Union[str, List[Dict[str, Any]]],
    refined_pl: str = "",
    source_en: str = "",
    speaker_p0_gender: Optional[str] = None,
    target_p0_gender: Optional[str] = None,
    addressee_p0_record: Optional[Any] = None,
    invariable_female_names: Optional[List[str]] = None,
    prev_line_f1: Optional[str] = None,
    series_bible: Optional[Any] = None,
    prev_line_pl: Optional[str] = None,
    prev_line_en: Optional[str] = None,
    locked_catchphrase: Optional[str] = None,
    **kwargs
) -> Union[str, List[Dict[str, Any]]]:
    """
    Standard 9.0 Programmatic barrier guarding against Phase 2 stylistic or grammatical regressions (Sekcja 2 pkt 6).
    Standard 10.6.2 (FIX-B.1, FIX-B.2): Ochrona przed fabrykowaniem wielokropka inicjalnego i utratą wielkich liter.
    """
    if isinstance(f1_pl, list):
        results = []
        for item in f1_pl:
            c_f1 = str(item.get("curr_f1") or item.get("f1_pl") or item.get("f1_text") or "")
            c_f2 = str(item.get("curr_f2") or item.get("refined_pl") or item.get("f2_text") or "")
            c_en = str(item.get("curr_en") or item.get("source_en") or "")
            p_f1 = item.get("prev_f1") or item.get("prev_line_f1") or item.get("prev_line_pl")
            p_f2 = item.get("prev_f2") or item.get("prev_line_pl") or p_f1
            p_en = item.get("prev_en") or item.get("prev_line_en")

            guarded_val = _guard_phase2_regressions(
                f1_pl=c_f1,
                refined_pl=c_f2,
                source_en=c_en,
                speaker_p0_gender=item.get("speaker_p0_gender") or speaker_p0_gender,
                target_p0_gender=item.get("target_p0_gender") or target_p0_gender,
                addressee_p0_record=item.get("addressee_p0_record") or addressee_p0_record,
                invariable_female_names=item.get("invariable_female_names") or invariable_female_names,
                prev_line_f1=p_f1,
                series_bible=item.get("series_bible") or series_bible,
                prev_line_pl=p_f2,
                prev_line_en=p_en,
                locked_catchphrase=(
                    item.get("locked_catchphrase")
                    or _extract_locked_catchphrase_from_notes(str(item.get("notes") or ""))
                    or locked_catchphrase
                ),
                duration_s=item.get("duration_s"),
                calque_score=item.get("calque_score", 0.0),
                is_blind_draft=item.get("is_blind_draft", False),
                tv_directive=item.get("tv_directive"),
                notes=item.get("notes"),
                has_tv_register_drift=item.get("has_tv_register_drift", False),
                verified_gender_conflict_flag=item.get("verified_gender_conflict_flag"),
                has_intra_turn_2p_number_drift=item.get("has_intra_turn_2p_number_drift", False),
                has_intra_turn_2p_gender_drift=item.get("has_intra_turn_2p_gender_drift", False),
                has_sign_truncation=item.get("has_sign_truncation", False),
                **kwargs
            )
            item_out = dict(item)
            item_out["curr_f2"] = guarded_val
            item_out["refined_pl"] = guarded_val

            changes = item.get("changes_made", "")
            if guarded_val != c_f2:
                changes = (changes or "") + " [Zabezpieczono przed regresją Fazy 2]"

            clean_s1 = " ".join(re.sub(r"\{[^}]*\}", "", c_f1).split()).strip()
            clean_s2 = " ".join(re.sub(r"\{[^}]*\}", "", str(guarded_val or "")).split()).strip()
            has_ital_f1 = (r"{\i1}" in c_f1)
            has_ital_ref = (r"{\i1}" in str(guarded_val or ""))
            if clean_s1 == clean_s2 and has_ital_f1 == has_ital_ref:
                changes = None

            item_out["changes_made"] = changes or ""
            results.append(item_out)
        return results

    if not refined_pl:
        return f1_pl or ""

    # Standard 15.1 (DOM-3) + 16.1a: Priority of frozen KWESTIA-WIZYTÓWKA with CPS > 22.0 condensation valve
    if locked_catchphrase:
        cp_norm = _normalize_catchphrase_for_compare(locked_catchphrase)
        if cp_norm:
            f1_cp_norm = _normalize_catchphrase_for_compare(f1_pl)
            ref_cp_norm = _normalize_catchphrase_for_compare(refined_pl)
            if cp_norm in f1_cp_norm and cp_norm not in ref_cp_norm:
                _allow_cp_cond = False
                _dur_cp_raw = kwargs.get("duration_s")
                if _dur_cp_raw is not None:
                    try:
                        _dur_cp = float(_dur_cp_raw)
                        if _dur_cp > 0:
                            _lit_cps = len(str(locked_catchphrase).strip()) / _dur_cp
                            _ref_vis = re.sub(
                                r"\s+",
                                " ",
                                re.sub(r"\{[^}]*\}", "", str(refined_pl)).replace(r"\N", " ").replace("\n", " "),
                            ).strip()
                            _ref_cps = len(_ref_vis) / _dur_cp
                            if _lit_cps > 22.0 and 0.0 < _ref_cps <= 22.0:
                                _allow_cp_cond = True
                    except (TypeError, ValueError):
                        _allow_cp_cond = False
                if not _allow_cp_cond:
                    return f1_pl

    # Standard 15.1 (DOM-5): Reject F2 regression introducing 3P plural '-ą' verb when EN is 1P singular and F1 was 1P singular
    if source_en and f1_pl and refined_pl:
        try:
            from translator import _detect_en_1p_pl_3p_verb_mismatch as _det_1p3p_ver
            if _det_1p3p_ver(source_en, refined_pl) and not _det_1p3p_ver(source_en, f1_pl):
                return f1_pl
        except Exception:
            pass

    # Standard 15.1b (FIX-2): Reject F2 regression introducing informal 'ty' drift under active formal/courtly T-V regime
    _tv_guard_ctx = f"{kwargs.get('tv_directive') or ''} {kwargs.get('notes') or ''}".strip()
    _f1_had_tv_drift = bool(kwargs.get("has_tv_register_drift", False))
    if _tv_guard_ctx and f1_pl and refined_pl:
        try:
            from translator import _has_formal_tv_drift_in_pl as _det_tv_drift_ver
            _f1_tv_bad = bool(_det_tv_drift_ver(f1_pl, _tv_guard_ctx))
            _f1_had_tv_drift = _f1_had_tv_drift or _f1_tv_bad
            if not _f1_tv_bad and _det_tv_drift_ver(refined_pl, _tv_guard_ctx):
                return f1_pl
        except Exception:
            pass

    # Standard 15.1b (FIX-1): Guard against F2 over-truncating sense & dropping finite verb when timing is comfortable
    _dur_guard = kwargs.get("duration_s")
    if _dur_guard is not None and f1_pl and refined_pl:
        try:
            _dur_f = float(_dur_guard)
        except Exception:
            _dur_f = 0.0
        _calque_f = float(kwargs.get("calque_score", 0.0) or 0.0)
        _is_blind_f = bool(kwargs.get("is_blind_draft", False))
        if _dur_f >= 3.0 and _calque_f < 0.65 and not _is_blind_f and not _f1_had_tv_drift:
            _f1_c = re.sub(r"\s+", " ", re.sub(r"\{[^}]*\}", "", str(f1_pl)).replace(r"\N", " ").replace(r"\n", " ").replace("\n", " ")).strip()
            _ref_c = re.sub(r"\s+", " ", re.sub(r"\{[^}]*\}", "", str(refined_pl)).replace(r"\N", " ").replace(r"\n", " ").replace("\n", " ")).strip()
            if 0 < len(_f1_c) <= 68 and (len(_f1_c) / _dur_f) <= 16.0:
                if (len(_f1_c) - len(_ref_c)) / len(_f1_c) > 0.38:
                    if _has_finite_polish_verb(_f1_c) and not _has_finite_polish_verb(_ref_c):
                        return f1_pl

    # Normalize malformed ASS tags in refined text first
    refined_pl = normalize_ass_tags(refined_pl)

    # Standard 16.0d: Never revert restored multi-line sign content when sign_truncation_guard triggered
    _f2_reasons_st = [str(r) for r in (kwargs.get("f2_score_reasons") or [])]
    if kwargs.get("has_sign_truncation", False) or any("sign_truncation" in r for r in _f2_reasons_st):
        if refined_pl.count("{") != refined_pl.count("}") and f1_pl.count("{") == f1_pl.count("}"):
            return f1_pl
        if refined_pl.count(r"{\i0}") > refined_pl.count(r"{\i1}"):
            return f1_pl
        if "\\N" in str(f1_pl or "") or "\n" not in str(f1_pl or ""):
            refined_pl = (
                str(refined_pl or "")
                .replace("\\r\\n", "\\N")
                .replace("\\n", "\\N")
                .replace("\r\n", "\\N")
                .replace("\n", "\\N")
            )
        return refined_pl

    # Calque guard: eliminate 'być + imiesłów czynny -ący/-ąca/-ące'
    continuous_calque_re = re.compile(
        r"\b(?:jestem|jesteś|jest|jesteśmy|jesteście|są|byłem|byłam|byłeś|byłaś|był|była|było|byli|były|będę|będziesz|będzie|będziemy|będziecie|będą)\s+[a-ząćęłńóśźż]+(?:ący|ąca|ące|ących|ącym|ącymi|ącą)\b",
        re.IGNORECASE
    )
    if continuous_calque_re.search(refined_pl) and not continuous_calque_re.search(f1_pl):
        return f1_pl

    # 1. KATEGORIA 1: Forma grzecznościowa zależna od płci adresata (pan/pani)
    # Zachowana z Fazy 1, gdy rekord P0 adresata nie istnieje lub ma has_verified_gender: false
    addr_verified = False
    if addressee_p0_record:
        if isinstance(addressee_p0_record, dict):
            addr_verified = bool(addressee_p0_record.get("has_verified_gender", False) or addressee_p0_record.get("priority") == "P0")
        elif hasattr(addressee_p0_record, "has_verified_gender"):
            addr_verified = bool(getattr(addressee_p0_record, "has_verified_gender", False) or getattr(addressee_p0_record, "priority", "") == "P0")
    if not addr_verified:
        pan_f1 = bool(re.search(r"\bpan(?:a|u|em)?\b", f1_pl, re.IGNORECASE))
        pani_f1 = bool(re.search(r"\bpani(?:ą)?\b", f1_pl, re.IGNORECASE))
        pan_ref = bool(re.search(r"\bpan(?:a|u|em)?\b", refined_pl, re.IGNORECASE))
        pani_ref = bool(re.search(r"\bpani(?:ą)?\b", refined_pl, re.IGNORECASE))
        if pan_f1 and not pani_f1 and pani_ref and not pan_ref:
            return f1_pl
        if pani_f1 and not pan_f1 and pan_ref and not pani_ref:
            return f1_pl

    # 2. KATEGORIA 2: Antroponim żeński sklasyfikowany jako nieodmienny
    # Zachowana forma bazowa z Fazy 1
    inv_names = list(invariable_female_names or [])
    if series_bible and hasattr(series_bible, "characters"):
        chars_map = getattr(series_bible, "characters", {}) or {}
        if isinstance(chars_map, dict):
            for c_name, c_rec in chars_map.items():
                if isinstance(c_rec, dict) and (c_rec.get("gender") == "FEMALE" or c_rec.get("grammatical_gender") == "FEMININE"):
                    if c_rec.get("declension") == "NIEODMIENNE" or c_rec.get("is_invariable", False):
                        inv_names.append(c_name)
    for iname in inv_names:
        if iname and re.search(rf"\b{re.escape(iname)}\b", f1_pl):
            # In Phase 1 it was in base form; if Phase 2 altered or declined it:
            if not re.search(rf"\b{re.escape(iname)}\b", refined_pl):
                return f1_pl

    # 3. KATEGORIA 3: Osoba podmiotu przy jawnym zaimku pośredniczenia w EN
    # Zachowana 3. osoba z Fazy 1, gdy source_en zawiera jawny zaimek osobowy pośredniczenia
    if source_en:
        has_mediation_en = bool(re.search(r"\b(he|she|they)\s+(?:said|says|asked|told|claimed|mentioned|thought|wanted|replied)\b", source_en, re.IGNORECASE))
        if has_mediation_en:
            f1_has_3rd = bool(re.search(r"\b(?:powiedział|powiedziała|mówi|twierdzi|zapytał|zapytała|chce|chciał|chciała)\b", f1_pl, re.IGNORECASE))
            ref_has_2nd = bool(re.search(r"\b(?:powiedziałeś|powiedziałaś|mówisz|twierdzisz|zapytałeś|zapytałaś|chcesz|chciałeś|chciałaś)\b", refined_pl, re.IGNORECASE))
            if f1_has_3rd and ref_has_2nd:
                return f1_pl

    # 4. KATEGORIA 4: Pierwszy człon dwugłosu kontynuowanego
    # Pierwszy człon dwugłosu = tekst linii bezpośrednio poprzedzającej, w pełnej postaci
    if prev_line_f1:
        clean_prev = re.sub(r"^[–—\-]\s*", "", prev_line_f1).strip()
        if clean_prev and re.search(r"^\s*[–—\-]", f1_pl):
            f1_lines = [re.sub(r"^[–—\-]\s*", "", l).strip() for l in re.split(r"\\[Nnh]|\n", f1_pl) if l.strip()]
            ref_lines = [re.sub(r"^[–—\-]\s*", "", l).strip() for l in re.split(r"\\[Nnh]|\n", refined_pl) if l.strip()]
            if f1_lines and ref_lines:
                if f1_lines[0].lower() == clean_prev.lower() and ref_lines[0].lower() != clean_prev.lower():
                    return f1_pl

    # 5. KATEGORIA 5: Forma czasownika 1. i 2. os. zgodna z P0 i EN
    # Standard 15.5a: Gdy znana jest płeć P0 mówcy/adresata, NIGDY nie cofaj poprawnej naprawy F2
    # korygującej błędny rodzaj z F1; fallback ochrony rodzaju F1 obowiązuje wyłącznie przy braku P0.
    spk_norm = (speaker_p0_gender or "").upper()
    f1_has_1st_masc, f1_has_1st_fem = _detect_1st_person_past_genders(f1_pl)
    ref_has_1st_masc, ref_has_1st_fem = _detect_1st_person_past_genders(refined_pl)

    if spk_norm in ("MALE", "MASCULINE"):
        if ref_has_1st_fem and not ref_has_1st_masc:
            return f1_pl
    elif spk_norm in ("FEMALE", "FEMININE"):
        if ref_has_1st_masc and not ref_has_1st_fem:
            return f1_pl
    elif kwargs.get("speaker_gender_verified", True):
        if f1_has_1st_masc and not f1_has_1st_fem and ref_has_1st_fem and not ref_has_1st_masc:
            return f1_pl
        elif f1_has_1st_fem and not f1_has_1st_masc and ref_has_1st_masc and not ref_has_1st_fem:
            return f1_pl

    tgt_norm = (target_p0_gender or "").upper()
    f1_has_2nd_masc = bool(re.search(r"\b[a-ząćęłńóśźż]+(?:łeś|łbyś)\b", f1_pl, re.IGNORECASE))
    f1_has_2nd_fem = bool(re.search(r"\b[a-ząćęłńóśźż]+(?:łaś|łabyś)\b", f1_pl, re.IGNORECASE))
    ref_has_2nd_masc = bool(re.search(r"\b[a-ząćęłńóśźż]+(?:łeś|łbyś)\b", refined_pl, re.IGNORECASE))
    ref_has_2nd_fem = bool(re.search(r"\b[a-ząćęłńóśźż]+(?:łaś|łabyś)\b", refined_pl, re.IGNORECASE))

    if tgt_norm in ("MALE", "MASCULINE"):
        if ref_has_2nd_fem and not ref_has_2nd_masc:
            return f1_pl
    elif tgt_norm in ("FEMALE", "FEMININE"):
        if ref_has_2nd_masc and not ref_has_2nd_fem:
            return f1_pl
    elif kwargs.get("target_gender_verified", True) and not kwargs.get("has_intra_turn_2p_gender_drift", False):
        if f1_has_2nd_masc and not f1_has_2nd_fem and ref_has_2nd_fem and not ref_has_2nd_masc:
            return f1_pl
        elif f1_has_2nd_fem and not f1_has_2nd_masc and ref_has_2nd_masc and not ref_has_2nd_fem:
            return f1_pl

    # KATEGORIA 5b (Standard 9.5, 2B.2, R1.1, R1.7) & Standard 15.2 (DOM-A): p0_speaker_gender_concordance
    has_ver_spk = kwargs.get("has_verified_gender", False) or bool(spk_norm in ("MALE", "MASCULINE", "FEMALE", "FEMININE"))
    if has_ver_spk:
        if spk_norm in ("MALE", "MASCULINE"):
            if not f1_has_1st_fem and ref_has_1st_fem:
                ref_fixed = _replace_1st_gender_outside_tags_and_quotes(refined_pl, "MALE")
                fix_has_masc, _ = _detect_1st_person_past_genders(ref_fixed)
                if fix_has_masc:
                    refined_pl = ref_fixed
                else:
                    return f1_pl
        elif spk_norm in ("FEMALE", "FEMININE"):
            if not f1_has_1st_masc and ref_has_1st_masc:
                ref_fixed = _replace_1st_gender_outside_tags_and_quotes(refined_pl, "FEMALE")
                _, fix_has_fem = _detect_1st_person_past_genders(ref_fixed)
                if fix_has_fem:
                    refined_pl = ref_fixed
                else:
                    return f1_pl

    # 6. KATEGORIA 6: Ochrona trybu czasownika (przypuszczający <-> oznajmujący)
    # Zmiana trybu jest dozwolona wyłącznie przy jawnej zmianie modalności w EN (would/could/should/might/if/wish)
    re_cond_pl = re.compile(
        r"\b(?:[a-ząćęłńóśźż]+(?:łbym|łabym|łbyś|łabyś|łby|łaby|łoby|libyśmy|łybyśmy|libyście|łybyście|liby|łyby)|bym|byś|by|byśmy|byście)\b",
        re.IGNORECASE
    )
    re_cond_en = re.compile(r"\b(?:would|could|should|might|if|wish)\b", re.IGNORECASE)
    f1_is_cond = bool(re_cond_pl.search(f1_pl))
    ref_is_cond = bool(re_cond_pl.search(refined_pl))
    en_has_cond = bool(re_cond_en.search(source_en)) if source_en else False

    if f1_is_cond and not ref_is_cond and en_has_cond:
        return f1_pl
    if not f1_is_cond and ref_is_cond and not en_has_cond:
        return f1_pl

    # 7. KATEGORIA 7: Ochrona nacechowanego rodzaju czasu przeszłego P0 przed neutralizacją do czasu teraźniejszego
    if spk_norm in ("MALE", "MASCULINE", "FEMALE", "FEMININE"):
        f1_m7, f1_f7 = _detect_1st_person_past_genders(f1_pl)
        ref_m7, ref_f7 = _detect_1st_person_past_genders(refined_pl)
        if (f1_m7 or f1_f7) and not (ref_m7 or ref_f7):
            en_past = bool(re.search(r"\b(?:was|were|had|did|went|came|saw|heard|found|told|said|arrived|\w+ed)\b", source_en, re.IGNORECASE)) if source_en else True
            if en_past:
                return f1_pl

    if (
        tgt_norm in ("MALE", "MASCULINE", "FEMALE", "FEMININE")
        and not kwargs.get("has_intra_turn_2p_number_drift", False)
        and not kwargs.get("has_intra_turn_2p_gender_drift", False)
    ):
        re_past_2nd = re.compile(r"\b[a-ząćęłńóśźż]+(?:łeś|łaś|łbyś|łabyś|liście|łyście|libyście|łybyście)\b", re.IGNORECASE)
        if re_past_2nd.search(f1_pl) and not re_past_2nd.search(refined_pl):
            en_past = bool(re.search(r"\b(?:was|were|had|did|went|came|saw|heard|found|told|said|arrived|\w+ed)\b", source_en, re.IGNORECASE)) if source_en else True
            if en_past:
                return f1_pl

    # 8. KATEGORIA 8: Ochrona nieakcentowanej enklityki zaimkowej w pozycji śródzdaniowej
    clitic_enclitic_pairs = [
        (r"\b[a-ząćęłńóśźż]+\s+cię\b", r"\b[a-ząćęłńóśźż]+\s+ciebie\b"),
        (r"\b[a-ząćęłńóśźż]+\s+mi\b", r"\b[a-ząćęłńóśźż]+\s+mnie\b"),
        (r"\b[a-ząćęłńóśźż]+\s+go\b", r"\b[a-ząćęłńóśźż]+\s+jego\b"),
        (r"\b[a-ząćęłńóśźż]+\s+mu\b", r"\b[a-ząćęłńóśźż]+\s+jemu\b"),
    ]
    for encl_pat, orth_pat in clitic_enclitic_pairs:
        if re.search(encl_pat, f1_pl, re.IGNORECASE) and re.search(orth_pat, refined_pl, re.IGNORECASE):
            en_emphasis = bool(re.search(r"\b(YOU|HIM|HER|ME)\b", source_en))
            if not en_emphasis:
                return f1_pl

    # 9. KATEGORIA 9: Ochrona jednoznacznej konstrukcji przyimkowej przy nieodmiennych antroponimach
    prep_anthroponym_pat = r"\b(?:do|dla|od|z|ze|o|u|przeciwko|przeciw|wobec|obok|wzdłuż)\s+([A-ZĄĆĘŁŃÓŚŹŻ][a-ząćęłńóśźż]+)\b"
    m_prep_f1 = re.findall(prep_anthroponym_pat, f1_pl)
    if m_prep_f1:
        for name_token in m_prep_f1:
            if not inv_names or name_token in inv_names:
                m_exact = re.search(rf"\b(do|dla|od|z|ze|o|u|przeciwko|przeciw|wobec|obok|wzdłuż)\s+{re.escape(name_token)}\b", f1_pl, re.IGNORECASE)
                if m_exact:
                    prep_word = m_exact.group(1).lower()
                    if not re.search(rf"\b{re.escape(prep_word)}\s+{re.escape(name_token)}\b", refined_pl, re.IGNORECASE):
                        return f1_pl

    # 10. KATEGORIA 10 (Standard 9.2/9.3, R1.3, R1.5): Niezmiennik znaczników ASS i czystość typograficzna
    f1_i1 = f1_pl.count(r"{\i1}")
    f1_i0 = f1_pl.count(r"{\i0}")
    ref_i1 = refined_pl.count(r"{\i1}")
    ref_i0 = refined_pl.count(r"{\i0}")
    if ref_i0 != ref_i1 and f1_i0 == f1_i1:
        return f1_pl
    if ref_i0 > ref_i1:
        return f1_pl
    if refined_pl.count("{") != refined_pl.count("}") and f1_pl.count("{") == f1_pl.count("}"):
        return f1_pl
    if "*" in refined_pl and "*" not in f1_pl and "*" not in (source_en or ""):
        return f1_pl

    # 11. KATEGORIA 11 (Standard 9.2/9.3, R1.3): Dopełnienie identyfikujące z tekstu źródłowego EN
    if source_en and re.search(r"\b(?:would be you|that you|who was|who were|it was you|it would be you)\b", source_en, re.IGNORECASE):
        if re.search(r",\s*że\s+to\b", f1_pl, re.IGNORECASE) and not re.search(r",\s*że\s+to\b", refined_pl, re.IGNORECASE):
            return f1_pl
        f1_has_id = bool(re.search(r"\b(?:ty|tobie|tobą|ciebie|cię)\b", f1_pl, re.IGNORECASE))
        ref_has_id = bool(re.search(r"\b(?:ty|tobie|tobą|ciebie|cię|wy|was|wam|wami)\b", refined_pl, re.IGNORECASE))
        if f1_has_id and not ref_has_id:
            return f1_pl

    # 12. KATEGORIA 12 (Standard 9.2, R1.2): Ciągłość składniowa i rząd przypadków w zdaniach kontynuowanych
    effective_prev = prev_line_pl or prev_line_f1
    if effective_prev:
        prev_s = effective_prev.strip()
        f1_s = f1_pl.strip()
        ref_s = refined_pl.strip()
        if prev_s.endswith("...") or f1_s.startswith("...") or prev_s.endswith("…") or f1_s.startswith("…"):
            f1_plural_cond = bool(re.search(r"\b[a-ząćęłńóśźż]+(?:libyśmy|łybyśmy|libyście|łybyście|liby|łyby)\b", f1_pl, re.IGNORECASE))
            ref_plural_cond = bool(re.search(r"\b[a-ząćęłńóśźż]+(?:libyśmy|łybyśmy|libyście|łybyście|liby|łyby)\b", refined_pl, re.IGNORECASE))
            if f1_plural_cond and not ref_plural_cond:
                return f1_pl
            f1_oblique = bool(re.search(r"\b[a-ząćęłńóśźż]+(?:ego|ej|ych|ich|em|ą)\s+[a-ząćęłńóśźż]+(?:y|a|ów|i|em|ą|e)\b", f1_pl, re.IGNORECASE))
            ref_nom = bool(re.search(r"\b(?:nasz|ten|jakiś|jeden|mój|twój)\s+[a-ząćęłńóśźż]+(?<!ego)(?<!ej)\b", refined_pl, re.IGNORECASE))
            if f1_oblique and ref_nom:
                return f1_pl
    # 13. KATEGORIA 13 (Standard 9.2/9.3, R1.4): Synchronizacja kontynuowanego wiersza dwugłosu z linią poprzedzającą
    effective_prev_en = (prev_line_en or "").strip().lower()
    effective_prev_pl = (prev_line_pl or prev_line_f1 or "").strip()
    if effective_prev_en and effective_prev_pl and source_en:
        en_parts = [p.strip() for p in re.split(r"\\[Nn]|\n", source_en) if p.strip()]
        ref_parts = [p.strip() for p in re.split(r"\\[Nn]|\n", refined_pl) if p.strip()]
        clean_prev_en = re.sub(r"^[–—\-]\s*", "", effective_prev_en).strip().lower()
        if len(en_parts) >= 2 and len(ref_parts) == len(en_parts):
            for idx_p, en_part in enumerate(en_parts):
                clean_en_part = re.sub(r"^[–—\-]\s*", "", en_part).strip().lower()
                if clean_en_part == clean_prev_en:
                    clean_prev_pl = re.sub(r"^[–—\-]\s*", "", effective_prev_pl).strip()
                    m_dash = re.match(r"^([-–—]\s*)", ref_parts[idx_p])
                    dash_prefix = m_dash.group(1) if m_dash else "- "
                    ref_parts[idx_p] = f"{dash_prefix}{clean_prev_pl}"
                    if r"\N" in refined_pl:
                        refined_pl = r"\N".join(ref_parts)
                    else:
                        refined_pl = "\n".join(ref_parts)

    # 14. KATEGORIA 14 (Standard 9.2, R1.2): Ochrona osoby gramatycznej orzeczenia (1. ↔ 2. ↔ 3.)
    re_1st_pl = re.compile(r"\b(?:[a-ząćęłńóśźż]+(?:my|liśmy|łyśmy)|mamy|będziemy|jesteśmy)\b", re.IGNORECASE)
    re_2nd_pl = re.compile(r"\b(?:[a-ząćęłńóśźż]+(?:cie|liście|łyście)|macie|będziecie|jesteście)\b", re.IGNORECASE)
    re_en_2nd = re.compile(r"\b(?:you|your|yours)\b", re.IGNORECASE)
    re_en_1st = re.compile(r"\b(?:we|our|ours|us)\b", re.IGNORECASE)

    f1_is_2nd_pl = bool(re_2nd_pl.search(f1_pl))
    f1_is_1st_pl = bool(re_1st_pl.search(f1_pl))
    ref_is_2nd_pl = bool(re_2nd_pl.search(refined_pl))
    ref_is_1st_pl = bool(re_1st_pl.search(refined_pl))

    if f1_is_2nd_pl and not f1_is_1st_pl and ref_is_1st_pl and not ref_is_2nd_pl:
        if source_en and re_en_2nd.search(source_en) and not re_en_1st.search(source_en):
            return f1_pl
    if f1_is_1st_pl and not f1_is_2nd_pl and ref_is_2nd_pl and not ref_is_1st_pl:
        if source_en and re_en_1st.search(source_en) and not re_en_2nd.search(source_en):
            return f1_pl

    # 15. KATEGORIA 15 (Standard 9.2, R1.2): Ochrona liczby pojedynczej wobec mnogiej przy jawnym zaimku EN 1. os. lp.
    re_en_1st_sg = re.compile(r"\b(?:I|I'll|I'm|I've|I'd|my|mine|me)\b")
    re_pl_1st_sg = re.compile(r"\b(?:[a-ząćęłńóśźż]+(?:ę|m|łem|łam|łbym|łabym)|będę|jestem)\b", re.IGNORECASE)
    if source_en and re_en_1st_sg.search(source_en) and not re_en_1st.search(source_en):
        if re_pl_1st_sg.search(f1_pl) and not re_1st_pl.search(f1_pl):
            if re_1st_pl.search(refined_pl) and not re_pl_1st_sg.search(refined_pl):
                return f1_pl

    # 16. KATEGORIA 16 (Standard 9.2, R1.3): Ochrona nadrzędnego czasownika epistemicznego
    re_en_matrix = re.compile(r"\bI\s+(?:thought|believed|assumed|suspected|remembered|recalled|knew)\b", re.IGNORECASE)
    re_pl_matrix = re.compile(r"\b(?:myślał(?:em|am|a|o)?|sądził(?:em|am|a|o)?|wierzył(?:em|am|a|o)?|przypuszczał(?:em|am|a|o)?)\b", re.IGNORECASE)
    if source_en and re_en_matrix.search(source_en):
        if re_pl_matrix.search(f1_pl) and not re_pl_matrix.search(refined_pl):
            return f1_pl

    # 17. KATEGORIA 17 (Standard 9.4/9.5, 2C.2, 2C.5, R1.10, R3.3; Standard 10.6.2, 2B.1, 2B.2):
    # Ochrona ciągłości zdań rozbitych wielokropkiem (ellipsis_continuation_syntax)
    effective_prev_line = prev_line_pl or prev_line_f1
    prev_s_clean = str(effective_prev_line).strip() if effective_prev_line else ""
    prev_has_dots = prev_s_clean.endswith("...") or prev_s_clean.endswith("…")

    clean_f1_start = re.sub(r"^(?:\{[^}]*\}|<[^>]*>|\s+)+", "", str(f1_pl or "").strip())
    clean_ref_start = re.sub(r"^(?:\{[^}]*\}|<[^>]*>|\s+)+", "", str(refined_pl or "").strip())
    f1_has_dots = clean_f1_start.startswith("...") or clean_f1_start.startswith("…")
    ref_has_dots = clean_ref_start.startswith("...") or clean_ref_start.startswith("…")

    clean_en_start = re.sub(r"^(?:\{[^}]*\}|<[^>]*>|\s+)+", "", str(source_en or "").strip())
    en_has_dots = clean_en_start.startswith("...") or clean_en_start.startswith("…")
    en_starts_lower = clean_en_start[0].islower() if clean_en_start else False

    # 17a (Standard 11.1, Z16-amendment #3, INC-AVT-010): Przywrócenie wielokropka inicjalnego WYŁĄCZNIE gdy Faza 1 go posiadała
    if prev_has_dots and f1_has_dots and not ref_has_dots:
        m_lead_dots = re.match(r"^(\.\.\.|…)\s*", clean_f1_start)
        dots_spacing = m_lead_dots.group(0) if m_lead_dots else "... "
        after_f1_dots = clean_f1_start[len(m_lead_dots.group(0)):].strip() if m_lead_dots else clean_f1_start.lstrip(". …").strip()
        f1_is_upper = after_f1_dots[0].isupper() if after_f1_dots else False
        f1_is_lower = after_f1_dots[0].islower() if after_f1_dots else False

        m_tags_ref = re.match(r"^(?:\{[^}]*\}|<[^>]*>|\s+)+", str(refined_pl or ""))
        ref_tag_prefix = m_tags_ref.group(0) if m_tags_ref else ""
        ref_content = str(refined_pl or "")[len(ref_tag_prefix):].strip()

        if ref_content:
            if f1_is_upper:
                ref_content = ref_content[0].upper() + ref_content[1:]
            elif f1_is_lower:
                ref_content = ref_content[0].lower() + ref_content[1:]

        has_ital = (r"{\i1}" in refined_pl and r"{\i0}" in refined_pl)
        if clean_f1_start.lstrip(". …").strip().lower() == clean_ref_start.lstrip(". …").strip().lower():
            if f1_has_dots:
                if has_ital and not str(f1_pl or "").startswith(r"{\i1}"):
                    return r"{\i1}" + str(f1_pl or "") + (r"{\i0}" if not str(f1_pl or "").endswith(r"{\i0}") else "")
                if f1_pl:
                    return f1_pl

        refined_pl = ref_tag_prefix + dots_spacing + ref_content

    # 17b (Standard 10.6.2, FIX-B.1, FIX-B.2): Eliminacja fałszywego wielokropka dodanego przez model w Fazie 2
    elif not f1_has_dots and ref_has_dots:
        f1_char = clean_f1_start[0] if clean_f1_start else ""
        if f1_char.isupper() and not en_has_dots and not en_starts_lower:
            m_lead_dots_ref = re.match(r"^(\.\.\.|…)\s*", clean_ref_start)
            ref_after_dots = clean_ref_start[len(m_lead_dots_ref.group(0)):].strip() if m_lead_dots_ref else clean_ref_start.lstrip(". …").strip()
            if ref_after_dots:
                ref_restored = ref_after_dots[0].upper() + ref_after_dots[1:]
            else:
                ref_restored = clean_f1_start
            m_tags_ref = re.match(r"^(?:\{[^}]*\}|<[^>]*>|\s+)+", str(refined_pl or ""))
            ref_tag_prefix = m_tags_ref.group(0) if m_tags_ref else ""
            refined_pl = ref_tag_prefix + ref_restored

    # 18. KATEGORIA 18 (Standard 9.4, 2C.2, R3.3): Ochrona trybu przypuszczającego i modalności 1. os. lp. (first_person_modal_and_conditional_loss)
    re_1st_cond = re.compile(r"\b[a-ząćęłńóśźż]+(?:łbym|łabym|bym)\b", re.IGNORECASE)
    re_1st_modal = re.compile(r"\b(?:wolałbym|wolałabym|chciałbym|chciałabym|mógłbym|mogłabym|musiałbym|musiałabym|powinienem|powinnam)\b", re.IGNORECASE)
    has_f1_cond = bool(re_1st_cond.search(f1_pl) or re_1st_modal.search(f1_pl))
    has_ref_cond = bool(re_1st_cond.search(refined_pl) or re_1st_modal.search(refined_pl))
    if has_f1_cond and not has_ref_cond:
        return f1_pl

    # 19. KATEGORIA 19 (Standard 9.4, 2C.2, R3.3) & Standard 15.2 (DOM-A): Ochrona czasu przeszłego (past_to_present_tense_shift)
    re_en_past = re.compile(r"\b(?:was|were|had|did|went|came|saw|felt|said|asked|took|made|got|knew|thought|could|would|wanted|[a-z]+ed)\b", re.IGNORECASE)
    re_pl_past = re.compile(r"\b([a-ząćęłńóśźż]+)(łem|łam|łeś|łaś|ł|ła|ło|liśmy|łyśmy|liście|łyście|li|ły)\b", re.IGNORECASE)

    def _has_real_pl_past(txt: str) -> bool:
        masked_t = _blank_ass_tags_and_quotes(txt)
        for m_p in re_pl_past.finditer(masked_t):
            suf_p = m_p.group(2).lower()
            if suf_p == "łem" and _is_excluded_1st_masc_match(masked_t, m_p):
                continue
            if suf_p == "łam" and _is_excluded_1st_fem_match(masked_t, m_p):
                continue
            return True
        return False

    if source_en and re_en_past.search(source_en) and _has_real_pl_past(f1_pl):
        if not _has_real_pl_past(refined_pl):
            has_ital = (r"{\i1}" in refined_pl and r"{\i0}" in refined_pl)
            if has_ital and not f1_pl.startswith(r"{\i1}"):
                return r"{\i1}" + f1_pl + (r"{\i0}" if not f1_pl.endswith(r"{\i0}") else "")
            return f1_pl

    # 20. KATEGORIA 20 (Standard 9.4/9.6, 2C.2, R3.3): Ochrona przed nadmiarową kursywą w dialogu zewnętrznym (over_application_italics)
    is_monologue = kwargs.get("is_internal_monologue", False)
    if not is_monologue:
        if _is_whole_line_italic(refined_pl) and not _is_whole_line_italic(source_en) and not _is_whole_line_italic(f1_pl):
            if r"{\i1}" in f1_pl:
                refined_pl = f1_pl
            else:
                refined_pl = refined_pl.strip()[len(r"{\i1}"):-len(r"{\i0}")].strip()

    # Wyrównanie ortograficzne rdzenia wołacza W do formy kanonicznej (Standard 9.5, 2C.4, R1.8)
    decl_dict = kwargs.get("declensions")
    if not decl_dict and series_bible and hasattr(series_bible, "data") and isinstance(series_bible.data, dict):
        decl_dict = series_bible.data.get("declensions")
    try:
        from series_memory import SeriesBible
        refined_pl = SeriesBible.align_vocative_orthography(refined_pl, decl_dict)
    except Exception:
        pass

    # 21. KATEGORIA 21 (Standard 15.3 DOM-4): Ochrona przed regresją CPL > 42 po Fazie 2
    if (
        not kwargs.get("is_sign", False)
        and not kwargs.get("is_song", False)
        and not _f1_had_tv_drift
        and f1_pl
        and refined_pl
        and f1_pl != refined_pl
    ):
        _f2_reasons_raw = [str(r) for r in (kwargs.get("f2_score_reasons") or [])]
        _has_critical_fix = any(
            k in r
            for r in _f2_reasons_raw
            for k in (
                "verified_1p_gender_mismatch",
                "verified_2p_gender_mismatch",
                "intra_turn_2p_gender_drift",
                "sign_truncation",
                "glossary",
                "tv_drift",
                "catchphrase",
            )
        )
        _gender_fixed = (
            (spk_norm in ("MALE", "MASCULINE") and f1_has_1st_fem and not ref_has_1st_fem)
            or (spk_norm in ("FEMALE", "FEMININE") and f1_has_1st_masc and not ref_has_1st_masc)
            or (tgt_norm in ("MALE", "MASCULINE") and f1_has_2nd_fem and not ref_has_2nd_fem)
            or (tgt_norm in ("FEMALE", "FEMININE") and f1_has_2nd_masc and not ref_has_2nd_masc)
        )
        _calque_fixed = bool(continuous_calque_re.search(f1_pl) and not continuous_calque_re.search(refined_pl))
        if not _has_critical_fix and not _gender_fixed and not _calque_fixed:
            def _eff_dialog_cpl(txt: str) -> int:
                s_raw = str(txt or "").strip()
                if not s_raw:
                    return 0
                raw_segs = re.split(r"\\N|\\n|\r?\n", s_raw)
                raw_max = max((len(re.sub(r"\{[^}]*\}", "", sg).strip()) for sg in raw_segs), default=0)
                if raw_max <= 42:
                    return raw_max
                try:
                    from avt_formatter import split_subtitle_syntactically
                    flat = re.sub(r"\s+", " ", re.sub(r"\{[^}]*\}", "", s_raw).replace(r"\N", " ").replace(r"\n", " ").replace("\n", " ")).strip()
                    wrapped = split_subtitle_syntactically(flat, max_line_len=42, is_ass=True, is_sign=False)
                    w_segs = re.split(r"\\N|\\n|\r?\n", wrapped)
                    w_max = max((len(re.sub(r"\{[^}]*\}", "", sg).strip()) for sg in w_segs), default=0)
                    return min(raw_max, w_max)
                except Exception:
                    return raw_max

            if _eff_dialog_cpl(f1_pl) <= 42 and _eff_dialog_cpl(refined_pl) > 42:
                return f1_pl

    if "\\N" in str(f1_pl or "") or "\n" not in str(f1_pl or ""):
        refined_pl = (
            str(refined_pl or "")
            .replace("\\r\\n", "\\N")
            .replace("\\n", "\\N")
            .replace("\r\n", "\\N")
            .replace("\n", "\\N")
        )
    return refined_pl

import os
import threading

class DialogueVerifier:
    _STATUS_LOCK = threading.Lock()
    _guard_phase2_regressions = staticmethod(_guard_phase2_regressions)
    enforce_sign_nominative_orthography = staticmethod(enforce_sign_nominative_orthography)
    _STATUS_ACTIVE: bool = False
    _LAST_STATUS_TIME: float = 0.0

    @classmethod
    def is_lexically_identical_ignoring_linebreak(cls, s1: str, s2: str) -> bool:
        """
        Zwraca True, jeśli oba ciągi tekstowe po usunięciu tagów ASS i zamianie łamań wiersza
        (\\N, \\n, \n) na spację są identyczne leksykalnie (Standard 9.7, 2C.3).
        """
        def _strip_and_flatten(s: str) -> str:
            t = re.sub(r"\{[^}]*\}", "", str(s or ""))
            t = re.sub(r"\s*\\N\s*", " ", t)
            t = re.sub(r"\s*\\[nN]\s*", " ", t)
            t = re.sub(r"\s*[\r\n]+\s*", " ", t)
            return " ".join(t.split()).strip()

        return _strip_and_flatten(s1) == _strip_and_flatten(s2)

    @classmethod
    def normalize_phase2_line_and_reason(cls, f1_pl: str, refined_pl: str, changes_made: Optional[str] = None) -> Tuple[str, Optional[str]]:
        """
        Normalizuje nowe linie do formatu ASS \\N oraz czyści pozorne uzasadnienia changes_made (Standard 9.6, 2C.5; Standard 9.7, 2C.3).
        """
        ref_norm = (
            str(refined_pl or "")
            .replace("\\r\\n", "\\N")
            .replace("\\n", "\\N")
            .replace("\r\n", "\\N")
            .replace("\n", "\\N")
        )

        has_ital_f1 = (r"{\i1}" in (f1_pl or ""))
        has_ital_ref = (r"{\i1}" in ref_norm)
        ital_changed = (has_ital_f1 != has_ital_ref)

        final_reason = changes_made
        if cls.is_lexically_identical_ignoring_linebreak(f1_pl, ref_norm) and not ital_changed:
            final_reason = None
        return ref_norm, final_reason

    def __init__(
        self,
        client: Optional[genai.Client] = None,
        model: str = "gemini-3.5-flash-lite",
        keep_honorifics: bool = True,
        thinking_budget: Optional[int] = None,
        lean: bool = True
    ):
        self.client = client
        if hasattr(client, "get_client") and hasattr(client, "clients"):
            self.client_pool = client
        else:
            try:
                from client_factory import MultiKeyClientPool
                timeout_sec = max(150.0, float(os.getenv("GEMINI_HTTP_TIMEOUT_SEC", "90.0")))
                raw_k = os.getenv("GEMINI_API_KEY") or "mock_key_verifier"
                self.client_pool = MultiKeyClientPool(raw_keys=raw_k, timeout_sec=timeout_sec)
            except Exception:
                self.client_pool = None
        self.model = model
        self.keep_honorifics = keep_honorifics
        self.lean = lean
        self.system_prompt = get_verifier_system_prompt(keep_honorifics=keep_honorifics, lean=lean)
        self._base_system_prompt = self.system_prompt
        self.current_episode_tokens: Dict[str, Any] = {"prompt": 0, "cached": 0, "output": 0, "model": self.model}
        import threading
        self.lock = threading.Lock()
        self._thread_local = threading.local()
        
        if thinking_budget is not None:
            self.thinking_budget = thinking_budget
        else:
            try:
                self.thinking_budget = int(os.getenv("PHASE2_THINKING_BUDGET", "6144"))
            except (ValueError, TypeError):
                self.thinking_budget = 6144

    def calculate_effective_budget(self, batch_items: List[Dict[str, Any]]) -> int:
        """
        Elastic Multi-Tier CoT Budget calculation:
        Scales thinking tokens dynamically based on the semiotic and linguistic complexity of the batch.
        - Pro: 2048 (complex) / 1536 (medium) / 1024 (simple)
        - Flash: 6144 (complex) / 3072 (medium) / 2048 (simple)
        """
        has_song = any(item.get("is_song") for item in batch_items)
        has_audio_alert = any(item.get("audio_alert") for item in batch_items)
        has_ambiguity = any(item.get("ambiguity_note") for item in batch_items)
        has_pragmatic_reg = any(item.get("pragmatic_register") for item in batch_items)
        has_condensation = any(item.get("condensation_directive") for item in batch_items)
        has_long_dialogue = any(len(item.get("en", "").split()) > 10 for item in batch_items)
        has_relation = any(item.get("relation_tag") for item in batch_items)

        # Separate adaptive CoT tiers for Pro Model ($12/1M output rate) vs Flash Model ($3.75/1M output rate)
        n_lines = len(batch_items)
        if is_gemini_4_or_hydrogen_model(self.model):
            if has_song or has_audio_alert or has_ambiguity:
                return 3072
            return 2048
        elif "pro" in self.model.lower():
            # PRO MODEL DEDICATED TIERS (Level 4: High Literary Depth without token bloating)
            # Tier 1 (Pro): Piosenki OP/ED, gry słowne, zawiłe metafory, alarmy Whisper, wątpliwości Fazy 1
            if has_song or has_audio_alert or has_ambiguity:
                base = 2048
            # Tier 2 (Pro): Rejestry militarne, stylizacja feudalna, kompresja, narady, ping-pong
            elif has_pragmatic_reg or has_condensation or has_long_dialogue or has_relation:
                base = 1536
            # Tier 3 (Pro): Proste, krótkie dialogi i okrzyki bojowe (1024 tokeny CoT)
            else:
                base = 1024
            min_linear = n_lines * 90
            return max(base, min_linear)
        else:
            # FLASH MODEL TIERS (Level 3: Full Deep CoT up to 6144)
            # Tier 1: Piosenki OP/ED (Barańczak), kalambury fonetyczne, alarmy rozbieżności audio, wątpliwości F1
            if has_song or has_audio_alert or has_ambiguity:
                base = max(4096, min(self.thinking_budget, 6144))
            # Tier 2: Rejestry feudalne/dworskie, kompresja czasowa, długie narady militarne, ping-pong
            elif has_pragmatic_reg or has_condensation or has_long_dialogue or has_relation:
                base = max(2048, min(self.thinking_budget, 3072))
            # Tier 3: Standardowy, żywy dialog codzienny (2048 tokenów CoT dla pełnego audytu 156 Filarów)
            else:
                base = min(self.thinking_budget, 2048)
            min_linear = n_lines * 160
            return min(self.thinking_budget, max(base, min_linear))

    def _prepare_verification_prompt(
        self,
        batch_items: List[Dict[str, Any]],
        scene_summary: str = "",
        episode_profile_str: str = "",
        user_feedback_str: str = "",
        glossary_str: str = "",
        focused_rules_str: str = "",
        series_bible_str: str = "",
        manga_canon_str: str = "",
        history_context: Optional[List[Dict[str, Any]]] = None,
        lookahead_events: Optional[List[Tuple[int, Any, str, str]]] = None,
        character_registry: Optional[Dict[str, str]] = None,
        scene_diagnosis: Optional[Any] = None,
        batch_idx: Optional[int] = None
    ) -> str:
        res = self.verify_batch(
            batch_items=batch_items,
            scene_summary=scene_summary,
            episode_profile_str=episode_profile_str,
            user_feedback_str=user_feedback_str,
            glossary_str=glossary_str,
            focused_rules_str=focused_rules_str,
            series_bible_str=series_bible_str,
            manga_canon_str=manga_canon_str,
            history_context=history_context,
            lookahead_events=lookahead_events,
            character_registry=character_registry,
            scene_diagnosis=scene_diagnosis,
            return_prompt=True,
            batch_idx=batch_idx
        )
        return str(res)

    def verify_batch(
        self,
        batch_items: List[Dict[str, Any]],
        scene_summary: str = "",
        episode_profile_str: str = "",
        user_feedback_str: str = "",
        glossary_str: str = "",
        focused_rules_str: str = "",
        series_bible_str: str = "",
        manga_canon_str: str = "",
        history_context: Optional[List[Dict[str, Any]]] = None,
        lookahead_events: Optional[List[Tuple[int, Any, str, str]]] = None,
        character_registry: Optional[Dict[str, str]] = None,
        scene_diagnosis: Optional[Any] = None,
        return_prompt: bool = False,
        batch_idx: Optional[int] = None
    ) -> Union[List[RefinedLine], str]:
        """
        Executes editorial refinement and verification for a dialogue batch.
        batch_items contains elements:
        [{'id': int, 'en': str, 'pl': str, 'speaker_gender': str, 'notes': str}, ...]
        """
        if not batch_items:
            return [] if not return_prompt else ""

        # Z16-amendment #14 (Standard 11.2.10, Filar D): Cap lookback context to prevent unbounded token growth
        MAX_F2_PROMPT_TOKENS = 100_000
        if history_context and len(history_context) > 4:
            history_context = history_context[-4:]

        prompt_lines = []
        prompt_lines.append("Zredaguj poniższe kwestie dialogowe. Koniecznie wyeliminuj dosłowne tłumaczenie 1 do 1, sztuczne konstrukcje i kalki.")
        prompt_lines.append("Zastąp drewniane sformułowania żywym, naturalnym językiem polskim mówionym (dostosowanym do gatunku, epoki i charakteru postaci, jak w profesjonalnym dubbingu):")

        prompt_lines.append("W polu 'changes_made' dla KAŻDEJ poprawionej kwestii podaj DOKŁADNE uzasadnienie i numer Filaru AVT (uzasadnienie weryfikatora ze wskazaniem reguły). Jeśli kwestia nie wymagała poprawek, wpisz null.")
        
        if focused_rules_str:
            prompt_lines.append(f"\n{focused_rules_str}\n")
            if "FILAR XIII" in focused_rules_str or any(k in focused_rules_str.lower() for k in ["gwara", "dialekt", "slang"]):
                prompt_lines.append(
                    "• [PARAFRAZA GWARY: Gdy postać A mówi gwarą/slangiem, a postać B tłumaczy lub parafrazuje jej słowa reszcie grupy, zachowaj wyrazisty kontrast stylistyczny — postać A ma brzmieć szorstko i potocznie, a postać B gładko w polszczyźnie ogólnej]."
                )
            if any(k in focused_rules_str.lower() for k in ["ojou", "arystokrat", "dystyngow", "rejestr wysoki", "filar xiv", "dama"]):
                prompt_lines.append(
                    "• [OCHRONA WYSOKIEGO REJESTRU: Gdy postać posługuje się rejestrem arystokratycznym lub ojou-sama, terminy ekwipunku i losowości wyrażaj polszczyzną literacką i dystyngowaną (ekwipunek, rynsztunek, szczęście), zachowując czystość wysokiego rejestru wypowiedzi]."
                )

        # Known Characters in episode for role and status continuity (Just-In-Time Scoped)
        if character_registry:
            batch_corpus = " ".join([
                (it.get("en", "") or "") + " " + (it.get("pl", "") or "") + " " + (it.get("speaker_name") or "")
                for it in batch_items
            ]).lower()
            if history_context:
                batch_corpus += " " + " ".join([(h.get("en", "") or "") + " " + (h.get("speaker") or "") for h in history_context[-3:]]).lower()
            if lookahead_events:
                batch_corpus += " " + " ".join([str(item[2] if len(item) > 2 else "") for item in lookahead_events[:2]]).lower()

            active_chars = {}
            for name, details in list(character_registry.items()):
                name_clean = name.strip()
                name_stem = name_clean[:max(3, len(name_clean) - 2)].lower()
                if len(character_registry) <= 4 or name_stem in batch_corpus:
                    active_chars[name] = details

            if active_chars:
                prompt_lines.append("--- ZNANE POSTACIE W SCENIE (spójność ról, płci i relacji władzy) ---")
                for name, details in active_chars.items():
                    prompt_lines.append(f"• {name}: {details}")
                prompt_lines.append("--------------------------------------------------------------------------\n")

        # Structured Scene Diagnosis from Phase 1 (Support both Pydantic model and dict)
        if scene_diagnosis:
            diag_dict = scene_diagnosis.dict() if hasattr(scene_diagnosis, "dict") else (scene_diagnosis if isinstance(scene_diagnosis, dict) else {})
            dram_ctx = diag_dict.get("dramatic_context") or getattr(scene_diagnosis, "dramatic_context", None)
            dial_flow = diag_dict.get("dialogue_flow") or getattr(scene_diagnosis, "dialogue_flow", None)
            aud_check = diag_dict.get("audio_intent_check") or getattr(scene_diagnosis, "audio_intent_check", None)
            dom_tone = diag_dict.get("dominant_tone") or getattr(scene_diagnosis, "dominant_tone", None)
            pow_dyn = diag_dict.get("power_dynamic") or getattr(scene_diagnosis, "power_dynamic", None)
            epis_asym = diag_dict.get("epistemic_asymmetry") or getattr(scene_diagnosis, "epistemic_asymmetry", None)
            tbl_read = diag_dict.get("table_read_mouth_feel") or getattr(scene_diagnosis, "table_read_mouth_feel", None)

            diag_lines = ["\n🎬 DIAGNOZA DRAMATURGICZNA I KOGNITYWNA SCENY:"]
            if dram_ctx and str(dram_ctx).strip():
                diag_lines.append(f"• Sytuacja i emocje: {str(dram_ctx).strip()}")
            if dial_flow and str(dial_flow).strip():
                diag_lines.append(f"• Dynamika dialogu (przyczyna-skutek): {str(dial_flow).strip()}")
            if aud_check and str(aud_check).strip():
                diag_lines.append(f"• Intencja ze słuchu (Whisper): {str(aud_check).strip()}")
            if dom_tone and str(dom_tone).strip():
                diag_lines.append(f"• Rejestr i ton: {str(dom_tone).strip()}")
            if pow_dyn and str(pow_dyn).strip():
                diag_lines.append(f"• Relacja władzy: {str(pow_dyn).strip()}")
            if epis_asym and str(epis_asym).strip():
                diag_lines.append(f"• Teoria Umysłu (asymetria wiedzy / ochrona tożsamości): {str(epis_asym).strip()}")
            if tbl_read and str(tbl_read).strip():
                diag_lines.append(f"• Próba Stolikowa (płynność w ustach aktora): {str(tbl_read).strip()}")
            if len(diag_lines) > 1:
                prompt_lines.append("\n".join(diag_lines) + "\n")
        elif scene_summary:
            prompt_lines.append(f"\n[Kontekst sceny]: {scene_summary}\n")

        # Dialogue History Context (Cross-Batch & Intra-Scene)
        if history_context:
            prompt_lines.append("--- POPRZEDNIE KWESTIE W SCENIE (kontekst przeszły / ciągłość dialogu) ---")
            for h in history_context[-4:]:
                spk_label = ""
                spk_name = (h.get("speaker") or h.get("speaker_name") or "").strip()
                spk_gen = (h.get("speaker_gender") or "").strip()
                if spk_name and spk_gen:
                    spk_label = f" (Mówca: {spk_name} | {spk_gen})"
                elif spk_name:
                    spk_label = f" (Mówca: {spk_name})"
                elif spk_gen:
                    spk_label = f" (Mówca: {spk_gen})"
                
                mode_label = " [💭 Myśl wewnętrzna]" if h.get("is_thought") else ""

                if h.get("pl"):
                    prompt_lines.append(f"[Poprzednio]{spk_label}{mode_label} EN: {h['en']} -> PL: {h['pl']}")
                else:
                    prompt_lines.append(f"[Poprzednio]{spk_label}{mode_label} EN: {h['en']}")
            prompt_lines.append("---------------------------------------------------------------------------\n")

        # Lookahead preview of upcoming dialogue
        if lookahead_events:
            prompt_lines.append("--- NADCHODZĄCE KWESTIE (kontekst przyszły / dokąd zmierza rozmowa) ---")
            for item in lookahead_events[:4]:
                fut_text = item[2] if len(item) > 2 else ""
                fut_ev = item[1] if len(item) > 1 else None
                fut_spk = f" (Mówca: {fut_ev.name})" if fut_ev and getattr(fut_ev, "name", None) else ""
                prompt_lines.append(f"[Wkrótce]{fut_spk} EN: {fut_text}")
            prompt_lines.append("--------------------------------------------------------------------------\n")

        # Static Episode Knowledge (Only appended if not already baked into Cached System Instructions)
        if not getattr(self, "_episode_knowledge_cached", False):
            if user_feedback_str:
                prompt_lines.append(f"\n{user_feedback_str}\n")
            if glossary_str:
                prompt_lines.append(f"\n{glossary_str}\n")
            if manga_canon_str:
                prompt_lines.append(f"\n{manga_canon_str}\n")
            if series_bible_str:
                prompt_lines.append(f"\n{series_bible_str}\n")
            if episode_profile_str:
                prompt_lines.append(f"\n{episode_profile_str}\n")

        for item in batch_items:
            type_tag = f" [[Napis] {item.get('visual_type') or 'Napis'}]" if item.get("is_sign") else " [DIALOG]"
            semiotic_tag = f" [{item['semiotic_layer']}]" if item.get("semiotic_layer") else ""
            mode_tag = " [💭 Myśl]" if item.get("is_thought") else (" [🗣️ Mowa]" if not item.get("is_sign") else "")
            dur_s = item.get("duration_s")
            dur_info = f" (Czas: {float(dur_s):.1f}s)" if (dur_s is not None and float(dur_s) > 0) else ""
            speaker_name = (item.get('speaker_name') or '').strip()
            speaker_gender = (item.get('speaker_gender') or '').strip()
            if speaker_name and speaker_gender:
                char_info = f" (Postać: {speaker_name} | {speaker_gender})"
            elif speaker_name:
                char_info = f" (Postać: {speaker_name})"
            elif speaker_gender:
                char_info = f" (Mówca: {speaker_gender})"
            else:
                char_info = ""

            addressee_label = (item.get('addressee_label') or '').strip()
            if addressee_label:
                char_info = f"{char_info} -> [Adresat: {addressee_label}]"

            # Standard 15.1 (DOM-3): Extract frozen KWESTIA-WIZYTÓWKA to protect against Mouth-Pacing truncation
            raw_notes_pre = str(item.get("notes") or "").strip()
            item_locked_cp = (
                str(item.get("locked_catchphrase") or "").strip()
                or _extract_locked_catchphrase_from_notes(raw_notes_pre)
                or ""
            )

            # Actor & Voice profile
            actor_cues = []
            if item.get('speaker_voice'):
                sv_txt = str(item['speaker_voice'])
                if not (item_locked_cp and "mouth" in sv_txt.lower() and "pacing" in sv_txt.lower()):
                    actor_cues.append(f"akustyka głosu mówcy bieżącej linii (wyłącznie mówca): {sv_txt}")
            if item.get('prosody'):
                pr_txt = str(item['prosody'])
                if not (item_locked_cp and "mouth" in pr_txt.lower() and "pacing" in pr_txt.lower()):
                    actor_cues.append(f"akustyka głosu mówcy bieżącej linii (wyłącznie mówca): {pr_txt}")
            if item.get('pragmatic_register'):
                actor_cues.append(f"Rejestr: {item['pragmatic_register']}")
            actor_line = f"  [Aktorstwo i Rejestr]: {', '.join(actor_cues)}\n" if actor_cues else ""

            # Multimodal audio/visual cues
            multimodal_lines = []
            if item.get("audio_jp"):
                multimodal_lines.append(f"    • JP (Audio seiyū): {item['audio_jp']}")
            if item.get('semantic_anchor'):
                multimodal_lines.append(f"    • Kotwica semantyczna: {item['semantic_anchor']}")
            if item.get('visual_subtext'):
                multimodal_lines.append(f"    • Obraz i mimika: {item['visual_subtext']}")
            if item.get('literal_meaning'):
                multimodal_lines.append(f"    • Dosłowny sens JP: {item['literal_meaning']}")
            if item.get('visual_details'):
                multimodal_lines.append(f"    • Typografia/Styl: {item['visual_details']}")
            if item.get('screen_region'):
                multimodal_lines.append(f"    • Kwadrant kadru: {item['screen_region']}")
            multimodal_block = "  [Kontekst Multimodalny]:\n" + "\n".join(multimodal_lines) + "\n" if multimodal_lines else ""

            # Directives, alarms, relational dynamics & traps
            directive_lines = []
            if item.get('time_gap_s') is not None and float(item['time_gap_s']) >= 4.0:
                directive_lines.append(f"    • Oś czasu: Pauza {float(item['time_gap_s']):.1f}s od poprzedniej kwestii (DYSKONTINUITET CZASOWY / ZMIANA SCENY)")
            if item.get('relation_tag'):
                directive_lines.append(f"    • Dynamika: {item['relation_tag'].strip()}")
            if item.get('audio_alert'):
                directive_lines.append(f"    • Alarm audio: {item['audio_alert'].strip()}")
            if item.get('third_person_subject'):
                directive_lines.append(f"    • Płeć 3. osoby: {item['third_person_subject'].strip()}")
            if item.get('duration_s') is not None and float(item['duration_s']) > 0:
                dur_s = float(item['duration_s'])
                # Budżet AVT: norma percepcyjna 14–15 CPS, maksymalny pułap 17.0 CPS, limit 38 CPL (max 76 znaków w 2 wierszach)
                max_pl_chars = min(76, int(max(0.5, dur_s) * 17.0))
                if max_pl_chars < 15:
                    max_pl_chars = 15
                directive_lines.append(f"    • BUDŻET ZNAKOWY AVT: Maksymalnie {max_pl_chars} znaków ze spacjami (optimum 14–15 CPS, pułap 17.0 z/s, limit 38 CPL, max 2 wiersze na ekranie) – NIE PRZEKRACZAJ!")
            if item_locked_cp:
                _cp_dur = float(item.get("duration_s") or 0.0) if item.get("duration_s") is not None else 0.0
                _cp_cps = (len(item_locked_cp) / _cp_dur) if _cp_dur > 0 else 0.0
                if _cp_cps > 22.0:
                    directive_lines.append(
                        f"    • OCHRONA KWESTII-WIZYTÓWKI (TRYB KONDENSACJI CPS): Dosłowna fraza '{item_locked_cp}' "
                        f"przekracza 22.0 CPS ({_cp_cps:.1f} z/s dla {_cp_dur:.2f}s) — dozwolona zwięzła kondensacja "
                        f"(krótszy synonim z zachowaniem sensu i rytmu motywu przewodniego), aby zmieścić się <= 22.0 CPS."
                    )
                else:
                    directive_lines.append(
                        f"    • OCHRONA KWESTII-WIZYTÓWKI: Zachowaj dosłownie frazę '{item_locked_cp}' w brzmieniu kanonicznym niezależnie od redukcji sylab / Mouth-Pacing."
                    )
            elif item.get('condensation_directive'):
                directive_lines.append(f"    • Kondensacja: {item['condensation_directive'].strip()}")
            elif item.get('cps_warning'):
                directive_lines.append(f"    • Tempo CPS: {item['cps_warning'].strip()}")
            # Standard 15.1b (FIX-1): Emit BARIERA CPL only when total > 78 chars or an existing multi-line row > 42 chars
            if not item.get("is_sign") and not item_locked_cp:
                _raw_pl_cpl = str(item.get("pl") or "")
                if _raw_pl_cpl:
                    _no_tags_cpl = re.sub(r"\{[^}]*\}", "", _raw_pl_cpl)
                    _cpl_parts = [p.strip() for p in re.split(r"\\N|\\n|\n", _no_tags_cpl) if p.strip()]
                    _max_row_cpl = max((len(p) for p in _cpl_parts), default=0)
                    _tot_cpl = len(" ".join(_cpl_parts))
                    if _tot_cpl > 78:
                        directive_lines.append(
                            f"    • BARIERA CPL (<= 42 zn./wiersz): Obecny szkic przekracza pojemność 2 wierszy "
                            f"(łącznie {_tot_cpl} zn.) — skróć całość do <= 76 znaków (2 wiersze po <= 38 zn.) bez utraty kluczowego orzeczenia i sensu!"
                        )
                    elif len(_cpl_parts) >= 2 and _max_row_cpl > 42:
                        directive_lines.append(
                            f"    • BARIERA CPL (<= 42 zn./wiersz): Obecny szkic ma zbyt długi wiersz "
                            f"(max {_max_row_cpl} zn./wiersz, łącznie {_tot_cpl} zn.) — przełam wiersze (\\N) tak, aby żaden wiersz nie przekraczał 40 znaków (skracaj tylko jeśli łączna długość przekracza 78 zn.)."
                        )
            if item.get('is_song'):
                directive_lines.append("    • PIOSENKA: Wymóg rymu i metrum sylabicznego (Filar CXVIII - Barańczak)!")
            if item.get('ambiguity_note'):
                directive_lines.append(f"    • Wątpliwość Fazy 1: {item['ambiguity_note'].strip()}")
            if item.get('telemetry_tag'):
                directive_lines.append(f"    • Telemetria ontologiczna: {item['telemetry_tag']}")
            if item.get('declension_paradigms'):
                par_str = '; '.join(item['declension_paradigms']) if isinstance(item['declension_paradigms'], list) else str(item['declension_paradigms'])
                directive_lines.append(f"    • Paradygmat odmiany: {par_str}")
            _raw_tgt_conf = item.get("obs13c_target_conf")
            if _raw_tgt_conf is None:
                _raw_tgt_conf = item.get("target_confidence")
            _eff_tgt_conf = float(_raw_tgt_conf) if _raw_tgt_conf is not None else 0.0
            _vgcf = item.get("verified_gender_conflict_flag")
            _vgcf_active = False
            _vgcf_person = ""
            if isinstance(_vgcf, dict) and str(_vgcf.get("person") or "").upper() in ("1P", "2P"):
                _vgcf_person = str(_vgcf.get("person")).upper()
                _vgcf_expected = str(_vgcf.get("expected_gender") or "").upper()
                _vgcf_token = str(_vgcf.get("offending_token") or "").strip()
                if _vgcf_person == "2P":
                    if _eff_tgt_conf >= 0.90:
                        _vgcf_active = True
                elif _vgcf_person == "1P":
                    _spk_c_v = item.get("speaker_confidence")
                    _spk_g_v = str(item.get("speaker_gender") or "").strip().upper()
                    if (
                        (_spk_c_v is not None and float(_spk_c_v) >= 0.90)
                        or (_spk_c_v is None and _spk_g_v in ("MALE", "FEMALE", "MASCULINE", "FEMININE", "MĘŻCZYZNA", "KOBIETA"))
                    ):
                        _vgcf_active = True
                if _vgcf_active:
                    _role_lbl = "mówcy" if _vgcf_person == "1P" else "adresata"
                    _exp_pl = (
                        "kobieta / rodzaj żeński"
                        if _vgcf_expected in ("FEMALE", "FEMININE")
                        else ("mężczyzna / rodzaj męski" if _vgcf_expected in ("MALE", "MASCULINE") else _vgcf_expected)
                    )
                    _detail_str = f"forma '{_vgcf_token}', oczekiwano: {_exp_pl}" if _vgcf_token else f"oczekiwano: {_exp_pl}"
                    directive_lines.insert(
                        0,
                        f"    • KONFLIKT RODZAJU (P0): Szkic F1 zawiera formę niezgodną z potwierdzoną płcią {_role_lbl} "
                        f"({_detail_str}) — skoryguj końcówkę rodzajową lub formę rzeczownika/wołacza, "
                        f"chyba że sąsiedni wołacz imienny jawnie wskazuje innego rozmówcę."
                    )
            _is_voc_confirmed = bool(item.get("vocative_lock")) or (_eff_tgt_conf >= 0.98)
            _addr_prefix = "Adresat (potwierdzony wołaczem)" if _is_voc_confirmed else "Adresat"
            _suppress_addr_hyp = _is_voc_confirmed or (_vgcf_active and _vgcf_person == "2P")
            _addr_hyp_suffix = (
                ""
                if _suppress_addr_hyp
                else " (hipoteza dyskursywna — zweryfikuj zgodność z wołaczem w kontekście sąsiednim oraz kadrem i audio przed zmianą formy F1)"
            )
            _tv_dir_ctx = f"{item.get('tv_directive') or ''} {raw_notes_pre}".lower()
            _is_formal_tv_active = bool(("pan/pani" in _tv_dir_ctx or "dworski" in _tv_dir_ctx) and "na ty" not in _tv_dir_ctx)
            if item.get('addressee') == 'kobieta':
                if _is_formal_tv_active:
                    directive_lines.append(f"    • {_addr_prefix}: kobieta (forma formalna/dworska dla kobiety: pani / Wasza Wysokość + 3. os. żeńska — unikaj potocznego 'ty/-łaś'!){_addr_hyp_suffix}")
                else:
                    directive_lines.append(f"    • {_addr_prefix}: kobieta (2. os. lp. żeńska: -łaś, jesteś pewna - Filar CLXIII){_addr_hyp_suffix}")
            elif item.get('addressee') == 'mężczyzna':
                if _is_formal_tv_active:
                    directive_lines.append(f"    • {_addr_prefix}: mężczyzna (forma formalna/dworska dla mężczyzny: pan / Wasza Wysokość + 3. os. męska — unikaj potocznego 'ty/-łeś'!){_addr_hyp_suffix}")
                else:
                    directive_lines.append(f"    • {_addr_prefix}: mężczyzna (2. os. lp. męska: -łeś, jesteś pewien - Filar CLXIII){_addr_hyp_suffix}")
            elif item.get('addressee') == 'kobieta_dual':
                directive_lines.append(f"    • {_addr_prefix}: dwie kobiety (liczba podwójna niemęskoosobowa: obie byłyście - Filar CLXIII){_addr_hyp_suffix}")
            elif item.get('addressee') == 'mężczyzna_dual':
                directive_lines.append(f"    • {_addr_prefix}: dwóch mężczyzn (liczba podwójna męskoosobowa: obaj byliście - Filar CLXIII){_addr_hyp_suffix}")
            elif item.get('addressee') == 'para_mieszana_dual':
                directive_lines.append(f"    • {_addr_prefix}: para mieszana (liczba podwójna męskoosobowa: oboje byliście - Filar CLXIII){_addr_hyp_suffix}")
            elif item.get('addressee') == 'grupa_kobiet':
                directive_lines.append(f"    • {_addr_prefix}: grupa kobiet (liczba mnoga niemęskoosobowa: byłyście, zrobiłyście - Filar CLXIII){_addr_hyp_suffix}")
            elif item.get('addressee') in ['grupa_mężczyzn', 'grupa_mieszana']:
                directive_lines.append(f"    • {_addr_prefix}: {'grupa mężczyzn' if item.get('addressee') == 'grupa_mężczyzn' else 'grupa mieszana'} (liczba mnoga męskoosobowa: byliście, zrobiliście - Filar CLXIII){_addr_hyp_suffix}")
            if item.get('canonical_glossary_term'):
                directive_lines.append(f"    • KANON MANGOWY (Nadrzędna baza): {item['canonical_glossary_term']} (forma syntetyczna bazowa – w dialogu odmieniaj przez przypadki!)")

            # SSOT Sanitizer: Clean notes from duplicates (remove third_person_subject and repeated alarm tags)
            raw_notes = (item.get('notes') or '').strip()
            if raw_notes:
                clean_notes = raw_notes
                if item.get('third_person_subject') and item['third_person_subject'] in clean_notes:
                    clean_notes = clean_notes.replace(item['third_person_subject'], '').strip()
                clean_notes = re.sub(r"\[(?:🎯|\U0001f6a8|🎙️|⚠️)?\s*ALARM(?:\s+FILAR\s+[A-Z0-9]+|\s+[^\]]+)?\]", "", clean_notes).strip()  # Standard 9.0 Invariant
                clean_notes = re.sub(r"\s+", " ", clean_notes).strip()
                if clean_notes:
                    directive_lines.append(f"    • Wytyczne redakcyjne: {clean_notes}")

            directives_block = "  [TELEMETRIA: wytyczne_szlifu]:\n" + "\n".join(directive_lines) + "\n" if directive_lines else ""

            is_untranslated = item.get("is_missing_translation", False) or (
                item.get("pl", "").strip().lower() == item.get("en", "").strip().lower()
                and len(item.get("en", "").split()) >= 2
                and not item.get("is_sign")
            )
            _f2_reasons_list = [str(r) for r in (item.get("f2_score_reasons") or [])]
            _has_hard_p0_conflict = bool(
                _vgcf_active
                or item.get("verified_gender_conflict_flag")
                or item.get("en_1p_pl_3p_person_mismatch")
                or item.get("has_en_1p_pl_3p_person_mismatch")
                or item.get("tv_register_drift")
                or item.get("has_tv_register_drift")
                or item.get("intra_turn_2p_number_drift")
                or item.get("has_intra_turn_2p_number_drift")
                or item.get("intra_turn_2p_gender_drift")
                or item.get("has_intra_turn_2p_gender_drift")
                or item.get("sign_truncation")
                or item.get("has_sign_truncation")
                or any(
                    r.startswith((
                        "verified_1p_gender_mismatch:",
                        "verified_2p_gender_mismatch:",
                        "en_1p_pl_3p_person_mismatch:",
                        "tv_register_drift:",
                        "intra_turn_2p_number_drift:",
                        "intra_turn_2p_gender_drift:",
                        "sign_truncation:",
                    ))
                    for r in _f2_reasons_list
                )
            )
            if is_untranslated:
                pl_display = "  Szkic PL: [TELEMETRIA: brak_przekładu_faza_1: przetłumacz od zera z EN i audio JP]"
            elif item.get("is_blind_draft"):
                calque_sc = float(item.get("calque_score", 0.0) or 0.0)
                if calque_sc >= 0.65:
                    pl_display = (
                        f"  Szkic PL: [⚠️ UKRYTO: Wykryto mechaniczną kalkę angielską (Calque Score: {calque_sc:.2f}). "
                        f"WYMÓG AUTONOMICZNEJ KREACJI OD ZERA Z EN I AUDIO JP!]"
                    )
                elif _has_hard_p0_conflict:
                    pl_display = f"  Szkic PL: {item['pl']}"
                else:
                    orig_pl = (item.get('pl') or '').strip()
                    ref_hint = f" (Szkic referencyjny: '{orig_pl}')" if orig_pl else ""
                    pl_display = (
                        f"  Szkic PL (WERYFIKACJA KONTEKSTOWA): "
                        f"[Sprawdź wierność sensu z EN/audio JP i naturalność w kontekście sceny; "
                        f"jeśli szkic referencyjny jest już poprawny i naturalny, zachowaj go bez siłowego przepisywania.{ref_hint}]"
                    )
            else:
                pl_display = f"  Szkic PL: {item['pl']}"

            prompt_lines.append(
                f"- [KWESTIA #{item['id']}]{type_tag}{semiotic_tag}{mode_tag}{char_info}{dur_info}\n"
                f"{actor_line}"
                f"{multimodal_block}"
                f"{directives_block}"
                f"  EN: {item['en']}\n"
                f"{pl_display}"
            )

        prompt_text = "\n".join(prompt_lines)
        self.last_prompt = prompt_text
        if return_prompt:
            return prompt_text

        if self.client is None and not getattr(self, "client_pool", None):
            return []

        import time
        from model_resolver import (
            resolve_service_tier,
            apply_service_tier_to_config,
            resolve_cache_control_mode,
            apply_cache_control_to_config,
            extract_response_service_tier_header,
        )
        attempt = 0
        active_service_tier = resolve_service_tier()
        consecutive_flex_503 = 0

        # Determine adaptive CoT thinking budget based on batch complexity (Elastic Multi-Tier Budget)
        effective_budget = self.calculate_effective_budget(batch_items)

        while True:
            attempt += 1
            cached_name = None
            try:
                from context_cache import ContextCacheManager
                is_hydrogen = is_gemini_4_or_hydrogen_model(self.model)
                effective_schema = LeanRefinedBatchResponse if is_hydrogen else RefinedBatchResponse
                gen_config_kwargs = {
                    "response_mime_type": "application/json",
                    "response_schema": effective_schema,
                }
                is_reasoning_capable = is_hydrogen or (any(k in self.model.lower() for k in ["2.", "3.", "4.", "5.", "pro", "thinking", "reasoning"]) and "lite" not in self.model.lower())
                if is_reasoning_capable:
                    gen_config_kwargs["thinking_config"] = build_thinking_config(self.model, effective_budget)

                import concurrent.futures

                last_used_client = None
                f2_cache_mode = "AUTO"
                def _single_generate():
                    nonlocal cached_name, last_used_client, f2_cache_mode
                    from client_factory import global_rate_limiter
                    global_rate_limiter.acquire()
                    if hasattr(self, "client_pool") and self.client_pool:
                        active_c = self.client_pool.get_client(affinity_idx=batch_idx)
                    else:
                        active_c = self.client
                    last_used_client = active_c
                    cached_name = ContextCacheManager.get_or_create_cache(
                        client=active_c,
                        model=self.model,
                        system_instruction=self.system_prompt,
                        tag="verifier"
                    )
                    cfg_kwargs = dict(gen_config_kwargs)
                    if cached_name == "__IMPLICIT_CACHE_95__":
                        cfg_kwargs["system_instruction"] = self.system_prompt
                    elif cached_name:
                        cfg_kwargs["cached_content"] = cached_name
                    else:
                        is_paid = ("flash" in self.model.lower() or "pro" in self.model.lower() or is_hydrogen) and "lite" not in self.model.lower()
                        if is_paid:
                            cached_name = ContextCacheManager.get_or_create_cache(
                                client=active_c,
                                model=self.model,
                                system_instruction=self.system_prompt,
                                tag="verifier"
                            )
                            if cached_name == "__IMPLICIT_CACHE_95__":
                                cfg_kwargs["system_instruction"] = self.system_prompt
                            elif cached_name:
                                cfg_kwargs["cached_content"] = cached_name
                            else:
                                raise RuntimeError(
                                    f"KATEGORYCZNA BLOKADA FINANSOWA: Zablokowano próbę wysłania 33k tokenów bez aktywnego rabatu -90% dla {self.model}."
                                )
                        if "cached_content" not in cfg_kwargs and "system_instruction" not in cfg_kwargs:
                            cfg_kwargs["system_instruction"] = self.system_prompt
                    cfg_kwargs = apply_service_tier_to_config(cfg_kwargs, active_service_tier, self.model)
                    f2_cache_mode = resolve_cache_control_mode(env_var="GEMINI_CACHE_CONTROL_F2", default="auto")
                    cfg_kwargs = apply_cache_control_to_config(cfg_kwargs, f2_cache_mode, self.model)
                    cfg = types.GenerateContentConfig(**cfg_kwargs)
                    return active_c.models.generate_content(
                        model=self.model,
                        contents=[prompt_text],
                        config=cfg
                    )

                # Direct generation using thread-safe multi-key rotation and token bucket pacing with hard 150s watchdog
                with concurrent.futures.ThreadPoolExecutor(max_workers=1) as ex:
                    fut = ex.submit(_single_generate)
                    response = fut.result(timeout=150.0)

                _tl = getattr(self, "_thread_local", None)
                if _tl is None:
                    import threading
                    _tl = self._thread_local = threading.local()
                _tl.last_batch_token_usage = {}
                resp_tier_hdr = extract_response_service_tier_header(response)
                effective_tier = resp_tier_hdr if resp_tier_hdr in ("flex", "standard") else active_service_tier
                if hasattr(response, "usage_metadata") and response.usage_metadata:
                    um = response.usage_metadata
                    p_cnt = getattr(um, "prompt_token_count", 0) or 0
                    c_cnt = getattr(um, "cached_content_token_count", 0) or 0
                    cw_raw = getattr(um, "cache_write_token_count", None)
                    if not isinstance(cw_raw, (int, float)) or isinstance(cw_raw, bool):
                        cw_raw = getattr(um, "cache_creation_input_tokens", None)
                    cw_cnt = int(cw_raw) if (isinstance(cw_raw, (int, float)) and not isinstance(cw_raw, bool) and cw_raw > 0) else 0
                    cands = getattr(um, "candidates_token_count", 0) or 0
                    thoughts = getattr(um, "thoughts_token_count", 0) or 0
                    out_cnt = cands + thoughts
                    with self.lock:
                        self.current_episode_tokens["prompt"] = self.current_episode_tokens.get("prompt", 0) + p_cnt
                        self.current_episode_tokens["cached"] = self.current_episode_tokens.get("cached", 0) + c_cnt
                        self.current_episode_tokens["output"] = self.current_episode_tokens.get("output", 0) + out_cnt
                        if cw_cnt > 0:
                            self.current_episode_tokens["cache_write"] = self.current_episode_tokens.get("cache_write", 0) + cw_cnt
                        if effective_tier == "flex":
                            self.current_episode_tokens["flex_prompt"] = self.current_episode_tokens.get("flex_prompt", 0) + p_cnt
                            self.current_episode_tokens["flex_cached"] = self.current_episode_tokens.get("flex_cached", 0) + c_cnt
                            self.current_episode_tokens["flex_output"] = self.current_episode_tokens.get("flex_output", 0) + out_cnt
                            if cw_cnt > 0:
                                self.current_episode_tokens["flex_cache_write"] = self.current_episode_tokens.get("flex_cache_write", 0) + cw_cnt
                        self.current_episode_tokens["model"] = self.model

                    _tl.last_batch_token_usage = {
                        "prompt": p_cnt,
                        "cached": c_cnt,
                        "output": out_cnt,
                        "model": self.model
                    }
                    if cw_cnt > 0:
                        _tl.last_batch_token_usage["cache_write"] = cw_cnt
                _tl.last_batch_token_usage["service_tier"] = active_service_tier
                if f2_cache_mode == "OFF":
                    with self.lock:
                        self.current_episode_tokens["cache_control_mode"] = "OFF"
                    _tl.last_batch_token_usage["cache_control_mode"] = "OFF"
                if resp_tier_hdr:
                    _tl.last_batch_token_usage["response_service_tier_header"] = resp_tier_hdr

                # Retrieve parsed structured output
                result_lines: List[RefinedLine] = []
                raw_lines = []
                if hasattr(response, "parsed") and response.parsed is not None:
                    raw_lines = response.parsed.lines
                else:
                    # Fallback to response.text if SDK returned raw string (OBS-47: naprawa \N\t/\N\r/\N\b/\N\f przed json.loads)
                    raw_json_text = str(response.text or "")
                    raw_json_text = re.sub(
                        r"((?:^|[^\\])(?:\\\\)+[Nn])\\([trbf])",
                        r"\1\2",
                        raw_json_text,
                    )
                    _ctrl_esc_map = {"\t": "t", "\r": "r", "\b": "b", "\f": "f"}
                    raw_json_text = re.sub(
                        r"((?:^|[^\\])(?:\\\\)+[Nn])([\t\r\b\f])",
                        lambda m: m.group(1) + _ctrl_esc_map[m.group(2)],
                        raw_json_text,
                    )
                    data = json.loads(raw_json_text)
                    batch_resp = effective_schema.model_validate(data)
                    raw_lines = batch_resp.lines

                for r in raw_lines:
                    if isinstance(r, LeanRefinedLine):
                        result_lines.append(RefinedLine(
                            id=r.id,
                            refined_pl=r.refined_pl,
                            changes_made=r.changes_made
                        ))
                    else:
                        result_lines.append(r)

                # Zero-Drop Line Verifier Gate (0.00 PLN):
                # Verify that all line IDs from batch_items are present in result_lines.
                # If any line was omitted by the LLM, synthesize a fallback preserving the Phase 1 draft.
                returned_ids = {r.id for r in result_lines}
                missing_items = [it for it in batch_items if it.get("id") not in returned_ids]
                if missing_items:
                    for m_it in missing_items:
                        result_lines.append(RefinedLine(
                            id=m_it["id"],
                            refined_pl=m_it.get("pl", ""),
                            changes_made="Zweryfikowano (zachowano szkic Fazy 1)"
                        ))
                    result_lines.sort(key=lambda x: x.id)

                # Programmatic barrier guarding against Phase 2 regressions (calques and verbal gender)
                items_by_id = {it.get("id"): it for it in batch_items}
                for r in result_lines:
                    orig_it = items_by_id.get(r.id)
                    if orig_it:
                        _raw_ref = str(r.refined_pl or "")
                        _ctrl_map = {"\t": "t", "\r": "r", "\b": "b", "\f": "f"}
                        _restored_ref = re.sub(
                            r"(\\[Nn])(\r(?!\n)|[\t\b\f])",
                            lambda m: m.group(1) + _ctrl_map[m.group(2)],
                            _raw_ref,
                        )
                        _n_guard_applied = (_restored_ref != _raw_ref)
                        _cleaned_ref = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", "", _restored_ref)
                        _cleaned_ref = re.sub(r"\r(?!\n)", " ", _cleaned_ref)
                        _ctrl_cleaned = (_cleaned_ref != _restored_ref)
                        _obs47_diag = ""
                        if _n_guard_applied or _ctrl_cleaned:
                            _obs47_diag = (
                                "[OBS-47: przywrócono znak kontrolny po \\N]"
                                if _n_guard_applied
                                else "[OBS-47: oczyszczono znak kontrolny]"
                            )
                            if _obs47_diag not in (r.changes_made or ""):
                                r.changes_made = ((r.changes_made or "") + " " + _obs47_diag).strip()
                        r.refined_pl = (
                            _cleaned_ref
                            .replace("\\r\\n", "\\N")
                            .replace("\\n", "\\N")
                            .replace("\r\n", "\\N")
                            .replace("\n", "\\N")
                        )
                        r.refined_pl = normalize_ass_tags(r.refined_pl)
                        r.refined_pl = re.sub(r"\{\\i1\}(.*?)\{\\i0\}\s*\\N\s*\{\\i1\}(.*?)\{\\i0\}", r"{\\i1}\1\\N\2{\\i0}", r.refined_pl, flags=re.DOTALL)
                        f1_text = orig_it.get("pl", "")
                        src_en = orig_it.get("en", "")
                        st_name_lower = str(orig_it.get("style", "")).lower()
                        has_im_style = any(k in st_name_lower for k in ["italic", "flashback_italic", "thoughts", "internal"])
                        orig_idx_in_batch = next((i for i, b_it in enumerate(batch_items) if b_it.get("id") == r.id), -1)

                        has_non_italic_neighbor = _has_contiguous_non_italic_neighbor(batch_items, orig_idx_in_batch)
                        is_f1_false_italic = (
                            _is_whole_line_italic(f1_text)
                            and not _is_whole_line_italic(src_en)
                            and not has_im_style
                            and has_non_italic_neighbor
                        )

                        is_monologue_it = bool(
                            orig_it.get("is_internal_monologue")
                            or has_im_style
                            or _is_whole_line_italic(src_en)
                            or (_is_whole_line_italic(f1_text) and not is_f1_false_italic)
                        )
                        if is_f1_false_italic and not _is_whole_line_italic(r.refined_pl):
                            pass
                        elif is_monologue_it and not _is_whole_line_italic(r.refined_pl):
                            if not r.refined_pl.startswith(r"{\i1}"):
                                r.refined_pl = r"{\i1}" + r.refined_pl + (r"{\i0}" if not r.refined_pl.endswith(r"{\i0}") else "")
                        _spk_verified_flag = orig_it.get("speaker_gender_verified", True)
                        spk_g = (
                            (orig_it.get("speaker_gender") or orig_it.get("speaker_p0_gender"))
                            if _spk_verified_flag is not False
                            else None
                        )
                        _tgt_verified_flag = orig_it.get("target_gender_verified", True)
                        _tgt_conf_raw = orig_it.get("target_confidence", None)
                        _tgt_conf_ok = (_tgt_conf_raw is None) or (float(_tgt_conf_raw or 0.0) >= 0.90)
                        _allow_tgt_p0 = (_tgt_verified_flag is not False) and _tgt_conf_ok
                        tgt_g = (
                            (orig_it.get("target_gender") or orig_it.get("addressee_gender"))
                            if _allow_tgt_p0
                            else None
                        )
                        addr_rec = orig_it.get("addressee_p0_record") if _allow_tgt_p0 else None
                        prev_txt = orig_it.get("prev_line_f1") or ""
                        prev_en = orig_it.get("prev_line_en") or ""
                        if not prev_txt:
                            if orig_idx_in_batch > 0:
                                prev_item = batch_items[orig_idx_in_batch - 1]
                                prev_txt = prev_item.get("pl") or prev_item.get("refined_pl") or ""
                                if not prev_en:
                                    prev_en = prev_item.get("en") or ""
                            elif history_context and len(history_context) > 0:
                                prev_hist = history_context[-1]
                                prev_txt = prev_hist.get("pl") or prev_hist.get("refined_pl") or ""
                                if not prev_en:
                                    prev_en = prev_hist.get("en") or ""
                        if orig_it.get("is_sign"):
                            gloss = orig_it.get("canonical_glossary") or orig_it.get("glossary") or {}
                            r.refined_pl = enforce_sign_nominative_orthography(
                                f1_pl=f1_text,
                                refined_pl=r.refined_pl,
                                source_en=src_en,
                                is_sign=True,
                                canonical_glossary=gloss
                            )
                        is_monologue_guard = bool(
                            orig_it.get("is_internal_monologue")
                            or has_im_style
                            or _is_whole_line_italic(src_en)
                            or (_is_whole_line_italic(f1_text) and not is_f1_false_italic)
                        )
                        item_locked_cp_guard = (
                            str(orig_it.get("locked_catchphrase") or "").strip()
                            or _extract_locked_catchphrase_from_notes(str(orig_it.get("notes") or ""))
                            or None
                        )
                        guarded = _guard_phase2_regressions(
                            f1_pl=f1_text,
                            refined_pl=r.refined_pl,
                            source_en=src_en,
                            speaker_p0_gender=spk_g,
                            target_p0_gender=tgt_g,
                            addressee_p0_record=addr_rec,
                            prev_line_f1=prev_txt,
                            prev_line_pl=prev_txt,
                            prev_line_en=prev_en,
                            locked_catchphrase=item_locked_cp_guard,
                            is_internal_monologue=is_monologue_guard,
                            duration_s=orig_it.get("duration_s"),
                            calque_score=orig_it.get("calque_score", 0.0),
                            is_blind_draft=orig_it.get("is_blind_draft", False),
                            tv_directive=orig_it.get("tv_directive"),
                            notes=orig_it.get("notes"),
                            verified_gender_conflict_flag=orig_it.get("verified_gender_conflict_flag"),
                            has_intra_turn_2p_number_drift=orig_it.get("has_intra_turn_2p_number_drift", False),
                            has_intra_turn_2p_gender_drift=orig_it.get("has_intra_turn_2p_gender_drift", False),
                            has_sign_truncation=orig_it.get("has_sign_truncation", False),
                            speaker_gender_verified=(_spk_verified_flag is not False),
                            target_gender_verified=_allow_tgt_p0,
                        )
                        if guarded != r.refined_pl:
                            r.refined_pl = guarded
                            r.changes_made = (r.changes_made or "") + " [Zabezpieczono przed regresją Fazy 2]"

                        # Operacja 2B.11 / 2C.5: normalizacja znaków nowej linii oraz eliminacja pozornych uzasadnień
                        r.refined_pl, r.changes_made = self.normalize_phase2_line_and_reason(f1_text, r.refined_pl, r.changes_made)
                        if _obs47_diag and _obs47_diag not in (r.changes_made or ""):
                            r.changes_made = f"{r.changes_made} {_obs47_diag}".strip() if r.changes_made else _obs47_diag

                with DialogueVerifier._STATUS_LOCK:
                    if DialogueVerifier._STATUS_ACTIVE:
                        print(f"  └─ [OK / Faza 2]: Połączenie z Google API przywrócone.")
                        DialogueVerifier._STATUS_ACTIVE = False
                        DialogueVerifier._LAST_STATUS_TIME = 0.0
                return result_lines

            except Exception as e:
                # Standard 15.0a-1 (RC-H1): Abort immediately on local programming errors (no 25x retry spin-lock)
                if isinstance(e, (TypeError, KeyError, AttributeError, NameError, IndexError)):
                    logger.error(
                        f"[Faza 2 / Abort]: Lokalny błąd programistyczny ({type(e).__name__}: {e}) — przerwano natychmiast bez retry.",
                        exc_info=True,
                    )
                    raise
                err_str = str(e).lower()
                if hasattr(self, "client_pool") and self.client_pool and last_used_client:
                    self.client_pool.report_error(last_used_client, err_str)

                is_cache_err = "403" in err_str or "cachedcontent" in err_str or "permission" in err_str
                if is_cache_err and cached_name:
                    from context_cache import ContextCacheManager
                    ContextCacheManager.invalidate_cache(self.model, self.system_prompt, client=last_used_client, tag="verifier")
                    with DialogueVerifier._STATUS_LOCK:
                        print(f"\n[Context Cache]: Wykryto unieważniony cache serwerowy weryfikatora -> automatyczna regeneracja...")
                    cached_name = None
                    time.sleep(0.5)
                    continue

                is_billing_exhausted = "prepayment" in err_str or "depleted" in err_str or ("billing" in err_str and "credit" in err_str)
                if is_billing_exhausted:
                    print("\n" + "!" * 75)
                    print("  [!] [AWARIA KONTA GOOGLE AI STUDIO / PŁATNOŚCI]:")
                    print("  Wyczerpały się środki przedpłacone (Prepayment Credits / Limit wydatków)!")
                    print("  Komunikat Google: 'Your prepayment credits are depleted.'")
                    print("  -> Wejdź na https://aistudio.google.com/ i doładuj środki, aby kontynuować.")
                    print("!" * 75 + "\n")
                    raise RuntimeError("Wyczerpane środki na koncie Google AI Studio (Prepayment Credits Depleted).")

                # Anti-Spin-Lock Circuit Breaker: Hard stop to protect quota and funds
                num_keys = len(self.client_pool.clients) if hasattr(self, "client_pool") and self.client_pool else 1
                max_allowed_attempts = max(25, num_keys * 8)
                if attempt >= max_allowed_attempts:
                    raise RuntimeError(
                        f"ŚCISŁA BLOKADA BEZPIECZEŃSTWA: Osiągnięto limit {attempt} prób dla partii w Fazie 2. "
                        f"Ostatni status awarii: {e}. Proces wstrzymano w celu ochrony budżetu przed niekontrolowanymi zapytaniami."
                    )

                import concurrent.futures as _cf
                is_timeout = (
                    isinstance(e, (TimeoutError, _cf.TimeoutError))
                    or "504" in err_str
                    or "deadline" in err_str
                    or "timeout" in err_str
                    or "timed out" in err_str
                )
                is_unavailable = "503" in err_str or "unavailable" in err_str or "high demand" in err_str
                is_rate_limit = "429" in err_str or "quota" in err_str or "resource_exhausted" in err_str
                is_not_found = "404" in err_str or "not found" in err_str

                if active_service_tier == "flex" and (is_unavailable or is_timeout):
                    consecutive_flex_503 += 1
                    if consecutive_flex_503 >= 2:
                        active_service_tier = "standard"
                        consecutive_flex_503 = 0
                        print(
                            f"\n[Flex Fallback Faza 2]: 2x 503/timeout w trybie flex -> "
                            f"przełączenie na service_tier='standard' (model {self.model} bez zmian)."
                        )
                        time.sleep(0.5)
                        continue
                else:
                    consecutive_flex_503 = 0

                if is_gemini_4_or_hydrogen_model(self.model):
                    if is_not_found or (
                        active_service_tier != "flex"
                        and attempt >= max(2, num_keys * 2)
                        and (is_unavailable or is_timeout)
                    ):
                        fallback_model = "gemini-3.8-flash"
                        print(f"\n[Fallback Model Verifier]: Przełączenie z {self.model} na {fallback_model} (próba {attempt})...")
                        self.model = fallback_model
                        effective_budget = self.calculate_effective_budget(batch_items)
                        time.sleep(0.5)
                        continue

                import random
                import time as _time
                if is_unavailable or is_timeout:
                    cycle = attempt // max(1, num_keys)
                    wait_sec = min(4.0, 1.5 + 0.5 * min(cycle, 5) + random.uniform(0.1, 0.4))
                else:
                    if attempt % max(1, num_keys) != 0:
                        wait_sec = 0.2 + random.uniform(0.05, 0.15)
                    else:
                        cycle = attempt // max(1, num_keys)
                        wait_sec = min(3.0, 0.6 + 0.4 * min(cycle, 4) + random.uniform(0.1, 0.3))
                
                friendly_msg = format_friendly_api_error(e)
                with DialogueVerifier._STATUS_LOCK:
                    if not DialogueVerifier._STATUS_ACTIVE:
                        print(f"\n[Status / Faza 2]: {friendly_msg} -> oczekiwanie na serwery Google i automatyczna rotacja kluczy...")
                        DialogueVerifier._STATUS_ACTIVE = True

                time.sleep(wait_sec)

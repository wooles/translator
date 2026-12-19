# -*- coding: utf-8 -*-
"""
Offline Corpus Litmus Auditor (Phase A2 / P20, 0.00 PLN, Z1-pure).

Single-pass litmus stress-tester over large parallel subtitle corpora (E:\\corpus_analysis)
for all active deterministic Polish mutators, the Polish proper-name declension engine,
and key EN-PL quality-gate rules:

1. Probe 1 (10 series_memory.py Polish mutators in strict isolation + idempotence checks).
2. Probe 2 (series_memory.generate_polish_name_declension across unique filtered corpus actors).
3. Probe 3 (EN-PL paired gate stress-tests at IoU >= 0.70: _find_dropped_dialogue_number,
   SIGN_OVER_TRUNCATION, _is_en_leak_candidate, _has_corrupted_double_backslash_n,
   plus multi-actor Name-column pattern taxonomy).
4. Probe 4 (machine-readable litmus_findings.json + Markdown raport_papierek_lakmusowy_e.md
   with rule-level Phase B2 prioritization).
"""

from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from datetime import datetime, timezone
from difflib import SequenceMatcher
import json
import os
from pathlib import Path
import re
import sys
import time
from typing import Any, Callable, Dict, FrozenSet, Iterable, List, Optional, Sequence, Set, Tuple
import warnings

try:
    from pysubs2.exceptions import SubtitleAttributeWarning  # type: ignore
except Exception:  # pragma: no cover
    SubtitleAttributeWarning = Warning

import pysubs2

_THIS_DIR = Path(__file__).resolve().parent
_REPO_ROOT = _THIS_DIR.parent
for _p in (str(_REPO_ROOT), str(_THIS_DIR)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import audit_e1_gate as e1_gate
import avt_formatter
from avt_formatter import is_ass_vector_drawing
import avt_linter
from corpus_audit_code import _align_en_pl_dialogues, _load_extracted_map
from corpus_index import load_subtitles_with_fallback
import metadata as md
import scene_discourse
import series_memory as sm
from style_matrix import StyleMatrixReport
import translator as tr
from typesetting_matcher import TypesettingColorMatcher


if sys.stdout and hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
if sys.stderr and hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8")


_ASS_TAG_RE = re.compile(r"\{[^}]*\}")
_COMMA_BEFORE_CZY_RE = re.compile(r"\b([A-Za-ząćęłńóśźż0-9\-]+),\s+czy\s+(bez|nie|tak)\b")
_HTML_TAG_RE = re.compile(r"</?[^>]+>")
_RAW_VEC_EN_RE = re.compile(r"^\s*m\s+-?\d+(?:\.\d+)?\s+-?\d+(?:\.\d+)?\s+[lbsc]\b")
_PL_WORD_TOKEN_RE = re.compile(r"[A-Za-zĄĆĘŁŃÓŚŹŻąćęłńóśźż0-9]+(?:[-’'][A-Za-zĄĆĘŁŃÓŚŹŻąćęłńóśźż0-9]+)?")
_MID_BARE_CAP_N_RE = re.compile(r"(?<!\\N)(?<!\\n)\b(N[a-ząćęłńóśźż]{2,})\b")

# Closed grammatical glue stopwords excluded from Probe 3 Top-30 PL missed-number word clues
# so numeric/quantifier lexemes (colloquial banknotes, collectives, approximators) surface clearly.
_PL_NUMBER_PROBE_GLUE_STOPWORDS: frozenset[str] = frozenset({
    "a", "i", "o", "u", "w", "z", "we", "ze", "na", "do", "od", "za", "po",
    "to", "ta", "te", "ten", "tym", "tej", "tych", "tą", "tę",
    "że", "żeby", "by", "bo", "gdy", "czy", "ale", "lecz", "więc", "jak", "co",
    "nie", "tak", "już", "jeszcze", "teraz", "tylko", "może", "chyba",
    "się", "jest", "są", "był", "była", "było", "byli", "były", "będzie", "będą", "być",
    "mam", "masz", "ma", "mamy", "macie", "mają", "miał", "miała", "mi", "ci", "mu",
    "mnie", "cię", "ciebie", "go", "ją", "je", "jej", "jego", "ich", "nas", "was",
    "tu", "tam", "kto", "nic", "wszystko", "bardzo", "dobrze", "proszę", "przepraszam",
})

# Sound necessary-condition prefilters derived dynamically from series_memory constants.
# Whenever a prefilter returns False, sm.<mutator>(text) is mathematically identical to `text`.
_M1_HEAD_RE = re.compile(
    r"\b(?:" + "|".join(sorted((re.escape(k) for k in sm.TOPONYMIC_INSTITUTION_HEAD_NOUNS), key=len, reverse=True)) + r")\b",
    re.IGNORECASE,
)
_M2_OBJ_RE = re.compile(
    r"\b(?:" + "|".join(obj for _, obj, _ in sm.TRANSITIVE_NEGATION_BASE_COLLOCATIONS) + r")\b",
    re.IGNORECASE,
)
_M4_POSS_STEM_RE = re.compile(
    r"\b(?:mo(?:im|jej|ich|je|ją|imi|jego)|two(?:im|jej|ich|je|ją|imi|jego)|"
    r"swo(?:im|jej|ich|je|ją|imi)|nasz(?:ym|ej|ych|ą)?|wasz(?:ym|ej|ych|ą)?|"
    r"jego|jej|tw[óo]j|twą)\b",
    re.IGNORECASE,
)
_M4_NOUN_RE = re.compile(
    r"\b(?:sercu|głowie|myślach|oczach|żyłach|ramionach|plecach|ust|oczy|ręce|dłonie|ramiona|"
    r"buty|kurtkę|płaszcz|ubranie|czapkę|życie|matką|siostrą|córką|babcią|ojcem|bratem|"
    r"synem|dziadkiem|rodzicami|braćmi|siostrami|powodu)\b",
    re.IGNORECASE,
)
_M5_PRE_RE = re.compile(r"\b(?:przychodzę|nadchodzę|przyjdę)\b", re.IGNORECASE)
_M6_PRE_RE = re.compile(r"(?:w\s+dół|w\s+tył|do\s+góry|oczami|na\s+zewnątrz)", re.IGNORECASE)
_M7_STUTTER_RE = re.compile(r"\b([A-ZĄĆĘŁŃÓŚŹŻ][a-ząćęłńóśźż]{2,})(?:\s+|\\[Nnh]+)\1\b")
_M7_DESC_RE = re.compile(r"(?:" + "|".join(sm.DESCRIPTOR_STEM_GROUPS) + r")", re.IGNORECASE)

_M3_CASE_RE = re.compile(
    r"(?:[A-ZĄĆĘŁŃÓŚŹŻ][a-ząćęłńóśźż]+\s+od\s+[A-ZĄĆĘŁŃÓŚŹŻ]"
    r"|(?:^|[^\w]|\\[Nnh])(?:[Pp]an|[Mm]istrz|[Pp]rofesor|[Dd]oktor|[Pp]isarz|[Rr]eżyser|[Rr]edaktor|[Aa]utor|[Mm]angaka|[Ss]ensei)(?:\s|\\[Nnh])+[A-ZĄĆĘŁŃÓŚŹŻ]"
    r"|(?:^|\\[Nnh]|[^\w])[Zz]e(?:\s|\\[Nnh])+[A-ZĄĆĘŁŃÓŚŹŻ]"
    r"|[A-Za-ząćęłńóśźż]–(?=\s*\\N|\s*$|[!\?…]))"
)
_M3_ICASE_RE = re.compile(
    r"(?:ubier[az]\w*\s+(?:but|trampk|kalosz|kurtk|płaszcz|spodni|bluz|czapk|szalik|rękawic|skarpet|sukienk)"
    r"|ubra[ćł]\w*\s+(?:but|trampk|kalosz|kurtk|płaszcz|spodni|bluz|czapk|szalik|rękawic|skarpet|sukienk)"
    r"|rozbier[az]\w*\s+(?:but|trampk|kalosz|kurtk|płaszcz|spodni|bluz|czapk|szalik|rękawic|skarpet|sukienk)"
    r"|rozebra[ćł]\w*\s+(?:but|trampk|kalosz|kurtk|płaszcz|spodni|bluz|czapk|szalik|rękawic|skarpet|sukienk)"
    r"|spyh|wziąść|poszłem|włancza|wyłancza|na\s+codzień|conajmniej|narazie|\]\s*\["
    r"|(?:^|[^\w]|\\[Nnh])z\s+(?:przed|poza)\b|dobrejsz|bądź\s+razie|cudzysłowiu|linii\s+oporu|spowrotem|dlatego\s+bo|nienacka|\bpod\s+rząd\b"
    r"|\b(?:w|na)\s+dół\b|\b(?:w|do)\s+górę\b|\bdo\s+tyłu\b|\bwstecz\b|\bw\s+tył\b"
    r"|\bpełn\w+\s+komplet|\bgłówn\w+\s+priorytet"
    r"|(?:godzin\w*|miesiąc\w*|miesięcy|dni\w*|tydzień|tygodn\w*|rok\w*|lat\w*|przedział\w*|okres\w*|trochę|kupi\w*|kupuj\w*)\s+czasu\b"
    r"|\bw\s+dniu\s+dzisiejszym\b|\bdzień\s+dzisiejszy\b|\bna\s+dzień\s+dzisiejszy\b"
    r"|\bpotencjaln\w+\s+możliwoś|\bwzajemn\w+\s+(?:współprac|relacj|szacun|sympati)"
    r"|\bmartw\w+\s+zwłok|\binn\w+\s+alternatyw|\bróżn\w+\s+wariant"
    r"|\bfakt\w*\s+autentyczn|\bakwen\w*\s+wodn|\bkontynu\w*\s+dalej"
    r"|\bpowtórz\w*\s+(?:znowu|ponownie)\b|\bponownie\s+powtórz"
    r"|\bmiesiąc[u]?\s+(?:stycz|lut|mar|kwie|maj|czerw|lip|sierp|wrze|paź|listop|grud)"
    r"|\bciężki\w*\s+orzech\w*\s+do\s+zgryzienia|\bodn\w+\s+porażk|\b(?:odgr|odegr)\w*\s+znaczenie"
    r"|\bpodda\w*\s+pod\s+wątpliwość|\bprzeznacz\w*\s+na\s+straty"
    r"|\bboli\s+(?:mnie|cię|go|ją|nas|was|ich)\s+(?:moj|tw|swoj|jego|jej|nasz|wasz|ich)"
    r"|\bzłama\w*\s+(?:moj|twoj|swoj|jego|jej|nasz|wasz|ich)"
    r"|\b(?:[óo]tw[óo]rz\w*|zamkn\w*)\s+(?:swoje|twoje|moje|jego|jej|nasze|wasze|ich)"
    r"|\bczarn\w*\s+posok|\bz\s+czarnego\s+posoku\b|\bprzez\s+czarny\s+posok\b"
    r"|\bmam\s+przez\s+(?:to|coś)\s+uraz\b|\bdwa\s+tysiące\s+wystarczy\b|\bpółtorej\s+roku\b"
    r"|tamaya|ottotto|\bzrób(?:cie)?\s+swoje\s+najlepsze\b|\bdobrej\s+nocy\b"
    r"|\bwita\w+\s+z\s+powrotem|\bnie\s+ma\s+mowy\b|taką\s+nadzieję\b|nadzieję\s+na\s+to\b|ouji[!?\…]+"
    r"|co\s+z\s+tego\?|,\s+czy\s+(?:bez|nie|tak)\b"
    r"|\b(?:pojutrzejsz|przedwczorajsz|przyszłotygodniow)\w*\s+[a-ząćęłńóśźż]+"
    r"|\bw\s+(?:dzisiejszy|wczorajszy)\s+wieczór\b|\bwe\s+wczorajszy\s+wieczór\b|\bw\s+jutrzejszy\s+poranek\b|\bw\s+dzisiejszą\s+noc\b"
    r"|żenada|\bi\s+gitara!|\bstul\s+pysk\b|\bzmywa\w*\s+się\s+stąd\b|\bkłamstwo\s+jak\s+byk\b"
    r"|\bprzejmuję\s+stery\b|\bdla\s+zabicia\s+czasu\b|\bwylec\w*\s+ze\s+szkoły\b"
    r"|\bdla\s+mię\b|\bode\s+mie\b|\bod\s+mnie\b|\bz\s+mną\b|\bprzed\s+mną\b|\bbez\s+jaj!"
    r"|\bguzik\s+mnie\s+to\s+obchodzi\b|\bpomiędzy\s+(?:tobą\s+i\s+mną|nami)\b|\bw\s+mrugnięciu\s+oka\b"
    r"|\b(?:przychodzę|nadchodzę|przyjdę)\b|na\s+zewnątrz|moimi\s+(?:własnymi\s+)?oczami"
    r"|\b(?:w|na|z)\s+(?:mo(?:im|jej|ich)|two(?:im|jej|ich)|swo(?:im|jej|ich)|jego|jej|nasz(?:ym|ej|ych)|wasz(?:ym|ej|ych))\s+(?:sercu|głowie|myślach|oczach|żyłach|ramionach|plecach|ust)\b"
    r"|(?:zamknij|otwórz|przymknij|podnieś|wznieś|załóż|rozłóż|opuść|umyj|zdejmij|włóż|ubierz)(?:cie)?\s+(?:twoj|swoj|twój|twą)\w*\s+(?:oczy|ręce|dłonie|ramiona|buty|kurtkę|płaszcz|ubranie|czapkę)"
    r"|(?:uratował|ocalił|ratując|ocalając)\w*\s+(?:moje|twoje)\s+życie\b"
    r"|\b(?:z|ze|dla|do|u|od)\s+(?:moj|twoj)\w+\s+(?:matką|siostrą|córką|babcią|ojcem|bratem|synem|dziadkiem|rodzicami|braćmi|siostrami)\b"
    r"|\bz\s+(?:mojego|twojego)\s+powodu\b"
    r"|\bz\s+(?:stali|złota|żelaza|szkła|srebra|strachu|szmaragdu|złości|zazdrości|związku|szwecji|szwajcarii)\b"
    r"|\bw\s+(?:francji|florencji|flandrii|włoszech|wrześniu|wtorku|wpół)\b)",
    re.IGNORECASE,
)


def _build_toponym_lookup_sets() -> Tuple[Set[str], Dict[str, Set[str]], Set[str], Dict[str, Set[str]]]:
    """
    Precomputes contiguous trigger tables from KNOWN_FANTASY_TOPONYMS so _prefilter_m8
    runs in O(tokens) while remaining 100% sound for single- and multi-word entries.
    """
    b1_exact: Set[str] = set()
    b1_multi: Dict[str, Set[str]] = defaultdict(set)
    b1c_exact: Set[str] = set()
    b1c_multi: Dict[str, Set[str]] = defaultdict(set)

    for top in sm.KNOWN_FANTASY_TOPONYMS:
        if len(top) < 3:
            continue
        top_cap = top.capitalize()
        top_low = top.lower()
        if " " in top_cap:
            c_parts = top_cap.split()
            l_parts = top_low.split()
            c_last = c_parts[-1]
            l_last = l_parts[-1]
            if top.endswith("e"):
                b1_multi[c_parts[0]].update((c_last + "m", c_last[:-1] + "em", c_last + "em", c_last + "rem", c_last + "tem"))
                b1c_multi[l_parts[0]].update((l_last + "m", l_last[:-1] + "em", l_last + "em", l_last + "rem", l_last + "tem", l_last + "u", l_last))
            else:
                b1_multi[c_parts[0]].add(c_last + "em")
                b1c_multi[l_parts[0]].update((l_last + "em", l_last + "u", l_last))
        elif top.endswith("e"):
            b1_exact.update((top_cap + "m", top_cap[:-1] + "em", top_cap + "em", top_cap + "rem", top_cap + "tem"))
            b1c_exact.update((top_low + "m", top_low[:-1] + "em", top_low + "em", top_low + "rem", top_low + "tem", top_low + "u", top_low))
        else:
            b1_exact.add(top_cap + "em")
            b1c_exact.update((top_low + "em", top_low + "u", top_low))
    return b1_exact, b1_multi, b1c_exact, b1c_multi


_M8_B1_EXACT, _M8_B1_MULTI, _M8_B1C_EXACT, _M8_B1C_MULTI = _build_toponym_lookup_sets()
_M8_SEP_PAT = r"(?:\s|\\[Nnh]|\{[^}]+\})+"
_M8_Z_CAP_RE = re.compile(rf"(?:^|\\[Nnh]|[^\w])[Zz]e?{_M8_SEP_PAT}([A-ZĄĆĘŁŃÓŚŹŻ][A-Za-zĄĆĘŁŃÓŚŹŻąćęłńóśźż0-9'_\-]*)")
_M8_DEMO_Z_WORD_RE = re.compile(
    rf"(?:^|\\[Nnh]|[^\w])(?:ci|tamci|oni|ten|ta|to|ludzie|żołnierze|wojska|oddział|oddziały|armia|"
    rf"wojownicy|posłaniec|uciekinierzy|zbieg|pochodzi\w*|przybył\w*|wrócił\w*){_M8_SEP_PAT}(?:ze|z){_M8_SEP_PAT}([A-Za-zĄĆĘŁŃÓŚŹŻąćęłńóśźż0-9'_\-]+)",
    re.IGNORECASE,
)
_M8_BOOK_SHIELD_RE = re.compile(
    r"\b(?:szuka\w*|pilnu\w*|pilnowa\w*|używa\w*|strzeż\w*)(?:\s|\\[Nnh])+(?:księga|tarcza)\b"
    r"|\b[Zz]\s+(?:księga|tarcza|dolina|pieczęć)\b",
    re.IGNORECASE,
)
_M8_ORIG_FEM_OR_INST_RE = re.compile(
    rf"(?:^|\\[Nnh]|[^\w])(?:{sm.ORIGIN_GROUP_NOUNS_PATTERN}|{sm.ABLATIVE_MOTION_VERBS_PATTERN})"
    r"(?:\s|\\[Nnh])+[Zz]e?(?:\s|\\[Nnh])+"
    r"(?:[A-ZĄĆĘŁŃÓŚŹŻ][a-ząćęłńóśźż]+ą|biurem|miastem|królestwem|cesarstwem|księstwem|ministerstwem|dowództwem)\b",
    re.IGNORECASE,
)


def _prefilter_m1(text: str) -> bool:
    return bool(_M1_HEAD_RE.search(text))


def _prefilter_m2(text: str) -> bool:
    return ("nie" in text.lower()) and bool(_M2_OBJ_RE.search(text))


def _prefilter_m3(text: str) -> bool:
    return bool(_M3_CASE_RE.search(text) or _M3_ICASE_RE.search(text))


def _prefilter_m4(text: str) -> bool:
    return bool(_M4_POSS_STEM_RE.search(text) and _M4_NOUN_RE.search(text))


def _prefilter_m5(text: str) -> bool:
    return bool(_M5_PRE_RE.search(text))


def _prefilter_m6(text: str) -> bool:
    return bool(_M6_PRE_RE.search(text))


def _prefilter_m7(text: str) -> bool:
    return bool(_M7_STUTTER_RE.search(text) or _M7_DESC_RE.search(text))


def _prefilter_m8(text: str) -> bool:
    if _M8_BOOK_SHIELD_RE.search(text) or _M8_ORIG_FEM_OR_INST_RE.search(text):
        return True
    for m in _M8_Z_CAP_RE.finditer(text):
        tok = m.group(1)
        if tok in _M8_B1_EXACT:
            return True
        if tok in _M8_B1_MULTI and any(last_inf in text for last_inf in _M8_B1_MULTI[tok]):
            return True
    for m in _M8_DEMO_Z_WORD_RE.finditer(text):
        tok_low = m.group(1).lower()
        if tok_low in _M8_B1C_EXACT:
            return True
        if tok_low in _M8_B1C_MULTI:
            text_low = text.lower()
            if any(last_inf in text_low for last_inf in _M8_B1C_MULTI[tok_low]):
                return True
    return False


def _prefilter_m9(text: str) -> bool:
    return "'" in text


def _prefilter_m10(text: str) -> bool:
    return ("," in text) and ("czy" in text.lower())


def _mutator_comma_before_czy(text: str) -> str:
    """Applies the exact regex + callback used in series_memory.py / avt_linter.py before 'czy'."""
    if not text:
        return ""
    return _COMMA_BEFORE_CZY_RE.sub(sm.strip_binary_alt_comma_before_czy, text)


_ORIG_M1_FN = sm.sanitize_toponymic_preposition_governance
_ORIG_M2_FN = sm.sanitize_genitive_of_negation
_ORIG_M3_FN = sm.sanitize_lexical_text
_ORIG_M4_FN = sm.sanitize_pronominal_somatic_possession
_ORIG_M5_FN = sm.sanitize_deictic_motion_vector
_ORIG_M6_FN = sm.sanitize_sensory_pleonasm
_ORIG_M7_FN = sm.sanitize_toponymic_pleonasms_and_stuttering
_ORIG_M8_FN = sm.sanitize_toponymic_origin_and_companionship
_ORIG_M9_FN = sm.clean_fake_name_apostrophes
_ORIG_M10_FN = _mutator_comma_before_czy


def _get_mutator_specs() -> List[Tuple[int, str, Callable[[str], str], Callable[[str], str], Callable[[str], bool]]]:
    """Returns ordered specifications for all 10 isolated Polish mutators (Probe 1)."""
    return [
        (1, "sanitize_toponymic_preposition_governance", sm.sanitize_toponymic_preposition_governance, _ORIG_M1_FN, _prefilter_m1),
        (2, "sanitize_genitive_of_negation", sm.sanitize_genitive_of_negation, _ORIG_M2_FN, _prefilter_m2),
        (3, "sanitize_lexical_text", sm.sanitize_lexical_text, _ORIG_M3_FN, _prefilter_m3),
        (4, "sanitize_pronominal_somatic_possession", sm.sanitize_pronominal_somatic_possession, _ORIG_M4_FN, _prefilter_m4),
        (5, "sanitize_deictic_motion_vector", sm.sanitize_deictic_motion_vector, _ORIG_M5_FN, _prefilter_m5),
        (6, "sanitize_sensory_pleonasm", sm.sanitize_sensory_pleonasm, _ORIG_M6_FN, _prefilter_m6),
        (7, "sanitize_toponymic_pleonasms_and_stuttering", sm.sanitize_toponymic_pleonasms_and_stuttering, _ORIG_M7_FN, _prefilter_m7),
        (8, "sanitize_toponymic_origin_and_companionship", sm.sanitize_toponymic_origin_and_companionship, _ORIG_M8_FN, _prefilter_m8),
        (9, "clean_fake_name_apostrophes", sm.clean_fake_name_apostrophes, _ORIG_M9_FN, _prefilter_m9),
        (10, "strip_binary_alt_comma_before_czy", _mutator_comma_before_czy, _ORIG_M10_FN, _prefilter_m10),
    ]


def extract_diff_spans(before: str, after: str, max_len: int = 80) -> List[Tuple[str, str]]:
    """
    Extracts compact, readable token-level `(before_span, after_span)` pairs between `before` and `after`.
    Widens pure insertions/deletions by 1 adjacent token for readability and strips identical edge punctuation.
    """
    if before == after:
        return []
    b_clean = _ASS_TAG_RE.sub("", before).replace(r"\N", r" \N ").strip()
    a_clean = _ASS_TAG_RE.sub("", after).replace(r"\N", r" \N ").strip()
    if b_clean == a_clean:
        b_clean, a_clean = before, after

    b_toks = re.findall(r"\S+", b_clean)
    a_toks = re.findall(r"\S+", a_clean)
    if not b_toks and not a_toks:
        return [(before[:max_len], after[:max_len])]

    sm_diff = SequenceMatcher(None, b_toks, a_toks, autojunk=False)
    opcodes = sm_diff.get_opcodes()

    # Merge nearby non-equal ops separated by at most 1 short equal token
    merged_ranges: List[Tuple[int, int, int, int]] = []
    for tag, i1, i2, j1, j2 in opcodes:
        if tag == "equal":
            continue
        if merged_ranges:
            pi1, pi2, pj1, pj2 = merged_ranges[-1]
            if (i1 - pi2) <= 1 and (j1 - pj2) <= 1 and (i2 - pi1) <= 6:
                merged_ranges[-1] = (pi1, i2, pj1, j2)
                continue
        merged_ranges.append((i1, i2, j1, j2))

    spans: List[Tuple[str, str]] = []
    for i1, i2, j1, j2 in merged_ranges:
        if i1 == i2 or j1 == j2:
            if i1 > 0 and j1 > 0:
                i1 -= 1
                j1 -= 1
            elif i2 < len(b_toks) and j2 < len(a_toks):
                i2 += 1
                j2 += 1
        b_span = " ".join(b_toks[i1:i2]).replace(r" \N ", r"\N").strip()
        a_span = " ".join(a_toks[j1:j2]).replace(r" \N ", r"\N").strip()
        while (
            len(b_span) > 1
            and len(a_span) > 1
            and b_span[-1] == a_span[-1]
            and b_span[-1] in ".!?:;\"'”»"
        ):
            b_span = b_span[:-1]
            a_span = a_span[:-1]
        if b_span != a_span:
            spans.append((b_span[:max_len], a_span[:max_len]))
    return spans or [(b_clean[:max_len], a_clean[:max_len])]


class MutatorProbeTracker:
    """Tracks isolated mutations, idempotence errors, diff patterns, and diverse series examples."""

    def __init__(
        self,
        order: int,
        mutator_id: str,
        fn: Callable[[str], str],
        orig_fn: Callable[[str], str],
        prefilter: Callable[[str], bool],
        max_examples: int = 25,
        module_name: str = "series_memory.py",
        top_diff_k: int = 30,
    ):
        self.order = order
        self.mutator_id = mutator_id
        self.fn = fn
        self.use_prefilter = (fn is orig_fn)
        self.prefilter = prefilter
        self.max_examples = max_examples
        self.module_name = module_name
        self.top_diff_k = top_diff_k

        self.mutated_lines_count = 0
        self.affected_series: Set[str] = set()
        self.idempotence_failures = 0
        self.diff_patterns: Counter[Tuple[str, str]] = Counter()
        self._seen_example_series: Set[str] = set()
        self._diverse_examples: List[Dict[str, Any]] = []
        self._fallback_examples: List[Dict[str, Any]] = []
        self._seen_full_pairs: Set[Tuple[str, str]] = set()
        self._idem_examples: List[Dict[str, Any]] = []

    def check_line(self, line_text: str, series_folder: str, episode_id: str) -> None:
        if not line_text:
            return
        if self.use_prefilter and not self.prefilter(line_text):
            return
        out = self.fn(line_text)
        if out == line_text:
            return

        self.mutated_lines_count += 1
        self.affected_series.add(series_folder)

        out2 = self.fn(out)
        is_idem = (out2 == out)
        if not is_idem:
            self.idempotence_failures += 1
            if len(self._idem_examples) < 10:
                self._idem_examples.append({
                    "series": series_folder,
                    "episode_id": episode_id,
                    "before": line_text[:200],
                    "after_1": out[:200],
                    "after_2": out2[:200],
                })

        for b_span, a_span in extract_diff_spans(line_text, out):
            self.diff_patterns[(b_span, a_span)] += 1

        pair_key = (line_text[:120], out[:120])
        if pair_key not in self._seen_full_pairs and (
            len(self._diverse_examples) < self.max_examples or len(self._fallback_examples) < self.max_examples
        ):
            self._seen_full_pairs.add(pair_key)
            rec = {
                "series": series_folder,
                "episode_id": episode_id,
                "before": line_text[:220],
                "after": out[:220],
                "idempotent": is_idem,
            }
            if series_folder not in self._seen_example_series and len(self._diverse_examples) < self.max_examples:
                self._seen_example_series.add(series_folder)
                self._diverse_examples.append(rec)
            elif len(self._fallback_examples) < self.max_examples:
                self._fallback_examples.append(rec)

    def to_dict(self, total_dialogue_lines: int) -> Dict[str, Any]:
        rate = round(100000.0 * self.mutated_lines_count / total_dialogue_lines, 2) if total_dialogue_lines > 0 else 0.0
        merged_examples = list(self._diverse_examples)
        if len(merged_examples) < self.max_examples:
            needed = self.max_examples - len(merged_examples)
            merged_examples.extend(self._fallback_examples[:needed])
        top_diffs = [
            {"before": b, "after": a, "count": int(cnt)}
            for (b, a), cnt in self.diff_patterns.most_common(self.top_diff_k)
        ]
        return {
            "id": self.mutator_id,
            "order": self.order,
            "module": self.module_name,
            "mutated_lines_count": int(self.mutated_lines_count),
            "mutation_rate_per_100k": rate,
            "affected_series_count": len(self.affected_series),
            "idempotence_failures": int(self.idempotence_failures),
            "top_diff_patterns": top_diffs,
            "examples": merged_examples[: self.max_examples],
            "idempotence_failure_examples": self._idem_examples,
        }


# Probe 2: Actor Name Collector & Morphological Pathology Detectors
_ACTOR_TECH_STOP_LOWER: frozenset[str] = frozenset(
    {str(t).strip().lower() for t in sm._ACTOR_MODE_TOKENS}
    | {str(t).strip().lower() for t in md._UNRESOLVABLE_TECHNICAL_TOKENS}
    | {str(t).strip().lower() for t in sm.GENERIC_CATEGORY_TAGS}
    | {md.normalize_ascii_diacritics(str(t).strip()).lower() for t in sm.GENERIC_CATEGORY_TAGS}
)
_DECL_CASES: Tuple[str, ...] = ("M", "D", "C", "B", "N", "Ms", "W")
_PL_CASE_ALLOWED_CHARS: frozenset[str] = frozenset(
    "aąbcćdeęfghijklłmnńoóprsśtuwyzźż"
    "AĄBCĆDEĘFGHIJKLŁMNŃOÓPRSŚTUWYZŹŻ"
    "0123456789 '-."
)
_SOFT_CONSONANT_VOWEL_RE = re.compile(r"[ćńśź][aąeęioóuy]", re.IGNORECASE)
_DOUBLE_VOWEL_RE = re.compile(r"(aa|ee|ii|oo|uu|yy|ąą|ęę|óó)", re.IGNORECASE)
_CONSONANT_IA_END_RE = re.compile(r"[bcćdfghjklłmnńprsśtwzźż]ia$", re.IGNORECASE)
_APOSTROPHE_LOC_ORTHO_RE = re.compile(r"'(?:cie|dzie)\b", re.IGNORECASE)
_GEMINATE_E_END_RE = re.compile(r"([bcdfghjklmnpqrstvwxz])\1e$", re.IGNORECASE)
_MULTI_JOINER_ALPHA_RE = re.compile(r"\s+(?:and|i|or|vs\.?|x)\s+", re.IGNORECASE)
_MULTI_COMMA_PARTS_RE = re.compile(r"\s*,\s*")
_ACTOR_PAREN_INNER_RE = re.compile(r"\(([^)]{1,60})\)")
_TECH_SLASH_EXTRA: frozenset[str] = frozenset(
    {str(t).strip().lower() for t in sm._ACTOR_MODE_TOKENS}
    | {str(t).strip().lower() for t in md._UNRESOLVABLE_TECHNICAL_TOKENS}
    | {str(t).strip().lower() for t in sm.GENERIC_CATEGORY_TAGS}
)


def normalize_actor_name_for_declension(raw_actor: str) -> Optional[str]:
    """
    Normalizes an ASS Name-column label for Probe 2 declension testing:
    - strips (...) / [...] / {...} mode qualifiers via metadata.normalize_actor_tag,
    - strips '/' and '\\' mode tokens while rejecting multi-speaker delimited labels,
    - rejects technical/generic labels from _ACTOR_MODE_TOKENS / _UNRESOLVABLE_TECHNICAL_TOKENS / GENERIC_CATEGORY_TAGS,
    - retains exclusively 1-2 word capitalized proper-name candidates without digits.
    """
    raw = str(raw_actor or "").strip()
    if not raw:
        return None
    if any(sep in raw for sep in (";", "&", "+")):
        return None

    clean_parens, _ = md.normalize_actor_tag(raw)
    clean_parens = re.sub(r"\s+", " ", clean_parens).strip()
    if not clean_parens:
        return None
    if "," in clean_parens or _MULTI_JOINER_ALPHA_RE.search(clean_parens):
        return None

    if "/" in clean_parens or "\\" in clean_parens:
        parts = [p.strip() for p in re.split(r"[\\/]", clean_parens) if p.strip()]
        non_tech = [
            p for p in parts
            if p.lower() not in _ACTOR_TECH_STOP_LOWER
            and md.normalize_ascii_diacritics(p).lower() not in _ACTOR_TECH_STOP_LOWER
        ]
        if len(non_tech) != 1:
            return None
        cand = non_tech[0]
    else:
        cand = clean_parens

    cand = re.sub(r"\s+", " ", cand).strip(" \"'„”«»-–—")
    if not cand or any(ch.isdigit() for ch in cand):
        return None

    cand_low = cand.lower()
    cand_ascii = md.normalize_ascii_diacritics(cand).lower()
    if cand_low in _ACTOR_TECH_STOP_LOWER or cand_ascii in _ACTOR_TECH_STOP_LOWER:
        return None

    words = cand.split()
    if len(words) < 1 or len(words) > 2:
        return None
    if len(words) == 1 and len(re.findall(r"[A-Za-zĄĆĘŁŃÓŚŹŻąćęłńóśźż]", words[0])) < 2:
        return None
    for w in words:
        if not w[0].isupper() or not any(ch.isalpha() for ch in w):
            return None
    if all(w.lower() in _ACTOR_TECH_STOP_LOWER for w in words):
        return None
    return cand


def _check_apostrophe_pathology(nom: str, val: str) -> Optional[str]:
    if "'" not in val:
        return None
    if _APOSTROPHE_LOC_ORTHO_RE.search(val):
        return "spurious palatal apostrophe ('cie/'dzie)"

    if val.count("'") <= nom.count("'"):
        return None

    for idx, ch in enumerate(val):
        if ch != "'":
            continue
        prev = val[idx - 1] if idx > 0 else ""
        if not prev or prev.lower() != "e":
            return f"apostrophe after non-silent-{prev or 'start'!r}"
        # Extract token prefix up to and including this 'e'
        start = idx
        while start > 0 and (val[start - 1].isalpha() or val[start - 1] == "-"):
            start -= 1
        stem_word = val[start:idx]
        stem_low = stem_word.lower()
        if (
            sm.is_japanese_cv_mora_e_name(stem_word)
            or stem_low in sm.JAPANESE_VOWEL_E_NAMES
            or bool(_GEMINATE_E_END_RE.search(stem_word))
        ):
            return f"apostrophe on pronounced -e stem {stem_word!r}"
    return None


def detect_declension_pathologies(
    name: str,
    decl: Dict[str, str],
    gender: str = "MALE",
) -> List[Tuple[str, str]]:
    """
    Inspects a 7-case Polish declension dictionary for 6 deterministic morphological pathology classes:
    - DOUBLE_VOWEL_COLLISION
    - APOSTROPHE_ARTIFACT
    - SOFT_CONSONANT_ORTHO_CORRUPTION
    - FOREIGN_GLYPH_OR_NON_PL_CHAR
    - EMPTY_OR_TRUNCATED_CASE
    - UNEXPECTED_DECLENSION_OF_INVARIABLE
    """
    findings: List[Tuple[str, str]] = []
    seen_codes: Set[str] = set()

    def _emit(code: str, detail: str) -> None:
        if code not in seen_codes:
            seen_codes.add(code)
            findings.append((code, detail))

    nom = str((decl or {}).get("M") or name or "").strip()
    if not decl or not nom:
        _emit("EMPTY_OR_TRUNCATED_CASE", "missing nominative or empty declension dict")
        return findings

    nom_low = nom.lower()
    nom_soft_cnt = len(_SOFT_CONSONANT_VOWEL_RE.findall(nom_low))
    nom_dv_counts = Counter(m.lower() for m in _DOUBLE_VOWEL_RE.findall(nom_low))
    is_fem = str(gender or "").upper() == "FEMALE"
    nom_words = nom.split()
    is_fem_invariable_candidate = (
        is_fem
        and len(nom_words) <= 2
        and not any(w.lower().endswith("a") for w in nom_words)
        and nom_words[0][-1].lower() in ("i", "o", "u", "e")
        and nom_low not in sm.KNOWN_HEAD_NOUN_DECLENSIONS
    )

    for case_key in _DECL_CASES:
        if case_key not in decl:
            _emit("EMPTY_OR_TRUNCATED_CASE", f"missing case {case_key}")
            continue
        raw_val = decl.get(case_key)
        val = str(raw_val if raw_val is not None else "").strip()
        if not val or len(val) < len(nom) - 2:
            _emit("EMPTY_OR_TRUNCATED_CASE", f"{case_key}={val!r} vs M={nom!r}")
            continue

        val_low = val.lower()

        bad_chars = [c for c in val if c not in _PL_CASE_ALLOWED_CHARS and c not in nom]
        if bad_chars:
            _emit("FOREIGN_GLYPH_OR_NON_PL_CHAR", f"{case_key}={val!r} bad={bad_chars[:3]}")

        if len(_SOFT_CONSONANT_VOWEL_RE.findall(val_low)) > nom_soft_cnt:
            _emit("SOFT_CONSONANT_ORTHO_CORRUPTION", f"{case_key}={val!r}")

        val_dv_counts = Counter(m.lower() for m in _DOUBLE_VOWEL_RE.findall(val_low))
        for dv, cnt in val_dv_counts.items():
            if cnt > nom_dv_counts.get(dv, 0):
                # Legal Polish grammar: consonant + 'ia' -> 'ii' in D/C/Ms (-C+ia -> -C+ii)
                if (
                    dv == "ii"
                    and case_key in ("D", "C", "Ms")
                    and val_low.endswith("ii")
                    and bool(_CONSONANT_IA_END_RE.search(nom_low))
                    and cnt == nom_dv_counts.get("ii", 0) + 1
                ):
                    continue
                _emit("DOUBLE_VOWEL_COLLISION", f"{case_key}={val!r} ({dv})")
                break

        ap_err = _check_apostrophe_pathology(nom, val)
        if ap_err:
            _emit("APOSTROPHE_ARTIFACT", f"{case_key}={val!r}: {ap_err}")

        if is_fem_invariable_candidate and case_key != "M" and val != nom:
            _emit("UNEXPECTED_DECLENSION_OF_INVARIABLE", f"{case_key}={val!r} != {nom!r}")

    return findings


def evaluate_declension_domain(
    actor_freq: Counter[str],
    min_actor_freq: int = 3,
    top_k: int = 20,
) -> Dict[str, Any]:
    """Runs Probe 2 across all unique normalized actor names meeting `min_actor_freq` in MALE and FEMALE."""
    eligible = [
        (name, int(cnt))
        for name, cnt in actor_freq.most_common()
        if cnt >= max(1, int(min_actor_freq))
    ]
    pathology_classes = (
        "DOUBLE_VOWEL_COLLISION",
        "APOSTROPHE_ARTIFACT",
        "SOFT_CONSONANT_ORTHO_CORRUPTION",
        "FOREIGN_GLYPH_OR_NON_PL_CHAR",
        "EMPTY_OR_TRUNCATED_CASE",
        "UNEXPECTED_DECLENSION_OF_INVARIABLE",
    )
    counts: Counter[str] = Counter()
    unique_names_by_cls: Dict[str, Set[str]] = defaultdict(set)
    weighted_by_cls: Counter[str] = Counter()
    examples_by_cls: Dict[str, List[Dict[str, Any]]] = {c: [] for c in pathology_classes}
    overall_scored: List[Tuple[int, int, str, Dict[str, Any]]] = []

    for name, freq in eligible:
        for gender in ("MALE", "FEMALE"):
            decl = sm.generate_polish_name_declension(name, gender=gender)
            hits = detect_declension_pathologies(name, decl, gender=gender)
            if not hits:
                continue
            hit_codes = [c for c, _ in hits]
            entry = {
                "name": name,
                "gender": gender,
                "freq": freq,
                "cases": {k: str(decl.get(k, "")) for k in _DECL_CASES},
                "pathologies": hit_codes,
                "detail": "; ".join(f"{c}: {d}" for c, d in hits),
            }
            overall_scored.append((len(hit_codes), freq, f"{name}:{gender}", entry))
            for code, detail in hits:
                counts[code] += 1
                unique_names_by_cls[code].add(name)
                weighted_by_cls[code] += freq
                if len(examples_by_cls[code]) < top_k:
                    examples_by_cls[code].append({
                        "name": name,
                        "gender": gender,
                        "freq": freq,
                        "cases": entry["cases"],
                        "detail": detail,
                    })

    overall_scored.sort(key=lambda item: (-item[0], -item[1], item[2]))
    pathologies_payload: Dict[str, Any] = {}
    for code in pathology_classes:
        pathologies_payload[code] = {
            "count": int(counts.get(code, 0)),
            "unique_names_count": len(unique_names_by_cls.get(code, set())),
            "weighted_occurrences": int(weighted_by_cls.get(code, 0)),
            "examples": examples_by_cls[code],
        }

    return {
        "min_actor_freq": int(min_actor_freq),
        "unique_names_count": len(eligible),
        "evaluated_name_gender_pairs": len(eligible) * 2,
        "total_pathology_pair_hits": int(sum(counts.values())),
        "pathologies": pathologies_payload,
        "top_20_overall_examples": [it[3] for it in overall_scored[:top_k]],
    }


def classify_multi_actor_tag(raw_actor: str) -> Optional[Tuple[str, bool]]:
    """
    Classifies a Name-column multi-speaker candidate into pattern buckets and marks whether
    series_memory._is_multi_speaker_delimited_tag already catches it.
    Returns `(pattern_name, handled_by_sm_delim)` or None if single/technical tag.
    """
    s = str(raw_actor or "").strip()
    if not s:
        return None
    handled = bool(sm._is_multi_speaker_delimited_tag(s))

    def _has_non_tech_pair(parts: Sequence[str], min_parts: int = 2, allow_short_second: bool = False) -> bool:
        non_tech = [
            p.strip() for p in parts
            if p.strip()
            and p.strip().lower() not in _TECH_SLASH_EXTRA
            and md.normalize_ascii_diacritics(p.strip()).lower() not in _TECH_SLASH_EXTRA
        ]
        if len(non_tech) < min_parts:
            return False
        alpha_lens = [len(re.findall(r"[A-Za-zĄĆĘŁŃÓŚŹŻąćęłńóśźż]", p)) for p in non_tech]
        if allow_short_second:
            return alpha_lens[0] >= 2 and sum(1 for al in alpha_lens if al >= 1) >= min_parts
        return sum(1 for al in alpha_lens if al >= 2) >= min_parts

    # Inspect outer expression (with parenthetical qualifiers removed) so mode tags inside (...)
    # such as 'Hero (off/fb)' never false-trigger multi-speaker rules.
    outer = _ACTOR_PAREN_INNER_RE.sub("", s).strip()

    if ";" in outer:
        parts = [p.strip() for p in outer.split(";") if p.strip()]
        if _has_non_tech_pair(parts):
            return ("SEMICOLON_JOINER", handled)
    if "&" in outer:
        parts = [p.strip() for p in outer.split("&") if p.strip()]
        if _has_non_tech_pair(parts):
            return ("AMPERSAND_JOINER", handled)
    if "+" in outer:
        parts = [p.strip() for p in outer.split("+") if p.strip()]
        if _has_non_tech_pair(parts):
            return ("PLUS_JOINER", handled)
    if "/" in outer or "\\" in outer:
        parts = [p.strip() for p in re.split(r"[\\/]", outer) if p.strip()]
        has_mode = any(p.lower() in sm._ACTOR_MODE_TOKENS for p in parts)
        if _has_non_tech_pair(parts):
            if has_mode:
                return ("SLASH_MULTI_WITH_MODE", handled)
            return ("SLASH_MULTI_PURE", handled)

    if _MULTI_JOINER_ALPHA_RE.search(outer):
        m_sep = _MULTI_JOINER_ALPHA_RE.search(outer)
        sep_low = m_sep.group(0).strip().lower().rstrip(".") if m_sep else ""
        parts = _MULTI_JOINER_ALPHA_RE.split(outer)
        if _has_non_tech_pair(parts, allow_short_second=True):
            if sep_low in ("x", "vs"):
                return ("WORD_JOINER_X_VS", handled)
            return ("WORD_JOINER_AND_I", handled)

    if "," in outer:
        parts = [p.strip() for p in _MULTI_COMMA_PARTS_RE.split(outer) if p.strip()]
        if len(parts) >= 3 and _has_non_tech_pair(parts, min_parts=3, allow_short_second=True):
            return ("COMMA_3PLUS", handled)
        if len(parts) == 2 and _has_non_tech_pair(parts, min_parts=2):
            return ("COMMA_2PART", handled)

    for m_par in _ACTOR_PAREN_INNER_RE.finditer(s):
        inside = m_par.group(1).strip()
        if any(sep in inside for sep in (";", "&", "+", "/", ", ")):
            sub_p = [p.strip() for p in re.split(r"\s*(?:[;&+/]|,\s*)\s*", inside) if p.strip()]
            if _has_non_tech_pair(sub_p):
                return ("PAREN_MULTI", handled)
    return None


def compute_temporal_iou(ev_a: pysubs2.SSAEvent, ev_b: pysubs2.SSAEvent) -> float:
    """Computes intersection-over-union (IoU) in [0.0, 1.0] for two subtitle time intervals."""
    sa, ea = int(ev_a.start), int(ev_a.end)
    sb, eb = int(ev_b.start), int(ev_b.end)
    if ea <= sa or eb <= sb:
        return 0.0
    inter = max(0, min(ea, eb) - max(sa, sb))
    if inter <= 0:
        return 0.0
    union = max(ea, eb) - min(sa, sb)
    return inter / union if union > 0 else 0.0


def _resolve_episode_sub_paths(
    rec: Dict[str, Any],
    extracted_map: Dict[str, Dict[str, Any]],
) -> Tuple[Optional[Path], Optional[Path]]:
    rk = str(rec.get("record_key") or "")
    ex_rec = extracted_map.get(rk) or {}

    pl_path: Optional[Path] = None
    for cand in (rec.get("ext_pl_path"), ex_rec.get("pl_path"), rec.get("pl_path")):
        if cand:
            p = Path(str(cand))
            if p.exists() and p.is_file():
                pl_path = p
                break

    en_path: Optional[Path] = None
    for cand in (rec.get("ext_en_path"), ex_rec.get("en_path"), rec.get("en_path")):
        if cand:
            p = Path(str(cand))
            if p.exists() and p.is_file():
                en_path = p
                break

    return pl_path, en_path


def _collect_ep_bare_cap_n_words(subs: pysubs2.SSAFile) -> Set[str]:
    words: Set[str] = set()
    for ev in subs.events:
        if ev.is_comment:
            continue
        raw_t = ev.text or ""
        if "N" not in raw_t or is_ass_vector_drawing(raw_t):
            continue
        no_tags = _ASS_TAG_RE.sub("", raw_t)
        for m in _MID_BARE_CAP_N_RE.finditer(no_tags):
            words.add(m.group(1))
    return words


# ---------------------------------------------------------------------------
# Phase A2+ (Probes 5-8): Coverage expansion across remaining pipeline stages
# ---------------------------------------------------------------------------

ALL_PROBE_IDS: Tuple[int, ...] = (1, 2, 3, 5, 6, 7, 8)
DEFAULT_PROBE_IDS: FrozenSet[int] = frozenset(ALL_PROBE_IDS)

_BACKREF_RE = re.compile(r"\\[1-9]")
_LEADING_INLINE_FLAGS_RE = re.compile(r"^\(\?([aiLmsux]+)\)(.*)$", re.DOTALL)
_FIX_LINE_SUFFIX_RE = re.compile(r"\s*\bL\d+\b")

_P7_HTML_TAG_RE = re.compile(r"</?(?:i|b|u|s|font|br)\b[^>]*>", re.IGNORECASE)
_PL_PREP_BEFORE_TOKEN_RE = re.compile(
    r"(?:^|[\s,(„\"'—–-])(?:w|we|na|do|od|z|ze|po|pod|nad|przed|bez|u|o|przy|ku|za|dla|przez)\s+$",
    re.IGNORECASE,
)
_UNLISTED_LAM_STEM_RE = re.compile(
    r"(?:[^aeiyuoóęądgszrktbp]łam|"
    r"(?:ch|ł|w|c|cz|rz|ż|ć|ń)łam|"
    r"^(?:o|s|na|za|prze|wy)?kłam$|"
    r"(?:z|do)wołam$|"
    r"^(?:o|po|na|roz|wy)tułam$|"
    r"^chłam$)$",
    re.IGNORECASE,
)
_CIE_WORD_RE = re.compile(r"\b([a-ząćęłńóśźż]{2,}cie)\b", re.IGNORECASE)
_CIE_PAST_COND_END_RE = re.compile(r"(?:liście|łyście|libyście|łybyście)$", re.IGNORECASE)
_EN_YOU_PLAIN_RE = re.compile(r"\byou\b", re.IGNORECASE)
_PL_2P_SG_CONTRADICT_RE = re.compile(
    r"\b(?:cię|ciebie|tobie|tobą|twój|twoj[aąeiu]\w*|jesteś|masz|wiesz|musisz|chcesz|lubisz|robisz|mówisz|widzisz)\b",
    re.IGNORECASE,
)
_SD_DUAL_GENERIC_ACTORS: FrozenSet[str] = frozenset({
    "unknown", "trio", "sign", "signs", "narrator", "credits", "staff", "op", "ed", "song",
})

_INTRA_HYPHEN_WORD_RE = re.compile(r"[A-Za-zĄĆĘŁŃÓŚŹŻąćęłńóśźż]-[A-Za-zĄĆĘŁŃÓŚŹŻąćęłńóśźż]")
_BROKEN_HYPHEN_TO_DASH_RE = re.compile(
    r"[A-Za-zĄĆĘŁŃÓŚŹŻąćęłńóśźż](?:\s*-\s*\\[Nn]\s*|\\[Nn]\s*-\s*|\s+-\s+)[A-Za-zĄĆĘŁŃÓŚŹŻąćęłńóśźż]"
)
_OUTSIDE_ASS_CMD_RE = re.compile(
    r"\\(?:pos|move|org|an\d|fs\d|fn|1?c&H|3c&H|bord|shad|clip|iclip|fad)"
)
_CRITICAL_SIGN_CMD_PATTERNS: Tuple[Tuple[str, re.Pattern], ...] = (
    ("pos", re.compile(r"\\pos\s*\(", re.IGNORECASE)),
    ("move", re.compile(r"\\move\s*\(", re.IGNORECASE)),
    ("org", re.compile(r"\\org\s*\(", re.IGNORECASE)),
    ("an", re.compile(r"\\an[1-9]\b", re.IGNORECASE)),
    ("fn", re.compile(r"\\fn[^\\}]+", re.IGNORECASE)),
    ("fs", re.compile(r"\\fs\d+", re.IGNORECASE)),
)


def parse_probes_arg(raw_probes: str) -> Set[int]:
    """Parses `--probes` ('all' or comma-separated subset of {1,2,3,5,6,7,8})."""
    cleaned = str(raw_probes or "all").strip().lower()
    if not cleaned or cleaned == "all":
        return set(ALL_PROBE_IDS)
    selected: Set[int] = set()
    for part in cleaned.split(","):
        tok = part.strip()
        if not tok:
            continue
        if not tok.isdigit():
            raise ValueError(f"Nieprawidłowy identyfikator sondy w --probes: {tok!r}")
        num = int(tok)
        if num == 4:
            continue
        if num not in DEFAULT_PROBE_IDS:
            raise ValueError(f"Nieznana sonda {num} (dozwolone: 1,2,3,5,6,7,8 lub 'all')")
        selected.add(num)
    if not selected:
        raise ValueError("Parametr --probes nie wybrał żadnej aktywnej sondy (1..8).")
    return selected


def _scope_inline_flags_for_alternation(pat_str: str) -> str:
    m = _LEADING_INLINE_FLAGS_RE.match(pat_str)
    if m:
        return f"(?{m.group(1)}:{m.group(2)})"
    return f"(?:{pat_str})"


class AvtLinterFixedReplacementsProbe:
    """
    Executes all `AVTLinter.FIXED_REPLACEMENTS` rules in strict isolation using
    fast pre-compiled block alternations + separate backreference rules.
    """

    def __init__(self, chunk_size: int = 26, max_examples_per_rule: int = 10):
        self.rules: List[Tuple[int, str, re.Pattern, Any, str]] = []
        self.backref_rules: List[Tuple[int, re.Pattern, Any, str]] = []
        non_backref: List[Tuple[int, str, re.Pattern, Any, str]] = []

        for idx, item in enumerate(avt_linter.AVTLinter.FIXED_REPLACEMENTS):
            pat_str = item[0]
            repl = item[1]
            pillar = str(item[2]) if len(item) > 2 else "Filar IV"
            c_pat = re.compile(pat_str)
            self.rules.append((idx, pat_str, c_pat, repl, pillar))
            if _BACKREF_RE.search(pat_str):
                self.backref_rules.append((idx, c_pat, repl, pillar))
            else:
                non_backref.append((idx, pat_str, c_pat, repl, pillar))

        self.blocks: List[Tuple[re.Pattern, List[Tuple[int, re.Pattern, Any, str]]]] = []
        self._build_blocks(non_backref, chunk_size=chunk_size)

        self.max_examples_per_rule = max_examples_per_rule
        self.counts: Counter[int] = Counter()
        self.idem_failures: Counter[int] = Counter()
        self.series_by_rule: Dict[int, Set[str]] = defaultdict(set)
        self.diffs_by_rule: Dict[int, Counter[Tuple[str, str]]] = defaultdict(Counter)
        self.examples_by_rule: Dict[int, List[Dict[str, Any]]] = defaultdict(list)
        self._seen_pairs_by_rule: Dict[int, Set[Tuple[str, str]]] = defaultdict(set)
        self._seen_series_ex_by_rule: Dict[int, Set[str]] = defaultdict(set)

    def _build_blocks(
        self,
        items: List[Tuple[int, str, re.Pattern, Any, str]],
        chunk_size: int,
    ) -> None:
        for start in range(0, len(items), chunk_size):
            chunk = items[start : start + chunk_size]
            self._append_chunk_with_fallback(chunk)

    def _append_chunk_with_fallback(self, chunk: List[Tuple[int, str, re.Pattern, Any, str]]) -> None:
        if not chunk:
            return
        try:
            block_pat = "|".join(_scope_inline_flags_for_alternation(x[1]) for x in chunk)
            block_re = re.compile(block_pat)
            self.blocks.append((block_re, [(x[0], x[2], x[3], x[4]) for x in chunk]))
        except re.error:
            if len(chunk) == 1:
                x = chunk[0]
                self.backref_rules.append((x[0], x[2], x[3], x[4]))
            else:
                mid = len(chunk) // 2
                self._append_chunk_with_fallback(chunk[:mid])
                self._append_chunk_with_fallback(chunk[mid:])

    def _eval_rule(
        self,
        rule_idx: int,
        c_pat: re.Pattern,
        repl: Any,
        line: str,
        series_folder: str,
        episode_id: str,
    ) -> None:
        once = c_pat.sub(repl, line)
        if once == line:
            return
        self.counts[rule_idx] += 1
        self.series_by_rule[rule_idx].add(series_folder)

        twice = c_pat.sub(repl, once)
        is_idem = (twice == once)
        if not is_idem:
            self.idem_failures[rule_idx] += 1

        for b_span, a_span in extract_diff_spans(line, once):
            self.diffs_by_rule[rule_idx][(b_span, a_span)] += 1

        pair_k = (line[:100], once[:100])
        seen_p = self._seen_pairs_by_rule[rule_idx]
        ex_list = self.examples_by_rule[rule_idx]
        if pair_k not in seen_p and len(ex_list) < self.max_examples_per_rule:
            seen_s = self._seen_series_ex_by_rule[rule_idx]
            if series_folder not in seen_s or len(ex_list) < self.max_examples_per_rule:
                seen_p.add(pair_k)
                seen_s.add(series_folder)
                rec: Dict[str, Any] = {
                    "series": series_folder,
                    "episode_id": episode_id,
                    "before": line[:200],
                    "after": once[:200],
                    "idempotent": is_idem,
                }
                if not is_idem:
                    rec["after_2"] = twice[:200]
                ex_list.append(rec)

    def check_line(self, line: str, series_folder: str, episode_id: str) -> None:
        if not line:
            return
        for block_re, block_rules in self.blocks:
            if block_re.search(line):
                for r_idx, c_pat, repl, _pillar in block_rules:
                    if c_pat.search(line):
                        self._eval_rule(r_idx, c_pat, repl, line, series_folder, episode_id)
        for r_idx, c_pat, repl, _pillar in self.backref_rules:
            if c_pat.search(line):
                self._eval_rule(r_idx, c_pat, repl, line, series_folder, episode_id)

    def to_dict(self, total_dialogue_lines: int) -> Dict[str, Any]:
        rule_meta = {idx: pillar for idx, _ps, _cp, _rp, pillar in self.rules}
        rule_pat_preview = {idx: ps[:140] for idx, ps, _cp, _rp, _pl in self.rules}
        active_idxs = sorted(
            self.counts.keys(),
            key=lambda i: (-self.counts[i], -self.idem_failures[i], i),
        )
        all_active_summary: List[Dict[str, Any]] = []
        top_40_rules: List[Dict[str, Any]] = []

        for rank_i, r_idx in enumerate(active_idxs):
            cnt = int(self.counts[r_idx])
            rate = round(100000.0 * cnt / total_dialogue_lines, 2) if total_dialogue_lines > 0 else 0.0
            base_rec = {
                "rule_idx": int(r_idx),
                "pillar_tag": rule_meta[r_idx],
                "mutated_lines_count": cnt,
                "mutation_rate_per_100k": rate,
                "affected_series_count": len(self.series_by_rule[r_idx]),
                "idempotence_failures": int(self.idem_failures[r_idx]),
            }
            all_active_summary.append(base_rec)
            if rank_i < 40:
                top_40_rules.append({
                    **base_rec,
                    "pattern_preview": rule_pat_preview[r_idx],
                    "top_diff_patterns": [
                        {"before": b, "after": a, "count": int(c)}
                        for (b, a), c in self.diffs_by_rule[r_idx].most_common(10)
                    ],
                    "examples": self.examples_by_rule[r_idx][: self.max_examples_per_rule],
                })

        return {
            "total_rules": len(self.rules),
            "active_rules_count": len(active_idxs),
            "total_mutated_events": int(sum(self.counts.values())),
            "total_idempotence_failures": int(sum(self.idem_failures.values())),
            "top_40_rules": top_40_rules,
            "active_rules_summary": all_active_summary,
        }


class Phase7HygieneProbe:
    """Runs `EpisodeQualityGate._run_phase_7_hygiene` on light dialogue events with idempotence check."""

    def __init__(self, max_examples: int = 25):
        self.gate = avt_linter.EpisodeQualityGate()
        self._ev1 = pysubs2.SSAEvent(start=0, end=4000, style="Main", name="", text="")
        self._ev2 = pysubs2.SSAEvent(start=0, end=4000, style="Main", name="", text="")
        self.max_examples = max_examples
        self.mutated_lines_count = 0
        self.affected_series: Set[str] = set()
        self.idempotence_failures = 0
        self.fix_labels: Counter[str] = Counter()
        self.diff_patterns: Counter[Tuple[str, str]] = Counter()
        self._diverse_examples: List[Dict[str, Any]] = []
        self._fallback_examples: List[Dict[str, Any]] = []
        self._seen_series: Set[str] = set()
        self._seen_pairs: Set[Tuple[str, str]] = set()

    def check_line(self, line: str, series_folder: str, episode_id: str) -> None:
        if not line:
            return
        self._ev1.text = line
        fixes1: List[str] = []
        self.gate._run_phase_7_hygiene(
            self._ev1,
            0,
            fixes1,
            is_sign=False,
            enforce_line_split=False,
            report_cps_fixes=False,
            text_before=line,
            strict_positive_domain=True,
        )
        once = self._ev1.text or ""
        if once == line:
            return

        self.mutated_lines_count += 1
        self.affected_series.add(series_folder)

        for lbl in fixes1:
            norm_lbl = _FIX_LINE_SUFFIX_RE.sub("", str(lbl or "")).strip()[:120]
            if norm_lbl:
                self.fix_labels[norm_lbl] += 1

        self._ev2.text = once
        fixes2: List[str] = []
        self.gate._run_phase_7_hygiene(
            self._ev2,
            0,
            fixes2,
            is_sign=False,
            enforce_line_split=False,
            report_cps_fixes=False,
            text_before=once,
            strict_positive_domain=True,
        )
        twice = self._ev2.text or ""
        is_idem = (twice == once)
        if not is_idem:
            self.idempotence_failures += 1

        for b_span, a_span in extract_diff_spans(line, once):
            self.diff_patterns[(b_span, a_span)] += 1

        pair_k = (line[:120], once[:120])
        if pair_k not in self._seen_pairs and (
            len(self._diverse_examples) < self.max_examples or len(self._fallback_examples) < self.max_examples
        ):
            self._seen_pairs.add(pair_k)
            rec: Dict[str, Any] = {
                "series": series_folder,
                "episode_id": episode_id,
                "fixes": [str(f)[:120] for f in fixes1[:5]],
                "before": line[:220],
                "after": once[:220],
                "idempotent": is_idem,
            }
            if not is_idem:
                rec["after_2"] = twice[:220]
            if series_folder not in self._seen_series and len(self._diverse_examples) < self.max_examples:
                self._seen_series.add(series_folder)
                self._diverse_examples.append(rec)
            elif len(self._fallback_examples) < self.max_examples:
                self._fallback_examples.append(rec)

    def to_dict(self, total_dialogue_lines: int) -> Dict[str, Any]:
        rate = round(100000.0 * self.mutated_lines_count / total_dialogue_lines, 2) if total_dialogue_lines > 0 else 0.0
        merged = list(self._diverse_examples)
        if len(merged) < self.max_examples:
            merged.extend(self._fallback_examples[: self.max_examples - len(merged)])
        return {
            "mutated_lines_count": int(self.mutated_lines_count),
            "rate_per_100k": rate,
            "affected_series_count": len(self.affected_series),
            "idempotence_failures": int(self.idempotence_failures),
            "top_25_fix_labels": [
                {"label": lbl, "count": int(cnt)}
                for lbl, cnt in self.fix_labels.most_common(25)
            ],
            "top_25_diff_patterns": [
                {"before": b, "after": a, "count": int(cnt)}
                for (b, a), cnt in self.diff_patterns.most_common(25)
            ],
            "examples": merged[: self.max_examples],
        }


def _wrap_strip_false_ablative(text: str) -> str:
    return avt_linter.strip_false_ablative_instrumental(text)[0]


def _wrap_strip_false_fem_inst(text: str) -> str:
    return avt_linter.strip_false_feminine_instrumental(text)[0]


def _wrap_fix_masc_voc_tz(text: str) -> str:
    return avt_linter.fix_masculine_vocative_tz(text)[0]


def _wrap_fix_hybrid_ty_jestescie(text: str) -> str:
    return avt_linter.fix_hybrid_ty_jestescie(text)[0]


def _build_probe5_standalone_trackers() -> List[MutatorProbeTracker]:
    return [
        MutatorProbeTracker(
            1, "strip_false_ablative_instrumental", _wrap_strip_false_ablative,
            _wrap_strip_false_ablative, lambda _: True, max_examples=20, module_name="avt_linter.py", top_diff_k=20,
        ),
        MutatorProbeTracker(
            2, "strip_false_feminine_instrumental", _wrap_strip_false_fem_inst,
            _wrap_strip_false_fem_inst, lambda _: True, max_examples=20, module_name="avt_linter.py", top_diff_k=20,
        ),
        MutatorProbeTracker(
            3, "fix_masculine_vocative_tz", _wrap_fix_masc_voc_tz,
            _wrap_fix_masc_voc_tz, lambda _: True, max_examples=20, module_name="avt_linter.py", top_diff_k=20,
        ),
        MutatorProbeTracker(
            4, "fix_hybrid_ty_jestescie", _wrap_fix_hybrid_ty_jestescie,
            _wrap_fix_hybrid_ty_jestescie, lambda _: True, max_examples=20, module_name="avt_linter.py", top_diff_k=20,
        ),
    ]


def _wrap_tr_strip_honorifics(text: str) -> str:
    return tr._strip_inflected_jp_honorifics(text, series_bible=None)


def _wrap_tr_sanitize_sub(text: str) -> str:
    return tr.sanitize_sub_text(text, is_ass=True)


def _build_probe6a_postproc_trackers() -> List[MutatorProbeTracker]:
    return [
        MutatorProbeTracker(
            1, "_strip_inflected_jp_honorifics", _wrap_tr_strip_honorifics,
            _wrap_tr_strip_honorifics, lambda _: True, max_examples=20, module_name="translator.py", top_diff_k=20,
        ),
        MutatorProbeTracker(
            2, "_normalize_cyrillic_homoglyphs_in_latin", tr._normalize_cyrillic_homoglyphs_in_latin,
            tr._normalize_cyrillic_homoglyphs_in_latin, lambda _: True, max_examples=20, module_name="translator.py", top_diff_k=20,
        ),
        MutatorProbeTracker(
            3, "sanitize_sub_text", _wrap_tr_sanitize_sub,
            _wrap_tr_sanitize_sub, lambda _: True, max_examples=20, module_name="translator.py", top_diff_k=20,
        ),
        MutatorProbeTracker(
            4, "clean_orphaned_dialogue_dashes", tr.clean_orphaned_dialogue_dashes,
            tr.clean_orphaned_dialogue_dashes, lambda _: True, max_examples=20, module_name="translator.py", top_diff_k=20,
        ),
    ]


def _pure_visible_sign_text(raw_text: str) -> str:
    no_tags = _ASS_TAG_RE.sub("", str(raw_text or ""))
    no_tags = no_tags.replace(r"\N", " ").replace(r"\n", " ").replace(r"\h", " ")
    return re.sub(r"\s+", " ", no_tags).strip()


def _has_nested_braces(text: str) -> bool:
    depth = 0
    for ch in text:
        if ch == "{":
            depth += 1
            if depth > 1:
                return True
        elif ch == "}":
            depth -= 1
            if depth < 0:
                return True
    return depth != 0


def _detect_sign_pipeline_errors(raw_text: str, out_text: str, twice_text: str) -> List[str]:
    errs: List[str] = []
    raw_no_tags = _ASS_TAG_RE.sub("", raw_text)
    out_no_tags = _ASS_TAG_RE.sub("", out_text)

    # 1. SIGN_VERTICAL_COLUMN
    raw_segs = [s.strip() for s in re.split(r"\\[Nn]", raw_no_tags) if s.strip()]
    out_segs = [s.strip() for s in re.split(r"\\[Nn]", out_no_tags) if s.strip()]
    if len(out_segs) > len(raw_segs) and len(out_segs) >= 3:
        single_word_segs = sum(1 for seg in out_segs if len(seg.split()) <= 1)
        max_seg_len = max((len(seg) for seg in out_segs), default=0)
        if single_word_segs >= max(2, len(out_segs) - 1) or max_seg_len <= 10:
            errs.append("SIGN_VERTICAL_COLUMN")

    # 2. SIGN_HYPHEN_BROKEN_TO_DASH
    if _INTRA_HYPHEN_WORD_RE.search(raw_no_tags):
        raw_dash_cnt = len(_BROKEN_HYPHEN_TO_DASH_RE.findall(raw_no_tags))
        out_dash_cnt = len(_BROKEN_HYPHEN_TO_DASH_RE.findall(out_no_tags))
        if out_dash_cnt > raw_dash_cnt:
            errs.append("SIGN_HYPHEN_BROKEN_TO_DASH")

    # 3. SIGN_TAG_CORRUPTION
    tag_corrupted = False
    raw_balanced = (raw_text.count("{") == raw_text.count("}")) and (not _has_nested_braces(raw_text))
    out_balanced = (out_text.count("{") == out_text.count("}")) and (not _has_nested_braces(out_text))
    if raw_balanced and not out_balanced:
        tag_corrupted = True
    elif _OUTSIDE_ASS_CMD_RE.search(out_no_tags) and not _OUTSIDE_ASS_CMD_RE.search(raw_no_tags):
        tag_corrupted = True
    else:
        raw_tags_blob = " ".join(_ASS_TAG_RE.findall(raw_text))
        out_tags_blob = " ".join(_ASS_TAG_RE.findall(out_text))
        for _cmd_name, cmd_re in _CRITICAL_SIGN_CMD_PATTERNS:
            if cmd_re.search(raw_tags_blob) and not cmd_re.search(out_tags_blob):
                tag_corrupted = True
                break
    if tag_corrupted:
        errs.append("SIGN_TAG_CORRUPTION")

    # 4. SIGN_TEXT_MUTATION
    if _pure_visible_sign_text(raw_text) != _pure_visible_sign_text(out_text):
        errs.append("SIGN_TEXT_MUTATION")

    # 5. SIGN_IDEMPOTENCE_FAILURE
    if twice_text != out_text:
        errs.append("SIGN_IDEMPOTENCE_FAILURE")

    return errs


class SignPipelineProbe:
    """
    Deduplicates unique screen signs (up to `max_unique_signs`) and stress-tests the
    production Sign/Typesetting transformation chain with 5 hard error classes.
    """

    ERROR_CLASSES: Tuple[str, ...] = (
        "SIGN_VERTICAL_COLUMN",
        "SIGN_HYPHEN_BROKEN_TO_DASH",
        "SIGN_TAG_CORRUPTION",
        "SIGN_TEXT_MUTATION",
        "SIGN_IDEMPOTENCE_FAILURE",
    )

    def __init__(self, max_unique_signs: int = 150000, max_examples: int = 20):
        self.max_unique_signs = max_unique_signs
        self.max_examples = max_examples
        self.total_sign_occurrences = 0
        self.capped_overflow_occurrences = 0
        self.unique_signs: Dict[str, Dict[str, Any]] = {}

    def add_occurrence(
        self,
        raw_text: str,
        style_obj: Any,
        series_folder: str,
        episode_id: str,
    ) -> None:
        if not _pure_visible_sign_text(raw_text):
            return
        self.total_sign_occurrences += 1
        rec = self.unique_signs.get(raw_text)
        if rec is not None:
            rec["count"] += 1
            rec["series"].add(series_folder)
            return
        if len(self.unique_signs) < self.max_unique_signs:
            self.unique_signs[raw_text] = {
                "style_obj": style_obj,
                "sample_series": series_folder,
                "sample_episode_id": episode_id,
                "count": 1,
                "series": {series_folder},
            }
        else:
            self.capped_overflow_occurrences += 1

    @staticmethod
    def run_production_sign_chain(raw_sign_text: str, style_obj: Any, gate: Any) -> str:
        ts_prefix, body = tr.extract_typesetting_tags(raw_sign_text)
        is_ml_clip = r"\pos(" in (ts_prefix or "")
        p1 = tr.sanitize_ts_prefix_for_translation(ts_prefix or "", preserve_clip=is_ml_clip)
        p2 = TypesettingColorMatcher.ensure_sign_contrast(p1, style=style_obj)
        b1 = tr._strip_spurious_positioned_sign_parens(
            body,
            orig_en="",
            ts_prefix=(p2 or ts_prefix or ""),
        )
        stage1 = f"{p2}{b1}"
        stage2 = avt_formatter.split_subtitle_syntactically(stage1, is_ass=True, is_sign=True)
        return gate.normalize_ass_tags_and_sign_layout(stage2, is_sign=True)

    def evaluate(self) -> Dict[str, Any]:
        gate = avt_linter.EpisodeQualityGate()
        uniq_counts: Counter[str] = Counter()
        weighted_occ: Counter[str] = Counter()
        series_by_err: Dict[str, Set[str]] = defaultdict(set)
        examples_by_err: Dict[str, List[Dict[str, Any]]] = {c: [] for c in self.ERROR_CLASSES}
        seen_ex_series: Dict[str, Set[str]] = {c: set() for c in self.ERROR_CLASSES}

        evaluated_unique = len(self.unique_signs)
        mutated_unique_count = 0

        for raw_text, rec in self.unique_signs.items():
            style_obj = rec["style_obj"]
            stage3 = self.run_production_sign_chain(raw_text, style_obj, gate)
            if stage3 != raw_text:
                mutated_unique_count += 1
            stage4 = self.run_production_sign_chain(stage3, style_obj, gate)
            errs = _detect_sign_pipeline_errors(raw_text, stage3, stage4)
            if not errs:
                continue

            occ = int(rec["count"])
            s_set = rec["series"]
            for ecode in errs:
                uniq_counts[ecode] += 1
                weighted_occ[ecode] += occ
                series_by_err[ecode].update(s_set)
                ex_list = examples_by_err[ecode]
                if len(ex_list) < self.max_examples:
                    ss_set = seen_ex_series[ecode]
                    if rec["sample_series"] not in ss_set or len(ex_list) < self.max_examples // 2:
                        ss_set.add(rec["sample_series"])
                        ex_rec: Dict[str, Any] = {
                            "series": rec["sample_series"],
                            "episode_id": rec["sample_episode_id"],
                            "occurrences": occ,
                            "series_count": len(s_set),
                            "before": raw_text[:220],
                            "after": stage3[:220],
                        }
                        if ecode == "SIGN_IDEMPOTENCE_FAILURE":
                            ex_rec["after_2"] = stage4[:220]
                        ex_list.append(ex_rec)

        classes_out: Dict[str, Dict[str, Any]] = {}
        for ecode in self.ERROR_CLASSES:
            uc = int(uniq_counts[ecode])
            classes_out[ecode] = {
                "unique_signs_count": uc,
                "pct_of_unique_signs": round(100.0 * uc / evaluated_unique, 3) if evaluated_unique > 0 else 0.0,
                "weighted_occurrences": int(weighted_occ[ecode]),
                "affected_series_count": len(series_by_err[ecode]),
                "examples": examples_by_err[ecode],
            }

        return {
            "total_sign_occurrences": int(self.total_sign_occurrences),
            "unique_signs_evaluated": int(evaluated_unique),
            "max_unique_signs_cap": int(self.max_unique_signs),
            "capped_overflow_occurrences": int(self.capped_overflow_occurrences),
            "mutated_unique_signs_count": int(mutated_unique_count),
            "error_classes": classes_out,
        }


def _find_matched_2p_cie_tokens_in_line(pl_clean_no_quotes: str) -> Set[str]:
    """Mirrors `e1_gate._find_matched_2p_pl_token` returning all bare -cie matches on the line."""
    matched: Set[str] = set()
    if not pl_clean_no_quotes:
        return matched
    masked = e1_gate._COURTLY_WASZA_TITLE_RE.sub(" ", pl_clean_no_quotes)
    for pat in (e1_gate._PL_2P_PAST_COND_RE, e1_gate._PL_2P_PRES_IMP_RE):
        for m in pat.finditer(masked):
            tok = m.group(1)
            tok_low = tok.lower()
            if not tok_low.endswith("cie"):
                continue
            if tok_low in e1_gate.POLISH_NON_VERB_CIE_SSOT:
                continue
            if e1_gate.is_prepositional_non_verb_cie(masked, m.start()):
                continue
            matched.add(tok_low)
    return matched


class Probe7GateAndMorphTracker:
    """
    Probe 7: Tracks all 10 remaining single-line `audit_e1_gate.py` detectors
    plus 3 morphological/register blindspot probes (`MORPH_UNLISTED_NON_VERB_LAM`,
    `MORPH_NON_PREPOSITIONAL_CIE_NOUNS`, `GATE_TV_REGISTER_SIGNALS`).
    """

    DETECTOR_NAMES: Tuple[str, ...] = (
        "LITMUS_BROKEN_ASS_TAG",
        "LITMUS_STRAY_BACKSLASH",
        "LITMUS_UNBALANCED_ASS_PARENS",
        "LITMUS_HTML_TAG_LEAK",
        "LITMUS_CONTROL_CHAR_LEAK",
        "LITMUS_HONORIFIC_LEAK",
        "LITMUS_BAD_ELLIPSIS",
        "LITMUS_ORPHAN_LINE_BREAK",
        "LITMUS_DOUBLE_NEWLINE",
        "LITMUS_DOUBLE_OR_BROKEN_TITLE",
    )

    def __init__(self, max_examples: int = 20):
        self.max_examples = max_examples
        self.det_counts: Counter[str] = Counter()
        self.det_series: Dict[str, Set[str]] = defaultdict(set)
        self.det_examples: Dict[str, List[Dict[str, Any]]] = {d: [] for d in self.DETECTOR_NAMES}

        # 7b-1: MORPH_UNLISTED_NON_VERB_LAM
        self.lam_counts: Counter[str] = Counter()
        self.lam_series: Dict[str, Set[str]] = defaultdict(set)
        self.lam_reasons: Dict[str, Set[str]] = defaultdict(set)
        self.lam_examples_by_tok: Dict[str, List[Dict[str, Any]]] = defaultdict(list)

        # 7b-2: MORPH_NON_PREPOSITIONAL_CIE_NOUNS
        self.cie_bare_counts: Counter[str] = Counter()
        self.cie_prep_counts: Counter[str] = Counter()
        self.cie_matched_2p_bare_counts: Counter[str] = Counter()
        self.cie_series: Dict[str, Set[str]] = defaultdict(set)
        self.cie_bare_examples: Dict[str, List[str]] = defaultdict(list)

        # 7b-3: GATE_TV_REGISTER_SIGNALS
        self.tv_informal_hits = 0
        self.tv_formal_hits = 0
        self.tv_both_hits = 0
        self.tv_informal_series: Set[str] = set()
        self.tv_formal_series: Set[str] = set()
        self.tv_informal_tokens: Counter[str] = Counter()
        self.tv_formal_tokens: Counter[str] = Counter()

    def _record_det(
        self,
        code: str,
        token_or_detail: str,
        snippet_text: str,
        series_folder: str,
        episode_id: str,
    ) -> None:
        self.det_counts[code] += 1
        self.det_series[code].add(series_folder)
        ex_list = self.det_examples[code]
        if len(ex_list) < self.max_examples:
            ex_list.append({
                "series": series_folder,
                "episode_id": episode_id,
                "match": token_or_detail[:100],
                "text": snippet_text[:200],
            })

    def check_line(
        self,
        ev: pysubs2.SSAEvent,
        series_folder: str,
        episode_id: str,
        ep_bare_cap_n_words: Set[str],
    ) -> None:
        raw_text = ev.text or ""
        if not raw_text:
            return
        if e1_gate._is_credits_or_staff_event(ev, None):
            return

        no_tags = _ASS_TAG_RE.sub("", raw_text)
        normalized_space = no_tags.replace(r"\N", " ").replace(r"\n", " ").replace(r"\h", " ")
        pl_clean_no_quotes = e1_gate._pure_onscreen_text(e1_gate._QUOTE_MASK_RE.sub(" ", no_tags))

        # 7a-1: LITMUS_BROKEN_ASS_TAG
        broken_tok = e1_gate._find_broken_ass_tag_token(no_tags, en_ref="")
        if broken_tok:
            self._record_det("LITMUS_BROKEN_ASS_TAG", broken_tok, no_tags, series_folder, episode_id)

        # 7a-2: LITMUS_STRAY_BACKSLASH
        has_stray_bs = bool(
            re.search(r"\\(?![Nnh])", no_tags)
            or re.match(r"^(?:\s)*(?:\\N[ao]\b|\\N[aeiouyóąę][a-ząćęłńóśźż]+\b)", no_tags)
            or (
                r"\NN" in no_tags
                and e1_gate._has_corrupted_double_backslash_n(
                    no_tags,
                    known_names_lower=None,
                    en_ref="",
                    le_entry=None,
                    episode_bare_cap_n_words=ep_bare_cap_n_words,
                )
            )
        )
        if has_stray_bs:
            self._record_det("LITMUS_STRAY_BACKSLASH", r"\-stray", no_tags, series_folder, episode_id)

        # 7a-3: LITMUS_UNBALANCED_ASS_PARENS
        unb_reason = ""
        if raw_text.count("{") != raw_text.count("}"):
            unb_reason = "brace_imbalance"
        else:
            for blk in _ASS_TAG_RE.findall(raw_text):
                if blk.count("(") != blk.count(")"):
                    unb_reason = "override_paren_imbalance"
                    break
            if not unb_reason and ("((" in no_tags or "))" in no_tags):
                unb_reason = "double_paren_text"
        if unb_reason:
            self._record_det("LITMUS_UNBALANCED_ASS_PARENS", unb_reason, raw_text, series_folder, episode_id)

        # 7a-4: LITMUS_HTML_TAG_LEAK
        m_html = _P7_HTML_TAG_RE.search(raw_text)
        if m_html:
            self._record_det("LITMUS_HTML_TAG_LEAK", m_html.group(0), raw_text, series_folder, episode_id)

        # 7a-5: LITMUS_CONTROL_CHAR_LEAK
        m_ctrl = e1_gate._CONTROL_CHAR_RE.search(raw_text)
        if m_ctrl:
            self._record_det("LITMUS_CONTROL_CHAR_LEAK", repr(m_ctrl.group(0)), raw_text, series_folder, episode_id)

        # 7a-6: LITMUS_HONORIFIC_LEAK
        m_hon = e1_gate._HONORIFIC_LEAK_RE.search(normalized_space)
        if m_hon:
            self._record_det("LITMUS_HONORIFIC_LEAK", m_hon.group(1), normalized_space, series_folder, episode_id)

        # 7a-7: LITMUS_BAD_ELLIPSIS
        m_ell = e1_gate._BAD_ELLIPSIS_RE.search(no_tags)
        if m_ell:
            self._record_det("LITMUS_BAD_ELLIPSIS", m_ell.group(0), no_tags, series_folder, episode_id)

        # 7a-8: LITMUS_ORPHAN_LINE_BREAK
        trimmed_nt = no_tags.strip()
        if trimmed_nt.startswith(r"\N") or trimmed_nt.endswith(r"\N") or e1_gate._ORPHAN_BREAK_RE.search(no_tags):
            self._record_det("LITMUS_ORPHAN_LINE_BREAK", "orphan_break", no_tags, series_folder, episode_id)

        # 7a-9: LITMUS_DOUBLE_NEWLINE
        if r"\N\N" in raw_text or "\n\n" in raw_text:
            self._record_det("LITMUS_DOUBLE_NEWLINE", r"\N\N", raw_text, series_folder, episode_id)

        # 7a-10: LITMUS_DOUBLE_OR_BROKEN_TITLE
        m_title = e1_gate._DOUBLE_OR_BROKEN_TITLE_RE.search(normalized_space)
        if m_title:
            self._record_det("LITMUS_DOUBLE_OR_BROKEN_TITLE", m_title.group(0), no_tags, series_folder, episode_id)

        if not pl_clean_no_quotes:
            return

        # 7b-1: MORPH_UNLISTED_NON_VERB_LAM
        if "łam" in pl_clean_no_quotes.lower():
            for m_lam in e1_gate._FEM_1P_RE.finditer(pl_clean_no_quotes):
                tok = m_lam.group(1)
                tok_low = tok.lower()
                if not tok_low.endswith("łam") or tok_low in e1_gate._PRESENT_LAM_EXCEPTIONS:
                    continue
                after_prep = bool(_PL_PREP_BEFORE_TOKEN_RE.search(pl_clean_no_quotes[: m_lam.start()]))
                non_past_stem = bool(_UNLISTED_LAM_STEM_RE.search(tok_low))
                if after_prep or non_past_stem:
                    self.lam_counts[tok_low] += 1
                    self.lam_series[tok_low].add(series_folder)
                    if after_prep:
                        self.lam_reasons[tok_low].add("after_preposition")
                    if non_past_stem:
                        self.lam_reasons[tok_low].add("non_past_stem")
                    if len(self.lam_examples_by_tok[tok_low]) < 3:
                        self.lam_examples_by_tok[tok_low].append({
                            "series": series_folder,
                            "episode_id": episode_id,
                            "text": pl_clean_no_quotes[:160],
                        })

        # 7b-2: MORPH_NON_PREPOSITIONAL_CIE_NOUNS
        if "cie" in pl_clean_no_quotes.lower():
            matched_2p_toks = _find_matched_2p_cie_tokens_in_line(pl_clean_no_quotes)
            masked_cie = e1_gate._COURTLY_WASZA_TITLE_RE.sub(" ", pl_clean_no_quotes)
            for m_cie in _CIE_WORD_RE.finditer(masked_cie):
                tok_low = m_cie.group(1).lower()
                if tok_low in e1_gate.POLISH_NON_VERB_CIE_SSOT or _CIE_PAST_COND_END_RE.search(tok_low):
                    continue
                self.cie_series[tok_low].add(series_folder)
                if e1_gate.is_prepositional_non_verb_cie(masked_cie, m_cie.start()):
                    self.cie_prep_counts[tok_low] += 1
                else:
                    self.cie_bare_counts[tok_low] += 1
                    if tok_low in matched_2p_toks:
                        self.cie_matched_2p_bare_counts[tok_low] += 1
                    if len(self.cie_bare_examples[tok_low]) < 3:
                        self.cie_bare_examples[tok_low].append(pl_clean_no_quotes[:140])

        # 7b-3: GATE_TV_REGISTER_SIGNALS
        inf_matches = [m.group(0).lower() for m in e1_gate._PL_INFORMAL_TV_RE.finditer(pl_clean_no_quotes)]
        form_matches = [m.group(0).lower() for m in e1_gate._PL_FORMAL_TV_RE.finditer(pl_clean_no_quotes)]
        if inf_matches:
            self.tv_informal_hits += 1
            self.tv_informal_series.add(series_folder)
            self.tv_informal_tokens.update(inf_matches)
        if form_matches:
            self.tv_formal_hits += 1
            self.tv_formal_series.add(series_folder)
            self.tv_formal_tokens.update(form_matches)
        if inf_matches and form_matches:
            self.tv_both_hits += 1

    def to_dict(self, total_dialogue_lines: int) -> Dict[str, Any]:
        def _rate(cnt: int) -> float:
            return round(100000.0 * cnt / total_dialogue_lines, 2) if total_dialogue_lines > 0 else 0.0

        single_line_detectors: Dict[str, Any] = {}
        for code in self.DETECTOR_NAMES:
            cnt = int(self.det_counts[code])
            single_line_detectors[code] = {
                "hits_count": cnt,
                "rate_per_100k": _rate(cnt),
                "affected_series_count": len(self.det_series[code]),
                "examples": self.det_examples[code],
            }

        top_40_lam = [
            {
                "token": tok,
                "count": int(cnt),
                "series_count": len(self.lam_series[tok]),
                "reasons": sorted(self.lam_reasons[tok]),
                "examples": self.lam_examples_by_tok[tok],
            }
            for tok, cnt in self.lam_counts.most_common(40)
        ]

        matched_2p_candidates: List[Tuple[int, str, Dict[str, Any]]] = []
        all_cie_candidates: List[Tuple[int, str, Dict[str, Any]]] = []
        all_cie_toks = set(self.cie_bare_counts.keys()) & set(self.cie_prep_counts.keys())
        for tok in all_cie_toks:
            bare_c = int(self.cie_bare_counts[tok])
            prep_c = int(self.cie_prep_counts[tok])
            m2p_c = int(self.cie_matched_2p_bare_counts[tok])
            if bare_c < 1 or prep_c < 3 * bare_c:
                continue
            rec = {
                "token": tok,
                "bare_count": bare_c,
                "prep_count": prep_c,
                "matched_2p_bare_count": m2p_c,
                "prep_to_bare_ratio": round(prep_c / bare_c, 2),
                "series_count": len(self.cie_series[tok]),
                "bare_examples": self.cie_bare_examples[tok],
            }
            all_cie_candidates.append((prep_c, tok, rec))
            if m2p_c >= 1:
                matched_2p_candidates.append((prep_c, tok, rec))

        matched_2p_candidates.sort(key=lambda x: (-x[0], x[1]))
        all_cie_candidates.sort(key=lambda x: (-x[0], x[1]))

        return {
            "single_line_detectors": single_line_detectors,
            "morph_and_register_probes": {
                "MORPH_UNLISTED_NON_VERB_LAM": {
                    "unique_tokens_count": len(self.lam_counts),
                    "total_hits": int(sum(self.lam_counts.values())),
                    "top_40_tokens": top_40_lam,
                },
                "MORPH_NON_PREPOSITIONAL_CIE_NOUNS": {
                    "matched_2p_cie_count": len(matched_2p_candidates),
                    "top_50_matched_2p_cie": [x[2] for x in matched_2p_candidates[:50]],
                    "unlisted_cie_nouns_count": len(all_cie_candidates),
                    "top_50_unlisted_cie_nouns": [x[2] for x in all_cie_candidates[:50]],
                },
                "GATE_TV_REGISTER_SIGNALS": {
                    "informal_hits_count": int(self.tv_informal_hits),
                    "informal_rate_per_100k": _rate(self.tv_informal_hits),
                    "informal_series_count": len(self.tv_informal_series),
                    "formal_hits_count": int(self.tv_formal_hits),
                    "formal_rate_per_100k": _rate(self.tv_formal_hits),
                    "formal_series_count": len(self.tv_formal_series),
                    "both_on_same_line_hits": int(self.tv_both_hits),
                    "top_30_informal_tokens": [
                        {"token": t, "count": int(c)} for t, c in self.tv_informal_tokens.most_common(30)
                    ],
                    "top_30_formal_tokens": [
                        {"token": t, "count": int(c)} for t, c in self.tv_formal_tokens.most_common(30)
                    ],
                },
            },
        }


class _CanonObliquePrefilter:
    """
    Sound O(1) first-token index for `sm.sanitize_canon_compound_oblique_cases`.
    Indexes static + dynamic rules by capitalized first word after the preposition
    so non-matching dialogue lines skip the ~7,370 regex scans completely.
    """

    _PREP_CAP_RE = re.compile(
        r"(?i:\b(?:ze?|przed|nad|pod|za|między|dla|u|od|do|bez|zza|przeciwko|ku|dzięki|przez|o|przy))\s+"
        r"([A-ZĄĆĘŁŃÓŚŹŻ][A-Za-zĄĆĘŁŃÓŚŹŻąćęłńóśźż\-]+)"
    )
    _CAP_TOKEN_IN_RULE_RE = re.compile(r"(?<![\\A-Za-z])([A-ZĄĆĘŁŃÓŚŹŻ][A-Za-zĄĆĘŁŃÓŚŹŻąćęłńóśźż\-]+)")

    def __init__(self) -> None:
        self.rules_by_first_tok: Dict[str, List[re.Pattern]] = defaultdict(list)
        all_rules = list(sm.CANON_OBLIQUE_CORRECTIONS) + list(sm._get_dynamic_canon_compound_oblique_corrections())
        for pat_str, _repl in all_rules:
            c_pat = re.compile(pat_str)
            body = pat_str.split(r"\s+", 1)[-1]
            caps = set(self._CAP_TOKEN_IN_RULE_RE.findall(body))
            for tok in caps:
                self.rules_by_first_tok[tok].append(c_pat)

    def may_mutate(self, text: str) -> bool:
        if not text:
            return False
        for m in self._PREP_CAP_RE.finditer(text):
            rules = self.rules_by_first_tok.get(m.group(1))
            if rules and any(rp.search(text) for rp in rules):
                return True
        return False


def _extract_sd_plural_pl_tokens(pl_clean: str) -> List[str]:
    tokens: List[str] = []
    if not pl_clean:
        return tokens
    pl_clean = re.sub(r"\s+", " ", pl_clean.replace(r"\N", " ").replace(r"\n", " ").replace(r"\h", " ")).strip()
    for pat in (
        scene_discourse.PL_PLURAL_PRONOUN_REGEX,
        scene_discourse.PL_PLURAL_PAST_VERB_REGEX,
        scene_discourse.PL_PLURAL_PRESENT_VERB_REGEX,
    ):
        for m in pat.finditer(pl_clean):
            tokens.append(m.group(0).lower())
    for m in scene_discourse.PL_GENERAL_CIE_VERB_REGEX.finditer(pl_clean):
        w = m.group(0).lower()
        if w in scene_discourse.PL_NON_VERB_CIE_WORDS:
            continue
        pre_ctx = pl_clean[: m.start()].strip().lower()
        if re.search(
            r"\b(?:w|we|o|na|po|przy|do|z|ze|od|dla|ku|bez|pod|nad|przed|za|między|pomiędzy|wobec|podczas|wskutek|dzięki|koło|obok|wśród|blisko|wzdłuż)\s+(?:[a-ząćęłńóśźż0-9„\"'«»–—-]+\s+)*$",
            pre_ctx,
        ):
            continue
        if w in scene_discourse.POLISH_COMMON_NOUN_LOCATIVE_HOMONYMS:
            if not re.search(r"\b(?:wy|co|kiedy|jak|czy|tam|to)\s+$", pre_ctx) and not re.search(r"^(?:wy|co|kiedy|jak|czy)\b", pl_clean, re.IGNORECASE):
                continue
        tokens.append(w)
    return tokens


class Probe8DiscourseAndExtraSmTracker:
    """
    Probe 8: Checks `scene_discourse.py` (`SD_FALSE_PLURAL_2P_ON_SINGULAR_EN`,
    `SD_DUAL_VOICE_FALSE_POSITIVE`) + 3 remaining `series_memory.py` mutators
    (`naturalize_adjacency_rejoinder`, `sanitize_canon_compound_oblique_cases`, `fix_undecorated_names`).
    """

    def __init__(self, max_examples: int = 20):
        self.max_examples = max_examples

        # 8a: SD_FALSE_PLURAL_2P_ON_SINGULAR_EN
        self.sd_fp_checked_plain_you_pairs = 0
        self.sd_fp_all_pl_plural_hits = 0
        self.sd_fp_contradiction_hits = 0
        self.sd_fp_en_plural_vs_pl_sg_hits = 0
        self.sd_fp_series: Set[str] = set()
        self.sd_fp_trigger_tokens: Counter[str] = Counter()
        self.sd_fp_examples: List[Dict[str, Any]] = []
        self._sd_fp_seen_pairs: Set[Tuple[str, str]] = set()

        # 8b: SD_DUAL_VOICE_FALSE_POSITIVE
        self.dv_total_matches = 0
        self.dv_fp_hits = 0
        self.dv_fp_series: Set[str] = set()
        self.dv_fp_reasons: Counter[str] = Counter()
        self.dv_fp_examples: List[Dict[str, Any]] = []
        self._dv_fp_seen_series: Set[str] = set()

        # 8c-1: naturalize_adjacency_rejoinder
        self.adj_checked_pairs = 0
        self.adj_mutated_count = 0
        self.adj_series: Set[str] = set()
        self.adj_idem_failures = 0
        self.adj_diffs: Counter[Tuple[str, str]] = Counter()
        self.adj_diverse_examples: List[Dict[str, Any]] = []
        self.adj_fallback_examples: List[Dict[str, Any]] = []
        self._adj_seen_series: Set[str] = set()

        # 8c-2: sanitize_canon_compound_oblique_cases
        self._canon_prefilter = _CanonObliquePrefilter()
        self.canon_tracker = MutatorProbeTracker(
            2,
            "sanitize_canon_compound_oblique_cases",
            sm.sanitize_canon_compound_oblique_cases,
            sm.sanitize_canon_compound_oblique_cases,
            self._canon_prefilter.may_mutate,
            max_examples=20,
            module_name="series_memory.py",
            top_diff_k=20,
        )

        # 8c-3: fix_undecorated_names (per-episode actors)
        self.undec_mutated_count = 0
        self.undec_series: Set[str] = set()
        self.undec_idem_failures = 0
        self.undec_diffs: Counter[Tuple[str, str]] = Counter()
        self.undec_diverse_examples: List[Dict[str, Any]] = []
        self.undec_fallback_examples: List[Dict[str, Any]] = []
        self._undec_seen_series: Set[str] = set()
        self._undec_seen_pairs: Set[Tuple[str, str]] = set()

    def check_pl_line(
        self,
        raw_text: str,
        raw_actor: str,
        series_folder: str,
        episode_id: str,
        prev_raw_text: Optional[str],
        ep_actors: Sequence[str],
        ep_actors_re: Optional[re.Pattern],
    ) -> None:
        if not raw_text:
            return

        # 8b: SD_DUAL_VOICE_FALSE_POSITIVE
        if scene_discourse.DualVoiceTagPreserver.is_dual_voice(raw_text):
            self.dv_total_matches += 1
            no_ass_nl = (r"\N" not in raw_text)
            act_s = raw_actor.strip()
            single_spk = (
                bool(act_s)
                and (classify_multi_actor_tag(act_s) is None)
                and (act_s.lower() not in _SD_DUAL_GENERIC_ACTORS)
            )
            if no_ass_nl or single_spk:
                reason = "no_ass_newline" if no_ass_nl else "single_speaker_actor"
                self.dv_fp_hits += 1
                self.dv_fp_series.add(series_folder)
                self.dv_fp_reasons[reason] += 1
                if len(self.dv_fp_examples) < 15:
                    if series_folder not in self._dv_fp_seen_series or len(self.dv_fp_examples) < 8:
                        self._dv_fp_seen_series.add(series_folder)
                        self.dv_fp_examples.append({
                            "series": series_folder,
                            "episode_id": episode_id,
                            "actor": act_s,
                            "reason": reason,
                            "line": raw_text[:220],
                        })

        # 8c-1: naturalize_adjacency_rejoinder
        if prev_raw_text and prev_raw_text.strip().endswith("?"):
            self.adj_checked_pairs += 1
            once_adj = sm.naturalize_adjacency_rejoinder(prev_raw_text, raw_text)
            if once_adj != raw_text:
                self.adj_mutated_count += 1
                self.adj_series.add(series_folder)
                twice_adj = sm.naturalize_adjacency_rejoinder(prev_raw_text, once_adj)
                is_idem = (twice_adj == once_adj)
                if not is_idem:
                    self.adj_idem_failures += 1
                for b_s, a_s in extract_diff_spans(raw_text, once_adj):
                    self.adj_diffs[(b_s, a_s)] += 1
                if len(self.adj_diverse_examples) < 20 or len(self.adj_fallback_examples) < 20:
                    rec_adj = {
                        "series": series_folder,
                        "episode_id": episode_id,
                        "prior_q": prev_raw_text[:140],
                        "before": raw_text[:180],
                        "after": once_adj[:180],
                        "idempotent": is_idem,
                    }
                    if series_folder not in self._adj_seen_series and len(self.adj_diverse_examples) < 20:
                        self._adj_seen_series.add(series_folder)
                        self.adj_diverse_examples.append(rec_adj)
                    elif len(self.adj_fallback_examples) < 20:
                        self.adj_fallback_examples.append(rec_adj)

        # 8c-2: sanitize_canon_compound_oblique_cases
        self.canon_tracker.check_line(raw_text, series_folder, episode_id)

        # 8c-3: fix_undecorated_names
        if ep_actors_re is not None and ep_actors and ep_actors_re.search(raw_text):
            once_u = sm.fix_undecorated_names(raw_text, character_names=list(ep_actors))
            if once_u != raw_text:
                self.undec_mutated_count += 1
                self.undec_series.add(series_folder)
                twice_u = sm.fix_undecorated_names(once_u, character_names=list(ep_actors))
                is_idem = (twice_u == once_u)
                if not is_idem:
                    self.undec_idem_failures += 1
                for b_s, a_s in extract_diff_spans(raw_text, once_u):
                    self.undec_diffs[(b_s, a_s)] += 1
                pk_u = (raw_text[:120], once_u[:120])
                if pk_u not in self._undec_seen_pairs and (
                    len(self.undec_diverse_examples) < 20 or len(self.undec_fallback_examples) < 20
                ):
                    self._undec_seen_pairs.add(pk_u)
                    rec_u = {
                        "series": series_folder,
                        "episode_id": episode_id,
                        "before": raw_text[:200],
                        "after": once_u[:200],
                        "idempotent": is_idem,
                    }
                    if series_folder not in self._undec_seen_series and len(self.undec_diverse_examples) < 20:
                        self._undec_seen_series.add(series_folder)
                        self.undec_diverse_examples.append(rec_u)
                    elif len(self.undec_fallback_examples) < 20:
                        self.undec_fallback_examples.append(rec_u)

    def check_en_pl_pair(
        self,
        en_pure: str,
        pl_no_tags: str,
        iou: float,
        series_folder: str,
        episode_id: str,
    ) -> None:
        if not en_pure or not pl_no_tags:
            return
        if not _EN_YOU_PLAIN_RE.search(en_pure):
            return
        if e1_gate._EN_2P_PL_DUAL_EVIDENCE_RE.search(en_pure):
            return

        self.sd_fp_checked_plain_you_pairs += 1
        pl_clean = re.sub(
            r"\s+",
            " ",
            _HTML_TAG_RE.sub("", pl_no_tags).replace(r"\N", " ").replace(r"\n", " ").replace(r"\h", " "),
        ).strip()
        is_pl_plural = scene_discourse.detect_plural_addressee(pl_clean)
        if is_pl_plural:
            self.sd_fp_all_pl_plural_hits += 1
            trig_toks = _extract_sd_plural_pl_tokens(pl_clean)
            if trig_toks:
                self.sd_fp_trigger_tokens.update(trig_toks)
            direct_sd_sg = scene_discourse.is_singular_2nd_person_line(pl_clean)
            clauses = [c.strip() for c in re.split(r"[,;!?.]+|\\[Nnh]", pl_clean) if c.strip()]
            clause_sd_sg = any(scene_discourse.is_singular_2nd_person_line(c) for c in clauses)
            regex_sg = bool(
                scene_discourse.SECOND_PERSON_PAST_SINGULAR_REGEX.search(pl_clean)
                or scene_discourse.SECOND_PERSON_NOMINATIVE_TY_REGEX.search(pl_clean)
                or _PL_2P_SG_CONTRADICT_RE.search(pl_clean)
            )
            if direct_sd_sg or clause_sd_sg or regex_sg:
                self.sd_fp_contradiction_hits += 1
                self.sd_fp_series.add(series_folder)
                pk = (series_folder, en_pure[:70])
                if len(self.sd_fp_examples) < 25 and pk not in self._sd_fp_seen_pairs:
                    self._sd_fp_seen_pairs.add(pk)
                    self.sd_fp_examples.append({
                        "series": series_folder,
                        "episode_id": episode_id,
                        "iou": round(iou, 3),
                        "trigger_tokens": trig_toks[:5],
                        "en": en_pure[:180],
                        "pl": pl_clean[:180],
                    })
        else:
            if scene_discourse.detect_plural_addressee(en_pure) and scene_discourse.is_singular_2nd_person_line(pl_clean):
                self.sd_fp_en_plural_vs_pl_sg_hits += 1

    def to_dict(self, total_dialogue_lines: int) -> Dict[str, Any]:
        def _rate(cnt: int, denom: int = total_dialogue_lines) -> float:
            return round(100000.0 * cnt / denom, 2) if denom > 0 else 0.0

        adj_merged = list(self.adj_diverse_examples)
        if len(adj_merged) < 20:
            adj_merged.extend(self.adj_fallback_examples[: 20 - len(adj_merged)])

        undec_merged = list(self.undec_diverse_examples)
        if len(undec_merged) < 20:
            undec_merged.extend(self.undec_fallback_examples[: 20 - len(undec_merged)])

        canon_dict = self.canon_tracker.to_dict(total_dialogue_lines)
        return {
            "SD_FALSE_PLURAL_2P_ON_SINGULAR_EN": {
                "checked_plain_en_you_pairs": int(self.sd_fp_checked_plain_you_pairs),
                "hits_count": int(self.sd_fp_contradiction_hits),
                "rate_per_100k_pairs": _rate(self.sd_fp_contradiction_hits, self.sd_fp_checked_plain_you_pairs),
                "all_pl_plural_on_plain_you_hits": int(self.sd_fp_all_pl_plural_hits),
                "en_false_plural_vs_pl_singular_hits": int(self.sd_fp_en_plural_vs_pl_sg_hits),
                "affected_series_count": len(self.sd_fp_series),
                "top_30_trigger_pl_tokens": [
                    {"token": t, "count": int(c)} for t, c in self.sd_fp_trigger_tokens.most_common(30)
                ],
                "examples": self.sd_fp_examples,
            },
            "SD_DUAL_VOICE_FALSE_POSITIVE": {
                "total_is_dual_voice_matches": int(self.dv_total_matches),
                "false_positive_hits": int(self.dv_fp_hits),
                "rate_per_100k": _rate(self.dv_fp_hits),
                "affected_series_count": len(self.dv_fp_series),
                "reasons": {k: int(v) for k, v in self.dv_fp_reasons.most_common()},
                "examples": self.dv_fp_examples,
            },
            "series_memory_extra_mutators": [
                {
                    "id": "naturalize_adjacency_rejoinder",
                    "module": "series_memory.py",
                    "checked_question_pairs": int(self.adj_checked_pairs),
                    "mutated_lines_count": int(self.adj_mutated_count),
                    "mutation_rate_per_100k": _rate(self.adj_mutated_count),
                    "affected_series_count": len(self.adj_series),
                    "idempotence_failures": int(self.adj_idem_failures),
                    "top_diff_patterns": [
                        {"before": b, "after": a, "count": int(c)}
                        for (b, a), c in self.adj_diffs.most_common(20)
                    ],
                    "examples": adj_merged[:20],
                },
                canon_dict,
                {
                    "id": "fix_undecorated_names",
                    "module": "series_memory.py",
                    "mutated_lines_count": int(self.undec_mutated_count),
                    "mutation_rate_per_100k": _rate(self.undec_mutated_count),
                    "affected_series_count": len(self.undec_series),
                    "idempotence_failures": int(self.undec_idem_failures),
                    "top_diff_patterns": [
                        {"before": b, "after": a, "count": int(c)}
                        for (b, a), c in self.undec_diffs.most_common(20)
                    ],
                    "examples": undec_merged[:20],
                },
            ],
        }


def _classify_lock_status(target_module: str) -> str:
    low = str(target_module or "").lower()
    if any(m in low for m in (
        "avt_linter.py", "verifier.py", "client_factory.py", "rules.py",
        "test_system.py", "verify_purity.py", "pricing_guard.py", "main.py", "context_cache.py",
    )):
        return "Z16_LOCKED"
    if "scene_discourse.py" in low or "_resolve_line_addressee" in low:
        return "DEF02_LOCKED"
    return "EDITABLE"


def build_phase_b2_prioritization(
    probe1: Optional[Dict[str, Any]],
    probe2: Optional[Dict[str, Any]],
    probe3: Optional[Dict[str, Any]],
    probe5: Optional[Dict[str, Any]] = None,
    probe6: Optional[Dict[str, Any]] = None,
    probe7: Optional[Dict[str, Any]] = None,
    probe8: Optional[Dict[str, Any]] = None,
) -> List[Dict[str, Any]]:
    """
    Produces automatic Phase B2 rule-level priorities from all active probes (1-3, 5-8),
    tagging every recommendation with `lock_status` (`EDITABLE` / `Z16_LOCKED` / `DEF02_LOCKED`).
    """
    items: List[Dict[str, Any]] = []

    def _add_item(
        priority: str,
        source_probe: str,
        target_module: str,
        rule_class: str,
        metric_summary: str,
        recommendation: str,
    ) -> None:
        items.append({
            "priority": priority,
            "lock_status": _classify_lock_status(target_module),
            "source_probe": source_probe,
            "target_module": target_module,
            "rule_class": rule_class,
            "metric_summary": metric_summary,
            "full_domain_rule_recommendation": recommendation,
        })

    # Probe 1 prioritization: idempotence failures first, then high-volume mutators
    if probe1 and not probe1.get("skipped"):
        for m in probe1.get("mutators") or []:
            cnt = int(m.get("mutated_lines_count", 0))
            idem_fail = int(m.get("idempotence_failures", 0))
            if idem_fail > 0:
                _add_item(
                    "P0",
                    "Probe_1_Mutators",
                    f"series_memory.py:{m['id']}",
                    "MUTATOR_NON_IDEMPOTENT",
                    f"idempotence_failures={idem_fail}, mutations={cnt}, series={m['affected_series_count']}",
                    (
                        "Dodac pelnodziedzinowy warunek graniczny/kontekstowy zapewniajacy f(f(x)) == f(x) "
                        "oraz oslone tagow ASS i cytatow przed ponowna transformacja."
                    ),
                )
            elif cnt > 0:
                prio = "P1" if (m.get("mutation_rate_per_100k", 0.0) >= 20.0 or m.get("affected_series_count", 0) >= 20) else "P2"
                _add_item(
                    prio,
                    "Probe_1_Mutators",
                    f"series_memory.py:{m['id']}",
                    f"MUTATOR_HIGH_CHURN_{m['id'].upper()}",
                    f"mutations={cnt} ({m['mutation_rate_per_100k']}/100k), series={m['affected_series_count']}",
                    (
                        "Zweryfikowac Top-30 wzorcow before->after pod katem falszywych trafien skladniowych "
                        "i uogolnic reguly kontekstowe bez wprowadzania wyjatkow leksykalnych."
                    ),
                )

    # Probe 2 prioritization: declension pathologies
    decl_guidance = {
        "UNEXPECTED_DECLENSION_OF_INVARIABLE": (
            "P0",
            "series_memory.py:is_polish_adjective + generate_polish_name_declension",
            "Rozszerzyc fonotaktyczna blokade deklinacji dla obcych/japonskich imion zenskich zakonczonych samogloskami (-i/-o/-u/-e/-ne/-ki) zamiast wyliczen haslowych.",
        ),
        "SOFT_CONSONANT_ORTHO_CORRUPTION": (
            "P1",
            "series_memory.py:generate_polish_name_declension",
            "Uogolnic zmiekczenie tematow zakonczonych na spolgloski palatalne (ć->ci, ś->si, ź->zi, dź->dzi, ń->ni) przed wszystkimi koncowkami samogloskowymi.",
        ),
        "APOSTROPHE_ARTIFACT": (
            "P1",
            "series_memory.py:generate_polish_name_declension",
            "Wykluczyc wstawianie apostrofu w koncowkach palatalnych ('cie/'dzie) oraz na tematach o wymawianym wyglosie za pomoca regul sylabicznych.",
        ),
        "DOUBLE_VOWEL_COLLISION": (
            "P1",
            "series_memory.py:generate_polish_name_declension",
            "Ujednolicic regule rozziewu dla tematow samogloskowych i -V+ia (poza standardowym polskim -Cia -> -Cii w D/C/Ms).",
        ),
        "FOREIGN_GLYPH_OR_NON_PL_CHAR": (
            "P2",
            "series_memory.py:generate_polish_name_declension",
            "Ograniczyc koncowki fleksyjne do czystego zestawu znakow polskiej ortografii bez przenikania glifow obcych do sufiksow.",
        ),
        "EMPTY_OR_TRUNCATED_CASE": (
            "P0",
            "series_memory.py:generate_polish_name_declension",
            "Wymusic niezmiennik dlugosci rdzenia i kompletnosci 7 przypadkow z awaryjnym zachowaniem mianownika.",
        ),
    }
    if probe2 and not probe2.get("skipped"):
        for code, data in (probe2.get("pathologies") or {}).items():
            cnt = int(data.get("count", 0))
            if cnt <= 0:
                continue
            prio, mod, rec = decl_guidance[code]
            _add_item(
                prio,
                "Probe_2_Declension",
                mod,
                code,
                (
                    f"pair_hits={cnt}, unique_names={data.get('unique_names_count', 0)}, "
                    f"weighted_occ={data.get('weighted_occurrences', 0)}"
                ),
                rec,
            )

    # Probe 3 prioritization: EN-PL gate probes + multi-actor taxonomy
    if probe3 and not probe3.get("skipped"):
        p3_num = probe3.get("LITMUS_DIALOGUE_NUMBER_DROPPED") or {}
        if int(p3_num.get("hits_count", 0)) > 0:
            _add_item(
                "P1",
                "Probe_3_Gate_EN_PL",
                "tools/audit_e1_gate.py:_PL_NUMBER_WORD_RE",
                "LITMUS_DIALOGUE_NUMBER_DROPPED",
                (
                    f"hits={p3_num['hits_count']} ({p3_num['rate_per_100k']}/100k), "
                    f"series={p3_num['affected_series_count']}"
                ),
                (
                    "Uogolnic morfoskladniowy detektor polskich liczebnikow glownych, zbiorowych (-oro), "
                    "ulomnych/aproksymacyjnych oraz wyrazen wielokrotnosci w _PL_NUMBER_WORD_RE na podstawie analizy Top-30 slow."
                ),
            )

        p3_sign = probe3.get("LITMUS_SIGN_OVER_TRUNCATION") or {}
        if int(p3_sign.get("hits_count", 0)) > 0:
            _add_item(
                "P2" if p3_sign.get("pct_of_long_signs", 0.0) < 5.0 else "P1",
                "Probe_3_Gate_EN_PL",
                "tools/audit_e1_gate.py + style_matrix.py",
                "LITMUS_SIGN_OVER_TRUNCATION",
                (
                    f"hits={p3_sign['hits_count']}/{p3_sign.get('total_long_sign_pairs_checked', 0)} "
                    f"({p3_sign.get('pct_of_long_signs', 0.0)}%), series={p3_sign['affected_series_count']}"
                ),
                (
                    "Zweryfikowac prog 0.30 oraz odseparowac strukturalnie wielowierszowe napisy dekoracyjne/klatkowe "
                    "i napisy produkcyjne przed emisja SIGN_OVER_TRUNCATION."
                ),
            )

        p3_multi = probe3.get("LITMUS_UNHANDLED_MULTI_ACTOR_PATTERNS") or {}
        if int(p3_multi.get("unhandled_occurrences", 0)) > 0:
            _add_item(
                "P1",
                "Probe_3_Gate_EN_PL",
                "series_memory.py:_is_multi_speaker_delimited_tag + extract_clean_speaker_name",
                "LITMUS_UNHANDLED_MULTI_ACTOR_PATTERNS",
                (
                    f"unhandled_tags={p3_multi['unhandled_unique_count']}, "
                    f"occurrences={p3_multi['unhandled_occurrences']}"
                ),
                (
                    "Rozszerzyc reguly wykrywania zlaczen wieloosobowych o wzorce slash_with_mode (dowolne >=2 segmenty "
                    "niebedace trybami niezaleznie od obecnosci znacznika trybu), laczniki slowne (and/i/x/vs) oraz nawiasy wieloosobowe."
                ),
            )

        p3_leak = probe3.get("LITMUS_EN_LEAK") or {}
        if int(p3_leak.get("hits_count", 0)) > 0:
            _add_item(
                "P1",
                "Probe_3_Gate_EN_PL",
                "tools/audit_e1_gate.py:_is_en_leak_candidate",
                "LITMUS_EN_LEAK",
                f"hits={p3_leak['hits_count']} ({p3_leak['rate_per_100k']}/100k), series={p3_leak['affected_series_count']}",
                "Skalibrowac regule detekcji nieprzetlumaczonych zdan EN pod katem fraz imiennych i konwencji cytowanych bez list wyjatkow.",
            )

        p3_nn = probe3.get("LITMUS_CORRUPTED_DOUBLE_BACKSLASH_N") or {}
        if int(p3_nn.get("hits_count", 0)) > 0:
            _add_item(
                "P1",
                "Probe_3_Gate_EN_PL",
                "tools/audit_e1_gate.py:_has_corrupted_double_backslash_n + avt_formatter.py",
                "LITMUS_CORRUPTED_DOUBLE_BACKSLASH_N",
                f"hits={p3_nn['hits_count']} ({p3_nn['rate_per_100k']}/100k), series={p3_nn['affected_series_count']}",
                "Wzmocnic reguly rozrozniania \\NN przed legalna nazwa wlasna od artefaktow zlaczenia po \\N.",
            )

    # Probe 5 prioritization: avt_linter.py (Z16_LOCKED — shieldable in translator.py or Z16 amendment)
    if probe5 and not probe5.get("skipped"):
        fr = probe5.get("fixed_replacements") or {}
        fr_idem = int(fr.get("total_idempotence_failures", 0))
        if fr_idem > 0:
            _add_item(
                "P0",
                "Probe_5_AVT_Linter",
                "avt_linter.py:FIXED_REPLACEMENTS",
                "AVTLINTER_FIXED_REPL_NON_IDEMPOTENT",
                f"idem_failures={fr_idem}, active_rules={fr.get('active_rules_count', 0)}/{fr.get('total_rules', 0)}",
                "Zabezpieczyc reguly FIXED_REPLACEMENTS w trybie post-EQG (tarcza w translator.py lub formalny Z16-amendment) przed rekurencja mutacji.",
            )
        p7 = probe5.get("phase_7_hygiene") or {}
        p7_idem = int(p7.get("idempotence_failures", 0))
        p7_cnt = int(p7.get("mutated_lines_count", 0))
        if p7_idem > 0 or p7_cnt > 0:
            _add_item(
                "P0" if p7_idem > 0 else ("P1" if float(p7.get("rate_per_100k", 0.0)) >= 25.0 else "P2"),
                "Probe_5_AVT_Linter",
                "avt_linter.py:EpisodeQualityGate._run_phase_7_hygiene",
                "AVTLINTER_PHASE7_HYGIENE_EFFECT",
                f"mutations={p7_cnt} ({p7.get('rate_per_100k', 0.0)}/100k), idem_failures={p7_idem}, series={p7.get('affected_series_count', 0)}",
                "Przeanalizowac mutacje Fazy 7 (zwlaszcza reguly lamania linii i higieny ASS) pod katem tarczy post-EQG w translator.py bez naruszania Z16.",
            )
        for m in probe5.get("standalone_mutators") or []:
            cnt = int(m.get("mutated_lines_count", 0))
            idem = int(m.get("idempotence_failures", 0))
            if idem > 0 or cnt > 0:
                _add_item(
                    "P0" if idem > 0 else ("P1" if float(m.get("mutation_rate_per_100k", 0.0)) >= 15.0 else "P2"),
                    "Probe_5_AVT_Linter",
                    f"avt_linter.py:{m['id']}",
                    f"AVTLINTER_STANDALONE_{m['id'].upper()}",
                    f"mutations={cnt} ({m.get('mutation_rate_per_100k', 0.0)}/100k), idem={idem}, series={m.get('affected_series_count', 0)}",
                    "Zweryfikowac wzorce narzednika/wolacza pod katem falszywych trafien i zsynchronizowac tarcze wejsciowe w translator.py/series_memory.py.",
                )

    # Probe 6 prioritization: translator.py post-processors + Sign / Typesetting pipeline
    if probe6 and not probe6.get("skipped"):
        for m in probe6.get("translator_postprocessors") or []:
            cnt = int(m.get("mutated_lines_count", 0))
            idem = int(m.get("idempotence_failures", 0))
            if idem > 0:
                _add_item(
                    "P0",
                    "Probe_6_Translator_Signs",
                    f"translator.py:{m['id']}",
                    f"POSTPROC_NON_IDEMPOTENT_{m['id'].upper()}",
                    f"idem_failures={idem}, mutations={cnt}, series={m.get('affected_series_count', 0)}",
                    "Utrwalic niezmiennik idempotencji f(f(x)) == f(x) oraz oslone tagow ASS w post-procesorze translator.py.",
                )
        sign_pipe = probe6.get("sign_pipeline") or {}
        sign_recs = {
            "SIGN_VERTICAL_COLUMN": (
                "P0",
                "avt_formatter.py:split_subtitle_syntactically",
                "Wprowadzic limit minimalnej liczby slow/znakow na wiersz dla napisow ekranowych (is_sign=True), blokujacy rozbijanie szyldow w pionowe kolumny jednoslowowe.",
            ),
            "SIGN_HYPHEN_BROKEN_TO_DASH": (
                "P0",
                "avt_formatter.py:split_subtitle_syntactically",
                "Rozroznic wewnatrzwyrazowy lacznik od dywizu przedzalnego, uniemozliwiajac rozrywanie zlozen w 'a - \\Nb'.",
            ),
            "SIGN_TAG_CORRUPTION": (
                "P0",
                "translator.py + avt_formatter.py + typesetting_matcher.py",
                "Wymusic zachowanie nawiasow klamrowych oraz tagow pozycji/geometrii (\\pos, \\move, \\org, \\an, \\fn, \\fs) na calej sciezce szyldow.",
            ),
            "SIGN_TEXT_MUTATION": (
                "P1",
                "translator.py:_strip_spurious_positioned_sign_parens + avt_linter.py:normalize_ass_tags_and_sign_layout",
                "Zachowac pelna tresc znakowa napisu ekranowego po usunieciu znacznikow lamania \\N oraz nie usuwac legalnych nawiasow w szyldach.",
            ),
            "SIGN_IDEMPOTENCE_FAILURE": (
                "P0",
                "translator.py + avt_formatter.py + typesetting_matcher.py",
                "Zapewnic stabilnosc potoku formatowania szyldow tak, aby powtorne przejscie lancucha (stage3 -> stage4) bylo tozsamosciowe.",
            ),
        }
        for ecode, edata in (sign_pipe.get("error_classes") or {}).items():
            uc = int(edata.get("unique_signs_count", 0))
            if uc <= 0:
                continue
            prio, mod, rec = sign_recs[ecode]
            _add_item(
                prio,
                "Probe_6_Translator_Signs",
                mod,
                ecode,
                f"unique_signs={uc} ({edata.get('pct_of_unique_signs', 0.0)}%), occ={edata.get('weighted_occurrences', 0)}, series={edata.get('affected_series_count', 0)}",
                rec,
            )

    # Probe 7 prioritization: gate single-line detectors & morph probes
    if probe7 and not probe7.get("skipped"):
        for code, ddata in (probe7.get("single_line_detectors") or {}).items():
            cnt = int(ddata.get("hits_count", 0))
            if cnt <= 0:
                continue
            is_red_cls = code in (
                "LITMUS_BROKEN_ASS_TAG", "LITMUS_STRAY_BACKSLASH", "LITMUS_UNBALANCED_ASS_PARENS",
                "LITMUS_HTML_TAG_LEAK", "LITMUS_CONTROL_CHAR_LEAK", "LITMUS_DOUBLE_OR_BROKEN_TITLE",
            )
            prio = "P0" if is_red_cls and cnt >= 10 else ("P1" if is_red_cls or float(ddata.get("rate_per_100k", 0.0)) >= 20.0 else "P2")
            _add_item(
                prio,
                "Probe_7_Gate_Full",
                f"tools/audit_e1_gate.py + translator.py:{code}",
                code,
                f"hits={cnt} ({ddata.get('rate_per_100k', 0.0)}/100k), series={ddata.get('affected_series_count', 0)}",
                "Zsynchronizowac sanitacje wyjsciowa w translator.py/avt_formatter.py i kalibracje detektora w audit_e1_gate.py dla calej klasy zjawisk.",
            )
        morph = probe7.get("morph_and_register_probes") or {}
        lam_d = morph.get("MORPH_UNLISTED_NON_VERB_LAM") or {}
        if int(lam_d.get("total_hits", 0)) > 0:
            _add_item(
                "P1",
                "Probe_7_Gate_Full",
                "tools/audit_e1_gate.py:_PRESENT_LAM_EXCEPTIONS",
                "MORPH_UNLISTED_NON_VERB_LAM",
                f"unique_tokens={lam_d.get('unique_tokens_count', 0)}, hits={lam_d.get('total_hits', 0)}",
                "Zastapic lub uzupelnic detekcje czasownikow/rzeczownikow na -lam regulami morfoskladniowymi kontekstu (po przyimku, tryb rozkazujacy, prefiksy czasu terazniejszego).",
            )
        cie_d = morph.get("MORPH_NON_PREPOSITIONAL_CIE_NOUNS") or {}
        if int(cie_d.get("matched_2p_cie_count", 0)) > 0 or int(cie_d.get("unlisted_cie_nouns_count", 0)) > 0:
            _add_item(
                "P1",
                "Probe_7_Gate_Full",
                "tools/audit_e1_gate.py:POLISH_NON_VERB_CIE_SSOT + is_prepositional_non_verb_cie",
                "MORPH_NON_PREPOSITIONAL_CIE_NOUNS",
                f"matched_2p={cie_d.get('matched_2p_cie_count', 0)}, unlisted_cie={cie_d.get('unlisted_cie_nouns_count', 0)}",
                "Rozszerzyc klasyfikacje rzeczownikow na -cie (rowniez po przydawce/bezwzglednie rzeczownikowych w bierniku/mianowniku) bez ograniczania sie do bezposredniego sasiedztwa przyimka.",
            )

    # Probe 8 prioritization: scene_discourse.py (DEF02_LOCKED) & extra series_memory mutators
    if probe8 and not probe8.get("skipped"):
        sd_fp = probe8.get("SD_FALSE_PLURAL_2P_ON_SINGULAR_EN") or {}
        if int(sd_fp.get("hits_count", 0)) > 0 or int(sd_fp.get("all_pl_plural_on_plain_you_hits", 0)) > 0:
            _add_item(
                "P1",
                "Probe_8_Discourse_Extra",
                "scene_discourse.py:detect_plural_addressee (lub obejscie w translator.py)",
                "SD_FALSE_PLURAL_2P_ON_SINGULAR_EN",
                (
                    f"contradictions={sd_fp.get('hits_count', 0)}, all_plain_you_plural={sd_fp.get('all_pl_plural_on_plain_you_hits', 0)}, "
                    f"series={sd_fp.get('affected_series_count', 0)}"
                ),
                "Uwaga DEF02_LOCKED: bez edycji scene_discourse.py odfiltrowac falszywe wywolania liczby mnogiej po stronie translator.py na bazie Top-30 tokenow PL.",
            )
        dv_fp = probe8.get("SD_DUAL_VOICE_FALSE_POSITIVE") or {}
        if int(dv_fp.get("false_positive_hits", 0)) > 0:
            _add_item(
                "P2",
                "Probe_8_Discourse_Extra",
                "scene_discourse.py:DualVoiceTagPreserver.is_dual_voice (lub tarcza translator.py)",
                "SD_DUAL_VOICE_FALSE_POSITIVE",
                f"fp_hits={dv_fp.get('false_positive_hits', 0)}/{dv_fp.get('total_is_dual_voice_matches', 0)}, series={dv_fp.get('affected_series_count', 0)}",
                "Uwaga DEF02_LOCKED: w translator.py weryfikowac czy pojedynczy nazwany aktor z wielowierszowym myslnikiem lub bez \\N nie trafia do trybu dwuglosu.",
            )
        for m in probe8.get("series_memory_extra_mutators") or []:
            cnt = int(m.get("mutated_lines_count", 0))
            idem = int(m.get("idempotence_failures", 0))
            if idem > 0 or cnt > 0:
                _add_item(
                    "P0" if idem > 0 else "P2",
                    "Probe_8_Discourse_Extra",
                    f"series_memory.py:{m['id']}",
                    f"EXTRA_SM_{m['id'].upper()}",
                    f"mutations={cnt} ({m.get('mutation_rate_per_100k', 0.0)}/100k), idem={idem}, series={m.get('affected_series_count', 0)}",
                    "Zweryfikowac wzorce przed/po i utrzymac pelna idempotencje transformacji fleksyjnych oraz naturalizacji par przyleglych.",
                )

    prio_rank = {"P0": 0, "P1": 1, "P2": 2}
    items.sort(key=lambda it: (prio_rank.get(it["priority"], 9), it["source_probe"], it["rule_class"]))
    return items


def _md_esc(val: Any) -> str:
    return str(val).replace("|", "\\|").replace("\r", " ").replace("\n", " ")


def render_litmus_markdown_report(findings: Dict[str, Any]) -> str:
    """Renders Polish Markdown report (`raport_papierek_lakmusowy_e.md` for Probes 1-8)."""
    smry = findings["summary"]
    cfg = findings["config"]
    p1 = findings.get("probe_1_mutators") or {}
    p2 = findings.get("probe_2_declension") or {}
    p3 = findings.get("probe_3_gate_en_pl") or {}
    p5 = findings.get("probe_5_avt_linter") or {}
    p6 = findings.get("probe_6_translator_and_signs") or {}
    p7 = findings.get("probe_7_gate_full_and_morph") or {}
    p8 = findings.get("probe_8_discourse_and_extra_sm") or {}
    prio_items = findings.get("phase_b2_prioritization") or []
    active_probes_str = ",".join(str(x) for x in cfg.get("probes", list(ALL_PROBE_IDS)))

    lines: List[str] = [
        "# Raport Papierka Lakmusowego E:\\ (Faza A2+ / P20)",
        "",
        f"- **Data generacji (UTC):** `{findings['generated_at_utc']}`",
        f"- **Indeks:** `{cfg['index_path']}`",
        f"- **Aktywne sondy (`--probes`):** `{active_probes_str}` | **Prefiks plików:** `{cfg.get('out_prefix', '') or '(brak)'}`",
        f"- **Odcinki PL:** `{smry['episodes_pl']}` (z `{smry['unique_series_pl']}` serii)",
        f"- **Pary EN–PL:** `{smry['episodes_en_pl_pairs']}` (dopasowane pary dialogowe `IoU >= {cfg['pair_min_iou']:.2f}`: `{smry['aligned_dialogue_pairs_iou70']}`, pary znakowe `len(EN) >= 60`: `{smry['aligned_long_sign_pairs_iou70']}`)",
        f"- **Linie dialogowe PL:** `{smry['dialogue_lines_pl']}` (pominięte znaki/piosenki/wektory: `{smry['skipped_non_dialogue_or_vector_pl']}`, unikalne szyldy PL: `{smry.get('unique_signs_evaluated', 0)}` z `{smry.get('total_sign_occurrences', 0)}` wystąpień, błędy odczytu: `{smry['parse_failures']}`)",
        f"- **Unikalne imiona aktorów (`freq >= {cfg['min_actor_freq']}`):** `{smry['unique_actor_names_declined']}`",
        f"- **Czas wykonania:** `{smry['elapsed_seconds']} s` (koszt API: `0,00 PLN`)",
        "",
        "## 1. Sonda 1 — 10 Mutatorów Polszczyzny (`series_memory.py`, w pełnej izolacji)",
        "",
    ]

    if p1.get("skipped"):
        lines.append("*(Sonda 1 pominięta przez selektor `--probes`.)*")
    else:
        lines.extend([
            "| # | Mutator | Mutacje | Rate / 100k | Serie | Błędy idempotencji | Top-5 par `before -> after` |",
            "|---:|---|---:|---:|---:|---:|---|",
        ])
        for m in p1.get("mutators") or []:
            top5 = ", ".join(
                f"`{_md_esc(d['before'])} -> {_md_esc(d['after'])}` ({d['count']})"
                for d in (m.get("top_diff_patterns") or [])[:5]
            ) or "—"
            lines.append(
                f"| {m['order']} | `{m['id']}` | {m['mutated_lines_count']} | {m['mutation_rate_per_100k']:.2f} | "
                f"{m['affected_series_count']} | **{m['idempotence_failures']}** | {top5} |"
            )

    lines.extend([
        "",
        "## 2. Sonda 2 — Patologie Deklinatora Imion (`generate_polish_name_declension` MALE & FEMALE)",
        "",
    ])
    if p2.get("skipped"):
        lines.append("*(Sonda 2 pominięta przez selektor `--probes`.)*")
    else:
        lines.extend([
            f"- **Przebadane unikalne nazwy (`freq >= {p2.get('min_actor_freq', 3)}`):** `{p2.get('unique_names_count', 0)}` (`{p2.get('evaluated_name_gender_pairs', 0)}` par `(imię, płeć)`)",
            "",
            "| Klasa patologii | Liczba par `(imię, płeć)` | Unikalne imiona | Wystąpienia w korpusie | Top-10 przykładów `name -> {M..W}` |",
            "|---|---:|---:|---:|---|",
        ])
        for code, data in (p2.get("pathologies") or {}).items():
            ex_str = "; ".join(
                f"`{_md_esc(ex['name'])} [{ex['gender']}]` (`M:{_md_esc(ex['cases']['M'])} / D:{_md_esc(ex['cases']['D'])} / N:{_md_esc(ex['cases']['N'])} / Ms:{_md_esc(ex['cases']['Ms'])}`, freq={ex['freq']})"
                for ex in (data.get("examples") or [])[:10]
            ) or "—"
            lines.append(
                f"| `{code}` | {data['count']} | {data['unique_names_count']} | {data['weighted_occurrences']} | {ex_str} |"
            )
        if p2.get("top_20_overall_examples"):
            lines.extend(["", "### Top-20 przykładów deklinacji patologicznej (pełne 7 przypadków)", ""])
            for ex in p2["top_20_overall_examples"][:20]:
                lines.append(
                    f"- **`{_md_esc(ex['name'])}` (`{ex['gender']}`, freq={ex['freq']})** [{', '.join(ex['pathologies'])}]: "
                    f"`{json.dumps(ex['cases'], ensure_ascii=False)}`"
                )

    lines.extend([
        "",
        "## 3. Sonda 3 — Stress-test Bramki EN–PL (`IoU >= " + f"{cfg['pair_min_iou']:.2f}`)",
        "",
    ])
    if p3.get("skipped"):
        lines.append("*(Sonda 3 pominięta przez selektor `--probes`.)*")
    else:
        num_drop = p3["LITMUS_DIALOGUE_NUMBER_DROPPED"]
        sign_tr = p3["LITMUS_SIGN_OVER_TRUNCATION"]
        en_leak = p3["LITMUS_EN_LEAK"]
        nn_stray = p3["LITMUS_CORRUPTED_DOUBLE_BACKSLASH_N"]
        multi_act = p3["LITMUS_UNHANDLED_MULTI_ACTOR_PATTERNS"]
        lines.extend([
            "| Reguła / Sonda | Liczba trafień | Rate / 100k | Dotknięte serie | Sprawdzone jednostki |",
            "|---|---:|---:|---:|---:|",
            f"| `LITMUS_DIALOGUE_NUMBER_DROPPED` | {num_drop['hits_count']} | {num_drop['rate_per_100k']:.2f} | {num_drop['affected_series_count']} | {num_drop['total_pairs_checked']} par |",
            f"| `LITMUS_SIGN_OVER_TRUNCATION` | {sign_tr['hits_count']} | {sign_tr['rate_per_100k']:.2f} ({sign_tr['pct_of_long_signs']:.2f}%) | {sign_tr['affected_series_count']} | {sign_tr['total_long_sign_pairs_checked']} znaków `>=60c` |",
            f"| `LITMUS_EN_LEAK` | {en_leak['hits_count']} | {en_leak['rate_per_100k']:.2f} | {en_leak['affected_series_count']} | {en_leak['total_pairs_checked']} par |",
            f"| `LITMUS_CORRUPTED_DOUBLE_BACKSLASH_N` | {nn_stray['hits_count']} | {nn_stray['rate_per_100k']:.2f} | {nn_stray['affected_series_count']} | {nn_stray['total_pairs_checked']} par |",
            f"| `LITMUS_UNHANDLED_MULTI_ACTOR_PATTERNS` | {multi_act['unhandled_unique_count']} tagów (`{multi_act['unhandled_occurrences']}` wyst.) | — | — | {multi_act['total_multi_actor_tags_unique']} unikalnych |",
            "",
            "### `LITMUS_DIALOGUE_NUMBER_DROPPED` — Top-30 liczb EN oraz Top-30 wyrazów PL",
            "",
            "- **Top-30 liczb EN:** " + (
                ", ".join(f"`{_md_esc(x['number'])}` ({x['count']})" for x in num_drop["top_30_en_numbers"])
                or "*(brak)*"
            ),
            "- **Top-30 wyrazów PL w liniach z pominiętą cyfrą:** " + (
                ", ".join(f"`{_md_esc(x['word'])}` ({x['count']})" for x in num_drop["top_30_pl_words"])
                or "*(brak)*"
            ),
            "",
            "### `LITMUS_DIALOGUE_NUMBER_DROPPED` — Top-20 przykładów",
            "",
        ])
        if num_drop["examples"]:
            for ex in num_drop["examples"][:20]:
                lines.append(
                    f"- `[{_md_esc(ex['series'])}:{_md_esc(ex['episode_id'])} | num={_md_esc(ex['number'])} | IoU={ex['iou']:.2f}]` "
                    f"EN: `{_md_esc(ex['en'])}` -> PL: `{_md_esc(ex['pl'])}`"
                )
        else:
            lines.append("- *(brak trafień)*")

        lines.extend(["", "### `LITMUS_SIGN_OVER_TRUNCATION` — Top-20 przykładów", ""])
        if sign_tr["examples"]:
            for ex in sign_tr["examples"][:20]:
                lines.append(
                    f"- `[{_md_esc(ex['series'])}:{_md_esc(ex['episode_id'])} | EN({ex['en_len']})->PL({ex['pl_len']}) ratio={ex['ratio']:.2f} IoU={ex['iou']:.2f}]` "
                    f"EN: `{_md_esc(ex['en'])}` -> PL: `{_md_esc(ex['pl'])}`"
                )
        else:
            lines.append("- *(brak trafień)*")

        lines.extend([
            "",
            "### `LITMUS_UNHANDLED_MULTI_ACTOR_PATTERNS` — Taksonomia wzorców wieloosobowych",
            "",
            "| Wzorzec | Obsłużony przez `_is_multi_speaker_delimited_tag` | Unikalne etykiety | Wystąpienia | Serie | Przykłady |",
            "|---|:---:|---:|---:|---:|---|",
        ])
        if multi_act["patterns"]:
            for pat in multi_act["patterns"]:
                ex_s = ", ".join(f"`{_md_esc(e['actor'])}` ({e['occurrences']})" for e in pat["examples"][:5]) or "—"
                handled_s = "TAK" if pat["handled_by_sm_delim"] else "**NIE**"
                lines.append(
                    f"| `{pat['pattern']}` | {handled_s} | {pat['unique_tags_count']} | {pat['occurrences']} | {pat['affected_series_count']} | {ex_s} |"
                )
        else:
            lines.append("| *(brak)* | — | 0 | 0 | 0 | — |")

    lines.extend([
        "",
        "## 4. Automatyczna Priorytetyzacja na Fazę B2 (Reguły Pełnodziedzinowe)",
        "",
        "| Priorytet | Status | Sonda | Moduł docelowy | Klasa / Reguła | Metryka | Rekomendowana reguła pełnodziedzinowa |",
        "|---|---|---|---|---|---|---|",
    ])
    if prio_items:
        for item in prio_items:
            lines.append(
                f"| **{item['priority']}** | `{item.get('lock_status', 'EDITABLE')}` | `{item['source_probe']}` | "
                f"`{_md_esc(item['target_module'])}` | `{_md_esc(item['rule_class'])}` | "
                f"{_md_esc(item['metric_summary'])} | {_md_esc(item['full_domain_rule_recommendation'])} |"
            )
    else:
        lines.append("| — | — | — | — | — | Brak anomalii | Brak działań B2 |")

    # Section 5: Probe 5 (avt_linter.py)
    lines.extend(["", "## 5. Sonda 5 — Linter i Higiena Fazy 7 (`avt_linter.py` [Z16_LOCKED])", ""])
    if not p5 or p5.get("skipped"):
        lines.append("*(Sonda 5 pominięta lub brak danych.)*")
    else:
        fr = p5["fixed_replacements"]
        p7_hyg = p5["phase_7_hygiene"]
        lines.extend([
            f"- **`AVTLinter.FIXED_REPLACEMENTS`:** aktywnych reguł `{fr['active_rules_count']}/{fr['total_rules']}` | mutacje: `{fr['total_mutated_events']}` | błędy idempotencji: **`{fr['total_idempotence_failures']}`**",
            f"- **`EpisodeQualityGate._run_phase_7_hygiene`:** mutacje: `{p7_hyg['mutated_lines_count']}` (`{p7_hyg['rate_per_100k']:.2f}/100k`), serie: `{p7_hyg['affected_series_count']}`, błędy idempotencji: **`{p7_hyg['idempotence_failures']}`**",
            "",
            "### Top-40 najbardziej aktywnych reguł `FIXED_REPLACEMENTS`",
            "",
            "| Rule # | Filar | Mutacje | Serie | Idemp. err | Top-3 `before -> after` |",
            "|---:|---|---:|---:|---:|---|",
        ])
        if fr["top_40_rules"]:
            for rr in fr["top_40_rules"]:
                t3 = ", ".join(
                    f"`{_md_esc(d['before'])} -> {_md_esc(d['after'])}` ({d['count']})"
                    for d in (rr.get("top_diff_patterns") or [])[:3]
                ) or "—"
                lines.append(
                    f"| {rr['rule_idx']} | `{_md_esc(rr['pillar_tag'][:70])}` | {rr['mutated_lines_count']} | "
                    f"{rr['affected_series_count']} | **{rr['idempotence_failures']}** | {t3} |"
                )
        else:
            lines.append("| — | *(brak aktywnych reguł)* | 0 | 0 | 0 | — |")

        lines.extend([
            "",
            "### `Phase 7 Hygiene` — Top-25 etykiet `fixes` oraz Top-10 par zmian",
            "",
            "- **Top-25 etykiet `fixes`:** " + (
                ", ".join(f"`{_md_esc(x['label'])}` ({x['count']})" for x in p7_hyg["top_25_fix_labels"]) or "*(brak)*"
            ),
            "- **Top-10 zmian:** " + (
                ", ".join(f"`{_md_esc(d['before'])} -> {_md_esc(d['after'])}` ({d['count']})" for d in p7_hyg["top_25_diff_patterns"][:10]) or "*(brak)*"
            ),
            "",
            "### 4 samodzielne mutatory `avt_linter.py`",
            "",
            "| # | Mutator | Mutacje | Rate / 100k | Serie | Idemp. err | Top-5 `before -> after` |",
            "|---:|---|---:|---:|---:|---:|---|",
        ])
        for m in p5["standalone_mutators"]:
            t5 = ", ".join(
                f"`{_md_esc(d['before'])} -> {_md_esc(d['after'])}` ({d['count']})"
                for d in (m.get("top_diff_patterns") or [])[:5]
            ) or "—"
            lines.append(
                f"| {m['order']} | `{m['id']}` | {m['mutated_lines_count']} | {m['mutation_rate_per_100k']:.2f} | "
                f"{m['affected_series_count']} | **{m['idempotence_failures']}** | {t5} |"
            )

    # Section 6: Probe 6 (translator.py post-processors + sign pipeline)
    lines.extend(["", "## 6. Sonda 6 — Post-Procesory `translator.py` oraz Potok Szyldów / Typesettingu", ""])
    if not p6 or p6.get("skipped"):
        lines.append("*(Sonda 6 pominięta lub brak danych.)*")
    else:
        sp = p6["sign_pipeline"]
        lines.extend([
            "### 6a. 4 post-procesory `translator.py` na liniach dialogowych PL",
            "",
            "| # | Funkcja | Mutacje | Rate / 100k | Serie | Idemp. err | Top-5 `before -> after` |",
            "|---:|---|---:|---:|---:|---:|---|",
        ])
        for m in p6["translator_postprocessors"]:
            t5 = ", ".join(
                f"`{_md_esc(d['before'])} -> {_md_esc(d['after'])}` ({d['count']})"
                for d in (m.get("top_diff_patterns") or [])[:5]
            ) or "—"
            lines.append(
                f"| {m['order']} | `{m['id']}` | {m['mutated_lines_count']} | {m['mutation_rate_per_100k']:.2f} | "
                f"{m['affected_series_count']} | **{m['idempotence_failures']}** | {t5} |"
            )
        lines.extend([
            "",
            f"### 6b. Potok szyldów i napisów ekranowych (`{sp['unique_signs_evaluated']}` unikalnych z `{sp['total_sign_occurrences']}` wystąpień, zmutowane: `{sp['mutated_unique_signs_count']}`)",
            "",
            "| Klasa błędu | Unikalne szyldy | % unikalnych | Wystąpienia (ważone) | Dotknięte serie |",
            "|---|---:|---:|---:|---:|",
        ])
        for ecode, edata in (sp.get("error_classes") or {}).items():
            lines.append(
                f"| `{ecode}` | {edata['unique_signs_count']} | {edata['pct_of_unique_signs']:.3f}% | "
                f"{edata['weighted_occurrences']} | {edata['affected_series_count']} |"
            )
        for ecode, edata in (sp.get("error_classes") or {}).items():
            if edata["examples"]:
                lines.extend(["", f"#### `{ecode}` — Przykłady", ""])
                for ex in edata["examples"][:5]:
                    lines.append(
                        f"- `[{_md_esc(ex['series'])}:{_md_esc(ex['episode_id'])} | occ={ex['occurrences']}]` "
                        f"`{_md_esc(ex['before'])}` -> `{_md_esc(ex['after'])}`"
                    )

    # Section 7: Probe 7 (audit_e1_gate 10 detectors + morph/TV)
    lines.extend(["", "## 7. Sonda 7 — Pełne Detektory `audit_e1_gate.py` oraz Sondy Morfologiczne i Rejestr T-V", ""])
    if not p7 or p7.get("skipped"):
        lines.append("*(Sonda 7 pominięta lub brak danych.)*")
    else:
        lines.extend([
            "### 7a. 10 jednowierszowych detektorów bramki E1",
            "",
            "| Reguła | Trafienia | Rate / 100k | Dotknięte serie | Przykładowe dopasowanie |",
            "|---|---:|---:|---:|---|",
        ])
        for dcode, ddata in (p7.get("single_line_detectors") or {}).items():
            ex0 = ddata["examples"][0]["match"] if ddata.get("examples") else "—"
            lines.append(
                f"| `{dcode}` | {ddata['hits_count']} | {ddata['rate_per_100k']:.2f} | "
                f"{ddata['affected_series_count']} | `{_md_esc(ex0)}` |"
            )
        mp = p7["morph_and_register_probes"]
        lam_d = mp["MORPH_UNLISTED_NON_VERB_LAM"]
        cie_d = mp["MORPH_NON_PREPOSITIONAL_CIE_NOUNS"]
        tv_d = mp["GATE_TV_REGISTER_SIGNALS"]
        lines.extend([
            "",
            "### 7b. Sondy morfologiczne oraz sygnały rejestru T-V",
            "",
            f"- **`MORPH_UNLISTED_NON_VERB_LAM` (`{lam_d['unique_tokens_count']}` unikalnych tokenów, `{lam_d['total_hits']}` trafień):** " + (
                ", ".join(f"`{_md_esc(x['token'])}` ({x['count']}, {x['series_count']}s)" for x in lam_d["top_40_tokens"])
                or "*(brak)*"
            ),
            f"- **`MORPH_NON_PREPOSITIONAL_CIE_NOUNS` (`matched_2p={cie_d['matched_2p_cie_count']}`, `unlisted_all={cie_d['unlisted_cie_nouns_count']}`):** " + (
                ", ".join(
                    f"`{_md_esc(x['token'])}` (prep={x['prep_count']}/bare={x['bare_count']}, x{x['prep_to_bare_ratio']})"
                    for x in (cie_d["top_50_matched_2p_cie"][:15] or cie_d["top_50_unlisted_cie_nouns"][:20])
                )
                or "*(brak)*"
            ),
            f"- **`GATE_TV_REGISTER_SIGNALS`:** nieformalny `ty`: `{tv_d['informal_hits_count']}` (`{tv_d['informal_rate_per_100k']:.2f}/100k`, {tv_d['informal_series_count']} serii) | formalny `pan/pani`: `{tv_d['formal_hits_count']}` (`{tv_d['formal_rate_per_100k']:.2f}/100k`, {tv_d['formal_series_count']} serii) | wspólne w jednej linii: `{tv_d['both_on_same_line_hits']}`",
            "- **Top-30 tokenów nieformalnych T-V:** " + (
                ", ".join(f"`{_md_esc(x['token'])}` ({x['count']})" for x in tv_d["top_30_informal_tokens"]) or "*(brak)*"
            ),
            "- **Top-30 tokenów formalnych T-V:** " + (
                ", ".join(f"`{_md_esc(x['token'])}` ({x['count']})" for x in tv_d["top_30_formal_tokens"]) or "*(brak)*"
            ),
        ])

    # Section 8: Probe 8 (scene_discourse.py + 3 remaining series_memory.py mutators)
    lines.extend(["", "## 8. Sonda 8 — `scene_discourse.py` [DEF02_LOCKED] oraz 3 Dodatkowe Mutatory `series_memory.py`", ""])
    if not p8 or p8.get("skipped"):
        lines.append("*(Sonda 8 pominięta lub brak danych.)*")
    else:
        sd_fp = p8["SD_FALSE_PLURAL_2P_ON_SINGULAR_EN"]
        dv_fp = p8["SD_DUAL_VOICE_FALSE_POSITIVE"]
        lines.extend([
            f"- **`SD_FALSE_PLURAL_2P_ON_SINGULAR_EN`:** sprzeczności (`detect_plural_addressee` vs 2. os. lp.): **`{sd_fp['hits_count']}`** / `{sd_fp['checked_plain_en_you_pairs']}` par `\\byou\\b` bez znaczników mn. ({sd_fp['rate_per_100k_pairs']:.2f}/100k), ogółem `detect_plural_addressee(PL)==True`: `{sd_fp['all_pl_plural_on_plain_you_hits']}`, EN-false-plural vs PL-sg: `{sd_fp['en_false_plural_vs_pl_singular_hits']}`, serie: `{sd_fp['affected_series_count']}`",
            "- **Top-30 tokenów PL wyzwalających `detect_plural_addressee`:** " + (
                ", ".join(f"`{_md_esc(x['token'])}` ({x['count']})" for x in sd_fp["top_30_trigger_pl_tokens"]) or "*(brak)*"
            ),
            f"- **`SD_DUAL_VOICE_FALSE_POSITIVE`:** **`{dv_fp['false_positive_hits']}`** fałszywych dopasowań na `{dv_fp['total_is_dual_voice_matches']}` linii (`{dv_fp['rate_per_100k']:.2f}/100k`, {dv_fp['affected_series_count']} serii), przyczyny: `{json.dumps(dv_fp['reasons'], ensure_ascii=False)}`",
            "",
            "### 3 pozostałe mutatory `series_memory.py`",
            "",
            "| Mutator | Mutacje | Rate / 100k | Serie | Idemp. err | Top-5 `before -> after` |",
            "|---|---:|---:|---:|---:|---|",
        ])
        for m in p8["series_memory_extra_mutators"]:
            t5 = ", ".join(
                f"`{_md_esc(d['before'])} -> {_md_esc(d['after'])}` ({d['count']})"
                for d in (m.get("top_diff_patterns") or [])[:5]
            ) or "—"
            lines.append(
                f"| `{m['id']}` | {m['mutated_lines_count']} | {m['mutation_rate_per_100k']:.2f} | "
                f"{m['affected_series_count']} | **{m['idempotence_failures']}** | {t5} |"
            )

    lines.append("")
    return "\n".join(lines)


def _count_index_records_quick(index_path: Path) -> int:
    cnt = 0
    with index_path.open("r", encoding="utf-8", errors="replace") as fh:
        for ln in fh:
            if ln.strip():
                cnt += 1
    return cnt


def run_litmus_audit(
    index_path: Path,
    out_dir: Path,
    extracted_dir: Optional[Path] = None,
    limit_episodes: int = 0,
    min_actor_freq: int = 3,
    min_iou: float = 0.70,
    max_examples_per_probe: int = 20,
    probes: str = "all",
    out_prefix: str = "",
) -> Dict[str, Any]:
    """
    Runs the complete Phase A2+ litmus audit (Probes 1-3, 5-8 selected by `--probes`)
    and writes `<out_prefix>litmus_findings.json` + `<out_prefix>raport_papierek_lakmusowy_e.md` to `out_dir`.
    """
    t0 = time.monotonic()
    enabled_probes = parse_probes_arg(probes)
    eff_prefix = str(out_prefix or "").strip()

    index_resolved = Path(index_path).resolve()
    out_resolved = Path(out_dir).resolve()
    out_resolved.mkdir(parents=True, exist_ok=True)
    eff_extracted_dir = (
        Path(extracted_dir).resolve()
        if extracted_dir is not None
        else (out_resolved / "extracted" if (out_resolved / "extracted").exists() else index_resolved.parent / "extracted")
    )
    extracted_map = _load_extracted_map(eff_extracted_dir) if eff_extracted_dir.exists() else {}

    total_index_records = _count_index_records_quick(index_resolved)
    total_expected_pl = min(limit_episodes, total_index_records) if (limit_episodes and limit_episodes > 0) else total_index_records

    need_p1 = 1 in enabled_probes
    need_p2 = 2 in enabled_probes
    need_p3 = 3 in enabled_probes
    need_p5 = 5 in enabled_probes
    need_p6 = 6 in enabled_probes
    need_p7 = 7 in enabled_probes
    need_p8 = 8 in enabled_probes
    need_en_pairs = need_p3 or need_p8

    mutator_trackers = (
        [
            MutatorProbeTracker(order, m_id, fn, orig_fn, prefilter, max_examples=25)
            for order, m_id, fn, orig_fn, prefilter in _get_mutator_specs()
        ]
        if need_p1
        else []
    )

    # Probe 2 & multi-actor raw accumulators
    decl_actor_freq: Counter[str] = Counter()
    raw_actor_counts: Counter[str] = Counter()
    raw_actor_series: Dict[str, Set[str]] = defaultdict(set)

    # Probe 3 accumulators
    aligned_dialogue_pairs_total = 0
    num_drop_hits = 0
    num_drop_series: Set[str] = set()
    num_drop_en_nums: Counter[str] = Counter()
    num_drop_pl_words: Counter[str] = Counter()
    num_drop_pl_words_raw: Counter[str] = Counter()
    num_drop_examples: List[Dict[str, Any]] = []
    num_drop_seen_pairs: Set[Tuple[str, str]] = set()

    aligned_long_sign_pairs_total = 0
    sign_trunc_hits = 0
    sign_trunc_series: Set[str] = set()
    sign_trunc_examples: List[Dict[str, Any]] = []
    sign_trunc_seen_pairs: Set[Tuple[str, str]] = set()

    en_leak_hits = 0
    en_leak_series: Set[str] = set()
    en_leak_examples: List[Dict[str, Any]] = []

    nn_stray_hits = 0
    nn_stray_series: Set[str] = set()
    nn_stray_examples: List[Dict[str, Any]] = []

    # Probe 5-8 trackers
    p5_fixed_probe = AvtLinterFixedReplacementsProbe(chunk_size=26, max_examples_per_rule=10) if need_p5 else None
    p5_phase7_probe = Phase7HygieneProbe(max_examples=25) if need_p5 else None
    p5_standalone = _build_probe5_standalone_trackers() if need_p5 else []

    p6_postprocs = _build_probe6a_postproc_trackers() if need_p6 else []
    p6_signs = SignPipelineProbe(max_unique_signs=150000, max_examples=max_examples_per_probe) if need_p6 else None

    p7_tracker = Probe7GateAndMorphTracker(max_examples=max_examples_per_probe) if need_p7 else None
    p8_tracker = Probe8DiscourseAndExtraSmTracker(max_examples=max_examples_per_probe) if need_p8 else None

    episodes_pl = 0
    episodes_en_pl_pairs = 0
    parse_failures = 0
    dialogue_lines_pl = 0
    skipped_events_pl = 0
    audited_series_pl: Set[str] = set()
    seen_pl_paths: Set[str] = set()

    with warnings.catch_warnings():
        warnings.simplefilter("ignore", SubtitleAttributeWarning)
        with index_resolved.open("r", encoding="utf-8", errors="replace") as fh:
            for raw_line in fh:
                if limit_episodes and limit_episodes > 0 and episodes_pl >= limit_episodes:
                    break
                s = raw_line.strip()
                if not s:
                    continue
                try:
                    rec = json.loads(s)
                except json.JSONDecodeError:
                    parse_failures += 1
                    continue

                pl_path, en_path = _resolve_episode_sub_paths(rec, extracted_map)
                if pl_path is None:
                    continue

                norm_pl_key = os.path.normcase(os.path.normpath(str(pl_path)))
                if norm_pl_key in seen_pl_paths:
                    continue
                seen_pl_paths.add(norm_pl_key)

                subs_pl, _, pl_err = load_subtitles_with_fallback(pl_path)
                if subs_pl is None or pl_err:
                    parse_failures += 1
                    continue

                episodes_pl += 1
                series_folder = str(rec.get("series_folder") or pl_path.parent.name or "_unknown")
                episode_id = str(rec.get("episode_id") or pl_path.stem)
                audited_series_pl.add(series_folder)

                report_pl = StyleMatrixReport(subs_pl)
                ep_bare_cap_n_words: Optional[Set[str]] = None

                pl_dialogue_events: List[pysubs2.SSAEvent] = []
                pl_sign_events: List[pysubs2.SSAEvent] = []
                ep_actor_set_p8: Set[str] = set()

                for idx, ev in enumerate(subs_pl.events):
                    if ev.is_comment:
                        continue
                    raw_text = ev.text or ""
                    if is_ass_vector_drawing(raw_text):
                        skipped_events_pl += 1
                        continue
                    if report_pl.is_screen_sign(idx):
                        if need_en_pairs:
                            pl_sign_events.append(ev)
                        if p6_signs is not None and not e1_gate._is_song_event(ev, None):
                            style_obj = getattr(subs_pl, "styles", {}).get(ev.style) if hasattr(subs_pl, "styles") else None
                            p6_signs.add_occurrence(raw_text, style_obj, series_folder, episode_id)
                        skipped_events_pl += 1
                        continue
                    if not report_pl.is_dialogue(idx):
                        skipped_events_pl += 1
                        continue

                    pl_dialogue_events.append(ev)
                    dialogue_lines_pl += 1

                    # Probe 1: 10 series_memory mutators
                    if need_p1:
                        for tracker in mutator_trackers:
                            tracker.check_line(raw_text, series_folder, episode_id)

                    # Probe 5: AVTLinter.FIXED_REPLACEMENTS + Phase 7 + 4 standalone mutators
                    if need_p5:
                        assert p5_fixed_probe is not None and p5_phase7_probe is not None
                        p5_fixed_probe.check_line(raw_text, series_folder, episode_id)
                        p5_phase7_probe.check_line(raw_text, series_folder, episode_id)
                        for tracker in p5_standalone:
                            tracker.check_line(raw_text, series_folder, episode_id)

                    # Probe 6a: 4 translator.py post-processors
                    if need_p6:
                        for tracker in p6_postprocs:
                            tracker.check_line(raw_text, series_folder, episode_id)

                    # Probe 7: 10 single-line gate detectors + morph/TV probes
                    if need_p7 and p7_tracker is not None:
                        if r"\NN" in raw_text and ep_bare_cap_n_words is None:
                            ep_bare_cap_n_words = _collect_ep_bare_cap_n_words(subs_pl)
                        p7_tracker.check_line(
                            ev,
                            series_folder,
                            episode_id,
                            ep_bare_cap_n_words or set(),
                        )

                    # Probe 2, 3, & 8 actor extraction from Name column
                    raw_actor = str(ev.name or "").strip()
                    if raw_actor and (need_p2 or need_p3 or need_p8):
                        if need_p2 or need_p3:
                            raw_actor_counts[raw_actor] += 1
                            raw_actor_series[raw_actor].add(series_folder)
                        norm_actor = normalize_actor_name_for_declension(raw_actor)
                        if norm_actor:
                            if need_p2:
                                decl_actor_freq[norm_actor] += 1
                            if need_p8 and len(norm_actor) >= 3:
                                ep_actor_set_p8.add(norm_actor)

                # Probe 8 PL dialogue pass (with complete per-episode ep_actors list)
                if need_p8 and p8_tracker is not None:
                    ep_actors_sorted = sorted(ep_actor_set_p8)
                    ep_actors_re = (
                        re.compile(r"\b(?:" + "|".join(re.escape(n) for n in ep_actors_sorted) + r")\b", re.IGNORECASE)
                        if ep_actors_sorted
                        else None
                    )
                    prev_p8_text: Optional[str] = None
                    for ev in pl_dialogue_events:
                        raw_t = ev.text or ""
                        raw_act = str(ev.name or "").strip()
                        p8_tracker.check_pl_line(
                            raw_t,
                            raw_act,
                            series_folder,
                            episode_id,
                            prev_p8_text,
                            ep_actors_sorted,
                            ep_actors_re,
                        )
                        prev_p8_text = raw_t

                # Probe 3 & Probe 8 EN-PL paired checks
                if need_en_pairs and en_path is not None and en_path.exists():
                    subs_en, _, en_err = load_subtitles_with_fallback(en_path)
                    if subs_en is not None and not en_err:
                        episodes_en_pl_pairs += 1
                        report_en = StyleMatrixReport(subs_en)

                        en_dialogue_events: List[pysubs2.SSAEvent] = []
                        long_en_sign_events: List[pysubs2.SSAEvent] = []
                        for e_idx, eev in enumerate(subs_en.events):
                            if eev.is_comment or is_ass_vector_drawing(eev.text or ""):
                                continue
                            if report_en.is_screen_sign(e_idx):
                                if need_p3:
                                    en_pure_cand = e1_gate._pure_onscreen_text(_HTML_TAG_RE.sub("", eev.text or ""))
                                    if len(en_pure_cand) >= 60 and not _RAW_VEC_EN_RE.match(en_pure_cand):
                                        long_en_sign_events.append(eev)
                                continue
                            if report_en.is_dialogue(e_idx):
                                en_dialogue_events.append(eev)

                        for pev, eev in _align_en_pl_dialogues(pl_dialogue_events, en_dialogue_events, tol_ms=500):
                            iou = compute_temporal_iou(pev, eev)
                            if iou < min_iou:
                                continue

                            pl_raw_t = pev.text or ""
                            pl_no_tags = _ASS_TAG_RE.sub("", pl_raw_t)
                            en_pure = e1_gate._pure_onscreen_text(_HTML_TAG_RE.sub("", eev.text or ""))

                            if need_p8 and p8_tracker is not None:
                                p8_tracker.check_en_pl_pair(en_pure, pl_no_tags, iou, series_folder, episode_id)

                            if need_p3:
                                aligned_dialogue_pairs_total += 1
                                pl_pure = e1_gate._pure_onscreen_text(_HTML_TAG_RE.sub("", pl_raw_t))

                                dropped_num = e1_gate._find_dropped_dialogue_number(en_pure, pl_pure)
                                if dropped_num is not None:
                                    num_drop_hits += 1
                                    num_drop_series.add(series_folder)
                                    num_drop_en_nums[dropped_num] += 1
                                    for w in _PL_WORD_TOKEN_RE.findall(pl_pure):
                                        wl = w.lower()
                                        if len(wl) >= 2:
                                            num_drop_pl_words_raw[wl] += 1
                                            if wl not in _PL_NUMBER_PROBE_GLUE_STOPWORDS:
                                                num_drop_pl_words[wl] += 1
                                    pk = (series_folder, en_pure[:80])
                                    if len(num_drop_examples) < max_examples_per_probe and pk not in num_drop_seen_pairs:
                                        num_drop_seen_pairs.add(pk)
                                        num_drop_examples.append({
                                            "series": series_folder,
                                            "episode_id": episode_id,
                                            "number": dropped_num,
                                            "iou": round(iou, 3),
                                            "en": en_pure[:180],
                                            "pl": pl_pure[:180],
                                        })

                                if e1_gate._is_en_leak_candidate(pl_pure, en_pure):
                                    en_leak_hits += 1
                                    en_leak_series.add(series_folder)
                                    if len(en_leak_examples) < max_examples_per_probe:
                                        en_leak_examples.append({
                                            "series": series_folder,
                                            "episode_id": episode_id,
                                            "iou": round(iou, 3),
                                            "en": en_pure[:180],
                                            "pl": pl_pure[:180],
                                        })

                                if r"\NN" in pl_no_tags:
                                    if ep_bare_cap_n_words is None:
                                        ep_bare_cap_n_words = _collect_ep_bare_cap_n_words(subs_pl)
                                    if e1_gate._has_corrupted_double_backslash_n(
                                        pl_no_tags,
                                        known_names_lower=None,
                                        en_ref=en_pure,
                                        le_entry=None,
                                        episode_bare_cap_n_words=ep_bare_cap_n_words,
                                    ):
                                        nn_stray_hits += 1
                                        nn_stray_series.add(series_folder)
                                        if len(nn_stray_examples) < max_examples_per_probe:
                                            nn_stray_examples.append({
                                                "series": series_folder,
                                                "episode_id": episode_id,
                                                "iou": round(iou, 3),
                                                "en": en_pure[:180],
                                                "pl": pl_no_tags[:180],
                                            })

                        if need_p3 and long_en_sign_events and pl_sign_events:
                            for pev_s, eev_s in _align_en_pl_dialogues(pl_sign_events, long_en_sign_events, tol_ms=500):
                                iou_s = compute_temporal_iou(pev_s, eev_s)
                                if iou_s < min_iou:
                                    continue
                                en_pure_sign = e1_gate._pure_onscreen_text(_HTML_TAG_RE.sub("", eev_s.text or ""))
                                if len(en_pure_sign) < 60 or _RAW_VEC_EN_RE.match(en_pure_sign):
                                    continue
                                pl_pure_sign = e1_gate._pure_onscreen_text(_HTML_TAG_RE.sub("", pev_s.text or ""))
                                aligned_long_sign_pairs_total += 1
                                if 0 < len(pl_pure_sign) < 0.30 * len(en_pure_sign):
                                    sign_trunc_hits += 1
                                    sign_trunc_series.add(series_folder)
                                    sk = (series_folder, en_pure_sign[:80])
                                    if len(sign_trunc_examples) < max_examples_per_probe and sk not in sign_trunc_seen_pairs:
                                        sign_trunc_seen_pairs.add(sk)
                                        sign_trunc_examples.append({
                                            "series": series_folder,
                                            "episode_id": episode_id,
                                            "en_len": len(en_pure_sign),
                                            "pl_len": len(pl_pure_sign),
                                            "ratio": round(len(pl_pure_sign) / max(1, len(en_pure_sign)), 3),
                                            "iou": round(iou_s, 3),
                                            "en": en_pure_sign[:180],
                                            "pl": pl_pure_sign[:180],
                                        })

                if episodes_pl % 250 == 0:
                    el_s = time.monotonic() - t0
                    denom_ep = max(episodes_pl, total_expected_pl)
                    pct = (100.0 * episodes_pl / denom_ep) if denom_ep > 0 else 100.0
                    eta_s = (el_s / episodes_pl) * max(0, denom_ep - episodes_pl)
                    uniq_s_cnt = len(p6_signs.unique_signs) if p6_signs is not None else 0
                    print(
                        f"[LITMUS PROGRESS] {episodes_pl}/{denom_ep} ({pct:.1f}%) | elapsed={el_s:.0f}s | "
                        f"eta={eta_s:.0f}s | dlg={dialogue_lines_pl} | uniq_signs={uniq_s_cnt}",
                        flush=True,
                    )

    # Finalize Probe 1
    if need_p1:
        mutators_list = [tr_m.to_dict(dialogue_lines_pl) for tr_m in mutator_trackers]
        probe1_payload: Dict[str, Any] = {
            "skipped": False,
            "total_mutated_events_across_mutators": int(sum(m["mutated_lines_count"] for m in mutators_list)),
            "mutators": mutators_list,
        }
    else:
        probe1_payload = {"skipped": True, "total_mutated_events_across_mutators": 0, "mutators": []}

    # Finalize Probe 2
    if need_p2:
        probe2_payload = evaluate_declension_domain(
            decl_actor_freq,
            min_actor_freq=min_actor_freq,
            top_k=max_examples_per_probe,
        )
        probe2_payload["skipped"] = False
    else:
        probe2_payload = {
            "skipped": True,
            "min_actor_freq": int(min_actor_freq),
            "unique_names_count": 0,
            "evaluated_name_gender_pairs": 0,
            "pathologies": {},
            "top_20_overall_examples": [],
        }

    # Finalize Probe 3
    def _rate_100k(cnt: int, denom: int) -> float:
        return round(100000.0 * cnt / denom, 2) if denom > 0 else 0.0

    if need_p3:
        pat_stats: Dict[str, Dict[str, Any]] = {}
        unhandled_examples_scored: List[Tuple[int, Dict[str, Any]]] = []
        total_multi_unique = 0
        total_multi_occ = 0
        unhandled_unique = 0
        unhandled_occ = 0

        for raw_tag, occ in raw_actor_counts.most_common():
            res_cls = classify_multi_actor_tag(raw_tag)
            if res_cls is None:
                continue
            pat_name, is_handled = res_cls
            s_set = raw_actor_series[raw_tag]
            total_multi_unique += 1
            total_multi_occ += occ
            if not is_handled:
                unhandled_unique += 1
                unhandled_occ += occ
                unhandled_examples_scored.append((
                    occ,
                    {
                        "actor": raw_tag,
                        "pattern": pat_name,
                        "occurrences": int(occ),
                        "series_count": len(s_set),
                    },
                ))
            slot = pat_stats.setdefault(pat_name, {
                "pattern": pat_name,
                "handled_by_sm_delim": is_handled,
                "unique_tags_count": 0,
                "occurrences": 0,
                "series": set(),
                "examples": [],
            })
            slot["unique_tags_count"] += 1
            slot["occurrences"] += int(occ)
            slot["series"].update(s_set)
            if len(slot["examples"]) < max_examples_per_probe:
                slot["examples"].append({
                    "actor": raw_tag,
                    "occurrences": int(occ),
                    "series_count": len(s_set),
                })

        patterns_out: List[Dict[str, Any]] = []
        for slot in pat_stats.values():
            patterns_out.append({
                "pattern": slot["pattern"],
                "handled_by_sm_delim": bool(slot["handled_by_sm_delim"]),
                "unique_tags_count": int(slot["unique_tags_count"]),
                "occurrences": int(slot["occurrences"]),
                "affected_series_count": len(slot["series"]),
                "examples": slot["examples"],
            })
        patterns_out.sort(key=lambda p: (int(p["handled_by_sm_delim"]), -p["occurrences"], p["pattern"]))

        probe3_payload: Dict[str, Any] = {
            "skipped": False,
            "LITMUS_DIALOGUE_NUMBER_DROPPED": {
                "total_pairs_checked": int(aligned_dialogue_pairs_total),
                "hits_count": int(num_drop_hits),
                "rate_per_100k": _rate_100k(num_drop_hits, aligned_dialogue_pairs_total),
                "affected_series_count": len(num_drop_series),
                "top_30_en_numbers": [{"number": k, "count": int(v)} for k, v in num_drop_en_nums.most_common(30)],
                "top_30_pl_words": [{"word": k, "count": int(v)} for k, v in num_drop_pl_words.most_common(30)],
                "top_30_pl_words_raw": [{"word": k, "count": int(v)} for k, v in num_drop_pl_words_raw.most_common(30)],
                "examples": num_drop_examples,
            },
            "LITMUS_SIGN_OVER_TRUNCATION": {
                "total_long_sign_pairs_checked": int(aligned_long_sign_pairs_total),
                "hits_count": int(sign_trunc_hits),
                "rate_per_100k": _rate_100k(sign_trunc_hits, aligned_long_sign_pairs_total),
                "pct_of_long_signs": round(100.0 * sign_trunc_hits / aligned_long_sign_pairs_total, 2) if aligned_long_sign_pairs_total > 0 else 0.0,
                "affected_series_count": len(sign_trunc_series),
                "examples": sign_trunc_examples,
            },
            "LITMUS_EN_LEAK": {
                "total_pairs_checked": int(aligned_dialogue_pairs_total),
                "hits_count": int(en_leak_hits),
                "rate_per_100k": _rate_100k(en_leak_hits, aligned_dialogue_pairs_total),
                "affected_series_count": len(en_leak_series),
                "examples": en_leak_examples,
            },
            "LITMUS_CORRUPTED_DOUBLE_BACKSLASH_N": {
                "total_pairs_checked": int(aligned_dialogue_pairs_total),
                "hits_count": int(nn_stray_hits),
                "rate_per_100k": _rate_100k(nn_stray_hits, aligned_dialogue_pairs_total),
                "affected_series_count": len(nn_stray_series),
                "examples": nn_stray_examples,
            },
            "LITMUS_UNHANDLED_MULTI_ACTOR_PATTERNS": {
                "total_multi_actor_tags_unique": int(total_multi_unique),
                "total_multi_actor_occurrences": int(total_multi_occ),
                "unhandled_unique_count": int(unhandled_unique),
                "unhandled_occurrences": int(unhandled_occ),
                "patterns": patterns_out,
                "top_20_unhandled_examples": [x[1] for x in unhandled_examples_scored[:20]],
            },
        }
    else:
        probe3_payload = {"skipped": True}

    # Finalize Probe 5
    if need_p5 and p5_fixed_probe is not None and p5_phase7_probe is not None:
        probe5_payload: Dict[str, Any] = {
            "skipped": False,
            "fixed_replacements": p5_fixed_probe.to_dict(dialogue_lines_pl),
            "phase_7_hygiene": p5_phase7_probe.to_dict(dialogue_lines_pl),
            "standalone_mutators": [tr_m.to_dict(dialogue_lines_pl) for tr_m in p5_standalone],
        }
    else:
        probe5_payload = {"skipped": True}

    # Finalize Probe 6
    if need_p6 and p6_signs is not None:
        probe6_payload: Dict[str, Any] = {
            "skipped": False,
            "translator_postprocessors": [tr_m.to_dict(dialogue_lines_pl) for tr_m in p6_postprocs],
            "sign_pipeline": p6_signs.evaluate(),
        }
    else:
        probe6_payload = {"skipped": True}

    # Finalize Probe 7
    if need_p7 and p7_tracker is not None:
        probe7_payload: Dict[str, Any] = {"skipped": False, **p7_tracker.to_dict(dialogue_lines_pl)}
    else:
        probe7_payload = {"skipped": True}

    # Finalize Probe 8
    if need_p8 and p8_tracker is not None:
        probe8_payload: Dict[str, Any] = {"skipped": False, **p8_tracker.to_dict(dialogue_lines_pl)}
    else:
        probe8_payload = {"skipped": True}

    phase_b2_prio = build_phase_b2_prioritization(
        probe1_payload,
        probe2_payload,
        probe3_payload,
        probe5=probe5_payload,
        probe6=probe6_payload,
        probe7=probe7_payload,
        probe8=probe8_payload,
    )
    elapsed_s = round(time.monotonic() - t0, 2)

    sign_summary_eval = (
        int((probe6_payload.get("sign_pipeline") or {}).get("unique_signs_evaluated", 0))
        if need_p6
        else 0
    )
    sign_summary_occ = (
        int((probe6_payload.get("sign_pipeline") or {}).get("total_sign_occurrences", 0))
        if need_p6
        else 0
    )

    findings: Dict[str, Any] = {
        "schema_version": "1.1",
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "config": {
            "index_path": str(index_resolved),
            "extracted_dir": str(eff_extracted_dir),
            "out_dir": str(out_resolved),
            "limit_episodes": int(limit_episodes),
            "min_actor_freq": int(min_actor_freq),
            "pair_min_iou": float(min_iou),
            "probes": sorted(enabled_probes),
            "out_prefix": eff_prefix,
        },
        "summary": {
            "episodes_pl": int(episodes_pl),
            "unique_series_pl": len(audited_series_pl),
            "episodes_en_pl_pairs": int(episodes_en_pl_pairs),
            "parse_failures": int(parse_failures),
            "dialogue_lines_pl": int(dialogue_lines_pl),
            "skipped_non_dialogue_or_vector_pl": int(skipped_events_pl),
            "unique_signs_evaluated": sign_summary_eval,
            "total_sign_occurrences": sign_summary_occ,
            "aligned_dialogue_pairs_iou70": int(aligned_dialogue_pairs_total),
            "aligned_long_sign_pairs_iou70": int(aligned_long_sign_pairs_total),
            "unique_actor_names_declined": int(probe2_payload.get("unique_names_count", 0)),
            "raw_actor_tags_seen": len(raw_actor_counts),
            "elapsed_seconds": elapsed_s,
        },
        "probe_1_mutators": probe1_payload,
        "probe_2_declension": probe2_payload,
        "probe_3_gate_en_pl": probe3_payload,
        "probe_5_avt_linter": probe5_payload,
        "probe_6_translator_and_signs": probe6_payload,
        "probe_7_gate_full_and_morph": probe7_payload,
        "probe_8_discourse_and_extra_sm": probe8_payload,
        "phase_b2_prioritization": phase_b2_prio,
    }

    json_path = out_resolved / f"{eff_prefix}litmus_findings.json"
    md_path = out_resolved / f"{eff_prefix}raport_papierek_lakmusowy_e.md"
    json_path.write_text(json.dumps(findings, ensure_ascii=False, indent=2), encoding="utf-8")
    md_path.write_text(render_litmus_markdown_report(findings), encoding="utf-8")
    return findings


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Offline Phase A2+ (P20) litmus audit across PL lines, signs, actors, and EN-PL pairs (0.00 PLN)."
    )
    parser.add_argument("--index", required=True, help="Path to corpus_index.jsonl")
    parser.add_argument("--extracted-dir", default=None, help="Path to extracted/ directory with extract_state.jsonl")
    parser.add_argument("--out-dir", default=r"E:\corpus_analysis", help="Output directory for JSON and Markdown reports")
    parser.add_argument("--limit-episodes", type=int, default=0, help="Max PL episodes to audit (0 = all)")
    parser.add_argument("--min-actor-freq", type=int, default=3, help="Min corpus frequency for Probe 2 actors (default: 3)")
    parser.add_argument("--pair-min-iou", type=float, default=0.70, help="Minimum temporal IoU for Probe 3/8 pairs (default: 0.70)")
    parser.add_argument(
        "--probes",
        default="all",
        help="Comma-separated probe IDs from {1,2,3,5,6,7,8} or 'all' (default: all)",
    )
    parser.add_argument(
        "--out-prefix",
        default="",
        help="Filename prefix for litmus_findings.json and raport_papierek_lakmusowy_e.md (e.g. 'a2plus_')",
    )
    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = build_arg_parser()
    args = parser.parse_args(argv)
    try:
        parse_probes_arg(args.probes)
    except ValueError as exc:
        parser.error(str(exc))

    findings = run_litmus_audit(
        index_path=Path(args.index),
        out_dir=Path(args.out_dir),
        extracted_dir=Path(args.extracted_dir) if args.extracted_dir else None,
        limit_episodes=args.limit_episodes,
        min_actor_freq=args.min_actor_freq,
        min_iou=args.pair_min_iou,
        probes=args.probes,
        out_prefix=args.out_prefix,
    )
    smry = findings["summary"]
    pref = findings["config"].get("out_prefix", "")
    probes_s = ",".join(str(x) for x in findings["config"].get("probes", []))
    print(
        f"[A2 LITMUS COMPLETE] probes=[{probes_s}] | episodes_pl={smry['episodes_pl']} | pairs_en_pl={smry['episodes_en_pl_pairs']} | "
        f"lines_pl={smry['dialogue_lines_pl']} | uniq_signs={smry.get('unique_signs_evaluated', 0)} | "
        f"actors={smry['unique_actor_names_declined']} | elapsed={smry['elapsed_seconds']}s"
    )
    print(f"  findings: {findings['config']['out_dir']}\\{pref}litmus_findings.json")
    print(f"  report:   {findings['config']['out_dir']}\\{pref}raport_papierek_lakmusowy_e.md")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

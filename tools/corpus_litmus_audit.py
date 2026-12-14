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
from typing import Any, Callable, Dict, Iterable, List, Optional, Sequence, Set, Tuple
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
from avt_formatter import is_ass_vector_drawing
from corpus_audit_code import _align_en_pl_dialogues, _load_extracted_map
from corpus_index import load_subtitles_with_fallback
import metadata as md
import series_memory as sm
from style_matrix import StyleMatrixReport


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
    ):
        self.order = order
        self.mutator_id = mutator_id
        self.fn = fn
        self.use_prefilter = (fn is orig_fn)
        self.prefilter = prefilter
        self.max_examples = max_examples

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
            for (b, a), cnt in self.diff_patterns.most_common(30)
        ]
        return {
            "id": self.mutator_id,
            "order": self.order,
            "module": "series_memory.py",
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


def build_phase_b2_prioritization(
    probe1: Dict[str, Any],
    probe2: Dict[str, Any],
    probe3: Dict[str, Any],
) -> List[Dict[str, Any]]:
    """
    Produces automatic Phase B2 rule-level priorities solely from Probe 1-3 findings.
    Every recommendation describes a full-domain grammatical/morphological/structural rule
    without narrow word lists or series-specific literals.
    """
    items: List[Dict[str, Any]] = []

    # Probe 1 prioritization: idempotence failures first, then high-volume mutators
    for m in probe1.get("mutators") or []:
        cnt = int(m.get("mutated_lines_count", 0))
        idem_fail = int(m.get("idempotence_failures", 0))
        if idem_fail > 0:
            items.append({
                "priority": "P0",
                "source_probe": "Probe_1_Mutators",
                "target_module": f"series_memory.py:{m['id']}",
                "rule_class": "MUTATOR_NON_IDEMPOTENT",
                "metric_summary": f"idempotence_failures={idem_fail}, mutations={cnt}, series={m['affected_series_count']}",
                "full_domain_rule_recommendation": (
                    "Dodac pelnodziedzinowy warunek graniczny/kontekstowy zapewniajacy f(f(x)) == f(x) "
                    "oraz oslone tagow ASS i cytatow przed ponowna transformacja."
                ),
            })
        elif cnt > 0:
            prio = "P1" if (m.get("mutation_rate_per_100k", 0.0) >= 20.0 or m.get("affected_series_count", 0) >= 20) else "P2"
            items.append({
                "priority": prio,
                "source_probe": "Probe_1_Mutators",
                "target_module": f"series_memory.py:{m['id']}",
                "rule_class": f"MUTATOR_HIGH_CHURN_{m['id'].upper()}",
                "metric_summary": f"mutations={cnt} ({m['mutation_rate_per_100k']}/100k), series={m['affected_series_count']}",
                "full_domain_rule_recommendation": (
                    "Zweryfikowac Top-30 wzorcow before->after pod katem falszywych trafien skladniowych "
                    "i uogolnic reguly kontekstowe bez wprowadzania wyjatkow leksykalnych."
                ),
            })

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
    for code, data in (probe2.get("pathologies") or {}).items():
        cnt = int(data.get("count", 0))
        if cnt <= 0:
            continue
        prio, mod, rec = decl_guidance[code]
        items.append({
            "priority": prio,
            "source_probe": "Probe_2_Declension",
            "target_module": mod,
            "rule_class": code,
            "metric_summary": (
                f"pair_hits={cnt}, unique_names={data.get('unique_names_count', 0)}, "
                f"weighted_occ={data.get('weighted_occurrences', 0)}"
            ),
            "full_domain_rule_recommendation": rec,
        })

    # Probe 3 prioritization: EN-PL gate probes + multi-actor taxonomy
    p3_num = probe3.get("LITMUS_DIALOGUE_NUMBER_DROPPED") or {}
    if int(p3_num.get("hits_count", 0)) > 0:
        items.append({
            "priority": "P1",
            "source_probe": "Probe_3_Gate_EN_PL",
            "target_module": "tools/audit_e1_gate.py:_PL_NUMBER_WORD_RE",
            "rule_class": "LITMUS_DIALOGUE_NUMBER_DROPPED",
            "metric_summary": (
                f"hits={p3_num['hits_count']} ({p3_num['rate_per_100k']}/100k), "
                f"series={p3_num['affected_series_count']}"
            ),
            "full_domain_rule_recommendation": (
                "Uogolnic morfoskladniowy detektor polskich liczebnikow glownych, zbiorowych (-oro), "
                "ulomnych/aproksymacyjnych oraz wyrazen wielokrotnosci w _PL_NUMBER_WORD_RE na podstawie analizy Top-30 slow."
            ),
        })

    p3_sign = probe3.get("LITMUS_SIGN_OVER_TRUNCATION") or {}
    if int(p3_sign.get("hits_count", 0)) > 0:
        items.append({
            "priority": "P2" if p3_sign.get("pct_of_long_signs", 0.0) < 5.0 else "P1",
            "source_probe": "Probe_3_Gate_EN_PL",
            "target_module": "tools/audit_e1_gate.py + style_matrix.py",
            "rule_class": "LITMUS_SIGN_OVER_TRUNCATION",
            "metric_summary": (
                f"hits={p3_sign['hits_count']}/{p3_sign.get('total_long_sign_pairs_checked', 0)} "
                f"({p3_sign.get('pct_of_long_signs', 0.0)}%), series={p3_sign['affected_series_count']}"
            ),
            "full_domain_rule_recommendation": (
                "Zweryfikowac prog 0.30 oraz odseparowac strukturalnie wielowierszowe napisy dekoracyjne/klatkowe "
                "i napisy produkcyjne przed emisja SIGN_OVER_TRUNCATION."
            ),
        })

    p3_multi = probe3.get("LITMUS_UNHANDLED_MULTI_ACTOR_PATTERNS") or {}
    if int(p3_multi.get("unhandled_occurrences", 0)) > 0:
        items.append({
            "priority": "P1",
            "source_probe": "Probe_3_Gate_EN_PL",
            "target_module": "series_memory.py:_is_multi_speaker_delimited_tag + extract_clean_speaker_name",
            "rule_class": "LITMUS_UNHANDLED_MULTI_ACTOR_PATTERNS",
            "metric_summary": (
                f"unhandled_tags={p3_multi['unhandled_unique_count']}, "
                f"occurrences={p3_multi['unhandled_occurrences']}"
            ),
            "full_domain_rule_recommendation": (
                "Rozszerzyc reguly wykrywania zlaczen wieloosobowych o wzorce slash_with_mode (dowolne >=2 segmenty "
                "niebedace trybami niezaleznie od obecnosci znacznika trybu), laczniki slowne (and/i/x/vs) oraz nawiasy wieloosobowe."
            ),
        })

    p3_leak = probe3.get("LITMUS_EN_LEAK") or {}
    if int(p3_leak.get("hits_count", 0)) > 0:
        items.append({
            "priority": "P1",
            "source_probe": "Probe_3_Gate_EN_PL",
            "target_module": "tools/audit_e1_gate.py:_is_en_leak_candidate",
            "rule_class": "LITMUS_EN_LEAK",
            "metric_summary": f"hits={p3_leak['hits_count']} ({p3_leak['rate_per_100k']}/100k), series={p3_leak['affected_series_count']}",
            "full_domain_rule_recommendation": (
                "Skalibrowac regule detekcji nieprzetlumaczonych zdan EN pod katem fraz imiennych i konwencji cytowanych bez list wyjatkow."
            ),
        })

    p3_nn = probe3.get("LITMUS_CORRUPTED_DOUBLE_BACKSLASH_N") or {}
    if int(p3_nn.get("hits_count", 0)) > 0:
        items.append({
            "priority": "P1",
            "source_probe": "Probe_3_Gate_EN_PL",
            "target_module": "tools/audit_e1_gate.py:_has_corrupted_double_backslash_n + avt_formatter.py",
            "rule_class": "LITMUS_CORRUPTED_DOUBLE_BACKSLASH_N",
            "metric_summary": f"hits={p3_nn['hits_count']} ({p3_nn['rate_per_100k']}/100k), series={p3_nn['affected_series_count']}",
            "full_domain_rule_recommendation": (
                "Wzmocnic reguly rozrozniania \\NN przed legalna nazwa wlasna od artefaktow zlaczenia po \\N."
            ),
        })

    prio_rank = {"P0": 0, "P1": 1, "P2": 2}
    items.sort(key=lambda it: (prio_rank.get(it["priority"], 9), it["source_probe"], it["rule_class"]))
    return items


def _md_esc(val: Any) -> str:
    return str(val).replace("|", "\\|").replace("\r", " ").replace("\n", " ")


def render_litmus_markdown_report(findings: Dict[str, Any]) -> str:
    """Renders Polish Markdown report (Probe 4: raport_papierek_lakmusowy_e.md)."""
    smry = findings["summary"]
    p1 = findings["probe_1_mutators"]
    p2 = findings["probe_2_declension"]
    p3 = findings["probe_3_gate_en_pl"]
    prio_items = findings["phase_b2_prioritization"]

    lines: List[str] = [
        "# Raport Papierka Lakmusowego E:\\ (Faza A2 / P20)",
        "",
        f"- **Data generacji (UTC):** `{findings['generated_at_utc']}`",
        f"- **Indeks:** `{findings['config']['index_path']}`",
        f"- **Odcinki PL:** `{smry['episodes_pl']}` (z `{smry['unique_series_pl']}` serii)",
        f"- **Pary EN–PL:** `{smry['episodes_en_pl_pairs']}` (dopasowane pary dialogowe `IoU >= {findings['config']['pair_min_iou']:.2f}`: `{smry['aligned_dialogue_pairs_iou70']}`, pary znakowe `len(EN) >= 60`: `{smry['aligned_long_sign_pairs_iou70']}`)",
        f"- **Linie dialogowe PL:** `{smry['dialogue_lines_pl']}` (pominięte znaki/piosenki/wektory: `{smry['skipped_non_dialogue_or_vector_pl']}`, błędy odczytu: `{smry['parse_failures']}`)",
        f"- **Unikalne imiona aktorów (`freq >= {findings['config']['min_actor_freq']}`):** `{smry['unique_actor_names_declined']}`",
        f"- **Czas wykonania:** `{smry['elapsed_seconds']} s` (koszt API: `0,00 PLN`)",
        "",
        "## 1. Sonda 1 — 10 Mutatorów Polszczyzny (`series_memory.py`, w pełnej izolacji)",
        "",
        "| # | Mutator | Mutacje | Rate / 100k | Serie | Błędy idempotencji | Top-5 par `before -> after` |",
        "|---:|---|---:|---:|---:|---:|---|",
    ]

    for m in p1["mutators"]:
        top5 = ", ".join(
            f"`{_md_esc(d['before'])} -> {_md_esc(d['after'])}` ({d['count']})"
            for d in m["top_diff_patterns"][:5]
        ) or "—"
        lines.append(
            f"| {m['order']} | `{m['id']}` | {m['mutated_lines_count']} | {m['mutation_rate_per_100k']:.2f} | "
            f"{m['affected_series_count']} | **{m['idempotence_failures']}** | {top5} |"
        )

    lines.extend([
        "",
        "## 2. Sonda 2 — Patologie Deklinatora Imion (`generate_polish_name_declension` MALE & FEMALE)",
        "",
        f"- **Przebadane unikalne nazwy (`freq >= {p2['min_actor_freq']}`):** `{p2['unique_names_count']}` (`{p2['evaluated_name_gender_pairs']}` par `(imię, płeć)`)",
        "",
        "| Klasa patologii | Liczba par `(imię, płeć)` | Unikalne imiona | Wystąpienia w korpusie | Top-10 przykładów `name -> {M..W}` |",
        "|---|---:|---:|---:|---|",
    ])

    for code, data in p2["pathologies"].items():
        ex_str = "; ".join(
            f"`{_md_esc(ex['name'])} [{ex['gender']}]` (`M:{_md_esc(ex['cases']['M'])} / D:{_md_esc(ex['cases']['D'])} / N:{_md_esc(ex['cases']['N'])} / Ms:{_md_esc(ex['cases']['Ms'])}`, freq={ex['freq']})"
            for ex in data["examples"][:10]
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

    num_drop = p3["LITMUS_DIALOGUE_NUMBER_DROPPED"]
    sign_tr = p3["LITMUS_SIGN_OVER_TRUNCATION"]
    en_leak = p3["LITMUS_EN_LEAK"]
    nn_stray = p3["LITMUS_CORRUPTED_DOUBLE_BACKSLASH_N"]
    multi_act = p3["LITMUS_UNHANDLED_MULTI_ACTOR_PATTERNS"]

    lines.extend([
        "",
        "## 3. Sonda 3 — Stress-test Bramki EN–PL (`IoU >= " + f"{findings['config']['pair_min_iou']:.2f}`)",
        "",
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
        "| Priorytet | Sonda | Moduł docelowy | Klasa / Reguła | Metryka | Rekomendowana reguła pełnodziedzinowa |",
        "|---|---|---|---|---|---|",
    ])
    if prio_items:
        for item in prio_items:
            lines.append(
                f"| **{item['priority']}** | `{item['source_probe']}` | `{_md_esc(item['target_module'])}` | "
                f"`{_md_esc(item['rule_class'])}` | {_md_esc(item['metric_summary'])} | "
                f"{_md_esc(item['full_domain_rule_recommendation'])} |"
            )
    else:
        lines.append("| — | — | — | — | Brak anomalii | Brak działań B2 |")

    lines.append("")
    return "\n".join(lines)


def run_litmus_audit(
    index_path: Path,
    out_dir: Path,
    extracted_dir: Optional[Path] = None,
    limit_episodes: int = 0,
    min_actor_freq: int = 3,
    min_iou: float = 0.70,
    max_examples_per_probe: int = 20,
) -> Dict[str, Any]:
    """
    Runs the complete Phase A2 litmus audit (Probes 1-4) and writes
    `litmus_findings.json` + `raport_papierek_lakmusowy_e.md` to `out_dir`.
    """
    t0 = time.monotonic()
    index_resolved = Path(index_path).resolve()
    out_resolved = Path(out_dir).resolve()
    out_resolved.mkdir(parents=True, exist_ok=True)
    eff_extracted_dir = (
        Path(extracted_dir).resolve()
        if extracted_dir is not None
        else (out_resolved / "extracted" if (out_resolved / "extracted").exists() else index_resolved.parent / "extracted")
    )
    extracted_map = _load_extracted_map(eff_extracted_dir) if eff_extracted_dir.exists() else {}

    mutator_trackers = [
        MutatorProbeTracker(order, m_id, fn, orig_fn, prefilter, max_examples=25)
        for order, m_id, fn, orig_fn, prefilter in _get_mutator_specs()
    ]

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

                for idx, ev in enumerate(subs_pl.events):
                    if ev.is_comment:
                        continue
                    raw_text = ev.text or ""
                    if is_ass_vector_drawing(raw_text):
                        skipped_events_pl += 1
                        continue
                    if report_pl.is_screen_sign(idx):
                        pl_sign_events.append(ev)
                        skipped_events_pl += 1
                        continue
                    if not report_pl.is_dialogue(idx):
                        skipped_events_pl += 1
                        continue

                    pl_dialogue_events.append(ev)
                    dialogue_lines_pl += 1

                    # Probe 1: Run all 10 mutators independently on raw dialogue line
                    for tracker in mutator_trackers:
                        tracker.check_line(raw_text, series_folder, episode_id)

                    # Probe 2 & multi-actor raw stats from Name column
                    raw_actor = str(ev.name or "").strip()
                    if raw_actor:
                        raw_actor_counts[raw_actor] += 1
                        raw_actor_series[raw_actor].add(series_folder)
                        norm_actor = normalize_actor_name_for_declension(raw_actor)
                        if norm_actor:
                            decl_actor_freq[norm_actor] += 1

                # Probe 3: Parallel EN-PL checks when EN track is available
                if en_path is not None and en_path.exists():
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
                            aligned_dialogue_pairs_total += 1

                            pl_raw_t = pev.text or ""
                            pl_no_tags = _ASS_TAG_RE.sub("", pl_raw_t)
                            pl_pure = e1_gate._pure_onscreen_text(_HTML_TAG_RE.sub("", pl_raw_t))
                            en_pure = e1_gate._pure_onscreen_text(_HTML_TAG_RE.sub("", eev.text or ""))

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

                        if long_en_sign_events and pl_sign_events:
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

    # Finalize Probe 1
    mutators_list = [tr.to_dict(dialogue_lines_pl) for tr in mutator_trackers]
    probe1_payload = {
        "total_mutated_events_across_mutators": int(sum(m["mutated_lines_count"] for m in mutators_list)),
        "mutators": mutators_list,
    }

    # Finalize Probe 2
    probe2_payload = evaluate_declension_domain(
        decl_actor_freq,
        min_actor_freq=min_actor_freq,
        top_k=max_examples_per_probe,
    )

    # Finalize multi-actor pattern taxonomy in Probe 3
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

    def _rate_100k(cnt: int, denom: int) -> float:
        return round(100000.0 * cnt / denom, 2) if denom > 0 else 0.0

    probe3_payload = {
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

    phase_b2_prio = build_phase_b2_prioritization(probe1_payload, probe2_payload, probe3_payload)
    elapsed_s = round(time.monotonic() - t0, 2)

    findings: Dict[str, Any] = {
        "schema_version": "1.0",
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "config": {
            "index_path": str(index_resolved),
            "extracted_dir": str(eff_extracted_dir),
            "out_dir": str(out_resolved),
            "limit_episodes": int(limit_episodes),
            "min_actor_freq": int(min_actor_freq),
            "pair_min_iou": float(min_iou),
        },
        "summary": {
            "episodes_pl": int(episodes_pl),
            "unique_series_pl": len(audited_series_pl),
            "episodes_en_pl_pairs": int(episodes_en_pl_pairs),
            "parse_failures": int(parse_failures),
            "dialogue_lines_pl": int(dialogue_lines_pl),
            "skipped_non_dialogue_or_vector_pl": int(skipped_events_pl),
            "aligned_dialogue_pairs_iou70": int(aligned_dialogue_pairs_total),
            "aligned_long_sign_pairs_iou70": int(aligned_long_sign_pairs_total),
            "unique_actor_names_declined": int(probe2_payload["unique_names_count"]),
            "raw_actor_tags_seen": len(raw_actor_counts),
            "elapsed_seconds": elapsed_s,
        },
        "probe_1_mutators": probe1_payload,
        "probe_2_declension": probe2_payload,
        "probe_3_gate_en_pl": probe3_payload,
        "phase_b2_prioritization": phase_b2_prio,
    }

    json_path = out_resolved / "litmus_findings.json"
    md_path = out_resolved / "raport_papierek_lakmusowy_e.md"
    json_path.write_text(json.dumps(findings, ensure_ascii=False, indent=2), encoding="utf-8")
    md_path.write_text(render_litmus_markdown_report(findings), encoding="utf-8")
    return findings


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Offline Phase A2 (P20) litmus audit across 1.98M PL lines, actors, and EN-PL pairs (0.00 PLN)."
    )
    parser.add_argument("--index", required=True, help="Path to corpus_index.jsonl")
    parser.add_argument("--extracted-dir", default=None, help="Path to extracted/ directory with extract_state.jsonl")
    parser.add_argument("--out-dir", default=r"E:\corpus_analysis", help="Output directory for JSON and Markdown reports")
    parser.add_argument("--limit-episodes", type=int, default=0, help="Max PL episodes to audit (0 = all)")
    parser.add_argument("--min-actor-freq", type=int, default=3, help="Min corpus frequency for Probe 2 actors (default: 3)")
    parser.add_argument("--pair-min-iou", type=float, default=0.70, help="Minimum temporal IoU for Probe 3 pairs (default: 0.70)")
    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = build_arg_parser()
    args = parser.parse_args(argv)
    findings = run_litmus_audit(
        index_path=Path(args.index),
        out_dir=Path(args.out_dir),
        extracted_dir=Path(args.extracted_dir) if args.extracted_dir else None,
        limit_episodes=args.limit_episodes,
        min_actor_freq=args.min_actor_freq,
        min_iou=args.pair_min_iou,
    )
    smry = findings["summary"]
    print(
        f"[A2 LITMUS COMPLETE] episodes_pl={smry['episodes_pl']} | pairs_en_pl={smry['episodes_en_pl_pairs']} | "
        f"lines_pl={smry['dialogue_lines_pl']} | actors={smry['unique_actor_names_declined']} | "
        f"mutations={findings['probe_1_mutators']['total_mutated_events_across_mutators']} | "
        f"elapsed={smry['elapsed_seconds']}s"
    )
    print(f"  findings: {findings['config']['out_dir']}\\litmus_findings.json")
    print(f"  report:   {findings['config']['out_dir']}\\raport_papierek_lakmusowy_e.md")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

"""Offline deterministic E1 diagnostic gate for AVT episodes (0.00 PLN, Z1-pure)."""

from __future__ import annotations

import argparse
import bisect
from collections import Counter, defaultdict
import json
import re
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple, Union

import pysubs2

_REPO_ROOT = Path(__file__).resolve().parent.parent
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))
from avt_formatter import is_ass_vector_drawing
from avt_linter import has_2nd_person_plural_verb
from series_memory import (
    _AGE_VARIANT_PREFIXES,
    _KINSHIP_RELATION_HEADS,
    POLISH_NON_VERB_CIE_SSOT,
    POLISH_NON_VERB_LEM_SSOT,
    is_prepositional_non_verb_cie,
    is_prepositional_non_verb_lem,
)
from translator import (
    _COPULA_1P_PRED_F2_RE,
    _COPULA_2P_PRED_F2_RE,
    _FEM_2P_VOCATIVE_EPITHETS_F2,
    _FEM_PRED_INST_F2,
    _MASC_2P_VOCATIVE_EPITHETS_F2,
    _MASC_PRED_INST_F2,
    _NON_VOCATIVE_STARTERS,
    _PL_2P_PLURAL_CIE_NOUN_EXCLUSIONS,
    _PL_2P_PLURAL_IMP_CIE_DRIFT_RE,
    _PL_2P_PLURAL_PAST_DRIFT_RE,
    _PL_2P_PLURAL_PRON_DRIFT_RE,
    _PL_2P_SG_GEN_IMP_NOUN_EXCLUSIONS,
    _PL_2P_SG_GEN_IMP_RE,
    _PL_2P_SG_IMP_DRIFT_RE,
    _PL_2P_SG_PRES_SZ_EXCLUSIONS,
    _PL_2P_SG_PRES_SZ_RE,
    _PL_2P_SG_PRON_DRIFT_RE,
    _PL_2P_SG_VERB_DRIFT_RE,
    _PL_IMPERSONAL_ONLY_RE,
    _SCENE_DIAG_GROUP_CUE_RE,
    _detect_intra_clause_tv_hybrid,
    _detect_intra_turn_2p_number_drift,
    _detect_verified_1p_gender_mismatch_f2,
    _detect_verified_2p_gender_mismatch_f2,
    _detect_virile_noun_nonvirile_verb,
    _has_en_2p_or_imperative,
    _has_singular_name_vocative,
    _match_2p_vocative_epithet_f2,
    _match_copula_predicate_noun_f2,
    is_generic_actor_or_category,
    is_generic_impersonal_you,
)
from verifier import _is_whole_line_italic
from whisper_disambiguator import WhisperDisambiguator

if sys.stdout and hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
if sys.stderr and hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8")


_ASS_BLOCK_RE = re.compile(r"\{[^}]*\}")
_HTML_ITALIC_RE = re.compile(r"</?i>", re.IGNORECASE)
_QUOTE_MASK_RE = re.compile(r"„[^”]*”|\"[^\"]*\"")
_HZ_RE = re.compile(r"(\d+(?:\.\d+)?)\s*Hz", re.IGNORECASE)
_CLUTTER_WORDS = frozenset(
    {
        "och",
        "uch",
        "uh",
        "ah",
        "ugh",
        "gah",
        "hmph",
        "hmpf",
        "tsk",
        "fu",
        "pff",
        "uff",
        "uf",
        "ech",
        "guh",
        "ku",
        "eh",
        "oh",
    }
)


def _is_isolated_paralinguistic_clutter(orig_en: str, translated_pl: str, is_sign: bool = False) -> bool:
    """Matches translator.is_isolated_paralinguistic_clutter for Z1-pure dropped-line detection."""
    if is_sign:
        return False
    pl_clean = re.sub(r"[\s\"'«»„”!?.…]+", "", _ASS_BLOCK_RE.sub("", translated_pl or "")).lower()
    en_clean = re.sub(r"[\s\"'«»„”!?.…]+", "", _ASS_BLOCK_RE.sub("", orig_en or "")).lower()
    if pl_clean in _CLUTTER_WORDS and (not en_clean or en_clean in _CLUTTER_WORDS or len(en_clean) <= 4):
        return True
    return False

_PRESENT_LAM_EXCEPTIONS = frozenset(
    {
        "wołam",
        "zawołam",
        "odwołam",
        "powołam",
        "wywołam",
        "przywołam",
        "przewołam",
        "nawołam",
        "uwołam",
        "rozwołam",
        "zdołam",
        "podołam",
        "tułam",
        "przytułam",
        "wytułam",
        "działam",
        "zadziałam",
        "podziałam",
        "oddziałam",
        "współdziałam",
        "nadziałam",
        "przedziałam",
        "pałam",
        "zapałam",
    }
)
# Standard B2-10 (Z1-pure): Full morphosyntactic rule for gender-neutral 1sg present/future/imperative
# verbs & nouns ending in -łam (covers prefixed -wołam/-działam/-pałam/-kłam/-dołam/-tułam and nouns)
# while strictly protecting real past feminine verbs (widziałam/wiedziałam/siedziałam/spałam/zmokłam/...).
_NON_PAST_LAM_NOUNS = frozenset({
    "chłam", "szlam", "błam", "odłam", "wyłom", "przełam", "ułam", "rozłam",
})
_NON_PAST_LAM_PREFIXED_RE = re.compile(
    r"^(?:"
    r"[a-ząćęłńóśźż]*wołam|"
    r"(?:za|po|od|współ|na|prze|wy|przeciw|z)?działam|"
    r"(?:za|roz)?pałam|"
    r"(?:o|s|na|za|prze)?kłam|"
    r"(?:z|po|wy|u)?dołam|"
    r"(?:przy|wy|po|za|u|roz)?tułam"
    r")$",
    re.IGNORECASE,
)
_PAST_FEM_DZIALAM_GUARD_RE = re.compile(
    r"(?:widziałam|wiedziałam|siedziałam|^(?:przy)?odziałam)$",
    re.IGNORECASE,
)
_PREP_BEFORE_LAM_NOUN_RE = re.compile(
    r"(?:^|(?<!\w))(?:w|we|na|przez|bez|beze|do|od|ode|z|ze|o|za|pod|pode|nad|nade|przed|przede)\s+$",
    re.IGNORECASE,
)


def _is_non_past_or_noun_lam(word_low: str, text: str = "", match_start: int = -1) -> bool:
    """Returns True if a -łam token is a gender-neutral present/future/imperative verb or noun."""
    w = (word_low or "").strip().lower()
    if not w:
        return False
    if w in _PRESENT_LAM_EXCEPTIONS or w in _NON_PAST_LAM_NOUNS:
        return True
    if _NON_PAST_LAM_PREFIXED_RE.match(w) and not _PAST_FEM_DZIALAM_GUARD_RE.search(w):
        return True
    if text and match_start > 0:
        prefix = text[:match_start].replace(r"\N", " ").replace(r"\n", " ").replace(r"\h", " ")
        if _PREP_BEFORE_LAM_NOUN_RE.search(prefix):
            return True
    return False

_FEM_1P_RE = re.compile(
    r"\b([a-ząćęłńóśźż]{2,}(?:łam|łabym|łyśmy))\b",
    re.IGNORECASE,
)
_MASC_1P_RE = re.compile(
    r"\b([a-ząćęłńóśźż]{2,}(?:łem|łbym))\b",
    re.IGNORECASE,
)

# Detector #1 (OBS-34 + B2-10): Title / honorific / oblique adjective directly preceding capitalized title nominative,
# allowing valid Polish honorific + profession/office pairs ('Pani Doktor', 'Pani Profesor', 'Pani Dyrektor',
# 'Pani Prezydent', 'Pani Minister', 'Pani Mecenas') while still catching real duplicates ('Pan Pan', 'Pani Pani',
# 'Panie Panie', 'Doktor Doktor', 'Małżonka Małżonka', etc.).
_DOUBLE_TITLE_FIRST = (
    r"(?:Małżonk[aąięe]|pani|lady|lord(?:a|owi|em|zie)?|młod[aą]|starsz[aą]|"
    r"księżniczk[aąię]|królow[aąej]|generał[aem]?|cesarzow[aąej]|nałożnic[aąęyi])"
)
_DOUBLE_TITLE_SECOND = (
    r"(?:Małżonka|Księżniczka|Król|Królowa|Cesarz|Cesarzowa|Generał|Lord|"
    r"Mistrz|Mistrzyni|Kapłanka|Bogini|Bóg|Sierżant|Profesor|Doktor)"
)
_DOUBLE_OR_BROKEN_TITLE_RE = re.compile(
    rf"(?!(?i:pan[iaę]?\s+(?:doktor|profesor|dyrektor|prezydent|minister|mecenas)\b))"
    rf"(?:(?i:{_DOUBLE_TITLE_FIRST})\s+{_DOUBLE_TITLE_SECOND}\b|"
    rf"\b(?i:(pan|pani|panie|doktor|profesor|lord|lady|król|królowa|cesarz|generał))\s+(?i:\1)\b)"
)

_BAD_ELLIPSIS_RE = re.compile(r"(?<!\.)\.\.(?!\.)|\.\.\.\.+")
# B2-10: Lowercase single-letter conjunctions/prepositions before \N are always orphan breaks;
# uppercase single letters (W/Z/I/A/O/U) only count as orphan breaks at sentence/clause start or in ALL-CAPS,
# never after a lowercase noun ('drużynie A\N', 'klasy A\N', 'planu A\N', 'oceną A\N', 'krwi O\N').
_ORPHAN_BREAK_RE = re.compile(
    r"(?:^|\s)[wziaou]\s*\\N|"
    r"(?:^|(?:[.?!…—–\-\"„(\[:;]|\\N|[A-ZĄĆĘŁŃÓŚŹŻ]{2,})\s+)[WZIAOU]\s*\\N"
)
_NONHUMAN_1P2P_RE = re.compile(
    r"\b[a-ząćęłńóśźż]{2,}(?:łem|łam|łeś|łaś|łbym|łabym|łyśmy|liśmy)\b",
    re.IGNORECASE,
)
_POLISH_SENTENCE_END_ABBREV_RE = re.compile(
    r"\b(?:np|prof|dr|mgr|inż|itd|itp|tj|tzn|ok|tys|mln|mld|godz|min|sek|ul|al|pl|św|cdn|ws|ds|nr)\.$",
    re.IGNORECASE,
)
_GENERIC_CONTINUITY_ACTORS = frozenset({"", "unknown", "/", "postać", "postac", "narrator", "none", "text", "trio", "sign"})
_GENERIC_TELEMETRY_SPEAKERS = frozenset({"", "unknown", "sign", "narrator", "none", "text", "trio", "grupa", "postac", "postać"})

_ADDRESSEE_GENDER_RE = re.compile(r"Adresat:\s*([^|\]]+?)\((FEMININE|MASCULINE)\)")
_COLLECTIVE_ADDRESSEE_WORD_RE = re.compile(r"\b(?:grupa|dwie|dwaj|para|wszyscy)\b", re.IGNORECASE)
_MASC_2P_VERB_RE = re.compile(r"\b[a-ząćęłńóśźż]+(?:łeś|łbyś)\b", re.IGNORECASE)
_FEM_2P_VERB_RE = re.compile(r"\b[a-ząćęłńóśźż]+(?:łaś|łabyś)\b", re.IGNORECASE)
_SUBJUNCTIVE_2P_MASC_RE = re.compile(
    r"\b(?:gdybyś|żebyś|abyś|obyś|jakbyś)\s+"
    r"(?:(?:nie|się|go|ją|je|mu|jej|mi|ci|nam|wam|ich|tu|tam|tak|już|wcale|kiedyś|jeszcze)\s+){0,2}"
    r"([a-ząćęłńóśźż]{3,}(?:ił|ył|ał|ął|ół|edł|adł|iósł|ózł))\b",
    re.IGNORECASE,
)
_SUBJUNCTIVE_2P_FEM_RE = re.compile(
    r"\b(?:gdybyś|żebyś|abyś|obyś|jakbyś)\s+"
    r"(?:(?:nie|się|go|ją|je|mu|jej|mi|ci|nam|wam|ich|tu|tam|tak|już|wcale|kiedyś|jeszcze)\s+){0,2}"
    r"([a-ząćęłńóśźż]{3,}(?:iła|yła|ała|ęła|óła|edła|adła|iosła|ozła))\b",
    re.IGNORECASE,
)
_FORMAL_PAN_PANI_REL_RE = re.compile(
    r"\b(?:pan/pani|pan|pani|państwo|panu|pana|panią|panienko|"
    r"proszę\s+pana|proszę\s+pani|panie\s+(?!mój\b)[a-ząćęłńóśźż]{2,})\b",
    re.IGNORECASE,
)
_INFORMAL_TY_REL_RE = re.compile(
    r"(?:zwrot:\s*['\"]?(?:na\s+|per\s+)?ty\b|\b(?:na\s+ty|per\s+ty|po\s+imieniu)\b|"
    r"\bty\s*(?:\(|/)|/\s*ty\b|\((?:\s*na\s+)?ty\s*\)|['\"]ty\s*/|\bty\s*\(bezpośrednio\))",
    re.IGNORECASE,
)
_IRONY_JOKE_REL_RE = re.compile(
    r"\b(?:ironiczni\w*|sarkastyczni\w*|żartobliwi\w*|kpiąc\w*|przekorni\w*)\b",
    re.IGNORECASE,
)
_FORMAL_TITLE_SOLO_TOKENS = frozenset(
    {
        "pan", "pani", "panie", "panno", "państwo", "panu", "pana", "panią",
        "lord", "lordzie", "lady", "sir", "mistrz", "mistrzu", "doktor", "doktorze",
        "profesor", "profesorze", "kapitan", "kapitanie", "generał", "generale",
        "dyrektor", "dyrektorze", "prezes", "prezesie", "szef", "szefie",
        "senpai", "sensei", "sama", "król", "królu", "królowo", "książę", "księżniczko",
        "wasza", "wasz", "ekscelencjo", "wysokości", "mój", "moja", "proszę",
        "kierowniku", "komisarzu", "inspektorze", "komendancie", "dowódco",
        "pułkowniku", "majorze", "poruczniku", "sierżancie", "nauczycielu",
        "trenerze", "mecenasie", "ministrze", "prezydencie", "ojcze", "matko",
        "bracie", "siostro", "wujku", "ciociu", "dziadku", "babciu",
    }
)


def _is_informal_bare_name_before_slash(rel_quote: str) -> bool:
    """
    Standard 15.5b: Returns True when `rel_quote` contains `/` and the variant before `/`
    is an informal bare personal name (no formal title / honorific).
    """
    if not rel_quote or "/" not in rel_quote:
        return False
    first_alt = rel_quote.split("/", 1)[0]
    first_alt = re.sub(r"\([^)]*\)", "", first_alt).strip(" '\"„”«»()[]{}-–—")
    if not first_alt:
        return False
    if _FORMAL_PAN_PANI_REL_RE.search(first_alt):
        return False
    toks = re.findall(r"[A-Za-zĄĆĘŁŃÓŚŹŻąćęłńóśźż\-]+", first_alt)
    if not toks or len(toks) > 2:
        return False
    if any(t.lower() in _FORMAL_TITLE_SOLO_TOKENS for t in toks):
        return False
    return all(t[0].isupper() and len(t) >= 2 for t in toks)


_COURTLY_A3_HINT_RE = re.compile(
    r"^(?:dworski\b|pan/pani\s*\(\s*(?:(?:panie|mój\s+panie|panie\s+mój|wasz[aąe]\s+[^)/]*)"
    r"(?:\s*/\s*(?:panie|mój\s+panie|panie\s+mój|wasz[aąe]\s+[^)/]*))*)\s*\))$",
    re.IGNORECASE,
)
_MID_SENTENCE_DOUBLE_N_RE = re.compile(
    r"(?<=[A-Za-zĄĆĘŁŃÓŚŹŻąćęłńóśźż,])\\NN([a-ząćęłńóśźż]+)"
)
_CORRUPTED_N_VOWEL_PREFIX_RE = re.compile(
    r"(?<!\\)\b(N([aeiouyóąę][a-ząćęłńóśźż]{2,}))\b"
)
_CORRUPTED_N_MIDSENTENCE_FALLBACK_RE = re.compile(
    r"(?<=[a-ząćęłńóśźż,]\s)(N([aeiouyóąę][a-ząćęłńóśźż]{3,}))\b"
)
# Standard 14.x-0i (B4) + B2-10: Z1-pure Path-2 filters for legitimate Polish N-words and vowel-initial Polish stems
_PL_VALID_CAP_N_WORD_RE = re.compile(
    r"^N(?:"
    r"[ao]\b|"
    r"ie|aj|ad|a[bcdfghjklłmnprsśtwzźż]|auk|auc|"
    r"ow(?:[yaeiąo]\b|ej\b|ego\b|emu\b|ym\b|ymi\b|ych\b|oś|ocz|in|ic|el|or|ot|sz|o[bcdfghjklłmnprsśtwzźż])|"
    r"oc(?:$|y\b|ą\b|e\b|ach\b|ami\b|om\b|n|leg|ow)|"
    r"umer|iszcz|isk|iby|ios|ies|iż\b|"
    r"asz|ikt|ic|igd|awet|atomiast|iestety|atural|auczyc|ajwyż|ajlep|ajpierw|ieśmiertel"
    r")"
)
_PROPER_NAME_INTRO_RE = re.compile(
    r"\b(?:pan|pani|panie|pana|panu|panią|lord|lorda|lordzie|lady|książę|księcia|"
    r"król|króla|mistrz|mistrza|kapitan|kapitana|doktor|doktora|profesor|profesora|"
    r"generał|generała|sierżant|sierżanta|klan|klanu|ród|rodu|wyspa|wyspy|"
    r"miasto|miasta|wioska|wioski|szkoła|szkoły|królestwo|królestwa|imperium)\s+$",
    re.IGNORECASE,
)
_PL_VOWEL_COMMON_STEM_RE = re.compile(
    r"^(?:"
    r"obchodz|obec|obiec|obok|obraz|obron|obudz|obywat|obowiąz|obaw|"
    r"odwroc|odwróc|odpow|odsz|oddal|odda|odkry|odkąd|odmów|odmow|odnos|odniós|odnios|odpocz|odpus|odraz|odrzuc|odzysk|odby|"
    r"oglad|ogląd|ogrom|ogn[iu]|ogień|ogien|ogrod|ogród|ogłos|oglos|"
    r"okaz|okoł|okol|okrop|okres|okrut|okrad|okry|"
    r"opow|oprócz|oprocz|opus|opiek|opier|opar|opóźn|opozn|"
    r"ostat|osob|osób|ostrz|oszuk|oskarż|oskarz|osłon|oslon|osiąg|osiag|oszal|"
    r"otworz|otwórz|otwart|otocz|otóż|otoz|otrzy|"
    r"oznacz|oznajm|ozdob|"
    r"oczyw|oczek|ochron|ocen|oczach|oczami|oczu|oczom|"
    r"oficjal|ofiar|"
    r"ojc|ojcz|"
    r"olbrzym|"
    r"omów|omow|omal|omij|"
    r"oraz|organiz|"
    r"owszem|owoc|"
    r"ośmiel|oświadcz|oswiadcz|"
    r"uciek|uciecz|uczuc|uczni|uczen|uczeń|uczciw|uczy|"
    r"uda[łjwn]|uderz|udział|udzial|udziel|udowod|"
    r"ufam|ufać|ufac|ufaj|"
    r"ujrz|ujawn|ujm|"
    r"ukry|ukaz|ukończ|ukoncz|ukrad|układ|uklad|"
    r"ulic|ulg|ulub|"
    r"umie|umar|umrz|umysł|umysl|umow|umów|umy[łstćj]|"
    r"unios|uniós|unik|unos|unies|unicest|"
    r"upad|upewn|upart|uprzejm|upłyn|uplyn|upraw|upoko|"
    r"urat|urodz|urok|urząd|urzad|uruchom|urw|"
    r"usłysz|uslysz|uspok|usiad|usiąd|usun|usuń|ustal|ustąp|ustap|ustrze|"
    r"utrac|utrzym|utkn|utworz|utwórz|"
    r"uważ|uwaz|uwierz|uwag|uwoln|uwielb|"
    r"uzna|uzysk|uzbroj|"
    r"używ|uzyw|uży[łjtc]|uśmiech|usmiech|"
    r"idzi|idą|idę|inaczej|inn(?:ych|ego|emu|ym|ymi|ej|a|e|i|y|ą)$|informac|interes|istni|istot|"
    r"absolut|akurat|albo|ależ|alez|"
    r"ekip|ekran|element|emocj|energ|epok|etap"
    r")[a-ząćęłńóśźż]*$"
)
# Standard 14.x-0i (B5): Z1-pure English function/auxiliary signal words & romaji/stutter guards for EN_LEAK
_EN_LEAK_SIGNAL_WORD_RE = re.compile(
    r"\b(?:"
    r"the|is|are|was|were|have|has|had|will|would|should|could|can|cannot|"
    r"don['’]t|doesn['’]t|didn['’]t|won['’]t|can['’]t|"
    r"you|your|you['’]re|they|their|we|our|this|that|these|those|"
    r"with|from|about|what|when|where|why|how|who|which|because|"
    r"going|want|need|know|think|just|here|there|not|but|for|and|"
    r"all|out|back|let|get|make|come|take|give|see|look|say|said|"
    r"tell|told|please|sorry|thank|thanks|really|never|always|"
    r"something|nothing|everything|someone|everyone|still|even|"
    r"before|after|into|over|under|only|much|many|more|most|very|"
    r"been|being|doing|done|must|might|may"
    r")\b",
    re.IGNORECASE,
)
_ROMAJI_PROPER_CONNECTORS = frozenset({
    "no", "ni", "wa", "ga", "wo", "de", "to", "san", "kun", "chan", "sama", "senpai",
})
_STUTTER_PROPER_TOKEN_RE = re.compile(r"^(?:[A-Z]-)+[A-Z][a-z]+(?:-[a-z]+)?$")
# Standard 14.x-0k-2 (Z1-pure): Numeric omission guard (EN >= 10 missing as digit or Polish numeral word in PL)
_EN_NUM_TOKEN_RE = re.compile(r"\d{1,3}(?:,\d{3})+|\d+")
_EN_NUM_PREFIX_EXCLUDE_RE = re.compile(
    r"(?:[:#]\s*|(?:^|[^A-Za-z0-9])(?:No\.|no\.|Nr\.?|nr\.?|ep\.?|Ep\.?|EP|vol\.?|Vol\.?|ch\.?|Ch\.?)\s*|[A-Za-z]-|(?:^|[^A-Za-z])[vV])$"
)
_PL_NUMBER_WORD_RE = re.compile(
    r"\b(?:"
    r"dziesię[ćc]|dziesiąt|"
    r"jedena[śs]c|jedenast|dwana[śs]c|dwunast|trzyna[śs]c|trzynast|"
    r"czterna[śs]c|czternast|piętna[śs]c|piętnast|szesna[śs]c|szesnast|"
    r"siedemna[śs]c|siedemnast|osiemna[śs]c|osiemnast|dziewiętna[śs]c|dziewiętnast|"
    r"dwadzie[śs]c|dwudziest|trzydzie[śs]c|trzydziest|czterdzie[śs]c|czterdziest|"
    r"pięćdziesi|pięćdziesię|sześćdziesi|sześćdziesię|siedemdziesi|siedemdziesię|"
    r"osiemdziesi|osiemdziesię|dziewięćdziesi|dziewięćdziesię|"
    r"st[ou](?:krot|letn)?\b|stoma\b|setk|setek\b|dwust[ua]|dwustoma\b|dwieście|"
    r"trzyst[au]|czteryst[au]|pięćset|pięciuset|sześćset|sześciuset|"
    r"siedemset|siedmiuset|osiemset|ośmiuset|dziewięćset|dziewięciuset|"
    r"tysiąc|tysięc|tysięczn|milion|miliard|"
    r"kilkana[śs]c|kilkanast|kilkunast|kilkadziesi|kilkudziesi|kilkaset|kilkuset|"
    r"paręna[śs]c|parunast|parędziesi|paruset|paręset|"
    r"tuzin|kop[ęa]\b|połow|pół\b|półtor\w*|półset\w*|półmilion\w*|półtysi\w*|ćwierć|setn|milionow|"
    r"stuletn\w*|stutysięczn\w*|(?:dwu|trzy|cztero|pięcio|sześcio|siedmio|ośmio|dziewięcio|dziesięcio)(?:set\w*|tysięczn\w*|letn\w*|krotn\w*)|"
    r"kilku(?:set|tysięczn|letn)\w*|kilkunasto\w*|kilkudziesięcio\w*|paruset\w*|"
    r"dwoje|troje|czworo|pięcioro|sześcioro|siedmioro|ośmioro|dziewięcioro|dziesięcioro|kilkoro|"
    r"dych[aęiy]?\b|dyszk[aęiy]?\b|stów(?:[aęyk]|ek|k[aęiy]?)?\b|kwadrans\w*|dob[aęy]\b|"
    r"cał(?:y|ego|ym)\s+rok\w*|stuleci\w*|tysiącleci\w*|pokole[ńn]\w*|zerow\w*|zer(?:o|a|em|u|ze)\b|koł[ao]\b"
    r")",
    re.IGNORECASE,
)
_BROKEN_ASS_TAG_BOTH_RE = re.compile(
    r"\b([ib][01][a-ząćęłńóśźż]{2,}[ib][01])\b",
    re.IGNORECASE,
)
_BROKEN_ASS_TAG_OPEN_RE = re.compile(
    r"\b([ib]1[a-ząćęłńóśźż]{3,})\b",
    re.IGNORECASE,
)
_BROKEN_ASS_TAG_CLOSE_RE = re.compile(
    r"\b([a-ząćęłńóśźż]{3,}[ib]0)\b",
    re.IGNORECASE,
)
_EXPLICIT_MASC_VOCATIVE_2P_RE = re.compile(
    r"\b(?:braciszku|bracie|chłopcze|synu|synku|tato|tatusiu|ojcze|dziadku|wujku|kuzynie|królu|książę|mistrzu|paniczu)\b",
    re.IGNORECASE,
)
_EXPLICIT_FEM_VOCATIVE_2P_RE = re.compile(
    r"\b(?:siostrzyczko|siostro|dziewczynko|córko|córeczko|mamo|mamusiu|matko|babciu|ciociu|kuzynko|królowo|księżniczko|mistrzyni|panienko)\b",
    re.IGNORECASE,
)
_VOCATIVE_PREP_PREFIX_RE = re.compile(
    r"(?:^|\s|[(\[„\"'—–-])(?:z|ze|o|dla|do|od|przez|u|przed|przede|za|nad|nade|pod|pode|na|w|we|po|bez|obok|koło|przeciw|przeciwko|ku|wobec|mimo|według)\s+$",
    re.IGNORECASE,
)
_VOCATIVE_LIST_AFTER_PREP_RE = re.compile(
    r"(?:^|\s)(?:z|ze|o|dla|do|od|przez|u|przed|przede|za|nad|pod|na|w|po|bez|obok|koło)\s+[A-ZĄĆĘŁŃÓŚŹŻ][A-Za-zĄĆĘŁŃÓŚŹŻąćęłńóśźż\-]+,\s+$",
    re.IGNORECASE,
)
_VOCATIVE_HONORIFIC_LEAD_TOKENS = frozenset(
    {
        "pan", "pani", "panie", "panna", "panno", "lady", "lord", "lordzie",
        "mistrzu", "mistrzyni", "książę", "księżniczko", "królu", "królowo",
        "kapitanie", "doktorze", "profesorze", "generale", "siostro", "bracie",
        "ciociu", "wujku",
    }
)
_VOCATIVE_START_RE = re.compile(
    r"(?:^|[.!?…]\s+|^\s*[-–—]\s*|\\N\s*[-–—]?\s*)"
    r"([A-ZĄĆĘŁŃÓŚŹŻ][a-ząćęłńóśźż]{2,})(?:\s+([A-ZĄĆĘŁŃÓŚŹŻ][a-ząćęłńóśźż]{2,}))?\s*[,!?]"
)
_VOCATIVE_MID_RE = re.compile(
    r",\s*([A-ZĄĆĘŁŃÓŚŹŻ][a-ząćęłńóśźż]{2,})(?:\s+([A-ZĄĆĘŁŃÓŚŹŻ][a-ząćęłńóśźż]{2,}))?\s*[,!?]"
)
_VOCATIVE_END_RE = re.compile(
    r",\s*([A-ZĄĆĘŁŃÓŚŹŻ][a-ząćęłńóśźż]{2,})(?:\s+([A-ZĄĆĘŁŃÓŚŹŻ][a-ząćęłńóśźż]{2,}))?\s*(?:[.!?…]+(?=\s|$)|$)"
)
_COURTLY_WASZA_TITLE_RE = re.compile(
    r"\bwasz(?:a|ą|ej|ego|emu|ym|e)\s+"
    r"(?:(?:cesarsk\w*|królewsk\w*|książęc\w*|imperialn\w*)\s+)?"
    r"(?:wysokoś\w*|moś\w*|ekscelencj\w*|miłoś\w*|łaskawoś\w*|lordowsk\w*)\b",
    re.IGNORECASE,
)
_TECH_SIGN_LAYER_ACTORS = frozenset({
    "name", "text", "sign", "signs", "title", "titles", "eptitle", "caption", "captions",
})
_EXPLICIT_MALE_ACTOR_TITLE_RE = re.compile(
    r"^(?:king|emperor|prince|duke|lord|sir|baron|count|marquis|father|grandfather|uncle|brother)\s+\S",
    re.IGNORECASE,
)
_EXPLICIT_FEMALE_ACTOR_TITLE_RE = re.compile(
    r"^(?:queen|empress|princess|duchess|lady|baroness|countess|mother|grandmother|aunt|sister)\s+\S",
    re.IGNORECASE,
)
_PL_DWORSKI_INFORMAL_TY_RE = re.compile(
    r"\b(?:ty|cię|tobą|tobie|twój|twoj[aąeiu]\w*|"
    r"ci(?!\s+(?:wszyscy|sami|którzy|ludzie|żołnierze|rycerze|mężczyźni|chłopcy|goście|"
    r"uczniowie|dworzanie|dworacy|strażnicy|słudzy|urzędnicy|starsi|młodsi|inni|drudzy|"
    r"dwaj|trzej|czterej|obaj|tamci|moi|twoi|swoi|nasi|wasi|jej|jego|ich|wspaniali|dzielni|"
    r"odważni|źli|dobrzy|młodzi|starzy)\b)|"
    r"[a-ząćęłńóśźż]{2,}(?:łeś|łaś|łbyś|łabyś))\b",
    re.IGNORECASE,
)
_PL_FORMAL_TV_RE = re.compile(
    r"\b(?:pan|pani|pana|panią|panu|panie|pańsk\w*|proszę\s+[a-ząćęłńóśźż]+ć|wasz[aey]\s+(?:wysokość|ekscelencj|mość))\b",
    re.IGNORECASE,
)
_PL_INFORMAL_TV_RE = re.compile(
    r"\b(?:ty|cię|ci|tobą|tobie|twój|twoj[aąeiu]\w*|wiesz|masz|jesteś|powinnaś|powinieneś|"
    r"możesz|chcesz|musisz|zapominaj|zapomnij|pamiętaj|słuchaj|spójrz|zobacz|powiedz|zrób|"
    r"potrafisz|sądzisz|myślisz|wspominaj|przyzwiesz|sprawisz|zaczekaj|rozumiesz|umiesz|"
    r"znasz|mówisz|robisz|widzisz|słyszysz|wierzysz|boisz|prosisz|każesz|pozwolisz|"
    r"spytasz|zniszczysz|uczynisz|pytasz|idziesz|pójdziesz|wrócisz|dajesz|bierzesz|weźmiesz|"
    r"zostawisz|zobaczysz|pomożesz|szukasz|słuchasz|patrzysz|wybierasz|będziesz|kochasz|powiesz|"
    r"zrobisz|dostaniesz|znajdziesz|uważasz|czekasz|czujesz|żyjesz|wybaczysz|pamiętasz|zapomnisz|"
    r"oddasz|dasz|przyjdziesz|odejdziesz|czynisz|"
    r"przestań|wybacz|chodź|zostań|wróć|daj|weź|sprawdź|"
    r"[a-ząćęłńóśźż]{2,}(?:łeś|łaś|łbyś|łabyś|byś))\b",
    re.IGNORECASE,
)
_EN_GENERIC_YOU_TV_RE = re.compile(
    r"\b(?:if\s+you(?:'re|\s+are)?\s+going\s+to|once\s+you\s+get|you\s+naturally\s+get|"
    r"when\s+you(?:'re|\s+are)\s+(?:a|an|in|at)|you\s+never\s+know|you\s+can\s+never\s+tell|"
    r"the\s+more\s+you\b|as\s+long\s+as\s+you\b)\b",
    re.IGNORECASE,
)
_EN_2P_YOU_COVERAGE_RE = re.compile(
    r"\b(?:you|your|yours|yourself|yourselves|you['’](?:re|ve|d|ll))\b",
    re.IGNORECASE,
)
_EN_2P_OR_IMP_TV_RE = re.compile(
    r"\b(?:you|your|yours|yourself|yourselves|you['’](?:re|ve|d|ll)|don['’]t\s+forget|remember|listen|look|wait|stop|please)\b",
    re.IGNORECASE,
)
_POLYLOGUE_SIZE_RE = re.compile(r"\bPOLYLOGUE\s*\(\s*n\s*=\s*(\d+)\s*\)", re.IGNORECASE)
_SEQ_EXPLICIT_FEMALE_ROLE_RE = re.compile(
    r"^(?:matka|mama|siostra|córka|babcia|ciocia|żona|królowa|księżniczka|cesarzowa|małżonka|dama|służąca|służka|pielęgniarka|nauczycielka|mother|sister|daughter|grandmother|aunt|wife|queen|princess|empress|maid|lady)\b",
    re.IGNORECASE,
)
_SEQ_EXPLICIT_MALE_ROLE_RE = re.compile(
    r"^(?:ojciec|tata|brat|syn|dziadek|wujek|mąż|król|książę|cesarz|sługa|strażnik|żołnierz|father|brother|son|grandfather|uncle|husband|king|prince|emperor|guard|soldier)\b",
    re.IGNORECASE,
)
_PL_1P_FEMALE_COMPANION_RE = re.compile(
    r"\b(?:matk[aąęiu]|mam[aąęy]|siostr[aąęy]|córk[aąęi]|babci[aąę]|cioci[aąę]|żon[aąęy]|"
    r"przyjaciółk[aąęi]|koleżank[aąęi]|dziewczyn[aąęy]|kobiet[aąęy]|królow[aąę]|"
    r"księżniczk[aąęi]|cesarzow[aąę]|służąc[aąę]|służk[aąęi]|pielęgniark[aąęi]|nauczycielk[aąęi])\b",
    re.IGNORECASE,
)
# Standard 15.0b-4 (RC-OFF-9): Explicit female group/predicate nouns justifying non-virile 2P plural (-łyście/-łybyście)
_PL_2P_NON_VIRILE_FEMALE_NOUN_RE = re.compile(
    r"\b(?:siostr\w*|dziewczyn\w*|koleżank\w*|przyjaciółk\w*|kobiet\w*|dam\w*|"
    r"pań|panie|księżniczk\w*|małżonk\w*|służk\w*|mężatk\w*|uczennic\w*|czarodziejk\w*)\b",
    re.IGNORECASE,
)
_PL_1P_GENDERED_VERB_RE = re.compile(
    r"\b([a-ząćęłńóśźż]{2,}(?:łem|łam|łbym|łabym|liśmy|łyśmy|libyśmy|łybyśmy))\b",
    re.IGNORECASE,
)


def _detect_2p_sg_gendered_form(
    pl_clean_no_quotes: str,
    protected_terms: Optional[Sequence[str]] = None,
) -> Optional[Tuple[str, str]]:
    """
    Detects a 2nd-person singular gendered Polish form: past/conditional verb, subjunctive,
    copula predicate noun in instrumental, or unambiguous gendered personal 2P vocative/epithet.
    """
    if not pl_clean_no_quotes:
        return None
    m_m = _MASC_2P_VERB_RE.search(pl_clean_no_quotes)
    if m_m:
        return m_m.group(0), "MASCULINE"
    m_f = _FEM_2P_VERB_RE.search(pl_clean_no_quotes)
    if m_f:
        return m_f.group(0), "FEMININE"
    m_sm = _SUBJUNCTIVE_2P_MASC_RE.search(pl_clean_no_quotes)
    if m_sm:
        return m_sm.group(0), "MASCULINE"
    m_sf = _SUBJUNCTIVE_2P_FEM_RE.search(pl_clean_no_quotes)
    if m_sf:
        return m_sf.group(0), "FEMININE"
    m_pm = _match_copula_predicate_noun_f2(
        pl_clean_no_quotes, _COPULA_2P_PRED_F2_RE, _MASC_PRED_INST_F2, protected_terms=protected_terms
    )
    if m_pm:
        return m_pm, "MASCULINE"
    m_pf = _match_copula_predicate_noun_f2(
        pl_clean_no_quotes, _COPULA_2P_PRED_F2_RE, _FEM_PRED_INST_F2, protected_terms=protected_terms
    )
    if m_pf:
        return m_pf, "FEMININE"
    m_vm = _match_2p_vocative_epithet_f2(pl_clean_no_quotes, _MASC_2P_VOCATIVE_EPITHETS_F2)
    if m_vm:
        return m_vm, "MASCULINE"
    m_vf = _match_2p_vocative_epithet_f2(pl_clean_no_quotes, _FEM_2P_VOCATIVE_EPITHETS_F2)
    if m_vf:
        return m_vf, "FEMININE"
    return None


def _has_1p_gendered_verb(pl_clean_no_quotes: str) -> bool:
    """Returns True if line contains an unambiguous 1st-person gendered Polish verb form."""
    if not pl_clean_no_quotes:
        return False
    for m in _PL_1P_GENDERED_VERB_RE.finditer(pl_clean_no_quotes):
        w_low = m.group(1).lower()
        if w_low in POLISH_NON_VERB_LEM_SSOT:
            continue
        if w_low.endswith("łam") and _is_non_past_or_noun_lam(w_low, pl_clean_no_quotes, m.start()):
            continue
        if w_low.endswith("łem") and is_prepositional_non_verb_lem(pl_clean_no_quotes, m.start()):
            continue
        return True
    return False
_PLURAL_2P_DYAD_VERB_RE = re.compile(r"\b(?:jesteście|[a-ząćęłńóśźż]+(?:liście|łyście|libyście|łybyście))\b", re.IGNORECASE)
_PL_2P_PAST_COND_RE = re.compile(r"\b([A-Za-zĄĆĘŁŃÓŚŹŻąćęłńóśźż]{2,}(?:liście|łyście|libyście|łybyście))\b", re.IGNORECASE)
_PL_2P_PRON_RE = re.compile(
    r"\b(wy|was|wam|wami|wasz|wasza|wasze|waszych|waszym|waszymi|waszą|waszemu)\b",
    re.IGNORECASE,
)
_PL_2P_PRES_IMP_RE = re.compile(
    r"\b(jesteście|będziecie|macie|wiecie|chcecie|możecie|musicie|idziecie|robicie|myślicie|widzicie|"
    r"słyszycie|rozumiecie|znacie|martwicie|boicie|cieszycie|pamiętacie|wybaczcie|spójrzcie|słuchajcie|"
    r"patrzcie|chodźcie|czekajcie|przestańcie|mówcie|zostawcie|powiedzcie|zróbcie|dajcie|pomóżcie|"
    r"zadzwońcie|dołączycie|przeniesiecie|pożałujecie|ćwiczycie|kłócicie)\b",
    re.IGNORECASE,
)
_EN_2P_PL_DUAL_EVIDENCE_RE = re.compile(
    r"\b(?:you\s+guys|you\s+all(?!\s+right\b)|you['’](?:d|ll|re|ve)\s+all(?!\s+right\b)|y['’]?all|all\s+of\s+you|"
    r"everyone|everybody|you\s+(?:two|three|four|five|six|seven|eight|nine|ten|\d+)|"
    r"both\s+of\s+you|two\s+of\s+you|the\s+two\s+of\s+you|your\s+futures|your\s+parents|"
    r"ladies|gentlemen|folks|comrades|first[- ]years|second[- ]years|third[- ]years|hey\s+(?:there,?\s+)?all|"
    r"every\s+single\s+one\s+of\s+you)\b|\bguys\s*[,!?]|^(?:guys|team|class)\b",
    re.IGNORECASE,
)
_COLLECTIVE_TARGET_RE = re.compile(
    r"\b(?:grupa|dwie|dwaj|para|futari|wszyscy|players|members|students|guards|soldiers|troops|team|class|"
    r"folks|friends|teammates|seniors|juniors)\b",
    re.IGNORECASE,
)
_SD_TURN_REPR_RE = re.compile(
    r"speaker='([^']*)'.*?events=(\d+)\s+duration=(\d+)ms\s+target='([^']*)'\s+gender='([^']*)'\s+conf=([0-9.]+)\s+number='([^']*)'\s+plural=(True|False)"
)


def _parse_scene_discourse_turn_slots(turns: List[Any]) -> List[Dict[str, Any]]:
    slots: List[Dict[str, Any]] = []
    for item in turns or []:
        if isinstance(item, dict):
            ev_c = max(1, int(item.get("events", 1) or 1))
            parsed = {
                "speaker": str(item.get("speaker") or "").strip(),
                "target": str(item.get("target") or item.get("target_speaker") or "").strip(),
                "gender": str(item.get("gender") or item.get("target_gender") or "").strip().upper(),
                "conf": float(item.get("conf", item.get("target_confidence", 0.0)) or 0.0),
                "number": str(item.get("number") or "SINGULAR").strip().upper(),
                "plural": bool(item.get("plural", False)),
                "line_id": item.get("line_id"),
                "line_ids": item.get("line_ids"),
            }
            if parsed["line_ids"] and isinstance(parsed["line_ids"], list):
                for lid_v in parsed["line_ids"]:
                    slots.append({**parsed, "line_id": lid_v})
            else:
                for _ in range(ev_c):
                    slots.append(parsed)
        elif isinstance(item, str):
            m = _SD_TURN_REPR_RE.search(item)
            if m:
                ev_c = max(1, int(m.group(2)))
                parsed = {
                    "speaker": m.group(1).strip(),
                    "target": m.group(4).strip(),
                    "gender": m.group(5).strip().upper(),
                    "conf": float(m.group(6)),
                    "number": m.group(7).strip().upper(),
                    "plural": (m.group(8) == "True"),
                    "line_id": None,
                    "line_ids": None,
                }
                for _ in range(ev_c):
                    slots.append(parsed)
    return slots


def _has_corrupted_double_backslash_n(
    no_tags: str,
    known_names_lower: Optional[set] = None,
    en_ref: str = "",
    le_entry: Optional[Dict[str, Any]] = None,
    episode_bare_cap_n_words: Optional[set] = None,
) -> bool:
    """Detects corrupted mid-sentence \\NN + lowercase while allowing legitimate \\N before capitalized N-words confirmed by le_entry, Polish N-prefixes, and known/recurring names."""
    if not no_tags or r"\NN" not in no_tags:
        return False
    names_set = known_names_lower or set()
    en_low = str(en_ref or "").lower()
    le_ref_raw = " ".join(
        str((le_entry or {}).get(k) or "") for k in ("linter_pl", "phase2_pl", "phase1_pl")
    )
    le_ref = _ASS_BLOCK_RE.sub("", le_ref_raw).replace(r"\N", " ").replace(r"\n", " ").replace(r"\h", " ")
    has_le_ref = bool(le_ref.strip())
    for m in _MID_SENTENCE_DOUBLE_N_RE.finditer(no_tags):
        tail_word = m.group(1)
        full_n_word = "N" + tail_word
        if has_le_ref:
            has_full = bool(re.search(rf"\b{re.escape(full_n_word)}\b", le_ref, re.IGNORECASE))
            has_tail = bool(re.search(rf"\b{re.escape(tail_word)}\b", le_ref, re.IGNORECASE))
            if has_full and not has_tail:
                continue
            if not has_full and has_tail:
                return True
        cand_word = "n" + tail_word.lower()
        if cand_word in names_set:
            continue
        if en_low:
            if re.search(rf"\b{re.escape(cand_word)}\b", en_low):
                continue
            # B2-10: Match Polish-inflected proper names on N- against English base stem (e.g. Nordena <-> Norden)
            cand_stem = re.sub(r"(?:owi|iem|em|ie|om|ami|ach|ów|[auyięąoe])$", "", cand_word)
            if len(cand_stem) >= 4 and re.search(rf"\b{re.escape(cand_stem)}[a-z']*\b", en_low):
                continue
        if not has_le_ref:
            if _PL_VALID_CAP_N_WORD_RE.match(full_n_word):
                continue
            if episode_bare_cap_n_words and full_n_word in episode_bare_cap_n_words:
                continue
            # Standard 15.2 (DOM-E): Without le_entry evidence, flag mid-sentence \NN only when
            # the tail after 'N' is a genuine Polish vowel-initial common stem (never names or valid N-words).
            if not _PL_VOWEL_COMMON_STEM_RE.match(tail_word.lower()):
                continue
        elif not _PL_VOWEL_COMMON_STEM_RE.match(tail_word.lower()):
            continue
        return True
    return False


def _find_corrupted_n_prefix_token(
    no_tags: str,
    le_entry: Optional[Dict[str, Any]],
    known_names_lower: Optional[set] = None,
    en_ref: str = "",
    episode_cap_n_counts: Optional[Counter] = None,
) -> Optional[str]:
    """
    Standard 13.x-8c + 14.x-0i (B4): Detects corrupted post-EQG N+vowel token prefixes.
    Path 1 compares against le_entry ('linter_pl', 'phase2_pl', 'phase1_pl') for 100% precision.
    Path 2 fallback (when le_ref unavailable) filters productive Polish N-words, recurring episode names,
    proper-name introducers, and requires a real Polish vowel-initial common stem after stripping 'N'.
    """
    if not no_tags or "N" not in no_tags:
        return None
    le_ref_raw = " ".join(
        str((le_entry or {}).get(k) or "") for k in ("linter_pl", "phase2_pl", "phase1_pl")
    )
    le_ref = _ASS_BLOCK_RE.sub("", le_ref_raw).replace(r"\N", " ").replace(r"\n", " ").replace(r"\h", " ")
    if le_ref.strip():
        for m in _CORRUPTED_N_VOWEL_PREFIX_RE.finditer(no_tags):
            full_tok = m.group(1)
            stem = m.group(2)
            if re.search(rf"\b{re.escape(full_tok)}\b", le_ref):
                continue
            if re.search(rf"\b{re.escape(stem)}\b", le_ref):
                return full_tok
        return None

    names_set = known_names_lower or set()
    en_low = str(en_ref or "").lower()
    for m in _CORRUPTED_N_MIDSENTENCE_FALLBACK_RE.finditer(no_tags):
        full_tok = m.group(1)
        stem = m.group(2)
        tok_low = full_tok.lower()
        if tok_low in names_set:
            continue
        if en_low and re.search(rf"\b{re.escape(tok_low)}\b", en_low):
            continue
        if _PL_VALID_CAP_N_WORD_RE.match(full_tok):
            continue
        if episode_cap_n_counts and episode_cap_n_counts.get(full_tok, 0) >= 2:
            continue
        if _PROPER_NAME_INTRO_RE.search(no_tags[: m.start()]):
            continue
        if not _PL_VOWEL_COMMON_STEM_RE.match(stem):
            continue
        return full_tok
    return None


def _normalize_catchphrase_key(raw_phrase: Any) -> str:
    norm_p = re.sub(r"\s+", " ", str(raw_phrase or "").strip().lower())
    return re.sub(r"[.!?…,:;\"'„”]+$", "", norm_p).strip()


def _is_en_leak_candidate(
    pl_pure: str,
    en_pure: str,
    locked_verbatim_catchphrases: Optional[Sequence[str]] = None,
) -> bool:
    """
    Standard 12.3.1a + 14.x-0e + 14.x-0i (B5): Strict untranslated English sentence detector.
    Requires exact equality (len >= 15, >= 3 ASCII words, no Polish diacritics), excludes pure
    Title-Case proper nouns (including romaji connectors & stuttered prefixes) and locked
    verbatim catchphrases, and requires at least one English function/auxiliary signal word.
    """
    if not pl_pure or not en_pure:
        return False
    if (
        len(pl_pure) < 15
        or pl_pure.strip().lower() != en_pure.strip().lower()
        or _POLISH_DIACRITIC_RE.search(pl_pure)
    ):
        return False
    en_leak_alpha = re.findall(r"[A-Za-z]+", pl_pure)
    if len(en_leak_alpha) < 3:
        return False

    raw_tokens = re.findall(r"[A-Za-z]+(?:-[A-Za-z]+)*", pl_pure)

    def _is_proper_or_romaji_token(tok: str) -> bool:
        if tok.lower() in _ROMAJI_PROPER_CONNECTORS:
            return True
        if _STUTTER_PROPER_TOKEN_RE.match(tok):
            return True
        parts = tok.split("-")
        return all(
            (p.lower() in _ROMAJI_PROPER_CONNECTORS)
            or (len(p) >= 2 and p[0].isupper() and any(c.islower() for c in p[1:]))
            for p in parts
        )

    if raw_tokens and all(_is_proper_or_romaji_token(t) for t in raw_tokens):
        return False

    if locked_verbatim_catchphrases:
        pl_cp_norm = _normalize_catchphrase_key(pl_pure)
        if pl_cp_norm and any(
            pl_cp_norm == cp
            or (len(pl_cp_norm) >= 12 and pl_cp_norm in cp)
            or (len(cp) >= 12 and cp in pl_cp_norm)
            for cp in locked_verbatim_catchphrases
        ):
            return False

    return bool(_EN_LEAK_SIGNAL_WORD_RE.search(pl_pure))


_EN_SIGN_TRANSLATABLE_WORD_RE = re.compile(
    r"\b(?:"
    r"school|high|middle|elementary|academy|university|college|club|team|room|class|hall|"
    r"office|station|street|road|park|hospital|clinic|hotel|shop|store|cafe|restaurant|"
    r"market|bank|police|entrance|exit|open|closed|welcome|warning|caution|danger|stop|"
    r"enter|keep|free|sale|new|old|day|night|time|next|episode|part|chapter|volume|floor|"
    r"building|center|centre|tournament|championship|match|game|round|final|semifinal|"
    r"quarterfinal|prefectural|national|stadium|committee|council|student|staff|only|menu|"
    r"price|hours|today|tomorrow|yesterday|summer|winter|spring|autumn|festival|notice|"
    r"rules|schedule|map|guide|information|toilet|restroom|push|pull|north|south|east|west|"
    r"city|town|village|district|prefecture|ward|kingdom|empire|guild|quest|level|score|"
    r"points|total|winner|champion|member|members|captain|coach|director|president|manager|"
    r"teacher|doctor|report|file|case|record|log|system|error|loading|complete|start|end|"
    r"press|button|magic|sword|castle|tower|temple|shrine|forest|mountain|river|bridge|"
    r"gate|door|house|home|family|world|story|tale|legend|chronicle|diary|letter|message|"
    r"note|sign|board|list|ranking|order|lineup|batting|field"
    r")\b",
    re.IGNORECASE,
)


def _is_untranslated_sign_candidate(
    pl_pure: str,
    en_pure: str,
    locked_verbatim_catchphrases: Optional[Sequence[str]] = None,
) -> bool:
    """
    Standard 15.0a-1 (RC-H1, Z1-pure) + Standard 16.1f: Detects long on-screen signs
    (>= 4 English alphabetic words, no Polish diacritics) left verbatim in English after
    normalizing spaces and ASS linebreaks, while excluding pure ALL-CAPS/Title-Case
    proper-name rosters lacking any translatable English common/sign word.
    """
    if not pl_pure or not en_pure:
        return False
    pl_norm = re.sub(r"^[\[\(]\s*|\s*[\]\)]$", "", pl_pure.strip()).strip()
    en_norm = re.sub(r"^[\[\(]\s*|\s*[\]\)]$", "", en_pure.strip()).strip()
    if not pl_norm or not en_norm:
        return False
    if pl_norm.lower() != en_norm.lower():
        return False
    if _POLISH_DIACRITIC_RE.search(pl_norm):
        return False
    if re.search(r"(?:https?://|www\.)", pl_norm, re.IGNORECASE):
        return False
    pl_scan = re.sub(r"\\[Nn]|\r?\n", " ", pl_norm)
    alpha_words = re.findall(r"[A-Za-z]+", pl_scan)
    if len(alpha_words) < 4 or sum(1 for w in alpha_words if len(w) >= 2) < 3:
        return False
    if all(w[0].isupper() for w in alpha_words):
        if not _EN_LEAK_SIGNAL_WORD_RE.search(pl_scan) and not _EN_SIGN_TRANSLATABLE_WORD_RE.search(pl_scan):
            return False
    if locked_verbatim_catchphrases:
        pl_cp_norm = _normalize_catchphrase_key(pl_norm)
        if pl_cp_norm and any(
            pl_cp_norm == cp
            or (len(pl_cp_norm) >= 12 and pl_cp_norm in cp)
            or (len(cp) >= 12 and cp in pl_cp_norm)
            for cp in locked_verbatim_catchphrases
        ):
            return False
    return True


def _find_dropped_dialogue_number(en_pure: str, pl_pure: str) -> Optional[str]:
    """
    Standard 14.x-0k-2 (Z1-pure): Detects integer values >= 10 present in EN dialogue
    (including thousands-grouped forms like 20,000) that disappear completely from PL
    without leaving any digit or Polish numeral word.
    Excludes times (12:30), ordinals (10th), percentages (100%), decimals (10.5),
    and prefixed episode/model codes (S01E10, EP12, No. 10, #12, v2).
    """
    if not en_pure or not pl_pure:
        return None

    candidate_nums: List[str] = []
    for m in _EN_NUM_TOKEN_RE.finditer(en_pure):
        raw_num = m.group(0)
        prefix = en_pure[: m.start()]
        suffix = en_pure[m.end() :]

        if prefix and prefix[-1].isalnum():
            continue
        if re.search(r"[\d][.,]$", prefix):
            continue
        if re.search(r"\d\s*/\s*$", prefix):
            continue
        if _EN_NUM_PREFIX_EXCLUDE_RE.search(prefix):
            continue
        if re.match(r"^(?::\d|\.\d|,\d|\s*/\s*\d)", suffix):
            continue
        if re.match(r"^(?:st|nd|rd|th)\b", suffix, re.IGNORECASE):
            continue
        if re.match(r"^\s*(?:%|percent\b|per\s+cent\b)", suffix, re.IGNORECASE):
            continue
        if suffix and suffix[0].isalpha():
            continue

        try:
            num_val = int(raw_num.replace(",", ""))
        except ValueError:
            continue
        if num_val >= 10:
            candidate_nums.append(raw_num)

    if not candidate_nums:
        return None
    if re.search(r"\d", pl_pure):
        return None
    if _PL_NUMBER_WORD_RE.search(pl_pure):
        return None
    return candidate_nums[0]


def _find_broken_ass_tag_token(no_tags: str, en_ref: str = "") -> Optional[str]:
    """
    Standard 13.x-11a: Detects leaked ASS italic/bold tag fragments glued to words
    (after stripping valid {...} override blocks), skipping literal tokens present in en_ref.
    """
    if not no_tags:
        return None
    en_visible_low = _ASS_BLOCK_RE.sub("", str(en_ref or "")).lower()
    for pat in (_BROKEN_ASS_TAG_BOTH_RE, _BROKEN_ASS_TAG_OPEN_RE, _BROKEN_ASS_TAG_CLOSE_RE):
        for m in pat.finditer(no_tags):
            tok = m.group(1)
            tok_low = tok.lower()
            if en_visible_low and re.search(rf"\b{re.escape(tok_low)}\b", en_visible_low):
                continue
            return tok
    return None


def _find_matched_2p_pl_token(pl_clean_no_quotes: str) -> Optional[str]:
    if not pl_clean_no_quotes:
        return None
    masked = _COURTLY_WASZA_TITLE_RE.sub(" ", pl_clean_no_quotes)
    for pat in (_PL_2P_PAST_COND_RE, _PL_2P_PRES_IMP_RE, _PL_2P_PRON_RE):
        for m in pat.finditer(masked):
            tok = m.group(1)
            tok_low = tok.lower()
            if tok_low in POLISH_NON_VERB_CIE_SSOT:
                continue
            if tok_low.endswith("cie") and is_prepositional_non_verb_cie(masked, m.start()):
                continue
            return tok
    return None


def _has_2p_pl_or_dual_cues(en_txt: str, jp_txt: str) -> bool:
    en_clean = _ASS_BLOCK_RE.sub(" ", str(en_txt or "")).replace(r"\N", " ").replace(r"\n", " ").replace(r"\h", " ")
    if _EN_2P_PL_DUAL_EVIDENCE_RE.search(en_clean):
        return True
    jp_low = str(jp_txt or "").lower()
    if jp_low:
        for mk in (WhisperDisambiguator.PLURAL_MARKERS + WhisperDisambiguator.DUAL_MARKERS):
            if WhisperDisambiguator._match_jp_token(mk, jp_low):
                return True
    return False

_SEQ_TIME_RANGE_RE = re.compile(r"^\s*(\d{1,2}):(\d{2}):(\d{2})\s*[-–]\s*(\d{1,2}):(\d{2}):(\d{2})\s*$")
_NON_VIRILE_1P_PL_VERB_RE = re.compile(r"\b[a-ząćęłńóśźż]+(?:łyśmy|łybyśmy)\b", re.IGNORECASE)
_NON_VIRILE_2P_PL_VERB_RE = re.compile(r"\b[a-ząćęłńóśźż]+(?:łyście|łybyście)\b", re.IGNORECASE)
_VIRILE_PL_VERB_RE = re.compile(r"\b[a-ząćęłńóśźż]+(?:liśmy|libyśmy|liście|libyście)\b", re.IGNORECASE)
_TEL_SPEAKER_GENDER_RE = re.compile(
    r"M[ÓO]WCA\s*:[^|\]]*\((MASCULINE|FEMININE|MALE|FEMALE)\)",
    re.IGNORECASE,
)
_FORCED_FEM_GROUP_TEL_RE = re.compile(
    r"Adresat:\s*Grupa\s+Kobiet|Grupa_2os_lm:\s*NON_VIRILE",
    re.IGNORECASE,
)
_PARTICIPANT_SUFFIX_RE = re.compile(
    r"\s*[/\\]\s*(?:i|italics?|thoughts?|internal|flashback|vo|offscreen)\s*$",
    re.IGNORECASE,
)
_PARTICIPANT_POISON_ALIASES = frozenset(
    {
        "no", "wa", "ga", "wo", "ni", "de", "to", "the", "of", "a", "an", "in", "on", "at",
        "right", "left", "person", "people", "player", "players", "teammate", "teammates",
        "man", "woman", "boy", "girl", "voice", "unknown", "narrator", "speaker",
        "other", "all", "everyone", "crowd",
    }
) | _AGE_VARIANT_PREFIXES | _KINSHIP_RELATION_HEADS


def _normalize_participant_name(raw_name: str) -> str:
    s = str(raw_name or "").strip()
    if not s:
        return ""
    s = _PARTICIPANT_SUFFIX_RE.sub("", s).strip()
    return re.sub(r"\s+", " ", s).lower()


def _is_same_participant(
    speaker_name: str,
    candidate_name: str,
    bible_records: Dict[str, Any],
) -> bool:
    """Deterministically checks whether speaker_name and candidate_name refer to the same character."""
    spk_low = _normalize_participant_name(speaker_name)
    cand_low = _normalize_participant_name(candidate_name)
    if not spk_low or not cand_low:
        return False
    if spk_low == cand_low:
        return True
    if not bible_records:
        return False

    explicit_owners: Dict[str, set] = {}
    first_tok_owners: Dict[str, set] = {}

    for raw_k, rec in bible_records.items():
        if not isinstance(rec, dict):
            continue
        k_low = _normalize_participant_name(str(raw_k))
        if not k_low:
            continue
        k_toks = k_low.split()
        is_age_var = len(k_toks) >= 2 and k_toks[0] in _AGE_VARIANT_PREFIXES
        is_kin_rel = (
            len(k_toks) >= 2
            and k_toks[-1] in _KINSHIP_RELATION_HEADS
            and ("no" in k_toks[1:-1] or k_toks[0].endswith(("'s", "s'")))
        )
        if not (len(k_toks) == 1 and k_low in _PARTICIPANT_POISON_ALIASES):
            explicit_owners.setdefault(k_low, set()).add(k_low)
        if not is_age_var and not is_kin_rel:
            if len(k_toks) >= 2:
                first_tok = k_toks[0]
                if len(first_tok) >= 2 and first_tok not in _PARTICIPANT_POISON_ALIASES:
                    first_tok_owners.setdefault(first_tok, set()).add(k_low)
            for al in rec.get("aliases") or []:
                al_low = _normalize_participant_name(str(al))
                if not al_low or len(al_low) < 2:
                    continue
                al_toks = al_low.split()
                if len(al_toks) == 1 and al_low in _PARTICIPANT_POISON_ALIASES:
                    continue
                explicit_owners.setdefault(al_low, set()).add(k_low)

    def _owners_for(norm_name: str) -> set:
        toks = norm_name.split()
        if len(toks) == 1 and norm_name in _PARTICIPANT_POISON_ALIASES:
            return set()
        owners = set(explicit_owners.get(norm_name) or ())
        if not owners:
            ft = first_tok_owners.get(norm_name)
            if ft and len(ft) == 1:
                owners = set(ft)
        return owners

    spk_owners = _owners_for(spk_low)
    cand_owners = _owners_for(cand_low)
    if not spk_owners or not cand_owners:
        return False
    return bool(spk_owners & cand_owners)


def _vocative_variants_for_token(tok: str, gender: str) -> Set[str]:
    """Generates Polish vocative/nominative surface variants (lowercase, len >= 3) for a single name token."""
    t = str(tok or "").strip().lower()
    if len(t) < 3 or not t.isalpha():
        return set()
    forms: Set[str] = {t}
    if gender == "FEMALE":
        if t.endswith("a") and len(t) >= 4:
            stem = t[:-1]
            forms.add(stem + "o")
            forms.add(stem + "u")
    elif gender == "MALE":
        if t.endswith("ek") and len(t) >= 4:
            forms.add(t[:-2] + "ku")
            if t.endswith("iek") and len(t) >= 5:
                forms.add(t[:-3] + "ćku")
            forms.add(t + "u")
        elif t.endswith("ec") and len(t) >= 4:
            forms.add(t[:-2] + "cu")
            forms.add(t[:-2] + "cze")
        elif t.endswith("eł") and len(t) >= 4:
            forms.add(t[:-2] + "le")
        elif t.endswith("a") and len(t) >= 4:
            forms.add(t[:-1] + "o")
            forms.add(t[:-1] + "u")
        elif t.endswith(("k", "g", "ch", "h", "cz", "sz", "rz", "dz", "dż", "ż", "c", "ć", "j", "l", "ń", "ś", "ź")):
            forms.add(t + "u")
        elif t.endswith("x"):
            forms.add(t[:-1] + "ksie")
            forms.add(t + "ie")
            forms.add(t + "u")
        elif t.endswith("t"):
            forms.add(t[:-1] + "cie")
        elif t.endswith("d"):
            forms.add(t[:-1] + "dzie")
        elif t.endswith("r"):
            forms.add(t + "ze")
        elif t.endswith("ł"):
            forms.add(t[:-1] + "le")
        elif t.endswith(("s", "z", "n", "m", "p", "b", "f", "w")):
            forms.add(t + "ie")
            forms.add(t + "u")
    return {
        f for f in forms
        if len(f) >= 3 and f not in _PARTICIPANT_POISON_ALIASES
    }


def _has_matching_bible_name_vocative_2p(
    pl_clean_no_quotes: str,
    verb_gender_2p: str,
    spk_names_u: Sequence[str],
    bible_records: Dict[str, Any],
    bible_genders: Dict[str, Tuple[Any, str]],
    bible_alias_p0_gender: Dict[str, str],
    profiler_genders: Dict[str, Tuple[Any, str]],
    declensions_map: Optional[Dict[str, Any]] = None,
) -> bool:
    """
    Standard 14.x-0k-1 (Z1-pure): Checks whether pl_clean_no_quotes contains an explicit
    punctuation-delimited vocative name/alias with unambiguous verified gender matching
    verb_gender_2p (excluding current speaker tokens, prepositional objects, and ambiguous surnames).
    """
    if not pl_clean_no_quotes or verb_gender_2p not in ("MASCULINE", "FEMININE"):
        return False

    decl_by_low: Dict[str, Dict[str, Any]] = {}
    if isinstance(declensions_map, dict):
        for dk, dv in declensions_map.items():
            if dk and isinstance(dv, dict):
                decl_by_low[str(dk).strip().lower()] = dv

    def _is_ignored_composite(raw_k: str) -> bool:
        if "->" in raw_k or any(sep in raw_k for sep in (";", "&", "+")):
            return True
        k_toks = _normalize_participant_name(raw_k).split()
        if len(k_toks) >= 2 and k_toks[0] in _AGE_VARIANT_PREFIXES:
            return True
        if (
            len(k_toks) >= 2
            and k_toks[-1] in _KINSHIP_RELATION_HEADS
            and ("no" in k_toks[1:-1] or k_toks[0].endswith(("'s", "s'", "’s")))
        ):
            return True
        return False

    entity_tokens: List[Tuple[str, str, Set[str], Set[str]]] = []
    seen_rec_keys: Set[str] = set()

    for raw_k, rec in (bible_records or {}).items():
        if not isinstance(rec, dict):
            continue
        k_str = str(raw_k or "").strip()
        k_low = k_str.lower()
        seen_rec_keys.add(k_low)
        if not k_str or _is_ignored_composite(k_str):
            continue
        ent_cat = str(rec.get("entity_category") or "").strip().upper()
        if ent_cat and ent_cat != "ANTHROPONYM":
            continue
        gen = str(rec.get("gender") or "").strip().upper()
        if gen not in ("MALE", "FEMALE"):
            gen = str((bible_genders or {}).get(k_low, (None, ""))[1] or "").strip().upper()
        if gen not in ("MALE", "FEMALE"):
            continue
        has_conf = rec.get("confidence") is not None
        try:
            conf_val = float(rec.get("confidence") or 0.0) if has_conf else 1.0
        except (TypeError, ValueError):
            conf_val = 0.0
        prio_val = str(rec.get("priority") or "").strip().upper()
        is_verified_rec = bool(
            rec.get("has_verified_gender")
            or prio_val in ("P0", "P1")
            or (conf_val >= 0.80 and prio_val != "P2")
            or ("priority" not in rec and "has_verified_gender" not in rec and conf_val >= 0.80)
        )
        if not is_verified_rec:
            continue

        owner_norm = _normalize_participant_name(str(rec.get("name") or k_str))
        if not owner_norm:
            continue
        base_toks: Set[str] = set()
        decl_toks: Set[str] = set()
        raw_surfaces = [k_str, str(rec.get("name") or "").strip()]
        for al in rec.get("aliases") or []:
            al_s = str(al or "").strip()
            if al_s and not _is_ignored_composite(al_s):
                raw_surfaces.append(al_s)
        for surf in raw_surfaces:
            if not surf:
                continue
            for w in re.findall(r"[A-Za-zĄĆĘŁŃÓŚŹŻąćęłńóśźż]{3,}", surf):
                wl = w.lower()
                if wl not in _PARTICIPANT_POISON_ALIASES:
                    base_toks.add(wl)
            d_ent = decl_by_low.get(surf.lower())
            if isinstance(d_ent, dict):
                d_gen = str(d_ent.get("gender") or "").strip().upper()
                if not d_gen or d_gen == gen:
                    for case_k in ("M", "W"):
                        c_val = str(d_ent.get(case_k) or "").strip()
                        for w in re.findall(r"[A-Za-zĄĆĘŁŃÓŚŹŻąćęłńóśźż]{3,}", c_val):
                            wl = w.lower()
                            if wl not in _PARTICIPANT_POISON_ALIASES:
                                (base_toks if case_k == "M" else decl_toks).add(wl)
        if base_toks or decl_toks:
            entity_tokens.append((owner_norm, gen, base_toks, decl_toks))

    for k_low, (orig_k, bg_gen) in (bible_genders or {}).items():
        if k_low in seen_rec_keys:
            continue
        if bg_gen not in ("MALE", "FEMALE") or _is_ignored_composite(str(orig_k or k_low)):
            continue
        owner_norm = _normalize_participant_name(str(orig_k or k_low))
        b_toks = {
            w.lower()
            for w in re.findall(r"[A-Za-zĄĆĘŁŃÓŚŹŻąćęłńóśźż]{3,}", str(orig_k or k_low))
            if w.lower() not in _PARTICIPANT_POISON_ALIASES
        }
        if owner_norm and b_toks:
            entity_tokens.append((owner_norm, bg_gen, b_toks, set()))

    for al_low, p0_gen in (bible_alias_p0_gender or {}).items():
        if p0_gen not in ("MALE", "FEMALE") or _is_ignored_composite(str(al_low or "")):
            continue
        owner_norm = _normalize_participant_name(str(al_low or ""))
        b_toks = {
            w.lower()
            for w in re.findall(r"[A-Za-zĄĆĘŁŃÓŚŹŻąćęłńóśźż]{3,}", str(al_low or ""))
            if w.lower() not in _PARTICIPANT_POISON_ALIASES
        }
        if owner_norm and b_toks:
            entity_tokens.append((owner_norm, p0_gen, b_toks, set()))

    for p_low, (p_orig, p_gen) in (profiler_genders or {}).items():
        if p_low in seen_rec_keys or p_gen not in ("MALE", "FEMALE"):
            continue
        if _is_ignored_composite(str(p_orig or p_low)):
            continue
        owner_norm = _normalize_participant_name(str(p_orig or p_low))
        b_toks = {
            w.lower()
            for w in re.findall(r"[A-Za-zĄĆĘŁŃÓŚŹŻąćęłńóśźż]{3,}", str(p_orig or p_low))
            if w.lower() not in _PARTICIPANT_POISON_ALIASES
        }
        if owner_norm and b_toks:
            entity_tokens.append((owner_norm, p_gen, b_toks, set()))

    if not entity_tokens:
        return False

    base_token_genders: Dict[str, Set[str]] = defaultdict(set)
    for _owner_n, _gen, _btoks, _dtoks in entity_tokens:
        for t in (_btoks | _dtoks):
            base_token_genders[t].add(_gen)

    variant_genders: Dict[str, Set[str]] = defaultdict(set)
    variant_owners: Dict[str, Set[str]] = defaultdict(set)
    for _owner_n, _gen, _btoks, _dtoks in entity_tokens:
        for t in _btoks:
            if len(base_token_genders.get(t, ())) != 1:
                continue
            for vf in _vocative_variants_for_token(t, _gen):
                variant_genders[vf].add(_gen)
                variant_owners[vf].add(_owner_n)
        for dt in _dtoks:
            if len(base_token_genders.get(dt, ())) != 1:
                continue
            variant_genders[dt].add(_gen)
            variant_owners[dt].add(_owner_n)

    unambig_vocatives: Dict[str, Tuple[str, Set[str]]] = {
        vf: (next(iter(gs)), variant_owners[vf])
        for vf, gs in variant_genders.items()
        if len(gs) == 1
    }
    if not unambig_vocatives:
        return False

    found_genders: Set[str] = set()
    for pat in (_VOCATIVE_START_RE, _VOCATIVE_MID_RE, _VOCATIVE_END_RE):
        for m in pat.finditer(pl_clean_no_quotes):
            tok1 = m.group(1)
            tok2 = m.group(2)
            tok1_start = m.start(1)
            pre_ctx = pl_clean_no_quotes[:tok1_start]
            if _VOCATIVE_PREP_PREFIX_RE.search(pre_ctx) or _VOCATIVE_LIST_AFTER_PREP_RE.search(pre_ctx):
                continue

            cand_keys: List[str] = []
            t1_low = tok1.lower()
            if tok2 is None:
                if t1_low in unambig_vocatives:
                    cand_keys.append(t1_low)
            else:
                t2_low = tok2.lower()
                if t1_low in unambig_vocatives and t2_low in unambig_vocatives:
                    cand_keys.extend((t1_low, t2_low))
                elif t1_low in _VOCATIVE_HONORIFIC_LEAD_TOKENS and t2_low in unambig_vocatives:
                    cand_keys.append(t2_low)
                elif t1_low in unambig_vocatives and len(base_token_genders.get(t2_low, ())) != 1:
                    cand_keys.append(t1_low)

            for ck in cand_keys:
                cand_gen, cand_owners = unambig_vocatives[ck]
                if spk_names_u and any(
                    _is_same_participant(spk_n, ow, bible_records)
                    for spk_n in spk_names_u
                    for ow in cand_owners
                ):
                    continue
                found_genders.add(cand_gen)

    if len(found_genders) != 1:
        return False
    sole_g = next(iter(found_genders))
    return (
        (sole_g == "MALE" and verb_gender_2p == "MASCULINE")
        or (sole_g == "FEMALE" and verb_gender_2p == "FEMININE")
    )


def _extract_explicit_pl_vocative_owners(
    pl_clean_no_quotes: str,
    spk_names_u: Sequence[str],
    bible_records: Dict[str, Any],
    bible_genders: Dict[str, Tuple[Any, str]],
    bible_alias_p0_gender: Dict[str, str],
    profiler_genders: Dict[str, Tuple[Any, str]],
    declensions_map: Optional[Dict[str, Any]] = None,
) -> Set[str]:
    """
    Standard 15.5b: Extracts normalized owner names of explicit punctuation-delimited
    character vocatives present in `pl_clean_no_quotes` (excluding current speaker and
    prepositional objects).
    """
    if not pl_clean_no_quotes:
        return set()
    decl_by_low: Dict[str, Dict[str, Any]] = {}
    if isinstance(declensions_map, dict):
        for dk, dv in declensions_map.items():
            if dk and isinstance(dv, dict):
                decl_by_low[str(dk).strip().lower()] = dv

    variant_owners: Dict[str, Set[str]] = defaultdict(set)

    def _add_entity(raw_name: str, gen_hint: str, aliases: Sequence[str] = ()) -> None:
        owner_norm = _normalize_participant_name(raw_name)
        if not owner_norm or "->" in raw_name or any(sep in raw_name for sep in (";", "&", "+")):
            return
        surfaces = [raw_name] + [str(a or "").strip() for a in (aliases or ()) if str(a or "").strip()]
        for surf in surfaces:
            for w in re.findall(r"[A-Za-zĄĆĘŁŃÓŚŹŻąćęłńóśźż]{3,}", surf):
                wl = w.lower()
                if wl in _PARTICIPANT_POISON_ALIASES:
                    continue
                gens_to_gen = (gen_hint,) if gen_hint in ("MALE", "FEMALE") else ("MALE", "FEMALE")
                for g_cand in gens_to_gen:
                    for vf in _vocative_variants_for_token(wl, g_cand):
                        variant_owners[vf].add(owner_norm)
            d_ent = decl_by_low.get(surf.lower())
            if isinstance(d_ent, dict):
                for case_k in ("M", "W"):
                    c_val = str(d_ent.get(case_k) or "").strip()
                    for w in re.findall(r"[A-Za-zĄĆĘŁŃÓŚŹŻąćęłńóśźż]{3,}", c_val):
                        wl = w.lower()
                        if wl not in _PARTICIPANT_POISON_ALIASES:
                            variant_owners[wl].add(owner_norm)

    seen_keys: Set[str] = set()
    for raw_k, rec in (bible_records or {}).items():
        if not isinstance(rec, dict):
            continue
        k_str = str(raw_k or "").strip()
        seen_keys.add(k_str.lower())
        ent_cat = str(rec.get("entity_category") or "").strip().upper()
        if ent_cat and ent_cat != "ANTHROPONYM":
            continue
        gen = str(rec.get("gender") or "").strip().upper()
        _add_entity(str(rec.get("name") or k_str), gen, rec.get("aliases") or ())

    for k_low, (orig_k, bg_gen) in (bible_genders or {}).items():
        if k_low not in seen_keys:
            _add_entity(str(orig_k or k_low), bg_gen)
    for al_low, p0_gen in (bible_alias_p0_gender or {}).items():
        if al_low not in seen_keys:
            _add_entity(str(al_low), p0_gen)
    for p_low, (p_orig, p_gen) in (profiler_genders or {}).items():
        if p_low not in seen_keys:
            _add_entity(str(p_orig or p_low), p_gen)

    if not variant_owners:
        return set()

    found_owners: Set[str] = set()
    for pat in (_VOCATIVE_START_RE, _VOCATIVE_MID_RE, _VOCATIVE_END_RE):
        for m in pat.finditer(pl_clean_no_quotes):
            tok1 = m.group(1)
            tok2 = m.group(2)
            pre_ctx = pl_clean_no_quotes[: m.start(1)]
            if _VOCATIVE_PREP_PREFIX_RE.search(pre_ctx) or _VOCATIVE_LIST_AFTER_PREP_RE.search(pre_ctx):
                continue
            cand_keys: List[str] = []
            t1_low = tok1.lower()
            if tok2 is None:
                if t1_low in variant_owners and len(variant_owners[t1_low]) == 1:
                    cand_keys.append(t1_low)
            else:
                t2_low = tok2.lower()
                if t1_low in _VOCATIVE_HONORIFIC_LEAD_TOKENS and t2_low in variant_owners and len(variant_owners[t2_low]) == 1:
                    cand_keys.append(t2_low)
                elif t1_low in variant_owners and len(variant_owners[t1_low]) == 1:
                    cand_keys.append(t1_low)
                elif t2_low in variant_owners and len(variant_owners[t2_low]) == 1:
                    cand_keys.append(t2_low)
            for ck in cand_keys:
                for ow in variant_owners[ck]:
                    if spk_names_u and any(_is_same_participant(sn, ow, bible_records) for sn in spk_names_u):
                        continue
                    found_owners.add(ow)
    return found_owners


_GENERIC_ORDINAL_SPEAKER_RE = re.compile(
    r"^[A-Za-zĄĆĘŁŃÓŚŹŻąćęłńóśźż][A-Za-zĄĆĘŁŃÓŚŹŻąćęłńóśźż\s\-]{1,24}\s+(?:[A-F]|[1-9]\d?)$"
)
_GENERIC_ORDINAL_PREFIX_RE = re.compile(
    r"^([A-Za-zĄĆĘŁŃÓŚŹŻąćęłńóśźż][A-Za-zĄĆĘŁŃÓŚŹŻąćęłńóśźż\s\-]{1,24}?)\s+(?:[A-F]|[1-9]\d?)$"
)
_PL_1P_PLURAL_CORE_RE = re.compile(
    r"\b(?:my|nam|nas|nami|nasz\w*|jesteśmy|będziemy|[a-ząćęłńóśźż]{3,}(?:liśmy|łyśmy|libyśmy|łybyśmy))\b",
    re.IGNORECASE,
)
_PL_1P_PLURAL_VERB_MY_RE = re.compile(
    r"\b(mamy|[a-ząćęłńóśźż]{3,}(?:amy|emy|imy|ymy|źmy|dźmy|ńmy|jmy|rmy|lmy))\b",
    re.IGNORECASE,
)
_PL_GENITIVE_PREP_BEFORE_MAMY_RE = re.compile(
    r"(?:^|(?<!\w))(?:do|od|ode|dla|u|bez|beze|z|ze|koło|obok|według|wobec|przeciw|przeciwko)\s+$",
    re.IGNORECASE,
)
_PL_NON_VERB_MY_NOUNS = frozenset(
    {
        "domy", "tłumy", "dymy", "ramy", "damy", "bramy", "plamy", "formy", "normy", "firmy",
        "alarmy", "tomy", "gromy", "złomy", "promy", "sztormy", "programy", "problemy", "systemy",
        "filmy", "hełmy", "palmy", "psalmy", "rytmy", "szumy", "zimy", "sumy", "gumy", "dumy",
        "karmy", "farmy", "kremy", "dżemy", "jamy", "dramy", "atomy", "dyplomy", "pogromy",
        "syndromy", "symptomy", "kostiumy", "albumy", "telegramy", "diagramy", "kilogramy",
        "reklamy", "słomy", "taśmy", "znajomy", "nieznajomy", "wiadomy", "świadomy", "nieświadomy",
        "ruchomy", "nieruchomy", "stromy", "poziomy", "łakomy", "rzekomy",
    }
)
_PL_NON_VOCATIVE_INITIAL_WORDS = frozenset(
    {
        "kto", "co", "kiedy", "gdy", "jeśli", "jeżeli", "skoro", "ponieważ", "chociaż", "choć",
        "mimo", "zanim", "dopóki", "gdzie", "dokąd", "skąd", "jak", "dlaczego", "czemu", "czy",
        "ale", "lecz", "więc", "zatem", "jednak", "natomiast", "wtedy", "teraz", "dzisiaj",
        "wczoraj", "jutro", "tutaj", "tam", "ty", "wy", "ja", "my", "on", "ona", "ono", "oni",
        "one", "to", "ten", "ta", "ci", "te", "wszyscy", "nikt", "nic", "ktoś", "coś",
    }
)


def _has_pl_1p_plural_e1(clean_pl: str) -> bool:
    """Standard 15.5c: Returns True when PL contains 1st-person plural pronoun/verb (excluding -my nouns)."""
    if not clean_pl:
        return False
    if _PL_1P_PLURAL_CORE_RE.search(clean_pl):
        return True
    for m in _PL_1P_PLURAL_VERB_MY_RE.finditer(clean_pl):
        tok_l = m.group(1).lower()
        if tok_l in _PL_NON_VERB_MY_NOUNS:
            continue
        if tok_l == "mamy" and _PL_GENITIVE_PREP_BEFORE_MAMY_RE.search(clean_pl[: m.start(1)]):
            continue
        return True
    return False


def _shares_generic_role_prefix(actor_a: str, actor_b: str) -> bool:
    """Standard 15.5c: Returns True if both labels are generic ordinals sharing the same role prefix (e.g. 'Guard 3' & 'Guard 4')."""
    if not actor_a or not actor_b:
        return False
    ma = _GENERIC_ORDINAL_PREFIX_RE.match(str(actor_a).strip())
    mb = _GENERIC_ORDINAL_PREFIX_RE.match(str(actor_b).strip())
    if not ma or not mb:
        return False
    return ma.group(1).strip().lower() == mb.group(1).strip().lower()


def _has_consistent_p0_pl_vocative_for_2p_gender(
    pl_clean_no_quotes: str,
    used_2p_gender: str,
    spk_names_u: Sequence[str],
    bible_records: Dict[str, Any],
    bible_genders: Dict[str, Tuple[Any, str]],
    bible_alias_p0_gender: Dict[str, str],
    profiler_genders: Dict[str, Tuple[Any, str]],
    declensions_map: Optional[Dict[str, Any]] = None,
) -> bool:
    """
    Standard 15.5c: Returns True when `pl_clean_no_quotes` contains an explicit PL vocative
    of a verified P0 character whose gender matches `used_2p_gender` ('MASCULINE'|'FEMININE'),
    indicating an upstream Adresat tag mismatch on another mentioned character.
    """
    if not pl_clean_no_quotes or used_2p_gender not in ("MASCULINE", "FEMININE"):
        return False
    voc_owners = _extract_explicit_pl_vocative_owners(
        pl_clean_no_quotes=pl_clean_no_quotes,
        spk_names_u=spk_names_u,
        bible_records=bible_records,
        bible_genders=bible_genders,
        bible_alias_p0_gender=bible_alias_p0_gender,
        profiler_genders=profiler_genders,
        declensions_map=declensions_map,
    )
    if not voc_owners:
        return False
    p0_gens: Set[str] = set()
    for ow in voc_owners:
        ow_low = ow.strip().lower()
        g_p0: Optional[str] = bible_alias_p0_gender.get(ow_low)
        if not g_p0:
            rec = bible_records.get(ow_low)
            if isinstance(rec, dict) and (rec.get("priority") == "P0" or rec.get("has_verified_gender") is True):
                g_cand = str(rec.get("gender") or "").strip().upper()
                if g_cand in ("MALE", "FEMALE"):
                    g_p0 = g_cand
        if not g_p0 and ow_low in bible_genders:
            rec = bible_records.get(ow_low, {})
            if not rec or rec.get("priority") == "P0" or rec.get("has_verified_gender") is True:
                g_p0 = bible_genders[ow_low][1]
        if g_p0 in ("MALE", "FEMALE"):
            p0_gens.add(g_p0)
    if len(p0_gens) != 1:
        return False
    sole_g = next(iter(p0_gens))
    return (sole_g == "MALE" and used_2p_gender == "MASCULINE") or (sole_g == "FEMALE" and used_2p_gender == "FEMININE")


def _has_unmatched_explicit_pl_vocative_for_adr(
    pl_clean_no_quotes: str,
    adr_name_verified: str,
    actor: str,
    bible_records: Dict[str, Any],
    declensions_map: Optional[Dict[str, Any]] = None,
) -> bool:
    """
    Standard 15.5c: Detects a clear initial or final capitalized PL vocative (excluding
    `_NON_VOCATIVE_STARTERS` and formal titles) that does NOT match `adr_name_verified`
    or any of its aliases/declensions, suppressing false `TV_REGISTER_DRIFT` on formal_pair.
    """
    if not pl_clean_no_quotes or not adr_name_verified:
        return False
    blocked_vocs = _NON_VOCATIVE_STARTERS | _FORMAL_TITLE_SOLO_TOKENS | _PL_NON_VOCATIVE_INITIAL_WORDS
    extracted_toks: List[str] = []

    m_tail = re.search(r",\s*([A-ZĄĆĘŁŃÓŚŹŻ][a-ząćęłńóśźż\-]{2,})[.!?…]*$", pl_clean_no_quotes.strip())
    if m_tail:
        pre_t = pl_clean_no_quotes[: m_tail.start(1)]
        if not _VOCATIVE_PREP_PREFIX_RE.search(pre_t):
            extracted_toks.append(m_tail.group(1).strip())

    m_head = re.match(r"^(?:[-–—]\s*)?([A-ZĄĆĘŁŃÓŚŹŻ][a-ząćęłńóśźż\-]{2,})\s*[,!]\s+\S", pl_clean_no_quotes.strip())
    if m_head:
        h_tok = m_head.group(1).strip()
        h_low = h_tok.lower()
        is_pl_verb_head = (
            bool(_PL_2P_SG_IMP_DRIFT_RE.fullmatch(h_tok))
            or bool(_PL_2P_SG_VERB_DRIFT_RE.fullmatch(h_tok))
            or bool(_PL_2P_PLURAL_IMP_CIE_DRIFT_RE.fullmatch(h_tok))
            or h_low.endswith(("łem", "łam", "łeś", "łaś", "ście", "aj", "uj"))
            or h_low in {"błagam", "myślę", "sądzę", "widzę", "słyszę", "chcę", "muszę", "mogę", "czekam", "wątpię", "boję"}
        )
        if not is_pl_verb_head:
            extracted_toks.append(h_tok)

    cand_vocs = [t for t in extracted_toks if t.lower() not in blocked_vocs]
    if not cand_vocs:
        return False

    # Build all known surface/alias/vocative variants for adr_name_verified and current actor
    allowed_forms: Set[str] = set()
    decl_by_low: Dict[str, Dict[str, Any]] = {}
    if isinstance(declensions_map, dict):
        for dk, dv in declensions_map.items():
            if dk and isinstance(dv, dict):
                decl_by_low[str(dk).strip().lower()] = dv

    def _collect_forms(name_str: str) -> None:
        if not name_str:
            return
        surfaces = [name_str]
        n_low = _normalize_participant_name(name_str)
        rec = (bible_records or {}).get(name_str.strip().lower()) or (bible_records or {}).get(n_low)
        if isinstance(rec, dict):
            if rec.get("name"):
                surfaces.append(str(rec["name"]))
            for al in rec.get("aliases") or []:
                if al:
                    surfaces.append(str(al))
        for raw_k, r_val in (bible_records or {}).items():
            if isinstance(r_val, dict) and _is_same_participant(name_str, raw_k, bible_records):
                surfaces.append(str(raw_k))
                for al in r_val.get("aliases") or []:
                    if al:
                        surfaces.append(str(al))
        for surf in surfaces:
            for w in re.findall(r"[A-Za-zĄĆĘŁŃÓŚŹŻąćęłńóśźż\-]{2,}", surf):
                wl = w.lower()
                allowed_forms.add(wl)
                for g_v in ("MALE", "FEMALE"):
                    allowed_forms.update(_vocative_variants_for_token(wl, g_v))
            d_ent = decl_by_low.get(surf.strip().lower())
            if isinstance(d_ent, dict):
                for ck in ("M", "W"):
                    for w in re.findall(r"[A-Za-zĄĆĘŁŃÓŚŹŻąćęłńóśźż\-]{2,}", str(d_ent.get(ck) or "")):
                        allowed_forms.add(w.lower())

    _collect_forms(adr_name_verified)
    if actor:
        _collect_forms(actor)

    for vtok in cand_vocs:
        vl = vtok.lower()
        if vl in allowed_forms:
            continue
        if _is_same_participant(vtok, adr_name_verified, bible_records):
            continue
        return True
    return False
_SELF_CONFLICT_STOPWORDS = frozenset(
    {
        "to", "jest", "nie", "tak", "dla", "lub", "albo", "oraz", "czy", "czyli", "jako",
        "zamiast", "użyj", "użyć", "używaj", "forma", "formę", "nazwa", "nazwy", "nazwę",
        "słowo", "słowa", "termin", "terminu", "pojęcie", "pojęcia", "kalka", "kalki",
        "kalkę", "wyraz", "fraza", "zwrot", "odpowiednik", "przekład", "tłumaczenie",
        "polski", "polska", "polskie", "angielski", "angielska", "japoński", "japońska",
        "np", "tzw", "itd", "itp", "linia", "line", "scena", "scene", "tutaj", "tutaj",
        "zawsze", "nigdy", "tylko", "wtedy", "gdzie", "kiedy", "bardzo", "bardziej",
        "można", "trzeba", "należy", "warto", "powinien", "powinna", "powinno",
    }
)
_PL_INFLECTION_ENDINGS = frozenset(
    {
        "", "a", "e", "i", "o", "u", "y", "ą", "ę", "ie", "iu", "em", "om", "ów",
        "ch", "mi", "ej", "ym", "im", "sz", "my", "ci", "ce", "ki", "ka", "ku",
        "ką", "kę", "ze", "zy", "ry", "ra", "ru", "ny", "na", "ne", "ni", "ną",
        "ty", "ta", "te", "ti", "wy", "wa", "we", "ść", "ąc", "ły", "ła", "ło",
        "li", "ach", "ami", "ego", "emu", "ych", "ich", "owi", "dzie", "cie",
        "rze", "le", "że", "szy", "sza", "sze", "cy", "ca", "cu", "cą", "cę",
    }
)


def _has_pl_2p_plural_e1(clean_pl: str) -> bool:
    """SSOT check for unambiguous Polish 2P plural forms (excluding prepositional -cie nouns)."""
    if not clean_pl:
        return False
    if _PL_2P_PLURAL_PRON_DRIFT_RE.search(clean_pl) or _PL_2P_PLURAL_PAST_DRIFT_RE.search(clean_pl):
        return True
    if has_2nd_person_plural_verb(clean_pl):
        return True
    for m in _PL_2P_PLURAL_IMP_CIE_DRIFT_RE.finditer(clean_pl):
        tok_l = m.group(1).lower()
        if tok_l in _PL_2P_PLURAL_CIE_NOUN_EXCLUSIONS:
            continue
        if is_prepositional_non_verb_cie(clean_pl, m.start(1)):
            continue
        return True
    return False


def _has_pl_2p_singular_e1(clean_pl: str, clean_en: str = "") -> bool:
    """SSOT check for unambiguous Polish 2P singular forms (excluding impersonal/generic you)."""
    if not clean_pl:
        return False
    if clean_en and is_generic_impersonal_you(clean_en):
        return False
    for m_pr in _PL_2P_SG_PRON_DRIFT_RE.finditer(clean_pl):
        if m_pr.group(0).lower() == "ci" and m_pr.start() == 0 and m_pr.group(0)[0].isupper():
            continue
        return True
    if _PL_2P_SG_VERB_DRIFT_RE.search(clean_pl):
        return True
    for m_sz in _PL_2P_SG_PRES_SZ_RE.finditer(clean_pl):
        if m_sz.group(1).lower() not in _PL_2P_SG_PRES_SZ_EXCLUSIONS:
            return True
    if _PL_2P_SG_IMP_DRIFT_RE.search(clean_pl):
        if _PL_IMPERSONAL_ONLY_RE.search(clean_pl):
            return False
        if not clean_en or _has_en_2p_or_imperative(clean_en):
            return True
    if not _PL_IMPERSONAL_ONLY_RE.search(clean_pl) and (not clean_en or _has_en_2p_or_imperative(clean_en)):
        for m_gi in _PL_2P_SG_GEN_IMP_RE.finditer(clean_pl):
            if m_gi.group(1).lower() not in _PL_2P_SG_GEN_IMP_NOUN_EXCLUSIONS:
                return True
    return False


def _levenshtein_distance(a: str, b: str) -> int:
    """Computes standard Levenshtein edit distance between two strings."""
    if a == b:
        return 0
    if not a:
        return len(b)
    if not b:
        return len(a)
    if len(a) < len(b):
        a, b = b, a
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, start=1):
        curr = [i]
        for j, cb in enumerate(b, start=1):
            cost = 0 if ca == cb else 1
            curr.append(min(curr[j - 1] + 1, prev[j] + 1, prev[j - 1] + cost))
        prev = curr
    return prev[-1]


def _is_likely_polish_inflection_pair(w1: str, w2: str) -> bool:
    """Returns True when two lowercased words (len >= 5) differ only by regular Polish inflection."""
    if not w1 or not w2 or w1 == w2:
        return True
    min_len = min(len(w1), len(w2))
    lcp = 0
    while lcp < min_len and w1[lcp] == w2[lcp]:
        lcp += 1
    if lcp >= 4 and lcp >= min_len - 2:
        suf1 = w1[lcp:]
        suf2 = w2[lcp:]
        if suf1 in _PL_INFLECTION_ENDINGS and suf2 in _PL_INFLECTION_ENDINGS:
            return True
    # Stem vowel alternations (ó:o, ą:ę) + valid ending in tail
    w1_alt = w1.replace("ó", "o").replace("ą", "ę")
    w2_alt = w2.replace("ó", "o").replace("ą", "ę")
    if w1_alt != w1 or w2_alt != w2:
        lcp_a = 0
        while lcp_a < min_len and w1_alt[lcp_a] == w2_alt[lcp_a]:
            lcp_a += 1
        if lcp_a >= 4 and lcp_a >= min_len - 2:
            if w1_alt[lcp_a:] in _PL_INFLECTION_ENDINGS and w2_alt[lcp_a:] in _PL_INFLECTION_ENDINGS:
                return True
    return False


def _detect_profiler_glossary_self_conflict(
    profiler_glossary_entries: List[Tuple[str, str]],
    domain_expertise: str,
    danger_lines: List[str],
    glossary_provenance: Dict[str, str],
) -> List[Dict[str, Any]]:
    """
    Standard 15.5b: Detects internal Profiler self-conflict when a new multi-word PL glossary
    translation contradicts a concise 1-word alternative used by Profiler itself in
    `domain_expertise` or `danger_lines_prescan` for the same concept.
    """
    flags: List[Dict[str, Any]] = []
    corpus_items = [s for s in ([domain_expertise] + list(danger_lines or [])) if s and str(s).strip()]
    if not profiler_glossary_entries or not corpus_items:
        return flags

    prov_low = {str(k).strip().lower(): str(v).strip().lower() for k, v in (glossary_provenance or {}).items()}
    seen_terms: Set[str] = set()

    def _is_valid_1word_alt(cand: str, term_en: str, pl_words_low: Set[str], pl_full_low: str) -> bool:
        c = str(cand or "").strip(" '\"„”«»()[]{.,;:!?-–—}")
        if not c or " " in c or len(c) < 3:
            return False
        if not re.match(r"^[A-Za-zĄĆĘŁŃÓŚŹŻąćęłńóśźż\-]{3,}$", c):
            return False
        cl = c.lower()
        if cl in _SELF_CONFLICT_STOPWORDS:
            return False
        if cl == term_en.strip().lower() or cl == pl_full_low:
            return False
        if cl in pl_words_low:
            return False
        return True

    for term_en, pl_val in profiler_glossary_entries:
        t_en = str(term_en or "").strip()
        p_pl = str(pl_val or "").strip()
        if not t_en or not p_pl:
            continue
        t_low = t_en.lower()
        if t_low in seen_terms:
            continue
        if t_low in prov_low and prov_low[t_low] in ("manga_canon", "series_bible"):
            continue
        pl_words = [w.lower() for w in re.findall(r"[A-Za-zĄĆĘŁŃÓŚŹŻąćęłńóśźż]+", p_pl) if len(w) >= 2]
        if len(pl_words) < 2:
            continue
        pl_words_set = set(pl_words)
        p_low = p_pl.lower()

        found_alt: Optional[str] = None
        for anchor in (t_en, p_pl):
            if found_alt:
                break
            anc_esc = re.escape(anchor)
            # Pattern 1: anchor -> / = / : / ( [czyli] <single_word> )
            p_after_sep = re.compile(
                rf"(?:['\"„«]?\b{anc_esc}\b['\"”»]?)\s*(?:->|→|=|:|\s+jako\s+)\s*"
                r"(?:['\"„«]([^'\"”»\n]+)['\"”»]|([A-Za-zĄĆĘŁŃÓŚŹŻąćęłńóśźż\-]{3,})(?=\s*(?:$|[,.;:!?\n()])))",
                re.IGNORECASE,
            )
            p_after_paren = re.compile(
                rf"(?:['\"„«]?\b{anc_esc}\b['\"”»]?)\s*\(\s*(?:(?:czyli|np\.?|tzw\.?|ang\.?|jap\.?)\s+)?([^)\n]+)\)",
                re.IGNORECASE,
            )
            # Pattern 2: <single_word> ( anchor ) or <single_word> zamiast/dla anchor
            p_before_paren = re.compile(
                r"(?:['\"„«]([A-Za-zĄĆĘŁŃÓŚŹŻąćęłńóśźż\-]{3,})['\"”»]|\b([A-Za-zĄĆĘŁŃÓŚŹŻąćęłńóśźż\-]{3,})\b)"
                rf"\s*\(\s*(?:(?:ang\.?|en\.?|jap\.?|czyli|dosł\.?)\s+)?['\"„«]?{anc_esc}['\"”»]?\s*\)",
                re.IGNORECASE,
            )
            p_zamiast = re.compile(
                r"(?:['\"„«]([A-Za-zĄĆĘŁŃÓŚŹŻąćęłńóśźż\-]{3,})['\"”»]|\b([A-Za-zĄĆĘŁŃÓŚŹŻąćęłńóśźż\-]{3,})\b)"
                rf"\s+(?:zamiast|dla)\s+(?:kalki\s+|frazy\s+|terminu\s+)?['\"„«]?{anc_esc}['\"”»]?",
                re.IGNORECASE,
            )
            for txt in corpus_items:
                if anchor.lower() not in txt.lower():
                    continue
                for pat in (p_after_sep, p_after_paren, p_before_paren, p_zamiast):
                    for m in pat.finditer(txt):
                        raw_c = next((g for g in m.groups() if g is not None), "")
                        if _is_valid_1word_alt(raw_c, t_en, pl_words_set, p_low):
                            found_alt = raw_c.strip(" '\"„”«»()[]{.,;:!?-–—}")
                            break
                    if found_alt:
                        break
                if found_alt:
                    break

        if found_alt:
            seen_terms.add(t_low)
            flags.append(
                {
                    "code": "PROFILER_GLOSSARY_SELF_CONFLICT",
                    "line_id": None,
                    "ass_idx": None,
                    "snippet": f"glossary {t_en!r}->{p_pl!r} vs profiler 1-word {found_alt!r}",
                    "detail": (
                        f"Profiler locked multi-word glossary term '{t_en}' -> '{p_pl}' while "
                        f"using concise 1-word alternative '{found_alt}' in domain_expertise/danger_lines_prescan."
                    ),
                }
            )
    return flags


def _detect_mirror_sign_typo_drift(
    pl_dialogues: List[pysubs2.SSAEvent],
    en_resolver: Any,
    le_lookup: Any,
) -> List[Dict[str, Any]]:
    """
    Standard 15.5b: Detects typos (Levenshtein 1-2, non-inflectional) on mirror SIGN events
    overlapping (<= 2500 ms) a spoken dialogue line with identical or contained normalized EN.
    """
    flags: List[Dict[str, Any]] = []

    def _norm_en_mirror(s: str) -> str:
        clean = _pure_onscreen_text(re.sub(r"</?[^>]+>", "", s or ""))
        return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9\s]+", " ", clean.lower())).strip()

    signs: List[Tuple[int, pysubs2.SSAEvent, str, str]] = []
    dlgs: List[Tuple[int, pysubs2.SSAEvent, str, str]] = []
    for idx_m, ev_m in enumerate(pl_dialogues):
        if _is_vector_drawing_event(ev_m):
            continue
        le_m = le_lookup(idx_m, ev_m)
        if _is_credits_or_staff_event(ev_m, le_m):
            continue
        en_ev_m = en_resolver(ev_m, idx_m)
        en_raw_m = (en_ev_m.text or "") if en_ev_m is not None else str((le_m or {}).get("en_text") or "")
        en_norm_m = _norm_en_mirror(en_raw_m)
        pl_clean_m = _pure_onscreen_text(_strip_ass_blocks(ev_m.text or ""))
        if not en_norm_m or not pl_clean_m:
            continue
        if _is_song_event(ev_m, le_m):
            continue
        if _is_sign_or_song_event(ev_m, le_m):
            if len(en_norm_m) >= 4:
                signs.append((idx_m, ev_m, en_norm_m, pl_clean_m))
        else:
            dlgs.append((idx_m, ev_m, en_norm_m, pl_clean_m))

    for s_idx, s_ev, s_en, s_pl in signs:
        s_words = [w.lower() for w in re.findall(r"[A-Za-zĄĆĘŁŃÓŚŹŻąćęłńóśźż]{5,}", s_pl)]
        if not s_words:
            continue
        s_words_set = set(s_words)
        hit_pair: Optional[Tuple[int, str, str, int]] = None
        for d_idx, d_ev, d_en, d_pl in dlgs:
            gap_m = max(0, max(int(s_ev.start), int(d_ev.start)) - min(int(s_ev.end), int(d_ev.end)))
            if gap_m > 2500:
                continue
            en_match = (s_en == d_en) or (
                min(len(s_en), len(d_en)) >= 5 and (s_en in d_en or d_en in s_en)
            )
            if not en_match:
                continue
            d_words = [w.lower() for w in re.findall(r"[A-Za-zĄĆĘŁŃÓŚŹŻąćęłńóśźż]{5,}", d_pl)]
            d_words_set = set(d_words)
            for sw in s_words:
                if sw in d_words_set:
                    continue
                for dw in d_words:
                    if dw in s_words_set:
                        continue
                    if abs(len(sw) - len(dw)) > 2:
                        continue
                    dist = _levenshtein_distance(sw, dw)
                    if not (1 <= dist <= 2):
                        continue
                    if dist == 2 and min(len(sw), len(dw)) < 6 and sorted(sw) != sorted(dw):
                        continue
                    if _is_likely_polish_inflection_pair(sw, dw):
                        continue
                    hit_pair = (d_idx, sw, dw, dist)
                    break
                if hit_pair:
                    break
            if hit_pair:
                break
        if hit_pair:
            d_idx_h, sw_h, dw_h, dist_h = hit_pair
            flags.append(
                {
                    "code": "MIRROR_SIGN_TYPO_DRIFT",
                    "line_id": s_idx,
                    "ass_idx": s_idx + 1,
                    "snippet": f"SIGN ASS#{s_idx + 1} {sw_h!r} vs DLG ASS#{d_idx_h + 1} {dw_h!r} (lev={dist_h})",
                    "detail": (
                        f"Mirror SIGN ASS#{s_idx + 1} differs from overlapping dialogue ASS#{d_idx_h + 1} "
                        f"by non-inflectional edit distance {dist_h}: {sw_h!r} vs {dw_h!r}."
                    ),
                }
            )
    return flags


def _extract_recap_grammar_profile(
    pl_clean_no_quotes: str,
    en_clean: str,
    protected_terms: Optional[Sequence[str]] = None,
) -> Dict[str, Optional[str]]:
    """Extracts 2P number and 1P/2P gender profile for cross-episode cold-open recap comparison."""
    num_2p: Optional[str] = None
    if _has_pl_2p_plural_e1(pl_clean_no_quotes):
        num_2p = "PLURAL"
    elif _has_pl_2p_singular_e1(pl_clean_no_quotes, en_clean):
        num_2p = "SINGULAR"

    gen_1p: Optional[str] = None
    for m_f1 in _FEM_1P_RE.finditer(pl_clean_no_quotes):
        if not _is_non_past_or_noun_lam(m_f1.group(1).lower(), pl_clean_no_quotes, m_f1.start()):
            gen_1p = "FEMININE"
            break
    if gen_1p is None:
        for m_m1 in _MASC_1P_RE.finditer(pl_clean_no_quotes):
            w_m1 = m_m1.group(1).lower()
            if w_m1 not in POLISH_NON_VERB_LEM_SSOT and not is_prepositional_non_verb_lem(pl_clean_no_quotes, m_m1.start()):
                gen_1p = "MASCULINE"
                break
    if gen_1p is None:
        if _match_copula_predicate_noun_f2(
            pl_clean_no_quotes, _COPULA_1P_PRED_F2_RE, _FEM_PRED_INST_F2, protected_terms=protected_terms
        ):
            gen_1p = "FEMININE"
        elif _match_copula_predicate_noun_f2(
            pl_clean_no_quotes, _COPULA_1P_PRED_F2_RE, _MASC_PRED_INST_F2, protected_terms=protected_terms
        ):
            gen_1p = "MASCULINE"

    hit_2p = _detect_2p_sg_gendered_form(pl_clean_no_quotes, protected_terms=protected_terms)
    gen_2p = hit_2p[1] if hit_2p else None
    return {"num_2p": num_2p, "gen_1p": gen_1p, "gen_2p": gen_2p}


def _detect_cross_episode_recap_drift(
    prev_en_path: Union[str, Path],
    prev_pl_path: Union[str, Path],
    curr_pl_dialogues: List[pysubs2.SSAEvent],
    curr_en_resolver: Any,
    curr_le_lookup: Any,
    protected_terms: Optional[Sequence[str]] = None,
) -> List[Dict[str, Any]]:
    """
    Standard 15.5b/15.5c: Compares last 300s (5 minutes) of previous episode with first 120s of current episode
    (cold-open recap) for identical normalized EN lines (>= 4 words) drifting in 2P number or 1P/2P gender.
    """
    flags: List[Dict[str, Any]] = []
    prev_en_subs = pysubs2.load(str(prev_en_path), encoding="utf-8")
    prev_pl_subs = pysubs2.load(str(prev_pl_path), encoding="utf-8")
    prev_en_dlgs = [ev for ev in prev_en_subs if not ev.is_comment and not _is_vector_drawing_event(ev)]
    prev_pl_dlgs = [ev for ev in prev_pl_subs if not ev.is_comment and not _is_vector_drawing_event(ev)]
    if not prev_en_dlgs or not prev_pl_dlgs or not curr_pl_dialogues:
        return flags

    def _norm_en_recap(raw: str) -> str:
        clean = _pure_onscreen_text(re.sub(r"</?[^>]+>", "", raw or ""))
        return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9'\s]+", " ", clean.lower())).strip()

    prev_max_end = max(int(ev.end) for ev in prev_pl_dlgs)
    prev_tail_start = max(0, prev_max_end - 300000)

    def _resolve_prev_en(p_ev: pysubs2.SSAEvent, p_idx: int) -> Optional[pysubs2.SSAEvent]:
        if len(prev_pl_dlgs) == len(prev_en_dlgs) and 0 <= p_idx < len(prev_en_dlgs):
            return prev_en_dlgs[p_idx]
        best_ev = None
        best_gap = 1500
        for e_ev in prev_en_dlgs:
            gap = abs(int(e_ev.start) - int(p_ev.start))
            if gap < best_gap:
                best_gap = gap
                best_ev = e_ev
        return best_ev

    prev_tail_map: Dict[str, List[Tuple[str, Dict[str, Optional[str]]]]] = defaultdict(list)
    for p_idx, p_ev in enumerate(prev_pl_dlgs):
        if int(p_ev.start) < prev_tail_start:
            continue
        if _is_sign_or_song_event(p_ev, None):
            continue
        p_en_ev = _resolve_prev_en(p_ev, p_idx)
        if p_en_ev is None:
            continue
        en_norm = _norm_en_recap(p_en_ev.text or "")
        if len(en_norm.split()) < 4:
            continue
        pl_clean_nq = _pure_onscreen_text(_QUOTE_MASK_RE.sub(" ", _strip_ass_blocks(p_ev.text or "")))
        if not pl_clean_nq:
            continue
        prof = _extract_recap_grammar_profile(
            pl_clean_nq, _pure_onscreen_text(p_en_ev.text or ""), protected_terms=protected_terms
        )
        prev_tail_map[en_norm].append((pl_clean_nq, prof))

    if not prev_tail_map:
        return flags

    for c_idx, c_ev in enumerate(curr_pl_dialogues):
        if int(c_ev.start) > 120000:
            continue
        if _is_vector_drawing_event(c_ev):
            continue
        c_le = curr_le_lookup(c_idx, c_ev)
        if _is_sign_or_song_event(c_ev, c_le) or _is_credits_or_staff_event(c_ev, c_le):
            continue
        c_en_ev = curr_en_resolver(c_ev, c_idx)
        c_en_raw = (c_en_ev.text or "") if c_en_ev is not None else str((c_le or {}).get("en_text") or "")
        c_en_norm = _norm_en_recap(c_en_raw)
        if len(c_en_norm.split()) < 4 or c_en_norm not in prev_tail_map:
            continue
        c_pl_nq = _pure_onscreen_text(_QUOTE_MASK_RE.sub(" ", _strip_ass_blocks(c_ev.text or "")))
        if not c_pl_nq:
            continue
        c_prof = _extract_recap_grammar_profile(
            c_pl_nq, _pure_onscreen_text(c_en_raw), protected_terms=protected_terms
        )
        for p_pl_nq, p_prof in prev_tail_map[c_en_norm]:
            drift_reasons: List[str] = []
            if p_prof["num_2p"] and c_prof["num_2p"] and p_prof["num_2p"] != c_prof["num_2p"]:
                drift_reasons.append(f"2P number {p_prof['num_2p']}->{c_prof['num_2p']}")
            if p_prof["gen_1p"] and c_prof["gen_1p"] and p_prof["gen_1p"] != c_prof["gen_1p"]:
                drift_reasons.append(f"1P gender {p_prof['gen_1p']}->{c_prof['gen_1p']}")
            if p_prof["gen_2p"] and c_prof["gen_2p"] and p_prof["gen_2p"] != c_prof["gen_2p"]:
                drift_reasons.append(f"2P gender {p_prof['gen_2p']}->{c_prof['gen_2p']}")
            if drift_reasons:
                flags.append(
                    {
                        "code": "CROSS_EPISODE_RECAP_DRIFT",
                        "line_id": c_idx,
                        "ass_idx": c_idx + 1,
                        "snippet": f"ASS#{c_idx + 1} ({', '.join(drift_reasons)}): prev={_snippet(p_pl_nq, 40)!r} vs curr={_snippet(c_pl_nq, 40)!r}",
                        "detail": (
                            f"Cold-open recap ASS#{c_idx + 1} drifts from previous episode ending "
                            f"for identical EN ({', '.join(drift_reasons)})."
                        ),
                    }
                )
                break
    return flags

_HONORIFIC_LEAK_RE = re.compile(
    r"(?:^|[\s„\"'(])([A-Za-zĄĆĘŁŃÓŚŹŻąćęłńóśźż]{2,}-(?:kun|chan|san|sama))\b",
    re.IGNORECASE,
)
_EN_DYAD_PLURAL_MARKER_RE = re.compile(
    r"(?i:\byou\s+(?:guys|two|both|all(?!\s+right\b)|folks|people|kids|lot|three|four|girls|boys)\b)"
    r"|(?i:\byou\s+and\s+)(?:(?i:him|her|them|my|your|his|our|the)\b|[A-Z][a-ząćęłńóśźż]+\b)"
    r"|(?:(?i:\b(?:he|she|they))|\b[A-Z][a-ząćęłńóśźż]+)(?i:\s+and\s+you\b)"
    r"|(?i:\b(?:the\s+two|both)\s+of\s+you\b)"
)
_ZWROT_QUOTED_RE = re.compile(r"Zwrot:\s*(?:'([^']+)'|\"([^\"]+)\")", re.IGNORECASE)
_CONTROL_CHAR_RE = re.compile(r"[\x00-\x09\x0b-\x1f\x7f]")
_POLISH_DIACRITIC_RE = re.compile(r"[ąćęłńóśźżĄĆĘŁŃÓŚŹŻ]")
_EN_WE_PRON_RE = re.compile(r"\b(?:we|we'd|we'll|we're|we've|our|us)\b", re.IGNORECASE)


_STAFF_CREDIT_LABEL_RE = re.compile(
    r"(?:^|\\N|\n)\s*(?:FINAL\s+|ASSISTANT\s+|ENGLISH\s+)?(?:TRANSLATION|TIMING|EDITING|TYPESETTING|QUALITY\s+CONTROL|PROOFREAD(?:ING)?|ENCOD(?:E|ING)|KARAOKE|ADAPTATION|SCRIPT|LOCALIZATION)\s*:",
    re.IGNORECASE,
)


def _is_credits_or_staff_event(ev: pysubs2.SSAEvent, le_entry: Optional[Dict[str, Any]]) -> bool:
    style_low = (getattr(ev, "style", "") or "").lower()
    if any(k in style_low for k in ("credit", "staff")):
        return True
    ev_name_up = (getattr(ev, "name", "") or "").strip().upper()
    if ev_name_up in ("CREDITS", "STAFF", "STAFF_METADATA"):
        return True
    if le_entry is not None:
        le_actor_up = str(le_entry.get("actor") or "").strip().upper()
        le_src_low = str(le_entry.get("speaker_gender_source") or "").strip().lower()
        if le_actor_up in ("CREDITS", "STAFF", "STAFF_METADATA") or le_src_low == "staff_metadata":
            return True
    if ev_name_up in ("SIGN", "SIGNS", "TEXT", "TXT") or any(k in style_low for k in ("sign", "top", "title")):
        txt_no_tags = _strip_ass_blocks(getattr(ev, "text", "") or "").strip()
        if txt_no_tags and _STAFF_CREDIT_LABEL_RE.search(txt_no_tags):
            return True
    return False


def _parse_sequence_time_range(time_range: Any) -> Optional[Tuple[int, int]]:
    m = _SEQ_TIME_RANGE_RE.match(str(time_range or ""))
    if not m:
        return None
    h1, m1, s1, h2, m2, s2 = (int(x) for x in m.groups())
    return (h1 * 3600 + m1 * 60 + s1) * 1000, (h2 * 3600 + m2 * 60 + s2) * 1000


def _match_dramatic_sequence(ms: int, sequences: List[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    for seq in sequences:
        rng = seq.get("_range_ms")
        if rng and rng[0] <= ms <= rng[1]:
            return seq
    return None


def _has_scene_boundary_between(t1_ms: int, t2_ms: int, boundaries: List[int]) -> bool:
    if not boundaries or t1_ms >= t2_ms:
        return False
    pos = bisect.bisect_right(boundaries, t1_ms)
    return pos < len(boundaries) and boundaries[pos] < t2_ms


def _is_vector_drawing_event(ev: pysubs2.SSAEvent) -> bool:
    return bool(re.search(r"\{[^}]*\\p[1-9]\d*(?=[\\}])", getattr(ev, "text", "") or ""))


_ACTOR_PARENS_SUFFIX_RE = re.compile(r"\s*\([^)]*\)\s*$")


def _norm_actor_for_align(raw: Optional[str]) -> str:
    """Normalizes actor name by stripping trailing technical parenthetical tags like (M), (BG), (OS)."""
    s = str(raw or "").strip()
    if not s:
        return ""
    prev = None
    while s != prev:
        prev = s
        s = _ACTOR_PARENS_SUFFIX_RE.sub("", s).strip()
    return re.sub(r"\s+", " ", s).lower()


def _event_track_kind(style: Optional[str], text: Optional[str] = None) -> str:
    """Classifies ASS event vertical track as 'top' vs 'bottom'."""
    st_l = str(style or "").strip().lower()
    if re.search(r"\btop\b", st_l):
        return "top"
    if text and re.search(r"\\an[789](?![0-9])", str(text)):
        return "top"
    return "bottom"


_2P_SG_MASC_VERB_RE = re.compile(
    r"\b([a-ząćęłńóśźż]{2,}(?:łeś|łbyś)|powinieneś|powinienbyś|winieneś|winienbyś)\b",
    re.IGNORECASE,
)
_2P_SG_FEM_VERB_RE = re.compile(
    r"\b([a-ząćęłńóśźż]{2,}(?:łaś|łabyś)|powinnaś|powinnabyś|winnaś|winnabyś)\b",
    re.IGNORECASE,
)
_2P_NOM_COPULA_ADJ_RE = re.compile(
    r"\b(?:jesteś|byłeś|byłaś|bądź|zostałeś|zostałaś|stajesz\s+się|stałeś\s+się|stałaś\s+się|wydajesz\s+się)\s+"
    r"(?:(?:nie|już|jeszcze|tylko|jedynie|wciąż|nadal|ciągle|zbyt|za|bardzo|naprawdę|całkiem|zupełnie|"
    r"wcale|raczej|prawie|zaledwie|co\s+najwyżej|po\s+prostu|chyba|może|tak|zawsze|nigdy|mi|nam|mu|jej|im|"
    r"sobie|przecież|właśnie|akurat|trochę|nieco|dość|dosyć|strasznie|okropnie|niesamowicie|wyjątkowo|"
    r"całkowicie|absolutnie|taki|taka)\s+){0,4}"
    r"([a-ząćęłńóśźż]{3,})\b",
    re.IGNORECASE,
)
_2P_WYGLADASZ_NA_ADJ_RE = re.compile(
    r"\bwyglądasz\s+na\s+"
    r"(?:(?:nie|już|jeszcze|tylko|zbyt|bardzo|naprawdę|całkiem|zupełnie|raczej|prawie|trochę|nieco|dość|dosyć|tak)\s+){0,3}"
    r"([a-ząćęłńóśźż]{4,})\b",
    re.IGNORECASE,
)
_IRREG_MASC_PRED_ADJS = frozenset({
    "sam", "pewien", "godzien", "winien", "gotów", "zdrów", "wart", "rad",
    "świadom", "pełen", "ciekaw", "łaskaw", "zadowolon", "taki",
})
_IRREG_FEM_PRED_ADJS = frozenset({
    "sama", "pewna", "godna", "winna", "gotowa", "zdrowa", "warta", "rada",
    "świadoma", "pełna", "ciekawa", "łaskawa", "taka",
})
_MASC_NOM_ADJ_ENDINGS = (
    "ny", "ty", "ły", "ry", "wy", "sy", "zy", "by", "py", "my", "dy", "cy",
    "ki", "gi", "ni", "ony", "any", "ęty", "uty", "ity", "yty", "szy", "czy", "dzy",
)
_FEM_NOM_ADJ_ENDINGS = (
    "na", "ta", "ła", "ra", "wa", "sa", "za", "ba", "pa", "ma", "da", "ca",
    "ka", "ga", "nia", "ona", "ana", "ęta", "uta", "ita", "yta", "sza", "cza", "dza",
)
_COPULA_2P_NON_ADJ_STOPWORDS = frozenset({
    # Particles, adverbs, conjunctions, prepositions, pronouns
    "tutaj", "teraz", "zaraz", "chyba", "prawda", "dobra", "trochę", "wczoraj",
    "dzisiaj", "jutro", "znowu", "zawsze", "wtedy", "nigdy", "kiedy", "niby",
    "gdyby", "żeby", "aby", "oby", "czy", "ani", "czyli", "przy", "między",
    "wszyscy", "wszystkie", "tacy", "jacy", "inni", "inne", "którzy", "które",
    "moja", "twoja", "nasza", "wasza", "swoja", "jedna", "moja", "jego", "jej",
    "dla", "poza", "zza", "spoza", "obok", "blisko", "daleko", "szybko", "wolno",
    "dobrze", "świetnie", "cudownie", "dziwnie", "ładnie", "głupio", "smutno",
    "wesoło", "ciężko", "lekko", "łatwo", "trudno", "zimno", "ciepło", "gorąco",
    "późno", "często", "rzadko", "głośno", "cicho", "jasno", "ciemno", "dawno",
    "pewno", "prosto", "wprost", "pewnie", "oczywiście", "niestety", "wreszcie",
    "nareszcie", "przecież", "zresztą", "jednak", "natomiast", "dlatego", "skoro",
    "chociaż", "mimo", "około", "właśnie", "akurat", "dopiero", "również", "także",
    # Epicene / masculine-in-a / common feminine nouns that are not feminine predicate adjectives
    "idiota", "kaleka", "gaduła", "sierota", "niezdara", "oferma", "gapa",
    "fajtłapa", "kolega", "mężczyzna", "wojewoda", "dowódca", "kierowca",
    "zwycięzca", "zdrajca", "obrońca", "oprawca", "morderca", "zabójca",
    "sprawca", "twórca", "znawca", "doradca", "władca", "sędzia", "hrabia",
    "starosta", "artysta", "specjalista", "egoista", "optymista", "pesymista",
    "poeta", "patriota", "atleta", "chwila", "pora", "szkoda", "bieda", "cisza",
    "osoba", "kobieta", "dziewczyna", "siostra", "matka", "mama", "córka",
    "żona", "babcia", "ciocia", "pani", "królowa", "księżniczka", "dama",
    "klasa", "sprawa", "strona", "droga", "głowa", "ręka", "noga", "wina",
    "kara", "siła", "wola", "nadzieja", "szansa", "zguba", "bomba", "gwiazda",
    "legenda", "bestia", "ofiara", "istota", "maszyna", "tarcza", "bariera",
    "dupa", "cholera", "kurwa", "praca", "szkoła", "domy", "głowy", "ręce",
    "chłopak", "kobiety", "ludzie", "bracia", "rodzina", "grupa", "ekipa",
    "drużyna", "armia", "banda", "władza", "historia", "tajemnica", "prawda",
})
_MASC_ACC_ADJ_ENDINGS = (
    "nego", "tego", "łego", "rego", "wego", "sego", "zego", "bego", "pego",
    "mego", "dego", "cego", "kiego", "giego", "niego", "onego", "anego",
    "ętego", "utego", "itego", "ytego",
)
_FEM_ACC_ADJ_ENDINGS = (
    "ną", "tą", "łą", "rą", "wą", "są", "zą", "bą", "pą", "mą", "dą", "cą",
    "ką", "gą", "nią", "oną", "aną", "ętą", "utą", "itą", "ytą",
)
_ACC_NON_ADJ_STOPWORDS = frozenset({
    "niego", "czego", "tego", "którego", "niczego", "każdego", "innego",
    "sobą", "tobą", "mną", "nią", "którą", "swoją", "moją", "twoją", "naszą",
    "waszą", "osobą", "kobietą", "dziewczyną", "istotą", "bestią", "gwiazdą",
    "ofiarą", "legendą", "siostrą", "matką", "córką", "szansą", "nadzieją",
})


def _extract_2p_sg_gender_tokens(
    pl_text: str,
    protected_terms: Optional[Sequence[str]] = None,
) -> Tuple[Optional[str], Optional[str]]:
    """
    Extracts (masc_token, fem_token) for 2nd-person singular gendered forms in Polish text
    (past/conditional verbs, copula predicate adjectives/participles, and SSOT predicate nouns/vocatives),
    after stripping ASS tags and masking quotes. Excludes 2P plural forms (-liście/-łyście).
    """
    if not pl_text:
        return None, None
    no_tags = _strip_ass_blocks(pl_text).replace(r"\N", " ").replace(r"\n", " ")
    clean = re.sub(r"\s+", " ", _QUOTE_MASK_RE.sub(" ", no_tags)).strip()
    if not clean:
        return None, None

    masc_tok: Optional[str] = None
    fem_tok: Optional[str] = None

    m_mv = _2P_SG_MASC_VERB_RE.search(clean)
    if m_mv:
        w_mv = m_mv.group(1)
        if not w_mv.lower().endswith(("liście", "łyście")):
            masc_tok = w_mv

    m_fv = _2P_SG_FEM_VERB_RE.search(clean)
    if m_fv:
        w_fv = m_fv.group(1)
        if not w_fv.lower().endswith(("liście", "łyście")):
            fem_tok = w_fv

    for m_ca in _2P_NOM_COPULA_ADJ_RE.finditer(clean):
        w_ca = m_ca.group(1)
        w_low = w_ca.lower()
        if w_low in _COPULA_2P_NON_ADJ_STOPWORDS:
            continue
        if w_low.endswith(("liście", "łyście")):
            continue
        if w_low in _IRREG_MASC_PRED_ADJS or w_low.endswith(_MASC_NOM_ADJ_ENDINGS):
            if masc_tok is None:
                masc_tok = w_ca
        elif w_low in _IRREG_FEM_PRED_ADJS or w_low.endswith(_FEM_NOM_ADJ_ENDINGS):
            if fem_tok is None:
                fem_tok = w_ca

    for m_wa in _2P_WYGLADASZ_NA_ADJ_RE.finditer(clean):
        w_wa = m_wa.group(1)
        w_low = w_wa.lower()
        if w_low in _ACC_NON_ADJ_STOPWORDS:
            continue
        if w_low.endswith(_MASC_ACC_ADJ_ENDINGS):
            if masc_tok is None:
                masc_tok = w_wa
        elif w_low.endswith(_FEM_ACC_ADJ_ENDINGS):
            if fem_tok is None:
                fem_tok = w_wa

    if masc_tok is None:
        m_pn_f = _match_copula_predicate_noun_f2(clean, _COPULA_2P_PRED_F2_RE, _MASC_PRED_INST_F2, protected_terms=protected_terms)
        if m_pn_f:
            masc_tok = m_pn_f
    if fem_tok is None:
        f_pn_m = _match_copula_predicate_noun_f2(clean, _COPULA_2P_PRED_F2_RE, _FEM_PRED_INST_F2, protected_terms=protected_terms)
        if f_pn_m:
            fem_tok = f_pn_m
    if masc_tok is None:
        m_ve = _match_2p_vocative_epithet_f2(clean, _MASC_2P_VOCATIVE_EPITHETS_F2)
        if m_ve:
            masc_tok = m_ve
    if fem_tok is None:
        f_ve = _match_2p_vocative_epithet_f2(clean, _FEM_2P_VOCATIVE_EPITHETS_F2)
        if f_ve:
            fem_tok = f_ve

    return masc_tok, fem_tok


def _detect_intra_turn_2p_gender_drift(
    items: Sequence[Dict[str, Any]],
    protected_terms: Optional[Sequence[str]] = None,
) -> List[Dict[str, Any]]:
    """
    Standard 16.0a: Detects telemetry-independent 2nd-person singular gender drift
    (simultaneous masculine and feminine 2P forms) within a single uninterrupted turn
    of the same non-empty, non-generic speaker (adjacent gap <= 2500 ms, no intervening
    other speaker, and no explicit vocative switching addressee to another character).
    Returns RED flag dicts with code 'INTRA_TURN_2P_GENDER_DRIFT'.
    """
    flags: List[Dict[str, Any]] = []
    if not items:
        return flags

    turns: List[List[Dict[str, Any]]] = []
    cur_turn: List[Dict[str, Any]] = []
    cur_spk_norm = ""
    cur_last_end = -10**9

    def _flush_turn() -> None:
        nonlocal cur_turn, cur_spk_norm, cur_last_end
        if cur_turn:
            turns.append(cur_turn)
        cur_turn = []
        cur_spk_norm = ""
        cur_last_end = -10**9

    for pos, it in enumerate(items):
        if it.get("is_sign") or it.get("is_song"):
            continue
        if it.get("is_internal_monologue"):
            _flush_turn()
            continue

        raw_spk = str(it.get("speaker") or "").strip()
        spk_norm = _norm_actor_for_align(raw_spk)
        if not spk_norm or is_generic_actor_or_category(raw_spk):
            _flush_turn()
            continue

        s_ms = int(it.get("start_ms", 0) or 0)
        e_ms = int(it.get("end_ms", s_ms) or s_ms)
        pl_raw = str(it.get("pl") or "")
        pl_nq = _pure_onscreen_text(_QUOTE_MASK_RE.sub(" ", _strip_ass_blocks(pl_raw)))
        has_explicit_voc = bool(it.get("vocative_lock") or _has_singular_name_vocative(pl_nq))

        # Start new turn if speaker changed, gap > 2500 ms, or a subsequent line switches addressee by vocative
        if cur_turn and (spk_norm != cur_spk_norm or (s_ms - cur_last_end) > 2500 or has_explicit_voc):
            _flush_turn()

        cur_turn.append(
            {
                "pos": pos,
                "line_id": int(it.get("id", pos)),
                "ass_idx": int(it.get("ass_idx") or (int(it.get("id", pos)) + 1)),
                "speaker": raw_spk,
                "pl": pl_raw,
                "start_ms": s_ms,
                "end_ms": e_ms,
                "has_explicit_voc": has_explicit_voc,
            }
        )
        cur_spk_norm = spk_norm
        cur_last_end = max(cur_last_end, e_ms)

    _flush_turn()

    for turn in turns:
        masc_hits: List[Tuple[int, int, str]] = []
        fem_hits: List[Tuple[int, int, str]] = []
        for entry in turn:
            m_tok, f_tok = _extract_2p_sg_gender_tokens(entry["pl"], protected_terms=protected_terms)
            if m_tok:
                masc_hits.append((entry["line_id"], entry["ass_idx"], m_tok))
            if f_tok:
                fem_hits.append((entry["line_id"], entry["ass_idx"], f_tok))
        if masc_hits and fem_hits:
            # Skip single-line self-conflict only if the single line contains an explicit vocative switch inside itself
            if len(turn) == 1 and turn[0]["has_explicit_voc"]:
                continue
            involved_ass = sorted({x[1] for x in masc_hits} | {x[1] for x in fem_hits})
            ass_list_str = ", ".join(f"ASS#{a}" for a in involved_ass)
            rep_entry = turn[-1]
            spk_label = rep_entry["speaker"]
            m_sample = masc_hits[0][2]
            f_sample = fem_hits[0][2]
            rep_lid = max(x[0] for x in (masc_hits + fem_hits))
            rep_ass = max(involved_ass)
            flags.append(
                {
                    "code": "INTRA_TURN_2P_GENDER_DRIFT",
                    "line_id": rep_lid,
                    "ass_idx": rep_ass,
                    "snippet": f"{ass_list_str} ({spk_label}): M={m_sample!r} vs F={f_sample!r}",
                    "detail": (
                        f"Same speaker '{spk_label}' mixed masculine ({m_sample!r}) and feminine ({f_sample!r}) "
                        f"2nd-person singular forms within an uninterrupted turn ({ass_list_str})."
                    ),
                }
            )
    return flags


def _align_line_evolutions(
    pl_dialogues: List[pysubs2.SSAEvent],
    line_evolutions: Dict[int, Dict[str, Any]],
) -> Dict[int, Dict[str, Any]]:
    """Matches PL dialogue events to line_evolution records safely across clutter drops / sorting."""
    if not line_evolutions:
        return {}
    aligned: Dict[int, Dict[str, Any]] = {}
    used_le_ids: set = set()
    le_items = list(line_evolutions.items())

    # Pass 1: exact line_id match ONLY when text matches closely OR strict time+actor+track match
    for lid, ev in enumerate(pl_dialogues):
        if _is_vector_drawing_event(ev):
            continue
        le = line_evolutions.get(lid)
        if not le:
            continue
        ev_pure = _pure_onscreen_text(ev.text or "")
        le_pl_raw = str(le.get("linter_pl") or le.get("phase2_pl") or le.get("phase1_pl") or "")
        le_pure = _pure_onscreen_text(le_pl_raw)
        le_start = le.get("start_ms")
        le_end = le.get("end_ms")

        ev_act = _norm_actor_for_align(getattr(ev, "name", ""))
        le_act = _norm_actor_for_align(le.get("raw_actor") or le.get("actor"))
        actor_ok = (not ev_act) or (not le_act) or (ev_act == le_act)

        ev_track = _event_track_kind(getattr(ev, "style", ""), ev.text)
        le_style = le.get("style")
        track_ok = (
            (le_style is None and not re.search(r"\\an[789](?![0-9])", le_pl_raw))
            or (_event_track_kind(le_style, le_pl_raw) == ev_track)
        )

        text_ok = bool(
            ev_pure
            and le_pure
            and ev_pure == le_pure
            and actor_ok
            and (le_start is None or abs(int(le_start) - int(ev.start)) <= 5000)
        )
        start_ok = (le_start is None) or (abs(int(le_start) - int(ev.start)) <= 150)
        end_ok = (le_end is None) or (abs(int(le_end) - int(ev.end)) <= 250)
        strict_meta_ok = start_ok and end_ok and actor_ok and track_ok

        if text_ok or strict_meta_ok:
            aligned[lid] = le
            used_le_ids.add(lid)

    # Pass 2: 1:1 ranking for shifted/sorted lines via (not same_txt, not same_actor, not same_track, start_diff + end_diff)
    if len(aligned) < len(pl_dialogues):
        unused = [(k, v) for k, v in le_items if k not in used_le_ids]
        for lid, ev in enumerate(pl_dialogues):
            if lid in aligned or _is_vector_drawing_event(ev):
                continue
            ev_pure = _pure_onscreen_text(ev.text or "")
            ev_act = _norm_actor_for_align(getattr(ev, "name", ""))
            ev_track = _event_track_kind(getattr(ev, "style", ""), ev.text)

            best_idx: Optional[int] = None
            best_rank: Tuple[bool, bool, bool, int] = (True, True, True, 10**9)
            for k, le in unused:
                if k in used_le_ids:
                    continue
                le_start = le.get("start_ms")
                le_end = le.get("end_ms")
                start_diff = abs(int(le_start) - int(ev.start)) if le_start is not None else 10**6
                if le_start is not None and start_diff > 5000:
                    continue
                end_diff = abs(int(le_end) - int(ev.end)) if le_end is not None else 0

                le_pl_raw = str(le.get("linter_pl") or le.get("phase2_pl") or le.get("phase1_pl") or "")
                le_pure = _pure_onscreen_text(le_pl_raw)
                same_txt = bool(ev_pure and le_pure and ev_pure == le_pure)

                le_act = _norm_actor_for_align(le.get("raw_actor") or le.get("actor"))
                same_actor = (not ev_act) or (not le_act) or (ev_act == le_act)

                le_style = le.get("style")
                same_track = (
                    (le_style is None and not re.search(r"\\an[789](?![0-9])", le_pl_raw))
                    or (_event_track_kind(le_style, le_pl_raw) == ev_track)
                )

                # Prevent matching completely unrelated synthetic events when neither text nor actor/proximity aligns
                if (not same_txt) and (not same_actor) and start_diff > 800:
                    continue
                if (not same_txt) and start_diff > 1500:
                    continue

                rank = (not same_txt, not same_actor, not same_track, start_diff + end_diff)
                if rank < best_rank:
                    best_rank = rank
                    best_idx = k
            if best_idx is not None:
                aligned[lid] = line_evolutions[best_idx]
                used_le_ids.add(best_idx)

    return aligned


def _extract_vector_payload(text: Optional[str]) -> str:
    raw = str(text or "")
    m_start = re.search(r"\{[^}]*\\p[1-9]\d*(?=[\\}])[^}]*\}", raw)
    start = m_start.end() if m_start else 0
    m_end = re.search(r"\{[^}]*\\p0(?=[\\}])[^}]*\}", raw[start:])
    end = (start + m_end.start()) if m_end else len(raw)
    return raw[start:end]


def _normalize_vector_payload(text: Optional[str]) -> str:
    payload = _extract_vector_payload(text)
    cleaned = payload.replace(r"\N", " ").replace(r"\n", " ").replace(r"\h", " ")
    return re.sub(r"\s+", " ", cleaned).strip().lower()


def _has_p0_closer(text: Optional[str]) -> bool:
    return bool(text and re.search(r"\{[^}]*\\p0(?=[\\}])[^}]*\}", str(text)))


def _vector_identity(ev: Any) -> Tuple[int, str, str]:
    return (
        int(getattr(ev, "layer", 0) or 0),
        str(getattr(ev, "style", "") or ""),
        str(getattr(ev, "name", "") or ""),
    )


def _check_vector_drawing_integrity(
    pl_dialogues: List[pysubs2.SSAEvent],
    en_dialogues: Optional[List[pysubs2.SSAEvent]] = None,
) -> List[Dict[str, Any]]:
    """
    OBS-48 (Standard 12.3.2): Deterministic RED verification for ASS \\p[1-9] vector drawings.
    Runs before sign/song skipping so corrupted vectors are never silently masked.
    """
    flags: List[Dict[str, Any]] = []
    reported_pl_indices: set = set()

    # Control A: standalone check on pl_dialogues (line breaks inside vector coordinates payload)
    for pl_idx, pl_ev in enumerate(pl_dialogues):
        pl_txt = getattr(pl_ev, "text", "") or ""
        if not is_ass_vector_drawing(pl_txt):
            continue
        vec_payload = _extract_vector_payload(pl_txt)
        if r"\N" in vec_payload or r"\n" in vec_payload or "\n" in vec_payload or "\r" in vec_payload:
            ass_idx = pl_idx + 1
            reason = "line_break_in_vector_payload"
            flags.append(
                {
                    "code": "VECTOR_DRAWING_CORRUPTED",
                    "line_id": pl_idx,
                    "ass_idx": ass_idx,
                    "snippet": f"ASS#{ass_idx} ({reason}): {_snippet(pl_txt, 85)}",
                    "detail": f"ASS vector drawing ASS#{ass_idx} corrupted ({reason}).",
                }
            )
            reported_pl_indices.add(pl_idx)

    # Control B: 1:1 pairing against en_dialogues (index + mandatory fallback when reordered or count differs)
    if en_dialogues:
        en_vecs = [
            (en_idx, en_ev)
            for en_idx, en_ev in enumerate(en_dialogues)
            if is_ass_vector_drawing(getattr(en_ev, "text", ""))
        ]
        pl_vecs = [
            (pl_idx, pl_ev)
            for pl_idx, pl_ev in enumerate(pl_dialogues)
            if is_ass_vector_drawing(getattr(pl_ev, "text", ""))
        ]
        assigned_en_to_pl: Dict[int, Optional[int]] = {}
        used_pl_indices: set = set()

        # Pass 1: exact 1:1 index alignment when line counts match and timestamp delta <= 500 ms
        if len(pl_dialogues) == len(en_dialogues):
            for en_idx, en_ev in en_vecs:
                pl_ev = pl_dialogues[en_idx]
                if (
                    en_idx not in used_pl_indices
                    and is_ass_vector_drawing(getattr(pl_ev, "text", ""))
                    and _vector_identity(pl_ev) == _vector_identity(en_ev)
                    and abs(int(getattr(pl_ev, "start", 0) or 0) - int(getattr(en_ev, "start", 0) or 0)) <= 500
                ):
                    assigned_en_to_pl[en_idx] = en_idx
                    used_pl_indices.add(en_idx)

        # Pass 2: mandatory fallback for unequal counts or reordered events
        fallback_cands: List[Tuple[Tuple[int, int, int], int, int]] = []
        for en_idx, en_ev in en_vecs:
            if en_idx in assigned_en_to_pl:
                continue
            en_id = _vector_identity(en_ev)
            en_norm = _normalize_vector_payload(getattr(en_ev, "text", ""))
            en_start = int(getattr(en_ev, "start", 0) or 0)
            en_end = int(getattr(en_ev, "end", 0) or 0)
            for pl_idx, pl_ev in pl_vecs:
                if pl_idx in used_pl_indices or _vector_identity(pl_ev) != en_id:
                    continue
                pl_norm = _normalize_vector_payload(getattr(pl_ev, "text", ""))
                pl_start = int(getattr(pl_ev, "start", 0) or 0)
                pl_end = int(getattr(pl_ev, "end", 0) or 0)
                exact_payload = bool(pl_norm and en_norm and pl_norm == en_norm)
                prefix_len = min(12, len(en_norm), len(pl_norm))
                prefix_match = bool(
                    prefix_len >= 6
                    and (pl_norm.startswith(en_norm[:prefix_len]) or en_norm.startswith(pl_norm[:prefix_len]))
                )
                ts_diff = abs(pl_start - en_start) + abs(pl_end - en_end)
                if abs(pl_start - en_start) > 5000:
                    continue
                if not (exact_payload or prefix_match or ts_diff <= 5000):
                    continue
                tier = 0 if exact_payload else (1 if prefix_match else 2)
                fallback_cands.append(((tier, ts_diff, pl_idx), en_idx, pl_idx))

        fallback_cands.sort(key=lambda item: item[0])
        for _score, en_idx, pl_idx in fallback_cands:
            if en_idx in assigned_en_to_pl or pl_idx in used_pl_indices:
                continue
            assigned_en_to_pl[en_idx] = pl_idx
            used_pl_indices.add(pl_idx)

        # Pass 3: emit Control B diagnostics
        for en_idx, en_ev in en_vecs:
            pl_idx = assigned_en_to_pl.get(en_idx)
            en_txt = getattr(en_ev, "text", "") or ""
            if pl_idx is None:
                ass_idx = en_idx + 1
                reason = "vector_drawing_missing"
                flags.append(
                    {
                        "code": "VECTOR_DRAWING_CORRUPTED",
                        "line_id": en_idx,
                        "ass_idx": ass_idx,
                        "snippet": f"ASS#{ass_idx} ({reason}): {_snippet(en_txt, 85)}",
                        "detail": f"ASS vector drawing EN ASS#{ass_idx} missing in output ({reason}).",
                    }
                )
                continue

            if pl_idx in reported_pl_indices:
                continue

            pl_ev = pl_dialogues[pl_idx]
            pl_txt = getattr(pl_ev, "text", "") or ""
            if pl_txt != en_txt:
                ass_idx = pl_idx + 1
                pl_payload = _extract_vector_payload(pl_txt)
                if _has_p0_closer(en_txt) and not _has_p0_closer(pl_txt):
                    reason = "missing_p0_closer"
                elif r"\N" in pl_payload or r"\n" in pl_payload or "\n" in pl_payload or "\r" in pl_payload:
                    reason = "line_break_in_vector_payload"
                else:
                    reason = "vector_text_mutated"
                flags.append(
                    {
                        "code": "VECTOR_DRAWING_CORRUPTED",
                        "line_id": pl_idx,
                        "ass_idx": ass_idx,
                        "snippet": f"ASS#{ass_idx} ({reason}): {_snippet(pl_txt, 85)}",
                        "detail": f"ASS vector drawing ASS#{ass_idx} mutated vs EN ({reason}).",
                    }
                )
                reported_pl_indices.add(pl_idx)

    flags.sort(key=lambda f: (int(f.get("ass_idx") or 0), int(f.get("line_id") or 0)))
    return flags


def _is_full_sentence_end(text: str) -> bool:
    clean = _ASS_BLOCK_RE.sub("", text or "").replace(r"\N", " ").replace(r"\n", " ").replace(r"\h", " ").strip()
    if not clean:
        return False
    stripped = clean.rstrip(" \"'»”)]")
    if not stripped or stripped.endswith("…") or stripped.endswith(".."):
        return False
    if stripped.endswith(("!", "?")):
        return True
    if stripped.endswith(".") and not _POLISH_SENTENCE_END_ABBREV_RE.search(stripped):
        return True
    return False


def _classify_dialogue_track(style: str, text: str = "") -> str:
    st_low = (style or "").lower()
    if "top" in st_low or bool(re.search(r"\\an[789](?![0-9])", text or "")):
        return "top"
    return "bottom"


def _strip_ass_blocks(text: str) -> str:
    return _ASS_BLOCK_RE.sub("", text or "")


def _pure_onscreen_text(text: str) -> str:
    cleaned = _strip_ass_blocks(text)
    cleaned = cleaned.replace(r"\N", " ").replace(r"\n", " ").replace(r"\h", " ")
    return re.sub(r"\s+", " ", cleaned).strip()


def _snippet(text: str, limit: int = 120) -> str:
    s = re.sub(r"\s+", " ", (text or "").strip())
    return s if len(s) <= limit else s[: limit - 3] + "..."


_SONG_ACTOR_GATE_RE = re.compile(
    r"(?:^|[\s_\-\(\)\[\]])(?:op\d*|ed\d*|opening|ending|song|songs|lyrics?|insert(?:[\s_-]+song)?|karaoke|romaji|theme)(?:$|[\s_\-\(\)\[\]])",
    re.IGNORECASE,
)
_SONG_STYLE_GATE_RE = re.compile(
    r"(?:^|[\s_\-\(\)\[\]])(?:op\d*|ed\d*)(?:$|[\s_\-\(\)\[\]])"
    r"|(?:^|[\s_\-\(\)\[\]])(?!(?:open|eden)(?:$|[\s_\-\(\)\[\]]))"
    r"(?:op|ed)\d*(?:en|pl|jp|jpn|eng|pol|rom|romaji|kanji|kara|karaoke|sub|tl|lyrics?)\d*(?:$|[\s_\-\(\)\[\]])"
    r"|(?:opening|ending|song|lyrics?|insert|karaoke)",
    re.IGNORECASE,
)


def _is_song_event(ev: pysubs2.SSAEvent, le_entry: Optional[Dict[str, Any]]) -> bool:
    """Returns True when event is explicitly a song / OP / ED lyric line."""
    if le_entry is not None and le_entry.get("is_song"):
        return True
    actor_raw = (getattr(ev, "name", "") or "").strip()
    if actor_raw and _SONG_ACTOR_GATE_RE.search(actor_raw):
        return True
    style_low = (getattr(ev, "style", "") or "").strip().lower()
    if style_low and _SONG_STYLE_GATE_RE.search(style_low):
        return True
    return False


def _is_sign_or_song_event(ev: pysubs2.SSAEvent, le_entry: Optional[Dict[str, Any]]) -> bool:
    if _is_vector_drawing_event(ev):
        return True
    actor_raw = (getattr(ev, "name", "") or "").strip()
    if actor_raw and _SONG_ACTOR_GATE_RE.search(actor_raw):
        return True
    if le_entry is not None:
        if le_entry.get("is_sign") or le_entry.get("is_song"):
            return True
        if "is_sign" in le_entry or "is_song" in le_entry:
            return False
    style_low = (getattr(ev, "style", "") or "").lower()
    if any(k in style_low for k in ("sign", "title", "caption", "op", "ed", "song", "karaoke", "lyric", "on-screen")):
        return True
    raw = ev.text or ""
    if re.search(r"\\(?:pos|move|clip|iclip|org|fad|t)\(", raw) or bool(re.search(r"\{[^}]*\\p[1-9]\d*(?=[\\}])", raw)):
        return True
    if le_entry is None and re.search(r"\\an[135789](?![0-9])", raw):
        pure_caps = _pure_onscreen_text(raw)
        alpha_chars = re.findall(r"[A-Za-zĄĆĘŁŃÓŚŹŻąćęłńóśźż]", pure_caps)
        if len(alpha_chars) >= 4 and not any(c.islower() for c in pure_caps):
            return True
    return False


def _load_events_jsonl(events_path: Path) -> List[Dict[str, Any]]:
    records: List[Dict[str, Any]] = []
    with events_path.open("r", encoding="utf-8") as fh:
        for raw_line in fh:
            line = raw_line.strip()
            if not line:
                continue
            records.append(json.loads(line))
    return records


def _extract_f0_hz(tag_str: str) -> Optional[float]:
    if not tag_str:
        return None
    m = _HZ_RE.search(str(tag_str))
    if m:
        try:
            return float(m.group(1))
        except ValueError:
            return None
    return None


def evaluate_episode_e1(
    events_path: Union[str, Path],
    pl_path: Union[str, Path],
    en_path: Union[str, Path],
    overrides_dir: Optional[Union[str, Path]] = None,
    prev_en_path: Optional[Union[str, Path]] = None,
    prev_pl_path: Optional[Union[str, Path]] = None,
) -> Dict[str, Any]:
    """
    Runs deterministic 5-layer E1 verification over episode logs and subtitle tracks.
    Returns structured status ('GREEN' | 'AMBER-SPOT' | 'RED'), exit_code (0 | 2 | 1),
    red_flags, amber_flags, metrics, and human-readable summary.
    """
    ev_p = Path(events_path)
    pl_p = Path(pl_path)
    en_p = Path(en_path)

    events = _load_events_jsonl(ev_p)
    subs_pl = pysubs2.load(str(pl_p), encoding="utf-8")
    subs_en = pysubs2.load(str(en_p), encoding="utf-8")

    pl_dialogues = [ev for ev in subs_pl if not ev.is_comment]
    en_dialogues = [ev for ev in subs_en if not ev.is_comment]

    red_flags: List[Dict[str, Any]] = []
    amber_flags: List[Dict[str, Any]] = []
    info_flags: List[Dict[str, Any]] = []

    initialized_hydrogen = False
    flash_batches: List[Tuple[str, Any, str]] = []
    profiler_genders: Dict[str, Tuple[str, str]] = {}
    bible_genders: Dict[str, Tuple[str, str]] = {}
    bible_verified_p0_keys: set = set()
    bible_records: Dict[str, Dict[str, Any]] = {}
    bible_declensions: Dict[str, Any] = {}
    bible_alias_p0_gender: Dict[str, str] = {}
    bible_alias_gender_set: Dict[str, set] = {}
    raw_bible_relations: Dict[str, Any] = {}
    dramatic_sequences: List[Dict[str, Any]] = []
    locked_verbatim_catchphrases: set = set()
    protected_honorific_phrases: set = set()
    anonymous_ratio: Optional[float] = None
    cli_init_subs_file: str = ""
    cli_keep_honorifics: Optional[bool] = None
    cli_use_whisper: Optional[bool] = None
    cli_video_path: str = ""
    bible_summary_slug: str = ""
    meta_clean_slug: str = ""
    g2_srt_dups_merged: int = 0
    f0_by_batch_local: Dict[Tuple[Any, str], float] = {}
    line_evolutions: Dict[int, Dict[str, Any]] = {}
    f1_total_batches = 0
    f1_flex_batches = 0
    f2_total_batches = 0
    f2_flex_batches = 0
    retry_count = 0
    pricing_net_pln: Optional[float] = None
    pricing_savings_ratio: Optional[float] = None
    sign_detector_added_count: int = 0
    scene_discourse_turns_raw: List[Any] = []
    scene_boundaries_ms: List[int] = []
    subsystem_health_payload: Optional[Dict[str, Any]] = None
    degradation_warnings: List[Dict[str, Any]] = []
    acoustics_whisper_non_empty_count: int = 0
    batch_scene_diag: Dict[Any, str] = {}
    cs_covered_orig_ids: set = set()
    cs_covered_batch_locals: set = set()
    profiler_glossary_entries: List[Tuple[str, str]] = []
    profiler_domain_expertise: str = ""
    profiler_danger_lines: List[str] = []
    profiler_glossary_provenance: Dict[str, str] = {}
    series_bible_locked_glossary: Dict[str, str] = {}
    series_bible_glossary_provenance: Dict[str, str] = {}

    for rec in events:
        stage = rec.get("stage", "")
        payload = rec.get("payload") or {}
        if stage == "cli_init":
            paths_p = payload.get("paths") or {}
            cli_args_p = payload.get("cli_args") or {}
            cli_init_subs_file = str(paths_p.get("subs_file") or cli_args_p.get("subs_path") or "")
            cli_video_path = str(paths_p.get("video_path") or cli_args_p.get("video_path") or "").strip()
            if "use_whisper" in cli_args_p and isinstance(cli_args_p.get("use_whisper"), bool):
                cli_use_whisper = bool(cli_args_p.get("use_whisper"))
            if "keep_honorifics" in cli_args_p and isinstance(cli_args_p.get("keep_honorifics"), bool):
                cli_keep_honorifics = bool(cli_args_p.get("keep_honorifics"))
            models_dict = payload.get("models") or {}
            model_vals = " ".join(str(v).lower() for v in models_dict.values()) if isinstance(models_dict, dict) else str(models_dict).lower()
            if any(tok in model_vals for tok in ("hydrogen", "gemini-4-hydrogen", "helium", "gemini-4-helium")):
                initialized_hydrogen = True
        elif stage == "subsystem_health":
            if isinstance(payload, dict):
                subsystem_health_payload = dict(payload)
        elif stage == "degradation_warning":
            if isinstance(payload, dict):
                degradation_warnings.append(dict(payload))
        elif stage in ("ingestion", "g2_srt"):
            if payload.get("srt_dups_merged"):
                try:
                    g2_srt_dups_merged = max(g2_srt_dups_merged, int(payload.get("srt_dups_merged") or 0))
                except (TypeError, ValueError):
                    pass
        elif stage in ("phase1_batch", "phase2_verifier"):
            tu = payload.get("token_usage") or {}
            tier_val = str(tu.get("response_service_tier_header") or tu.get("service_tier") or "").strip().lower()
            if stage == "phase1_batch":
                f1_total_batches += 1
                if tier_val == "flex":
                    f1_flex_batches += 1
                raw_resp_p1 = payload.get("raw_response")
                if isinstance(raw_resp_p1, dict):
                    sd_p1 = raw_resp_p1.get("scene_diagnosis")
                    if isinstance(sd_p1, dict):
                        sd_txt = " ".join(str(v).strip() for v in sd_p1.values() if v and str(v).strip())
                    elif isinstance(sd_p1, str):
                        sd_txt = sd_p1.strip()
                    else:
                        sd_txt = ""
                    if sd_txt:
                        bid_p1 = payload.get("batch_id", rec.get("batch_id"))
                        batch_scene_diag[bid_p1] = sd_txt
                _bid_cs = payload.get("batch_id", rec.get("batch_id"))
                _csm_p1 = payload.get("contact_sheet_manifest")
                if isinstance(_csm_p1, list):
                    for _tile_p1 in _csm_p1:
                        if not isinstance(_tile_p1, dict):
                            continue
                        if _tile_p1.get("orig_idx") is not None:
                            try:
                                cs_covered_orig_ids.add(int(_tile_p1["orig_idx"]))
                            except (TypeError, ValueError):
                                pass
                        if _bid_cs is not None and _tile_p1.get("local_id") is not None:
                            try:
                                cs_covered_batch_locals.add((_bid_cs, int(_tile_p1["local_id"])))
                            except (TypeError, ValueError):
                                pass
            else:
                f2_total_batches += 1
                if tier_val == "flex":
                    f2_flex_batches += 1
            model_name = str(tu.get("model") or payload.get("model") or "").strip()
            if model_name:
                if "hydrogen" in model_name.lower() or "helium" in model_name.lower():
                    initialized_hydrogen = True
                if "flash" in model_name.lower():
                    flash_batches.append((stage, payload.get("batch_id", rec.get("batch_id")), model_name))
        elif stage == "retry":
            retry_count += 1
        elif stage == "quality_gate_pricing":
            ps = payload.get("pricing_summary") or {}
            if isinstance(ps, dict):
                if ps.get("net_pln") is not None:
                    try:
                        pricing_net_pln = float(ps.get("net_pln"))
                    except (TypeError, ValueError):
                        pass
                if ps.get("savings_ratio") is not None:
                    try:
                        pricing_savings_ratio = float(ps.get("savings_ratio"))
                    except (TypeError, ValueError):
                        pass
            sde = payload.get("sign_detector_events") or []
            if isinstance(sde, list):
                sign_detector_added_count += sum(
                    1 for x in sde if isinstance(x, dict) and str(x.get("text") or "").strip()
                )
        elif stage == "profile_prepass":
            prof_p = payload.get("profile") if isinstance(payload.get("profile"), dict) else {}
            if isinstance(payload.get("glossary_provenance"), dict):
                profiler_glossary_provenance.update(
                    {str(k): str(v) for k, v in payload["glossary_provenance"].items() if k and v}
                )
            dossiers = prof_p.get("character_dossiers") or []
            for item in dossiers:
                if not isinstance(item, dict):
                    continue
                name = str(item.get("name") or "").strip()
                gen = str(item.get("gender") or "").strip().upper()
                if name and gen in ("MALE", "FEMALE"):
                    profiler_genders[name.lower()] = (name, gen)
            raw_p_gloss = prof_p.get("glossary") or []
            if isinstance(raw_p_gloss, list):
                for g_it in raw_p_gloss:
                    if isinstance(g_it, dict):
                        te = str(g_it.get("term_en") or "").strip()
                        tp = str(g_it.get("translation_pl") or "").strip()
                        if te and tp:
                            profiler_glossary_entries.append((te, tp))
            elif isinstance(raw_p_gloss, dict):
                for te, tp in raw_p_gloss.items():
                    if str(te).strip() and str(tp).strip():
                        profiler_glossary_entries.append((str(te).strip(), str(tp).strip()))
            dom_exp = prof_p.get("domain_expertise")
            if isinstance(dom_exp, str) and dom_exp.strip():
                profiler_domain_expertise = dom_exp.strip()
            elif isinstance(dom_exp, list):
                profiler_domain_expertise = " ".join(str(x).strip() for x in dom_exp if x)
            for dl_item in prof_p.get("danger_lines_prescan") or []:
                if isinstance(dl_item, str) and dl_item.strip():
                    profiler_danger_lines.append(dl_item.strip())
                elif isinstance(dl_item, dict):
                    flat_dl = " ".join(str(v).strip() for v in dl_item.values() if v and str(v).strip())
                    if flat_dl:
                        profiler_danger_lines.append(flat_dl)
            for seq in prof_p.get("dramatic_sequences") or []:
                if not isinstance(seq, dict):
                    continue
                rng = _parse_sequence_time_range(seq.get("time_range"))
                if rng is not None:
                    seq_copy = dict(seq)
                    seq_copy["_range_ms"] = rng
                    dramatic_sequences.append(seq_copy)
            for cp_item in prof_p.get("character_catchphrases") or []:
                if not isinstance(cp_item, dict):
                    continue
                orig_raw = str(cp_item.get("original_phrase") or "").strip()
                canon_raw = str(cp_item.get("canonical_pl") or "").strip()
                orig_p = _normalize_catchphrase_key(orig_raw)
                canon_p = _normalize_catchphrase_key(canon_raw)
                if orig_p and canon_p and orig_p == canon_p and len(orig_p) >= 5:
                    locked_verbatim_catchphrases.add(orig_p)
                if len(orig_raw) >= 3:
                    protected_honorific_phrases.add(orig_raw.lower())
                if len(canon_raw) >= 3:
                    protected_honorific_phrases.add(canon_raw.lower())
        elif stage == "metadata":
            _cs = str(payload.get("clean_slug") or payload.get("slug") or "").strip()
            if _cs and not meta_clean_slug:
                meta_clean_slug = _cs
        elif stage == "series_bible":
            if isinstance(payload.get("locked_glossary"), dict):
                series_bible_locked_glossary.update(
                    {str(k): str(v) for k, v in payload["locked_glossary"].items() if k and v}
                )
            if isinstance(payload.get("glossary_provenance"), dict):
                series_bible_glossary_provenance.update(
                    {str(k): str(v) for k, v in payload["glossary_provenance"].items() if k and v}
                )
            _bsum = payload.get("bible_summary") or {}
            if isinstance(_bsum, dict):
                _bslug = str(_bsum.get("slug") or "").strip()
                if _bslug and not bible_summary_slug:
                    bible_summary_slug = _bslug
            reg = payload.get("character_registry") or {}
            if isinstance(reg, dict):
                _e1_non_p0_sources = frozenset({
                    "whisper_audio",
                    "f0_audio",
                    "profiler_inference",
                    "whisper",
                    "lexical_role",
                    "gemini_parametric",
                    "declension_inference",
                    "relation_inference",
                    "contradicted_by_en_script",
                })
                _e1_audio_desc_re = re.compile(
                    r"(?:zweryfikowano\s+z\s+audio|audio\s+seiy[uū]|whisper|f0_audio)",
                    re.IGNORECASE,
                )
                _e1_non_var_p0_al: Dict[str, str] = {}
                for char_name, char_data in reg.items():
                    if not isinstance(char_data, dict):
                        continue
                    cname = str(char_name).strip()
                    gen = str(char_data.get("gender") or "").strip().upper()
                    bible_records[cname.lower()] = char_data
                    _prov_src = str(char_data.get("gender_source") or char_data.get("source") or "").strip().lower()
                    _prov_desc = str(char_data.get("description") or "")
                    _is_heur_prov = (_prov_src in _e1_non_p0_sources) or bool(_e1_audio_desc_re.search(_prov_desc))
                    is_p0_rec = ((char_data.get("priority") == "P0") or bool(char_data.get("has_verified_gender"))) and not _is_heur_prov
                    _c_toks = cname.split()
                    _is_age_var_c = (len(_c_toks) >= 2 and _c_toks[0].lower() in _AGE_VARIANT_PREFIXES)
                    if cname and gen in ("MALE", "FEMALE"):
                        bible_genders[cname.lower()] = (cname, gen)
                        bible_alias_gender_set.setdefault(cname.lower(), set()).add(gen)
                        for al in char_data.get("aliases") or []:
                            al_str = str(al).strip().lower()
                            if al_str:
                                if _is_age_var_c and al_str != cname.lower():
                                    continue
                                bible_alias_gender_set.setdefault(al_str, set()).add(gen)
                        if is_p0_rec:
                            bible_verified_p0_keys.add(cname.lower())
                            bible_alias_p0_gender[cname.lower()] = gen
                            if not _is_age_var_c:
                                _e1_non_var_p0_al[cname.lower()] = gen
                            for al in char_data.get("aliases") or []:
                                al_str = str(al).strip().lower()
                                if al_str:
                                    if _is_age_var_c and al_str != cname.lower():
                                        continue
                                    bible_alias_p0_gender[al_str] = gen
                                    if not _is_age_var_c:
                                        _e1_non_var_p0_al[al_str] = gen
                for _nv_al, _nv_g in _e1_non_var_p0_al.items():
                    bible_alias_p0_gender[_nv_al] = _nv_g
            rels_raw = payload.get("relations") or {}
            if isinstance(rels_raw, dict):
                raw_bible_relations.update(rels_raw)
            decls_raw = payload.get("declensions") or {}
            if isinstance(decls_raw, dict):
                for _dk, _dv in decls_raw.items():
                    if _dk and isinstance(_dv, dict):
                        bible_declensions[str(_dk).strip()] = _dv
        elif stage == "scene_discourse":
            sd_sum = payload.get("episode_scene_genders_summary") or {}
            if "anonymous_ratio" in sd_sum and sd_sum["anonymous_ratio"] is not None:
                anonymous_ratio = float(sd_sum["anonymous_ratio"])
            turns_raw = payload.get("turns") or []
            if isinstance(turns_raw, list):
                scene_discourse_turns_raw.extend(turns_raw)
            bounds_raw = payload.get("scene_boundaries") or []
            if isinstance(bounds_raw, list):
                for b_val in bounds_raw:
                    try:
                        scene_boundaries_ms.append(int(b_val))
                    except (TypeError, ValueError):
                        pass
        elif stage == "acoustics_whisper":
            bid = payload.get("batch_id", rec.get("batch_id"))
            speaker_tags = (payload.get("f0_metrics") or {}).get("speaker_tags") or {}
            if isinstance(speaker_tags, dict):
                for loc_id, tag_val in speaker_tags.items():
                    hz = _extract_f0_hz(str(tag_val))
                    if hz is not None:
                        f0_by_batch_local[(bid, str(loc_id))] = hz
            w_res_raw = payload.get("whisper_results") or {}
            if isinstance(w_res_raw, dict):
                for _wk, _wv in w_res_raw.items():
                    _ws = _wv.get("text", "") if isinstance(_wv, dict) else str(_wv or "")
                    if _ws.strip():
                        acoustics_whisper_non_empty_count += 1
        elif stage == "line_evolution":
            lid = payload.get("line_id", rec.get("line_id"))
            if lid is not None:
                try:
                    line_evolutions[int(lid)] = payload
                except (TypeError, ValueError):
                    pass

    if scene_boundaries_ms:
        scene_boundaries_ms = sorted(set(scene_boundaries_ms))

    dropped_clutter_count = 0
    for le in line_evolutions.values():
        if not bool(le.get("is_sign")) and not bool(le.get("is_song")):
            orig_en_txt = str(le.get("en_text") or "")
            tr_pl_txt = str(le.get("linter_pl") or le.get("phase2_pl") or le.get("phase1_pl") or "")
            if _is_isolated_paralinguistic_clutter(orig_en_txt, tr_pl_txt, is_sign=False):
                dropped_clutter_count += 1

    sd_turn_slots = _parse_scene_discourse_turn_slots(scene_discourse_turns_raw)
    sd_turn_by_lid: Dict[int, Dict[str, Any]] = {}
    if sd_turn_slots:
        explicit_mapped = False
        for sl in sd_turn_slots:
            if sl.get("line_id") is not None:
                try:
                    sd_turn_by_lid[int(sl["line_id"])] = sl
                    explicit_mapped = True
                except (TypeError, ValueError):
                    pass
        if not explicit_mapped:
            sorted_le_lids = sorted(line_evolutions.keys())
            if sorted_le_lids and len(sd_turn_slots) == len(sorted_le_lids):
                for lid_k, sl in zip(sorted_le_lids, sd_turn_slots):
                    sd_turn_by_lid[lid_k] = sl
            elif pl_dialogues and len(sd_turn_slots) == len(pl_dialogues):
                for idx_k, sl in enumerate(sd_turn_slots):
                    sd_turn_by_lid[idx_k] = sl
            elif sorted_le_lids:
                for pos_k, lid_k in enumerate(sorted_le_lids):
                    if pos_k < len(sd_turn_slots):
                        sd_turn_by_lid[lid_k] = sd_turn_slots[pos_k]

    srt_split_extra = 0
    srt_dedup_extra = g2_srt_dups_merged
    if en_p.suffix.lower() == ".srt":
        for en_ev in en_dialogues:
            raw_en_ev = en_ev.text or ""
            parts = [
                re.sub(r"</?[^>]+>", "", p).strip()
                for p in re.split(r"\\[Nnh]|\r?\n", raw_en_ev)
                if re.sub(r"</?[^>]+>", "", p).strip()
            ]
            if len(parts) >= 2:
                sign_parts = []
                for p_part in parts:
                    clean_p = _strip_ass_blocks(p_part).strip()
                    letters_p = re.findall(r"[A-Za-zĄĆĘŁŃÓŚŹŻąćęłńóśźż]", clean_p)
                    has_low_p = any(c.islower() for c in clean_p)
                    is_sp = (len(letters_p) >= 4 and not has_low_p) or (
                        clean_p.startswith("[") and clean_p.endswith("]") and not has_low_p
                    )
                    sign_parts.append(is_sp)
                if any(sign_parts) and not all(sign_parts):
                    srt_split_extra += len(parts) - 1
        if srt_dedup_extra == 0:
            try:
                from extract import merge_adjacent_duplicate_srt_dialogues
                from translator import segment_hybrid_events
                seg_en = segment_hybrid_events(list(en_dialogues))
                _, srt_dedup_extra = merge_adjacent_duplicate_srt_dialogues(seg_en)
            except Exception:
                srt_dedup_extra = 0

    # RED 1: LINE_COUNT_MISMATCH
    expected_pl_base = len(en_dialogues) + srt_split_extra
    expected_pl_count = expected_pl_base - dropped_clutter_count
    valid_expected_counts = {expected_pl_base, expected_pl_count}
    if srt_dedup_extra > 0:
        valid_expected_counts.add(expected_pl_base - srt_dedup_extra)
        valid_expected_counts.add(expected_pl_count - srt_dedup_extra)
    if sign_detector_added_count > 0:
        for _base_cnt in list(valid_expected_counts):
            valid_expected_counts.add(_base_cnt + sign_detector_added_count)
    is_count_ok = len(pl_dialogues) in valid_expected_counts
    if not is_count_ok:
        _sd_snip = f", sign_detector={sign_detector_added_count}" if sign_detector_added_count > 0 else ""
        red_flags.append(
            {
                "code": "LINE_COUNT_MISMATCH",
                "line_id": None,
                "ass_idx": None,
                "snippet": f"PL={len(pl_dialogues)} vs EN={len(en_dialogues)} (clutter_dropped={dropped_clutter_count}, srt_split={srt_split_extra}{_sd_snip})",
                "detail": (
                    f"Dialogue event count mismatch between PL ({len(pl_dialogues)}) and "
                    f"EN ({len(en_dialogues)}, expected={expected_pl_count + sign_detector_added_count} after clutter_dropped={dropped_clutter_count}, srt_split={srt_split_extra}{_sd_snip})."
                ),
            }
        )

    # RED 3: FLASH_FALLBACK
    if initialized_hydrogen and flash_batches:
        for stage_name, bid, model_name in flash_batches:
            red_flags.append(
                {
                    "code": "FLASH_FALLBACK",
                    "line_id": None,
                    "ass_idx": None,
                    "snippet": f"{stage_name} batch={bid} model={model_name}",
                    "detail": f"Unexpected Flash model '{model_name}' used during {stage_name} after Hydrogen initialization.",
                }
            )

    # RED 4 / AMBER / INFO (Standard 14.x-0j-4): ANONYMOUS RATIO
    en_has_any_actor = any(bool((getattr(ev_e, "name", "") or "").strip()) for ev_e in en_dialogues)
    le_has_any_raw_actor = any(bool(str(le.get("raw_actor") or "").strip()) for le in line_evolutions.values())
    is_srt_source_ext = (
        en_p.suffix.lower() == ".srt"
        or cli_init_subs_file.lower().endswith(".srt")
    )
    is_no_actor_source_track = (
        bool(en_dialogues)
        and not en_has_any_actor
        and (is_srt_source_ext or (bool(line_evolutions) and not le_has_any_raw_actor))
    )
    if anonymous_ratio is not None:
        if is_no_actor_source_track and anonymous_ratio >= 0.9999:
            info_flags.append(
                {
                    "code": "SRT_NO_ACTOR_TRACK",
                    "line_id": None,
                    "ass_idx": None,
                    "snippet": f"anonymous_ratio={anonymous_ratio:.4f} (source track without actor column)",
                    "detail": (
                        f"Source subtitle track has no actor column (anonymous_ratio={anonymous_ratio:.2%}); "
                        "downgraded from HIGH_ANONYMOUS_RATIO to informational notice."
                    ),
                }
            )
        elif anonymous_ratio >= 0.50:
            red_flags.append(
                {
                    "code": "HIGH_ANONYMOUS_RATIO",
                    "line_id": None,
                    "ass_idx": None,
                    "snippet": f"anonymous_ratio={anonymous_ratio:.4f}",
                    "detail": f"Anonymous speaker ratio {anonymous_ratio:.2%} >= 50%.",
                }
            )
        elif anonymous_ratio >= 0.25:
            amber_flags.append(
                {
                    "code": "MODERATE_ANONYMOUS_RATIO",
                    "line_id": None,
                    "ass_idx": None,
                    "snippet": f"anonymous_ratio={anonymous_ratio:.4f}",
                    "detail": f"Moderate anonymous speaker ratio {anonymous_ratio:.2%} (25%..50%).",
                }
            )

    # G4: Apply local series_memory_overrides/<slug>.json if present for this episode/series
    applied_override_path: Optional[str] = None
    _cand_slugs: List[str] = []
    for _raw_sl in (bible_summary_slug, meta_clean_slug):
        if _raw_sl:
            _clean_sl = re.sub(r"[^A-Za-z0-9]+", "_", _raw_sl).strip("_")
            if _clean_sl and _clean_sl not in _cand_slugs:
                _cand_slugs.append(_clean_sl)
    if cli_init_subs_file:
        subs_parent_name = Path(cli_init_subs_file).parent.name
        if subs_parent_name:
            slug_p = re.sub(r"[^A-Za-z0-9]+", "_", subs_parent_name).strip("_")
            if slug_p and slug_p not in _cand_slugs:
                _cand_slugs.append(slug_p)
    for _dir_cand in (ev_p.parent.name, ev_p.parent.parent.name):
        if _dir_cand:
            slug_d = re.sub(r"[^A-Za-z0-9]+", "_", _dir_cand).strip("_")
            if slug_d and slug_d not in _cand_slugs:
                _cand_slugs.append(slug_d)
    _cand_ov_dirs: List[Path] = []
    if overrides_dir:
        _cand_ov_dirs.append(Path(overrides_dir))
    for _d in (
        ev_p.parent / "series_memory_overrides",
        ev_p.parent.parent / "series_memory_overrides",
        ev_p.parent.parent.parent / "series_memory_overrides",
        Path(__file__).resolve().parent.parent / "series_memory_overrides",
        Path.cwd() / "series_memory_overrides",
    ):
        if _d not in _cand_ov_dirs:
            _cand_ov_dirs.append(_d)
    _norm_cands = [re.sub(r"[^a-z0-9]", "", s.lower()) for s in _cand_slugs if s]
    g4_explicit_override_keys: set = set()
    g4_and_age_synced_genders: Dict[str, str] = {}
    for _ov_dir in _cand_ov_dirs:
        if not _ov_dir.is_dir():
            continue
        _hit_ov: Optional[Path] = None
        for _sl in _cand_slugs:
            _p = _ov_dir / f"{_sl}.json"
            if _p.exists() and _p.is_file():
                _hit_ov = _p
                break
        if _hit_ov is None and _norm_cands:
            _tv_hit: Optional[Path] = None
            for _p in sorted(_ov_dir.glob("*.json")):
                _stem_n = re.sub(r"[^a-z0-9]", "", _p.stem.lower())
                if any(_nc and _stem_n == _nc for _nc in _norm_cands):
                    _hit_ov = _p
                    break
                if _tv_hit is None and any(
                    _nc and (_stem_n == f"{_nc}tv" or f"{_stem_n}tv" == _nc)
                    for _nc in _norm_cands
                ):
                    _tv_hit = _p
            if _hit_ov is None and _tv_hit is not None:
                _hit_ov = _tv_hit
        if _hit_ov is not None:
            try:
                _ov_data = json.loads(_hit_ov.read_text(encoding="utf-8-sig"))
                if isinstance(_ov_data, dict):
                    for _ov_name, _ov_val in (_ov_data.get("characters") or {}).items():
                        if not isinstance(_ov_val, dict):
                            continue
                        _ov_gen = str(_ov_val.get("gender") or "").strip().upper()
                        if _ov_gen in ("MALE", "FEMALE"):
                            _ov_low = str(_ov_name).strip().lower()
                            g4_explicit_override_keys.add(_ov_low)
                            bible_verified_p0_keys.add(_ov_low)
                            g4_and_age_synced_genders[_ov_low] = _ov_gen
                            bible_genders[_ov_low] = (_ov_name, _ov_gen)
                            bible_alias_p0_gender[_ov_low] = _ov_gen
                            bible_alias_gender_set[_ov_low] = {_ov_gen}
                            for _al in _ov_val.get("aliases") or []:
                                _al_l = str(_al).strip().lower()
                                if _al_l:
                                    bible_alias_p0_gender[_al_l] = _ov_gen
                                    bible_alias_gender_set[_al_l] = {_ov_gen}
                                    g4_and_age_synced_genders[_al_l] = _ov_gen
                            _ex_rec = bible_records.get(_ov_low)
                            if isinstance(_ex_rec, dict):
                                for _al in _ex_rec.get("aliases") or []:
                                    _al_l = str(_al).strip().lower()
                                    if _al_l:
                                        bible_alias_p0_gender[_al_l] = _ov_gen
                                        bible_alias_gender_set[_al_l] = {_ov_gen}
                                        g4_and_age_synced_genders[_al_l] = _ov_gen
                    applied_override_path = str(_hit_ov)
                break
            except Exception:
                pass

    # #8c: RAM age-variant gender inheritance & adult-alias protection inside audit gate (SSOT z series_memory)
    _e1_stop_toks = frozenset({
        "no", "wa", "ga", "wo", "ni", "de", "to", "the", "of", "right", "left",
        "person", "people", "player", "players", "teammate", "dragon",
    }) | _AGE_VARIANT_PREFIXES | _KINSHIP_RELATION_HEADS

    def _e1_extract_age_base(raw_name: str) -> Optional[str]:
        parts = str(raw_name or "").strip().split()
        if len(parts) >= 2 and parts[0].lower() in _AGE_VARIANT_PREFIXES:
            rest = " ".join(parts[1:]).strip()
            return rest if rest else None
        return None

    _nv_full_genders: Dict[str, str] = {}
    _nv_tok_genders: Dict[str, set] = {}
    for _bk_low, (_bk_orig, _bk_gen) in bible_genders.items():
        if _e1_extract_age_base(_bk_orig) is not None:
            continue
        _nv_full_genders[_bk_low] = _bk_gen
        _b_toks = _bk_orig.strip().split()
        _is_kin_rel = (
            len(_b_toks) >= 2
            and _b_toks[-1].lower() in _KINSHIP_RELATION_HEADS
            and ("no" in [t.lower() for t in _b_toks[1:-1]] or _b_toks[0].lower().endswith(("'s", "s'")))
        )
        if not _is_kin_rel:
            for _bt in _b_toks:
                _bt_l = _bt.strip().lower()
                if len(_bt_l) >= 2 and _bt_l not in _e1_stop_toks:
                    _nv_tok_genders.setdefault(_bt_l, set()).add(_bk_gen)
            _brec = bible_records.get(_bk_low)
            if isinstance(_brec, dict):
                for _bal in _brec.get("aliases") or []:
                    _bal_s = str(_bal).strip()
                    if _bal_s and len(_bal_s.split()) == 1:
                        _bal_l = _bal_s.lower()
                        if len(_bal_l) >= 2 and _bal_l not in _e1_stop_toks:
                            _nv_tok_genders.setdefault(_bal_l, set()).add(_bk_gen)

    _nv_unambig_tok: Dict[str, str] = {
        _t: next(iter(_gs)) for _t, _gs in _nv_tok_genders.items() if len(_gs) == 1
    }
    for _ck_low, (_ck_orig, _ck_gen) in list(bible_genders.items()):
        _age_base = _e1_extract_age_base(_ck_orig)
        if not _age_base:
            continue
        _base_low = _age_base.lower()
        _base_g = _nv_full_genders.get(_base_low) or _nv_unambig_tok.get(_base_low)
        if _base_g in ("MALE", "FEMALE"):
            if _ck_low not in g4_explicit_override_keys:
                bible_genders[_ck_low] = (_ck_orig, _base_g)
                bible_alias_p0_gender[_ck_low] = _base_g
                bible_alias_gender_set[_ck_low] = {_base_g}
                g4_and_age_synced_genders[_ck_low] = _base_g
            bible_alias_p0_gender[_base_low] = _base_g
            bible_alias_gender_set[_base_low] = {_base_g}

    # RED 9: PROFILER_BIBLE_GENDER_CONTRADICTION (Standard 16.1: RED ONLY for verified P0 / G4 override)
    for key_low in sorted(set(profiler_genders) & set(bible_genders)):
        p_name, p_gen = profiler_genders[key_low]
        b_name, b_gen = bible_genders[key_low]
        if p_gen != b_gen:
            if key_low in bible_verified_p0_keys or key_low in g4_explicit_override_keys:
                red_flags.append(
                    {
                        "code": "PROFILER_BIBLE_GENDER_CONTRADICTION",
                        "line_id": None,
                        "ass_idx": None,
                        "snippet": f"{p_name}: profiler={p_gen} vs bible={b_gen}",
                        "detail": f"Gender contradiction for '{b_name}': profile_prepass={p_gen} != series_bible={b_gen}.",
                    }
                )
            else:
                info_flags.append(
                    {
                        "code": "PROFILER_BIBLE_P1_GENDER_DISAGREEMENT",
                        "line_id": None,
                        "ass_idx": None,
                        "snippet": f"{p_name}: profiler={p_gen} vs bible_p1={b_gen}",
                        "detail": f"Unverified P1 gender disagreement for '{b_name}': profile_prepass={p_gen} != series_bible(P1)={b_gen}.",
                    }
                )

    # Build post-sort aligned line_evolution map ONCE and reverse-index orig line_id -> (pl_idx, pl_ev)
    aligned_le_map = _align_line_evolutions(pl_dialogues, line_evolutions)
    le_orig_lid_to_pl: Dict[int, Tuple[int, pysubs2.SSAEvent]] = {}
    for _pl_idx_m, _le_m in aligned_le_map.items():
        _orig_lid_m = _le_m.get("line_id")
        if _orig_lid_m is not None:
            try:
                le_orig_lid_to_pl[int(_orig_lid_m)] = (_pl_idx_m, pl_dialogues[_pl_idx_m])
            except (TypeError, ValueError, IndexError):
                pass

    # RED 5 & RED 6 & AMBER NONHUMAN checks over line_evolution
    for lid in sorted(line_evolutions):
        le = line_evolutions[lid]
        _mapped_pl_pair = le_orig_lid_to_pl.get(lid)
        ass_idx = (_mapped_pl_pair[0] + 1) if _mapped_pl_pair is not None else (lid + 1)
        bid = le.get("batch_id")
        loc_id = str(le.get("local_id")) if le.get("local_id") is not None else ""
        tel = str(le.get("telemetry_tag") or "")
        src_tag = str(le.get("speaker_gender_source") or "").lower()
        is_sign = bool(le.get("is_sign"))
        is_song = bool(le.get("is_song"))

        # F0 <= 135 Hz marked FEMININE without p0_bible
        f0_hz = le.get("f0_hz")
        if f0_hz is None and (bid, loc_id) in f0_by_batch_local:
            f0_hz = f0_by_batch_local[(bid, loc_id)]
        if f0_hz is None:
            f0_hz = _extract_f0_hz(str(le.get("whisper_tags") or ""))
        tel_upper = tel.upper()
        speaker_segs = [
            seg for seg in tel_upper.split("|")
            if ("MÓWCA" in seg or "MOWCA" in seg)
        ]
        tel_is_fem = any(
            ("KOBIETA" in seg or "FEMININE" in seg or "FEMALE" in seg)
            for seg in speaker_segs
        )
        legacy_p0_female = False
        if not src_tag and tel_is_fem:
            cand_names: List[str] = []
            for raw_n in (le.get("actor"), le.get("raw_actor")):
                if raw_n and str(raw_n).strip():
                    cand_names.append(str(raw_n).strip().lower())
            for seg in speaker_segs:
                m_spk = re.search(r"M[ÓO]WCA\s*:\s*([^(\]|]+)", seg)
                if m_spk and m_spk.group(1).strip():
                    cand_names.append(m_spk.group(1).strip().lower())
            legacy_p0_female = any(bible_alias_p0_gender.get(cn) == "FEMALE" for cn in cand_names)
        has_p0_protection = ("p0" in src_tag or "bible" in src_tag) or legacy_p0_female
        if f0_hz is not None and f0_hz <= 135.0 and tel_is_fem and not has_p0_protection:
            red_flags.append(
                {
                    "code": "F0_FEMININE_CONFLICT",
                    "line_id": lid,
                    "ass_idx": ass_idx,
                    "snippet": f"F0={f0_hz}Hz telemetry={_snippet(tel, 60)}",
                    "detail": f"Low acoustic F0 ({f0_hz} Hz <= 135 Hz) marked feminine without P0 bible protection.",
                }
            )

        if is_sign or is_song:
            continue

        actor = str(le.get("actor") or "").strip()
        actor_low = actor.lower()
        pl_raw = str(le.get("linter_pl") or "")
        if not pl_raw:
            if _mapped_pl_pair is not None:
                pl_raw = _mapped_pl_pair[1].text
            elif 0 <= lid < len(pl_dialogues):
                pl_raw = pl_dialogues[lid].text
        pl_clean = _pure_onscreen_text(_QUOTE_MASK_RE.sub(" ", _strip_ass_blocks(pl_raw)))

        # NONHUMAN_PERSONAL_FORM (AMBER)
        actor_rec = bible_records.get(actor_low, {})
        ent_cat = str(actor_rec.get("entity_category") or actor_rec.get("entity_type") or "").upper()
        is_nonhuman = bool(actor_rec.get("is_non_human")) or ent_cat in ("CHREMATONYM", "TOPONYM")
        if is_nonhuman:
            has_nonhuman_1p2p = False
            for m_nh in _NONHUMAN_1P2P_RE.finditer(pl_clean):
                w_nh = m_nh.group(0).lower()
                if w_nh in POLISH_NON_VERB_LEM_SSOT or (
                    w_nh.endswith("łem") and is_prepositional_non_verb_lem(pl_clean, m_nh.start())
                ):
                    continue
                has_nonhuman_1p2p = True
                break
            if has_nonhuman_1p2p:
                amber_flags.append(
                    {
                        "code": "NONHUMAN_PERSONAL_FORM",
                        "line_id": lid,
                        "ass_idx": ass_idx,
                        "snippet": f"actor={actor}: {_snippet(pl_clean, 80)}",
                        "detail": f"Non-human entity '{actor}' rendered with personal inflection.",
                    }
                )

        # RED 6: GENDER_1P_MISMATCH (verified P0 actor vs unambiguous 1st person)
        _protected_glossary_terms_1p: List[str] = list(
            dict.fromkeys(
                [str(v).strip() for v in series_bible_locked_glossary.values() if str(v).strip()]
                + [str(tp).strip() for _, tp in profiler_glossary_entries if str(tp).strip()]
            )
        )
        verified_gen = None
        if actor_low in bible_genders:
            b_rec = bible_records.get(actor_low, {})
            if b_rec.get("priority") == "P0" or b_rec.get("has_verified_gender") is True or not b_rec:
                verified_gen = bible_genders[actor_low][1]
        if verified_gen == "FEMALE" and _EXPLICIT_MALE_ACTOR_TITLE_RE.match(actor):
            verified_gen = None
        elif verified_gen == "MALE" and _EXPLICIT_FEMALE_ACTOR_TITLE_RE.match(actor):
            verified_gen = None
        if verified_gen == "MALE":
            matched_1p_fem = None
            for m in _FEM_1P_RE.finditer(pl_clean):
                word = m.group(1).lower()
                if not _is_non_past_or_noun_lam(word, pl_clean, m.start()):
                    matched_1p_fem = m.group(1)
                    break
            if matched_1p_fem is None:
                matched_1p_fem = _match_copula_predicate_noun_f2(
                    pl_clean,
                    _COPULA_1P_PRED_F2_RE,
                    _FEM_PRED_INST_F2,
                    protected_terms=_protected_glossary_terms_1p or None,
                )
            if matched_1p_fem is not None:
                red_flags.append(
                    {
                        "code": "GENDER_1P_MISMATCH",
                        "line_id": lid,
                        "ass_idx": ass_idx,
                        "snippet": f"actor={actor}(MALE) word={matched_1p_fem!r} in {_snippet(pl_clean, 70)}",
                        "detail": f"Verified P0 MALE speaker '{actor}' used feminine 1P form '{matched_1p_fem}'.",
                    }
                )
        elif verified_gen == "FEMALE":
            matched_1p_masc = None
            for m in _MASC_1P_RE.finditer(pl_clean):
                word = m.group(1).lower()
                if word in POLISH_NON_VERB_LEM_SSOT:
                    continue
                if is_prepositional_non_verb_lem(pl_clean, m.start()):
                    continue
                matched_1p_masc = m.group(1)
                break
            if matched_1p_masc is None:
                matched_1p_masc = _match_copula_predicate_noun_f2(
                    pl_clean,
                    _COPULA_1P_PRED_F2_RE,
                    _MASC_PRED_INST_F2,
                    protected_terms=_protected_glossary_terms_1p or None,
                )
            if matched_1p_masc is not None:
                red_flags.append(
                    {
                        "code": "GENDER_1P_MISMATCH",
                        "line_id": lid,
                        "ass_idx": ass_idx,
                        "snippet": f"actor={actor}(FEMALE) word={matched_1p_masc!r} in {_snippet(pl_clean, 70)}",
                        "detail": f"Verified P0 FEMALE speaker '{actor}' used masculine 1P form '{matched_1p_masc}'.",
                    }
                )

    max_cps = 0.0
    max_cpl = 0
    _protected_glossary_terms: List[str] = list(
        dict.fromkeys(
            [str(v).strip() for v in series_bible_locked_glossary.values() if str(v).strip()]
            + [str(tp).strip() for _, tp in profiler_glossary_entries if str(tp).strip()]
        )
    )
    last_ended_by_track: Dict[str, bool] = {}
    last_ended_by_speaker: Dict[str, bool] = {}
    last_state_by_track: Dict[str, Dict[str, Any]] = {}
    last_mono_by_speaker: Dict[str, bool] = {}

    _pl_en_unshifted = len(pl_dialogues) == len(en_dialogues)

    def _lookup_le_for_event(idx_ev: int, ev_obj: pysubs2.SSAEvent) -> Optional[Dict[str, Any]]:
        if _is_vector_drawing_event(ev_obj):
            return None
        hit = aligned_le_map.get(idx_ev)
        if hit is not None:
            return hit
        if _pl_en_unshifted and not aligned_le_map:
            return line_evolutions.get(idx_ev)
        return None

    # 13.x-4a: Parse series_bible.relations for formal T-V detection and TV_hint_cov
    formal_tv_pairs: Dict[Tuple[str, str], str] = {}
    formal_tv_senders: set = set()
    informal_tv_senders: set = set()
    speakers_with_relations: set = set()
    for rel_key, rel_val in raw_bible_relations.items():
        rel_txt_all = (
            " ".join(str(v) for v in rel_val.values() if v)
            if isinstance(rel_val, dict)
            else str(rel_val or "")
        )
        for m_zw in _ZWROT_QUOTED_RE.finditer(rel_txt_all):
            zw_raw = (m_zw.group(1) or m_zw.group(2) or "").strip()
            zw_no_paren = re.sub(r"\([^)]*\)", "", zw_raw)
            for alt_zw in re.split(r"[/,;]", zw_no_paren):
                alt_clean = alt_zw.strip().lower()
                if len(alt_clean) >= 3:
                    protected_honorific_phrases.add(alt_clean)
        parts_rel = re.split(r"\s*(?:->|→)\s*", str(rel_key or ""), maxsplit=1)
        if len(parts_rel) != 2:
            continue
        r_spk = _normalize_participant_name(parts_rel[0])
        r_tgt = _normalize_participant_name(parts_rel[1])
        if not r_spk or not r_tgt:
            continue
        if isinstance(rel_val, dict):
            rel_txt = " ".join(str(v) for v in rel_val.values() if v)
        else:
            rel_txt = str(rel_val or "")
        speakers_with_relations.add(r_spk)
        m_q_rel = re.search(r"Zwrot:\s*'([^']+)'", rel_txt)
        rel_quote = (
            m_q_rel.group(1).strip()
            if m_q_rel
            else re.sub(r"\[[^\]]*\]", " ", rel_txt).strip()
        )
        is_inf_rel = (
            bool(_INFORMAL_TY_REL_RE.search(rel_quote))
            or (m_q_rel is None and bool(_INFORMAL_TY_REL_RE.search(rel_txt)))
            or _is_informal_bare_name_before_slash(rel_quote)
            or bool(_IRONY_JOKE_REL_RE.search(rel_quote))
            or bool(_IRONY_JOKE_REL_RE.search(rel_txt))
        )
        is_form_rel = bool(_FORMAL_PAN_PANI_REL_RE.search(rel_quote)) and not is_inf_rel
        if is_form_rel:
            formal_tv_pairs[(r_spk, r_tgt)] = rel_txt
            formal_tv_senders.add(r_spk)
        else:
            informal_tv_senders.add(r_spk)
    formal_only_speakers: set = {
        s
        for s in formal_tv_senders
        if s not in informal_tv_senders
        and not any(_is_same_participant(s, inf_s, bible_records) for inf_s in informal_tv_senders)
    }

    # 13.x-4a: Coverage counters for [INFO] COVERAGE_SUMMARY
    cov_1p_covered = 0
    cov_1p_total = 0
    cov_2p_sg_covered = 0
    cov_2p_sg_total = 0
    cov_2p_en_blind = 0
    cov_2p_en_total = 0
    cov_2p_blind_conf0 = 0
    cov_2p_blind_obs13c_suppressed = 0
    cov_tv_hint_present = 0
    cov_tv_eligible_2p = 0

    # K15 passive observation counter for HEALTH_SUMMARY [INFO]
    k15_guarded_count = 0
    for le_k15 in line_evolutions.values():
        st_k15 = le_k15.get("start_ms")
        if st_k15 is None:
            continue
        ds_k15 = _match_dramatic_sequence(int(st_k15), dramatic_sequences)
        if not ds_k15:
            continue
        tel_k15_up = str(le_k15.get("telemetry_tag") or "").upper()
        if str(ds_k15.get("topology_type") or "").upper() == "DYAD" and "SCENA: DYAD" in tel_k15_up:
            k15_guarded_count += 1
            continue
        if ds_k15.get("female_only_scene") is False:
            act_k15_low = str(le_k15.get("actor") or "").strip().lower()
            k15_segs = [seg for seg in tel_k15_up.split("|") if ("MÓWCA" in seg or "MOWCA" in seg)]
            k15_fem = any(("KOBIETA" in seg or "FEMININE" in seg or "FEMALE" in seg) for seg in k15_segs)
            if not k15_fem and act_k15_low:
                k15_fem = (
                    bible_genders.get(act_k15_low, (None, None))[1] == "FEMALE"
                    or profiler_genders.get(act_k15_low, (None, None))[1] == "FEMALE"
                )
            en_k15 = str(le_k15.get("en_text") or "")
            if k15_fem and (
                "GRUPA_1OS_LM: VIRILE" in tel_k15_up or "GRUPA_2OS_LM: VIRILE" in tel_k15_up
            ) and _EN_WE_PRON_RE.search(en_k15):
                k15_guarded_count += 1

    # OBS-48 (Standard 12.3.2): Check vector drawing integrity BEFORE sign/song skipping
    red_flags.extend(_check_vector_drawing_integrity(pl_dialogues, en_dialogues))

    # Known character single-token names for \NN proper-noun disambiguation (13.x-6b + 14.x-0i B4)
    known_char_tokens_lower: set = set()
    for _k_src in (bible_genders.keys(), bible_alias_p0_gender.keys(), profiler_genders.keys()):
        for _kn in _k_src:
            for _kt in str(_kn or "").strip().lower().split():
                if _kt:
                    known_char_tokens_lower.add(_kt)

    episode_cap_n_counts: Counter = Counter()
    episode_bare_cap_n_words: set = set()
    for _ev_n in pl_dialogues:
        _nt_n = _strip_ass_blocks(_ev_n.text or "")
        for _mn in re.finditer(r"(?<!\\N)(?<!\\n)\b(N[a-ząćęłńóśźż]{2,})\b", _nt_n):
            _w_n = _mn.group(1)
            episode_cap_n_counts[_w_n] += 1
            episode_bare_cap_n_words.add(_w_n)

    # Standard 15.3 (DOM-5) + 16.0a: Actor/track/bounds-safe EN pairing when timestamps are unsorted
    def _resolve_en_event_for_pl(ev_pl: Any, idx_pl: int) -> Optional[Any]:
        if not en_dialogues:
            return None
        pl_act = _norm_actor_for_align(getattr(ev_pl, "name", ""))
        pl_track = _event_track_kind(getattr(ev_pl, "style", ""), getattr(ev_pl, "text", ""))
        if len(pl_dialogues) == len(en_dialogues) and 0 <= idx_pl < len(en_dialogues):
            cand_idx = en_dialogues[idx_pl]
            en_act_c = _norm_actor_for_align(getattr(cand_idx, "name", ""))
            en_track_c = _event_track_kind(getattr(cand_idx, "style", ""), getattr(cand_idx, "text", ""))
            actor_compat = (not pl_act) or (not en_act_c) or (pl_act == en_act_c)
            if (
                abs(int(ev_pl.start) - int(cand_idx.start)) <= 150
                and abs(int(ev_pl.end) - int(cand_idx.end)) <= 250
                and pl_track == en_track_c
                and actor_compat
            ):
                return cand_idx
        best_ev = None
        best_score = (-2, -1, -1, -1)
        st_curr_low = (getattr(ev_pl, "style", "") or "").strip().lower()
        for en_ev in en_dialogues:
            if _is_vector_drawing_event(en_ev):
                continue
            ov_ms = min(int(ev_pl.end), int(en_ev.end)) - max(int(ev_pl.start), int(en_ev.start))
            if ov_ms > 0:
                en_act = _norm_actor_for_align(getattr(en_ev, "name", ""))
                exact_actor = 1 if (pl_act and en_act and pl_act == en_act) else (0 if (not pl_act or not en_act) else -1)
                st_en_low = (getattr(en_ev, "style", "") or "").strip().lower()
                exact_style = 1 if (st_en_low == st_curr_low) else 0
                exact_bounds_150 = 1 if (
                    abs(int(ev_pl.start) - int(en_ev.start)) <= 150
                    and abs(int(ev_pl.end) - int(en_ev.end)) <= 250
                ) else 0
                score = (exact_actor, exact_style, exact_bounds_150, ov_ms)
                if score > best_score:
                    best_score = score
                    best_ev = en_ev
        if best_ev is not None:
            return best_ev
        if len(pl_dialogues) == len(en_dialogues) and 0 <= idx_pl < len(en_dialogues):
            return en_dialogues[idx_pl]
        return None

    # Subtitle-level checks over PL Dialogue events
    for lid, ev in enumerate(pl_dialogues):
        ass_idx = lid + 1
        raw_text = ev.text or ""
        le_entry = _lookup_le_for_event(lid, ev)

        # RED 2: HTML_TAG_LEAK
        if _HTML_ITALIC_RE.search(raw_text):
            red_flags.append(
                {
                    "code": "HTML_TAG_LEAK",
                    "line_id": lid,
                    "ass_idx": ass_idx,
                    "snippet": _snippet(raw_text),
                    "detail": f"HTML tag leak <i>/</i> in ASS#{ass_idx}.",
                }
            )

        # RED 8: UNBALANCED_ASS_PARENS
        for blk in _ASS_BLOCK_RE.findall(raw_text):
            if blk.count("(") != blk.count(")"):
                red_flags.append(
                    {
                        "code": "UNBALANCED_ASS_PARENS",
                        "line_id": lid,
                        "ass_idx": ass_idx,
                        "snippet": _snippet(blk),
                        "detail": f"Unbalanced parentheses in ASS#{ass_idx} override block ({blk.count('(')} '(' vs {blk.count(')')} ')').",
                    }
                )
                break

        # RED 7: DOUBLE_OR_BROKEN_TITLE
        no_tags = _strip_ass_blocks(raw_text)
        normalized_space = no_tags.replace(r"\N", " ").replace(r"\n", " ")
        m_title = _DOUBLE_OR_BROKEN_TITLE_RE.search(normalized_space)
        if m_title:
            red_flags.append(
                {
                    "code": "DOUBLE_OR_BROKEN_TITLE",
                    "line_id": lid,
                    "ass_idx": ass_idx,
                    "snippet": f"{m_title.group(0)!r} in {_snippet(no_tags, 80)}",
                    "detail": f"Double or case-corrupted title '{m_title.group(0)}' in ASS#{ass_idx}.",
                }
            )

        # AMBER: DOUBLE_NEWLINE
        if r"\N\N" in raw_text or "\n\n" in raw_text:
            amber_flags.append(
                {
                    "code": "DOUBLE_NEWLINE",
                    "line_id": lid,
                    "ass_idx": ass_idx,
                    "snippet": _snippet(raw_text),
                    "detail": f"Double newline artifact in ASS#{ass_idx}.",
                }
            )

        # AMBER: BAD_ELLIPSIS
        if _BAD_ELLIPSIS_RE.search(no_tags):
            amber_flags.append(
                {
                    "code": "BAD_ELLIPSIS",
                    "line_id": lid,
                    "ass_idx": ass_idx,
                    "snippet": _snippet(no_tags),
                    "detail": f"Malformed ellipsis ('..' or '....') in ASS#{ass_idx}.",
                }
            )

        is_credits_staff = _is_credits_or_staff_event(ev, le_entry)
        is_vec_drawing = is_ass_vector_drawing(raw_text)

        # RED (OBS-46 / 13.x-6b): STRAY_BACKSLASH & corrupted mid-sentence \NN on BOTH signs and dialogue (skipping vectors & credits)
        if not is_vec_drawing and not is_credits_staff:
            en_hint_bs = str((le_entry.get("en_text") if le_entry else None) or "")
            if not en_hint_bs:
                _en_ev_bs = _resolve_en_event_for_pl(ev, lid)
                if _en_ev_bs is not None:
                    en_hint_bs = _en_ev_bs.text or ""
            if (
                re.search(r"\\(?![Nnh])", no_tags)
                or re.match(r"^(?:\s)*(?:\\N[ao]\b|\\N[aeiouyóąę][a-ząćęłńóśźż]+\b)", no_tags)
                or _has_corrupted_double_backslash_n(
                    no_tags,
                    known_names_lower=known_char_tokens_lower,
                    en_ref=en_hint_bs,
                    le_entry=le_entry,
                    episode_bare_cap_n_words=episode_bare_cap_n_words,
                )
            ):
                red_flags.append(
                    {
                        "code": "STRAY_BACKSLASH",
                        "line_id": lid,
                        "ass_idx": ass_idx,
                        "snippet": _snippet(no_tags),
                        "detail": f"Stray backslash or broken escaped tag in ASS#{ass_idx}.",
                    }
                )
            # RED (Standard 13.x-8c + 14.x-0i B4): CORRUPTED_N_PREFIX (post-EQG N+vowel prefix corruption)
            corrupted_n_tok = _find_corrupted_n_prefix_token(
                no_tags,
                le_entry,
                known_names_lower=known_char_tokens_lower,
                en_ref=en_hint_bs,
                episode_cap_n_counts=episode_cap_n_counts,
            )
            if corrupted_n_tok:
                red_flags.append(
                    {
                        "code": "CORRUPTED_N_PREFIX",
                        "line_id": lid,
                        "ass_idx": ass_idx,
                        "snippet": f"ASS#{ass_idx}: {corrupted_n_tok!r} in {_snippet(no_tags, 75)}",
                        "detail": f"Corrupted post-EQG N+vowel prefix '{corrupted_n_tok}' in ASS#{ass_idx}.",
                    }
                )
            # RED (Standard 13.x-11a): BROKEN_ASS_TAG (leaked ASS italic/bold tag fragments glued to words)
            broken_ass_tok = _find_broken_ass_tag_token(no_tags, en_ref=en_hint_bs)
            if broken_ass_tok:
                red_flags.append(
                    {
                        "code": "BROKEN_ASS_TAG",
                        "line_id": lid,
                        "ass_idx": ass_idx,
                        "snippet": f"ASS#{ass_idx}: {broken_ass_tok!r} in {_snippet(no_tags, 75)}",
                        "detail": f"Broken ASS formatting tag token '{broken_ass_tok}' leaked into text in ASS#{ass_idx}.",
                    }
                )

        # Resolve English reference line once for sign truncation, continuity, and RED checks
        en_raw_curr = str((le_entry.get("en_text") if le_entry else None) or "")
        best_ov_en_ev = None
        if not en_raw_curr and en_dialogues:
            best_ov_en_ev = _resolve_en_event_for_pl(ev, lid)
            if best_ov_en_ev is not None:
                en_raw_curr = best_ov_en_ev.text or ""

        if _is_sign_or_song_event(ev, le_entry):
            if (not is_credits_staff) and (not is_vec_drawing) and (not _is_song_event(ev, le_entry)):
                # B2-10: 1:N sign guard — skip FP when len(pl_dialogues) != len(en_dialogues) and >= 2 PL sign events overlap the same EN sign interval
                is_one_to_n_sign = False
                if len(pl_dialogues) != len(en_dialogues):
                    ref_s = int(best_ov_en_ev.start) if best_ov_en_ev is not None else int(ev.start)
                    ref_e = int(best_ov_en_ev.end) if best_ov_en_ev is not None else int(ev.end)
                    ov_pl_signs = sum(
                        1
                        for pe in pl_dialogues
                        if (
                            not _is_vector_drawing_event(pe)
                            and _is_sign_or_song_event(pe, None)
                            and (min(int(pe.end), ref_e) - max(int(pe.start), ref_s)) > 0
                        )
                    )
                    if ov_pl_signs >= 2:
                        is_one_to_n_sign = True
                en_pure_sign = _pure_onscreen_text(re.sub(r"</?[^>]+>", "", en_raw_curr))
                pl_pure_sign = _pure_onscreen_text(raw_text)
                is_raw_vec_en = bool(re.match(r"^\s*m\s+-?\d+(?:\.\d+)?\s+-?\d+(?:\.\d+)?\s+[lbsc]\b", en_pure_sign))
                if (not is_one_to_n_sign) and (not is_raw_vec_en) and len(en_pure_sign) >= 60 and 0 < len(pl_pure_sign) < 0.30 * len(en_pure_sign):
                    amber_flags.append(
                        {
                            "code": "SIGN_OVER_TRUNCATION",
                            "line_id": lid,
                            "ass_idx": ass_idx,
                            "snippet": (
                                f"ASS#{ass_idx} EN({len(en_pure_sign)}) -> PL({len(pl_pure_sign)}): "
                                f"EN={_snippet(en_pure_sign, 45)} -> PL={_snippet(pl_pure_sign, 45)}"
                            ),
                            "detail": (
                                f"Long on-screen sign/letter over-truncated in ASS#{ass_idx}: "
                                f"EN({len(en_pure_sign)}) -> PL({len(pl_pure_sign)}) (<30% of source)."
                            ),
                        }
                    )
                # Standard 16.0a: SIGN_TRUNCATION (AMBER-SPOT) — multi-line EN sign (>=2 lines, >=25 alnum) collapsed to 1 PL line (<50% alnum)
                is_hybrid_split_sign = False
                if len(pl_dialogues) != len(en_dialogues) and srt_split_extra > 0:
                    ref_s_h = int(best_ov_en_ev.start) if best_ov_en_ev is not None else int(ev.start)
                    ref_e_h = int(best_ov_en_ev.end) if best_ov_en_ev is not None else int(ev.end)
                    ov_pl_any = sum(
                        1
                        for pe in pl_dialogues
                        if (
                            not _is_vector_drawing_event(pe)
                            and abs(int(pe.start) - ref_s_h) <= 150
                            and abs(int(pe.end) - ref_e_h) <= 150
                        )
                    )
                    if ov_pl_any >= 2:
                        is_hybrid_split_sign = True
                if (not is_one_to_n_sign) and (not is_hybrid_split_sign) and (not is_raw_vec_en):
                    en_src_for_trunc = en_raw_curr
                    if not en_src_for_trunc and en_dialogues:
                        _en_tr_ev = _resolve_en_event_for_pl(ev, lid)
                        if _en_tr_ev is not None:
                            en_src_for_trunc = _en_tr_ev.text or ""
                    en_no_tags_tr = _strip_ass_blocks(re.sub(r"</?[^>]+>", "", en_src_for_trunc or ""))
                    pl_no_tags_tr = _strip_ass_blocks(re.sub(r"</?[^>]+>", "", raw_text or ""))
                    en_lines_tr = [ln.strip() for ln in re.split(r"\\[Nn]|\r?\n", en_no_tags_tr) if ln.strip()]
                    pl_lines_tr = [ln.strip() for ln in re.split(r"\\[Nn]|\r?\n", pl_no_tags_tr) if ln.strip()]
                    en_flat_tr = en_no_tags_tr.replace(r"\N", "").replace(r"\n", "")
                    pl_flat_tr = pl_no_tags_tr.replace(r"\N", "").replace(r"\n", "")
                    en_alnum_tr = re.findall(r"[A-Za-z0-9ĄĆĘŁŃÓŚŹŻąćęłńóśźż]", en_flat_tr)
                    pl_alnum_tr = re.findall(r"[A-Za-z0-9ĄĆĘŁŃÓŚŹŻąćęłńóśźż]", pl_flat_tr)
                    en_alpha_tr = re.findall(r"[A-Za-zĄĆĘŁŃÓŚŹŻąćęłńóśźż]", en_flat_tr)
                    if (
                        len(en_alpha_tr) >= 4
                        and len(en_lines_tr) >= 2
                        and len(en_alnum_tr) >= 25
                        and len(pl_lines_tr) == 1
                        and len(pl_alnum_tr) < 0.50 * len(en_alnum_tr)
                    ):
                        amber_flags.append(
                            {
                                "code": "SIGN_TRUNCATION",
                                "line_id": lid,
                                "ass_idx": ass_idx,
                                "snippet": (
                                    f"ASS#{ass_idx} SIGN lines PL=1/EN={len(en_lines_tr)}, "
                                    f"alnum PL={len(pl_alnum_tr)}/EN={len(en_alnum_tr)}: "
                                    f"{_snippet(_pure_onscreen_text(pl_no_tags_tr), 60)}"
                                ),
                                "detail": (
                                    f"Multi-line on-screen sign in ASS#{ass_idx} appears truncated: "
                                    f"EN has {len(en_lines_tr)} lines ({len(en_alnum_tr)} alnum), "
                                    f"while PL has 1 line ({len(pl_alnum_tr)} alnum < 50%)."
                                ),
                            }
                        )
                # RED (Standard 15.0a-1 RC-H1): UNTRANSLATED_SIGN — long on-screen sign left verbatim in English
                if (not is_raw_vec_en) and _is_untranslated_sign_candidate(
                    pl_pure_sign,
                    en_pure_sign,
                    locked_verbatim_catchphrases,
                ):
                    red_flags.append(
                        {
                            "code": "UNTRANSLATED_SIGN",
                            "line_id": lid,
                            "ass_idx": ass_idx,
                            "snippet": f"ASS#{ass_idx}: {_snippet(pl_pure_sign, 90)}",
                            "detail": f"Long on-screen sign ASS#{ass_idx} was left untranslated verbatim in English.",
                        }
                    )
            continue

        if not is_credits_staff:
            # Rule 4a (12.3.1a): CONTROL_CHAR_LEAK (RED)
            m_ctrl = _CONTROL_CHAR_RE.search(raw_text)
            if m_ctrl:
                red_flags.append(
                    {
                        "code": "CONTROL_CHAR_LEAK",
                        "line_id": lid,
                        "ass_idx": ass_idx,
                        "snippet": f"char={m_ctrl.group(0)!r} in {_snippet(raw_text, 80)}",
                        "detail": f"Literal control character {m_ctrl.group(0)!r} leaked in dialogue ASS#{ass_idx}.",
                    }
                )

            pl_pure_for_red = _pure_onscreen_text(raw_text)
            en_pure_for_red = _pure_onscreen_text(re.sub(r"</?[^>]+>", "", en_raw_curr))

            # Rule 4b (12.3.1a): EMPTY_DIALOGUE_LINE (RED)
            if not pl_pure_for_red.strip() and len(en_pure_for_red) >= 2:
                red_flags.append(
                    {
                        "code": "EMPTY_DIALOGUE_LINE",
                        "line_id": lid,
                        "ass_idx": ass_idx,
                        "snippet": f"EN={_snippet(en_pure_for_red, 80)}",
                        "detail": f"Dialogue line ASS#{ass_idx} is empty while EN source is non-empty.",
                    }
                )

            # Rule 4c (12.3.1a + 14.x-0i B5): EN_LEAK (RED) — strict untranslated English sentence guard
            if _is_en_leak_candidate(pl_pure_for_red, en_pure_for_red, locked_verbatim_catchphrases):
                red_flags.append(
                    {
                        "code": "EN_LEAK",
                        "line_id": lid,
                        "ass_idx": ass_idx,
                        "snippet": _snippet(pl_pure_for_red, 90),
                        "detail": f"Untranslated English sentence leaked to dialogue ASS#{ass_idx}.",
                    }
                )

            # Rule 4d (14.x-0k-2): DIALOGUE_NUMBER_DROPPED (AMBER-SPOT)
            if not is_vec_drawing and pl_pure_for_red.strip() and en_pure_for_red.strip():
                dropped_num = _find_dropped_dialogue_number(en_pure_for_red, pl_pure_for_red)
                if dropped_num:
                    amber_flags.append(
                        {
                            "code": "DIALOGUE_NUMBER_DROPPED",
                            "line_id": lid,
                            "ass_idx": ass_idx,
                            "snippet": f"ASS#{ass_idx} (EN num={dropped_num!r} missing in PL): EN={_snippet(en_pure_for_red, 45)} -> PL={_snippet(pl_pure_for_red, 45)}",
                            "detail": f"Numeric value '{dropped_num}' from EN dialogue disappeared in PL ASS#{ass_idx} without digit or Polish numeral word.",
                        }
                    )

        # Dialogue-only AMBER: LOWERCASE_AFTER_SENTENCE_END (with bottom/top track & speaker continuity, + B2 ellipsis gap + K10 Italics->Default)
        actor = str((le_entry.get("actor") if le_entry else None) or getattr(ev, "name", "") or "").strip()
        actor_low = actor.lower()
        is_known_actor = bool(actor_low and actor_low not in _GENERIC_CONTINUITY_ACTORS)
        track = _classify_dialogue_track(getattr(ev, "style", "") or "", raw_text)
        st_low_curr = (getattr(ev, "style", "") or "").lower()
        is_curr_mono = bool(
            (le_entry.get("is_internal_monologue") if le_entry else False)
            or any(k in st_low_curr for k in ("italic", "thought", "internal"))
            or getattr(ev, "italic", 0) in (1, -1)
        )
        en_vis_curr = _pure_onscreen_text(re.sub(r"</?[^>]+>", "", en_raw_curr))
        en_vis_curr = re.sub(r"^(?:[-–—\"'„”»(\[]\s*)+", "", en_vis_curr).strip()
        en_vis_tail = en_vis_curr.rstrip(" \"'»”)]")
        en_starts_new = bool(
            en_vis_curr
            and en_vis_curr[0].isupper()
            and not en_vis_curr.startswith(("...", "…"))
        )
        en_words_curr = re.findall(r"[A-Za-z0-9]+(?:['’][A-Za-z0-9]+)*", en_vis_curr)
        en_alpha_curr = re.sub(r"[^a-z]+", "", en_vis_curr.lower())
        en_is_k10_full = bool(
            en_starts_new
            and len(en_words_curr) >= 2
            and not en_vis_tail.endswith(("...", "…"))
            and en_alpha_curr not in ("and", "but", "or", "so")
        )

        m_lead = re.match(r"^((?:\{[^}]*\}|\s)*(?:[-–—](?:\{[^}]*\}|\s)+)?)", raw_text)
        rest_txt = raw_text[len(m_lead.group(1)):] if m_lead else raw_text
        prev_tr_state = last_state_by_track.get(track) or {}
        prev_actor_low = str(prev_tr_state.get("actor") or "").strip().lower()
        prev_is_known = bool(prev_actor_low and prev_actor_low not in _GENERIC_CONTINUITY_ACTORS)
        has_known_pair = is_known_actor and prev_is_known
        is_b2_ellipsis_gap = bool(
            prev_tr_state.get("ended_ellipsis")
            and en_starts_new
            and (
                (
                    (int(ev.start) - int(prev_tr_state.get("end_ms", ev.start)) > 1000)
                    and ((not has_known_pair) or (prev_actor_low != actor_low))
                )
                or (
                    has_known_pair
                    and (prev_actor_low == actor_low)
                    and (int(ev.start) - int(prev_tr_state.get("end_ms", ev.start)) > 8000)
                )
            )
        )
        is_k10_channel_switch = bool(
            (not is_curr_mono)
            and en_is_k10_full
            and (
                (is_known_actor and prev_tr_state.get("actor") == actor_low and last_mono_by_speaker.get(actor_low) is True)
                or (not is_known_actor and prev_tr_state.get("is_mono") is True)
            )
        )
        is_std_lowercase = bool(
            last_ended_by_track.get(track, False)
            and not (is_known_actor and last_ended_by_speaker.get(actor_low) is False)
        )
        if (
            rest_txt
            and not rest_txt.startswith("...")
            and not rest_txt.startswith("…")
            and rest_txt[0].islower()
            and (is_std_lowercase or is_b2_ellipsis_gap or is_k10_channel_switch)
        ):
            amber_flags.append(
                {
                    "code": "LOWERCASE_AFTER_SENTENCE_END",
                    "line_id": lid,
                    "ass_idx": ass_idx,
                    "snippet": f"ASS#{ass_idx} ({actor}): {_snippet(no_tags, 75)}",
                    "detail": f"Dialogue line ASS#{ass_idx} starts with lowercase after a full sentence end on track '{track}'.",
                }
            )
        ended_flag = _is_full_sentence_end(no_tags)
        stripped_end = _ASS_BLOCK_RE.sub("", no_tags).replace(r"\N", " ").replace(r"\n", " ").replace(r"\h", " ").strip().rstrip(" \"'»”)]")
        ended_ellipsis = stripped_end.endswith(("...", "…"))
        last_ended_by_track[track] = ended_flag
        last_state_by_track[track] = {
            "ended_ellipsis": ended_ellipsis,
            "end_ms": int(ev.end),
            "is_mono": is_curr_mono,
            "actor": actor_low,
            "ended_full": ended_flag,
        }
        if is_known_actor:
            last_ended_by_speaker[actor_low] = ended_flag
            last_mono_by_speaker[actor_low] = is_curr_mono

        # Dialogue-only AMBER metrics: ORPHAN_LINE_BREAK, CPL_OVER_42, CPS_OVER_22
        trimmed_no_tags = no_tags.strip()
        if trimmed_no_tags.startswith(r"\N") or trimmed_no_tags.endswith(r"\N") or _ORPHAN_BREAK_RE.search(no_tags):
            amber_flags.append(
                {
                    "code": "ORPHAN_LINE_BREAK",
                    "line_id": lid,
                    "ass_idx": ass_idx,
                    "snippet": _snippet(no_tags),
                    "detail": f"Orphan single-letter or edge line break in ASS#{ass_idx}.",
                }
            )

        lines = [seg.strip() for seg in no_tags.split(r"\N")]
        line_max_cpl = max((len(seg) for seg in lines), default=0)
        if line_max_cpl > max_cpl:
            max_cpl = line_max_cpl
        if line_max_cpl > 42:
            amber_flags.append(
                {
                    "code": "CPL_OVER_42",
                    "line_id": lid,
                    "ass_idx": ass_idx,
                    "snippet": f"CPL={line_max_cpl}: {_snippet(no_tags, 80)}",
                    "detail": f"Dialogue line ASS#{ass_idx} exceeds 42 CPL ({line_max_cpl}).",
                }
            )

        pure = _pure_onscreen_text(raw_text)
        dur_s = max(0.5, (ev.end - ev.start) / 1000.0)
        cps = len(pure) / dur_s if pure else 0.0
        if cps > max_cps:
            max_cps = cps
        if cps > 22.0:
            amber_flags.append(
                {
                    "code": "CPS_OVER_22",
                    "line_id": lid,
                    "ass_idx": ass_idx,
                    "snippet": f"ASS#{ass_idx}: {cps:.1f} CPS ({len(pure)}ch/{dur_s:.2f}s) | {_snippet(pure, 60)}",
                    "detail": f"Dialogue line ASS#{ass_idx} has {cps:.1f} CPS (> 22.0).",
                }
            )

        if not is_credits_staff:
            pl_clean_no_quotes = _pure_onscreen_text(_QUOTE_MASK_RE.sub(" ", no_tags))
            tel_curr = str((le_entry.get("telemetry_tag") if le_entry else "") or "")
            tel_curr_up = tel_curr.upper()
            active_seq = _match_dramatic_sequence(int(ev.start), dramatic_sequences)
            le_lid_cov = int(le_entry.get("line_id")) if (le_entry and le_entry.get("line_id") is not None) else lid
            sd_curr_cov = sd_turn_by_lid.get(le_lid_cov) or sd_turn_by_lid.get(lid)

            def _lookup_seq_char_gender(raw_c: str) -> Optional[str]:
                for _ck in dict.fromkeys((raw_c, _normalize_participant_name(raw_c))):
                    if not _ck:
                        continue
                    _g = (
                        bible_genders.get(_ck, (None, None))[1]
                        or bible_alias_p0_gender.get(_ck)
                        or profiler_genders.get(_ck, (None, None))[1]
                    )
                    if _g:
                        return _g
                raw_stripped = str(raw_c or "").strip()
                if raw_stripped:
                    if _SEQ_EXPLICIT_FEMALE_ROLE_RE.search(raw_stripped):
                        return "FEMALE"
                    if _SEQ_EXPLICIT_MALE_ROLE_RE.search(raw_stripped):
                        return "MALE"
                return None

            # 13.x-4a: 1P_gender_cov (all dialogue lines including italics monologues)
            if pl_clean_no_quotes and _has_1p_gendered_verb(pl_clean_no_quotes):
                cov_1p_total += 1
                has_1p_tel = bool(_TEL_SPEAKER_GENDER_RE.search(tel_curr))
                has_1p_p0 = bool(
                    actor_low
                    and (
                        actor_low in bible_genders
                        or actor_low in bible_alias_p0_gender
                    )
                )
                if has_1p_tel or has_1p_p0:
                    cov_1p_covered += 1

            # Rule 1 (12.3.1a / 13.x-4a): GENDER_2P_MISMATCH (AMBER-SPOT)
            flagged_gender_2p = False
            m_adr = _ADDRESSEE_GENDER_RE.search(tel_curr)
            adr_name_verified: Optional[str] = None
            has_verified_addressee_2p = False
            if not is_curr_mono and pl_clean_no_quotes:
                if m_adr:
                    adr_name = m_adr.group(1).strip()
                    adr_gen = m_adr.group(2).strip().upper()
                    adr_low = adr_name.lower()
                    _synced_adr_g = g4_and_age_synced_genders.get(adr_low)
                    if not _synced_adr_g:
                        _adr_age_b = _e1_extract_age_base(adr_name)
                        if _adr_age_b and adr_low not in g4_explicit_override_keys:
                            _ab_l = _adr_age_b.lower()
                            _synced_adr_g = _nv_full_genders.get(_ab_l) or _nv_unambig_tok.get(_ab_l)
                    if _synced_adr_g in ("MALE", "FEMALE"):
                        adr_gen = "MASCULINE" if _synced_adr_g == "MALE" else "FEMININE"
                        is_ambiguous_alias = False
                    else:
                        is_ambiguous_alias = len(bible_alias_gender_set.get(adr_low, set())) > 1
                    is_self_target = bool(actor and _is_same_participant(actor, adr_name, bible_records))
                    if not is_ambiguous_alias and not _COLLECTIVE_ADDRESSEE_WORD_RE.search(adr_name) and not is_self_target:
                        has_verified_addressee_2p = True
                        adr_name_verified = adr_name
                        m_masc_2p = _MASC_2P_VERB_RE.search(pl_clean_no_quotes) or _SUBJUNCTIVE_2P_MASC_RE.search(pl_clean_no_quotes)
                        m_fem_2p = _FEM_2P_VERB_RE.search(pl_clean_no_quotes) or _SUBJUNCTIVE_2P_FEM_RE.search(pl_clean_no_quotes)
                        masc_2p_tok = (
                            m_masc_2p.group(0)
                            if m_masc_2p
                            else (
                                _match_copula_predicate_noun_f2(
                                    pl_clean_no_quotes,
                                    _COPULA_2P_PRED_F2_RE,
                                    _MASC_PRED_INST_F2,
                                    protected_terms=_protected_glossary_terms or None,
                                )
                                or _match_2p_vocative_epithet_f2(pl_clean_no_quotes, _MASC_2P_VOCATIVE_EPITHETS_F2)
                            )
                        )
                        fem_2p_tok = (
                            m_fem_2p.group(0)
                            if m_fem_2p
                            else (
                                _match_copula_predicate_noun_f2(
                                    pl_clean_no_quotes,
                                    _COPULA_2P_PRED_F2_RE,
                                    _FEM_PRED_INST_F2,
                                    protected_terms=_protected_glossary_terms or None,
                                )
                                or _match_2p_vocative_epithet_f2(pl_clean_no_quotes, _FEM_2P_VOCATIVE_EPITHETS_F2)
                            )
                        )
                        if adr_gen == "FEMININE" and masc_2p_tok:
                            if not _has_consistent_p0_pl_vocative_for_2p_gender(
                                pl_clean_no_quotes=pl_clean_no_quotes,
                                used_2p_gender="MASCULINE",
                                spk_names_u=[actor] if actor else [],
                                bible_records=bible_records,
                                bible_genders=bible_genders,
                                bible_alias_p0_gender=bible_alias_p0_gender,
                                profiler_genders=profiler_genders,
                                declensions_map=bible_declensions,
                            ):
                                amber_flags.append(
                                    {
                                        "code": "GENDER_2P_MISMATCH",
                                        "line_id": lid,
                                        "ass_idx": ass_idx,
                                        "snippet": f"ASS#{ass_idx} (Adresat={adr_name}:FEMININE): {masc_2p_tok!r} in {_snippet(pl_clean_no_quotes, 70)}",
                                        "detail": f"Feminine addressee '{adr_name}' addressed with masculine 2P form '{masc_2p_tok}' in ASS#{ass_idx}.",
                                    }
                                )
                                flagged_gender_2p = True
                        elif adr_gen == "MASCULINE" and fem_2p_tok:
                            if not _has_consistent_p0_pl_vocative_for_2p_gender(
                                pl_clean_no_quotes=pl_clean_no_quotes,
                                used_2p_gender="FEMININE",
                                spk_names_u=[actor] if actor else [],
                                bible_records=bible_records,
                                bible_genders=bible_genders,
                                bible_alias_p0_gender=bible_alias_p0_gender,
                                profiler_genders=profiler_genders,
                                declensions_map=bible_declensions,
                            ):
                                amber_flags.append(
                                    {
                                        "code": "GENDER_2P_MISMATCH",
                                        "line_id": lid,
                                        "ass_idx": ass_idx,
                                        "snippet": f"ASS#{ass_idx} (Adresat={adr_name}:MASCULINE): {fem_2p_tok!r} in {_snippet(pl_clean_no_quotes, 70)}",
                                        "detail": f"Masculine addressee '{adr_name}' addressed with feminine 2P form '{fem_2p_tok}' in ASS#{ass_idx}.",
                                    }
                                )
                                flagged_gender_2p = True
                if (
                    not flagged_gender_2p
                    and active_seq is not None
                    and str(active_seq.get("topology_type") or "").upper() == "DYAD"
                ):
                    m_dyad_2pl = _PLURAL_2P_DYAD_VERB_RE.search(pl_clean_no_quotes)
                    if m_dyad_2pl:
                        _dyad_is_fem_noun_nv = bool(
                            _NON_VIRILE_2P_PL_VERB_RE.search(pl_clean_no_quotes)
                            and _PL_2P_NON_VIRILE_FEMALE_NOUN_RE.search(pl_clean_no_quotes)
                        )
                        _en_dyad_clean = _pure_onscreen_text(re.sub(r"</?[^>]+>", "", en_raw_curr))
                        _dyad_has_en_plural = bool(_EN_DYAD_PLURAL_MARKER_RE.search(_en_dyad_clean))
                        _dyad_flag = {
                            "code": "GENDER_2P_MISMATCH",
                            "line_id": lid,
                            "ass_idx": ass_idx,
                            "snippet": f"ASS#{ass_idx} (DYAD vs 2. os. lm.): {m_dyad_2pl.group(0)!r} in {_snippet(pl_clean_no_quotes, 70)}",
                            "detail": f"DYAD vs 2. os. lm. conflict ('{m_dyad_2pl.group(0)}') in ASS#{ass_idx}.",
                        }
                        if _dyad_is_fem_noun_nv:
                            info_flags.append({**_dyad_flag, "downgraded_reason": "explicit_female_group_noun_2p_nv"})
                        elif _dyad_has_en_plural:
                            info_flags.append({**_dyad_flag, "downgraded_reason": "en_explicit_plural_or_dyad_marker"})
                        else:
                            amber_flags.append(_dyad_flag)

            # 13.x-4a: 2P coverage metrics + UNVERIFIED_2P_GENDER + TV_REGISTER_DRIFT (non-monologue dialogue)
            if not is_curr_mono:
                en_cov_clean = _pure_onscreen_text(re.sub(r"</?[^>]+>", "", en_raw_curr))
                has_any_adresat_tag = bool(re.search(r"\bAdresat\s*:", tel_curr, re.IGNORECASE))
                has_en_2p_you = bool(_EN_2P_YOU_COVERAGE_RE.search(en_cov_clean))
                if has_en_2p_you:
                    cov_2p_en_total += 1
                    if not has_any_adresat_tag:
                        cov_2p_en_blind += 1
                        _nm_cov = (le_entry.get("notes_meta") or {}) if le_entry else {}
                        if bool(_nm_cov.get("obs13c_suppressed")):
                            cov_2p_blind_obs13c_suppressed += 1
                        else:
                            _o13_c = _nm_cov.get("obs13c_target_conf")
                            _sd_c = float(sd_curr_cov.get("conf", 0.0) or 0.0) if sd_curr_cov is not None else None
                            if (
                                (_o13_c is not None and float(_o13_c or 0.0) == 0.0)
                                or (_sd_c is not None and _sd_c == 0.0)
                                or (_o13_c is None and _sd_c is None)
                            ):
                                cov_2p_blind_conf0 += 1

                    _act_norm_rel = _normalize_participant_name(actor)
                    _actor_has_rel = bool(
                        _act_norm_rel
                        and (
                            _act_norm_rel in speakers_with_relations
                            or any(_is_same_participant(actor, rs, bible_records) for rs in speakers_with_relations)
                        )
                    )
                    if _actor_has_rel:
                        cov_tv_eligible_2p += 1
                        _a3_val = str(((le_entry.get("notes_meta") or {}).get("a3_tv_hint") if le_entry else "") or "").strip()
                        if _a3_val:
                            cov_tv_hint_present += 1

                hit_2p_sg = (
                    _detect_2p_sg_gendered_form(
                        pl_clean_no_quotes, protected_terms=_protected_glossary_terms or None
                    )
                    if pl_clean_no_quotes
                    else None
                )
                if hit_2p_sg is not None:
                    cov_2p_sg_total += 1
                    if has_verified_addressee_2p:
                        cov_2p_sg_covered += 1

                # New Rule (13.x-4a): UNVERIFIED_2P_GENDER (AMBER-SPOT)
                if (
                    hit_2p_sg is not None
                    and not flagged_gender_2p
                    and not has_verified_addressee_2p
                    and active_seq is not None
                    and not bool(active_seq.get("female_only_scene"))
                    and not bool(active_seq.get("male_only_scene"))
                    and str(active_seq.get("topology_type") or "").upper() != "DYAD"
                ):
                    m_tel_spk_u = re.search(r"M[ÓO]WCA\s*:\s*([^(\]|]+)", tel_curr, re.IGNORECASE)
                    tel_spk_low_u = m_tel_spk_u.group(1).strip().lower() if m_tel_spk_u else ""
                    spk_names_u = [s for s in (actor, tel_spk_low_u) if s and s.strip()]
                    seq_chars_u = list(
                        dict.fromkeys(
                            str(c).strip().lower()
                            for c in (active_seq.get("characters_present") or [])
                            if str(c).strip()
                        )
                    )
                    other_chars_u = [
                        c
                        for c in seq_chars_u
                        if not any(_is_same_participant(spk_n, c, bible_records) for spk_n in spk_names_u)
                    ]
                    other_males_u = sum(1 for c in other_chars_u if _lookup_seq_char_gender(c) == "MALE")
                    other_females_u = sum(1 for c in other_chars_u if _lookup_seq_char_gender(c) == "FEMALE")
                    if other_males_u >= 1 and other_females_u >= 1:
                        matched_phrase_2p, verb_gender_2p = hit_2p_sg
                        sd_consistent_2p = False
                        sd_contradicts_2p = False
                        if sd_curr_cov is not None:
                            sd_tgt_u = str(sd_curr_cov.get("target") or "").strip()
                            sd_conf_u = float(sd_curr_cov.get("conf", 0.0) or 0.0)
                            sd_g_u_low = str(sd_curr_cov.get("gender") or "").strip().lower()
                            sd_g_u = (
                                "MALE"
                                if sd_g_u_low in ("male", "masculine")
                                else ("FEMALE" if sd_g_u_low in ("female", "feminine") else "")
                            )
                            if (
                                sd_tgt_u
                                and sd_tgt_u.lower() not in ("unspecified", "none", "unknown")
                                and not (actor and _is_same_participant(actor, sd_tgt_u, bible_records))
                                and sd_conf_u >= 0.80
                                and sd_g_u
                            ):
                                sd_consistent_2p = (
                                    (sd_g_u == "MALE" and verb_gender_2p == "MASCULINE")
                                    or (sd_g_u == "FEMALE" and verb_gender_2p == "FEMININE")
                                )
                                sd_contradicts_2p = not sd_consistent_2p

                        # Local spoken-window dyad consistency guard (Standard 14.x-0h: 0h-1 + 0h-2):
                        # 0h-1: directional ±15s scan stopping on scene_boundaries cut to a new speaker;
                        # 0h-2: ±35s nearest-neighbor fallback for long single-speaker turns (>15s).
                        local_dyad_consistent = False
                        if not sd_consistent_2p and not sd_contradicts_2p:
                            def _extract_vocal_other_speaker(n_idx_u: int) -> Optional[Tuple[str, str, Optional[str]]]:
                                n_ev_u = pl_dialogues[n_idx_u]
                                n_le_u = _lookup_le_for_event(n_idx_u, n_ev_u)
                                if _is_sign_or_song_event(n_ev_u, n_le_u) or _is_credits_or_staff_event(n_ev_u, n_le_u):
                                    return None
                                n_st_u = (getattr(n_ev_u, "style", "") or "").lower()
                                n_mono_u = bool(
                                    (n_le_u.get("is_internal_monologue") if n_le_u else False)
                                    or any(k in n_st_u for k in ("italic", "thought", "internal"))
                                    or getattr(n_ev_u, "italic", 0) in (1, -1)
                                )
                                if n_mono_u:
                                    return None
                                if _match_dramatic_sequence(int(n_ev_u.start), dramatic_sequences) is not active_seq:
                                    return None
                                n_act_u = str((n_le_u.get("actor") if n_le_u else None) or getattr(n_ev_u, "name", "") or "").strip()
                                if not n_act_u or n_act_u.lower() in _GENERIC_CONTINUITY_ACTORS:
                                    return None
                                if any(_is_same_participant(spk_n, n_act_u, bible_records) for spk_n in spk_names_u):
                                    return ("SAME", n_act_u, None)
                                n_g_u = _lookup_seq_char_gender(n_act_u.lower())
                                if n_g_u in ("MALE", "FEMALE"):
                                    return ("OTHER", n_act_u, n_g_u)
                                return None

                            local_other_genders: set = set()
                            ev_start_u = int(ev.start)
                            ev_end_u = int(ev.end)

                            # Stage 0h-1 (backward <= 15s, stopping on scene boundary cut to a new speaker)
                            prev_edge_ms = ev_start_u
                            bwd_partners: List[str] = []
                            for n_idx_u in range(lid - 1, -1, -1):
                                n_ev_u = pl_dialogues[n_idx_u]
                                n_end_u = int(n_ev_u.end)
                                n_start_u = int(n_ev_u.start)
                                res_u = _extract_vocal_other_speaker(n_idx_u)
                                if res_u is None:
                                    continue
                                if n_end_u < ev_start_u - 15000:
                                    break
                                if n_start_u > ev_end_u + 15000:
                                    continue
                                kind_u, n_act_u, n_g_u = res_u
                                if kind_u == "OTHER" and n_g_u:
                                    if (
                                        bwd_partners
                                        and _has_scene_boundary_between(n_end_u, prev_edge_ms, scene_boundaries_ms)
                                        and not any(_is_same_participant(p_u, n_act_u, bible_records) for p_u in bwd_partners)
                                    ):
                                        break
                                    bwd_partners.append(n_act_u)
                                    local_other_genders.add(n_g_u)
                                    prev_edge_ms = min(prev_edge_ms, n_start_u)
                                elif kind_u == "SAME":
                                    prev_edge_ms = min(prev_edge_ms, n_start_u)

                            # Stage 0h-1 (forward <= 15s, stopping on scene boundary cut to a new speaker)
                            next_edge_ms = ev_end_u
                            fwd_partners: List[str] = []
                            for n_idx_u in range(lid + 1, len(pl_dialogues)):
                                n_ev_u = pl_dialogues[n_idx_u]
                                n_start_u = int(n_ev_u.start)
                                n_end_u = int(n_ev_u.end)
                                res_u = _extract_vocal_other_speaker(n_idx_u)
                                if res_u is None:
                                    continue
                                if n_start_u > ev_end_u + 15000:
                                    break
                                if n_end_u < ev_start_u - 15000:
                                    continue
                                kind_u, n_act_u, n_g_u = res_u
                                if kind_u == "OTHER" and n_g_u:
                                    if (
                                        fwd_partners
                                        and _has_scene_boundary_between(next_edge_ms, n_start_u, scene_boundaries_ms)
                                        and not any(_is_same_participant(p_u, n_act_u, bible_records) for p_u in fwd_partners)
                                    ):
                                        break
                                    fwd_partners.append(n_act_u)
                                    local_other_genders.add(n_g_u)
                                    next_edge_ms = max(next_edge_ms, n_end_u)
                                elif kind_u == "SAME":
                                    next_edge_ms = max(next_edge_ms, n_end_u)

                            # Stage 0h-2 (nearest-neighbor ±35s fallback when ±15s window has no other vocal speakers)
                            if not local_other_genders:
                                for n_idx_u in range(lid - 1, -1, -1):
                                    n_ev_u = pl_dialogues[n_idx_u]
                                    res_u = _extract_vocal_other_speaker(n_idx_u)
                                    if res_u is None:
                                        continue
                                    if ev_start_u - int(n_ev_u.end) > 35000:
                                        break
                                    if res_u[0] == "OTHER" and res_u[2]:
                                        local_other_genders.add(res_u[2])
                                        break
                                for n_idx_u in range(lid + 1, len(pl_dialogues)):
                                    n_ev_u = pl_dialogues[n_idx_u]
                                    res_u = _extract_vocal_other_speaker(n_idx_u)
                                    if res_u is None:
                                        continue
                                    if int(n_ev_u.start) - ev_end_u > 35000:
                                        break
                                    if res_u[0] == "OTHER" and res_u[2]:
                                        local_other_genders.add(res_u[2])
                                        break

                            if len(local_other_genders) == 1:
                                sole_local_g = next(iter(local_other_genders))
                                local_dyad_consistent = (
                                    (sole_local_g == "MALE" and verb_gender_2p == "MASCULINE")
                                    or (sole_local_g == "FEMALE" and verb_gender_2p == "FEMININE")
                                )

                        vocative_consistent_2p = False
                        if not sd_contradicts_2p:
                            vocative_consistent_2p = (
                                (verb_gender_2p == "MASCULINE" and bool(_EXPLICIT_MASC_VOCATIVE_2P_RE.search(pl_clean_no_quotes)))
                                or (verb_gender_2p == "FEMININE" and bool(_EXPLICIT_FEM_VOCATIVE_2P_RE.search(pl_clean_no_quotes)))
                            )
                            if not vocative_consistent_2p:
                                vocative_consistent_2p = _has_matching_bible_name_vocative_2p(
                                    pl_clean_no_quotes=pl_clean_no_quotes,
                                    verb_gender_2p=verb_gender_2p,
                                    spk_names_u=spk_names_u,
                                    bible_records=bible_records,
                                    bible_genders=bible_genders,
                                    bible_alias_p0_gender=bible_alias_p0_gender,
                                    profiler_genders=profiler_genders,
                                    declensions_map=bible_declensions,
                                )

                        if not sd_consistent_2p and not local_dyad_consistent and not vocative_consistent_2p:
                            _spk_g_src_u = str((le_entry.get("speaker_gender_source") if le_entry else "") or "").strip().lower()
                            _is_nonhuman_u = (_spk_g_src_u == "nonhuman_deferred")
                            if not _is_nonhuman_u and actor:
                                try:
                                    from series_memory import is_nonhuman_speaker_label as _is_nh_lbl
                                    _is_nonhuman_u = _is_nh_lbl(actor)
                                except Exception:
                                    pass
                            _downgrade_reason_u: Optional[str] = "nonhuman_deferred" if _is_nonhuman_u else None
                            if _downgrade_reason_u is None:
                                _ev_start_20 = int(ev.start)
                                _ev_end_20 = int(ev.end)
                                _local_win_genders_20: set = set()
                                _saw_other_spoken_20 = False
                                for _dir_20 in (-1, 1):
                                    _rng_20 = range(lid - 1, -1, -1) if _dir_20 < 0 else range(lid + 1, len(pl_dialogues))
                                    _edge_20 = _ev_start_20 if _dir_20 < 0 else _ev_end_20
                                    for _idx_20 in _rng_20:
                                        _ev_20 = pl_dialogues[_idx_20]
                                        _le_20 = _lookup_le_for_event(_idx_20, _ev_20)
                                        if _is_sign_or_song_event(_ev_20, _le_20) or _is_credits_or_staff_event(_ev_20, _le_20):
                                            continue
                                        if _dir_20 < 0:
                                            if _ev_start_20 - int(_ev_20.end) > 20000:
                                                break
                                            if _has_scene_boundary_between(int(_ev_20.end), _edge_20, scene_boundaries_ms):
                                                break
                                            _edge_20 = min(_edge_20, int(_ev_20.start))
                                        else:
                                            if int(_ev_20.start) - _ev_end_20 > 20000:
                                                break
                                            if _has_scene_boundary_between(_edge_20, int(_ev_20.start), scene_boundaries_ms):
                                                break
                                            _edge_20 = max(_edge_20, int(_ev_20.end))
                                        _act_20 = str((_le_20.get("actor") if _le_20 else None) or getattr(_ev_20, "name", "") or "").strip()
                                        if not _act_20 or _act_20.lower() in _GENERIC_CONTINUITY_ACTORS:
                                            continue
                                        if any(_is_same_participant(_sn, _act_20, bible_records) for _sn in spk_names_u):
                                            continue
                                        _saw_other_spoken_20 = True
                                        _g_20 = _lookup_seq_char_gender(_act_20.lower())
                                        if _g_20 in ("MALE", "FEMALE"):
                                            _local_win_genders_20.add(_g_20)
                                if (
                                    verb_gender_2p == "MASCULINE"
                                    and "FEMALE" not in _local_win_genders_20
                                    and (_saw_other_spoken_20 or not _local_win_genders_20)
                                ):
                                    _downgrade_reason_u = "no_confirmed_female_in_local_window"
                            _u2p_payload = {
                                "code": "UNVERIFIED_2P_GENDER",
                                "line_id": lid,
                                "ass_idx": ass_idx,
                                "snippet": f"ASS#{ass_idx} ({actor}, brak Adresat w mieszanej scenie): {matched_phrase_2p!r} ({verb_gender_2p}) in {_snippet(pl_clean_no_quotes, 65)}",
                                "detail": (
                                    f"Unverified 2nd-person singular gendered form '{matched_phrase_2p}' ({verb_gender_2p}) "
                                    f"without verified Adresat in mixed-audience scene in ASS#{ass_idx}."
                                ),
                            }
                            if _downgrade_reason_u is not None:
                                info_flags.append({**_u2p_payload, "downgraded_reason": _downgrade_reason_u})
                            else:
                                amber_flags.append(_u2p_payload)

                # New Rule (13.x-4a / 15.1 DOM-4): TV_REGISTER_DRIFT (AMBER-SPOT) for pan/pani and dworski
                if pl_clean_no_quotes:
                    a3_hint_curr = str(((le_entry.get("notes_meta") or {}).get("a3_tv_hint") if le_entry else "") or "").strip()
                    a3_hint_low = a3_hint_curr.lower()
                    is_dworski_a3 = ("dworski" in a3_hint_low) and ("na ty" not in a3_hint_low) and not bool(_INFORMAL_TY_REL_RE.search(a3_hint_curr))
                    m_inf_tv = None
                    tv_drift_reason: Optional[str] = None
                    is_generic_you_tv = (not has_verified_addressee_2p) and bool(
                        _EN_GENERIC_YOU_TV_RE.search(en_cov_clean)
                    )
                    if not is_generic_you_tv:
                        # In dworski regime, courtly title vocatives MUST NOT mask explicit informal 'ty' forms.
                        if is_dworski_a3:
                            for m_ty in _PL_DWORSKI_INFORMAL_TY_RE.finditer(pl_clean_no_quotes):
                                if m_ty.group(0).lower() == "ci" and m_ty.start() == 0 and m_ty.group(0)[0].isupper():
                                    continue
                                m_inf_tv = m_ty
                                tv_drift_reason = "a3_dworski"
                                break
                        if tv_drift_reason is None and not _PL_FORMAL_TV_RE.search(pl_clean_no_quotes):
                            m_inf_tv = _PL_INFORMAL_TV_RE.search(pl_clean_no_quotes)
                            if m_inf_tv:
                                is_courtly_or_ty_a3 = (
                                    a3_hint_low.startswith("dworski")
                                    or bool(_COURTLY_A3_HINT_RE.match(a3_hint_curr))
                                    or bool(_INFORMAL_TY_REL_RE.search(a3_hint_curr))
                                )
                                if "pan/pani" in a3_hint_low and "na ty" not in a3_hint_low and not is_courtly_or_ty_a3:
                                    tv_drift_reason = "a3_formal"
                                elif adr_name_verified:
                                    act_n_tv = _normalize_participant_name(actor)
                                    adr_n_tv = _normalize_participant_name(adr_name_verified)
                                    if (act_n_tv, adr_n_tv) in formal_tv_pairs or any(
                                        _is_same_participant(actor, fs, bible_records)
                                        and _is_same_participant(adr_name_verified, ft, bible_records)
                                        for (fs, ft) in formal_tv_pairs
                                    ):
                                        voc_owners_tv = _extract_explicit_pl_vocative_owners(
                                            pl_clean_no_quotes=pl_clean_no_quotes,
                                            spk_names_u=[actor] if actor else [],
                                            bible_records=bible_records,
                                            bible_genders=bible_genders,
                                            bible_alias_p0_gender=bible_alias_p0_gender,
                                            profiler_genders=profiler_genders,
                                            declensions_map=bible_declensions,
                                        )
                                        switched_to_informal_voc = False
                                        if voc_owners_tv and not any(
                                            _is_same_participant(ow, adr_name_verified, bible_records)
                                            for ow in voc_owners_tv
                                        ):
                                            voc_is_formal_pair = any(
                                                (act_n_tv, _normalize_participant_name(ow)) in formal_tv_pairs
                                                or any(
                                                    _is_same_participant(actor, fs, bible_records)
                                                    and _is_same_participant(ow, ft, bible_records)
                                                    for (fs, ft) in formal_tv_pairs
                                                )
                                                for ow in voc_owners_tv
                                            )
                                            if not voc_is_formal_pair:
                                                switched_to_informal_voc = True
                                        if not switched_to_informal_voc and _has_unmatched_explicit_pl_vocative_for_adr(
                                            pl_clean_no_quotes=pl_clean_no_quotes,
                                            adr_name_verified=adr_name_verified,
                                            actor=actor,
                                            bible_records=bible_records,
                                            declensions_map=bible_declensions,
                                        ):
                                            switched_to_informal_voc = True
                                        if not switched_to_informal_voc:
                                            tv_drift_reason = "formal_pair"
                                elif not has_any_adresat_tag and actor:
                                    act_n_tv = _normalize_participant_name(actor)
                                    is_sole_formal = (act_n_tv in formal_only_speakers) or any(
                                        _is_same_participant(actor, fs, bible_records)
                                        for fs in formal_only_speakers
                                    )
                                    if is_sole_formal and _EN_2P_OR_IMP_TV_RE.search(en_cov_clean):
                                        tv_drift_reason = "sole_formal_speaker"

                    if tv_drift_reason is not None and m_inf_tv is not None:
                        reg_lbl = "dworski" if tv_drift_reason == "a3_dworski" else "pan/pani"
                        amber_flags.append(
                            {
                                "code": "TV_REGISTER_DRIFT",
                                "line_id": lid,
                                "ass_idx": ass_idx,
                                "snippet": f"ASS#{ass_idx} ({actor}, formalny rejestr {reg_lbl}): {m_inf_tv.group(0)!r} in {_snippet(pl_clean_no_quotes, 65)}",
                                "detail": (
                                    f"Formal {reg_lbl} register drifted to informal '{m_inf_tv.group(0)}' "
                                    f"({tv_drift_reason}) in ASS#{ass_idx}."
                                ),
                            }
                        )

            # Rule 2 (12.3.1a / 12.3.2 #3): PLURAL_VIRILITY_CONFLICT (AMBER-SPOT)
            if active_seq is not None and pl_clean_no_quotes:

                seq_fo = active_seq.get("female_only_scene")
                chars_pres = [str(c).strip().lower() for c in (active_seq.get("characters_present") or []) if str(c).strip()]
                seq_has_male = any(_lookup_seq_char_gender(c) == "MALE" for c in chars_pres)
                m_tel_spk = re.search(r"M[ÓO]WCA\s*:\s*([^(\]|]+)", tel_curr, re.IGNORECASE)
                tel_spk_low = m_tel_spk.group(1).strip().lower() if m_tel_spk else ""
                has_named_speaker = bool(tel_spk_low and tel_spk_low not in _GENERIC_TELEMETRY_SPEAKERS) or (
                    bool(actor_low)
                    and actor_low not in _GENERIC_CONTINUITY_ACTORS
                    and (
                        actor_low in bible_genders
                        or actor_low in bible_alias_p0_gender
                        or actor_low in profiler_genders
                        or len(bible_alias_gender_set.get(actor_low) or ()) == 1
                    )
                )
                if seq_fo is False and seq_has_male and has_named_speaker:
                    is_flashback_line = ("flashback" in st_low_curr) or (
                        "flashback" in str((le_entry or {}).get("style") or "").lower()
                    )
                    if not is_flashback_line:
                        unique_chars_pres = list(dict.fromkeys(chars_pres))
                        verified_female_count = sum(
                            1
                            for c in unique_chars_pres
                            if _lookup_seq_char_gender(c) == "FEMALE"
                        )
                        m_2p_nv = _NON_VIRILE_2P_PL_VERB_RE.search(pl_clean_no_quotes)
                        m_1p_nv = _NON_VIRILE_1P_PL_VERB_RE.search(pl_clean_no_quotes)
                        m_nv = None
                        if m_2p_nv is not None:
                            speaker_gender: Optional[str] = None
                            m_spk_g = _TEL_SPEAKER_GENDER_RE.search(tel_curr)
                            if m_spk_g:
                                _g_tok = m_spk_g.group(1).lower()
                                if _g_tok in ("masculine", "male"):
                                    speaker_gender = "MALE"
                                elif _g_tok in ("feminine", "female"):
                                    speaker_gender = "FEMALE"
                            if speaker_gender is None:
                                for _spk_key in (actor_low, tel_spk_low):
                                    _spk_norm = _normalize_participant_name(_spk_key)
                                    if not _spk_norm:
                                        continue
                                    _g_found = _lookup_seq_char_gender(_spk_norm)
                                    if not _g_found:
                                        _gset = bible_alias_gender_set.get(_spk_norm)
                                        if _gset and len(_gset) == 1:
                                            _g_found = next(iter(_gset))
                                    if _g_found and _g_found.lower() in ("male", "female"):
                                        speaker_gender = _g_found.upper()
                                        break
                            spk_names = [s for s in (actor, tel_spk_low) if s and s.strip()]
                            other_chars = [
                                c
                                for c in unique_chars_pres
                                if not any(_is_same_participant(spk_n, c, bible_records) for spk_n in spk_names)
                            ]
                            non_speaker_males = sum(
                                1 for c in other_chars if _lookup_seq_char_gender(c) == "MALE"
                            )
                            non_speaker_verified_females = sum(
                                1 for c in other_chars if _lookup_seq_char_gender(c) == "FEMALE"
                            )
                            has_forced_fem_group_tel = bool(_FORCED_FEM_GROUP_TEL_RE.search(tel_curr))
                            if non_speaker_males == 0:
                                m_nv = None
                            elif (
                                speaker_gender == "MALE"
                                and non_speaker_verified_females >= 3
                                and not has_forced_fem_group_tel
                            ):
                                m_nv = None
                            else:
                                m_nv = m_2p_nv
                        if m_nv is None and m_1p_nv is not None and verified_female_count < 3:
                            has_1p_non_virile_tel = bool(re.search(r"GRUPA_1OS_LM\s*:\s*NON_VIRILE\b", tel_curr_up))
                            m_adr_pv = _ADDRESSEE_GENDER_RE.search(tel_curr)
                            has_indiv_fem_addressee = bool(
                                m_adr_pv
                                and m_adr_pv.group(2).strip().upper() == "FEMININE"
                                and "grupa kobiet" not in m_adr_pv.group(1).strip().lower()
                            )
                            has_2p_excluded_addressee = bool(
                                re.search(r"\b(?:cię|ci|ciebie|tobie|tobą|was|wam|wami)\b", pl_clean_no_quotes, re.IGNORECASE)
                                or _EN_2P_YOU_COVERAGE_RE.search(en_raw_curr or "")
                            )
                            has_inclusive_fem_addressee = has_indiv_fem_addressee and not has_2p_excluded_addressee
                            has_fem_companion_noun = bool(_PL_1P_FEMALE_COMPANION_RE.search(pl_clean_no_quotes))
                            if not (has_1p_non_virile_tel and (has_inclusive_fem_addressee or has_fem_companion_noun)):
                                m_nv = m_1p_nv
                        if m_nv is not None:
                            _pv_is_fem_noun_2p_nv = bool(
                                m_nv is m_2p_nv
                                and _PL_2P_NON_VIRILE_FEMALE_NOUN_RE.search(pl_clean_no_quotes)
                            )
                            _pv_flag = {
                                "code": "PLURAL_VIRILITY_CONFLICT",
                                "line_id": lid,
                                "ass_idx": ass_idx,
                                "snippet": f"ASS#{ass_idx} ({actor or tel_spk_low}): {m_nv.group(0)!r} in mixed scene | {_snippet(pl_clean_no_quotes, 60)}",
                                "detail": f"Mixed scene with confirmed MALE character uses non-virile plural '{m_nv.group(0)}' in ASS#{ass_idx}.",
                            }
                            if _pv_is_fem_noun_2p_nv:
                                info_flags.append({**_pv_flag, "downgraded_reason": "explicit_female_group_noun_2p_nv"})
                            else:
                                amber_flags.append(_pv_flag)
                elif seq_fo is True:
                    spk_segs_curr = [seg for seg in tel_curr_up.split("|") if ("MÓWCA" in seg or "MOWCA" in seg)]
                    spk_is_fem = any(("KOBIETA" in seg or "FEMININE" in seg or "FEMALE" in seg) for seg in spk_segs_curr)
                    if not spk_is_fem and actor_low:
                        spk_is_fem = (
                            bible_genders.get(actor_low, (None, None))[1] == "FEMALE"
                            or profiler_genders.get(actor_low, (None, None))[1] == "FEMALE"
                        )
                    if spk_is_fem:
                        m_vir = _VIRILE_PL_VERB_RE.search(pl_clean_no_quotes)
                        if m_vir:
                            amber_flags.append(
                                {
                                    "code": "PLURAL_VIRILITY_CONFLICT",
                                    "line_id": lid,
                                    "ass_idx": ass_idx,
                                    "snippet": f"ASS#{ass_idx} ({actor}): {m_vir.group(0)!r} in female-only scene | {_snippet(pl_clean_no_quotes, 60)}",
                                    "detail": f"Female-only scene with FEMALE speaker uses virile plural '{m_vir.group(0)}' in ASS#{ass_idx}.",
                                }
                            )

            # Rule 3 (12.3.1a / 15.2 DOM-E): HONORIFIC_LEAK (AMBER-SPOT) — active only when keep_honorifics is False
            if cli_keep_honorifics is False:
                hon_space = no_tags.replace(r"\N", " ").replace(r"\n", " ").replace(r"\h", " ")
                hon_space_low = hon_space.lower()
                for m_hon in _HONORIFIC_LEAK_RE.finditer(hon_space):
                    hon_tok_low = m_hon.group(1).strip().lower()
                    if hon_tok_low in protected_honorific_phrases:
                        continue
                    if any(
                        p_phr in hon_space_low
                        and (hon_tok_low in p_phr or p_phr in hon_tok_low)
                        for p_phr in protected_honorific_phrases
                        if "-" in p_phr
                    ):
                        continue
                    amber_flags.append(
                        {
                            "code": "HONORIFIC_LEAK",
                            "line_id": lid,
                            "ass_idx": ass_idx,
                            "snippet": f"ASS#{ass_idx}: {m_hon.group(1)!r} in {_snippet(hon_space, 70)}",
                            "detail": f"Japanese honorific suffix '{m_hon.group(1)}' leaked with --no-honorifics in ASS#{ass_idx}.",
                        }
                    )
                    break

            # Rule 4 (12.3.2 #9c): NUMBER_2P_MISMATCH (AMBER-SPOT)
            matched_2p_pl = _find_matched_2p_pl_token(pl_clean_no_quotes) if not is_curr_mono else None
            if matched_2p_pl:
                le_lid = int(le_entry.get("line_id")) if (le_entry and le_entry.get("line_id") is not None) else lid
                sd_curr = sd_turn_by_lid.get(le_lid) or sd_turn_by_lid.get(lid)
                singular_target_lbl: Optional[str] = None
                if sd_curr is not None:
                    sd_num = str(sd_curr.get("number") or "").upper()
                    sd_pl = bool(sd_curr.get("plural", False))
                    sd_conf = float(sd_curr.get("conf", 0.0) or 0.0)
                    sd_tgt = str(sd_curr.get("target") or "").strip()
                    if (
                        sd_num == "SINGULAR"
                        and not sd_pl
                        and sd_conf >= 0.80
                        and sd_tgt
                        and sd_tgt.upper() not in ("UNSPECIFIED", "NONE", "UNKNOWN")
                        and sd_tgt.strip().lower() not in _TECH_SIGN_LAYER_ACTORS
                        and not _COLLECTIVE_TARGET_RE.search(sd_tgt)
                    ):
                        singular_target_lbl = sd_tgt

                if singular_target_lbl is None and tel_curr:
                    m_adr_num = _ADDRESSEE_GENDER_RE.search(tel_curr)
                    if m_adr_num:
                        adr_cand = m_adr_num.group(1).strip()
                        has_grp_marker = ("GRUPA_2OS_LM:" in tel_curr_up) or bool(_COLLECTIVE_TARGET_RE.search(adr_cand)) or bool(_COLLECTIVE_ADDRESSEE_WORD_RE.search(adr_cand))
                        obs13c_raw = None
                        if le_entry:
                            nm = le_entry.get("notes_meta") or {}
                            obs13c_raw = nm.get("obs13c_target_conf")
                            if obs13c_raw is None:
                                obs13c_raw = le_entry.get("obs13c_target_conf") if le_entry.get("obs13c_target_conf") is not None else le_entry.get("target_conf")
                        try:
                            obs13c_val = float(obs13c_raw) if obs13c_raw is not None else 0.0
                        except (TypeError, ValueError):
                            obs13c_val = 0.0
                        if not has_grp_marker and obs13c_val >= 0.85:
                            singular_target_lbl = adr_cand

                if singular_target_lbl is not None:
                    act_base = re.split(r"[/\\(]", actor_low)[0].strip()
                    tgt_base = re.split(r"[/\\(]", singular_target_lbl.strip().lower())[0].strip()
                    if tgt_base in _TECH_SIGN_LAYER_ACTORS:
                        singular_target_lbl = None
                    elif act_base and tgt_base and (
                        act_base == tgt_base
                        or tgt_base.startswith(act_base + " ")
                        or act_base.startswith(tgt_base + " ")
                    ):
                        singular_target_lbl = None

                if singular_target_lbl is not None:
                    jp_curr = str((le_entry.get("jp_audio") or le_entry.get("whisper_text") or "") if le_entry else "")
                    _ass_en_ev_p = _resolve_en_event_for_pl(ev, lid)
                    ass_en_curr = (_ass_en_ev_p.text or "") if _ass_en_ev_p is not None else ""
                    excluded_by_cues = (
                        _has_2p_pl_or_dual_cues(en_raw_curr, jp_curr)
                        or _has_2p_pl_or_dual_cues(ass_en_curr, "")
                    )
                    if not excluded_by_cues and is_known_actor:
                        for n_off in (-1, 1):
                            n_lid = lid + n_off
                            if not (0 <= n_lid < len(pl_dialogues)):
                                continue
                            n_ev = pl_dialogues[n_lid]
                            n_le = _lookup_le_for_event(n_lid, n_ev)
                            if _is_sign_or_song_event(n_ev, n_le):
                                continue
                            n_actor = str((n_le.get("actor") if n_le else None) or getattr(n_ev, "name", "") or "").strip().lower()
                            if n_actor != actor_low:
                                continue
                            gap_ms = (int(ev.start) - int(n_ev.end)) if n_off < 0 else (int(n_ev.start) - int(ev.end))
                            if gap_ms > 4500:
                                continue
                            _n_ass_en_ev_p = _resolve_en_event_for_pl(n_ev, n_lid)
                            n_ass_en = (_n_ass_en_ev_p.text or "") if _n_ass_en_ev_p is not None else ""
                            n_en = str((n_le.get("en_text") if n_le else None) or n_ass_en or "")
                            n_jp = str((n_le.get("jp_audio") or n_le.get("whisper_text") or "") if n_le else "")
                            if _has_2p_pl_or_dual_cues(n_en, n_jp) or _has_2p_pl_or_dual_cues(n_ass_en, ""):
                                excluded_by_cues = True
                                break
                    if not excluded_by_cues:
                        m_poly = _POLYLOGUE_SIZE_RE.search(tel_curr or "")
                        is_polylogue_n3 = bool(m_poly and int(m_poly.group(1)) >= 3)
                        if not is_polylogue_n3 and dramatic_sequences:
                            ev_start_ms = int(ev.start)
                            for seq in dramatic_sequences:
                                rng = seq.get("_range_ms")
                                if (
                                    rng
                                    and rng[0] <= ev_start_ms <= rng[1]
                                    and str(seq.get("topology_type") or "").upper() == "POLYLOGUE"
                                    and len(seq.get("characters_present") or []) >= 3
                                ):
                                    is_polylogue_n3 = True
                                    break
                        flag_payload = {
                            "code": "NUMBER_2P_MISMATCH_POLYLOGUE" if is_polylogue_n3 else "NUMBER_2P_MISMATCH",
                            "line_id": lid,
                            "ass_idx": ass_idx,
                            "snippet": f"ASS#{ass_idx} ({actor or 'unknown'} -> {singular_target_lbl}): {matched_2p_pl!r} in {_snippet(pl_clean_no_quotes, 70)}",
                            "detail": (
                                f"2nd-person plural form '{matched_2p_pl}' used for SINGULAR addressee "
                                f"'{singular_target_lbl}' in ASS#{ass_idx} without EN/JP 2P-PL or DUAL evidence."
                            ),
                        }
                        if is_polylogue_n3:
                            info_flags.append(flag_payload)
                        else:
                            amber_flags.append(flag_payload)

            # Standard 15.5b #2: F2_IGNORED_P0_CONFLICT (RED)
            if le_entry is not None and bool(le_entry.get("f2_selected")) and pl_clean_no_quotes:
                f2_reasons_c = [str(r) for r in (le_entry.get("f2_score_reasons") or [])]
                has_ver_2p_r = any(r.startswith("verified_2p_gender_mismatch:") for r in f2_reasons_c)
                has_ver_1p_r = any(r.startswith("verified_1p_gender_mismatch:") for r in f2_reasons_c)
                if has_ver_2p_r or has_ver_1p_r:
                    vgcf = le_entry.get("verified_gender_conflict_flag")
                    vgcf = vgcf if isinstance(vgcf, dict) else {}
                    has_f1_ambig = bool(str(le_entry.get("f1_ambiguity_note") or "").strip())
                    phase1_raw_c = str(le_entry.get("phase1_pl") or "")
                    nm_c = le_entry.get("notes_meta") or {}
                    checks_f2_p0: List[Tuple[str, Optional[str], Optional[str], bool]] = []
                    if has_ver_2p_r:
                        t_conf_raw = nm_c.get("obs13c_target_conf")
                        if t_conf_raw is None and sd_curr_cov is not None:
                            t_conf_raw = sd_curr_cov.get("conf")
                        t_conf_val = float(t_conf_raw or 0.0)
                        exp_2p_g: Optional[str] = None
                        if vgcf.get("person") == "2P" and vgcf.get("expected_gender"):
                            exp_2p_g = str(vgcf["expected_gender"]).upper()
                        elif m_adr:
                            ag_u = m_adr.group(2).strip().upper()
                            exp_2p_g = "FEMALE" if ag_u in ("FEMININE", "FEMALE") else ("MALE" if ag_u in ("MASCULINE", "MALE") else None)
                        off_2p = str(vgcf.get("offending_token") or "").strip() if vgcf.get("person") == "2P" else ""
                        if not off_2p and exp_2p_g and phase1_raw_c:
                            off_2p = _detect_verified_2p_gender_mismatch_f2(
                                phase1_raw_c, exp_2p_g, protected_terms=_protected_glossary_terms or None
                            ) or ""
                        checks_f2_p0.append(("2P", exp_2p_g, off_2p, (t_conf_val >= 0.95) or has_f1_ambig))
                    if has_ver_1p_r:
                        exp_1p_g: Optional[str] = None
                        is_p0_1p_spk = False
                        if vgcf.get("person") == "1P" and vgcf.get("expected_gender"):
                            exp_1p_g = str(vgcf["expected_gender"]).upper()
                            is_p0_1p_spk = True
                        if actor_low in bible_genders:
                            b_r1 = bible_records.get(actor_low, {})
                            if b_r1.get("priority") == "P0" or b_r1.get("has_verified_gender") is True or not b_r1:
                                is_p0_1p_spk = True
                                if not exp_1p_g:
                                    exp_1p_g = bible_genders[actor_low][1]
                        if not exp_1p_g:
                            m_spk_t = re.search(r"M[ÓO]WCA\s*:[^|\]]*\((MALE|FEMALE|MASCULINE|FEMININE)\)", tel_curr, re.IGNORECASE)
                            if m_spk_t:
                                sg_u = m_spk_t.group(1).upper()
                                exp_1p_g = "FEMALE" if sg_u in ("FEMALE", "FEMININE") else "MALE"
                                is_p0_1p_spk = True
                        off_1p = str(vgcf.get("offending_token") or "").strip() if vgcf.get("person") == "1P" else ""
                        if not off_1p and exp_1p_g and phase1_raw_c:
                            off_1p = _detect_verified_1p_gender_mismatch_f2(
                                phase1_raw_c, exp_1p_g, protected_terms=_protected_glossary_terms or None
                            ) or ""
                        checks_f2_p0.append(("1P", exp_1p_g, off_1p, is_p0_1p_spk or has_f1_ambig))

                    for p_kind, exp_g_k, off_tok_k, cond_ok in checks_f2_p0:
                        if not cond_ok or not exp_g_k or not off_tok_k:
                            continue
                        final_off_k = (
                            _detect_verified_2p_gender_mismatch_f2(
                                pl_clean_no_quotes, exp_g_k, protected_terms=_protected_glossary_terms or None
                            )
                            if p_kind == "2P"
                            else _detect_verified_1p_gender_mismatch_f2(
                                pl_clean_no_quotes, exp_g_k, protected_terms=_protected_glossary_terms or None
                            )
                        )
                        still_has_same = bool(
                            final_off_k
                            and (
                                final_off_k.lower() == off_tok_k.lower()
                                or re.search(rf"(?<!\w){re.escape(off_tok_k)}(?!\w)", pl_clean_no_quotes, re.IGNORECASE)
                            )
                        )
                        if still_has_same:
                            if p_kind == "2P":
                                _used_2p_g = "MASCULINE" if exp_g_k == "FEMALE" else "FEMININE"
                                if _has_consistent_p0_pl_vocative_for_2p_gender(
                                    pl_clean_no_quotes=pl_clean_no_quotes,
                                    used_2p_gender=_used_2p_g,
                                    spk_names_u=[actor] if actor else [],
                                    bible_records=bible_records,
                                    bible_genders=bible_genders,
                                    bible_alias_p0_gender=bible_alias_p0_gender,
                                    profiler_genders=profiler_genders,
                                    declensions_map=bible_declensions,
                                ):
                                    continue
                            red_flags.append(
                                {
                                    "code": "F2_IGNORED_P0_CONFLICT",
                                    "line_id": lid,
                                    "ass_idx": ass_idx,
                                    "snippet": f"ASS#{ass_idx} ({p_kind} expected={exp_g_k}, token={off_tok_k!r}): {_snippet(pl_clean_no_quotes, 70)}",
                                    "detail": (
                                        f"F2 received verified {p_kind} gender conflict ({off_tok_k!r} vs {exp_g_k}) "
                                        f"in ASS#{ass_idx} but left the conflicting token unchanged in final PL."
                                    ),
                                }
                            )
                            break

            # Standard 15.5d #4.4: VIRILE_NOUN_NONVIRILE_VERB (AMBER-SPOT)
            if pl_clean_no_quotes:
                _vir_nv_hit = _detect_virile_noun_nonvirile_verb(pl_clean_no_quotes)
                if _vir_nv_hit:
                    amber_flags.append(
                        {
                            "code": "VIRILE_NOUN_NONVIRILE_VERB",
                            "line_id": lid,
                            "ass_idx": ass_idx,
                            "snippet": f"ASS#{ass_idx}: {_vir_nv_hit!r} in {_snippet(pl_clean_no_quotes, 70)}",
                            "detail": f"Non-virile verb paired with inherently virile subject noun ({_vir_nv_hit!r}) in ASS#{ass_idx}.",
                        }
                    )

            # Standard 15.5d #4.5: INTRA_CLAUSE_TV_HYBRID (AMBER-SPOT)
            if pl_clean_no_quotes:
                _tv_hyb_hit = _detect_intra_clause_tv_hybrid(pl_clean_no_quotes)
                if _tv_hyb_hit:
                    amber_flags.append(
                        {
                            "code": "INTRA_CLAUSE_TV_HYBRID",
                            "line_id": lid,
                            "ass_idx": ass_idx,
                            "snippet": f"ASS#{ass_idx}: {_tv_hyb_hit!r} in {_snippet(pl_clean_no_quotes, 70)}",
                            "detail": f"Intra-clause formal+informal T-V hybrid ({_tv_hyb_hit!r}) in ASS#{ass_idx}.",
                        }
                    )

            # Standard 15.5b #5 / 15.5d #4.3: SCENE_DIAGNOSIS_GROUP_SINGULAR_CONFLICT (AMBER-SPOT)
            if not is_curr_mono and pl_clean_no_quotes and not has_verified_addressee_2p:
                _nm_sg = (le_entry.get("notes_meta") or {}) if le_entry else {}
                _obs_conf_sg = _nm_sg.get("obs13c_target_conf")
                _is_conf0_sg = (
                    (_obs_conf_sg is not None and float(_obs_conf_sg or 0.0) == 0.0)
                    or (_obs_conf_sg is None and not has_any_adresat_tag)
                )
                if _is_conf0_sg and not bool(_nm_sg.get("vocative_lock")):
                    _en_sg_clean = _pure_onscreen_text(re.sub(r"</?[^>]+>", "", en_raw_curr))
                    _self_is_1p_plural_group = (
                        bool(_en_sg_clean and _EN_WE_PRON_RE.search(_en_sg_clean))
                        or _has_pl_1p_plural_e1(pl_clean_no_quotes)
                    )
                    _has_pl_2p_sg_line = (
                        not _self_is_1p_plural_group
                        and not _has_pl_2p_plural_e1(pl_clean_no_quotes)
                        and _has_pl_2p_singular_e1(pl_clean_no_quotes, _en_sg_clean)
                    )
                    if _has_pl_2p_sg_line and (not _en_sg_clean or _has_en_2p_or_imperative(_en_sg_clean)):
                        _has_sg_voc_here = (
                            _has_singular_name_vocative(_en_sg_clean)
                            or _has_singular_name_vocative(pl_clean_no_quotes)
                            or bool(
                                _extract_explicit_pl_vocative_owners(
                                    pl_clean_no_quotes=pl_clean_no_quotes,
                                    spk_names_u=[actor] if actor else [],
                                    bible_records=bible_records,
                                    bible_genders=bible_genders,
                                    bible_alias_p0_gender=bible_alias_p0_gender,
                                    profiler_genders=profiler_genders,
                                    declensions_map=bible_declensions,
                                )
                            )
                        )
                        if not _has_sg_voc_here:
                            # Check boundary trigger: gap >= 4000ms OR previous dialogue speaker is generic ordinal
                            _prev_dlg_ev = None
                            _prev_dlg_actor = ""
                            for _p_i in range(lid - 1, -1, -1):
                                _p_ev = pl_dialogues[_p_i]
                                _p_le = _lookup_le_for_event(_p_i, _p_ev)
                                if _is_vector_drawing_event(_p_ev) or _is_sign_or_song_event(_p_ev, _p_le) or _is_credits_or_staff_event(_p_ev, _p_le):
                                    continue
                                _p_st = (getattr(_p_ev, "style", "") or "").lower()
                                if bool((_p_le or {}).get("is_internal_monologue")) or any(k in _p_st for k in ("italic", "thought", "internal")):
                                    continue
                                _prev_dlg_ev = _p_ev
                                _prev_dlg_actor = str((_p_le.get("actor") if _p_le else None) or getattr(_p_ev, "name", "") or "").strip()
                                break
                            _gap_prev_sg = (int(ev.start) - int(_prev_dlg_ev.end)) if _prev_dlg_ev is not None else int(ev.start)
                            _prev_is_ordinal = bool(
                                _prev_dlg_actor
                                and not _shares_generic_role_prefix(actor, _prev_dlg_actor)
                                and (
                                    _GENERIC_ORDINAL_SPEAKER_RE.match(_prev_dlg_actor)
                                    or is_generic_actor_or_category(_prev_dlg_actor)
                                )
                            )
                            if _gap_prev_sg >= 4000 or _prev_is_ordinal:
                                _bid_sg = (le_entry.get("batch_id") if le_entry else None)
                                _diag_txt_sg = batch_scene_diag.get(_bid_sg, "") if _bid_sg is not None else ""
                                if not _diag_txt_sg and len(batch_scene_diag) == 1:
                                    _diag_txt_sg = next(iter(batch_scene_diag.values()))
                                _opp_has_we = False
                                _fwd_checked = 0
                                _prev_fwd_end_sg = int(ev.end)
                                for _n_i in range(lid + 1, len(pl_dialogues)):
                                    _n_ev = pl_dialogues[_n_i]
                                    _n_le = _lookup_le_for_event(_n_i, _n_ev)
                                    if _is_vector_drawing_event(_n_ev) or _is_sign_or_song_event(_n_ev, _n_le) or _is_credits_or_staff_event(_n_ev, _n_le):
                                        continue
                                    if int(_n_ev.start) - int(ev.end) > 15000:
                                        break
                                    if (
                                        int(_n_ev.start) - _prev_fwd_end_sg >= 4000
                                        or _has_scene_boundary_between(_prev_fwd_end_sg, int(_n_ev.start), scene_boundaries_ms)
                                    ):
                                        break
                                    _prev_fwd_end_sg = max(_prev_fwd_end_sg, int(_n_ev.end))
                                    _fwd_checked += 1
                                    if _fwd_checked > 4:
                                        break
                                    _n_act = str((_n_le.get("actor") if _n_le else None) or getattr(_n_ev, "name", "") or "").strip()
                                    if (
                                        _n_act
                                        and (not actor or not _is_same_participant(actor, _n_act, bible_records))
                                        and not _shares_generic_role_prefix(actor, _n_act)
                                    ):
                                        _n_en_ev = _resolve_en_event_for_pl(_n_ev, _n_i)
                                        _n_en_txt = (_n_en_ev.text or "") if _n_en_ev is not None else str((_n_le or {}).get("en_text") or "")
                                        if _EN_WE_PRON_RE.search(_pure_onscreen_text(_n_en_txt)):
                                            _opp_has_we = True
                                            break
                                _has_diag_group = bool(_diag_txt_sg and _SCENE_DIAG_GROUP_CUE_RE.search(_diag_txt_sg))
                                _actor_is_collective_generic = bool(actor and is_generic_actor_or_category(actor))
                                _line_covered_by_cs = False
                                if le_entry:
                                    _le_oid_cs = le_entry.get("line_id")
                                    _le_loc_cs = le_entry.get("local_id")
                                    if _le_oid_cs is not None:
                                        try:
                                            if int(_le_oid_cs) in cs_covered_orig_ids:
                                                _line_covered_by_cs = True
                                        except (TypeError, ValueError):
                                            pass
                                    if not _line_covered_by_cs and _bid_sg is not None and _le_loc_cs is not None:
                                        try:
                                            if (_bid_sg, int(_le_loc_cs)) in cs_covered_batch_locals:
                                                _line_covered_by_cs = True
                                        except (TypeError, ValueError):
                                            pass
                                _group_signal_src = ""
                                if _opp_has_we:
                                    _group_signal_src = "local_we_reply"
                                elif (
                                    _prev_is_ordinal
                                    and _has_diag_group
                                    and not _actor_is_collective_generic
                                    and not _line_covered_by_cs
                                ):
                                    _group_signal_src = "ordinal_speaker+scene_diagnosis"
                                if _group_signal_src:
                                    amber_flags.append(
                                        {
                                            "code": "SCENE_DIAGNOSIS_GROUP_SINGULAR_CONFLICT",
                                            "line_id": lid,
                                            "ass_idx": ass_idx,
                                            "snippet": f"ASS#{ass_idx} ({actor or 'unknown'}, {_group_signal_src}): {_snippet(pl_clean_no_quotes, 70)}",
                                            "detail": (
                                                f"2P singular used at scene boundary/after generic speaker with conf=0.0 "
                                                f"despite group cue ({_group_signal_src}) in ASS#{ass_idx}."
                                            ),
                                        }
                                    )

    # Standard 15.5b #1: Input subsystem health checks (WHISPER_DEAD_CHANNEL, F0_DIARIZER_DEAD_CHANNEL, SCENE_SNAPPER_DEGRADED)
    ep_dialogue_non_sign_song_cnt = sum(
        1
        for i_h, ev_h in enumerate(pl_dialogues)
        if not _is_vector_drawing_event(ev_h) and not _is_sign_or_song_event(ev_h, _lookup_le_for_event(i_h, ev_h))
    )
    _sh_whisper = (subsystem_health_payload or {}).get("whisper") if isinstance(subsystem_health_payload, dict) else None
    _sh_f0 = (subsystem_health_payload or {}).get("f0_diarizer") if isinstance(subsystem_health_payload, dict) else None
    _sh_snap = (subsystem_health_payload or {}).get("scene_snapper") if isinstance(subsystem_health_payload, dict) else None

    _eff_use_whisper = (
        cli_use_whisper
        if cli_use_whisper is not None
        else (bool(_sh_whisper.get("enabled")) if isinstance(_sh_whisper, dict) and "enabled" in _sh_whisper else False)
    )
    if _eff_use_whisper and bool(cli_video_path):
        _w_dlg_total = ep_dialogue_non_sign_song_cnt
        if isinstance(_sh_whisper, dict) and _sh_whisper.get("dialogue_lines_total") is not None:
            _w_dlg_total = max(_w_dlg_total, int(_sh_whisper.get("dialogue_lines_total") or 0))
        if _w_dlg_total >= 10:
            if isinstance(_sh_whisper, dict) and "non_empty_jp_lines" in _sh_whisper:
                _w_non_empty_total = int(_sh_whisper.get("non_empty_jp_lines") or 0)
            else:
                _le_jp_cnt = sum(
                    1
                    for _le_v in line_evolutions.values()
                    if str(_le_v.get("jp_audio") or _le_v.get("whisper_text") or "").strip()
                )
                _w_non_empty_total = acoustics_whisper_non_empty_count + _le_jp_cnt
            if _w_non_empty_total == 0:
                red_flags.append(
                    {
                        "code": "WHISPER_DEAD_CHANNEL",
                        "line_id": None,
                        "ass_idx": None,
                        "snippet": f"use_whisper=True, video={Path(cli_video_path).name}, dialogue_lines={_w_dlg_total}, non_empty_jp=0",
                        "detail": (
                            f"Whisper was enabled with video '{Path(cli_video_path).name}' but returned 0 non-empty "
                            f"JP transcripts across {_w_dlg_total} dialogue lines."
                        ),
                    }
                )

    _f0_dead_reason: Optional[str] = None
    if isinstance(_sh_f0, dict):
        _f0_lib = _sh_f0.get("librosa_available")
        _f0_bt = int(_sh_f0.get("batches_total") or 0)
        _f0_bf = int(_sh_f0.get("batches_failed") or 0)
        _f0_tags = int(_sh_f0.get("speaker_tags_count") or 0)
        if _f0_lib is False and (bool(cli_video_path) or _f0_bt > 0):
            _f0_dead_reason = "librosa_unavailable"
        elif _f0_bf > 0 and _f0_tags == 0:
            _f0_dead_reason = f"batches_failed={_f0_bf}/{_f0_bt}, speaker_tags=0"
    if _f0_dead_reason is None:
        _f0_degs = [d for d in degradation_warnings if str(d.get("subsystem") or "") == "speaker_diarizer"]
        if _f0_degs:
            _f0_dead_reason = f"degradation:{_f0_degs[0].get('error_type', 'error')}"
    if _f0_dead_reason is not None:
        amber_flags.append(
            {
                "code": "F0_DIARIZER_DEAD_CHANNEL",
                "line_id": None,
                "ass_idx": None,
                "snippet": f"F0 diarizer degraded ({_f0_dead_reason})",
                "detail": f"Speaker F0 diarizer reported unavailable or failed channel ({_f0_dead_reason}).",
            }
        )

    _snap_deg_reason: Optional[str] = None
    if isinstance(_sh_snap, dict):
        _cs_st = str(_sh_snap.get("cuts_status") or "").lower()
        _bs_st = str(_sh_snap.get("black_status") or "").lower()
        if _cs_st in ("timeout", "error") or _bs_st in ("timeout", "error") or _sh_snap.get("error"):
            _snap_deg_reason = f"cuts={_cs_st or 'n/a'}, black={_bs_st or 'n/a'}, err={_sh_snap.get('error') or '-'}"
    if _snap_deg_reason is None:
        _sn_degs = [d for d in degradation_warnings if str(d.get("subsystem") or "") == "scene_snapper"]
        if _sn_degs:
            _snap_deg_reason = f"degradation:{_sn_degs[0].get('error_type', 'error')}"
    if _snap_deg_reason is not None:
        info_flags.append(
            {
                "code": "SCENE_SNAPPER_DEGRADED",
                "line_id": None,
                "ass_idx": None,
                "snippet": f"scene_snapper degraded ({_snap_deg_reason})",
                "detail": f"FFmpeg scene_snapper degraded during episode processing ({_snap_deg_reason}).",
            }
        )

    # Standard 15.5b #4: INTRA_TURN_2P_NUMBER_DRIFT (AMBER-SPOT)
    _drift_items_e1: List[Dict[str, Any]] = []
    for _d_idx, _d_ev in enumerate(pl_dialogues):
        _d_le = _lookup_le_for_event(_d_idx, _d_ev)
        _d_en_ev = _resolve_en_event_for_pl(_d_ev, _d_idx)
        _d_en_raw = (_d_en_ev.text or "") if _d_en_ev is not None else str((_d_le or {}).get("en_text") or "")
        _d_en_clean = _pure_onscreen_text(re.sub(r"</?[^>]+>", "", _d_en_raw))
        _d_pl_raw = _d_ev.text or ""
        _d_pl_nq = _pure_onscreen_text(_QUOTE_MASK_RE.sub(" ", _strip_ass_blocks(_d_pl_raw)))
        _d_actor = str((_d_le.get("actor") if _d_le else None) or getattr(_d_ev, "name", "") or "").strip()
        _d_st = (getattr(_d_ev, "style", "") or "").lower()
        _d_is_sign = _is_sign_or_song_event(_d_ev, _d_le) or _is_vector_drawing_event(_d_ev) or _is_credits_or_staff_event(_d_ev, _d_le)
        _d_is_mono = bool(
            (_d_le.get("is_internal_monologue") if _d_le else False)
            or any(k in _d_st for k in ("italic", "thought", "internal"))
            or getattr(_d_ev, "italic", 0) in (1, -1)
            or _is_whole_line_italic(_d_pl_raw)
        )
        _d_voc_lock = bool(
            ((_d_le.get("notes_meta") or {}).get("vocative_lock") if _d_le else False)
            or _has_singular_name_vocative(_d_pl_nq)
            or bool(
                _extract_explicit_pl_vocative_owners(
                    pl_clean_no_quotes=_d_pl_nq,
                    spk_names_u=[_d_actor] if _d_actor else [],
                    bible_records=bible_records,
                    bible_genders=bible_genders,
                    bible_alias_p0_gender=bible_alias_p0_gender,
                    profiler_genders=profiler_genders,
                    declensions_map=bible_declensions,
                )
            )
        )
        _drift_items_e1.append(
            {
                "id": _d_idx,
                "speaker": _d_actor,
                "start_ms": int(_d_ev.start),
                "end_ms": int(_d_ev.end),
                "en": _d_en_clean,
                "pl": _d_pl_raw,
                "jp_audio": str((_d_le or {}).get("jp_audio") or ""),
                "is_sign": _d_is_sign,
                "is_song": bool((_d_le or {}).get("is_song")),
                "is_internal_monologue": _d_is_mono,
                "vocative_lock": _d_voc_lock,
            }
        )
    _intra_drift_map = _detect_intra_turn_2p_number_drift(_drift_items_e1)
    if _intra_drift_map:
        _visited_drift_pos: Set[int] = set()
        for _dp in sorted(_intra_drift_map.keys()):
            if _dp in _visited_drift_pos:
                continue
            _comp: Set[int] = {_dp}
            _stack = [_dp]
            while _stack:
                _cur_d = _stack.pop()
                for _nb_d in _intra_drift_map.get(_cur_d, []):
                    if _nb_d not in _comp:
                        _comp.add(_nb_d)
                        _stack.append(_nb_d)
            _visited_drift_pos.update(_comp)
            _comp_sorted = sorted(_comp)
            _rep_pos = _comp_sorted[-1]
            _rep_item = _drift_items_e1[_rep_pos]
            _pair_lbl = ", ".join(f"ASS#{p + 1}" for p in _comp_sorted)
            amber_flags.append(
                {
                    "code": "INTRA_TURN_2P_NUMBER_DRIFT",
                    "line_id": _rep_pos,
                    "ass_idx": _rep_pos + 1,
                    "snippet": f"{_pair_lbl} ({_rep_item['speaker']}): {_snippet(_pure_onscreen_text(_rep_item['pl']), 70)}",
                    "detail": (
                        f"Same speaker '{_rep_item['speaker']}' mixed 2P plural and 2P singular forms "
                        f"within a single continuous turn ({_pair_lbl})."
                    ),
                }
            )

    # Standard 16.0a: INTRA_TURN_2P_GENDER_DRIFT (RED — telemetry-independent)
    red_flags.extend(
        _detect_intra_turn_2p_gender_drift(
            _drift_items_e1,
            protected_terms=_protected_glossary_terms or None,
        )
    )

    # Standard 15.5b #6: PROFILER_GLOSSARY_SELF_CONFLICT (AMBER-SPOT) & GLOSSARY_TRUNCATION_PRESSURE (INFO)
    _effective_gloss_prov = {**profiler_glossary_provenance, **series_bible_glossary_provenance}
    amber_flags.extend(
        _detect_profiler_glossary_self_conflict(
            profiler_glossary_entries=profiler_glossary_entries,
            domain_expertise=profiler_domain_expertise,
            danger_lines=profiler_danger_lines,
            glossary_provenance=_effective_gloss_prov,
        )
    )

    _trunc_candidates: List[Tuple[str, str]] = []
    if _effective_gloss_prov:
        _combined_g_ref = {**dict(profiler_glossary_entries), **series_bible_locked_glossary}
        for _gk, _gprov in _effective_gloss_prov.items():
            if str(_gprov).strip().lower() == "profiler_new":
                _gv = _combined_g_ref.get(_gk)
                if _gv:
                    _trunc_candidates.append((_gk, _gv))
    else:
        _trunc_candidates = list(profiler_glossary_entries)

    _ep_en_pl_pairs_trunc: List[Tuple[str, str]] = []
    for _ti, _tev in enumerate(pl_dialogues):
        if _is_vector_drawing_event(_tev):
            continue
        _tle = _lookup_le_for_event(_ti, _tev)
        if _is_credits_or_staff_event(_tev, _tle):
            continue
        _ten_ev = _resolve_en_event_for_pl(_tev, _ti)
        _ten_txt = _pure_onscreen_text((_ten_ev.text or "") if _ten_ev is not None else str((_tle or {}).get("en_text") or ""))
        _tpl_txt = _pure_onscreen_text(_strip_ass_blocks(_tev.text or ""))
        if _ten_txt and _tpl_txt:
            _ep_en_pl_pairs_trunc.append((_ten_txt, _tpl_txt))

    _seen_trunc_keys: Set[str] = set()
    for _t_en_g, _t_pl_g in _trunc_candidates:
        _tk_low = str(_t_en_g or "").strip().lower()
        if not _tk_low or _tk_low in _seen_trunc_keys:
            continue
        _seen_trunc_keys.add(_tk_low)
        _pl_toks_g = [w.lower() for w in re.findall(r"[A-Za-zĄĆĘŁŃÓŚŹŻąćęłńóśźż]+", str(_t_pl_g or "")) if len(w) >= 2]
        if len(_pl_toks_g) < 2:
            continue
        _en_pat_g = re.compile(rf"\b{re.escape(str(_t_en_g).strip())}(?:s|es)?\b", re.IGNORECASE)
        _stems_g = [
            (w[: max(3, len(w) - 2)] if len(w) >= 5 else (w[: max(2, len(w) - 1)] if len(w) >= 3 else w))
            for w in _pl_toks_g
        ]
        _en_hits_g = 0
        _pl_full_hits_g = 0
        for _ep_en_s, _ep_pl_s in _ep_en_pl_pairs_trunc:
            if _en_pat_g.search(_ep_en_s):
                _en_hits_g += 1
                _pl_low_s = _ep_pl_s.lower()
                if all(re.search(rf"\b{re.escape(st)}", _pl_low_s) for st in _stems_g):
                    _pl_full_hits_g += 1
        if _en_hits_g >= 1 and (_pl_full_hits_g / float(_en_hits_g)) < 0.75:
            _ratio_g = _pl_full_hits_g / float(_en_hits_g)
            info_flags.append(
                {
                    "code": "GLOSSARY_TRUNCATION_PRESSURE",
                    "line_id": None,
                    "ass_idx": None,
                    "snippet": f"{_t_en_g!r} -> {_t_pl_g!r}: full={_pl_full_hits_g}/{_en_hits_g} ({_ratio_g * 100:.0f}% < 75%)",
                    "detail": (
                        f"New multi-word profiler glossary term '{_t_en_g}' -> '{_t_pl_g}' appeared in full "
                        f"in only {_pl_full_hits_g}/{_en_hits_g} ({_ratio_g * 100:.0f}%) EN occurrences."
                    ),
                }
            )

    # Standard 15.5b #7: MIRROR_SIGN_TYPO_DRIFT (AMBER-SPOT)
    amber_flags.extend(
        _detect_mirror_sign_typo_drift(
            pl_dialogues=pl_dialogues,
            en_resolver=_resolve_en_event_for_pl,
            le_lookup=_lookup_le_for_event,
        )
    )

    # Standard 15.5b #8: CROSS_EPISODE_RECAP_DRIFT (AMBER-SPOT, optional --prev-en / --prev-pl)
    if prev_en_path and prev_pl_path:
        amber_flags.extend(
            _detect_cross_episode_recap_drift(
                prev_en_path=prev_en_path,
                prev_pl_path=prev_pl_path,
                curr_pl_dialogues=pl_dialogues,
                curr_en_resolver=_resolve_en_event_for_pl,
                curr_le_lookup=_lookup_le_for_event,
                protected_terms=_protected_glossary_terms or None,
            )
        )

    # Standard 15.0b-4 (RC-OFF-9): Deduplicate GENDER_2P_MISMATCH / PLURAL_VIRILITY_CONFLICT family per ass_idx
    _GENDER_VIRILITY_FAMILY = frozenset({"GENDER_2P_MISMATCH", "PLURAL_VIRILITY_CONFLICT"})
    _deduped_amber: List[Dict[str, Any]] = []
    _seen_gv_ass_idx: Set[int] = set()
    for _af in amber_flags:
        _af_code = _af.get("code")
        _af_idx = _af.get("ass_idx")
        if _af_code in _GENDER_VIRILITY_FAMILY and _af_idx is not None:
            _af_idx_int = int(_af_idx)
            if _af_idx_int in _seen_gv_ass_idx:
                info_flags.append({**_af, "deduplicated_from_amber": True})
                continue
            _seen_gv_ass_idx.add(_af_idx_int)
        _deduped_amber.append(_af)
    amber_flags = _deduped_amber

    if red_flags or len(amber_flags) >= 4:
        status = "RED"
        exit_code = 1
    elif amber_flags:
        status = "AMBER-SPOT"
        exit_code = 2
    else:
        status = "GREEN"
        exit_code = 0

    # Rule 5 (12.3.1a): HEALTH_SUMMARY (INFO only — never affects red_flags/amber_flags/status/exit_code)
    if pricing_net_pln is None:
        cost_str = "n/a"
    elif pricing_savings_ratio is not None and pricing_savings_ratio > 0:
        cost_str = f"{pricing_net_pln:.2f} PLN (-{pricing_savings_ratio * 100:.1f}%)"
    else:
        cost_str = f"{pricing_net_pln:.2f} PLN"
    f1_flex_pct = round(100.0 * f1_flex_batches / f1_total_batches, 1) if f1_total_batches > 0 else 0.0
    f2_flex_pct = round(100.0 * f2_flex_batches / f2_total_batches, 1) if f2_total_batches > 0 else 0.0
    health_line = (
        f"[INFO] HEALTH_SUMMARY: cost={cost_str} | "
        f"Flex F1={f1_flex_batches}/{f1_total_batches} ({f1_flex_pct:.1f}%) "
        f"F2={f2_flex_batches}/{f2_total_batches} ({f2_flex_pct:.1f}%) | "
        f"retries={retry_count} | K15_guarded={k15_guarded_count}"
    )
    health_summary = {
        "level": "INFO",
        "cost_net_pln": round(pricing_net_pln, 2) if pricing_net_pln is not None else None,
        "savings_ratio": round(pricing_savings_ratio, 4) if pricing_savings_ratio is not None else None,
        "f1_flex_batches": f1_flex_batches,
        "f1_total_batches": f1_total_batches,
        "f1_flex_pct": f1_flex_pct,
        "f2_flex_batches": f2_flex_batches,
        "f2_total_batches": f2_total_batches,
        "f2_flex_pct": f2_flex_pct,
        "retries": retry_count,
        "k15_guarded": k15_guarded_count,
        "line": health_line,
    }

    # 13.x-4a: COVERAGE_SUMMARY (INFO only — never affects red_flags/amber_flags/status/exit_code)
    def _fmt_cov(num: int, den: int) -> Tuple[Optional[float], str]:
        if den <= 0:
            return None, "0/0 (n/a)"
        pct = round(100.0 * num / den, 1)
        return pct, f"{num}/{den} ({pct:.1f}%)"

    cov_1p_pct, cov_1p_str = _fmt_cov(cov_1p_covered, cov_1p_total)
    cov_2p_sg_pct, cov_2p_sg_str = _fmt_cov(cov_2p_sg_covered, cov_2p_sg_total)
    cov_2p_blind_pct, cov_2p_blind_str = _fmt_cov(cov_2p_en_blind, cov_2p_en_total)
    cov_tv_pct, cov_tv_str = _fmt_cov(cov_tv_hint_present, cov_tv_eligible_2p)
    coverage_line = (
        f"[INFO] COVERAGE_SUMMARY: 1P_gender_cov={cov_1p_str} | "
        f"2P_gender_cov={cov_2p_sg_str} | "
        f"2P_blind={cov_2p_blind_str} | "
        f"TV_hint_cov={cov_tv_str}"
    )
    coverage_summary = {
        "level": "INFO",
        "1P_gender_cov": {"covered": cov_1p_covered, "total": cov_1p_total, "pct": cov_1p_pct},
        "2P_gender_cov": {"covered": cov_2p_sg_covered, "total": cov_2p_sg_total, "pct": cov_2p_sg_pct},
        "2P_blind_lines": {
            "blind": cov_2p_en_blind,
            "total": cov_2p_en_total,
            "pct": cov_2p_blind_pct,
            "conf0": cov_2p_blind_conf0,
            "obs13c_suppressed": cov_2p_blind_obs13c_suppressed,
        },
        "TV_hint_cov": {"covered": cov_tv_hint_present, "total": cov_tv_eligible_2p, "pct": cov_tv_pct},
        "line": coverage_line,
    }

    metrics = {
        "pl_dialogue_count": len(pl_dialogues),
        "en_dialogue_count": len(en_dialogues),
        "dropped_clutter_count": dropped_clutter_count,
        "srt_split_extra": srt_split_extra,
        "applied_override_file": applied_override_path,
        "anonymous_ratio": anonymous_ratio,
        "red_count": len(red_flags),
        "amber_count": len(amber_flags),
        "max_cps": round(max_cps, 2),
        "max_cpl": max_cpl,
        "health_summary": health_summary,
        "coverage_summary": coverage_summary,
    }
    if len(red_flags) == 0 and len(amber_flags) >= 4:
        status_hdr = f"{status} (exit_code={exit_code}, amber_escalation>=4)"
    else:
        status_hdr = f"{status} (exit_code={exit_code})"
    summary = (
        f"E1 GATE: {status_hdr} | "
        f"RED={len(red_flags)} | AMBER-SPOT={len(amber_flags)} | "
        f"Dialogues PL={len(pl_dialogues)}/EN={len(en_dialogues)} | "
        f"max_CPS={metrics['max_cps']} | max_CPL={max_cpl}"
    )
    return {
        "status": status,
        "exit_code": exit_code,
        "red_flags": red_flags,
        "amber_flags": amber_flags,
        "info_flags": info_flags,
        "metrics": metrics,
        "health_summary": health_summary,
        "coverage_summary": coverage_summary,
        "summary": summary,
    }


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Offline E1 Quality Gate for AVT pipeline artifacts (0.00 PLN).")
    parser.add_argument("--events", required=True, help="Path to episode *_events.jsonl")
    parser.add_argument("--pl", required=True, help="Path to final Polish *.ass / *.srt subtitles")
    parser.add_argument("--en", required=True, help="Path to source English *.en.ass / *.srt subtitles")
    parser.add_argument("--prev-en", default=None, help="Optional previous episode English subtitles for cold-open recap check")
    parser.add_argument("--prev-pl", default=None, help="Optional previous episode Polish subtitles for cold-open recap check")
    parser.add_argument("--json", action="store_true", dest="as_json", help="Emit structured JSON report to stdout")
    args = parser.parse_args(argv)

    result = evaluate_episode_e1(
        args.events,
        args.pl,
        args.en,
        prev_en_path=args.prev_en,
        prev_pl_path=args.prev_pl,
    )
    if args.as_json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print(result["summary"])
        hs = result.get("health_summary") or {}
        if hs.get("line"):
            print(hs["line"])
        cs = result.get("coverage_summary") or {}
        if cs.get("line"):
            print(cs["line"])
        for flag in result["red_flags"]:
            print(f"[RED] {flag['code']} (line_id={flag['line_id']}, ass_idx={flag['ass_idx']}): {flag['snippet']}")
        for flag in result["amber_flags"]:
            print(f"[AMBER-SPOT] {flag['code']} (line_id={flag['line_id']}, ass_idx={flag['ass_idx']}): {flag['snippet']}")
        for flag in result.get("info_flags") or []:
            print(f"[INFO] {flag['code']} (line_id={flag['line_id']}, ass_idx={flag['ass_idx']}): {flag['snippet']}")
    return int(result["exit_code"])


if __name__ == "__main__":
    raise SystemExit(main())

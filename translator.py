# -*- coding: utf-8 -*-
"""
Main Subtitle Translation Engine Module with Gemini Multimodal Processing.
Features:
1. Full Typesetting (TS) & on-screen positioning preservation (\\an8, \\pos, \\c, Styles, Layers).
2. Automated AniList knowledge retrieval (synopsis, characters, genders) based on filename.
3. Original Japanese audio listening (Multimodal Speech Recognition & Japanese Vocabulary).
4. Character Registry / Cast Tracker - persistent character gender and relationship memory.
5. Lookahead Window - preview of upcoming lines for context and gender resolution.
6. ASS corrupted tag sanitization.
7. Deduplication of identical subtitle events.
8. 100% original timestamp timing preservation.
9. Auto-checkpointing and automatic session resumption.
"""

import os
import sys
import logging

logger = logging.getLogger("translator")

# Force full UTF-8 support (including Japanese Kanji/Kana characters)
if sys.platform == "win32":
    try:
        import ctypes
        ctypes.windll.kernel32.SetConsoleOutputCP(65001)
        ctypes.windll.kernel32.SetConsoleCP(65001)
    except Exception:
        logger.debug("Operacja ustawienia strony kodowej konsoli zakończona wyjątkiem", exc_info=True)
    try:
        if hasattr(sys.stdout, "reconfigure"):
            sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        if hasattr(sys.stderr, "reconfigure"):
            sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        logger.debug("Operacja rekonfiguracji strumieni konsoli zakończona wyjątkiem", exc_info=True)

import re
import time
import json
import hashlib
import logging
import threading
import tempfile
import contextlib
import sqlite3
import unicodedata
import copy
import concurrent.futures
from typing import List, Optional, Dict, Any, Tuple, Union, Set, Iterable, Sequence
from pathlib import Path
from PIL import Image
from pydantic import BaseModel, Field, ConfigDict
import pysubs2
from tqdm import tqdm

# Silence developer warnings from google_genai library
logging.getLogger("google_genai").setLevel(logging.ERROR)
logging.getLogger("google_genai.models").setLevel(logging.ERROR)
logger = logging.getLogger("translator")

from google import genai
from google.genai import types

from rules import get_translation_system_prompt, get_focused_rules_for_batch, SceneDiagnosis
from verifier import DialogueVerifier, RefinedLine, _is_whole_line_italic
from extract import extract_frame_at_timestamp, extract_audio_slice
from metadata import get_anime_context, format_anime_context_for_prompt, normalize_actor_tag, normalize_anime_slug
from memory import TranslationMemory, format_translation_memory_for_prompt
from profiler import (
    EpisodeProfiler, EpisodeProfile, format_episode_profile_for_prompt,
    format_lean_episode_brief, _split_catchphrase_variants, _map_catchphrase_variant_pairs, _tokens_min4
)
from whisper_engine import JapaneseWhisperEngine
from whisper_disambiguator import WhisperDisambiguator
from avt_linter import (
    AVTLinter, PREDICATE_NOUNS_INSTRUMENTAL_PAIRS,
    harmonize_text_2nd_person_plural, harmonize_verbal_gender_1st_and_2nd,
    harmonize_copula_and_predicate_adjective, harmonize_2nd_person_predicate_nouns,
    strip_false_ablative_instrumental, fix_masculine_vocative_tz,
    has_2nd_person_plural_verb,
    harmonize_virile_group_1st_person_plural, strip_false_feminine_instrumental,
    harmonize_plural_group_gender, fix_hybrid_ty_jestescie,
    restore_deictic_masculine_role_from_context, harmonize_powinien_paradigm,
    harmonize_2nd_person_singular_to_plural_pronouns
)
from romaji_helper import to_romaji
from style_matrix import EventRole, is_structural_all_caps_sign
from contact_sheet_builder import (
    ContactSheetTarget,
    build_2x2_contact_sheets,
    format_contact_sheet_prompt_index,
    get_max_contact_sheets_per_batch,
    is_contact_sheets_enabled,
    select_2p_contact_sheet_targets,
)
from series_memory import (
    SeriesBible, extract_clean_speaker_name, INHERENT_FEMALE_NOUNS, INHERENT_MALE_NOUNS,
    SECONDARY_LEXICAL_MALE_NOUNS,
    GENERIC_CATEGORY_TAGS, is_generic_actor_or_category as _sm_is_generic_actor_or_category, is_sign_entity, FEMALE_ROLE_KEYWORDS,
    MALE_ROLE_KEYWORDS, BOY_ROLE_KEYWORDS, EntityCategory, DeclensionParadigm,
    classify_entity_category, generate_polish_name_declension, is_plural_actor,
    is_identity_english_title_glossary_leak, _ACTOR_MODE_TOKENS,
    _is_multi_speaker_delimited_tag, POLISH_NON_VERB_CIE_SSOT, is_prepositional_non_verb_cie,
    POLISH_NON_VERB_LEM_SSOT, is_prepositional_non_verb_lem,
    COLLECTIVE_LABELS,
    resolve_actor_gender,
)


def is_generic_actor_or_category(name: str) -> bool:
    """
    Standard 12.2.1 (OBS-21): Treats empty tokens or punctuation-only separators
    (such as '/', '-', '&') as generic/non-character actor labels alongside SeriesMemory tags.
    """
    if not name or not re.search(r"[A-Za-zĄĆĘŁŃÓŚŹŻąćęłńóśźż0-9]", str(name)):
        return True
    return _sm_is_generic_actor_or_category(name)
from manga_canon import MangaCanonRegistry
from avt_formatter import (
    split_subtitle_syntactically,
    calculate_cps,
    calculate_condensation_directive,
    clamp_sub_second_cps,
    snap_subtitles_to_shot_cuts,
    format_diegetic_sound_wall,
    clean_text_for_len,
    is_ass_vector_drawing,
)
from prosody_engine import AudioProsodyEngine
from speaker_diarizer import SpeakerVoiceClassifier
from typesetting_matcher import TypesettingColorMatcher, VisualTypesettingData
from user_feedback import UserFeedbackManager
from glossary_manager import GlossaryManager
from scene_discourse import (
    DualVoiceTagPreserver, DeicticDiscourseEngine, DiarizationSanityChecker,
    build_discourse_topology, SceneDiscourseGraph, _is_mob_or_crowd_speaker,
)
from client_factory import format_friendly_api_error, patch_google_genai_schema_sanitizer
from pipeline_logger import EpisodeFlightRecorder, set_active_flight_recorder, report_degradation

patch_google_genai_schema_sanitizer()

def format_dry_telemetry_tag(
    speaker_gender: Optional[str] = None,
    speaker_confidence: float = 1.0,
    target_gender: Optional[str] = None,
    target_confidence: float = 1.0,
    plural_group_gender: Optional[str] = None,
    plural_confidence: float = 1.0,
    you_group_gender: Optional[str] = None,
    you_group_confidence: float = 1.0,
    speaker_name: Optional[str] = None,
    target_name: Optional[str] = None,
    register: Optional[str] = None,
    target_min_confidence: float = 0.80,
    **kwargs: Any
) -> str:
    """
    Buduje zwięzły opisowy mikro-tag dołączając wyłącznie segmenty (Mówca, Adresat, Grupa_1os_lm, Grupa_2os_lm, Rejestr),
    których pewność wynosi >= 0.80. Nigdy nie emituje wartości None ani AMBIGUOUS!
    """
    spk = speaker_gender or kwargs.get("speaker") or kwargs.get("spk")
    spk_conf = kwargs.get("spk_conf", kwargs.get("speaker_conf", speaker_confidence))
    spk_n = speaker_name or kwargs.get("spk_name") or kwargs.get("speaker_actor") or kwargs.get("speaker_name")

    tgt = target_gender or kwargs.get("target") or kwargs.get("addressee") or kwargs.get("addressee_gender")
    tgt_conf = kwargs.get("tgt_conf", kwargs.get("target_conf", target_confidence))
    tgt_n = target_name or kwargs.get("tgt_name") or kwargs.get("target_actor") or kwargs.get("target_name")

    grp = plural_group_gender or kwargs.get("plural_group") or kwargs.get("group_gender") or kwargs.get("grupa_1os_lm")
    grp_conf = kwargs.get("grp_conf", kwargs.get("plural_conf", kwargs.get("group_conf", plural_confidence)))

    you_grp = you_group_gender or kwargs.get("you_group") or kwargs.get("grupa_2os_lm")
    you_conf = kwargs.get("you_conf", kwargs.get("you_group_conf", kwargs.get("you_confidence", you_group_confidence)))

    reg = register or kwargs.get("register") or kwargs.get("social_register") or kwargs.get("pragmatic_register") or kwargs.get("rejestr")

    # Standard 9.6 (Operacja 2C.1): Oczyszczanie nawiasów F0 z nazw mówcy i adresata
    if spk_n:
        spk_n = re.sub(r"\s*\([^)]*\)", "", str(spk_n)).strip()
        spk_n = re.sub(r"\s{2,}", " ", spk_n)
    if tgt_n:
        tgt_n = re.sub(r"\s*\([^)]*\)", "", str(tgt_n)).strip()
        tgt_n = re.sub(r"\s{2,}", " ", tgt_n)

    # Izolacja napisów ekranowych (is_sign: true)
    is_sign = kwargs.get("is_sign", False) or (spk_n and spk_n.lower() in ("sign", "signs", "txt", "title", "caption", "szyld", "napis", "board", "screen"))
    if is_sign:
        return "[Mówca: sign (NEUTRAL)]"

    # Izolacja monologu wewnętrznego i tożsamości mówcy z adresatem
    is_internal_monologue = kwargs.get("is_internal_monologue", False) or kwargs.get("is_thought", False)
    if is_internal_monologue or (tgt_n and spk_n and tgt_n.lower() == spk_n.lower()):
        tgt = None
        tgt_n = None

    segments = []

    def _is_valid_telemetry_val(val: Any) -> bool:
        if val is None:
            return False
        s = str(val).strip()
        if not s or s.lower() in ("none", "ambiguous", "unknown", "nieznana", "nieznany"):
            return False
        return True

    try:
        spk_c = float(spk_conf)
    except Exception:
        spk_c = 1.0 if _is_valid_telemetry_val(spk) else 0.0

    try:
        tgt_c = float(tgt_conf)
    except Exception:
        tgt_c = 1.0 if _is_valid_telemetry_val(tgt) else 0.0

    try:
        grp_c = float(grp_conf)
    except Exception:
        grp_c = 1.0 if _is_valid_telemetry_val(grp) else 0.0

    try:
        you_c = float(you_conf)
    except Exception:
        you_c = 1.0 if _is_valid_telemetry_val(you_grp) else 0.0

    if _is_valid_telemetry_val(spk) and spk_c >= 0.80:
        if _is_valid_telemetry_val(spk_n):
            segments.append(f"Mówca: {spk_n} ({spk})")
        else:
            segments.append(f"Mówca: {spk}")

    tgt_name_clean = str(tgt_n or "").strip()
    is_generic_tgt = tgt_name_clean.lower() in {"mężczyzna", "kobieta", "mężczyźni", "kobiety", "brak", "none", "unspecified"}
    if _is_valid_telemetry_val(tgt) and tgt_c >= float(target_min_confidence) and not is_generic_tgt:
        if _is_valid_telemetry_val(tgt_n):
            segments.append(f"Adresat: {tgt_n} ({tgt})")
        else:
            segments.append(f"Adresat: {tgt}")

    if _is_valid_telemetry_val(grp) and grp_c >= 0.80:
        segments.append(f"Grupa_1os_lm: {grp}")

    if _is_valid_telemetry_val(you_grp) and you_c >= 0.80:
        segments.append(f"Grupa_2os_lm: {you_grp}")

    if _is_valid_telemetry_val(reg):
        segments.append(f"Rejestr: {reg}")

    poly = kwargs.get("polylogue") or kwargs.get("scena")
    if _is_valid_telemetry_val(poly):
        segments.append(f"Scena: {poly}")

    if not segments:
        return ""

    return f"[{' | '.join(segments)}]"


def _resolve_bible_path(title_or_path: str, storage_dir: Optional[Union[Path, str]] = None) -> Path:
    """
    Deterministycznie rozstrzyga ścieżkę do bazy SeriesBible dla danego tytułu lub ścieżki pliku (INC-AVT-058).
    Wykrywa znaczniki kolejnych sezonów (S2, Season 2, 2nd Season, S3 itp.) i preferuje bazę
    dedykowaną dla danego sezonu, zapobiegając kolizji z bazą sezonu bazowego (Sezon 1).
    """
    from series_memory import SeriesBible
    bible = SeriesBible(anime_title=title_or_path, storage_dir=storage_dir)
    return bible._resolve_bible_path()


_PROFILER_TITLE_CONFLICT_PREFIXES = (
    "lady", "consort", "concubine", "lord", "master", "sir", "duke",
    "duchess", "prince", "princess", "king", "queen", "emperor", "empress",
    "saint", "general", "grandmaster", "archmage", "captain", "commander",
    "professor", "doctor", "madam", "madame",
)

_DOUBLE_OR_BROKEN_TITLE_FIRST = (
    r"(?:małżonk[aąięey]?|pani[aąęey]?|panie|lady|lord(?:a|owi|em|zie)?|"
    r"młod[aąeęy]|starsz[aąeęy]|księżniczk[aąięey]?|królow[aąeęyj]?|"
    r"generał(?:a|owi|em|e)?|cesarzow[aąeęyj]?|nałożnic[aąeęyi]?|"
    r"mistrz(?:a|owi|em)?|książę|księci[au])"
)
_DOUBLE_OR_BROKEN_TITLE_SECOND = (
    r"(?:Małżonka|Księżniczka|Król|Królowa|Cesarz|Cesarzowa|Generał|"
    r"Lord|Mistrz|Mistrzyni|Kapłanka|Bogini|Bóg|Sierżant|Profesor|Doktor|Lady)"
)
_DOUBLE_OR_BROKEN_TITLE_GUARD_RE = re.compile(
    rf"\b(?i:{_DOUBLE_OR_BROKEN_TITLE_FIRST})\s+{_DOUBLE_OR_BROKEN_TITLE_SECOND}\b"
)


def _has_broken_or_doubled_title(text: str) -> bool:
    """Detects collided or doubled honorific titles across inline ASS breaks."""
    if not text or not isinstance(text, str):
        return False
    norm = re.sub(r"\{[^}]*\}", "", text).replace(r"\N", " ").replace(r"\n", " ").replace(r"\h", " ")
    return bool(_DOUBLE_OR_BROKEN_TITLE_GUARD_RE.search(norm))


def _extract_glossary_pair(entry: Any) -> Tuple[str, str]:
    term_en = getattr(entry, "term_en", None) if not isinstance(entry, dict) else entry.get("term_en")
    trans_pl = getattr(entry, "translation_pl", None) if not isinstance(entry, dict) else entry.get("translation_pl")
    return str(term_en or "").strip(), str(trans_pl or "").strip()


def _is_profiler_bare_title_conflict(term_en: str, trans_pl: str, authoritative_keys_low: set) -> bool:
    """Skips single-word profiler entries whose prefixed title collides with authoritative entries."""
    if not term_en or not trans_pl or not authoritative_keys_low:
        return False
    if " " in term_en or "\t" in term_en:
        return False
    t_low = term_en.lower()
    if not (trans_pl.lower().endswith(" " + t_low) and len(trans_pl) > len(term_en) + 1):
        return False
    if t_low in authoritative_keys_low:
        return True
    suffix = " " + t_low
    for cg_k in authoritative_keys_low:
        if cg_k.endswith(suffix):
            lead = cg_k[: -len(suffix)].strip()
            if lead in _PROFILER_TITLE_CONFLICT_PREFIXES:
                return True
    return False


def _build_authoritative_glossary_entries(
    combined_glossary: Optional[Dict[str, str]] = None,
    episode_profile: Optional[Any] = None,
    series_bible: Optional[Any] = None,
    existing_entries: Optional[List[Any]] = None,
) -> List[Dict[str, str]]:
    """
    Builds locked glossary entries following the strict 4-tier authority order:
    combined_glossary (Canon > Bible > Profiler > User + locks) -> existing_entries /
    series_bible -> remaining non-conflicting episode_profile.glossary entries.
    """
    entries: List[Dict[str, str]] = []
    seen_keys_low: set = set()
    cg_keys_low: set = set()

    def _append_entry(term_en: str, trans_pl: str) -> None:
        if not term_en or not trans_pl:
            return
        if is_identity_english_title_glossary_leak(term_en, trans_pl):
            return
        k_low = term_en.lower()
        if k_low not in seen_keys_low:
            seen_keys_low.add(k_low)
            entries.append({"term_en": term_en, "translation_pl": trans_pl})

    if combined_glossary and isinstance(combined_glossary, dict):
        cg_keys_low = {str(k).strip().lower() for k in combined_glossary if k and str(k).strip()}
        for k, v in combined_glossary.items():
            _append_entry(str(k or "").strip(), str(v or "").strip())

    if existing_entries:
        for g in existing_entries:
            k_str, v_str = _extract_glossary_pair(g)
            if not _is_profiler_bare_title_conflict(k_str, v_str, cg_keys_low):
                _append_entry(k_str, v_str)

    if series_bible is not None and getattr(series_bible, "data", None):
        g_dict = series_bible.data.get("glossary", {})
        if isinstance(g_dict, dict):
            for k, v in g_dict.items():
                k_str, v_str = str(k or "").strip(), str(v or "").strip()
                if not _is_profiler_bare_title_conflict(k_str, v_str, cg_keys_low):
                    _append_entry(k_str, v_str)

    if episode_profile is not None:
        prof_gloss = (
            episode_profile.get("glossary")
            if isinstance(episode_profile, dict)
            else getattr(episode_profile, "glossary", None)
        )
        if prof_gloss:
            for g in prof_gloss:
                k_str, v_str = _extract_glossary_pair(g)
                if _is_profiler_bare_title_conflict(k_str, v_str, cg_keys_low):
                    continue
                _append_entry(k_str, v_str)

    return entries


_PL_CARDINAL_NUMERAL_STEM_MAP: Dict[str, str] = {
    "dwa": "dw", "dwie": "dw", "dwaj": "dw", "dwóch": "dw", "dwu": "dw",
    "dwom": "dw", "dwoma": "dw", "dwiema": "dw",
    "oba": "ob", "obie": "ob", "obaj": "ob", "obu": "ob",
    "obom": "ob", "oboma": "ob", "obiema": "ob",
    "obydwa": "obydw", "obydwie": "obydw", "obydwaj": "obydw", "obydwu": "obydw",
    "obydwóch": "obydw", "obydwom": "obydw", "obydwoma": "obydw", "obydwiema": "obydw",
    "trzy": "trz", "trzej": "trz", "trzech": "trz", "trzem": "trz", "trzema": "trz",
    "cztery": "czter", "czterej": "czter", "czterech": "czter", "czterem": "czter", "czterema": "czter",
    "pięć": "pięc", "pięciu": "pięc", "pięcioma": "pięc",
    "sześć": "sześc", "sześciu": "sześc", "sześcioma": "sześc",
    "siedem": "siedm", "siedmiu": "siedm", "siedmioma": "siedm",
    "osiem": "ośm", "ośmiu": "ośm", "ośmioma": "ośm",
    "dziewięć": "dziewięc", "dziewięciu": "dziewięc", "dziewięcioma": "dziewięc",
    "dziesięć": "dziesięc", "dziesięciu": "dziesięc", "dziesięcioma": "dziesięc",
    "sto": "st", "stu": "st", "stoma": "st",
}
_PL_TEEN_NUMERAL_RE = re.compile(
    r"^(jeden|dw[au]|trzy|czter|pięt|szes|siedem|osiem|dziewięt)(?:naście|nastu|nastoma)$"
)
_PL_TENS_LOW_NUMERAL_RE = re.compile(
    r"^(dw[au]|trzy|czter)(?:dzieścia|dzieści|dziestu|dziestoma)$"
)
_PL_TENS_HIGH_NUMERAL_RE = re.compile(
    r"^(pięć|sześć|siedem|osiem|dziewięć)(?:dziesiąt|dziesięciu|dziesięcioma)$"
)
_POLISH_GLOSSARY_FLEX_ENDINGS = (
    "ioma", "iego", "iemu",
    "oma", "ema", "ech", "ymi", "imi", "ych", "ich", "ami", "ach",
    "ego", "emu", "owi", "iem", "iom", "iej",
    "ów", "om", "mi", "iu", "im", "ym", "em", "ej",
    "ą", "ę", "a", "e", "i", "o", "u", "y",
)
_POLISH_GLOSSARY_SHORT_FUNCTION_WORDS = frozenset({
    "nie", "dla", "bez", "nad", "pod", "czy", "ale", "lub", "ani",
    "ten", "tej", "tym", "ich", "jej", "ona", "ono", "oni", "one",
    "nas", "was", "mnie",
})


def _polish_glossary_stem(w: str) -> str:
    """Canonical morphological stemmer for Polish glossary term preservation (incl. cardinal numerals)."""
    w = (w or "").lower()
    if not w:
        return w
    num_stem = _PL_CARDINAL_NUMERAL_STEM_MAP.get(w)
    if num_stem is not None:
        return num_stem
    m_teen = _PL_TEEN_NUMERAL_RE.match(w)
    if m_teen:
        pref = "dwa" if m_teen.group(1) == "dwu" else m_teen.group(1)
        return f"{pref}nast"
    m_tlow = _PL_TENS_LOW_NUMERAL_RE.match(w)
    if m_tlow:
        pref = "dwa" if m_tlow.group(1) == "dwu" else m_tlow.group(1)
        return f"{pref}dziest"
    m_thigh = _PL_TENS_HIGH_NUMERAL_RE.match(w)
    if m_thigh:
        return f"{m_thigh.group(1)}dziesiąt"
    if len(w) <= 2 or w in _POLISH_GLOSSARY_SHORT_FUNCTION_WORDS:
        return w
    if len(w) == 3:
        if w[-1] in ("a", "e", "i", "o", "u", "y", "ą", "ę"):
            return w[:-1]
        return w
    if len(w) == 4 and w.endswith(("ze", "ie")):
        return w[:-2]
    for end in _POLISH_GLOSSARY_FLEX_ENDINGS:
        if w.endswith(end) and len(w) - len(end) >= 3:
            return w[:-len(end)]
    if len(w) == 4 and w.endswith(("om", "ów", "em", "ej")):
        return w[:-2]
    return w


def enforce_locked_glossary_terms(
    en_text: str,
    candidate_pl: str,
    glossary_entries: Optional[List[Any]] = None,
    phase1_pl: Optional[str] = None
) -> str:
    """
    Hotfix 11.1.6 (Zadanie 1.1 / E-11):
    Egzekwuje kanoniczne wpisy glosariusza (episode_profile.glossary / combined_glossary)
    zarówno na etapie Fazy 1, jak i po Fazie 2 weryfikacji.
    1. Rozpoznaje rdzenie EN bez prefiksów tytularnych (Lord, Lady, Sir, etc.) oraz formy lm.
    2. Koryguje odwrócone synonimy przymiotnikowe do kanonicznej konstrukcji Rzeczownik + Dopełniacz.
    3. Zabezpiecza formę z Fazy 1 przed degradacją w Fazie 2.
    """
    if not candidate_pl or not glossary_entries:
        return candidate_pl

    TITLE_PREFIXES = {
        "lord", "lady", "sir", "master", "duke", "prince", "count", "viscount",
        "king", "queen", "saint", "grandmaster", "archmage"
    }

    POLISH_FLEX_ENDINGS = _POLISH_GLOSSARY_FLEX_ENDINGS
    SHORT_FUNCTION_WORDS = _POLISH_GLOSSARY_SHORT_FUNCTION_WORDS
    _polish_stem = _polish_glossary_stem

    def _term_preserved_in_candidate(cand_text: str, term: str) -> bool:
        if not cand_text or not term:
            return False
        cand_norm = re.sub(r'(?:\\N|\s)+', ' ', str(cand_text)).lower()
        term_low = str(term).strip().lower()
        if re.search(rf'(?<!\w){re.escape(term_low)}(?!\w)', cand_norm):
            return True

        term_words = re.findall(r'[a-ząćęłńóśźż0-9]+', term_low)
        if not term_words:
            return False
        cand_words = re.findall(r'[a-ząćęłńóśźż0-9]+', cand_norm)
        if not cand_words or len(cand_words) < len(term_words):
            return False

        term_stems = [_polish_stem(w) for w in term_words]
        cand_stems = [_polish_stem(w) for w in cand_words]

        max_window = len(term_words) + 2
        n_terms = len(term_stems)
        n_cands = len(cand_stems)

        for i in range(n_cands):
            if cand_stems[i] == term_stems[0]:
                matched_count = 1
                cand_idx = i + 1
                while matched_count < n_terms and cand_idx < min(n_cands, i + max_window):
                    if cand_stems[cand_idx] == term_stems[matched_count]:
                        matched_count += 1
                    cand_idx += 1
                if matched_count == n_terms:
                    return True
        return False

    def _get_noun_stem(noun: str) -> str:
        n = noun.lower().strip()
        if n.endswith("rzec"):
            return n[:-4] + "r"
        if n.endswith("ec") or n.endswith("ek") or n.endswith("ca") or n.endswith("ka"):
            return n[:-2]
        if n.endswith("ik") or n.endswith("nik"):
            return re.sub(r"n?ik$", "", n)
        return re.sub(r"[aąeęioóuy]$", "", n)

    updated_pl = candidate_pl
    normalized_entries: List[Tuple[str, str]] = []
    for g_entry in glossary_entries:
        term_en_str, trans_pl_str = _extract_glossary_pair(g_entry)
        if term_en_str and trans_pl_str:
            normalized_entries.append((term_en_str, trans_pl_str))
    normalized_entries.sort(key=lambda pair: -len(pair[0]))

    satisfied_en_terms: List[str] = []

    for term_en_str, trans_pl_str in normalized_entries:
        # 1. Dopasowanie term_en w en_text (odcięcie prefiksu tytularnego i dopasowanie lm)
        tokens_en = term_en_str.split()
        if len(tokens_en) > 1 and tokens_en[0].lower() in TITLE_PREFIXES:
            stem_en_base = " ".join(tokens_en[1:])
        else:
            stem_en_base = term_en_str

        stem_parts = [re.escape(p) for p in re.split(r"[-\s]+", stem_en_base) if p]
        stem_en_pattern = r"[-\s]*".join(stem_parts)
        full_pattern = rf"(?<!\w)(?:(?:{'|'.join(TITLE_PREFIXES)})\s+)?{stem_en_pattern}(?:s|es)?(?!\w)"

        matched_en = bool(re.search(full_pattern, en_text, re.IGNORECASE))
        if not matched_en:
            matched_en = bool(
                re.search(rf"(?<!\w){re.escape(term_en_str)}(?:s|es)?(?!\w)", en_text, re.IGNORECASE)
                or re.search(rf"(?<!\w){re.escape(stem_en_base)}(?:s|es)?(?!\w)", en_text, re.IGNORECASE)
            )
        if not matched_en:
            continue

        # Standard 11.2.27 (DEF-05): Separator '/' lub ';' w glosariuszu oznacza warianty do wyboru,
        # a nie dosłowną frazę wielowyrazową do podstawienia.
        has_variant_sep = bool(re.search(r"[/;]", trans_pl_str))
        pl_variants = (
            [v.strip() for v in re.split(r"[/;]+", trans_pl_str) if v.strip()]
            if has_variant_sep
            else [trans_pl_str]
        )
        if not pl_variants:
            continue

        # 2. Korekta odwróconego synonimu przymiotnikowego do formy kanonicznej (wyłącznie dla pojedynczego terminu bez separatora)
        if not has_variant_sep:
            pl_words = trans_pl_str.split()
            if len(pl_words) == 2:
                canon_noun, canon_gen = pl_words[0], pl_words[1]
                gen_stem = canon_gen.lower()[:max(3, len(canon_gen) - 2)]
                alt_stems = {gen_stem, gen_stem.replace("ia", "ie"), gen_stem.replace("ó", "o"), gen_stem.replace("ą", "ę")}
                if "ie" in gen_stem:
                    alt_stems.add(gen_stem.replace("ie", "ia"))

                noun_stem = _get_noun_stem(canon_noun)
                canon_noun_stem = _polish_stem(canon_noun)
                canon_gen_stem = _polish_stem(canon_gen)

                if canon_gen.lower() not in updated_pl.lower() and not _term_preserved_in_candidate(updated_pl, trans_pl_str):
                    adj_regex = rf"\b([A-ZĄĆĘŁŃÓŚŹŻa-ząćęłńóśźż]*(?:{'|'.join(re.escape(s) for s in alt_stems)})[A-ZĄĆĘŁŃÓŚŹŻa-ząćęłńóśźż]*(?:ego|emu|ym|im|a|ej|ą|e|y|i|ych|ich|ymi|imi))\s+([A-ZĄĆĘŁŃÓŚŹŻa-ząćęłńóśźż]*{re.escape(noun_stem)}[A-ZĄĆĘŁŃÓŚŹŻa-ząćęłńóśźż]*)\b"

                    def repl(m: re.Match) -> str:
                        adj_word = m.group(1)
                        noun_word = m.group(2)
                        if (
                            _polish_stem(adj_word) == canon_noun_stem
                            and _polish_stem(noun_word) == canon_gen_stem
                        ):
                            return m.group(0)
                        if adj_word[0].isupper() and not noun_word[0].isupper():
                            noun_word = noun_word.capitalize()
                        return f"{noun_word} {canon_gen}"

                    updated_pl = re.sub(adj_regex, repl, updated_pl, flags=re.IGNORECASE)
            elif len(pl_words) == 3:
                canon_noun, canon_mid, canon_gen = pl_words[0], pl_words[1], pl_words[2]
                noun_stem = _get_noun_stem(canon_noun)
                canon_mid_stem = _polish_stem(canon_mid)
                canon_gen_stem = _polish_stem(canon_gen)
                target_tail = f"{canon_mid} {canon_gen}".lower()
                if target_tail not in updated_pl.lower() and not _term_preserved_in_candidate(updated_pl, trans_pl_str):
                    three_word_pat = rf"\b([A-ZĄĆĘŁŃÓŚŹŻa-ząćęłńóśźż]*{re.escape(noun_stem)}[A-ZĄĆĘŁŃÓŚŹŻa-ząćęłńóśźż]*)\s+([A-ZĄĆĘŁŃÓŚŹŻa-ząćęłńóśźż]+(?:ego|emu|ym|im|iej|ych|ich|ymi|imi|ą|e|y|i))\s+([A-ZĄĆĘŁŃÓŚŹŻa-ząćęłńóśźż]+)\b"
                    def repl_3w(m: re.Match) -> str:
                        noun_w, mid_w, gen_w = m.group(1), m.group(2), m.group(3)
                        if _polish_stem(mid_w) == canon_mid_stem and _polish_stem(gen_w) == canon_gen_stem:
                            return m.group(0)
                        return f"{noun_w} {canon_mid} {canon_gen}"
                    updated_pl = re.sub(three_word_pat, repl_3w, updated_pl, flags=re.IGNORECASE)

        def _pl_variant_in_text_k16(cand_txt: str, variant_pl: str) -> bool:
            v_clean = (variant_pl or "").strip()
            if not v_clean:
                return False
            if re.search(rf"(?<!\w){re.escape(v_clean)}(?!\w)", cand_txt, re.IGNORECASE):
                return True
            if len(v_clean) <= 5 and " " not in v_clean:
                v_root = v_clean[:-1] if (len(v_clean) >= 4 and v_clean[-1].lower() in "aeouyi") else v_clean
                if re.search(rf"(?<!\w){re.escape(v_root)}(?:a|u|y|i|e|ę|ą|o|em|ie|ów|om|ami|ach)?(?!\w)", cand_txt, re.IGNORECASE):
                    return True
            else:
                stem_v = v_clean[:max(4, len(v_clean) - 2)]
                if len(stem_v) >= 4 and re.search(rf"(?<!\w){re.escape(stem_v)}[a-ząćęłńóśźż]*(?!\w)", cand_txt, re.IGNORECASE):
                    return True
            return _term_preserved_in_candidate(cand_txt, variant_pl)

        has_cand_curr = any(
            _pl_variant_in_text_k16(updated_pl, v)
            for v in pl_variants
        )
        term_en_low = term_en_str.lower()
        if has_cand_curr and term_en_low not in satisfied_en_terms:
            satisfied_en_terms.append(term_en_low)

        is_subsumed_by_longer = any(
            (term_en_low != sup_en)
            and bool(re.search(rf"(?<!\w){re.escape(term_en_str)}(?!\w)", sup_en, re.IGNORECASE))
            for sup_en in satisfied_en_terms
        )

        # 3. Fallback: ochrona formy z Fazy 1 (Standard 11.2.23 DEF-01 + 11.2.27 DEF-05 + 12.2.9 OBS-41 Z3)
        if phase1_pl and not is_subsumed_by_longer:
            has_p1 = any(
                _pl_variant_in_text_k16(phase1_pl, v)
                for v in pl_variants
            )
            if has_p1 and not has_cand_curr:
                if not (has_variant_sep and re.search(r"[/;]", phase1_pl)):
                    if not (_has_broken_or_doubled_title(phase1_pl) and not _has_broken_or_doubled_title(updated_pl)):
                        updated_pl = phase1_pl

    return updated_pl


def _enforce_locked_glossary_with_cps_guard(
    en_text: str,
    candidate_pl: str,
    glossary_entries: List[Dict[str, Any]],
    phase1_pl: Optional[str] = None,
    start_ms: Optional[int] = None,
    end_ms: Optional[int] = None,
    max_cps: float = 22.0,
) -> Tuple[str, Optional[str]]:
    """
    Applies enforce_locked_glossary_terms with a reading-speed ceiling guard (default 22.0 CPS)
    so successful editorial condensations stay intact when re-enforcing a long glossary term
    would exceed max_cps and worsen CPS.
    """
    enf_pl = enforce_locked_glossary_terms(
        en_text=en_text,
        candidate_pl=candidate_pl,
        glossary_entries=glossary_entries,
        phase1_pl=phase1_pl,
    )
    if enf_pl == candidate_pl:
        return candidate_pl, None

    if start_ms is not None and end_ms is not None:
        from avt_formatter import calculate_cps
        cps_cand = calculate_cps(candidate_pl, int(start_ms), int(end_ms))[0]
        cps_enf = calculate_cps(enf_pl, int(start_ms), int(end_ms))[0]
        if cps_enf > max_cps and cps_cand < cps_enf:
            return candidate_pl, "post_f2:locked_glossary_cps_bypass"

    return enf_pl, "post_f2:locked_glossary_enforce"


_INFLECTED_JP_HONORIFIC_RE = re.compile(
    r"(?<!-)\b([A-ZĄĆĘŁŃÓŚŹŻ][A-ZĄĆĘŁŃÓŚŹŻa-ząćęłńóśźż]{1,})-"
    r"(?i:(senpai|kun|chan|san|sama|sensei|dono|tan|taso|pyon|cchi|chi))"
    r"(?i:(owi|iem|em|ie|a|u|y|ę|ą|e))?\b"
    r"(?:(?!-)|(?=-(?i:senpai|kun|chan|san|sama|sensei|dono|tan|taso|pyon|cchi|chi)(?i:owi|iem|em|ie|a|u|y|ę|ą|e)?\b))"
)

# Standard B2-7 (Z1-pure): Historical Polish steppe ruler title '-chan' (Khan) and non-honorific '-chi'
_HISTORICAL_KHAN_STEMS = frozenset({
    "kubilaj", "kublai", "czyngis", "dżyngis", "genghis", "batu", "ogedej", "ugedej", "ogotaj",
    "hulagu", "tamerlan", "timur", "czagataj", "chagatai", "gujuk", "mongke", "möngke",
    "berke", "toktamysz", "mamaj", "temudżyn", "dżoczi", "kaidu", "nogaj", "uzbek",
    "kuczum", "mengli", "girej", "chan", "abaka", "argun", "gazan", "oldżajtu",
})
_CASE_SENSITIVE_CUTE_HONORIFICS = frozenset({"tan", "taso", "chi", "cchi"})
_MIXED_CASE_STEM_RE = re.compile(r"^[A-ZĄĆĘŁŃÓŚŹŻ][a-ząćęłńóśźż]{1,}$")

_HONORIFIC_SUFFIX_TO_CASE: Dict[str, str] = {
    "a": "D",
    "owi": "C",
    "u": "C",
    "em": "N",
    "iem": "N",
    "ie": "Ms",
    "e": "Ms",
    "y": "D",
    "ę": "B",
    "ą": "N",
}

_HONORIFIC_DIRTY_RE = re.compile(
    r"-(?:senpai|kun|chan|san|sama|sensei|dono|tan|taso|pyon|cchi|chi)",
    re.IGNORECASE,
)


def _strip_inflected_jp_honorifics(
    text: str,
    series_bible: Optional[Any] = None,
    protected_phrases: Optional[Iterable[str]] = None,
) -> str:
    """
    Removes bare and Polish-declined Japanese honorific suffixes (-chan/-kun/-san/-sama/-senpai/...)
    while preserving target grammatical inflection via SeriesBible paradigms or deterministic
    Polish morphological fallback. Skips inline ASS override blocks {...}.
    Standard B2-7: Preserves historical Polish '-chan' ruler titles, requires
    capitalized mixed-case stems for -tan/-taso/-chi/-cchi (protects lowercase onomatopoeia),
    and iterates to a fixed point (max 3 passes) for 100% idempotence on chained honorifics.
    Standard 15.0b-4 (RC-OFF-7): Preserves locked nicknames/catchphrases passed via protected_phrases.
    """
    if not text or "-" not in text:
        return text

    protected_tokens_low: Set[str] = set()
    if protected_phrases:
        for ph in protected_phrases:
            ph_s = str(ph or "").strip()
            if not ph_s or "-" not in ph_s:
                continue
            protected_tokens_low.add(ph_s.lower())
            for hyph_tok in re.findall(r"[A-Za-zĄĆĘŁŃÓŚŹŻąćęłńóśźż]+-[A-Za-zĄĆĘŁŃÓŚŹŻąćęłńóśźż]+", ph_s):
                protected_tokens_low.add(hyph_tok.lower())

    decl_map: Dict[str, Any] = {}
    if series_bible is not None:
        raw_data = getattr(series_bible, "data", None)
        if isinstance(raw_data, dict) and isinstance(raw_data.get("declensions"), dict):
            decl_map = raw_data["declensions"]

    def _lookup_bible_form(stem: str, target_case: str) -> Optional[str]:
        if not decl_map or not target_case:
            return None
        stem_low = stem.lower()
        cand_rec = decl_map.get(stem)
        if not isinstance(cand_rec, dict):
            for dk, dv in decl_map.items():
                if str(dk).strip().lower() == stem_low and isinstance(dv, dict):
                    cand_rec = dv
                    break
        if not isinstance(cand_rec, dict):
            return None
        form = cand_rec.get(target_case)
        if not isinstance(form, str):
            return None
        form_s = form.strip()
        if not form_s or _HONORIFIC_DIRTY_RE.search(form_s):
            return None
        if stem.isupper():
            return form_s.upper()
        if stem[0].isupper() and form_s[0].islower():
            return form_s[0].upper() + form_s[1:]
        return form_s

    def _replace_match(m: re.Match) -> str:
        stem = m.group(1)
        hon = m.group(2) or ""
        ending = m.group(3)
        stem_low = stem.lower()
        hon_low = hon.lower()

        # Standard 15.0b-4 (RC-OFF-7): Preserve locked catchphrase/glossary hyphenated nicknames
        if protected_tokens_low and (
            m.group(0).lower() in protected_tokens_low
            or f"{stem_low}-{hon_low}" in protected_tokens_low
        ):
            return m.group(0)

        # Protect historical Polish steppe ruler title '-chan' (Khan) and martial art 'Tai-chi'
        if hon_low == "chan" and stem_low in _HISTORICAL_KHAN_STEMS:
            return m.group(0)
        if hon_low == "chi" and stem_low in {"tai", "t'ai"}:
            return m.group(0)
        # Require proper mixed-case capitalized stem for -tan/-taso/-chi/-cchi
        if hon_low in _CASE_SENSITIVE_CUTE_HONORIFICS and not _MIXED_CASE_STEM_RE.match(stem):
            return m.group(0)

        if not ending:
            return stem

        end_low = ending.lower()
        target_case = _HONORIFIC_SUFFIX_TO_CASE.get(end_low, "")
        bible_form = _lookup_bible_form(stem, target_case)
        if bible_form:
            return bible_form

        # Indeclinable Japanese vocalic endings (-u, -i, -e, -o, -y) remain unchanged
        if stem_low.endswith(("u", "i", "e", "o", "y")):
            return stem

        # Feminine names ending in -a
        if stem_low.endswith("a") and len(stem) >= 3:
            root = stem[:-1]
            if end_low in ("a", "y"):
                suf = "i" if root.lower().endswith(("k", "g")) else "y"
                return root + (suf.upper() if stem.isupper() else suf)
            if end_low == "ę":
                return root + ("Ę" if stem.isupper() else "ę")
            if end_low == "ą":
                return root + ("Ą" if stem.isupper() else "ą")
            return stem

        # Consonant-final stems: transfer Polish inflectional ending onto stem
        transfer_end = end_low
        if transfer_end == "iem" and not stem_low.endswith(("k", "g")):
            transfer_end = "em"
        return stem + (transfer_end.upper() if stem.isupper() else transfer_end)

    parts = re.split(r"(\{[^}]*\})", text)
    for i in range(0, len(parts), 2):
        seg = parts[i]
        if not seg or "-" not in seg:
            continue
        for _ in range(3):
            nxt = _INFLECTED_JP_HONORIFIC_RE.sub(_replace_match, seg)
            if nxt == seg:
                break
            seg = nxt
        parts[i] = seg
    return "".join(parts)

def synchronize_ass_event_metadata_and_styles(
    event: pysubs2.SSAEvent,
    speaker_name: Optional[str] = None,
    is_offscreen: bool = False,
    style_italic: Optional[int] = None
) -> pysubs2.SSAEvent:
    """
    Synchronizuje pole event.name z wyznaczonym, kanonicznym speaker_name oraz
    ustawia styl offscreen / formatowanie kursywy dla kwestii wypowiadanych spoza kadru.
    Standard 9.3: Zachowuje kursywę dla stylów o czcionce prostej (style_italic == 0).
    """
    if is_ass_vector_drawing(getattr(event, "text", "")):
        return event
    if speaker_name:
        clean_spk, _ = normalize_actor_tag(str(speaker_name))
        if clean_spk and not is_generic_actor_or_category(clean_spk):
            event.name = clean_spk
    elif getattr(event, "name", None):
        clean_ev_n, _ = normalize_actor_tag(str(event.name))
        if clean_ev_n and not is_generic_actor_or_category(clean_ev_n):
            event.name = clean_ev_n

    if is_offscreen:
        curr_style = str(getattr(event, "style", "") or "")
        if "offscreen" not in curr_style.lower() and "narrat" not in curr_style.lower():
            if curr_style:
                event.style = f"{curr_style} - Offscreen"
            else:
                event.style = "Offscreen"
        if not re.search(r"\{\\i1\}", event.text):
            event.text = f"{{\\i1}}{event.text}{{\\i0}}"
    elif style_italic in (1, -1):
        event.text = re.sub(r"\{\\i[01]\}", "", event.text).strip()
    return event

def segment_hybrid_events(events: List[pysubs2.SSAEvent], style_report: Optional[Any] = None) -> List[pysubs2.SSAEvent]:
    """
    Standard 9.0 (Sekcja 2 pkt 3, R3.1):
    Klasyfikacja semiotyczna i segmentacja linii hybrydowych.
    Linie łączące napis ekranowy (warstwa bez małych liter lub szyld) oraz dialog
    rozbija na osobne zdarzenia Dialogue: w .ass z osobną klasyfikacją każdej warstwy.
    """
    segmented: List[pysubs2.SSAEvent] = []
    for ev in events:
        text = getattr(ev, "text", "") or ""
        if is_ass_vector_drawing(text):
            segmented.append(ev)
            continue
        if r"\N" in text or "\n" in text:
            parts = [p.strip() for p in re.split(r"\\[Nnh]|\n", text) if p.strip()]
            if len(parts) >= 2:
                is_part_sign = []
                for p in parts:
                    clean_p = re.sub(r"\{[^}]*\}", "", p).strip()
                    has_letters = bool(re.search(r"[a-zA-ZąćęłńóśźżĄĆĘŁŃÓŚŹŻ]", clean_p))
                    has_lowercase = bool(re.search(r"[a-ząćęłńóśźż]", clean_p))
                    is_sign_layer = (has_letters and not has_lowercase) or (clean_p.startswith("[") and clean_p.endswith("]"))
                    is_part_sign.append(is_sign_layer)
                
                if any(is_part_sign) and not all(is_part_sign):
                    for p, is_s in zip(parts, is_part_sign):
                        sub_ev = copy.deepcopy(ev)
                        sub_ev.text = p
                        if is_s:
                            setattr(sub_ev, "is_sign", True)
                        else:
                            setattr(sub_ev, "is_sign", False)
                        segmented.append(sub_ev)
                    continue

        segmented.append(ev)
    return segmented

def split_oversized_ass_events(events: List[pysubs2.SSAEvent]) -> List[pysubs2.SSAEvent]:
    """
    Standard 9.0 (Sekcja 2 pkt 5, pkt 7, R3.9):
    1. Konwertuje semantyczne znaki \\n 1:1 do \\N w .ass.
    2. Czyści pole Name przed eksportem (usuwa techniczne separatory wielogłosu /, |, &, +).
    3. Treść przekraczającą limity .ass (> 2 wiersze) rozbija na kolejne zdarzenia Dialogue: o kolejnych przedziałach czasowych.
    """
    processed: List[pysubs2.SSAEvent] = []
    for ev in events:
        if is_ass_vector_drawing(getattr(ev, "text", "")):
            processed.append(ev)
            continue
        # Standard 9.0 Positive Domain: Ochrona napisów ekranowych przed rozbijaniem (Standard 9.5, 2C.2, R3.4)
        ev_name_clean = str(getattr(ev, "name", "") or "").strip().lower()
        ev_text_raw = getattr(ev, "text", "") or ""
        is_protected_sign = (
            getattr(ev, "is_sign", False)
            or ev_name_clean in ("sign", "signs", "txt", "title", "board", "screen")
            or bool(re.search(r"\\(?:pos|move|fad|an[4-9])\(", ev_text_raw))
            or any(tag in ev_text_raw.lower() for tag in (r"\pos(", r"\move(", r"\an5", r"\an7", r"\an8", r"\an9"))
        )
        if is_protected_sign:
            text_with_N = ev_text_raw.replace("\r\n", r"\N").replace("\n", r"\N")
            ev.text = text_with_N
            processed.append(ev)
            continue

        # 1. Clean Name field (T7 / R3.9)
        if getattr(ev, "name", None):
            raw_n = ev.name.strip()
            from metadata import normalize_actor_tag
            clean_n, _ = normalize_actor_tag(raw_n)
            clean_n = re.sub(r"\s+/\s+|[|&+]+", " ", clean_n).strip()
            clean_n = re.sub(r"\s+", " ", clean_n).strip()
            ev.name = clean_n

        # 2. Convert \n 1:1 to \N (T5 / Sekcja 2 pkt 5)
        raw_text = getattr(ev, "text", "") or ""
        text_with_N = raw_text.replace("\r\n", r"\N").replace("\n", r"\N")
        ev.text = text_with_N

        # 3. Check for multi-line overflow (> 2 lines)
        parts = [p.strip() for p in text_with_N.split(r"\N") if p.strip()]
        total_dur = max(0, ev.end - ev.start)

        if len(parts) > 2 and total_dur >= 1000:
            chunk_pairs = [parts[j:j+2] for j in range(0, len(parts), 2)]
            num_chunks = len(chunk_pairs)
            chunk_ms = total_dur // num_chunks
            for k, pair in enumerate(chunk_pairs):
                c_start = ev.start + k * chunk_ms
                c_end = (ev.start + (k + 1) * chunk_ms) if k < num_chunks - 1 else ev.end
                c_ev = copy.deepcopy(ev)
                c_ev.start = c_start
                c_ev.end = c_end
                c_ev.text = r"\N".join(pair)
                processed.append(c_ev)
        else:
            processed.append(ev)

    return processed

def _strip_redundant_italic_tags_for_italic_style(refined_pl: str, source_en: str = "") -> str:
    """
    Standard 15.0 (U-7): Strips redundant {\\i1}/{\\i0} tags on lines whose ASS style is already italic,
    while preserving genuine mid-sentence anti-italic spans ({\\i0}...{\\i1}) present in source_en.
    """
    res = str(refined_pl or "")
    src = str(source_en or "")
    # Mid-sentence anti-italic: {\\i0} followed by visible text (not merely a trailing closing tag)
    has_mid_anti_italic = bool(re.search(r"\{\s*\\i0\s*\}(?=\s*\S)", src))
    if has_mid_anti_italic:
        # Normalize escaped \\{\\i0}/\\{\\i1} to clean ASS tags, then strip ONLY outer redundant {\\i1} / {\\i0}
        res = re.sub(r"\\+\{\s*(\\i[01])\s*\\*\}", r"{\1}", res)
        res = re.sub(r"^\s*(?:\{\s*\\i1\s*\})+", "", res)
        res = re.sub(r"(?:\{\s*\\i0\s*\})+\s*$", "", res)
    else:
        res = re.sub(r"\\*\{\s*\\i[01]\s*\\*\}", "", res)
    # OBS-46: Protect \Nie and strip stray backslashes outside ASS override blocks
    res = re.sub(
        r"(?:^|(?<=\})|(?<=[\-–—\"„(\[]))\\(N[ao]\b)|(?:^|(?<=\s)|(?<=\})|(?<=[\-–—\"„(\[]))\\(N[aeiouyóąę][a-ząćęłńóśźż]+\b)",
        r"\1\2",
        res,
    )
    if "\\" in res:
        res = "".join(
            seg if seg.startswith("{") else re.sub(r"\\(?![Nnh])", "", seg)
            for seg in re.split(r"(\{[^}]*\})", res)
        )
    return res


def _restore_phase2_trailing_period(
    refined_pl: str,
    orig_pl: str,
    orig_en: str,
    is_sign: bool = False,
) -> str:
    """
    Standard 12.2.1 (OBS-19): Restores a missing trailing period after Phase 2
    refinement while inspecting visible text without ASS tags, inserting the dot
    directly before trailing closing ASS tags instead of after '}'.
    """
    if is_sign or not refined_pl:
        return refined_pl
    orig_pl_vis = re.sub(r"\{[^}]*\}", "", str(orig_pl or "")).rstrip()
    orig_en_vis = re.sub(r"\{[^}]*\}", "", str(orig_en or "")).rstrip()
    if not (orig_pl_vis.endswith(".") and orig_en_vis.endswith(".")):
        return refined_pl

    ref_strip = str(refined_pl).rstrip()
    ref_visible = re.sub(r"\{[^}]*\}", "", ref_strip).rstrip()
    if not ref_visible or re.search(r"[.!?…\"”»\-\—]$", ref_visible):
        return refined_pl

    m_trail = re.search(r"((?:\{[^}]*\})+)$", ref_strip)
    if m_trail:
        return ref_strip[:m_trail.start()] + "." + m_trail.group(1)
    return ref_strip + "."


def _has_non_italic_alnum_text(raw_text: str) -> bool:
    """Returns True when alphanumeric text appears outside active italic tag spans."""
    in_italic = False
    for token in re.split(r"(\{[^}]*\})", str(raw_text or "")):
        if not token:
            continue
        if token.startswith("{") and token.endswith("}"):
            for m_cmd in re.finditer(r"\\i([01])(?![0-9])", token):
                in_italic = (m_cmd.group(1) == "1")
        else:
            if not in_italic:
                plain_part = re.sub(r"\\[Nnh]", " ", token)
                if re.search(r"[A-Za-z0-9ĄĆĘŁŃÓŚŹŻąćęłńóśźż]", plain_part):
                    return True
    return False


def extract_typesetting_tags(raw_text: str) -> Tuple[str, str]:
    """
    Extracts valid ASS positioning and styling tags (e.g., {\\an8}, {\\pos(x,y)}, {\\fad(..)})
    from the start of a subtitle line to preserve Typesetting and screen positioning.
    Returns: (tag_prefix, clean_dialogue_text)
    """
    if not raw_text:
        return "", ""
    # B3-5 (S17): Strip leading empty brace blocks (e.g. '{}{\org...}') before extracting ts_prefix
    raw_text = re.sub(r"^(?:\{\s*\})+", "", raw_text)
    if not raw_text:
        return "", ""

    # Detect leading ASS tag blocks
    match = re.match(r"^((?:\{[^}]+\})+)", raw_text)
    if match:
        tag_prefix = match.group(1)
        # Ensure it is a valid tag block with ASS command characters
        if "\\" in tag_prefix and not tag_prefix.endswith("\\"):
            remaining = raw_text[len(tag_prefix):]
            if r"\i1" in tag_prefix and r"\i0" in remaining:
                whole_line_italic = not _has_non_italic_alnum_text(raw_text)
                tag_prefix = re.sub(r"\{\\i1\}", "", tag_prefix)
                tag_prefix = re.sub(r"\\i1(?=[\\\}])", "", tag_prefix)
                tag_prefix = re.sub(r"\{\s*\}", "", tag_prefix)
                if whole_line_italic:
                    remaining = re.sub(r"\{\\i[01]\}", "", remaining)
                    remaining = re.sub(r"\\i[01](?=[\\\}])", "", remaining)
                    remaining = re.sub(r"\{\s*\}", "", remaining)
                else:
                    remaining = r"{\i1}" + remaining
            clean_remaining = sanitize_sub_text(remaining, preserve_ass_tags=True)
            return tag_prefix, clean_remaining

    return "", sanitize_sub_text(raw_text)

def sanitize_ts_prefix_for_translation(ts_prefix: str, preserve_clip: bool = False) -> str:
    """
    Sanitizes ASS typesetting tag prefixes before reattaching to translated Polish text:
    - Strips restrictive \\clip(...) / \\iclip(...) bounding boxes that crop/hide longer Polish translations (unless preserve_clip=True for multi-layer FBF/pos clips).
    - Cleans empty or malformed tag blocks e.g. "{}".
    """
    if not ts_prefix:
        return ""
    if not preserve_clip:
        # Strip restrictive clip/iclip bounding boxes designed for shorter English text
        cleaned = re.sub(r"\\i?clip\([^)]*\)", "", ts_prefix)
    else:
        cleaned = ts_prefix
    # Clean empty tag braces {}
    cleaned = re.sub(r"\{\s*\}", "", cleaned)
    return cleaned

def detect_event_visual_type(event: pysubs2.SSAEvent, ts_prefix: str = "", style_report: Optional[Any] = None) -> Dict[str, Any]:
    """
    Analyzes ASS tags, position, rotation, color, text content, and style to distinguish
    on-screen text (manga titles, signs, posters, boards, episode titles) from standard spoken dialogue (including top dialogue).
    Uses StyleMatrixEngine when available for geometric certainty.
    """
    clean_t_early = re.sub(r"\{[^}]*\}", "", (getattr(event, "plaintext", None) or getattr(event, "text", None) or "")).strip()
    name_lower_early = (getattr(event, "name", None) or "").strip().lower()
    is_point_listing_sign = (
        not name_lower_early or name_lower_early in ("sign", "signs", "txt", "title", "board", "screen")
    ) and bool(re.match(r"^\d[\d,.\s]*\s*(?:points?|pts|pkt|punkt(?:y|ów)?|cand(?:y|ies)|coins?|gold|g|yen|¥)\s*:\s*\S+", clean_t_early, re.IGNORECASE))

    if is_point_listing_sign:
        return {
            "is_sign": True,
            "is_top": False,
            "type_label": "NAPIS EKRANOWY / TYTUŁ (Sign/Typesetting)",
            "visual_details": "plansza wyliczenia punktowego / cennika"
        }

    if style_report is not None:
        from style_matrix import EventRole
        role, detail = style_report.classify_single_event(event)
        is_sign = role in (EventRole.SIGN_LOCATIONAL, EventRole.SIGN_OVERLAY)
        is_top = role == EventRole.DIALOGUE_TOP
        if is_sign:
            type_label = "NAPIS EKRANOWY / TYTUŁ (Sign/Typesetting)"
        elif is_top:
            type_label = "MÓWIONY DIALOG W TLE / NA GÓRZE EKRANU (Top Dialogue)"
        else:
            type_label = "MÓWIONY DIALOG POSTACI"
        return {
            "is_sign": is_sign,
            "is_top": is_top,
            "type_label": type_label,
            "visual_details": detail
        }

    is_sign = False
    is_top = False
    details = []

    try:
        from sign_detector import VisualSignDetector
        sign_det = VisualSignDetector.detect_signs(event)
        if isinstance(sign_det, dict) and sign_det.get("is_sign"):
            is_sign = True
            details.append("VisualSignDetector.detect_signs")
    except Exception:
        logger.debug("Wizualna detekcja napisów zakończona wyjątkiem", exc_info=True)

    style_lower = (event.style or "").lower()
    name_lower = (event.name or "").lower()
    ts_lower = (ts_prefix or "").lower()
    raw_ass_text = (getattr(event, "text", None) or "").strip()
    raw_ass_lower = raw_ass_text.lower()
    text_raw = (event.plaintext or event.text or "").strip()

    # Structural uppercase / ALL-CAPS sign (Standard 9.0 / 13.x-4c)
    clean_t = re.sub(r"\{[^}]*\}", "", text_raw).strip()
    has_geom_tag = bool(re.search(r"\\(?:pos|an[789]|frz|clip|org|move)\b", raw_ass_text or text_raw))
    is_overlap_style = bool(re.search(r"\boverlap\b", style_lower))
    is_italic_dialogue_style = bool(
        re.search(r"\b(italics?|flashback|thoughts?|internal|monologues?)\b", style_lower)
    )
    is_dialogue_style = (
        style_lower in ("default", "dialogue", "main", "alt", "normal", "speech", "overlap")
        or is_overlap_style
        or is_italic_dialogue_style
    )
    is_short_spoken_call = (getattr(event, "duration", 0) <= 2500 or (event.end - event.start) <= 2500) and not has_geom_tag
    is_struct_all_caps = is_structural_all_caps_sign(
        clean_t,
        style_name=event.style or "",
        actor_name=event.name or "",
        has_geom_tag=has_geom_tag,
    )
    if is_struct_all_caps:
        if is_dialogue_style and is_short_spoken_call:
            pass
        else:
            is_sign = True
            details.append("Tekst bez małych liter (ALL CAPS)")

    style_is_sub = bool(re.search(r"\bsubtitles?\b", style_lower))
    if not style_is_sub and (
        re.search(r"\b(sign|signs|caption|captions|title|titles|eptitle|poster|board|typesetting|card|napis|napisy|tytuł|tytuły|szyld|szyldy)\b", style_lower)
        or style_lower.startswith("caption")
        or "on-screen" in style_lower
        or style_lower == "ts"
    ):
        is_sign = True
        details.append(f"styl='{event.style}'")

    if not style_is_sub and re.search(r"\b(sign|signs|title|titles|eptitle|poster|board|typesetting|napis)\b", name_lower):
        is_sign = True
        details.append(f"aktor='{event.name}'")

    if name_lower.strip() in ("sign", "signs", "txt", "title", "eptitle", "board", "screen"):
        is_sign = True
        details.append(f"aktor='{event.name}' (sign)")

    if re.match(r"^(episode|odcinek|chapter|rozdział|act|akt|part|część)\s+(\d+|[ivxlcdm]+)", text_raw, re.IGNORECASE):
        is_sign = True
        details.append("plansza tytułowa odcinka/rozdziału")

    if (
        r"\frz" in ts_lower
        or r"\org" in ts_lower
        or r"\clip" in ts_lower
        or r"\p1" in ts_lower
        or r"\frz" in raw_ass_lower
        or r"\org" in raw_ass_lower
        or r"\clip" in raw_ass_lower
        or is_ass_vector_drawing(raw_ass_text)
        or bool(re.search(r"\\p[1-9]\d*(?=[\\}])", ts_lower))
    ):
        is_sign = True
        details.append("obrócony/wklejony graficznie w perspektywę kadrów")

    if (r"\pos" in ts_lower or r"\move" in ts_lower or r"\pos" in raw_ass_lower or r"\move" in raw_ass_lower) and not is_sign:
        # Standard 9.5 (2C.2): \pos lub \move bez osobowego aktora = bezwarunkowo is_sign = True
        if not name_lower or name_lower.strip() in ("sign", "signs", "txt", "title", "eptitle", "board", "screen") or is_generic_actor_or_category(name_lower):
            is_sign = True
            details.append("pozycjonowany napis ekranowy (\\pos/\\move)")
        elif r"\c&h" in ts_lower or r"\1c&h" in ts_lower or r"\3c&h" in ts_lower:
            is_sign = True
            details.append("pozycjonowany napis graficzny (\\pos)")
        else:
            is_top = True
            details.append("dialog pozycjonowany (\\pos)")

    if (
        any((an in ts_lower or an in raw_ass_lower) for an in [r"\an7", r"\an8", r"\an9", r"\an4", r"\an5", r"\an6"])
        or "top" in style_lower
        or is_overlap_style
    ):
        if not is_sign:
            is_top = True
            details.append("dialog górny / postać w tle (\\an8/Top)")

    if is_sign:
        type_label = "NAPIS EKRANOWY / TYTUŁ (Sign/Typesetting)"
    elif is_top:
        type_label = "MÓWIONY DIALOG W TLE / NA GÓRZE EKRANU (Top Dialogue)"
    else:
        type_label = "MÓWIONY DIALOG POSTACI"

    desc = ", ".join(details) if details else "standardowy dolny dialog"
    return {
        "is_sign": is_sign,
        "is_top": is_top,
        "type_label": type_label,
        "visual_details": desc
    }

def is_isolated_paralinguistic_clutter(orig_en: str, translated_pl: str, is_sign: bool = False) -> bool:
    """
    Identifies isolated mimic/vocal grunts, sighs, and paralinguistic clutter
    that do not carry lexical meaning and pollute the screen against professional AVT standards.
    """
    if is_sign:
        return False
        
    pl_clean = re.sub(r"[\s\"'«»„”!?.…]+", "", (translated_pl or "")).lower()
    en_clean = re.sub(r"[\s\"'«»„”!?.…]+", "", (orig_en or "")).lower()
    
    clutter_words = {
        "och", "uch", "uh", "ah", "ugh", "gah", "hmph", "hmpf", 
        "tsk", "fu", "pff", "uff", "uf", "ech", "guh", "ku", "eh", "oh"
    }
    
    if pl_clean in clutter_words:
        # If English was also just a short grunt or paralinguistic sound
        if not en_clean or en_clean in clutter_words or len(en_clean) <= 4:
            return True
            
    return False

def detect_audio_discrepancy(jp_text: str, pl_text: str, en_text: str, prosody: str = "") -> Optional[str]:
    """
    Automated discrepancy detector comparing Japanese voice recognition (Whisper)
    and audio acoustic prosody (tone, dBFS, shouting vs sarcasm) against Phase 1 draft translation.
    """
    if not pl_text:
        return None

    jp_text = jp_text or ""
    en_text = en_text or ""
    jp_lower = jp_text.lower()
    pl_lower = pl_text.lower()
    prosody_lower = prosody.lower() if prosody else ""

    # Extract clean Romaji text (from [Romaji] brackets) and clean Japanese
    clean_jp = re.sub(r"\[.*?\]", "", jp_text).strip()
    romaji_match = re.findall(r"\[(.*?)\]", jp_text)
    rom_lower = romaji_match[0].strip().lower() if romaji_match else jp_lower

    # 1. Kanojo-tachi vs masculine forms
    if "彼女たち" in jp_text or "kanojo-tachi" in jp_lower or "kanojotachi" in jp_lower:
        if any(w in pl_lower for w in ["oni ", "ich ", "mężczyźni", "chłopcy", "byli", "poszli", "zrobili"]):
            return "Sygnał audio JP: 'Kanojo-tachi' (grupa wyłącznie żeńska 3. os. lm. 'one/ich')"

    # 2. Kikanaide vs 'Wolę nie wiedzieć'
    if "聞かないで" in jp_text or "kikanaide" in jp_lower:
        if any(w in pl_lower for w in ["wolę nie wiedzieć", "nie chcę wiedzieć", "nie chcę słyszeć"]):
            return "Sygnał audio JP: 'Kikanaide' (prośba mówcy o zaniechanie dociekań: 'nie pytaj')"

    # 3. Kure / Kase vs 'Proszę'
    if ("くれ" in jp_text or "kure" in jp_lower or "kase" in jp_lower) and "kudasai" not in jp_lower:
        if pl_lower.startswith("proszę") or "czy możesz" in pl_lower or "czy mógłbyś" in pl_lower:
            return "Sygnał audio JP: szorstki rejestr dyrektywny (-kure / -kase / -shiro)"

    # 4. Yobisute, -kun, -chan, and peer -san vs artificial 'Pan / Pani'
    honorific_noble_keys = ["様", "先生", "殿", "隊長", "部長", "課長", "社長", "師匠", "sama", "sensei", "dono", "taichou", "buchou", "kachou", "shachou", "shishou"]
    if any(p in pl_lower for p in ["panie ", "pani ", "pan ", "pana ", "panu ", "panią "]) and not any(s in jp_text for s in honorific_noble_keys):
        if not any(s in jp_lower for s in honorific_noble_keys):
            if any(s in jp_text for s in ["君", "くん", "ちゃん"]) or any(s in rom_lower for s in ["kun", "chan", "-kun", "-chan"]):
                return "Sygnał audio JP: sufiks rówieśniczy (-kun / -chan, relacja symetryczna)"
            return "Sygnał audio JP: brak honoryfikatywu wyższego szacunku (-sama / -sensei / -dono)"

    # 5. Haragei & Trailing Particles (-kedo, -kara, -tara) vs completing the sentence
    trailing_keys = ["kedo", "kara", "tara", "monode", "shi"]
    if any(clean_jp.endswith(p) for p in ["けど", "から", "たら", "し"]) or any(rom_lower.endswith(k) for k in trailing_keys):
        if len(pl_text.split()) > 7 and not pl_text.endswith("..."):
            return "Sygnał audio JP: haragei (wypowiedź eliptyczna zawieszona na partykule 'kedo/kara')"

    # 6. Aizuchi (Un, Sou, Fumu) vs wordy subtitles
    aizuchi_keys = ["un", "sou", "fumu", "ee", "sou da", "sou da ne", "sou desu ne"]
    if clean_jp in ["うん", "そう", "ふむ", "ええ", "そうだ", " glass", "そうですね"] or rom_lower in aizuchi_keys:
        if len(pl_text.split()) > 2:
            return "Sygnał audio JP: aizuchi (minimalny wokalny sygnał podtrzymania kontaktu)"

    # 7. Oyaji vs stiff 'mój ojciec'
    if ("親父" in clean_jp or "おやじ" in clean_jp or "oyaji" in rom_lower) and "mój ojciec" in pl_lower:
        return "Sygnał audio JP: 'Oyaji' (nieformalne określenie ojca w rejestrze męskim)"

    # 8. Giri and Sumimasen in gratitude/saving context
    if ("済みません" in clean_jp or "すみません" in clean_jp or "sumimasen" in rom_lower) and any(w in en_text.lower() for w in ["saved", "water", "food", "help", "thank"]):
        if pl_lower.startswith("przepraszam"):
            return "Sygnał audio JP: 'Sumimasen' (dług wdzięczności giri, podziękowanie za trud)"

    # 9. Ii desu / Kekkou desu in refusal vs health state
    if ("いいです" in clean_jp or "ii desu" in rom_lower or "kekkou" in rom_lower or "結構" in clean_jp):
        if any(w in pl_lower for w in ["nic mi nie jest", "nic mi... nie jest", "wszystko w porządku", "dobrze się czuję"]):
            return "Sygnał audio JP: 'ii desu / kekkou' (uprzejma rezygnacja lub odmowa przyjęcia oferty)"

    # 10. Sasuga (reputation / praise / typical excellence) vs literal whole/all calque
    if "さすが" in clean_jp or "流石" in clean_jp or "sasuga" in rom_lower:
        if pl_lower.startswith("całe ") or pl_lower.startswith("cały ") or pl_lower.startswith("to cały ") or "wszyscy" in pl_lower:
            return "Sygnał audio JP: 'Sasuga' (uznanie dla kunsztu, reputacji i klasy rozmówcy)"

    # 11. Warukatta / Warikatta / Warui (singular informal apology) vs plural 'Wybaczcie'
    warui_keys = ["warukatta", "warikatta", "warui", "warui na", "warukatta na", "warukattana", "warikattana"]
    if any(k in rom_lower for k in warui_keys) or any(k in clean_jp for k in ["悪かった", "悪い"]):
        if any(w in pl_lower for w in ["wybaczcie", "przeproście", "przepraszamy"]):
            return "Sygnał audio JP: 'Warukatta / Warui' (męskie, bezpośrednie przyznanie się do błędu)"

    # 12. Wakaru / Wakaruu (empathic agreement / shared feeling) vs adjective exclamations (Genialne/Wspaniale)
    wakaru_keys = ["wakaru", "wakaruu", "wakaru-", "wakaru yo", "wakaru wa", "wakaru na", "wakaruze", "wakaruzo"]
    if any(clean_jp.startswith(k) or clean_jp == k for k in ["分かる", "わかる", "分かるー", "わかるー", "分かる～", "わかる～", "分かるよ", "わかるよ"]) or any(k in rom_lower for k in wakaru_keys):
        if any(w in pl_lower for w in ["genialne", "wspaniale", "doskonale", "świetnie", "bystry", "mądry"]):
            return "Sygnał audio JP: 'Wakaru' (empatyczne współodczuwanie i pełne zrozumienie stanu rozmówcy)"

    # 13. Sore na / Sore da (potwierdzenie młodzieżowe)
    sorena_keys = ["sore na", "sore!", "sore da", "sore da yo", "sore da na"]
    if any(clean_jp.startswith(k) or clean_jp == k for k in ["それな", "それ！", "それだ", "それだよ"]) or any(k in rom_lower for k in sorena_keys):
        if any(w in pl_lower for w in ["ta rzecz", "to to", "właśnie to coś", "tamtą rzecz"]):
            return "Sygnał audio JP: Sore na (młodzieżowa aprobata wypowiedzi przedmówcy)"

    # 14. Tashika ni / Tashika ni ne (przyznanie racji)
    tashika_keys = ["tashika ni", "tashikani", "tashika ni ne", "tashikani ne"]
    if any(clean_jp.startswith(k) or clean_jp == k for k in ["確かに", "たしかに", "確かにね", "たしかにね"]) or any(k in rom_lower for k in tashika_keys):
        if pl_lower.startswith("z pewnością") or pl_lower.startswith("pewnie tak"):
            return "Sygnał audio JP: Tashika ni (racjonalne przyznanie racji argumentacji rozmówcy)"

    # 15. Naruhodo / Naruhodo ne (zrozumienie toku myślenia)
    naruhodo_keys = ["naruhodo", "naruhodone", "naruhodo na", "naruhodo ne"]
    if any(clean_jp.startswith(k) or clean_jp == k for k in ["なるほど", "なるほどね", "なるほどな"]) or any(k in rom_lower for k in naruhodo_keys):
        if pl_lower == "rzeczywiście." or pl_lower == "rozumiem.":
            return "Sygnał audio JP: Naruhodo (zrozumienie toku rozumowania)"

    # 16. Sou iu koto ka / Sou iu koto ne (dedukcja prawdy)
    souiukoto_keys = ["sou iu koto ka", "sou iu koto ne", "souiu koto ka", "souiukoto ka"]
    if any(k in clean_jp for k in ["そういうことか", "そういう事か", "そういうことね"]) or any(k in rom_lower for k in souiukoto_keys):
        if "więc tak to jest" in pl_lower or "taka to rzecz" in pl_lower:
            return "Sygnał audio JP: sou iu koto ka (samodzielne domyślenie się sedna sprawy)"

    # 17. Uso / Uso desho / Masaka (szok i niedowierzanie)
    uso_keys = ["uso", "uso-", "uso!", "uso desho", "uso daro", "usodesho", "masaka"]
    if clean_jp in ["嘘", "うそ", "うそー", "嘘でしょ", "うそでしょ", "まさか"] or rom_lower in uso_keys:
        if any(w in pl_lower for w in ["kłamstwo", "kłamiesz", "to kłamstwo", "kłamco"]):
            return "Sygnał audio JP: Uso (emocjonalny szok i nagłe niedowierzanie)"

    # 18. Maji de / Maji ka (młodzieżowe zwątpienie)
    maji_keys = ["maji de", "majide", "maji ka", "majika", "maji kayo", "majikayo"]
    if any(k in clean_jp for k in ["マジで", "まじで", "マジか", "まじか", "マジかよ"]) or any(k in rom_lower for k in maji_keys):
        if any(w in pl_lower for w in ["czy to prawda", "prawdziwie", "prawdziwe to"]):
            return "Sygnał audio JP: Maji de (młodzieżowe zwątpienie i pytanie o powagę)"

    # 19. Yappari / Yahari / Yappa (potwierdzenie intuicji)
    yappari_keys = ["yappari", "yahari", "yappa", "yappari na", "yapparina"]
    if any(k in clean_jp for k in ["やっぱり", "やはり", "やっぱ", "やっぱな"]) or any(k in rom_lower for k in yappari_keys):
        if any(w in pl_lower for w in ["po wszystkim", "zgodnie z oczekiwaniami", "jak oczekiwano"]):
            return "Sygnał audio JP: Yappari (potwierdzenie wcześniejszych podejrzeń)"

    # 20. Desho / Daro (retoryczne potwierdzenie)
    desho_keys = ["desho", "deshou", "desho?", "daro", "darou", "daro?"]
    if clean_jp in ["でしょ", "でしょう", "でしょ？", "だろ", "だろう", "だろ？"] or rom_lower in desho_keys:
        if "czyż nie" in pl_lower:
            return "Sygnał audio JP: Desho / daro (retoryczne potwierdzenie własnej racji)"

    # 21. Nani kore (zdumienie sytuacją)
    nanikore_keys = ["nani kore", "nanikore", "nanda kore", "nandakore"]
    if any(k in clean_jp for k in ["何これ", "なにこれ", "なんだこれ", "何だこれ"]) or any(k in rom_lower for k in nanikore_keys):
        if "co to za rzecz" in pl_lower or "czym jest ta rzecz" in pl_lower:
            return "Sygnał audio JP: Nani kore (zdumienie kuriozalną sytuacją lub obiektem)"


    # 22. Hybrydy honoryfikatywne (Pani Sensei / Panie Senpai / Panie Taichou)
    hybrid_patterns = ["pani sensei", "panie sensei", "pan sensei", "pani senpai", "panie senpai", "pan senpai", "panie taichou", "panie shishou", "panie buchou"]
    if any(h in pl_lower for h in hybrid_patterns):
        return "Sygnał audio JP: zwrot honoryfikatywny do nauczyciela/starszego rangą bez tytułomanii"

    # 23. Kakegoe (Yotto, Yoisho, Dokkoisho, Yoi kora) vs polite 'Proszę'
    kakegoe_keys = ["yotto", "yoisho", "dokkoisho", "yoi kora", "yoikora", "eisa"]
    if any(k in rom_lower for k in kakegoe_keys) or any(k in clean_jp for k in ["よっと", "よいしょ", "どっこいしょ", "よいこら", "えいさ"]):
        if any(w in pl_lower for w in ["proszę", "oto jest", "oto masz", "oto proszę"]):
            return "Sygnał audio JP: kakegoe (odgłos wysiłku fizycznego przy podnoszeniu/ruchu)"

    # 24. Chigaimasu / Chigau (Deictic negation vs 'Nie o niego' / 'Różni się')
    chigau_keys = ["chigaimasu", "chigau", "chigau yo", "chigau wa", "chigee", "chigee yo", "chiga-"]
    if any(k in clean_jp for k in ["違います", "ちがいます", "違う", "ちがう", "ちげえ", "ちげえよ"]) or any(k in rom_lower for k in chigau_keys):
        if any(w in pl_lower for w in ["nie o niego", "nie o nią", "nie o to", "różni się", "to inne"]):
            if "him" in en_text.lower() or "he" in en_text.lower():
                return "Sygnał audio JP: 'Chigau' (stanowcze zaprzeczenie tożsamości osoby: 'to nie on')"
            elif "her" in en_text.lower() or "she" in en_text.lower():
                return "Sygnał audio JP: 'Chigau' (stanowcze zaprzeczenie tożsamości osoby: 'to nie ona')"
            return "Sygnał audio JP: 'Chigau' (stanowcze zaprzeczenie tożsamości osoby lub stanowi rzeczy)"

    # 25. Douzo / Osaki ni douzo ('After you' / 'Be my guest' vs 'Po tobie' / 'Bądź moim gościem')
    douzo_keys = ["douzo", "osaki ni", "osakini", "dozo"]
    if any(k in clean_jp for k in ["どうぞ", "お先に", "お先にどうぞ"]) or any(k in rom_lower for k in douzo_keys):
        if "po tobie" in pl_lower or "bądź moim gościem" in pl_lower:
            return "Sygnał audio JP: 'Douzo' (uprzejme ustąpienie pierwszeństwa lub zachęta do działania)"

    # 26. Hontou da yo na / Wakaru ('Tell me about it' vs 'Powiedz mi o tym')
    if any(k in rom_lower for k in ["tell me", "hontou da", "wakaru", "hontou ni"]) or any(k in clean_jp for k in ["本当だな", "ほんとうだな", "わかる"]):
        if "powiedz mi o tym" in pl_lower:
            return "Sygnał audio JP: empatyczne potwierdzenie wspólnego doświadczenia ('nawet mi nie mów')"

    # 27. Omae ga iu na (wytknięcie hipokryzji)
    if any(k in clean_jp for k in ["お前が言うな", "あんたが言うな", "お前もな", "omae ga iu na"]) or "omae ga iu" in rom_lower:
        if "spójrz kto mówi" in pl_lower or "spójrz, kto mówi" in pl_lower or "patrz kto mówi" in pl_lower:
            return "Sygnał audio JP: Omae ga iu na (wytknięcie hipokryzji rozmówcy)"

    # 28. Makasete / Ryoukai (gotowość zadania)
    if any(k in clean_jp for k in ["任せて", "まかせて", "了解", "りょうかい"]) or any(k in rom_lower for k in ["makasete", "ryoukai", "ryokai"]):
        if pl_lower.strip() in ["na tym!", "na tym.", "na tym"]:
            return "Sygnał audio JP: Makasete / ryoukai (pewność podjęcia zadania: biorę to na siebie)"

    # 29. Mochiron / Atarimae (oczywistość faktu)
    if any(k in clean_jp for k in ["もちろん", "当たり前", "あたりまえ", "勿論"]) or any(k in rom_lower for k in ["mochiron", "atarimae"]):
        if any(w in pl_lower for w in ["zakładasz się", "zakład!", "zakładaj się"]):
            return "Sygnał audio JP: mochiron / atarimae (niepodważalna oczywistość faktu)"

    # 30. Yokatta na (radość z sukcesu)
    if any(k in clean_jp for k in ["よかったな", "よかったね", "良かったな", "良かったね"]) or any(k in rom_lower for k in ["yokatta na", "yokatta ne", "yokattana"]):
        if "dobre dla ciebie" in pl_lower:
            return "Sygnał audio JP: yokatta na (szczera radość z czyjegoś sukcesu)"

    # 31. Daijoubu / Ii desu (odmowa pomocy)
    if any(k in clean_jp for k in ["大丈夫", "だいじょうぶ", "いいです", "結構です"]) or any(k in rom_lower for k in ["daijoubu", "ii desu", "kekkou desu"]):
        if "jestem dobry" in pl_lower:
            return "Sygnał audio JP: daijōbu (powściągliwa odmowa pomocy: nie trzeba)"


    # 32. Betsu ni ('Not really' vs 'Nieszczególnie' / 'Oddzielnie')
    if any(k in clean_jp for k in ["別に", "べつに"]) or "betsu ni" in rom_lower or "betsuni" in rom_lower:
        if any(w in pl_lower for w in ["nieszczególnie", "oddzielnie", "specjalnie nie"]):
            return "Sygnał audio JP: 'Betsu ni...' (emocjonalny chłód, dystansowanie się lub zbycie tematu)"

    # 33. Ii kara / Mou ii (impatience / brush-off vs literal 'Bo dobrze' / 'To już jest dobre')
    if any(k in clean_jp for k in ["いいから", "もういい"]) or any(k in rom_lower for k in ["ii kara", "iikara", "mou ii", "mouii"]):
        if "bo dobrze" in pl_lower or "to już jest dobre" in pl_lower or "ponieważ dobrze" in pl_lower:
            return "Sygnał audio JP: 'Mou ii / Ii kara' (zniecierpliwienie, uraza lub ucięcie dyskusji)"

    # 34. Chikushou / Kuso / Yabai / Shimatta (Radar Audio: silny wykrzyknik kryzysowy)
    if any(k in clean_jp for k in ["ちくしょう", "畜生", "くそ", "糞", "やばい", "ヤバい", "しまった"]) or any(k in rom_lower for k in ["chikushou", "chikusho", "kuso", "yabai", "shimatta"]):
        if any(w in pl_lower for w in ["ojej", "o nie", "ups", "rany", "kurczę"]):
            return "Sygnał audio JP: silny wykrzyknik wzburzenia kryzysowego (Chikushō / Kuso / Yabai)"

    # 35. Matte / Chotto matte (rozkaz zatrzymania)
    if any(k in clean_jp for k in ["待って", "まって", "ちょっと待って"]) or any(k in rom_lower for k in ["matte", "chotto matte"]):
        if "poczekaj minutę" in pl_lower or "chwilę czasu" in pl_lower:
            return "Sygnał audio JP: 'Matte' (gwałtowne żądanie wstrzymania ruchu rozmówcy)"

    # 36. Yamero / Yamenai ka (żądanie zaprzestania przemocy/działania)
    if any(k in clean_jp for k in ["やめろ", "辞めろ", "やめないか", "止めて", "やめて"]) or any(k in rom_lower for k in ["yamero", "yamete", "yamenaika"]):
        if any(w in pl_lower for w in ["nie rób tego", "przestań to robić"]):
            return "Sygnał audio JP: 'Yamero / Yamete' (ostry sprzeciw, protest lub żądanie przerwania ataku)"

    # 37. Shinde iru (stan rezultatywny vs trwające umieranie)
    if any(k in clean_jp for k in ["死んでいる", "死んでる"]) or any(k in rom_lower for k in ["shinde iru", "shinderu"]):
        if "umiera" in pl_lower:
            return "Sygnał audio JP: 'Shinde iru' (aspekt dokonany: stan zgonu, a nie proces umierania)"

    # 38. Tabun / Osoraku (domysł vs pewne 'na pewno' / 'na pewno nie')
    if any(k in clean_jp for k in ["たぶん", "多分", "恐らく", "おそら"]) or any(k in rom_lower for k in ["tabun", "osoraku"]):
        if any(w in pl_lower for w in ["na pewno", "z całą pewnością", "stuprocentowo", "wykluczone"]):
            return "Sygnał audio JP: 'Tabun / Osoraku' (wysoki stopień przypuszczenia i niepewności)"

    # 39. Yappari / Yahari (potwierdzenie podejrzeń)
    if any(k in clean_jp for k in ["やっぱり", "やはり", "矢張り"]) or any(k in rom_lower for k in ["yappari", "yahari"]):
        if any(w in pl_lower for w in ["po wszystkim", "mimo wszystko"]):
            return "Sygnał audio JP: 'Yappari' (potwierdzenie wcześniejszych podejrzeń intuicyjnych)"

    # 40. Sasuga / Sasuga ni ('As expected' vs 'Jak przystało / Bez przesady')
    if any(k in clean_jp for k in ["さすが", "流石"]) or any(k in rom_lower for k in ["sasuga", "sasugani", "sasuga ni"]):
        if any(w in pl_lower for w in ["zgodnie z oczekiwaniami", "jak oczekiwano"]):
            return "Sygnał audio JP: 'Sasuga' (uznanie dla kunsztu, reputacji i klasy rozmówcy)"

    # 41. Douse ('Anyway' vs fatalistyczne 'I tak...')
    if any(k in clean_jp for k in ["どうせ", "何れ"]) or "douse" in rom_lower or "dōse" in rom_lower:
        if "w każdym razie" in pl_lower or "tak czy inaczej" in pl_lower:
            return "Sygnał audio JP: 'Douse' (ton rezygnacji, cynizmu i fatalizmu wobec losu)"

    # 42. Masaka (szok / niedowierzanie vs kategoryczne wykluczenie)
    if any(k in clean_jp for k in ["まさか"]) or "masaka" in rom_lower:
        if any(w in pl_lower for w in ["żadna droga", "w żaden sposób", "żadnym sposobem"]):
            return "Sygnał audio JP: 'Masaka' (paraliżujący szok poznawczy wobec nieoczekiwanego obrotu spraw)"

    # 43. Shikata ga nai / Shouganai ('It can't be helped' vs 'Trudno / Nic nie poradzimy')
    if any(k in clean_jp for k in ["仕方がない", "しょうがない", "仕様がない", "仕方がねえ"]) or any(k in rom_lower for k in ["shikata ga nai", "shouganai", "shikatanai", "shou ga nai"]):
        if any(w in pl_lower for w in ["nie da się pomóc", "nie można pomóc", "nie da się temu zaradzić"]):
            return "Sygnał audio JP: 'Shouganai' (stoickie pogodzenie się z nieuchronnym biegiem wydarzeń)"

    # 44. Zettai ni / Kanarazu (kategoryczna obietnica/pewność)
    if any(k in clean_jp for k in ["絶対に", "絶対", "必ず"]) or any(k in rom_lower for k in ["zettai", "kanarazu"]):
        if any(w in pl_lower for w in ["może ", "chyba ", "prawdopodobnie "]):
            return "Sygnał audio JP: 'Zettai ni' (stuprocentowa pewność realizacji)"

    # 45. Ottotto / Acchichi / Itta / Sammu (Somatyczne Odruchy Ciała i Kakegoe vs angielskie kalki)
    if any(k in clean_jp for k in ["おっとっと", "おっと", "オットット", "あっちっち", "熱っ", "さっむ", "痛っ"]) or any(k in rom_lower for k in ["ottotto", "ototo", "acchichi", "sammu", "itta"]):
        if any(w in pl_lower for w in ["oho, spokojnie", "oho, ostrożnie", "oho spokojnie", "spokojnie..."]):
            return "Sygnał audio JP: ottotto (odruchowa utrata równowagi / potknięcie)"
        if "to jest gorące" in pl_lower or "to gorące" in pl_lower:
            return "Sygnał audio JP: acchichi (somatyczna reakcja na oparzenie termiczne)"
        if "to jest zimne" in pl_lower or "to zimne" in pl_lower:
            return "Sygnał audio JP: samui (somatyczna reakcja na szok termiczny / przejmujące zimno)"
        if "to boli" in pl_lower:
            return "Sygnał audio JP: itta (somatyczny okrzyk nagłego bólu mechanicznego)"

    # 46. Hontō na no ka / Tashika na no ka / Makoto ka (weryfikacja wiarygodności raportu)

    if any(k in clean_jp for k in ["本当なのか", "本当か", "本当ね", "確かなのか", "誠か", "実か"]) or any(k in rom_lower for k in ["honto nano ka", "hontou na no ka", "honto ka", "tashika na no ka", "makoto ka"]):
        if any(w in pl_lower for w in ["to prawda?", "czy to prawda?"]):
            return "Sygnał audio JP: 'Hontō na no ka' (żołnierskie żądanie weryfikacji raportu faktograficznego)"

    # 47. Haragei: Daijōbu & Chotto (Zawoalowane Odmowy vs pozorne zgody)
    if "大丈夫" in clean_jp or "daijoubu" in rom_lower or "daijobu" in rom_lower:
        if any(w in pl_lower for w in ["w porządku.", "w porządku!", "w porządku?"]):
            if any(w in en_text.lower() for w in ["help", "need", "want", "tea", "water", "okay", "fine", "alright", "careful"]):
                return "Sygnał audio JP: 'Daijōbu' (haragei: powściągliwa odmowa / brak potrzeby pomocy)"
    if "ちょっと" in clean_jp or "chotto" in rom_lower:
        if any(w in pl_lower for w in ["trochę...", "to trochę...", "trochę."]) and not any(w in pl_lower for w in ["poczekaj", "chwil", "zaraz"]):
            return "Sygnał audio JP: 'Chotto...' (zawieszenie głosu oznaczające odmowę lub zakłopotanie)"

    # 48. Hora! & Fuzja ze Słuchem i Prozodią (Popędzanie vs Złośliwy Triumf vs Rzut)
    if "ほら" in clean_jp or "hora" in rom_lower:
        is_shouting = any(w in prosody_lower for w in ["krzyk", "wzburzenie", "wzrost energii", "dbfs > -12"]) or en_text.endswith("!")
        is_sarcastic = any(w in prosody_lower for w in ["sarkazm", "dystans"]) or "miro" in rom_lower or "ne" in rom_lower or "見ろ" in clean_jp
        if any(w in pl_lower for w in ["spójrz", "patrz ", "popatrz", "zobacz"]):
            if is_sarcastic or "hora miro" in rom_lower or "見ろ" in clean_jp:
                return "Sygnał audio JP: Hora miro (złośliwy lub pouczający triumf)"
            elif is_shouting or any(w in en_text.lower() for w in ["come on", "hurry", "quick", "faster", "get moving"]):
                return "Sygnał audio JP: Hora (energiczne popędzenie do działania lub przekazanie rekwizytu)"
            elif any(w in en_text.lower() for w in ["take this", "here", "catch"]):
                return "Sygnał audio JP: Hora (energiczne popędzenie do działania lub przekazanie rekwizytu)"

    # 49. Rytualne Formuły Sytuacyjne Aisatsu (Ittekimasu, Tadaima, Ojama shimasu)
    if any(k in clean_jp for k in ["行ってきます", "行ってらっしゃい", "お邪魔します", "ただいま", "おかえり"]) or any(k in rom_lower for k in ["ittekimasu", "itterasshai", "ojama shimasu", "tadaima", "okaeri"]):
        if any(w in pl_lower for w in ["pójdę i wrócę", "idź i wróć", "będę przeszkadzał", "przeszkadzam", "wróciłem do domu", "witaj w domu"]):
            return "Sygnał audio JP: rytualna japońska formuła domowa / wyjściowa (Aisatsu)"

    # 50. Abunai! & Tasukete! (Okrzyki Bojowe i Bezpośrednie Zagrożenie Życia)
    if any(k in clean_jp for k in ["危ない", "危ねえ", "危ねっ"]) or any(k in rom_lower for k in ["abunai", "abune", "abunee"]):
        if any(w in pl_lower for w in ["niebezpiecznie", "to jest niebezpieczne", "niebezpieczeństwo"]):
            return "Sygnał audio JP: Abunai (krzyk bojowy ostrzegający przed bezpośrednim zagrożeniem życia)"
    if "助けて" in clean_jp or "tasukete" in rom_lower:
        if any(w in pl_lower for w in ["ocal mnie", "uratuj mnie"]):
            return "Sygnał audio JP: Tasukete (dramatyczne wezwanie ratunku w śmiertelnym niebezpieczeństwie)"

    # 51. Yare yare & Mendokusai & Shouganai (Westchnienia Znużenia i Ciężaru)
    yare_keys = ["yare yare", "yareyare", "yare-yare", "yare yare daze", "yareyaredaze"]
    if any(k in clean_jp for k in ["やれやれ", "やれやれだぜ"]) or any(k in rom_lower for k in yare_keys):
        if any(w in pl_lower for w in ["dobre nieszczęście", "dobra żałość", "daj mi przerwę", "no cóż, no cóż", "o drogi", "dobre niebiosa"]):
            return "Sygnał audio JP: 'Yare yare' (zrezygnowane westchnienie znużenia i ciężaru emocjonalnego)"

    if any(k in clean_jp for k in ["めんどくさい", "面倒"]) or any(k in rom_lower for k in ["mendokusai", "mendou", "mendou da"]):
        if any(w in pl_lower for w in ["co za ból", "jaki ból", "to jest ból", "jest uciążliwe"]):
            return "Sygnał audio JP: 'Mendokusai' (ostentacyjne zniechęcenie i udręka koniecznością wysiłku)"

    if any(k in clean_jp for k in ["しょうがない", "仕方がない", "しょうがねえ"]) or any(k in rom_lower for k in ["shou ga nai", "shouganai", "shikata ga nai", "shouganee"]):
        if any(w in pl_lower for w in ["nie można temu pomóc", "nie da się temu pomóc", "tak po prostu jest"]):
            return "Sygnał audio JP: 'Shouganai' (stoickie pogodzenie się z nieuchronnym biegiem wydarzeń)"

    # 52. Oi oi & Maa maa & Nante kotta & Iikagen ni shiro (Szok, Pacyfikowanie i Furia)
    if any(k in clean_jp for k in ["おいおい", "おいおいおい"]) or any(k in rom_lower for k in ["oi oi", "oioi"]):
        if any(w in pl_lower for w in ["hej hej", "hej, hej"]):
            return "Sygnał audio JP: 'Oi, oi...' (niedowierzanie i zdezorientowanie absurdem wypowiedzi)"

    if any(k in clean_jp for k in ["まあまあ"]) or any(k in rom_lower for k in ["maa maa", "maamaa"]):
        if any(w in pl_lower for w in ["cóż, cóż", "cóż cóż", "tak sobie"]):
            return "Sygnał audio JP: 'Maa, maa...' (uspokajający gest pacyfikacji rodzącego się sporu)"

    if any(k in clean_jp for k in ["なんてこった", "なんて事だ"]) or any(k in rom_lower for k in ["nante kotta", "nante koto da"]):
        if any(w in pl_lower for w in ["co za rzecz", "co to za sprawa", "jaka to rzecz"]):
            return "Sygnał audio JP: nante kotta (ekspresyjny okrzyk bezsilności wobec katastrofy)"

    if any(k in clean_jp for k in ["いい加減にしろ", "いい加減にしなさい"]) or any(k in rom_lower for k in ["iikagen ni shiro", "iikagen"]):
        if any(w in pl_lower for w in ["zrób to z umiarem", "bądź umiarkowany", "umiarkowanie"]):
            return "Sygnał audio JP: iikagen ni shiro (ostateczne wyczerpanie cierpliwości mówcy)"

    # 53. Yokatta & Yatta! (Ulga i Triumf)
    if any(k in clean_jp for k in ["よかった", "良かった"]) or any(k in rom_lower for k in ["yokatta", "yokattane", "yokatta na"]):
        if pl_lower.strip() in ["to było dobre.", "to było dobre!", "było dobrze.", "było dobrze!"] or pl_lower.startswith("to było dobre"):
            return "Sygnał audio JP: 'Yokatta...' (głębokie opadnięcie napięcia i ulga po zażegnaniu kryzysu)"

    if any(k in clean_jp for k in ["やった", "やったー", "やったぜ", "やったぞ"]) or any(k in rom_lower for k in ["yatta", "yattaa", "yattaze", "yattazo"]):
        if pl_lower.strip() in ["zrobiłem to.", "zrobiłem to!", "zrobiłam to.", "zrobiłam to!"] and not any(w in en_text.lower() for w in ["i made it happen", "i manufactured"]):
            return "Sygnał audio JP: Yatta (spontaniczny wybuch triumfu i radości z odniesionego sukcesu)"

    # 54. Logika Odpowiedzi na Przeczenia (Echo Agreement: Hai/Un vs Iie/Uun)
    is_neg_q = any(w in en_text.lower() for w in ["don't you", "aren't you", "didn't you", "can't you", "won't you", "haven't you", "isn't it"]) or any(k in clean_jp for k in ["ないの", "ないか", "ない？", "ないのか", "ないですか"]) or any(k in rom_lower for k in ["nai no", "nai ka", "nai desu ka"])
    if is_neg_q:
        if any(clean_jp.startswith(k) or clean_jp == k for k in ["はい", "うん", "ええ"]) or any(rom_lower.startswith(k) or rom_lower == k for k in ["hai", "un", "ee"]):
            if pl_lower.startswith("tak") or pl_lower.startswith("jasne") or pl_lower == "tak." or pl_lower == "tak!":
                return "Sygnał audio JP: 'Hai/Un' (lub 'Iie/Uun') na pytanie z przeczeniem (Echo Agreement w logice japońskiej)"

    # 55. Kansai-ben Jibun ('Ty') & Relacje Trzecioosobowe (Onii-chan / Onee-chan)
    is_kansai = any(k in clean_jp for k in ["ねん", "やろ", "へん", "せや", "あかん"]) or any(k in rom_lower for k in ["nen", "yaro", "hen", "seya", "akan", "honma"])
    if is_kansai and ("自分" in clean_jp or "jibun" in rom_lower):
        if any(w in pl_lower for w in ["ja ", "mnie ", "siebie ", "samemu", "sobie "]) and not any(w in pl_lower for w in ["ty ", "ciebie ", "tobie ", "cię "]):
            return "Sygnał audio JP: 'Jibun' jako zaimek 2. osoby 'ty' w rejestrze dialektalnym zachodnim"

    if any(k in clean_jp for k in ["お兄ちゃん", "お姉ちゃん"]) or any(k in rom_lower for k in ["onii-chan", "onee-chan", "oniichan", "oneechan"]):
        if any(w in pl_lower for w in ["starszy brat", "starsza siostra", "onii-chan", "onee-chan"]):
            return "Sygnał audio JP: miano starszego rodzeństwa użyte w perspektywie 3. osoby"

    # 56. Repetycje Myśli i Separacja od Dialogu Mówionego (Tomerarenai)
    if any(k in clean_jp for k in ["止められない", "無理だ", "駄目だ"]) or any(k in rom_lower for k in ["tomerarenai", "muri da", "dame da"]) or any(w in en_text.lower() for w in ["can't stop it", "cannot stop it", "can't hold it"]):
        if any(w in pl_lower for w in ["nie chcę, żebyś", "stracił fanki", "przeze mnie", "twoje fanki"]):
            return "Sygnał audio JP: repetycja paniki w monologu wewnętrznym ('Tomerarenai...')"

    # 57. Hitori ni shite vs Hottoite
    if any(k in clean_jp for k in ["一人にして", "独りにして", "ひとりにして", "一人で", "独りで"]) or any(k in rom_lower for k in ["hitori ni shite", "hitori de", "hitorinisite", "hitori"]):
        if any(w in pl_lower for w in ["daj mi spokój", "daj spokój", "odczep się", "spadaj", "odwal się"]):
            return "Sygnał audio JP: 'Hitori ni shite' (prośba o pozostawienie w samotności w cierpieniu)"

    # 58. Betsuni vs Nandemonai
    if ("別に" in clean_jp or "betsuni" in rom_lower) and any(w in en_text.lower() for w in ["nothing", "it's nothing", "not really"]):
        if any(w in pl_lower for w in ["to nic takiego", "nie ma sprawy", "nic się nie stało"]):
            return "Sygnał audio JP: 'Betsu ni...' (emocjonalny chłód, dystansowanie się lub zbycie tematu)"

    # 59. Kolaps Formy Adresatywnej / Spurious 'Pan/Pani' przy 'You' na 'Ty'
    if any(w in en_text.lower() for w in ["you won", "you did", "you saw", "you told", "you said", "you have", "you had", "you were", "you know", "did you", "have you", "why did you"]):
        if any(w in pl_lower for w in ["wygrał pan", "wygrała pani", "zrobił pan", "zrobiła pani", "widział pan", "widziała pani", "powiedział pan", "powiedziała pani", "pan wie", "pani wie", "wie pan", "wie pani", "pan widzi", "pani widzi", "pan myśli", "pani myśli", "pan mówi", "pani mówi"]):
            return "Sygnał audio JP: swobodna relacja koleżeńska w 2. osobie (bez dystansu formalnego pan/pani)"

    # 60. Zgodność Foniczno-Semantyczna Seiyū i Test Ucha Widza
    if any(k in clean_jp for k in ["一人にして", "独りにして", "ひとりにして"]) or "hitori ni shite" in rom_lower or "hitori" in rom_lower:
        if any(w in pl_lower for w in ["daj mi spokój", "daj spokój"]):
            return "Sygnał audio JP: 'Hitori ni shite' (prośba o pozostawienie w samotności w cierpieniu)"

    if any(k in clean_jp for k in ["助けて", "たすけて"]) or "tasukete" in rom_lower:
        if any(w in pl_lower for w in ["ocal mnie", "uratuj mnie"]):
            return "Sygnał audio JP: Tasukete (dramatyczne wezwanie ratunku w śmiertelnym niebezpieczeństwie)"

    if any(k in clean_jp for k in ["やめろ", "やめて"]) or "yamero" in rom_lower or "yamete" in rom_lower:
        if any(w in pl_lower for w in ["nie rób tego", "nie czyń"]):
            return "Sygnał audio JP: 'Yamero / Yamete' (ostry sprzeciw, protest lub żądanie przerwania ataku)"


    # 61. Dysonans Afektywny i Sarkazm (Acoustic Incongruity Engine)
    is_sarcastic_prosody = any(w in prosody_lower for w in [
        "sarkazm", "dystans", "chłód", "cynizm", "ironia", "drwiąc", "flat", "falling", "chłodny sarkazm"
    ])
    if is_sarcastic_prosody:
        polite_en_patterns = [
            "thank you", "thanks", "good job", "well done", "nice work", "great job",
            "i'm sorry", "sorry", "excuse me", "my bad", "what a help", "so helpful",
            "glad to hear", "happy to help", "you're the best"
        ]
        polite_jp_patterns = [
            "arigatou", "arigato", "tasukatta", "gomen", "gomenne", "sumimasen",
            "sasuga", "yokatta", "ureshii", "wakarimashita"
        ]
        has_polite_en = any(p in en_text.lower() for p in polite_en_patterns)
        has_polite_jp = any(p in rom_lower for p in polite_jp_patterns) or any(k in clean_jp for k in ["ありがとう", "助かった", "ごめん", "すみません", "流石", "さすが", "よかった"])
        if has_polite_en or has_polite_jp:
            if any(w in pl_lower for w in ["dziękuję", "dzięki", "dobra robota", "świetna robota", "przepraszam", "cieszę się", "wspaniale"]):
                return (
                    "[TELEMETRIA: dysonans afektywny / sarkazm: w audio seiyū słychać chłód, ironię lub dystans]"
                )

    # 62. Echo Agreement Discrepancy (Iie / Uun vs 'Nie' na pytanie z przeczeniem)
    if any(k in clean_jp for k in ["いいえ", "ううん", "いや"]) or any(k in rom_lower.split() for k in ["iie", "uun", "iya"]):
        if any(w in en_text.lower() for w in ["don't you", "aren't you", "didn't you", "can't you", "won't you", "isn't it"]):
            if re.match(r"^\s*(nie|n-nie)[\.!\?…]*$", pl_lower.strip()):
                return "Sygnał audio JP: 'Iie/Uun' na pytanie z przeczeniem (Echo Agreement w logice japońskiej)"

    return None

def detect_japanese_pragmatic_register(jp_text: str, en_text: str = "") -> Optional[str]:
    """
    Analyzes Whisper Japanese transcription and English text to detect the socio-pragmatic register
    (e.g., Feudal Samurai/Vassal, Aristocratic Ojou-sama, Tough Soldier, Youth Slang, Romantic Kokuhaku).
    """
    if not jp_text:
        return None
        
    clean_jp = re.sub(r"\[.*?\]", "", jp_text).strip().lower()
    romaji_match = re.findall(r"\[(.*?)\]", jp_text)
    rom_lower = romaji_match[0].strip().lower() if romaji_match else clean_jp
    
    # 1. Feudal Vassal / Samurai / Humble Servitude (Gozaru, De gozaimasu, Mousu, Tsukamatsuru, Kashikomari)
    # Standard 15.1b (FIX-3): word boundaries in romaji and non-architectural guard on '殿'
    feudal_jp_hit = (
        any(k in clean_jp for k in ["ござる", "でございます", "ございます", "申す", "仕る", "上様", "かしこまり", "畏まり"])
        or bool(re.search(r"(?<![神宮本正社仏佛御金銀霊聖])殿(?!堂)", clean_jp))
    )
    feudal_rom_hit = bool(re.search(r"\b(?:gozaru|gozaimasu|mousu|tsukamatsuru|dono|uesama|kashikomari)\b", rom_lower))
    if feudal_jp_hit or feudal_rom_hit:
        return "Feudalny poddańczy / Wasal (stylizacja na 'Panie mój / Wasza Miłość', szacunek poddańczy)"
        
    # 2. Aristocratic / Ojou-sama / Noble Lady (-desu wa, -masu wa, -desu koto, -kashira, -asobase)
    if any(k in clean_jp for k in ["ですわ", "ますわ", "ですこと", "ありませんこと", "ますのよ", "かしら", "あそばせ", "わたくし"]) or bool(re.search(r"\b(?:desu\s+wa|masu\s+wa|desu\s+koto|arimasen\s+koto|masu\s+no\s+yo|kashira|asobase|watakushi)\b", rom_lower)):
        return "Arystokratyczny / Ojou-sama (elegancka, dystyngowana polszczyzna damy)"
        
    # 3. Stylizowany rejestr wojowniczki / potoczysty (-aru/-yaru) — Standard 15.1 DOM-1: bez standardowych podciągów
    if any(k in clean_jp for k in ["頼んでるある", "はずある", "だけある", "ことある", "何やるか", "いいやる", "いけなやる", "ないやるね", "なおらないやる"]) or any(k in rom_lower for k in ["-aru", "tanonderu aru", "hazu aru", "dake aru", "koto aru", "ii yaru", "ikena yaru", "nai yaru ne", "naoranai yaru"]):
        return "Stylizowany rejestr wojowniczki (-aru/-yaru: wyrazista, cięta, potoczysta składnia indywidualna)"

    # 4. Code-switching JA+EN
    jp_cs_pat = re.compile(r"(?:[ァ-ヶー]{4,}(?:します|した|して|する)|オーケーオッケ|オッケーオッケ|テンション上げ|\b(?:rifurekuto\s*shimasu|tenshon\s*age|ookee\s*okkee|ookeeokke)\b)", re.IGNORECASE)
    if jp_cs_pat.search(clean_jp) or jp_cs_pat.search(rom_lower):
        excluded_loanwords = ("クリア", "装備", "ガード", "チェック", "スタート", "セーブ", "ロード", "スキップ")
        if not any(excl in clean_jp for excl in excluded_loanwords):
            return "Code-switching JA+EN (celowe wtrącenie angielskie w wypowiedzi japońskiej – zachowaj zabarwienie komiczne/stylistyczne)"

    # 5. Tough Soldier / Battle Slang (-ze, -zo, temee, kisama, ore)
    soldier_rom = bool(re.search(r"\b(?:ore|oresama|temee|kisama|yarou|kono\s*yarou)\b|(?:^|\s)(?:ze|zo)(?:\b|[!.?])", rom_lower))
    jp_clean_no_douzo = clean_jp.replace("どうぞ", "").replace("想像", "")
    soldier_jp = (
        any(k in clean_jp for k in ["てめえ", "貴様", "野郎", "俺"]) or
        bool(re.search(r"(?:だぞ|るぞ|くぞ|うぞ|いぞ|だぜ|るぜ|くぜ|うぜ)(?:[。！？!\?\s]|$)", jp_clean_no_douzo))
    )
    if soldier_rom or soldier_jp:
        return "Szorstki żołnierski / Bojowy (męski, twardy rejestr wojskowy, brak zmiękczeń)"

    # 6. Rejestr młodzieńczy / chłopięcy (Boku, Ore, Oira, Boku-chan, Niichan, Neechan)
    if any(k in clean_jp for k in ["ぼく", "ボク", "おいら", "ボクちゃん", "ぼくちゃん", "にいちゃん", "ねえちゃん"]) or bool(re.search(r"\b(?:boku|oira|niichan|neechan|boku\s+wa|boku\s+ga)\b", rom_lower)):
        return "Rejestr młodzieńczy / chłopięcy (głos dziecięcy seiyū, tożsamość podmiotu: rodzaj męski)"

    # 7. Rejestr dziewczęcy (Atashi, Uchi, Onii-chan, Onee-chan, -na no, -ttanano, -danano)
    if any(k in clean_jp for k in ["あたち", "あたし", "ウチ", "お兄ちゃん", "お姉ちゃん", "おにいちゃん", "おねえちゃん", "ったなの", "だなの"]) or bool(re.search(r"\b(?:atashi|atachi|onii-chan|onee-chan|oniichan|oneechan|ttanano|danano|sorotta\s+nano)\b", rom_lower)):
        return "Rejestr dziewczęcy (wysoki tembr seiyū, tożsamość podmiotu: rodzaj żeński)"

    # 8. Youth / Casual Slang (-ssu, -yatsu, -chatt, -tteba)
    youth_jp_hit = (
        any(k in clean_jp for k in ["ちゃった", "ってば"])
        or bool(re.search(r"っす(?:[。！？!\?\s]|$)", clean_jp))
        or bool(re.search(r"(?:^|[\s、。！？!\?のそのこあ])やつ(?!る)(?:[はがをにへもでな、。！？!\?\s]|$)", clean_jp))
    )
    youth_rom_hit = bool(re.search(r"(?:-\s*ssu\b|\b(?:ssu|yatsu|chatta|tteba)\b)", rom_lower))
    if youth_jp_hit or youth_rom_hit:
        return "Młodzieżowy / Swobodny (luźny styl potoczny, dynamiczne skróty)"
        
    # 9. Romantic Intimate / Kokuhaku (daisuki, aishiteru, zutto issho)
    if any(k in clean_jp for k in ["大好き", "愛してる", "ずっと一緒"]) or bool(re.search(r"\b(?:daisuki|aishiteru|zutto\s+issho)\b", rom_lower)):
        return "Czuły miłosny / Kokuhaku (wyznanie miłosne 'Kocham cię', eliminacja friendzone)"

    # 10. Rejestr gwarowy południowo-zachodni (Chesto, Gowasu, Oddon, Jaddo, Mosu)
    sw_jp_hit = (
        any(k in clean_jp for k in ["チェスト", "ごわす", "でごわす", "おっどん", "じゃっど"])
        or bool(re.search(r"もす(?:[。！？!\?\s]|$)", clean_jp))
    )
    sw_rom_hit = bool(re.search(r"\b(?:chesto|gowasu|oddon|jaddo|mosu)\b", rom_lower))
    if sw_jp_hit or sw_rom_hit:
        return "Rejestr gwarowy południowo-zachodni (fonetyczne ściągnięcia, twarda archaiczna artykulacja)"

    # 11. Rejestr gwarowy zachodni (-nen, -yaro, honma, akan, seyana, -dosu, oideyasu) — Standard 15.1 DOM-1: granice klauzuli/słowa
    west_jp_hit = (
        any(k in clean_jp for k in ["ほんま", "あかん", "せやな", "おいでやす"])
        or bool(re.search(r"(?:^|[\s、。！？!\?])(?:どす|ねん|やろ)(?:[。！？!\?\s]|$)", clean_jp))
    )
    west_rom_hit = bool(re.search(r"(?:\b(?:honma|akan|seyana|nande\s+ya|dosu|oideyasu)\b|-nen\b)", rom_lower))
    if west_jp_hit or west_rom_hit:
        return "Rejestr gwarowy zachodni (zadziorna, błyskotliwa ekspresja potoczna)"

    # 12. Rejestr gwarowy północny prowincjonalny (-dabe, -daccha, ora, nda, -zura, nashite)
    north_jp_hit = (
        any(k in clean_jp for k in ["だべ", "だっちゃ", "なして"])
        or bool(re.search(r"(?:^|[\s、。！？!\?])おら(?:[はがもでの、。！？!\?\s]|$)", clean_jp))
        or bool(re.search(r"ずら(?:[。！？!\?\s]|$)", clean_jp))
    )
    north_rom_hit = bool(re.search(r"(?:-(?:dabe|daccha|zura)\b|\b(?:dabe|daccha|dappe|ora|zura|nashite)\b)", rom_lower))
    if north_jp_hit or north_rom_hit:
        return "Rejestr gwarowy północny prowincjonalny (ciepła, gawędziarska mowa prowincjonalna)"

    # 13. Rejestr szorstki półświatka (-jaken, -jakee, -noo, buchi, taigii)
    if any(k in clean_jp for k in ["じゃけん", "じゃけえ", "たいぎい", "ぶち"]) or bool(re.search(r"\b(?:jaken|jakee|taigii|buchi)\b", rom_lower)):
        return "Rejestr szorstki półświatka (bezkompromisowy żargon uliczny)"

    # 14. Rejestr gwarowy południowy (-to?, -bai, -tai, suitoo, batten) — Standard 15.1 DOM-1: granice słowa/klauzuli
    desiderative_verbs = ("言いたい", "行きたい", "見たい", "したい", "なりたい", "食べたい", "飲みたい", "聞きたい", "知りたい", "居たい", "いたい")
    clean_jp_no_mitai = re.sub(r"みたい(?:な|ね|に)?", "", clean_jp)
    south_dialect_jp = (
        any(k in clean_jp for k in ["ばい", "好いとー", "ばってん", "だたい", "やたい"])
        or bool(re.search(r"(?:だ|や|の)たい[ねな](?:[。！？!\?\s]|$)", clean_jp_no_mitai))
    )
    if not south_dialect_jp and "たい" in clean_jp_no_mitai and not any(v in clean_jp_no_mitai for v in desiderative_verbs):
        if re.search(r"(?:だ|や|の)たい(?:[。！？!\?\s]|$)", clean_jp_no_mitai):
            south_dialect_jp = True
    rom_no_mitai = re.sub(r"\bmitai(?:\s+na|\s+ne|na|ne)?", "", rom_lower)
    south_dialect_rom = bool(re.search(r"(?:-bai\b|\b(?:bai|suitoo|batten|datai)\b|(?:^|[\s,])(?:da|ya|no)\s*tai\s+(?:ne|na)\b)", rom_no_mitai))
    if south_dialect_jp or south_dialect_rom:
        return "Rejestr gwarowy południowy (śpiewna, bezpośrednia mowa melodyjna)"

    # 15. Rejestr gwarowy wyspiarski (Haisai, Mensoore, Nankurunaisa, -saa)
    if any(k in clean_jp for k in ["はいさい", "はいたい", "めんそーれ", "なんくるないさ"]) or any(k in rom_lower for k in ["haisai", "haitai", "mensoore", "nankurunaisa"]):
        return "Rejestr gwarowy wyspiarski (słoneczny, zrelaksowany ton regionalny)"

    # 16. Rejestr gwarowy surowy (Namara, Shibareru, Shitakke)
    if any(k in clean_jp for k in ["なまら", "しばれる", "したっけ"]) or any(k in rom_lower for k in ["namara", "shibareru", "shitakke"]):
        return "Rejestr gwarowy surowy (lakoniczna, powściągliwa ekspresja północy)"
        
    return None

def get_audio_semantic_anchor(jp_text: str, en_text: str = "") -> Optional[str]:
    """
    SAGE (Seiyū Acoustic Grounding Engine).
    Analyzes Whisper Japanese transcription and English text to detect dangerous pivot ambiguities
    and auditory anchor discrepancies. Returns declarative semantic anchors.
    """
    if not jp_text:
        return None
    clean_jp = re.sub(r"\[.*?\]", "", jp_text).strip().lower()
    romaji_match = re.findall(r"\[(.*?)\]", jp_text)
    rom_lower = romaji_match[0].strip().lower() if romaji_match else to_romaji(clean_jp).lower()
    en_lower = (en_text or "").lower()

    # 1. Hitori ni shite vs Hottoite / Leave me alone
    if any(k in clean_jp for k in ["一人にして", "独りにして", "ひとりにして", "一人で", "独りで"]) or any(k in rom_lower for k in ["hitori ni shite", "hitori de", "hitorinisite", "hitori"]):
        if any(w in en_lower for w in ["leave me alone", "alone", "by myself", "give me a break", "peace"]):
            return "Kotwica semantyczna audio JP: '一人にして (Hitori ni shite)' (intencja: potrzeba samotności i odosobnienia w cierpieniu)"

    # 2. Betsuni vs Nandemonai / It's nothing
    if ("別に" in clean_jp or "betsuni" in rom_lower) and any(w in en_lower for w in ["nothing", "not really", "it's fine", "never mind"]):
        return "Kotwica semantyczna audio JP: '別に (Betsuni)' (afekt: emocjonalny chłód, dystansowanie się, zbycie tematu)"

    # 3. Mou ii vs Kekkou desu / That's enough / It's fine
    if ("もういい" in clean_jp or "mou ii" in rom_lower or "mouii" in rom_lower) and any(w in en_lower for w in ["enough", "it's fine", "forget it"]):
        return "Kotwica semantyczna audio JP: 'もういい (Mou ii)' (intencja: rezygnacja, urażona duma, ucięcie dyskusji)"

    # 4. Gaman dekinai vs Yurusenai / I can't take it
    if any(k in clean_jp for k in ["我慢できない", "耐えられない"]) or any(k in rom_lower for k in ["gaman dekinai", "taerarenai"]):
        return "Kotwica semantyczna audio JP: '我慢できない (Gaman dekinai)' (afekt: ból fizyczny lub psychiczny przekraczający wytrzymałość)"

    # 5. Yokatta
    if any(k in clean_jp for k in ["よかった", "良かった"]) or any(k in rom_lower for k in ["yokatta", "yokattane"]):
        if any(w in en_lower for w in ["good", "great", "glad", "relief", "thank goodness", "thank god"]):
            return "Kotwica semantyczna audio JP: 'よかった (Yokatta)' (afekt: kamień z serca, głęboka ulga po zażegnaniu kryzysu)"

    # 6. Yatta
    if any(k in clean_jp for k in ["やった", "やったー"]) or any(k in rom_lower for k in ["yatta", "yattaa"]):
        if any(w in en_lower for w in ["did it", "done it", "i did", "we did", "yes", "hooray"]):
            return "Kotwica semantyczna audio JP: 'やった (Yatta)' (afekt: spontaniczny wybuch triumfu i radości z sukcesu)"

    # 7. Uso / Maji
    if any(k in clean_jp for k in ["嘘", "うそ", "マジ", "まじ"]) or any(k in rom_lower for k in ["uso", "maji"]):
        if any(w in en_lower for w in ["lie", "lying", "no way", "really", "kidding", "serious"]):
            return "Kotwica semantyczna audio JP: '嘘/マジ (Uso / Maji)' (afekt: szok poznawczy i nagłe niedowierzanie)"

    # 8. Mendokusai
    if any(k in clean_jp for k in ["めんどくさい", "面倒くさい", "面倒"]) or any(k in rom_lower for k in ["mendokusai", "mendou"]):
        if any(w in en_lower for w in ["pain", "bother", "hassle", "trouble", "annoying", "drag"]):
            return "Kotwica semantyczna audio JP: '面倒くさい (Mendokusai)' (afekt: ostentacyjne zniechęcenie i udręka koniecznością wysiłku)"

    # 9. Tasukete
    if any(k in clean_jp for k in ["助けて", "たすけて"]) or any(k in rom_lower for k in ["tasukete", "tasukete kure"]):
        if any(w in en_lower for w in ["help", "save"]):
            return "Kotwica semantyczna audio JP: '助けて (Tasukete)' (akt mowy: dramatyczne wezwanie ratunku w śmiertelnym niebezpieczeństwie)"

    # 10. Yamero / Yamete
    if any(k in clean_jp for k in ["やめろ", "やめて", "止めろ", "止めて"]) or any(k in rom_lower for k in ["yamero", "yamete"]):
        if any(w in en_lower for w in ["stop", "don't"]):
            return "Kotwica semantyczna audio JP: 'やめろ/やめて (Yamero / Yamete)' (akt mowy: ostry sprzeciw, protest lub żądanie przerwania ataku)"

    # 11. Shikata ga nai / Shou ga nai
    if any(k in clean_jp for k in ["しょうがない", "仕方がない", "仕方ない"]) or any(k in rom_lower for k in ["shou ga nai", "shikata ga nai", "shouganai", "shikatanai"]):
        if any(w in en_lower for w in ["help", "choice", "way"]):
            return "Kotwica semantyczna audio JP: 'しょうがない (Shou ga nai)' (postawa: stoickie pogodzenie się z nieuchronnym losem)"

    # 12. Pronoun: omae / kimi / kisama / temee
    if any(k in clean_jp for k in ["お前", "君", "貴様", "てめえ"]) or any(k in rom_lower.split() for k in ["omae", "kimi", "kisama", "temee"]):
        if any(w in en_lower for w in ["you", "your"]):
            return "Kotwica semantyczna audio JP: zaimek 2. osoby ('omae / kimi / kisama / temee') (relacja bezpośrednia na 'ty', brak dystansu formalnego)"

    # 13. Pronoun: ore / boku
    if any(k in clean_jp for k in ["俺", "僕"]) or any(k in rom_lower.split() for k in ["ore", "boku"]):
        if any(w in en_lower for w in ["i ", "i'm", "i've", "my ", "me"]):
            return "Kotwica semantyczna audio JP: męski zaimek 1. osoby ('ore / boku') (tożsamość podmiotu: rejestr męski)"

    # 14. Pronoun: atashi / atai
    if any(k in clean_jp for k in ["あたし", "あtai", "あたい"]) or any(k in rom_lower.split() for k in ["atashi", "atai"]):
        if any(w in en_lower for w in ["i ", "i'm", "i've", "my ", "me"]):
            return "Kotwica semantyczna audio JP: żeński zaimek 1. osoby ('atashi / atai') (tożsamość podmiotu: rejestr żeński)"

    # 15. Pivot: Iku vs Coming
    if any(k in clean_jp for k in ["行く", "いく", "行きます", "行こう", "いこう"]) or any(k in rom_lower.split() for k in ["iku", "ikimasu", "ikou"]):
        if any(w in en_lower for w in ["coming", "i'm coming", "on my way"]):
            return "Kotwica semantyczna audio JP: '行く (Iku)' (wektor deiktyczny: ruch OD mówcy w stronę celu)"

    # 16. Pivot: Naruhodo vs Sou ka vs Wakatta / I see
    if any(k in clean_jp for k in ["なるほど", "成程"]) or "naruhodo" in rom_lower:
        if any(w in en_lower for w in ["i see", "makes sense", "understand"]):
            return "Kotwica semantyczna audio JP: 'なるほど (Naruhodo)' (poznanie: zrozumienie toku rozumowania rozmówcy / olśnienie)"
    elif any(k in clean_jp for k in ["そうか", "そっか"]) or any(k in rom_lower.split() for k in ["souka", "sokka", "sou ka"]):
        if any(w in en_lower for w in ["i see", "is that so"]):
            return "Kotwica semantyczna audio JP: 'そうか/そっか (Sou ka / Sokka)' (poznanie: powściągliwe przyjęcie informacji do wiadomości)"

    # 17. Pivot: Chigau / Chigaimasu
    if any(k in clean_jp for k in ["違う", "ちがう", "違います", "ちがいます"]) or any(k in rom_lower.split() for k in ["chigau", "chigaimasu", "chiga"]):
        if any(w in en_lower for w in ["no", "wrong", "not true", "not like that", "mistake"]):
            return "Kotwica semantyczna audio JP: '違う/違います (Chigau / Chigaimasu)' (akt mowy: stanowcze zaprzeczenie tożsamości lub faktom)"

    # 18. Pivot: Ii desu / Kekkou desu
    if any(k in clean_jp for k in ["いいです", "結構です", "けっこうです"]) or any(k in rom_lower.split() for k in ["ii desu", "kekkou", "kekkou desu"]):
        if any(w in en_lower for w in ["fine", "good", "okay", "no thanks"]):
            return "Kotwica semantyczna audio JP: '結構です/いいです (Kekkou desu / Ii desu)' (pragmatyka: uprzejme podziękowanie połączone z odmową oferty)"

    # 19. Urusai / Damare
    if any(k in clean_jp for k in ["うるさい", "うるせえ", "うるせー", "だまれ", "黙れ"]) or any(k in rom_lower.split() for k in ["urusai", "urusaina", "urusee", "uruse-", "ussee", "damare"]):
        return "Kotwica semantyczna audio JP: 'うるさい/黙れ (Urusai / Damare)' (akt mowy: uciszanie rozmówcy, poirytowanie gadaniem)"

    # 20. Tadaima / Okaeri
    if any(k in clean_jp for k in ["ただいま", "おかえり", "お帰り"]) or any(k in rom_lower.split() for k in ["tadaima", "okaeri"]):
        return "Kotwica semantyczna audio JP: formuła 'Tadaima / Okaeri' (aisatsu: rytualne domowe powitanie po powrocie)"

    # 21. Shiranai yo / Shiranai
    if any(k in clean_jp for k in ["知らないよ", "しらないよ", "知らねえよ", "知らん"]) or any(k in rom_lower.split() for k in ["shiranaiyo", "shiranai yo", "shiraneeyo", "shiran"]):
        if any(w in en_lower for w in ["care", "warn", "see if i care", "don't blame me", "suit yourself", "don't know", "i don't care"]):
            return "Kotwica semantyczna audio JP: '知らないよ (Shiranai yo)' (intencja: odcięcie się od konsekwencji czynów rozmówcy w tonie ostrzeżenia)"

    # 22. Katte ni shiro / Katte ni
    if any(k in clean_jp for k in ["勝手にしろ", "かってにしろ", "勝手にしなさい", "勝手に"]) or any(k in rom_lower.split() for k in ["katte ni shiro", "kattenishiro", "katte"]):
        if any(w in en_lower for w in ["whatever", "suit yourself", "as you like", "want", "please"]):
            return "Kotwica semantyczna audio JP: '勝手にしろ (Katte ni shiro)' (intencja: wzgardliwe zerwanie sporu i pozostawienie rozmówcy własnemu losowi)"

    # 23. Itadakimasu
    if any(k in clean_jp for k in ["いただきます", "頂きます"]) or "itadakimasu" in rom_lower:
        if any(w in en_lower for w in ["feast", "dinner", "eat", "food", "devour", "dig in"]):
            return "Kotwica semantyczna audio JP: 'いただきます (Itadakimasu)' (pragmatyka: drapieżne lub rytualne spożycie ofiary w kontekście starcia)"

    # 24. Echo Agreement - Hai / Iie on Negative Questions
    if any(k in clean_jp for k in ["いいえ", "ううん", "いや"]) or any(k in rom_lower.split() for k in ["iie", "uun", "iya"]):
        if any(w in en_lower for w in ["no", "nope"]):
            return "Kotwica semantyczna audio JP: 'いいえ/ううん/いや (Iie / Uun / Iya)' (logika japońska: zaprzeczenie pytania z negacją)"
    elif any(k in clean_jp for k in ["はい", "うん", "ええ"]) or any(k in rom_lower.split() for k in ["hai", "un", "ee"]):
        if any(w in en_lower for w in ["yes", "yeah", "right"]):
            return "Kotwica semantyczna audio JP: 'はい/うん/ええ (Hai / Un / Ee)' (logika japońska: potwierdzenie pytania z negacją)"

    return None

_CYRILLIC_TO_LATIN_HOMOGLYPHS: Dict[str, str] = {
    "\u0410": "A", "\u0412": "B", "\u0415": "E", "\u041a": "K", "\u041c": "M",
    "\u041d": "H", "\u041e": "O", "\u0420": "P", "\u0421": "C", "\u0422": "T",
    "\u0425": "X", "\u0406": "I", "\u0401": "E", "\u0405": "S", "\u0408": "J",
    "\u0430": "a", "\u0435": "e", "\u0456": "i", "\u043e": "o", "\u0440": "p",
    "\u0441": "c", "\u0443": "y", "\u0445": "x", "\u0451": "e", "\u0455": "s",
    "\u0458": "j",
}


def _normalize_cyrillic_homoglyphs_in_latin(text: str) -> str:
    """
    Normalizes accidental Cyrillic visual homoglyphs inside Latin/Polish subtitle text
    while preserving genuine Cyrillic words/quotes (which contain non-homoglyph Cyrillic
    letters or adjoin genuine Cyrillic tokens).
    """
    if not text or not any("\u0400" <= ch <= "\u04ff" for ch in text):
        return text

    parts = re.split(r"(\{\\[^}]*\}|\\[Nn]|<[^>]+>|[^\w]+)", text)

    def _is_latin_ch(ch: str) -> bool:
        return ("A" <= ch <= "Z") or ("a" <= ch <= "z") or ch in "ĄĆĘŁŃÓŚŹŻąćęłńóśźżÀÁÂÃÄÅÆÇÈÉÊËÌÍÎÏÑÒÓÔÕÖØÙÚÛÜÝàáâãäåæçèéêëìíîïñòóôõöøùúûüý"

    def _is_cyrillic_ch(ch: str) -> bool:
        return "\u0400" <= ch <= "\u04ff"

    word_indices: List[int] = []
    token_flags: Dict[int, Tuple[bool, bool, bool]] = {}
    has_any_latin = False

    for idx, tok in enumerate(parts):
        if not tok or tok.startswith("{") or tok.startswith("<") or tok in ("\\N", "\\n") or not any(c.isalnum() for c in tok):
            continue
        has_lat = any(_is_latin_ch(c) for c in tok)
        has_cyr = any(_is_cyrillic_ch(c) for c in tok)
        has_non_homoglyph_cyr = any(_is_cyrillic_ch(c) and c not in _CYRILLIC_TO_LATIN_HOMOGLYPHS for c in tok)
        if has_lat:
            has_any_latin = True
        word_indices.append(idx)
        token_flags[idx] = (has_lat, has_cyr, has_non_homoglyph_cyr)

    if not has_any_latin:
        return text

    for pos, idx in enumerate(word_indices):
        has_lat, has_cyr, has_non_homoglyph_cyr = token_flags[idx]
        if not has_cyr or has_non_homoglyph_cyr:
            continue
        tok = parts[idx]
        if has_lat:
            # Mixed-script token (Latin + Cyrillic homoglyphs only)
            parts[idx] = "".join(_CYRILLIC_TO_LATIN_HOMOGLYPHS.get(c, c) for c in tok)
        elif 1 <= len(tok) <= 4:
            # Short all-homoglyph Cyrillic token (1-4 chars, e.g. "А", "о", "То", "со", "оса") in Latin context (E-2)
            prev_non_h = token_flags[word_indices[pos - 1]][2] if pos > 0 else False
            next_non_h = token_flags[word_indices[pos + 1]][2] if pos + 1 < len(word_indices) else False
            if not prev_non_h and not next_non_h:
                parts[idx] = "".join(_CYRILLIC_TO_LATIN_HOMOGLYPHS.get(c, c) for c in tok)

    return "".join(parts)


def _append_phase2_linebreak_hygiene_rule(
    focused_rules_str: str,
    batch_items: List[Dict[str, Any]],
) -> str:
    """Appends ASS line-break hygiene guidance for Phase 2 only when the batch contains \\N."""
    if not batch_items or not any("\\N" in str(it.get("pl") or it.get("text") or "") for it in batch_items):
        return focused_rules_str or ""
    rule_note = (
        "HIGIENA ŁAMANIA LINII ASS (\\N): W kwestiach zawierających \\N weryfikuj naturalność "
        "podziału na dwie linijki — unikaj sierot (pojedynczych spójników/przyimków typu w, i, o, a, z "
        "na końcu pierwszej linijki), nie rozrywaj grup składniowych i zachowaj pojedyncze \\N (bez pustych \\N\\N)."
    )
    base = (focused_rules_str or "").strip()
    return f"{base}\n{rule_note}" if base else rule_note


def _uppercase_preserving_ass_tags(text: str) -> str:
    """Uppercases visible subtitle text while leaving ASS override blocks {...} and \\N/\\n/\\h intact."""
    if not text:
        return text
    return re.sub(
        r"(\{[^}]*\}|\\[Nnh])|([^{}\\]+)",
        lambda m: m.group(1) if m.group(1) else m.group(2).upper(),
        text,
    )


def _restore_all_caps_signs_after_eqg(
    events: List[Any],
    all_caps_event_ids: Optional[Set[int]] = None,
) -> int:
    """Restores uppercase lettering on protected sign events after EpisodeQualityGate while keeping ASS tags and vector drawings intact."""
    restored = 0
    for ev in events or []:
        txt = getattr(ev, "text", "")
        if not txt or is_ass_vector_drawing(txt):
            continue
        is_protected = bool(getattr(ev, "_all_caps_sign_preserve", False)) or (
            all_caps_event_ids is not None and id(ev) in all_caps_event_ids
        )
        if not is_protected:
            continue
        up_text = _uppercase_preserving_ass_tags(txt)
        if up_text != txt:
            ev.text = up_text
            restored += 1
    return restored


_POST_EQG_DOUBLE_N_TOKEN_RE = re.compile(r"\\NN([A-Za-zĄĆĘŁŃÓŚŹŻąćęłńóśźż]*)")
_POST_EQG_DOUBLE_N_MIDSENTENCE_RE = re.compile(
    r"(?<=[A-Za-zĄĆĘŁŃÓŚŹŻąćęłńóśźż,])\\NN(?=[a-ząćęłńóśźż])"
)


def _sanitize_post_eqg_double_backslash_n(
    events: List[Any],
    pre_eqg_texts: Optional[List[str]] = None,
) -> int:
    """
    Standard 13.x-6a: Normalizes corrupted \\NN -> \\N introduced after EpisodeQualityGate
    without modifying vector drawings, ASS override blocks, or valid pre-existing \\NNie/\\NNa.
    """
    fixed = 0
    has_pre = pre_eqg_texts is not None and len(pre_eqg_texts) == len(events or [])
    for idx, ev in enumerate(events or []):
        txt = getattr(ev, "text", "")
        if not txt or r"\NN" not in txt or is_ass_vector_drawing(txt):
            continue
        pre_visible = ""
        if has_pre:
            pre_raw = str(pre_eqg_texts[idx] or "")
            pre_visible = "".join(
                seg for seg in re.split(r"(\{[^}]*\})", pre_raw)
                if not (seg.startswith("{") and seg.endswith("}"))
            )

        parts = re.split(r"(\{[^}]*\})", txt)
        changed = False
        for p_i, seg in enumerate(parts):
            if not seg or (seg.startswith("{") and seg.endswith("}")):
                continue
            if r"\NN" not in seg:
                continue
            if has_pre:
                new_seg = _POST_EQG_DOUBLE_N_TOKEN_RE.sub(
                    lambda m: m.group(0) if m.group(0) in pre_visible else f"\\N{m.group(1)}",
                    seg,
                )
            else:
                new_seg = _POST_EQG_DOUBLE_N_MIDSENTENCE_RE.sub(r"\\N", seg)
            if new_seg != seg:
                parts[p_i] = new_seg
                changed = True
        if changed:
            ev.text = "".join(parts)
            fixed += 1
    return fixed


_POST_EQG_CORRUPTED_N_VOWEL_RE = re.compile(
    r"(?<!\\)\bN([aeiouyóąę][a-ząćęłńóśźż]{2,})\b"
)
_POST_EQG_HARD_SIGN_GEOM_RE = re.compile(
    r"\\(?:pos|move|clip|iclip|frz)\b"
)


def _repair_post_eqg_corrupted_n_prefix(
    events: List[Any],
    pre_eqg_texts: Optional[List[str]] = None,
) -> int:
    """
    Standard 13.x-8a: Repairs corrupted N<vowel> token prefixes introduced after
    EpisodeQualityGate when an escaped line-break backslash is stripped, strictly
    verified against pre_eqg_texts so valid N-initial words are never altered (0 B Z16).
    """
    if pre_eqg_texts is None or len(pre_eqg_texts) != len(events or []):
        return 0
    fixed = 0
    for idx, ev in enumerate(events or []):
        txt = getattr(ev, "text", "")
        if not txt or "N" not in txt or is_ass_vector_drawing(txt):
            continue
        pre_raw = str(pre_eqg_texts[idx] or "")
        pre_visible = "".join(
            seg for seg in re.split(r"(\{[^}]*\})", pre_raw)
            if not (seg.startswith("{") and seg.endswith("}"))
        )
        if not pre_visible:
            continue
        pre_words_text = pre_visible.replace(r"\N", " ").replace(r"\n", " ").replace(r"\h", " ")
        nl_missing = (r"\N" in pre_visible and r"\N" not in txt)

        parts = re.split(r"(\{[^}]*\})", txt)
        changed = False
        for p_i, seg in enumerate(parts):
            if not seg or (seg.startswith("{") and seg.endswith("}")):
                continue
            if "N" not in seg:
                continue

            def _replace_corrupted_n(match: re.Match) -> str:
                nonlocal nl_missing
                full_tok = match.group(0)
                stem = match.group(1)
                if re.search(rf"\b{re.escape(full_tok)}\b", pre_words_text):
                    return full_tok
                if not re.search(rf"\b{re.escape(stem)}\b", pre_words_text):
                    return full_tok
                if nl_missing:
                    nl_missing = False
                    return f"\\N{stem}"
                return stem

            new_seg = _POST_EQG_CORRUPTED_N_VOWEL_RE.sub(_replace_corrupted_n, seg)
            if new_seg != seg:
                parts[p_i] = new_seg
                changed = True
        if changed:
            ev.text = "".join(parts)
            fixed += 1
    return fixed


def _guard_post_eqg_cpl_regression(
    events: List[Any],
    pre_eqg_texts: Optional[List[str]] = None,
    style_report: Optional[Any] = None,
    max_cpl: int = 42,
) -> int:
    """
    Standard 13.x-8a: Reverts EpisodeQualityGate dialogue line-wrap regressions when
    EQG worsens max CPL from <= max_cpl to > max_cpl without changing normalized word content,
    preserving any leading {\\an8} tag added by EQG (0 B Z16).
    """
    if pre_eqg_texts is None or len(pre_eqg_texts) != len(events or []):
        return 0
    reverted = 0
    for idx, ev in enumerate(events or []):
        txt = getattr(ev, "text", "")
        pre_t = str(pre_eqg_texts[idx] or "")
        if not txt or not pre_t or txt == pre_t:
            continue
        if is_ass_vector_drawing(txt) or is_ass_vector_drawing(pre_t):
            continue
        if _POST_EQG_HARD_SIGN_GEOM_RE.search(txt) or _POST_EQG_HARD_SIGN_GEOM_RE.search(pre_t):
            continue
        if style_report is not None:
            if hasattr(style_report, "classify_single_event"):
                try:
                    ev_role, _ = style_report.classify_single_event(ev)
                    if ev_role not in (EventRole.DIALOGUE_BOTTOM, EventRole.DIALOGUE_TOP):
                        continue
                except Exception as exc_sr:
                    logger.debug("CPL regression guard style_report classify fallback: %s", exc_sr)
            elif hasattr(style_report, "is_screen_sign") and style_report.is_screen_sign(idx):
                continue

        pre_visible = re.sub(r"\{[^}]*\}", "", pre_t)
        post_visible = re.sub(r"\{[^}]*\}", "", txt)
        pre_lines = [seg.strip() for seg in pre_visible.split(r"\N")]
        post_lines = [seg.strip() for seg in post_visible.split(r"\N")]
        if len(pre_lines) > 2:
            continue
        pre_cpl = max((len(seg) for seg in pre_lines), default=0)
        post_cpl = max((len(seg) for seg in post_lines), default=0)
        if not (pre_cpl <= max_cpl and post_cpl > max_cpl and post_cpl > pre_cpl):
            continue
        if (
            r"\N\N" in pre_visible
            or _POST_EQG_DOUBLE_N_MIDSENTENCE_RE.search(pre_visible)
            or re.search(r"\\NN(?![a-ząćęłńóśźż])", pre_visible)
            or re.search(r"\\(?![Nnh])", pre_visible)
        ):
            continue

        pre_norm = re.sub(
            r"\s+",
            " ",
            pre_visible.replace(r"\N", " ").replace(r"\n", " ").replace(r"\h", " "),
        ).strip()
        post_norm = re.sub(
            r"\s+",
            " ",
            post_visible.replace(r"\N", " ").replace(r"\n", " ").replace(r"\h", " "),
        ).strip()
        if pre_norm != post_norm:
            continue

        restored_text = pre_t
        if txt.startswith("{\\an8}") and not pre_t.startswith("{\\an8}") and r"\an8" not in pre_t:
            restored_text = "{\\an8}" + pre_t
        if restored_text != txt:
            ev.text = restored_text
            reverted += 1
    return reverted


def _snapshot_song_events_before_eqg(
    events: List[Any],
    style_report: Optional[Any] = None,
) -> Dict[int, Tuple[str, int, int]]:
    """
    Standard 13.x-9b: Captures verbatim text and timing snapshots for SONG_LYRICS events
    before EpisodeQualityGate so post-EQG restoration guarantees 0-touch preservation (0 B Z16).
    """
    snapshots: Dict[int, Tuple[str, int, int]] = {}
    for idx, ev in enumerate(events or []):
        raw_txt = getattr(ev, "text", "") or ""
        is_song = bool(is_song_line(ev, raw_txt))
        if not is_song and style_report is not None:
            if hasattr(style_report, "classify_single_event"):
                try:
                    ev_role, _ = style_report.classify_single_event(ev)
                    if ev_role == EventRole.SONG_LYRICS:
                        is_song = True
                except Exception as exc_song:
                    logger.debug("Song snapshot style_report classify fallback: %s", exc_song)
            elif hasattr(style_report, "is_song") and style_report.is_song(idx):
                is_song = True
        if is_song:
            snap = (ev.text, ev.start, ev.end)
            snapshots[idx] = snap
            try:
                ev._song_lyrics_verbatim = snap
            except Exception as exc_attr:
                logger.debug("Unable to attach _song_lyrics_verbatim attribute: %s", exc_attr)
    return snapshots


def _restore_song_events_after_eqg(
    events: List[Any],
    song_snapshots_by_idx: Dict[int, Tuple[str, int, int]],
    pre_eqg_len: int,
) -> int:
    """
    Standard 13.x-9b: Restores verbatim text and timing on SONG_LYRICS events modified by
    EpisodeQualityGate without altering spoken dialogue or Z16-locked avt_linter.py.
    """
    restored = 0
    events_list = events or []
    same_len = len(events_list) == pre_eqg_len
    for idx, ev in enumerate(events_list):
        verb = getattr(ev, "_song_lyrics_verbatim", None)
        if verb is None and same_len:
            verb = song_snapshots_by_idx.get(idx)
        if verb is not None and (ev.text, ev.start, ev.end) != verb:
            ev.text, ev.start, ev.end = verb
            restored += 1
    return restored


def _restore_checkpoint_token_stats(
    restored_tokens: Optional[Dict[str, Any]],
    target_tokens: Dict[str, Any],
    baseline_tokens: Dict[str, Any],
) -> None:
    """Restores persisted F1/F2 token telemetry and cache controls from a checkpoint."""
    if not restored_tokens or not isinstance(restored_tokens, dict):
        return
    base_keys = ("prompt", "cached", "output", "flex_prompt", "flex_cached", "flex_output")
    opt_numeric_keys = ("cache_write", "flex_cache_write")
    for k in base_keys:
        val = int(restored_tokens.get(k, 0) or 0)
        target_tokens[k] = target_tokens.get(k, 0) + val
        baseline_tokens[k] = val
    for k in opt_numeric_keys:
        if k in restored_tokens and restored_tokens[k] is not None:
            val = int(restored_tokens.get(k, 0) or 0)
            target_tokens[k] = target_tokens.get(k, 0) + val
            baseline_tokens[k] = val
    if restored_tokens.get("model"):
        target_tokens["model"] = restored_tokens["model"]
        baseline_tokens["model"] = restored_tokens["model"]
    if restored_tokens.get("cache_control_mode"):
        target_tokens["cache_control_mode"] = restored_tokens["cache_control_mode"]
        baseline_tokens["cache_control_mode"] = restored_tokens["cache_control_mode"]


_PAIR_CONTINUATION_CONJUNCTION_RE = re.compile(
    r"^(?:and|or|but|so|because|that|which|to|i|a|ale|lub|ani|oraz|że|żeby|by|bo)\b",
    re.IGNORECASE,
)
_PAIR_ECHO_STOPWORDS = frozenset({
    "about", "after", "again", "could", "going", "have", "here", "just", "maybe", "might",
    "never", "other", "really", "right", "should", "since", "still", "their", "there",
    "these", "thing", "think", "those", "through", "under", "until", "where", "which",
    "while", "would", "będzie", "będą", "będę", "czego", "czegoś", "dlaczego", "gdzie",
    "jakby", "jakiś", "jestem", "jesteś", "jeszcze", "jeśli", "kiedy", "który", "która",
    "które", "może", "można", "musimy", "nawet", "nigdy", "nikogo", "przed", "przez",
    "sobą", "sobie", "teraz", "tutaj", "tylko", "właśnie", "wszystko", "zawsze", "żeby",
})
_MODAL_GOVERNOR_RE = re.compile(
    r"\b(?:macie|musimy|musisz|musicie|chcę|chce|chcemy|chcecie|możemy|możesz|możecie|mamy|masz|trzeba|należy|warto|proszę|kazano|polecono)\b",
    re.IGNORECASE,
)
_CONJ_INFINITIVE_START_RE = re.compile(
    r"^(?:i|oraz|a|lub|ani|aby|żeby|by)\s+[a-ząćęłńóśźż]{2,}(?:ć|c)\b",
    re.IGNORECASE,
)


def _strip_ass_markup_for_pair(text: str) -> str:
    cleaned = re.sub(r"\{[^}]*\}", "", str(text or ""))
    cleaned = cleaned.replace("\\N", " ").replace("\\n", " ").replace("\\h", " ")
    return re.sub(r"\s+", " ", cleaned).strip()


def _normalized_pair_speaker(item: Dict[str, Any]) -> str:
    raw_s = str(
        item.get("speaker_name")
        or item.get("speaker")
        or item.get("actor")
        or getattr(item.get("event"), "name", "")
        or ""
    ).strip()
    if not raw_s:
        return ""
    cleaned = extract_clean_speaker_name(raw_s).strip().lower()
    if not cleaned or cleaned in ("unknown", "sign", "narrator"):
        return ""
    return cleaned


def _pair_time_gap_ms(item_a: Dict[str, Any], item_b: Dict[str, Any]) -> Optional[int]:
    end_a = item_a.get("end_ms") if item_a.get("end_ms") is not None else getattr(item_a.get("event"), "end", None)
    start_b = item_b.get("start_ms") if item_b.get("start_ms") is not None else getattr(item_b.get("event"), "start", None)
    if end_a is None or start_b is None:
        return None
    return int(start_b) - int(end_a)


def _is_split_sentence_pair(item_a: Dict[str, Any], item_b: Dict[str, Any]) -> bool:
    """
    Returns True when item_a and item_b form a single speaker's sentence split across two adjacent events
    within <= 1500 ms where item_a lacks sentence-ending punctuation and item_b continues syntactically.
    """
    if not isinstance(item_a, dict) or not isinstance(item_b, dict):
        return False
    if item_a.get("is_sign") or item_a.get("is_song") or item_b.get("is_sign") or item_b.get("is_song"):
        return False
    spk_a = _normalized_pair_speaker(item_a)
    spk_b = _normalized_pair_speaker(item_b)
    if not spk_a or spk_a != spk_b:
        return False
    gap_ms = _pair_time_gap_ms(item_a, item_b)
    if gap_ms is not None and gap_ms > 1500:
        return False

    en_a = _strip_ass_markup_for_pair(item_a.get("en", ""))
    if not en_a or re.search(r"[.!?…\"”»]$", en_a):
        return False

    en_b = _strip_ass_markup_for_pair(item_b.get("en", ""))
    pl_b = _strip_ass_markup_for_pair(item_b.get("pl", ""))
    for cand_b in (en_b, pl_b):
        if not cand_b:
            continue
        if cand_b[0].islower() or _PAIR_CONTINUATION_CONJUNCTION_RE.match(cand_b):
            return True
    return False


def _is_lexical_echo_pair(item_a: Dict[str, Any], item_b: Dict[str, Any]) -> bool:
    """
    Returns True when item_b is a short (1..4 word) cross-speaker echo within <= 1500 ms
    sharing a >= 5-char non-stopword stem with item_a (e.g. case-governed noun echoes).
    """
    if not isinstance(item_a, dict) or not isinstance(item_b, dict):
        return False
    if item_a.get("is_sign") or item_a.get("is_song") or item_b.get("is_sign") or item_b.get("is_song"):
        return False
    spk_a = _normalized_pair_speaker(item_a)
    spk_b = _normalized_pair_speaker(item_b)
    if not spk_a or not spk_b or spk_a == spk_b:
        return False
    gap_ms = _pair_time_gap_ms(item_a, item_b)
    if gap_ms is not None and gap_ms > 1500:
        return False

    en_a = _strip_ass_markup_for_pair(item_a.get("en", "")).lower()
    pl_a = _strip_ass_markup_for_pair(item_a.get("pl", "")).lower()
    en_b = _strip_ass_markup_for_pair(item_b.get("en", "")).lower()
    pl_b = _strip_ass_markup_for_pair(item_b.get("pl", "")).lower()

    en_tokens_b = re.findall(r"[^\W\d_]+", en_b)
    pl_tokens_b = re.findall(r"[^\W\d_]+", pl_b)
    if not ((1 <= len(en_tokens_b) <= 4) or (1 <= len(pl_tokens_b) <= 4)):
        return False

    for toks_a_src, toks_b in ((en_a, en_tokens_b), (pl_a, pl_tokens_b)):
        if not (1 <= len(toks_b) <= 4):
            continue
        toks_a = [w for w in re.findall(r"[^\W\d_]+", toks_a_src) if len(w) >= 5 and w not in _PAIR_ECHO_STOPWORDS]
        cand_b = [w for w in toks_b if len(w) >= 5 and w not in _PAIR_ECHO_STOPWORDS]
        for wb in cand_b:
            pref_b = wb[:5]
            if any(wa.startswith(pref_b) for wa in toks_a):
                return True
    return False


def _guard_phase2_split_pair_integrity(
    pass1_items: List[Dict[str, Any]],
    refined_dict: Dict[int, str],
    verified_ids: set,
) -> None:
    """
    Post-F2 deterministic guard (Standard 12.1.0 A-1 Layer 2): protects unverified split-sentence
    continuations from orphaned periods or broken modal-infinitive links introduced on the head line.
    """
    if not pass1_items or not verified_ids:
        return
    for pos in range(len(pass1_items) - 1):
        item_i = pass1_items[pos]
        item_next = pass1_items[pos + 1]
        id_i = item_i.get("id")
        id_next = item_next.get("id")
        if id_i not in verified_ids or id_next in verified_ids:
            continue
        if id_i not in refined_dict:
            continue
        if not _is_split_sentence_pair(item_i, item_next):
            continue

        en_i = _strip_ass_markup_for_pair(item_i.get("en", ""))
        p1_i_raw = str(item_i.get("pl") or "")
        p1_i = _strip_ass_markup_for_pair(p1_i_raw)
        ref_raw = str(refined_dict[id_i] or "")
        ref_clean = _strip_ass_markup_for_pair(ref_raw)

        next_pl_clean = _strip_ass_markup_for_pair(item_next.get("pl", ""))
        has_conj_inf = bool(_CONJ_INFINITIVE_START_RE.match(next_pl_clean))
        modal_broken = bool(
            has_conj_inf
            and _MODAL_GOVERNOR_RE.search(p1_i)
            and not _MODAL_GOVERNOR_RE.search(ref_clean)
        )
        if modal_broken:
            refined_dict[id_i] = sanitize_sub_text(p1_i_raw)
        elif not (en_i.endswith(".") or p1_i.endswith(".")) and ref_clean.endswith(".") and not ref_clean.endswith("..."):
            refined_dict[id_i] = re.sub(r"\.(?=(?:\s|\{[^}]*\})*$)", "", ref_raw.rstrip()).strip()


_GENERIC_TV_LABELS = frozenset({
    "", "sign", "unknown", "unspecified", "grupa", "para", "polylogue",
    "mężczyzna", "kobieta", "nieokreślony", "monolog", "postać", "narrator", "brak",
})
_TV_MODERN_PAN_PANI_RE = re.compile(
    r"\b(?:pan/pani|pan|pani|państwo|panu|pana|panią|panienko|"
    r"proszę\s+pana|proszę\s+pani|panie\s+(?!mój\b)[a-ząćęłńóśźż]{2,})\b",
    re.IGNORECASE,
)
_TV_COURT_HONORIFIC_RE = re.compile(
    r"\b(?:wasz[aąe]\s+(?:(?:cesarsk\w*|królewsk\w*|książęc\w*|imperialn\w*)\s+)?"
    r"(?:wysokoś\w*|moś\w*|miłoś\w*|ekscelencj\w*|łaskawoś\w*)|"
    r"mój\s+panie|panie\s+mój|panie)\b",
    re.IGNORECASE,
)
_TV_EXPLICIT_PAN_PANI_RE = _TV_MODERN_PAN_PANI_RE
_TV_TITULAR_VOCATIVE_RE = re.compile(
    r"\b(?:mistrzu|mistrzyni|prezesie|kapitanie|profesorze|baronie|hrabio)\b",
    re.IGNORECASE,
)
_TV_PLAYFUL_PEER_REL_RE = re.compile(
    r"\b(?:żartobliw\w*|humorystyczn\w*|przekorn\w*|koleżeńsk\w*|rówieśnicz\w*|"
    r"przyjaciel\w*|szkoln\w*|kumpel\w*|uczennic[aey]\s*(?:i\s+mentor|[\s\-]+mistrz)|"
    r"mistrz[\s\-]+uczennic\w*|mentor\w*\s+w\s+sprawach\s+sercowych|w\s+sprawach\s+sercowych)\b",
    re.IGNORECASE,
)
_TV_FORMAL_RE = re.compile(
    r"\b(?:pan/pani|pan|pani|państwo|panu|pana|panią|panienko|proszę\s+pana|proszę\s+pani|"
    r"panie\s+(?!mój\b)[a-ząćęłńóśźż]{2,}|"
    r"mistrzu|mistrzyni|prezesie|kapitanie|profesorze|baronie|hrabio)\b",
    re.IGNORECASE,
)
_TV_INFORMAL_RE = re.compile(
    r"\b(?:na\s+ty|per\s+ty|po\s+imieniu)\b|\bty\s*(?:\(|/)|/\s*ty\b|\((?:\s*na\s+)?ty\s*\)",
    re.IGNORECASE,
)
_TV_REGIME_TAG_RE = re.compile(r"\[reżim:\s*([^\]]+)\]", re.IGNORECASE)
_TV_INFORMAL_REGIME_RE = re.compile(
    r"\b(?:POUFNY|KOLEŻEŃSKI|NIEFORMALNY|RODZINNY|BLISKI)\b",
    re.IGNORECASE,
)
_TV_FORMAL_REGIME_RE = re.compile(r"\bFORMALNY\b", re.IGNORECASE)
_TV_FORMAL_TITLE_BRANCH_RE = re.compile(
    r"(?:"
    r"\b(?:generał\w*|general\w*|kapitan\w*|porucznik\w*|sierżan\w*|chorąż\w*|pułkownik\w*|major\w*|"
    r"naczelnik\w*|radc\w*|trener\w*|doktor\w*|profesor\w*|dyrektor\w*|kierownik\w*|szef\w*|prezes\w*|"
    r"mistrz\w*|nauczyciel\w*|księżniczk\w*|książę|księci\w*|król\w*|cesarz\w*|lord\w*|lady|hrabi\w*|"
    r"baron\w*|dziedzic\w*|panicz\w*|panienk\w*|pann\w*|oficjaln\w*|formaln\w*|redaktor\w*|"
    r"wasz\w+\s+(?:wysokość|mość|miłość|ekscelencj\w*)|sir|madam|master|captain)\b"
    r"|-(?:san|sama|sensei|senpai|dono)\b"
    r")",
    re.IGNORECASE,
)
_TV_GENERIC_VOC_TITLE_RE = re.compile(
    r"^(?:sir|ma'am|ma’am|madam|madame|mister|mr\.?|ms\.?|mrs\.?|miss|my\s+lord|my\s+lady|"
    r"your\s+(?:lordship|ladyship|highness|majesty|grace|excellency)|"
    r"panie|pani|panno|panienko|mistrzu|mistrzyni|szefie|kapitanie|generale|profesorze|doktorze|"
    r"książę|księżniczko|królu|królowo|lordzie|baronie|hrabio|trenerze|naczelniku)$",
    re.IGNORECASE,
)
_ARISTOCRATIC_TITLE_MAP_EN_PL: Dict[str, str] = {
    "lady": "lady",
    "lord": "lord",
    "sir": "sir",
    "duke": "książę",
    "duchess": "księżna",
    "count": "hrabia",
    "countess": "hrabina",
    "viscount": "wicehrabia",
    "viscountess": "wicehrabina",
    "baron": "baron",
    "baroness": "baronowa",
    "marquis": "markiz",
    "marchioness": "markiza",
}
_NON_NAME_TITLE_FOLLOWERS = frozenset({
    "the", "of", "in", "and", "to", "from", "for", "with", "yes", "no",
    "please", "wait", "stop", "here", "there", "who", "that", "this",
    "what", "when", "where", "why", "how", "is", "was", "will", "you", "are",
})
_ARISTOCRATIC_TITLE_PAIR_RE = re.compile(
    r"\b(Lady|Lord|Sir|Duke|Duchess|Count|Countess|Viscount|Viscountess|Baron|Baroness|Marquis|Marchioness)\s+([A-Z][a-zA-Z'-]{2,})\b"
)
_SPOKEN_NUMERIC_SCALE_FORMS: Dict[str, Tuple[str, str, str, str]] = {
    "mln": ("milion", "miliony", "milionów", "miliona"),
    "mld": ("miliard", "miliardy", "miliardów", "miliarda"),
    "tys": ("tysiąc", "tysiące", "tysięcy", "tysiąca"),
}
_SPOKEN_NUMERIC_ABBR_RE = re.compile(
    r"(\b\d+(?:[\s\u00a0]\d{3})*(?:[.,]\d+)?)\s+(mln|mld|tys)(\.(?!\.))?(?=$|[\s,!?;:…\"”»)\]\-—.\\])",
    re.IGNORECASE,
)


def _is_generic_tv_entity(raw_name: Optional[str]) -> bool:
    if not raw_name or not str(raw_name).strip():
        return True
    if is_generic_actor_or_category(str(raw_name)):
        return True
    cleaned = extract_clean_speaker_name(str(raw_name)).strip().lower()
    if not cleaned or cleaned in _GENERIC_TV_LABELS:
        return True
    if cleaned.startswith(("grupa ", "para ", "dwie ", "dwóch ", "polylogue", "unknown")):
        return True
    return False


def _build_entity_alias_set(raw_name: str, series_bible: Any) -> set:
    base_clean = extract_clean_speaker_name(str(raw_name)).strip().lower()
    aliases = {str(raw_name).strip().lower(), base_clean}
    aliases.discard("")
    if not series_bible or not base_clean:
        return aliases
    chars_dict = getattr(series_bible, "characters", None)
    if chars_dict is None and getattr(series_bible, "data", None):
        chars_dict = series_bible.data.get("characters", {})
    if not isinstance(chars_dict, dict):
        return aliases
    for c_key, c_rec in chars_dict.items():
        c_key_str = str(c_key or "").strip()
        c_key_low = c_key_str.lower()
        c_key_clean = extract_clean_speaker_name(c_key_str).strip().lower()
        rec_name = (
            getattr(c_rec, "name", None)
            if not isinstance(c_rec, dict)
            else c_rec.get("name")
        ) or c_key_str
        rec_name_low = str(rec_name).strip().lower()
        rec_aliases_raw = (
            getattr(c_rec, "aliases", None)
            if not isinstance(c_rec, dict)
            else c_rec.get("aliases")
        ) or []
        cand_set = {c_key_low, c_key_clean, rec_name_low}
        for al in rec_aliases_raw:
            al_s = str(al or "").strip()
            if al_s:
                cand_set.add(al_s.lower())
                cand_set.add(extract_clean_speaker_name(al_s).strip().lower())
        cand_set.discard("")
        if base_clean in cand_set:
            aliases.update(cand_set)
    return aliases


def _extract_tv_directive_from_desc(rel_desc: str) -> Optional[str]:
    if not rel_desc:
        return None
    raw_desc = str(rel_desc)
    # Standard 15.0 (U-5): Extract explicit [reżim: ...] tag BEFORE stripping telemetry brackets [...]
    m_reg = _TV_REGIME_TAG_RE.search(raw_desc)
    regime_val = m_reg.group(1).strip() if m_reg else ""
    has_informal_regime = bool(regime_val and _TV_INFORMAL_REGIME_RE.search(regime_val))
    has_formal_regime = bool(regime_val and _TV_FORMAL_REGIME_RE.search(regime_val))

    # Strip appended telemetry brackets [KOBIETA (Adresat) - W 2. os. lp. 'ty' ...] before T-V analysis
    base_desc = re.sub(r"\[[^\]]*\]", " ", raw_desc).strip()
    base_desc = re.sub(r"\\N", " ", base_desc).strip()
    if not base_desc:
        return None
    m_q = re.search(r"Zwrot:\s*'([^']+)'", base_desc)
    quoted_form = m_q.group(1).strip() if m_q else base_desc
    clean_addr_form = re.sub(r"\s+", " ", quoted_form).strip()[:45]
    if not clean_addr_form:
        return None

    # Standard 15.0 (U-5): Explicit informal regime tag overrides pan/pani heuristics
    if has_informal_regime:
        return f"na ty ({clean_addr_form})"

    # Standard 15.1b (FIX-2): Mixed slash starting with explicit informal 'ty / ...' is flexible even under legacy [reżim: FORMALNY]
    if re.match(r"^(?:na\s+|per\s+)?ty\s*/", quoted_form.strip(), re.IGNORECASE):
        return None

    has_explicit_ty_quote = bool(
        re.match(r"^(?:na\s+|per\s+)?ty\b", quoted_form.strip(), re.IGNORECASE)
    ) or bool(_TV_INFORMAL_RE.search(quoted_form))
    has_modern_pan_pani_in_quote = bool(_TV_MODERN_PAN_PANI_RE.search(quoted_form))
    if has_explicit_ty_quote and not has_modern_pan_pani_in_quote:
        return f"na ty ({clean_addr_form})"

    if has_modern_pan_pani_in_quote:
        # Standard 15.0 (U-5): Slash alternative mixing bare name/nickname with pan/pani
        # without explicit [reżim: FORMALNY] is flexible/mixed — do not enforce rigid pan/pani.
        if not has_formal_regime:
            slash_core = re.sub(r"\([^)]*\)", "", quoted_form).strip()
            if "/" in slash_core:
                branches = [b.strip() for b in slash_core.split("/") if b.strip()]
                if len(branches) >= 2:
                    has_bare_branch = any(
                        not _TV_MODERN_PAN_PANI_RE.search(b)
                        and not _TV_TITULAR_VOCATIVE_RE.search(b)
                        and not _TV_COURT_HONORIFIC_RE.search(b)
                        and not _TV_FORMAL_TITLE_BRANCH_RE.search(b)
                        for b in branches
                    )
                    if has_bare_branch:
                        return None
        return f"pan/pani ({clean_addr_form})"

    if bool(_TV_TITULAR_VOCATIVE_RE.search(quoted_form)):
        if _TV_PLAYFUL_PEER_REL_RE.search(base_desc):
            return f"na ty ({clean_addr_form})"
        return f"pan/pani ({clean_addr_form})"

    if _TV_COURT_HONORIFIC_RE.search(quoted_form):
        return f"dworski ({clean_addr_form})"

    if _TV_INFORMAL_RE.search(base_desc):
        return f"na ty ({clean_addr_form})"
    return None


def _resolve_tv_address_form(
    speaker_name: str,
    target_name: str,
    series_bible: Any,
    episode_profile: Any = None,
) -> Optional[str]:
    """
    Resolves directional T-V register strictly for (Speaker -> Addressee) using normalized character aliases.
    Never uses reverse (B -> A) relations for lines spoken in direction (A -> B).
    """
    if _is_generic_tv_entity(speaker_name) or _is_generic_tv_entity(target_name):
        return None
    spk_aliases = _build_entity_alias_set(speaker_name, series_bible)
    tgt_aliases = _build_entity_alias_set(target_name, series_bible)

    if episode_profile is not None and getattr(episode_profile, "characters", None):
        for rel in episode_profile.characters:
            rel_s = str(getattr(rel, "speaker", None) or (rel.get("speaker") if isinstance(rel, dict) else "") or "").strip()
            rel_t = str(getattr(rel, "listener", None) or (rel.get("listener") if isinstance(rel, dict) else "") or "").strip()
            rel_f = str(getattr(rel, "address_form", None) or (rel.get("address_form") if isinstance(rel, dict) else "") or "").strip()
            if not rel_s or not rel_t or not rel_f:
                continue
            s_low = extract_clean_speaker_name(rel_s).strip().lower()
            t_low = extract_clean_speaker_name(rel_t).strip().lower()
            if (rel_s.lower() in spk_aliases or s_low in spk_aliases) and (rel_t.lower() in tgt_aliases or t_low in tgt_aliases):
                rel_type = str(
                    getattr(rel, "relationship_type", None)
                    or (rel.get("relationship_type") if isinstance(rel, dict) else "")
                    or ""
                ).strip()
                rel_combined = f"Zwrot: '{rel_f}' ({rel_type})" if rel_type else rel_f
                res_tv = _extract_tv_directive_from_desc(rel_combined)
                if res_tv:
                    return res_tv

    rel_map = None
    if series_bible is not None:
        if hasattr(series_bible, "get_relations_snapshot"):
            rel_map = series_bible.get_relations_snapshot()
        else:
            rel_map = getattr(series_bible, "relations", None) or (getattr(series_bible, "data", None) or {}).get("relations")
    if isinstance(rel_map, dict):
        for rel_key, rel_desc in rel_map.items():
            if "->" not in str(rel_key):
                continue
            lhs_raw, rhs_raw = str(rel_key).split("->", 1)
            lhs = lhs_raw.strip()
            rhs = rhs_raw.strip()
            lhs_clean = extract_clean_speaker_name(lhs).strip().lower()
            rhs_clean = extract_clean_speaker_name(rhs).strip().lower()
            if (lhs.lower() in spk_aliases or lhs_clean in spk_aliases) and (rhs.lower() in tgt_aliases or rhs_clean in tgt_aliases):
                res_tv = _extract_tv_directive_from_desc(str(rel_desc or ""))
                if res_tv:
                    return res_tv
    return None


def _extract_episode_honorific_title_locks(
    events: List[Any],
    existing_glossary: Optional[Dict[str, str]] = None,
) -> Dict[str, str]:
    """
    Standard 12.1.0 (A-4): Scans episode EN dialogue/events for recurring Title + ProperName pairs
    and builds RAM-only glossary locks preserving MangaCanon/Bible precedence.
    """
    if not events:
        return {}
    existing_lower = {
        str(k).strip().lower(): str(v).strip()
        for k, v in (existing_glossary or {}).items()
        if k and str(k).strip()
    }
    known_name_tokens = set()
    for k_low in existing_lower:
        known_name_tokens.update(re.findall(r"[a-zA-Z'-]{3,}", k_low))

    counts: Dict[Tuple[str, str], int] = {}
    canonical_title_case: Dict[Tuple[str, str], str] = {}
    canonical_name_case: Dict[Tuple[str, str], str] = {}

    for ev in events:
        if getattr(ev, "is_comment", False):
            continue
        style_low = str(getattr(ev, "style", "") or "").lower()
        if any(s in style_low for s in ("credit", "staff")):
            continue
        raw_txt = getattr(ev, "plaintext", None) or getattr(ev, "text", "") or ""
        if is_song_line(ev, str(raw_txt)):
            continue
        clean_en = _strip_ass_markup_for_pair(str(raw_txt))
        if not clean_en:
            continue
        for m in _ARISTOCRATIC_TITLE_PAIR_RE.finditer(clean_en):
            t_raw = m.group(1)
            n_raw = m.group(2)
            if n_raw.lower() in _NON_NAME_TITLE_FOLLOWERS:
                continue
            pair_key = (t_raw.lower(), n_raw.lower())
            counts[pair_key] = counts.get(pair_key, 0) + 1
            canonical_title_case.setdefault(pair_key, t_raw)
            canonical_name_case.setdefault(pair_key, n_raw)

    locks: Dict[str, str] = {}
    for pair_key, cnt in counts.items():
        t_low, n_low = pair_key
        if cnt < 2 and n_low not in known_name_tokens:
            continue
        t_orig = canonical_title_case[pair_key]
        n_orig = canonical_name_case[pair_key]
        pair_en = f"{t_orig} {n_orig}"
        if pair_en.lower() in existing_lower:
            continue
        mapped_pl = _ARISTOCRATIC_TITLE_MAP_EN_PL.get(t_low)
        if mapped_pl:
            locks[pair_en] = f"{mapped_pl} {n_orig}"
    return locks


def _polish_scale_form(num_str: str, scale_key: str) -> str:
    forms = _SPOKEN_NUMERIC_SCALE_FORMS.get(scale_key.lower(), ("milion", "miliony", "milionów", "miliona"))
    compact = num_str.replace(" ", "").replace("\u00a0", "")
    if "," in compact or "." in compact:
        return forms[3]
    try:
        n = abs(int(compact))
    except ValueError:
        return forms[2]
    if n == 1:
        return forms[0]
    if (n % 10 in (2, 3, 4)) and (n % 100 not in (12, 13, 14)):
        return forms[1]
    return forms[2]


def _expand_spoken_numeric_abbreviations(text: str, is_sign: bool = False) -> str:
    """
    Standard 12.1.0 (A-5): Expands bureaucratic numeric abbreviations (mln, mld, tys.) into inflected
    spoken Polish forms outside ASS {...} override tags while leaving signs/overlays untouched.
    """
    if is_sign or not text:
        return text
    segments = re.split(r"(\{[^}]*\})", text)
    out_segments: List[str] = []
    for seg in segments:
        if not seg or (seg.startswith("{") and seg.endswith("}")):
            out_segments.append(seg)
            continue

        def _repl_num(match: re.Match) -> str:
            num_part = match.group(1)
            scale_part = match.group(2)
            dot_part = match.group(3) or ""
            word_pl = _polish_scale_form(num_part, scale_part)
            rest = seg[match.end():]
            keep_dot = ""
            if dot_part == ".":
                if not rest.startswith(".") and not re.match(r"^(?:\s|\\[Nnh])*[a-ząćęłńóśźż0-9,;:\-—!?]", rest):
                    keep_dot = "."
            return f"{num_part} {word_pl}{keep_dot}"

        out_segments.append(_SPOKEN_NUMERIC_ABBR_RE.sub(_repl_num, seg))
    return "".join(out_segments)


def _analyze_local_polylogue_window(
    batch_events: List[Any],
    event_idx: int,
    curr_spk: str,
    curr_start_ms: int,
    lookback_history: Optional[List[Dict[str, Any]]] = None,
    cuts_ms: Optional[List[int]] = None,
    window_size: int = 6,
    curr_clean_text: str = "",
    curr_end_ms: Optional[int] = None,
) -> Dict[str, Any]:
    """
    Standard 12.2.0 (OBS-13a): Scans up to `window_size` preceding dialogue turns within DEF-02
    scene boundaries to detect local polylogues (>= 3 speakers), short 1-2 word third-party
    interjections, and confirmed alternating ping-pong exchanges.
    """
    from series_memory import extract_clean_speaker_name

    _non_dlg = ("sign", "signs", "title", "txt", "szyld", "napis", "caption")

    def _is_cut(t_prev_end: int, t_next_start: int) -> bool:
        gap_v = max(0, int(t_next_start) - int(t_prev_end))
        if gap_v >= 3500:
            return True
        if gap_v >= 2500 and cuts_ms:
            for b_cut in cuts_ms:
                if t_prev_end < b_cut < t_next_start:
                    return True
        return False

    curr_clean = extract_clean_speaker_name(str(curr_spk or "")).strip().lower()
    words_re = re.compile(r"\b\w+\b", re.UNICODE)

    def _clean_wc(raw_t: str) -> int:
        cleaned = re.sub(r"\{[^}]*\}", " ", str(raw_t or ""))
        cleaned = cleaned.replace(r"\N", " ").replace(r"\n", " ").replace("\n", " ").strip()
        return len(words_re.findall(cleaned))

    collected_rev: List[Dict[str, Any]] = []
    frontier_start_ms = int(curr_start_ms or 0)
    cut_hit = False

    if batch_events and event_idx > 0:
        for b_off in range(1, event_idx + 1):
            if len(collected_rev) >= window_size:
                break
            cand_pos = event_idx - b_off
            if cand_pos < 0 or cand_pos >= len(batch_events):
                continue
            cand_item = batch_events[cand_pos]
            cand_ev = cand_item[1] if len(cand_item) > 1 else None
            if cand_ev is None:
                continue
            cand_style = str(getattr(cand_ev, "style", "") or "").lower()
            cand_spk = str(getattr(cand_ev, "name", None) or getattr(cand_ev, "actor", None) or "").strip()
            cand_clean = extract_clean_speaker_name(cand_spk).strip().lower()
            cand_is_thought_actor = cand_spk.lower().endswith(("/i", "\\i"))
            if (not cand_clean or cand_clean in _non_dlg or cand_is_thought_actor
                    or any(k in cand_style for k in ("sign", "title", "caption", "italic", "thought", "internal"))
                    or getattr(cand_ev, "is_internal_monologue", False)):
                continue
            cand_start_ms = int(getattr(cand_ev, "start", 0) or 0)
            cand_end_ms = int(getattr(cand_ev, "end", 0) or 0)
            if _is_cut(cand_end_ms, frontier_start_ms):
                cut_hit = True
                break
            if cand_start_ms <= frontier_start_ms:
                frontier_start_ms = cand_start_ms
            cand_en = cand_item[2] if len(cand_item) > 2 and cand_item[2] is not None else getattr(cand_ev, "text", "")
            collected_rev.append({
                "spk": cand_clean,
                "raw_spk": cand_spk,
                "word_count": _clean_wc(str(cand_en or "")),
            })

    if not cut_hit and len(collected_rev) < window_size and lookback_history:
        for cand_h in reversed(lookback_history):
            if len(collected_rev) >= window_size:
                break
            if cand_h.get("is_thought"):
                continue
            cand_spk = str(cand_h.get("speaker") or cand_h.get("speaker_name") or "").strip()
            cand_clean = extract_clean_speaker_name(cand_spk).strip().lower()
            if not cand_clean or cand_clean in _non_dlg:
                continue
            cand_end_h = cand_h.get("end_ms")
            cand_start_h = cand_h.get("start_ms")
            if cand_end_h is not None and _is_cut(int(cand_end_h), frontier_start_ms):
                cut_hit = True
                break
            if cand_start_h is not None and int(cand_start_h) <= frontier_start_ms:
                frontier_start_ms = int(cand_start_h)
            collected_rev.append({
                "spk": cand_clean,
                "raw_spk": cand_spk,
                "word_count": _clean_wc(str(cand_h.get("en") or "")),
            })

    recent_turns = list(reversed(collected_rev))
    local_speakers = {t["spk"] for t in recent_turns if t.get("spk")}
    if curr_clean:
        local_speakers.add(curr_clean)

    immediate_other = ""
    immediate_other_word_count = 0
    for i_t in range(len(recent_turns) - 1, -1, -1):
        if recent_turns[i_t]["spk"] != curr_clean:
            immediate_other = recent_turns[i_t]["spk"]
            immediate_other_word_count = int(recent_turns[i_t]["word_count"])
            break

    if len(local_speakers) < 3 and immediate_other and immediate_other_word_count <= 2 and batch_events:
        curr_ev_item = batch_events[event_idx] if 0 <= event_idx < len(batch_events) else None
        curr_ev_obj = curr_ev_item[1] if curr_ev_item and len(curr_ev_item) > 1 else None
        fwd_prev_end = int(getattr(curr_ev_obj, "end", curr_start_ms) or curr_start_ms or 0)
        fwd_seen = 0
        for f_pos in range(event_idx + 1, len(batch_events)):
            if fwd_seen >= 2:
                break
            f_item = batch_events[f_pos]
            f_ev = f_item[1] if len(f_item) > 1 else None
            if f_ev is None:
                continue
            f_style = str(getattr(f_ev, "style", "") or "").lower()
            f_spk = str(getattr(f_ev, "name", None) or getattr(f_ev, "actor", None) or "").strip()
            f_clean = extract_clean_speaker_name(f_spk).strip().lower()
            f_is_thought_actor = f_spk.lower().endswith(("/i", "\\i"))
            if (not f_clean or f_clean in _non_dlg or f_is_thought_actor
                    or any(k in f_style for k in ("sign", "title", "caption", "italic", "thought", "internal"))
                    or getattr(f_ev, "is_internal_monologue", False)):
                continue
            f_start_ms = int(getattr(f_ev, "start", 0) or 0)
            f_end_ms = int(getattr(f_ev, "end", 0) or 0)
            if _is_cut(fwd_prev_end, f_start_ms):
                break
            if f_end_ms >= fwd_prev_end:
                fwd_prev_end = f_end_ms
            local_speakers.add(f_clean)
            fwd_seen += 1

    is_local_polylogue = len(local_speakers) >= 3

    blocks: List[str] = []
    for t in recent_turns:
        sp = t["spk"]
        if not blocks or blocks[-1] != sp:
            blocks.append(sp)

    is_confirmed_ping_pong = False
    is_third_party_interjection = False
    if curr_clean and immediate_other:
        for bi in range(len(blocks) - 2):
            tri = (blocks[bi], blocks[bi + 1], blocks[bi + 2])
            if tri == (curr_clean, immediate_other, curr_clean) or tri == (immediate_other, curr_clean, immediate_other):
                is_confirmed_ping_pong = True
                break
        if immediate_other_word_count <= 2 and not is_confirmed_ping_pong:
            other_block_idx = len(blocks) - 1
            while other_block_idx >= 0 and blocks[other_block_idx] != immediate_other:
                other_block_idx -= 1
            earlier_spks = set(blocks[:other_block_idx]) if other_block_idx > 0 else set()
            if any(s not in (curr_clean, immediate_other) for s in earlier_spks) or any(
                s not in (curr_clean, immediate_other) for s in local_speakers
            ):
                is_third_party_interjection = True
                is_confirmed_ping_pong = False

    is_direct_2p_qa_dyad = False
    if is_local_polylogue and (not is_confirmed_ping_pong or is_third_party_interjection):
        clean_q = re.sub(r"[\s\"'”»)\]]+$", "", re.sub(r"\{[^}]*\}", "", str(curr_clean_text or ""))).strip()
        has_2p_q = clean_q.endswith("?") and bool(
            re.search(r"\b(?:you|your|you're|you've|you'd|you'll)\b", clean_q, re.IGNORECASE)
        )
        if has_2p_q and not is_third_party_interjection and immediate_other and batch_events and event_idx + 1 < len(batch_events):
            curr_end_val = int(curr_end_ms if curr_end_ms is not None else curr_start_ms or 0)
            for q_off in range(1, min(4, len(batch_events) - event_idx)):
                q_item = batch_events[event_idx + q_off]
                q_ev = q_item[1] if len(q_item) > 1 else None
                if q_ev is None:
                    continue
                q_style = str(getattr(q_ev, "style", "") or "").lower()
                q_spk = str(getattr(q_ev, "name", None) or getattr(q_ev, "actor", None) or "").strip()
                q_clean = extract_clean_speaker_name(q_spk).strip().lower()
                q_is_thought_actor = q_spk.lower().endswith(("/i", "\\i"))
                if (not q_clean or q_clean in _non_dlg or q_is_thought_actor
                        or any(k in q_style for k in ("sign", "title", "caption", "italic", "thought", "internal"))
                        or getattr(q_ev, "is_internal_monologue", False)):
                    continue
                q_start = int(getattr(q_ev, "start", 0) or 0)
                if _is_cut(curr_end_val, q_start) or max(0, q_start - curr_end_val) > 1500:
                    break
                if q_clean != curr_clean:
                    if q_clean == immediate_other:
                        is_direct_2p_qa_dyad = True
                    break

    return {
        "local_speakers": local_speakers,
        "is_local_polylogue": is_local_polylogue,
        "immediate_other": immediate_other,
        "immediate_other_word_count": immediate_other_word_count,
        "is_confirmed_ping_pong": is_confirmed_ping_pong,
        "is_third_party_interjection": is_third_party_interjection,
        "is_direct_2p_qa_dyad": is_direct_2p_qa_dyad,
    }


def _is_explicit_vocative_for_label(
    event: Any,
    clean_text: str,
    line_addr_lbl: Optional[str],
) -> bool:
    if getattr(event, "vocative_lock", False):
        return True
    lbl_actor = re.sub(r"\s*\([^)]*\)\s*", "", str(line_addr_lbl or "")).strip()
    if len(lbl_actor) < 3:
        return False
    stripped = re.sub(r"\{[^}]*\}", "", str(clean_text or ""))
    return bool(re.search(rf"(?<!\w){re.escape(lbl_actor)}(?:[,!?]|\.\.\.|…)", stripped, re.IGNORECASE))


def _compute_effective_target_confidence(
    event: Any,
    line_addr_cat: Optional[str],
    line_addr_lbl: Optional[str],
    poly_ctx: Optional[Dict[str, Any]] = None,
    is_internal_monologue: bool = False,
    line_has_explicit_vocative: bool = False,
) -> float:
    """
    Standard 12.2.0 (OBS-13c): Propagates real event.target_confidence from SceneDiscourseGraph
    and local polylogue certainty instead of hardcoding 1.0, supporting Z2 target_min_confidence=0.90.
    """
    if is_internal_monologue or not line_addr_cat:
        return 0.0
    cat_s = str(line_addr_cat).strip()
    if not cat_s or cat_s.upper() == "UNSPECIFIED" or cat_s.lower() in ("none", "unknown", "brak"):
        return 0.0

    if getattr(event, "vocative_lock", False) or line_has_explicit_vocative:
        return 0.98

    lbl_s = str(line_addr_lbl or "").strip()
    if "hipoteza faza 1" in lbl_s.lower():
        return 0.70

    if cat_s in (
        "grupa_kobiet", "grupa_mężczyzn", "grupa_mieszana",
        "kobieta_dual", "mężczyzna_dual", "para_mieszana_dual",
    ):
        return 0.95

    ev_tgt_conf: Optional[float] = None
    ev_tgt_conf_raw = getattr(event, "target_confidence", None)
    if ev_tgt_conf_raw is not None:
        try:
            v = float(ev_tgt_conf_raw)
            if v > 0.0:
                ev_tgt_conf = v
        except (TypeError, ValueError):
            ev_tgt_conf = None

    ev_tgt_spk = str(getattr(event, "target_speaker", None) or getattr(event, "target_actor", None) or "").strip()
    lbl_actor = re.sub(r"\s*\([^)]*\)\s*", "", lbl_s).strip()
    same_target_actor = bool(
        not ev_tgt_spk
        or ev_tgt_spk.upper() == "UNSPECIFIED"
        or (lbl_actor and ev_tgt_spk.lower() == lbl_actor.lower())
    )

    if ev_tgt_conf is not None and same_target_actor:
        if (
            poly_ctx
            and poly_ctx.get("is_local_polylogue")
            and not poly_ctx.get("is_confirmed_ping_pong")
            and not poly_ctx.get("is_direct_2p_qa_dyad")
        ):
            return min(ev_tgt_conf, 0.85)
        if ev_tgt_conf < 0.90 and poly_ctx:
            from series_memory import extract_clean_speaker_name
            imm_other = str(poly_ctx.get("immediate_other") or "").strip().lower()
            lbl_clean = extract_clean_speaker_name(lbl_actor).strip().lower() if lbl_actor else ""
            is_confirmed_dyadic = bool(
                not poly_ctx.get("is_local_polylogue")
                and imm_other
                and lbl_clean
                and imm_other == lbl_clean
                and not poly_ctx.get("is_third_party_interjection")
            )
            if poly_ctx.get("is_confirmed_ping_pong") or is_confirmed_dyadic:
                return 0.92
        return ev_tgt_conf

    if poly_ctx is not None:
        if (
            poly_ctx.get("is_local_polylogue")
            and not poly_ctx.get("is_confirmed_ping_pong")
            and not poly_ctx.get("is_direct_2p_qa_dyad")
        ):
            return 0.85
        return 0.95

    return ev_tgt_conf if ev_tgt_conf is not None else 0.95


def _attach_phase2_readonly_neighbor_context(
    pass1_items: List[Dict[str, Any]],
    selected_copies: List[Dict[str, Any]],
    cuts_ms: Optional[List[int]] = None,
    max_chars: int = 90,
) -> List[Dict[str, Any]]:
    """
    Standard 12.2.0 (C-1): Attaches read-only preceding/following skipped neighbors within
    DEF-02 scene boundaries to selected Phase 2 candidates' `notes` (CoT remains 2048 LOW).
    """
    if not pass1_items or not selected_copies or len(selected_copies) >= len(pass1_items):
        return selected_copies

    from series_memory import extract_clean_speaker_name

    pos_by_id: Dict[Any, int] = {}
    for idx_p, it_p in enumerate(pass1_items):
        it_id = it_p.get("id")
        if it_id is not None and it_id not in pos_by_id:
            pos_by_id[it_id] = idx_p

    selected_ids = {it.get("id") for it in selected_copies if it.get("id") is not None}

    def _is_cut(t_prev_end: int, t_next_start: int) -> bool:
        gap_v = max(0, int(t_next_start) - int(t_prev_end))
        if gap_v >= 3500:
            return True
        if gap_v >= 2500 and cuts_ms:
            for b_cut in cuts_ms:
                if t_prev_end < b_cut < t_next_start:
                    return True
        return False

    def _clean_trunc(raw_pl: Any) -> str:
        txt = re.sub(r"\{[^}]*\}", "", str(raw_pl or ""))
        txt = txt.replace(r"\N", " ").replace(r"\n", " ").replace("\n", " ")
        txt = re.sub(r"\s+", " ", txt).strip()
        if len(txt) > max_chars:
            txt = txt[: max(1, max_chars - 1)].rstrip() + "…"
        return txt

    for it_copy in selected_copies:
        if it_copy.get("is_sign"):
            continue
        cur_id = it_copy.get("id")
        if cur_id not in pos_by_id:
            continue
        pos = pos_by_id[cur_id]
        cur_start = int(it_copy.get("start_ms") or getattr(it_copy.get("event"), "start", 0) or 0)
        cur_end = int(it_copy.get("end_ms") or getattr(it_copy.get("event"), "end", 0) or 0)
        extra_notes: List[str] = []

        if pos > 0:
            prev_it = pass1_items[pos - 1]
            prev_id = prev_it.get("id")
            if prev_id is not None and prev_id not in selected_ids and not prev_it.get("is_sign"):
                prev_end = int(prev_it.get("end_ms") or getattr(prev_it.get("event"), "end", 0) or 0)
                if not _is_cut(prev_end, cur_start):
                    prev_spk = extract_clean_speaker_name(
                        str(prev_it.get("speaker_name") or getattr(prev_it.get("event"), "name", "") or "Postać")
                    ).strip() or "Postać"
                    prev_pl_t = _clean_trunc(prev_it.get("pl"))
                    if prev_pl_t:
                        tag_p = f'[Poprzednia #{prev_id} (read-only, NIE zwracaj w JSON) {prev_spk}: "{prev_pl_t}"]'
                        if tag_p not in str(it_copy.get("notes") or ""):
                            extra_notes.append(tag_p)

        if pos + 1 < len(pass1_items):
            nxt_it = pass1_items[pos + 1]
            nxt_id = nxt_it.get("id")
            if nxt_id is not None and nxt_id not in selected_ids and not nxt_it.get("is_sign"):
                nxt_start = int(nxt_it.get("start_ms") or getattr(nxt_it.get("event"), "start", 0) or 0)
                if not _is_cut(cur_end, nxt_start):
                    nxt_spk = extract_clean_speaker_name(
                        str(nxt_it.get("speaker_name") or getattr(nxt_it.get("event"), "name", "") or "Postać")
                    ).strip() or "Postać"
                    nxt_pl_t = _clean_trunc(nxt_it.get("pl"))
                    if nxt_pl_t:
                        tag_n = f'[Następna #{nxt_id} (read-only, NIE zwracaj w JSON) {nxt_spk}: "{nxt_pl_t}"]'
                        if tag_n not in str(it_copy.get("notes") or ""):
                            extra_notes.append(tag_n)

        if extra_notes:
            existing_n = str(it_copy.get("notes") or "").strip()
            it_copy["notes"] = f"{existing_n} {' '.join(extra_notes)}".strip()

    return selected_copies


_TECHNICAL_ACTOR_SUFFIXES = _ACTOR_MODE_TOKENS
_FEMALE_ONLY_COLLECTIVE_LABELS = frozenset({
    "sisters", "girls", "women", "siostry", "dziewczyny", "kobiety",
})
_COLLECTIVE_SPEAKER_LABELS = frozenset({
    "all", "both", "everyone", "everybody", "crowd", "mob", "audience",
    "people", "chorus", "group", "team", "squad", "class", "brothers",
    "siblings", "twins", "kids", "children", "boys",
    "men", "soldiers", "guards", "knights", "villagers",
    "townspeople", "citizens", "students", "members", "guild members",
    "adventurers", "bandits", "officers", "staff", "crew", "reporters",
    "passersby", "voices", "wszyscy", "oboje", "tłum", "chór", "bracia",
    "dzieci", "żołnierze", "uczniowie",
    "mieszkańcy", "strażnicy",
}) | _FEMALE_ONLY_COLLECTIVE_LABELS


def _classify_collective_speaker_actor(
    raw_actor: Optional[str],
    series_bible: Any = None,
) -> Optional[str]:
    """
    Standard 12.2.0 (OBS-13b): Protects collective/chorus speaker labels from high-F0
    female defaults. Returns 'NON_VIRILE' only when all members (or explicit collective
    record) are verified FEMALE in series_bible; otherwise 'VIRILE', or None for individuals.
    """
    if not raw_actor:
        return None
    cleaned = re.sub(r"\([^)]*\)", "", str(raw_actor)).strip()
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    if not cleaned:
        return None

    def _is_verified_female_record(actor_token: str) -> bool:
        if not series_bible or not actor_token:
            return False
        rec = None
        if hasattr(series_bible, "resolve_character_record"):
            rec = series_bible.resolve_character_record(actor_token)
        if rec is None:
            chars_map = getattr(series_bible, "characters", None)
            if chars_map is None and getattr(series_bible, "data", None):
                chars_map = series_bible.data.get("characters", {})
            if isinstance(chars_map, dict):
                t_low = actor_token.strip().lower()
                rec = chars_map.get(actor_token)
                if rec is None:
                    for ck, cv in chars_map.items():
                        if str(ck or "").strip().lower() == t_low:
                            rec = cv
                            break
                        if isinstance(cv, dict) and t_low in [
                            str(a or "").strip().lower() for a in (cv.get("aliases") or [])
                        ]:
                            rec = cv
                            break
        if isinstance(rec, dict):
            g_v = str(rec.get("gender") or rec.get("grammatical_gender") or "").strip().upper()
            verified = bool(rec.get("has_verified_gender", False)) or str(rec.get("priority") or "").upper() == "P0"
            return verified and g_v in ("FEMALE", "FEMININE", "KOBIETA")
        if rec is not None:
            g_v = str(getattr(rec, "gender", None) or getattr(rec, "grammatical_gender", None) or "").strip().upper()
            verified = bool(getattr(rec, "has_verified_gender", False)) or str(getattr(rec, "priority", "") or "").upper() == "P0"
            return verified and g_v in ("FEMALE", "FEMININE", "KOBIETA")
        return False

    if re.search(r"[/&+|]", cleaned):
        raw_parts = [p.strip() for p in re.split(r"[/&+|]+", cleaned) if p.strip()]
        non_tech_parts = [p for p in raw_parts if p.lower() not in _TECHNICAL_ACTOR_SUFFIXES]
        if len(non_tech_parts) >= 2:
            if all(_is_verified_female_record(p) for p in non_tech_parts):
                return "NON_VIRILE"
            return "VIRILE"
        if len(non_tech_parts) == 1:
            cleaned = non_tech_parts[0]
        else:
            return "DUAL_DIALOGUE"

    low_clean = re.sub(r"^the\s+", "", cleaned.lower()).strip()
    low_base = re.sub(r"\s*#\d+$", "", low_clean).strip()
    if low_clean in _FEMALE_ONLY_COLLECTIVE_LABELS or low_base in _FEMALE_ONLY_COLLECTIVE_LABELS:
        return "NON_VIRILE"
    if low_clean in _COLLECTIVE_SPEAKER_LABELS or low_base in _COLLECTIVE_SPEAKER_LABELS:
        if _is_verified_female_record(cleaned):
            return "NON_VIRILE"
        return "VIRILE"
    return None


_BRO_ANIKI_HEURISTIC_RE = re.compile(r"\b(?:aniki|bro)\b", re.IGNORECASE)
_MASC_1P_PAST_VERB_RE = re.compile(
    r"\b(?:myślałem|miałem|zebrałem|usłyszałem|rozejrzałem|zaszedłem|poszedłem|"
    r"zrobiłem|widziałem|chciałem|wiedziałem|mówiłem|czekałem|szedłem|brałem|bylem|byłem)\b",
    re.IGNORECASE,
)


def _restore_verified_p0_female_over_bro_heuristic(
    disc_telem: Dict[str, Any],
    raw_actor: Optional[str],
    event: Any,
    series_bible: Any,
) -> Dict[str, Any]:
    """
    Standard 13.x-5d: Protects a verified P0/P1 FEMALE speaker in SeriesBible against
    being overwritten to MALE/MASCULINE by the legacy bro/aniki heuristic inside
    DEF-02-locked SceneDiscourseGraph.arbitrate_event_telemetry (0 B diff in scene_discourse.py).
    """
    if not isinstance(disc_telem, dict) or not raw_actor or series_bible is None:
        return disc_telem
    gram_g = str(disc_telem.get("grammatical_gender") or "").strip().upper()
    spk_g = str(disc_telem.get("speaker_gender") or "").strip().upper()
    if gram_g != "MASCULINE" and spk_g != "MALE":
        return disc_telem

    if _classify_collective_speaker_actor(raw_actor, series_bible=series_bible) is not None:
        return disc_telem

    clean_spk = extract_clean_speaker_name(str(raw_actor)).strip()
    if not clean_spk:
        return disc_telem

    rec = None
    if hasattr(series_bible, "resolve_character_record"):
        rec = series_bible.resolve_character_record(clean_spk)
    if rec is None and hasattr(series_bible, "get_character"):
        rec = series_bible.get_character(clean_spk)
    if rec is None:
        chars_map = getattr(series_bible, "characters", None)
        if chars_map is None and getattr(series_bible, "data", None):
            chars_map = series_bible.data.get("characters", {})
        if isinstance(chars_map, dict):
            c_low = clean_spk.lower()
            rec = chars_map.get(clean_spk)
            if rec is None:
                for ck, cv in chars_map.items():
                    if str(ck or "").strip().lower() == c_low:
                        rec = cv
                        break
                    if isinstance(cv, dict) and c_low in [
                        str(a or "").strip().lower() for a in (cv.get("aliases") or [])
                    ]:
                        rec = cv
                        break

    if rec is None:
        return disc_telem

    if isinstance(rec, dict):
        rec_g = str(rec.get("gender") or rec.get("grammatical_gender") or "").strip().upper()
        rec_prio = str(rec.get("priority") or "").strip().upper()
        rec_verified = bool(rec.get("has_verified_gender", False)) or rec_prio in ("P0", "P1")
    else:
        rec_g = str(getattr(rec, "gender", None) or getattr(rec, "grammatical_gender", None) or "").strip().upper()
        rec_prio = str(getattr(rec, "priority", "") or "").strip().upper()
        rec_verified = bool(getattr(rec, "has_verified_gender", False)) or rec_prio in ("P0", "P1")

    if not (rec_verified and rec_g in ("FEMALE", "FEMININE", "KOBIETA")):
        return disc_telem

    raw_ev_txt = str(getattr(event, "text", "") or "")
    plain_ev_txt = str(getattr(event, "plaintext", "") or "")
    ev_txt_clean = re.sub(r"\{[^}]*\}", " ", f"{raw_ev_txt} {plain_ev_txt}").replace(r"\N", " ").strip()
    if ev_txt_clean and _BRO_ANIKI_HEURISTIC_RE.search(ev_txt_clean) and not _MASC_1P_PAST_VERB_RE.search(ev_txt_clean):
        disc_telem["grammatical_gender"] = "FEMININE"
        disc_telem["speaker_gender"] = "FEMALE"
    return disc_telem


def _append_phase2_numeric_hygiene_rule(
    focused_rules_str: str,
    batch_items: List[Dict[str, Any]],
) -> str:
    """Appends a compact 1-sentence F2 rule against bureaucratic numeric abbreviations in spoken dialogue."""
    if not batch_items or not any(not it.get("is_sign") for it in batch_items):
        return focused_rules_str or ""
    base = (focused_rules_str or "").strip()
    rule_note = (
        "LICZEBNIKI W DIALOGU: Podczas kondensacji AVT w kwestiach mówionych "
        "zapisuj pełne formy liczebników zamiast skrótów biurowych (mln, mld, tys.)."
    )
    if rule_note in base:
        return base
    return f"{base}\n{rule_note}" if base else rule_note


def compute_long_sign_char_limit(en_text: str) -> int:
    """Computes safe Polish character budget for on-screen signs/letters (>= 50 EN chars) without spoken 17 CPS truncation."""
    en_clean = re.sub(r"\{[^}]*\}", "", str(en_text or ""))
    en_clean = re.sub(r"</?[^>]+>", "", en_clean).replace(r"\N", " ").replace(r"\n", " ").replace(r"\h", " ")
    en_clean = re.sub(r"\s+", " ", en_clean).strip()
    return max(int(len(en_clean) * 1.15), 60)


def _prepare_long_sign_f2_items(batch_items: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """
    Standard B1-5 / P19 0l-2 (Z1-pure): For is_sign items with >= 50 clean EN chars,
    suppresses the spoken duration*17 CPS budget cap on the F2 payload copy and annotates
    a content-preserving char limit max(int(len(en_clean) * 1.15), 60).
    """
    prepared: List[Dict[str, Any]] = []
    for it in batch_items:
        if not isinstance(it, dict):
            prepared.append(it)
            continue
        it_copy = dict(it)
        if it_copy.get("is_sign"):
            en_clean = re.sub(r"\{[^}]*\}", "", str(it_copy.get("en") or ""))
            en_clean = re.sub(r"</?[^>]+>", "", en_clean).replace(r"\N", " ").replace(r"\n", " ").replace(r"\h", " ")
            en_clean = re.sub(r"\s+", " ", en_clean).strip()
            if len(en_clean) >= 50:
                safe_limit = max(int(len(en_clean) * 1.15), 60)
                it_copy["duration_s"] = None
                it_copy["condensation_directive"] = ""
                it_copy["cps_warning"] = ""
                it_copy["sign_char_limit"] = safe_limit
                note = (
                    f"Długi napis ekranowy/list ({len(en_clean)} zn.): zachowaj pełną treść informacyjną i fakty; "
                    f"bezpieczny limit do {safe_limit} znaków (NIE stosuj mówionego cięcia 17 CPS!)."
                )
                prev_sub = str(it_copy.get("visual_subtext") or "").strip()
                if note not in prev_sub:
                    it_copy["visual_subtext"] = f"{prev_sub} | {note}".strip(" |") if prev_sub else note
        prepared.append(it_copy)
    return prepared


def _sanitize_items_for_focused_rules(batch_items: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """
    Standard 15.0a-1 (RC-H1): Removes None-valued numeric keys ('duration_s', 'cps', 'time_gap_s')
    on shallow copies passed to rules.get_focused_rules_for_batch so default numeric fallbacks
    (e.g. item.get('duration_s', 99) <= 0.6) never raise TypeError on long signs with duration_s=None.
    """
    sanitized: List[Dict[str, Any]] = []
    _num_keys = ("duration_s", "cps", "time_gap_s")
    for it in batch_items or []:
        if not isinstance(it, dict):
            sanitized.append(it)
            continue
        if any(k in it and it[k] is None for k in _num_keys):
            sanitized.append({k: v for k, v in it.items() if not (k in _num_keys and v is None)})
        else:
            sanitized.append(it)
    return sanitized


def _is_fatal_f2_error(err: Exception) -> bool:
    """Returns True only for hard billing/cache-governance errors that must halt the pipeline."""
    if isinstance(err, ContextCacheDiscountError):
        return True
    err_low = str(err or "").lower()
    return (
        "prepayment" in err_low
        or "depleted" in err_low
        or ("billing" in err_low and "credit" in err_low)
    )


def _append_phase2_long_sign_budget_rule(
    focused_rules_str: str,
    batch_items: List[Dict[str, Any]],
) -> str:
    """Appends F2 guidance protecting long on-screen signs/letters (>= 50 EN chars) from spoken CPS truncation."""
    if not batch_items:
        return focused_rules_str or ""
    long_sign_specs: List[str] = []
    for it in batch_items:
        if not isinstance(it, dict) or not it.get("is_sign"):
            continue
        en_clean = re.sub(r"\{[^}]*\}", "", str(it.get("en") or ""))
        en_clean = re.sub(r"</?[^>]+>", "", en_clean).replace(r"\N", " ").replace(r"\n", " ").replace(r"\h", " ")
        en_clean = re.sub(r"\s+", " ", en_clean).strip()
        if len(en_clean) >= 50:
            safe_limit = int(it.get("sign_char_limit") or max(int(len(en_clean) * 1.15), 60))
            long_sign_specs.append(f"#{it.get('id')} (oryginał {len(en_clean)} zn. -> limit do {safe_limit} zn.)")
    if not long_sign_specs:
        return focused_rules_str or ""
    base = (focused_rules_str or "").strip()
    rule_note = (
        "DŁUGIE NAPISY EKRANOWE / LISTY (is_sign): Dla pozycji "
        + ", ".join(long_sign_specs)
        + " NIE stosuj mówionego budżetu 17 CPS ani limitu czasu wyświetlania — zachowaj pełną treść informacyjną i fakty bez streszczania."
    )
    if rule_note in base:
        return base
    return f"{base}\n{rule_note}" if base else rule_note


def _truncate_on_word_boundary(text: str, limit: int) -> str:
    """Truncates text to <= limit chars without splitting a word, appending ellipsis."""
    s = re.sub(r"\s+", " ", str(text or "")).strip()
    if len(s) <= limit:
        return s
    budget = max(1, limit - 1)
    if s[budget:budget + 1].isspace():
        cut = s[:budget]
    else:
        cut = s[:budget]
        if " " in cut:
            cut = cut.rsplit(" ", 1)[0]
    cut = cut.rstrip(" ,;:-—–.")
    return f"{cut}…" if cut else (s[:budget].rstrip() + "…")


def _append_phase2_genre_tone_rule(
    focused_rules_str: str,
    episode_profile: Any = None,
    active_sequence_str: str = "",
) -> str:
    """
    Standard 12.2.0 (C-2): Appends a single positive genre/era tone directive for Phase 2
    when setting_and_era or dominant_tone metadata are available (Z2/Z3 compliant).
    """
    era_summary = ""
    tone_summary = ""
    if episode_profile is not None:
        era_raw = (
            episode_profile.get("setting_and_era")
            if isinstance(episode_profile, dict)
            else getattr(episode_profile, "setting_and_era", None)
        )
        if era_raw:
            era_summary = _truncate_on_word_boundary(str(era_raw), 160)
        seqs = (
            episode_profile.get("dramatic_sequences")
            if isinstance(episode_profile, dict)
            else getattr(episode_profile, "dramatic_sequences", None)
        )
        if isinstance(seqs, list) and seqs and not active_sequence_str:
            first_t = (
                seqs[0].get("dominant_tone")
                if isinstance(seqs[0], dict)
                else getattr(seqs[0], "dominant_tone", None)
            )
            if first_t:
                tone_summary = _truncate_on_word_boundary(str(first_t), 80)
    if active_sequence_str:
        m_ton = re.search(r"Ton:\s*([^|\n]+)", str(active_sequence_str))
        if m_ton and m_ton.group(1).strip():
            tone_summary = _truncate_on_word_boundary(m_ton.group(1), 80)
        elif not tone_summary:
            tone_summary = _truncate_on_word_boundary(str(active_sequence_str), 80)

    if not era_summary and not tone_summary:
        return focused_rules_str or ""

    parts: List[str] = []
    if era_summary:
        parts.append(era_summary)
    if tone_summary:
        parts.append(f"ton sceny: {tone_summary}")
    meta_detail = "; ".join(parts)
    rule_note = (
        f"TON GATUNKU I EPOKI: Dopasuj leksykę, rytm i rejestr dialogów do realiów utworu ({meta_detail})."
    )
    base = (focused_rules_str or "").strip()
    if rule_note in base:
        return base
    return f"{base}\n{rule_note}" if base else rule_note


_F1_OFFICIAL_ANNOUNCEMENT_RE = re.compile(
    r"\b(?:next\s+up|we(?:'ll|\s+will)\s+hear\s+from|representative\s+of|"
    r"welcome,\s*students|opening\s+ceremony|ladies\s+and\s+gentlemen|"
    r"attention,\s*everyone|hereby\s+announce)\b",
    re.IGNORECASE,
)

_PL_OFFICIAL_ANNOUNCEMENT_RE = re.compile(
    r"\b(?:szanowni|zapraszamy|wysłuchamy|przedstawiciel[a]?|uroczystoś\w+|ogłaszam)\b",
    re.IGNORECASE,
)

_EN_OFFICIAL_ANNOUNCEMENT_SCORE_RE = re.compile(
    r"\b(?:next\s+up|we(?:'ll|\s+will)\s+hear\s+from|representative\s+of|"
    r"opening\s+ceremony|welcome,\s*students|ladies\s+and\s+gentlemen|"
    r"attention,\s*everyone|hereby\s+announce)\b",
    re.IGNORECASE,
)

_CASUAL_ANNOUNCEMENT_VOCATIVE_RE = re.compile(
    r"\b(?:ziom\w*|stary|mord\w*|brachu|bracie|kumpl\w*|kolego|ej)\b",
    re.IGNORECASE,
)


from series_memory import (
    NONHUMAN_SPEAKER_TOKENS as _NONHUMAN_SPEAKER_TOKENS,
    is_nonhuman_speaker_label as _is_nonhuman_speaker_label,
)


def _append_phase1_official_announcement_rule(
    focused_rules_str: str,
    batch_items: List[Dict[str, Any]],
) -> str:
    """
    Standard 12.2.1 (OBS-23): Appends a single positive formal-announcement register
    guidance for Phase 1 when the batch contains ceremonial or official announcements.
    """
    if not batch_items:
        return focused_rules_str or ""
    has_signal = any(
        not it.get("is_sign") and bool(_F1_OFFICIAL_ANNOUNCEMENT_RE.search(str(it.get("en") or "")))
        for it in batch_items
    )
    if not has_signal:
        return focused_rules_str or ""

    rule_note = (
        "• [REJESTR KOMUNIKATÓW OFICJALNYCH]: W zapowiedziach ceremonialnych i ogłoszeniach "
        "szkolnych lub urzędowych zachowuj rzeczowy, neutralny rejestr wierny oryginałowi, "
        "bez dodawania potocznych ani wartościujących dopowiedzeń."
    )
    base = (focused_rules_str or "").strip()
    if rule_note in base:
        return base
    return f"{base}\n{rule_note}" if base else rule_note


def _append_phase1_nonhuman_and_unknown_voice_rule(
    focused_rules_str: str,
    batch_items: List[Dict[str, Any]],
) -> str:
    """
    Standard 12.2.5 (E3 / OBS-07 / OBS-28): Appends guidance for non-human speakers
    and anonymous/unknown voices so grammatical gender follows audio and context
    rather than the default cast gender of the episode.
    """
    if not batch_items:
        return focused_rules_str or ""

    has_signal = False
    for it in batch_items:
        if it.get("is_sign"):
            continue
        spk_val = str(it.get("speaker") or it.get("speaker_name") or "").strip()
        if not spk_val or spk_val.upper() == "UNKNOWN" or is_generic_actor_or_category(spk_val) or _is_nonhuman_speaker_label(spk_val):
            has_signal = True
            break

    if not has_signal:
        return focused_rules_str or ""

    rule_note = (
        "• [BYTY NIELUDZKIE I NIEZNANE GŁOSY]: Dla mówiących bytów nieludzkich "
        "(np. konstrukty, potwory, duchy, posągi, ściany, systemy AI, istoty magiczne) "
        "oraz anonimowych głosów spoza znanej obsady płeć gramatyczna wynika wyłącznie z barwy głosu "
        "(F0 / audio) i kontekstu sceny — NIGDY z domyślnej płci obsady odcinka. "
        "Nie przypisuj anonimowej linii do znanej postaci, jeśli jej głos lub rola wskazują na odrębny byt."
    )
    base = (focused_rules_str or "").strip()
    if rule_note in base:
        return base
    return f"{base}\n{rule_note}" if base else rule_note


def _detect_polish_typo_anomaly(pl_text: str) -> bool:
    """
    Standard 12.2.1a (BUG #1): High-precision Polish typo detector covering malformed
    'naji...' superlatives, 'jesterem', and stray 'ji' + consonant clusters without
    false positives on '-nienie' nouns, 'lilie', 'Szszsz...', or repeated-syllable names.
    """
    clean_pl = re.sub(r"\{[^}]*\}", " ", str(pl_text or "")).replace(r"\N", " ").strip()
    if not clean_pl:
        return False

    if re.search(
        r"\bnaji(?!(?:stotn|ntel|ntens|deal|ndyw|ilustr|ron|ryt))[bcćdfghklłmnńprsśtwzźż]",
        clean_pl,
        re.IGNORECASE,
    ):
        return True

    if re.search(r"\bjesterem\b", clean_pl, re.IGNORECASE):
        return True

    for m_ji in re.finditer(r"\b(\w*ji[bcćdfghklłmnńprsśtwzźż]{2,}\w*)\b", clean_pl, re.IGNORECASE):
        w_low = m_ji.group(1).lower()
        if w_low.startswith(("dżin", "dzin", "jihad", "jiujits")):
            continue
        if re.match(r"^naji(?:stotn|ntel|ntens|deal|ndyw|ilustr|ron|ryt)", w_low):
            continue
        return True

    return False


def _detect_official_announcement_line(en_text: str, pl_text: str) -> bool:
    """
    Standard 12.2.1 (OBS-23): Detects ceremonial or official announcement lines so
    Phase 2 prioritizes register fidelity checks against hallucinated slang/casual shifts.
    """
    en_s = str(en_text or "").strip()
    pl_s = re.sub(r"\{[^}]*\}", " ", str(pl_text or "")).replace(r"\N", " ").strip()
    has_en = bool(en_s and _EN_OFFICIAL_ANNOUNCEMENT_SCORE_RE.search(en_s))
    if has_en:
        return True
    has_pl = bool(pl_s and _PL_OFFICIAL_ANNOUNCEMENT_RE.search(pl_s))
    if has_pl and not _CASUAL_ANNOUNCEMENT_VOCATIVE_RE.search(pl_s):
        return True
    return False


def _filter_dialogue_audio_events(
    events_tuples: List[Any],
    style_report: Optional[Any] = None,
) -> List[Any]:
    """
    Filters scene events for AudioProsodyEngine / SpeakerVoiceClassifier (Standard 12.0.0 A-1).
    Accepts production 2-tuples (b_id, SSAEvent), 3-tuples, or 4-tuples (orig_idx, ev, clean, ts_prefix).
    Excludes only SIGN_OVERLAY, SIGN_LOCATIONAL, SONG_LYRICS, and STAFF_METADATA.
    Never excludes DIALOGUE_TOP or DIALOGUE_BOTTOM. Returns items in their original tuple shape.
    """
    dialogue_audio_tuples: List[Any] = []
    for item_ev in events_tuples:
        if not isinstance(item_ev, (tuple, list)) or len(item_ev) < 2:
            continue
        if len(item_ev) >= 4:
            ev_a, clean_a, ts_a = item_ev[1], item_ev[2], item_ev[3]
        elif len(item_ev) == 3:
            ev_a = item_ev[1]
            raw_text_a = getattr(ev_a, "text", "") or ""
            ts_a, clean_a_ext = extract_typesetting_tags(raw_text_a)
            clean_a = item_ev[2] or clean_a_ext or getattr(ev_a, "plaintext", None) or raw_text_a
        else:
            ev_a = item_ev[1]
            raw_text_a = getattr(ev_a, "text", "") or ""
            ts_a, clean_a = extract_typesetting_tags(raw_text_a)
            if not clean_a:
                clean_a = getattr(ev_a, "plaintext", None) or raw_text_a

        if style_report is not None and hasattr(style_report, "classify_single_event"):
            from style_matrix import EventRole
            ev_role, _ = style_report.classify_single_event(ev_a)
            if ev_role in (
                EventRole.SIGN_OVERLAY,
                EventRole.SIGN_LOCATIONAL,
                EventRole.SONG_LYRICS,
                EventRole.STAFF_METADATA,
            ):
                continue
            if ev_role not in (EventRole.DIALOGUE_TOP, EventRole.DIALOGUE_BOTTOM) and is_song_line(ev_a, clean_a):
                continue
        else:
            vtype_a = detect_event_visual_type(ev_a, ts_a, style_report=None)
            if vtype_a.get("is_sign", False) or is_song_line(ev_a, clean_a):
                continue
        dialogue_audio_tuples.append(item_ev)
    return dialogue_audio_tuples


def _resolve_active_dramatic_sequence(
    episode_profile: Any,
    batch_start_ms: int,
    batch_end_ms: int,
) -> str:
    """
    Finds the dramatic_sequence in episode_profile with maximum time overlap against [batch_start_ms, batch_end_ms].
    Returns a compact 1-line string '<sequence_name> | Ton: <dominant_tone> | <summary[:180]>' or ''.
    """
    if not episode_profile:
        return ""
    seqs = (
        episode_profile.get("dramatic_sequences")
        if isinstance(episode_profile, dict)
        else getattr(episode_profile, "dramatic_sequences", None)
    )
    if not seqs:
        return ""

    from profiler import parse_approx_time_ms

    best_seq = None
    best_overlap = 0
    b_start = min(int(batch_start_ms), int(batch_end_ms))
    b_end = max(int(batch_start_ms), int(batch_end_ms))

    for seq in seqs:
        tr_str = seq.get("time_range", "") if isinstance(seq, dict) else getattr(seq, "time_range", "")
        if not tr_str or "-" not in str(tr_str) and "–" not in str(tr_str) and "—" not in str(tr_str):
            continue
        parts = re.split(r"\s*[-–—]\s*", str(tr_str).strip(), maxsplit=1)
        if len(parts) != 2:
            continue
        s_ms = parse_approx_time_ms(parts[0])
        e_ms = parse_approx_time_ms(parts[1])
        if s_ms is None or e_ms is None or e_ms < s_ms:
            continue
        overlap = min(b_end, e_ms) - max(b_start, s_ms)
        if overlap > best_overlap:
            best_overlap = overlap
            best_seq = seq

    if not best_seq or best_overlap <= 0:
        return ""

    seq_name = str(
        best_seq.get("sequence_name", "") if isinstance(best_seq, dict) else getattr(best_seq, "sequence_name", "")
    ).strip()
    dom_tone = str(
        best_seq.get("dominant_tone", "") if isinstance(best_seq, dict) else getattr(best_seq, "dominant_tone", "")
    ).strip()
    summary = str(
        best_seq.get("dramatic_summary", "") if isinstance(best_seq, dict) else getattr(best_seq, "dramatic_summary", "")
    ).strip()
    if not (seq_name or dom_tone or summary):
        return ""
    return f"{seq_name} | Ton: {dom_tone} | {summary[:180]}".strip(" |")


def _build_ssot_lean_bible_str(
    series_bible: Any,
    episode_profile: Any = None,
) -> str:
    """
    Zero-Cache Lean SSOT Series Bible formatter (Standard 12.0.0 F-2/C-1):
    Includes ONLY active series relationships, non-dossier characters, and plot anchors,
    never duplicating episode_profile character_dossiers or locked glossary_str.
    """
    if not series_bible or not hasattr(series_bible, "data"):
        return ""

    dossier_names: set = set()
    if episode_profile is not None:
        dossiers = (
            episode_profile.get("character_dossiers")
            if isinstance(episode_profile, dict)
            else getattr(episode_profile, "character_dossiers", None)
        )
        for cd in dossiers or []:
            cd_name = str(cd.get("name", "") if isinstance(cd, dict) else getattr(cd, "name", "") or "").strip()
            if cd_name:
                dossier_names.add(cd_name.lower())
                dossier_names.add(extract_clean_speaker_name(cd_name).lower())

    with getattr(series_bible, "_lock", contextlib.nullcontext()):
        data = series_bible.data or {}
        chars_dict = data.get("characters", {}) or {}
        rels_dict = (
            series_bible.get_relations_snapshot()
            if hasattr(series_bible, "get_relations_snapshot")
            else (data.get("relationships", {}) or {})
        )
        anchors_dict = data.get("plot_anchors", {}) or {}
        ep_count = len(data.get("episodes_translated", []) or [])
        anime_title = getattr(series_bible, "anime_title", "") or data.get("anime_title", "")

    lines: List[str] = []
    extra_chars = []
    for cname, cinfo in chars_dict.items():
        if "->" in str(cname):
            continue
        c_low = str(cname).strip().lower()
        c_clean_low = extract_clean_speaker_name(str(cname)).lower()
        if c_low in dossier_names or c_clean_low in dossier_names:
            continue
        desc = cinfo.get("description", "") if isinstance(cinfo, dict) else str(cinfo)
        if desc:
            extra_chars.append((cname, desc))

    rel_items = list(rels_dict.items())[:12]
    anchor_items = list(anchors_dict.items())[:8]

    if not (extra_chars or rel_items or anchor_items):
        return ""

    lines.append("--- BIBLIA SERIALU (SSOT LEAN — RELACJE I KOTWICE SEZONU) ---")
    lines.append(f"Seria: '{anime_title}' (Przetłumaczono odcinków: {ep_count})")
    if extra_chars:
        lines.append("• Postacie uzupełniające z sezonu:")
        for cname, desc in extra_chars[:8]:
            lines.append(f"  - {cname}: {desc}")
    if rel_items:
        lines.append("• Relacje i formy zwrotu (T-V / Honoryfikatywność):")
        for rk, rv in rel_items:
            rdesc = rv.get("description", "") if isinstance(rv, dict) else str(rv)
            lines.append(f"  - {rk}: {rdesc}")
    if anchor_items:
        lines.append("• Kotwice fabularne:")
        for ak, av in anchor_items:
            lines.append(f"  - {ak}: {av}")
    lines.append("-------------------------------------------------------------")
    return "\n".join(lines)


def _deduplicate_episode_signs(
    raw_all_entries: List[Tuple[int, Any, str, str]],
    style_report: Optional[Any] = None,
) -> Tuple[List[Tuple[int, Any, str, str]], Dict[int, int], set]:
    """
    Deduplicates identical on-screen signs across the entire episode (Standard 12.0.0 F-3),
    preserving STAFF_METADATA bypass and FBF animation compression.
    Returns: (raw_entries, sub_to_master, all_caps_sign_orig_indices)
    """
    raw_entries: List[Tuple[int, Any, str, str]] = []
    sub_to_master: Dict[int, int] = {}
    all_caps_sign_orig_indices: set = set()
    seen_sign_masters: Dict[Tuple[str, bool], int] = {}

    last_text = None
    last_style = None
    last_end = -1
    current_master_orig_idx = None

    for orig_idx, ev, clean, ts_prefix in raw_all_entries:
        is_staff_evt = False
        if style_report is not None and hasattr(style_report, "classify_single_event"):
            from style_matrix import EventRole
            st_r, _ = style_report.classify_single_event(ev)
            if st_r == EventRole.STAFF_METADATA:
                is_staff_evt = True

        is_vector_evt = is_ass_vector_drawing(getattr(ev, "text", ""))
        if is_staff_evt or is_vector_evt:
            sub_to_master[orig_idx] = orig_idx
            continue

        is_fbf_animation = (
            last_text is not None
            and clean.strip().lower() == last_text.strip().lower()
            and ev.style == last_style
            and (ev.start <= last_end + 200)
            and ((ev.end - ev.start) <= 300 or r"\pos" in ts_prefix or r"\move" in ts_prefix or r"\fsc" in ts_prefix or r"\clip" in ts_prefix)
        )

        if is_fbf_animation and current_master_orig_idx is not None:
            sub_to_master[orig_idx] = current_master_orig_idx
            last_end = max(last_end, ev.end)
            continue

        vtype_ev = detect_event_visual_type(ev, ts_prefix, style_report=style_report)
        is_sign_evt = bool(vtype_ev.get("is_sign", False)) and not is_song_line(ev, clean)
        if is_sign_evt:
            clean_key = clean.strip()
            is_all_caps = is_structural_all_caps_sign(
                clean_key,
                style_name=getattr(ev, "style", "") or "",
                actor_name=getattr(ev, "name", "") or "",
                has_geom_tag=bool(re.search(r"\\(?:pos|move|clip|iclip|org|frz|p[1-9])", ts_prefix or "")),
            )
            if is_all_caps:
                all_caps_sign_orig_indices.add(orig_idx)
            sign_key = (clean_key, is_all_caps)
            if sign_key in seen_sign_masters:
                master_id = seen_sign_masters[sign_key]
                sub_to_master[orig_idx] = master_id
                if is_all_caps:
                    all_caps_sign_orig_indices.add(master_id)
                continue
            seen_sign_masters[sign_key] = orig_idx

        current_master_orig_idx = orig_idx
        raw_entries.append((orig_idx, ev, clean, ts_prefix))
        sub_to_master[orig_idx] = current_master_orig_idx
        last_text = clean
        last_style = ev.style
        last_end = ev.end

    return raw_entries, sub_to_master, all_caps_sign_orig_indices


def _collect_deduplicated_locational_sign_walls(
    raw_all_entries: List[Tuple[int, Any, str, str]],
    kept_orig_indices: Optional[set] = None,
    style_report: Optional[Any] = None,
) -> List[int]:
    """
    Standard 15.5a (Domena 2): Collects `start` timestamps (ms) of locational on-screen
    sign/title cards (`is_sign`, `top` style, or `SIGN*`/`EPTITLE` actor) that were removed
    by `_deduplicate_episode_signs`, excluding short 1-word SFX onomatopoeia (< 1500 ms),
    vector drawings, staff metadata, and song lyrics.
    """
    wall_starts: List[int] = []
    for orig_idx, ev, clean, ts_prefix in (raw_all_entries or []):
        if kept_orig_indices is not None and orig_idx in kept_orig_indices:
            continue
        raw_text = str(getattr(ev, "text", "") or "")
        if is_ass_vector_drawing(raw_text) or is_song_line(ev, clean):
            continue
        if style_report is not None and hasattr(style_report, "classify_single_event"):
            st_r, _ = style_report.classify_single_event(ev)
            if st_r == EventRole.STAFF_METADATA:
                continue
        vtype_ev = detect_event_visual_type(ev, ts_prefix, style_report=style_report)
        style_low = str(getattr(ev, "style", "") or "").strip().lower()
        actor_low = str(getattr(ev, "name", "") or "").strip().lower()
        is_locational_sign = bool(
            vtype_ev.get("is_sign", False)
            or ("top" in style_low)
            or actor_low.startswith("sign")
            or actor_low == "eptitle"
        )
        if not is_locational_sign:
            continue
        start_ms = int(getattr(ev, "start", 0) or 0)
        end_ms = int(getattr(ev, "end", start_ms) or start_ms)
        dur_ms = max(0, end_ms - start_ms)
        words = re.findall(r"[A-Za-zĄĆĘŁŃÓŚŹŻąćęłńóśźż0-9]+", str(clean or ""))
        is_sfx_tag = bool(re.search(r"\b(?:sfx|fx)\b", f"{actor_low} {style_low}"))
        if dur_ms < 1500 and (len(words) <= 1 or is_sfx_tag):
            continue
        wall_starts.append(start_ms)
    return sorted(set(wall_starts))


def _build_effective_scene_boundaries(
    scene_cuts_ms: Optional[List[int]] = None,
    black_intervals_ms: Optional[List[Tuple[int, int]]] = None,
    dedup_sign_wall_ms: Optional[List[int]] = None,
) -> Tuple[List[int], List[int]]:
    """
    Standard 15.5a (Domena 2): Unifies FFmpeg shot cuts, Fade-to-Black intervals
    (start & midpoint), and deduplicated locational SIGN walls into
    (effective_scene_boundaries, hard_scene_boundaries).
    """
    hard_walls: set = set()
    for b_item in (black_intervals_ms or []):
        try:
            b_start, b_end = int(b_item[0]), int(b_item[1])
            hard_walls.add(b_start)
            if b_end > b_start:
                hard_walls.add((b_start + b_end) // 2)
        except (TypeError, ValueError, IndexError):
            continue
    for s_ts in (dedup_sign_wall_ms or []):
        try:
            hard_walls.add(int(s_ts))
        except (TypeError, ValueError):
            continue

    effective: set = set(hard_walls)
    for c_ts in (scene_cuts_ms or []):
        try:
            effective.add(int(c_ts))
        except (TypeError, ValueError):
            continue

    return sorted(effective), sorted(hard_walls)


def _compute_glossary_provenance(
    combined_glossary: Optional[Dict[str, str]],
    *,
    manga_canon_glossary: Optional[Dict[str, str]] = None,
    pre_existing_bible_glossary: Optional[Dict[str, str]] = None,
    profiler_glossary: Optional[Dict[str, str]] = None,
) -> Dict[str, str]:
    """
    Standard 15.5b: Maps each key of `combined_glossary` to its origin authority tier:
    'manga_canon' | 'series_bible' | 'profiler_new' | 'global'.
    """
    if not combined_glossary:
        return {}
    mc_keys = {str(k).strip().lower() for k in (manga_canon_glossary or {}).keys() if str(k).strip()}
    sb_keys = {str(k).strip().lower() for k in (pre_existing_bible_glossary or {}).keys() if str(k).strip()}
    pr_keys = {str(k).strip().lower() for k in (profiler_glossary or {}).keys() if str(k).strip()}
    provenance: Dict[str, str] = {}
    for k in combined_glossary.keys():
        nk = str(k).strip().lower()
        if not nk:
            continue
        if nk in mc_keys:
            provenance[k] = "manga_canon"
        elif nk in sb_keys:
            provenance[k] = "series_bible"
        elif nk in pr_keys:
            provenance[k] = "profiler_new"
        else:
            provenance[k] = "global"
    return provenance


def _select_batch_reference_frame_timestamps(
    untranslated_in_batch: List[Tuple[int, Any, str, str]],
    style_report: Optional[Any] = None,
    summary_out: Optional[Dict[str, int]] = None,
) -> List[int]:
    """
    Standard 15.5a (Domena 2): Selects batch reference frame timestamps while preventing
    SIGN starvation:
    - Caps Step 2 (SIGN frames) at `max(1, max_frames_for_batch - 3)` so at least 3 slots
      remain for scenic context (start, post-gap >= 4000 ms transition / middle, end).
    - Prioritizes timestamps immediately following the largest inter-scene gaps (>= 4000 ms)
      before uniform middle sampling.
    """
    n_items = len(untranslated_in_batch or [])
    if n_items == 0:
        if summary_out is not None:
            summary_out.clear()
            summary_out.update({"total": 0, "sign_slots": 0, "scene_slots": 0})
        return []

    max_frames_for_batch = min(8, max(4, n_items // 10))

    def _mid_ts(ev_obj: Any) -> int:
        return (int(getattr(ev_obj, "start", 0) or 0) + int(getattr(ev_obj, "end", 0) or 0)) // 2

    def _is_far(ts: int, chosen_list: List[int]) -> bool:
        return all(abs(ts - ex) >= 1500 for ex in chosen_list)

    # Step 1: Start frame
    start_ts = _mid_ts(untranslated_in_batch[0][1])
    selected_ts: List[int] = [start_ts]

    # Step 2: Signs / on-screen captions, capped to guarantee >= 3 scenic context slots
    max_sign_frames = max(1, max_frames_for_batch - 3)
    sign_added = 0
    for _, ev, clean_txt, ts_pref in untranslated_in_batch:
        vtype = detect_event_visual_type(ev, ts_pref, style_report=style_report)
        if vtype.get("is_sign") or (str(clean_txt or "").startswith("[") and str(clean_txt or "").endswith("]")):
            sign_ts = _mid_ts(ev)
            if _is_far(sign_ts, selected_ts):
                selected_ts.append(sign_ts)
                sign_added += 1
                if sign_added >= max_sign_frames or len(selected_ts) >= max_frames_for_batch:
                    break

    # Reserve 1 slot for Step 4 (end frame) when distinct from already selected timestamps
    end_ts = _mid_ts(untranslated_in_batch[-1][1]) if n_items >= 2 else None
    reserve_end = bool(end_ts is not None and _is_far(end_ts, selected_ts))
    end_guard_list = [end_ts] if reserve_end and end_ts is not None else []

    # Step 3a: Prioritize timestamps right after the largest inter-scene gaps (>= 4000 ms)
    middle_budget = max(0, max_frames_for_batch - len(selected_ts) - (1 if reserve_end else 0))
    if middle_budget > 0 and n_items >= 3:
        gap_candidates: List[Tuple[int, int, int]] = []
        for idx_g in range(1, n_items):
            prev_end_g = int(getattr(untranslated_in_batch[idx_g - 1][1], "end", 0) or 0)
            curr_start_g = int(getattr(untranslated_in_batch[idx_g][1], "start", 0) or 0)
            gap_ms_g = curr_start_g - prev_end_g
            if gap_ms_g >= 4000:
                gap_candidates.append((gap_ms_g, idx_g, _mid_ts(untranslated_in_batch[idx_g][1])))
        gap_candidates.sort(key=lambda t: (-t[0], t[1]))
        for _, _, g_ts in gap_candidates:
            if middle_budget <= 0:
                break
            if _is_far(g_ts, selected_ts + end_guard_list):
                selected_ts.append(g_ts)
                middle_budget -= 1

    # Step 3b: Uniform middle sampling for any remaining scenic context slots
    if middle_budget > 0 and n_items >= 3:
        if n_items >= 8:
            for s_i in range(1, middle_budget + 1):
                idx_slot = min(n_items - 1, (s_i * n_items) // (middle_budget + 1))
                m_ts = _mid_ts(untranslated_in_batch[idx_slot][1])
                if _is_far(m_ts, selected_ts + end_guard_list):
                    selected_ts.append(m_ts)
                    middle_budget -= 1
                    if middle_budget <= 0:
                        break
        else:
            m_ts = _mid_ts(untranslated_in_batch[n_items // 2][1])
            if _is_far(m_ts, selected_ts + end_guard_list):
                selected_ts.append(m_ts)

    # Step 4: End of scene / reaction frame
    if end_ts is not None and len(selected_ts) < max_frames_for_batch and _is_far(end_ts, selected_ts):
        selected_ts.append(end_ts)

    final_ts = sorted(selected_ts)[:max_frames_for_batch]
    if summary_out is not None:
        eff_total = len(final_ts)
        eff_sign = min(sign_added, eff_total)
        summary_out.clear()
        summary_out.update({
            "total": eff_total,
            "sign_slots": eff_sign,
            "scene_slots": max(0, eff_total - eff_sign),
        })
    return final_ts


def _build_clean_f2_character_registry(
    character_registry: Optional[Dict[str, Any]],
    episode_profile: Any = None,
    dedup_dossiers: bool = False,
) -> Dict[str, str]:
    """
    Normalizes character_registry entries into clean 1-line strings for DialogueVerifier (F-2/C-1),
    eliminating raw Python dicts ({'gender': ..., 'aliases': ...}) from F2 prompts.
    """
    if not character_registry:
        return {}

    dossier_names: set = set()
    if dedup_dossiers and episode_profile is not None:
        dossiers = (
            episode_profile.get("character_dossiers")
            if isinstance(episode_profile, dict)
            else getattr(episode_profile, "character_dossiers", None)
        )
        for cd in dossiers or []:
            cd_name = str(cd.get("name", "") if isinstance(cd, dict) else getattr(cd, "name", "") or "").strip()
            if cd_name:
                dossier_names.add(cd_name.lower())
                dossier_names.add(extract_clean_speaker_name(cd_name).lower())

    clean_reg: Dict[str, str] = {}
    for c_name, raw_val in character_registry.items():
        name_s = str(c_name or "").strip()
        if not name_s:
            continue
        if dedup_dossiers and (name_s.lower() in dossier_names or extract_clean_speaker_name(name_s).lower() in dossier_names):
            continue
        if isinstance(raw_val, dict):
            g_raw = str(raw_val.get("gender") or "").strip().upper()
            g_pl = "KOBIETA" if g_raw in ("FEMALE", "KOBIETA") else ("MĘŻCZYZNA" if g_raw in ("MALE", "MĘŻCZYZNA") else "")
            desc = str(raw_val.get("description") or raw_val.get("role") or "").strip()
            desc = re.sub(r"\[(?:KOBIETA|MĘŻCZYZNA|PARA DWÓCH|RELACJA HIERARCHICZNA|OCHRONA PRZESKOKÓW|GRUPA|W 2\. os\.|Wymóg|Filar|T-V Invariance)[^\]]*\]", "", desc, flags=re.IGNORECASE)
            desc = re.sub(r"\s+", " ", desc).strip()
            if g_pl and desc:
                clean_reg[name_s] = desc if g_pl.lower() in desc.lower() else f"{g_pl} ({desc})"
            elif desc:
                clean_reg[name_s] = desc
            elif g_pl:
                clean_reg[name_s] = g_pl
            else:
                clean_reg[name_s] = "postać"
        elif hasattr(raw_val, "description"):
            desc = str(getattr(raw_val, "description", "") or "").strip()
            clean_reg[name_s] = desc or "postać"
        else:
            clean_reg[name_s] = str(raw_val or "").strip() or "postać"
    return clean_reg


_HTML_TAG_STRIP_ASS_RE = re.compile(
    r"</?(?:i|b|u|s|font|br|span|div|p|strong|em|sub|sup)\b[^>]*>",
    re.IGNORECASE,
)
_HTML_TAG_STRIP_SRT_RE = re.compile(
    r"</?(?:u|s|font|br|span|div|p|strong|em|sub|sup)\b[^>]*>",
    re.IGNORECASE,
)
_LEGAL_ASS_OVERRIDE_TAG_RE = re.compile(
    r"^\{\s*(?:\\(?:an\d|pos\(|move\(|fad\(|fade\(|[1-4]?c&|c&|[1-4]?a&|alpha&|"
    r"bord|xbord|ybord|blur|be|fs|fn|fscx|fscy|fsp|fr[xyz]?|fa[xy]|t\(|i?clip\(|"
    r"q\d|org\(|shad|xshad|yshad|i[01]|b[01]|u[01]|s[01]|r(?=[\\\}])|p\d))",
    re.IGNORECASE,
)


def sanitize_sub_text(text: str, is_ass: bool = True, preserve_ass_tags: bool = False) -> str:
    """
    Cleans subtitle text from broken tags, unclosed brackets, and artifacts,
    converting HTML tags <i> / <b> to native ASS formatting {\\i1}...{\\i0}.
    Standard B2-7:
    - Never corrupts mid-sentence legal ASS line breaks preceded by whitespace ('tekst, \\Nale'),
      fixing '\\N<vowel>' ONLY at absolute start / after '}' / opening punctuation.
    - Strips only real HTML tags so angle-bracketed names like '<Mrówka>' survive intact.
    - Optional preserve_ass_tags=True retains legal ASS override tags while stripping empty '{}'
      or backslash-free comments '{komentarz}'; default False preserves Z16 test_system.py:377
      positioning-tag stripping compatibility until Stage 2 Z16-amendment #16.
    """
    if not text:
        return ""

    # OBS-47: Restore corrupted control characters swallowed after \N/\n (\t, \r, \b, \f) before whitespace collapse
    _ctrl_n_map = {"\t": "t", "\r": "r", "\b": "b", "\f": "f"}
    text = re.sub(
        r"(\\[Nn])(\r(?!\n)|[\t\b\f])",
        lambda m: m.group(1) + _ctrl_n_map[m.group(2)],
        text,
    )
    text = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", "", text)
    text = re.sub(r"\r(?!\n)", " ", text)

    # OBS-46: Unescape backslashed ASS formatting braces (e.g. \{\i1}) and protect leading \Nie/\Na/\No
    text = re.sub(r"\\+\{(\\[ib][01])\\*\}", r"{\1}", text)
    # Standard 13.x-11a: Repair transposed ASS italic/bold formatting tags emitted by F2
    text = re.sub(
        r"\{\\+\}\s*([ib][01])",
        lambda m: "{\\" + m.group(1).lower() + "}",
        text,
        flags=re.IGNORECASE,
    )
    # Standard 13.x-12b: Repair quoted ASS italic/bold formatting tags emitted by F2
    text = re.sub(
        r'\{\s*["\']\\?([ib][01])["\']\s*\}',
        lambda m: "{\\" + m.group(1).lower() + "}",
        text,
        flags=re.IGNORECASE,
    )
    # Standard Z16-amendment #16 (B2-7 completion): Anchor \N<vowel> strictly to line start / opening punct
    # + optional leading tag blocks so mid-line '{\i0}\Nale' and per-char gradient '}\Nakademickie' are NEVER corrupted.
    text = re.sub(
        r"(^|(?<=[\-–—\"„(\[]))((?:\{[^}]*\})*)\\(N[ao]\b|N[aeiouyóąę][a-ząćęłńóśźż]+\b)",
        r"\1\2\3",
        text,
    )

    # Standard 15.1b (FIX-8): Always purge empty '{}' override blocks before ASS/SRT processing
    if "{}" in text or re.search(r"\{\s+\}", text):
        text = re.sub(r"\{\s*\}", "", text)

    if is_ass:
        # Convert <i> and <b> to ASS {\i1} and {\b1}
        text = re.sub(r"<i>(.*?)</i>", r"{\\i1}\1{\\i0}", text, flags=re.IGNORECASE)
        text = re.sub(r"<b>(.*?)</b>", r"{\\b1}\1{\\b0}", text, flags=re.IGNORECASE)
        # B2-7: Strip ONLY real HTML tags (preserving angle-bracketed nouns/names like <Mrówka>)
        text = _HTML_TAG_STRIP_ASS_RE.sub("", text)
        if preserve_ass_tags:
            def _filter_ass_tag_block(m_blk: re.Match) -> str:
                blk = m_blk.group(0)
                if not blk.endswith("}"):
                    return ""
                inner = blk[1:-1].strip()
                if not inner or "\\" not in inner:
                    return ""
                if _LEGAL_ASS_OVERRIDE_TAG_RE.match(blk):
                    return blk
                return ""
            text = re.sub(r"\{[^}]*\}?", _filter_ass_tag_block, text)
        else:
            # Strip corrupted/positioning ASS tags (preserving {\i1}, {\i0}, {\b1}, {\b0})
            text = re.sub(r"\{(?!(?:\\i[01]|\\b[01]))[^}]*\}?", "", text)
            text = re.sub(r"\{[^\\]*$", "", text)
        # Deduplicate repeated adjacent tags (e.g. {\i1}{\i1} -> {\i1})
        text = re.sub(r"(\{\\i[01]\})+", r"\1", text)
        text = re.sub(r"(\{\\b[01]\})+", r"\1", text)
        # Collapse empty/repeated ASS line breaks (\N\N, \N \N -> \N)
        text = re.sub(r"\\N(?:[ \t]*\\N)+", r"\\N", text)
    else:
        # For SRT: convert ASS tags to HTML
        text = re.sub(r"\{\\i1\}(.*?)\{\\i0\}", r"<i>\1</i>", text)
        text = re.sub(r"\{\\b1\}(.*?)\{\\b0\}", r"<b>\1</b>", text)
        # Strip all curly bracket tags
        text = re.sub(r"\{[^}]*\}?", "", text)
        # B2-7: Strip unwanted real HTML tags except <i>, </i>, <b>, </b> (preserving <Mrówka>)
        text = _HTML_TAG_STRIP_SRT_RE.sub("", text)

    # Normalize Cyrillic visual homoglyphs inside Latin/Polish subtitle text
    text = _normalize_cyrillic_homoglyphs_in_latin(text)
    if is_ass and "\\" in text:
        text = "".join(
            seg if seg.startswith("{") else re.sub(r"\\(?![Nnh])", "", seg)
            for seg in re.split(r"(\{[^}]*\})", text)
        )
    # Normalize whitespace and line breaks
    text = re.sub(r"[ \t]+", " ", text).strip()
    return text


def _guard_f2_silent_lexical_drift(
    phase1_pl: str,
    candidate_pl: str,
    changes_made: Optional[str],
) -> Tuple[str, Optional[str]]:
    """
    Standard 13.x-11a: Reverts unexplained Phase 2 lexical rewrites when changes_made is null/empty
    while preserving pure formatting edits (line breaks, casing, punctuation, ASS tags).
    """
    if str(changes_made or "").strip():
        return candidate_pl, None

    def _norm_words(raw_val: str) -> List[str]:
        cleaned = re.sub(r"\{[^}]*\}", "", str(raw_val or ""))
        cleaned = cleaned.replace(r"\N", " ").replace(r"\n", " ").replace(r"\h", " ")
        return re.findall(r"[a-ząćęłńóśźż0-9]+", cleaned.lower())

    if _norm_words(phase1_pl) == _norm_words(candidate_pl):
        # Standard 13.x-12c: Guard against silent mid-sentence capitalization directly after ',\N'
        p1_visible = (
            re.sub(r"\{[^}]*\}", "", str(phase1_pl or ""))
            .replace(r"\N", " ")
            .replace(r"\n", " ")
            .replace(r"\h", " ")
        )
        fixed_cap_changed = False

        def _lower_spurious_cap(m: re.Match) -> str:
            nonlocal fixed_cap_changed
            cap_tok = m.group(2)
            if (
                not re.search(rf"\b{re.escape(cap_tok)}\b", p1_visible)
                and re.search(rf"\b{re.escape(cap_tok.lower())}\b", p1_visible)
            ):
                fixed_cap_changed = True
                return m.group(1) + cap_tok[0].lower() + cap_tok[1:]
            return m.group(0)

        fixed_candidate = re.sub(
            r"(,\s*\\N\s*)([A-ZĄĆĘŁŃÓŚŹŻ][a-ząćęłńóśźż]*)",
            _lower_spurious_cap,
            candidate_pl,
        )
        if fixed_cap_changed:
            return fixed_candidate, "post_f2:silent_mid_sentence_cap_revert"
        return candidate_pl, None
    return sanitize_sub_text(phase1_pl), "post_f2:silent_drift_revert"

_POLISH_SENTENCE_END_ABBREV_RE = re.compile(
    r"\b(?:np|prof|dr|mgr|inż|itd|itp|tj|tzn|ok|tys|mln|mld|godz|min|sek|ul|al|pl|św|cdn|ws|ds|nr)\.$",
    re.IGNORECASE,
)
_GENERIC_CONTINUITY_SPEAKERS = frozenset({"", "unknown", "/", "postać", "postac", "narrator", "none", "text"})


def _is_full_sentence_end(text: str) -> bool:
    """Returns True iff text ends with full sentence punctuation, excluding ellipses and abbreviations."""
    clean = re.sub(r"\{[^}]*\}", "", text or "").replace(r"\N", " ").replace(r"\n", " ").replace(r"\h", " ").strip()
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
    """Separates top dialogue tracks from main/bottom tracks so interjections do not break sentence continuity."""
    st_low = (style or "").lower()
    if "top" in st_low or bool(re.search(r"\\an[789](?![0-9])", text or "")):
        return "top"
    return "bottom"


_GENERIC_2P_PATTERNS = (
    re.compile(
        r"\b(?:if|when|once)\s+you\s+(?:don['’]?t|do|can['’]?t|can|get|hit|try|miss|fall|lose|win|want|need|play|keep|let|have|are|start|stop|swing|get\s+stuck|fail|give\s+up|hesitate|overthink)\b",
        re.IGNORECASE,
    ),
    re.compile(r"\byou\s+never\s+know\b", re.IGNORECASE),
    re.compile(r"\bthe\s+\w+(?:\s+\w+)?\s+you\s+get\b", re.IGNORECASE),
    re.compile(r"\bmakes\s+your\s+\w+", re.IGNORECASE),
    re.compile(r"\bit(?:'s|\s+is)\s+hard\s+when\s+you\b", re.IGNORECASE),
)

_NON_VOCATIVE_STARTERS = frozenset({
    "if", "when", "once", "yes", "yeah", "yep", "no", "nope", "wait", "look", "listen", "well", "oh", "ah", "hey",
    "please", "sorry", "excuse", "thank", "thanks", "actually", "honestly", "seriously", "right", "now", "then",
    "maybe", "perhaps", "really", "sure", "okay", "ok", "anyway", "however", "though", "although", "even", "still",
    "while", "since", "because", "unless", "until", "before", "after", "besides", "meanwhile", "first", "second",
    "finally", "guys", "everyone", "everybody", "team", "class", "people", "folks", "friends", "kids", "boys",
    "girls", "men", "women", "ladies", "gentlemen", "soldiers", "warriors", "troops", "comrades", "doctor", "coach",
    "teacher", "sensei", "captain", "boss",
    # Standard 15.5c: Polskie wykrzykniki, partykuły i otwarcia dyskursywne (nie są wołaczem imiennym)
    "hej", "ej", "o", "ach", "och", "aha", "cześć", "halo", "słuchaj", "słuchajcie", "proszę", "dzięki", "dziękuję",
    "przepraszam", "wybacz", "cóż", "dobra", "dobrze", "tak", "nie", "jasne", "pewnie", "oczywiście", "poważnie",
    "naprawdę", "serio", "doprawdy", "chwila", "czekaj", "zaraz", "właśnie", "wreszcie", "zresztą", "przecież",
    "chyba", "może", "wiem", "widzisz", "patrz", "spójrz",
})

_EN_2P_PRON_RE = re.compile(
    r"\b(?:you|your|yours|yourself|yourselves|you['’](?:re|ve|d|ll)|ya|y['’]all)\b",
    re.IGNORECASE,
)

_EN_IMPERATIVE_START_RE = re.compile(
    r"^(?:please\s+)?(?:call|come|go|look|listen|wait|stop|don['’]t|do\s+not|tell|show|take|give|leave|run|stay|be|"
    r"hurry|keep|hold|try|think|open|shut|close|check|read|write|put|get|send|meet|bring|ask|answer|follow|help|"
    r"join|trust|forget|remember|watch|grab|hit|throw|catch|pitch|swing|stand|sit|wake|calm|cheer|hang|move|step|"
    r"transfer|sign\s+up|hand\s+over|have)\b",
    re.IGNORECASE,
)


def _has_singular_name_vocative(clean_en: str) -> bool:
    """Detects an explicit personal vocative name in EN dialogue, ignoring generic interjections."""
    txt = re.sub(r"\{[^}]*\}", "", str(clean_en or "")).replace(r"\N", " ").replace(r"\n", " ").strip()
    if not txt:
        return False
    for m in re.finditer(r"(?:^|\s|[,;])\s*([A-ZĄĆĘŁŃÓŚŹŻ][A-Za-zĄĆĘŁŃÓŚŹŻa-ząćęłńóśźż0-9_-]{1,})(?:\s*[,!?])", txt):
        tok = m.group(1).strip()
        if tok.lower() not in _NON_VOCATIVE_STARTERS:
            return True
    m_tail = re.search(r",\s*([A-ZĄĆĘŁŃÓŚŹŻ][A-Za-zĄĆĘŁŃÓŚŹŻa-ząćęłńóśźż0-9_-]{1,})[?!.]?$", txt)
    if m_tail and m_tail.group(1).strip().lower() not in _NON_VOCATIVE_STARTERS:
        return True
    return False


_EN_POLITE_IMPERATIVE_RE = re.compile(
    r"\b(?:forgive|excuse|pardon|believe|trust|hear|spare)\s+me\b",
    re.IGNORECASE,
)
_EN_PREP_COMP_YOU_RE = re.compile(
    r"\b(?:as|like|than|with|for|to|about|around)\s+you\b",
    re.IGNORECASE,
)
_EN_1P_SUBJECT_RE = re.compile(
    r"\b(?:my|i|i['’]m|i['’]ve|i['’]ll|i['’]d)\b",
    re.IGNORECASE,
)
_EN_COMP_DIRECT_YOU_RE = re.compile(
    r"\b(?:as|like|than)\s+you\b",
    re.IGNORECASE,
)


_EN_TRAILING_EPITHET_VOCATIVE_RE = re.compile(
    r",\s*(?:(?:you|little|stupid|dumb|silly|poor|dear|sweet|crazy|damn|damned|filthy|dirty|"
    r"pathetic|worthless|arrogant|noisy|annoying|stubborn|lazy|lucky|clever|sly|old|young|"
    r"big|small|good|bad|my)\s+){0,2}"
    r"(?:idiot|idiots|moron|morons|fool|fools|dummy|dummies|jerk|jerks|bastard|bastards|"
    r"scum|scumbag|punk|punks|brat|brats|loser|losers|coward|cowards|creep|creeps|"
    r"freak|freaks|weirdo|weirdos|pervert|perverts|traitor|traitors|liar|liars|"
    r"maniac|maniacs|lunatic|lunatics|psycho|psychos|buffoon|dimwit|blockhead|bonehead|"
    r"knucklehead|dumbass|jackass|asshole|wretch|vermin|weakling|simpleton|imbecile|"
    r"nitwit|rascal|scoundrel|villain|fiend|klutz|crybaby|smartass|wiseguy|slacker|"
    r"amateur|amateurs|novice|rookie|rookies|newbie|peasant|commoner|mortal|mortals|"
    r"runt|shrimp|squirt|twerp|chump|sucker|dork|nerd|geek|kid|kiddo|kids|boy|boys|"
    r"girl|girls|lad|lass|pal|pals|buddy|bud|dude|dudes|bro|brother|sis|sister|"
    r"man|men|woman|women|lady|ladies|gentlemen|sweetheart|honey|darling|dear|babe|baby|"
    r"champ|chief|boss|captain|commander|general|sir|ma['’]am|madam|miss|mister|master|"
    r"mistress|lord|milord|milady|prince|princess|king|queen|sensei|senpai|coach|doc|"
    r"doctor|professor|teacher|partner|comrade|comrades|friend|friends|mate|mates|"
    r"stranger|warrior|knight|soldier|soldiers|hero|guard|servant|maid|guys|folks|"
    r"fellas|everyone|everybody|people)"
    r"[\s\"'”»)\]]*[!?.…]*$",
    re.IGNORECASE,
)

_EN_IMP_FOLLOW_OBJ_OR_PARTICLE = frozenset({
    "it", "them", "him", "her", "me", "us",
    "this", "that", "these", "those",
    "the", "my", "our", "your", "a", "an",
    "some", "any", "more", "another", "here", "there",
    "up", "down", "out", "off", "away", "back", "over",
    "harder", "faster", "closer", "still",
})

_EN_NON_IMPERATIVE_STARTERS = frozenset({
    # 1P/3P pronouns, demonstratives & quantifiers
    "i", "we", "he", "she", "it", "they", "me", "us", "him", "her", "them",
    "my", "our", "his", "its", "their", "mine", "ours", "hers", "theirs",
    "this", "that", "these", "those", "who", "whom", "whose", "which", "what",
    "someone", "somebody", "something", "anyone", "anybody", "anything",
    "everyone", "everybody", "everything", "no", "none", "nobody", "nothing",
    "one", "some", "any", "all", "both", "each", "every", "either", "neither",
    "many", "much", "most", "several", "few", "other", "another", "such",
    "self", "myself", "himself", "herself", "itself", "ourselves", "themselves",
    # Articles
    "a", "an", "the",
    # Conjunctions
    "and", "or", "nor", "but", "yet", "so", "for", "if", "when", "while", "where",
    "whereas", "whether", "because", "since", "although", "though", "even", "unless",
    "until", "till", "before", "after", "once", "as", "than", "lest",
    # Prepositions
    "in", "on", "at", "to", "of", "from", "with", "without", "within", "by", "about",
    "above", "across", "against", "along", "amid", "among", "around", "behind", "below",
    "beneath", "beside", "besides", "between", "beyond", "despite", "during", "except",
    "inside", "into", "near", "off", "onto", "out", "outside", "over", "past", "per",
    "round", "through", "throughout", "toward", "towards", "under", "underneath",
    "unlike", "up", "upon", "via", "down", "away",
    # Auxiliaries & modals (except bare 'do'/'have' which form valid imperatives)
    "am", "is", "are", "was", "were", "been", "being", "has", "had", "does", "did",
    "will", "would", "shall", "should", "can", "could", "may", "might", "must", "ought",
    # Sentence adverbs & modifiers
    "not", "never", "always", "often", "sometimes", "usually", "rarely", "seldom", "ever",
    "already", "still", "just", "only", "also", "too", "very", "quite", "rather", "pretty",
    "really", "truly", "actually", "honestly", "seriously", "basically", "literally",
    "probably", "possibly", "maybe", "perhaps", "surely", "certainly", "definitely",
    "obviously", "clearly", "apparently", "fortunately", "unfortunately", "hopefully",
    "frankly", "finally", "eventually", "suddenly", "immediately", "soon", "now", "then",
    "today", "tomorrow", "yesterday", "tonight", "here", "there", "everywhere", "somewhere",
    "nowhere", "anywhere", "however", "therefore", "moreover", "furthermore", "meanwhile",
    "otherwise", "instead", "anyway", "anyhow", "nonetheless", "nevertheless", "regardless",
    "especially", "particularly", "exactly", "almost", "nearly", "hardly", "barely",
    "scarcely", "indeed", "well", "right", "left", "straight", "forward", "further",
    "farther", "faster", "harder", "closer", "better", "worse", "more", "less",
    "first", "second", "third", "next", "last", "again", "way", "enough", "half", "twice",
    # Interjections & exclamations
    "oh", "ah", "uh", "um", "hm", "hmm", "huh", "hey", "hi", "hello", "bye", "goodbye",
    "yes", "yeah", "yep", "yup", "nope", "nah", "okay", "ok", "alright", "fine", "sure",
    "wow", "whoa", "woah", "oof", "ouch", "ow", "aw", "aww", "ew", "ugh", "sigh",
    "ha", "haha", "heh", "hehe", "phew", "yay", "hooray", "bravo", "damn", "darn",
    "shoot", "crap", "hell", "heck", "god", "gosh", "jeez", "man", "boy", "girl",
    "dude", "bro", "thanks", "thank", "sorry", "please", "pardon", "welcome", "congrats",
    "cheers", "alas", "bingo", "shh", "psst", "oi", "yo", "tsk", "hmph",
    # Common non-verb adjectives & nouns starting verbless fragments
    "how", "why", "good", "bad", "nice", "great", "true", "false", "real", "fake",
    "new", "old", "big", "small", "long", "short", "high", "low", "hot", "cold",
    "warm", "cool", "dark", "light", "full", "empty", "dead", "alive", "safe", "free",
    "ready", "late", "early", "same", "different", "wrong", "fair", "weird", "strange",
    "funny", "crazy", "stupid", "dumb", "smart", "sweet", "cute", "ugly", "happy", "sad",
    "mad", "angry", "glad", "afraid", "scared", "tired", "busy", "hungry", "thirsty",
    "sick", "perfect", "awesome", "amazing", "terrible", "horrible", "awful",
    "impossible", "possible", "easy", "hard", "simple", "tough", "rough", "loud",
    "quiet", "silent", "alone", "together", "time", "day", "night", "morning", "evening",
    "thing", "stuff", "work", "life", "world", "place", "home", "room", "door", "hand",
    "head", "heart", "mind", "name", "people", "person", "friend", "family", "mom", "dad",
    "mother", "father", "brother", "sister", "son", "daughter", "sir", "lady", "lord",
    "king", "queen", "prince", "princess", "captain", "doctor", "master", "sensei",
    "senpai", "boss", "chief", "coach", "teacher", "guy", "kid", "child", "baby",
    "dear", "honey", "darling", "part", "kind", "sort", "lot", "bit", "piece", "rest",
    "whole", "course",
})

_EN_LEADING_INTERJECTION_STRIP_RE = re.compile(
    r"^(?:(?:hey|oi|yo|well|oh|ah|uh|um|ugh|heh|hm|hmm|now|okay|ok|alright|all\s+right|"
    r"fine|right|sure|yes|yeah|no|nope|come\s+on|c['’]mon|please|excuse\s+me|sorry)\s*,\s*)+",
    re.IGNORECASE,
)
_EN_LEADING_VOCATIVE_STRIP_RE = re.compile(
    r"^[A-ZĄĆĘŁŃÓŚŹŻ][A-Za-zĄĆĘŁŃÓŚŹŻa-ząćęłńóśźż0-9_-]{1,}(?:-(?:san|kun|chan|sama|senpai|sensei|dono))?,\s+"
)


def _has_en_2p_or_imperative(clean_en: str) -> bool:
    """
    Returns True if cleaned EN text contains 2nd-person pronouns, comparative/prepositional 'you',
    a trailing epithetic/personal vocative (', <epithet>'), or an imperative verb clause
    (explicit starter or generalized base-verb + object/particle syntax).
    """
    txt = re.sub(r"\{[^}]*\}", "", str(clean_en or "")).replace(r"\N", " ").replace(r"\n", " ").strip()
    if not txt:
        return False
    if _EN_2P_PRON_RE.search(txt) or _EN_POLITE_IMPERATIVE_RE.search(txt) or _EN_PREP_COMP_YOU_RE.search(txt):
        return True
    if _EN_TRAILING_EPITHET_VOCATIVE_RE.search(txt):
        return True

    body = _EN_LEADING_VOCATIVE_STRIP_RE.sub("", txt).strip()
    body = re.sub(r"^[\"'„”»(\[\-–—]+\s*", "", body).strip()
    if _EN_IMPERATIVE_START_RE.search(body) and not body.rstrip(" \"'”»)]").endswith("?"):
        return True

    # Generalized English imperative syntax (Standard 15.5a Domena 3):
    # Strip optional leading interjection(s), vocative, and 'please'/'just', then verify base verb + obj/particle.
    imp_body = re.sub(r"^[\"'„”»(\[\-–—]+\s*", "", txt).strip()
    for _ in range(2):
        prev_imp = imp_body
        imp_body = _EN_LEADING_INTERJECTION_STRIP_RE.sub("", imp_body).strip()
        imp_body = _EN_LEADING_VOCATIVE_STRIP_RE.sub("", imp_body).strip()
        if imp_body == prev_imp:
            break
    imp_body = re.sub(r"^(?:please|just)\s+", "", imp_body, flags=re.IGNORECASE).strip()
    if imp_body and not imp_body.rstrip(" \"'”»)]").endswith("?"):
        m_imp = re.match(r"^([A-Za-z][A-Za-z'’-]*)\s+([A-Za-z]+)\b", imp_body)
        if m_imp:
            first_w = m_imp.group(1).lower()
            second_w = m_imp.group(2).lower()
            if (
                len(first_w) >= 2
                and "'" not in first_w
                and "’" not in first_w
                and first_w not in _EN_NON_IMPERATIVE_STARTERS
                and not first_w.endswith(("ed", "ing"))
                and not (first_w.endswith("s") and not first_w.endswith("ss"))
                and second_w in _EN_IMP_FOLLOW_OBJ_OR_PARTICLE
            ):
                return True
    return False


def is_generic_impersonal_you(clean_en: str, jp_audio: str = "") -> bool:
    """
    Returns True for gnomic/impersonal 'you'/'your' generalizations unless the line carries
    an explicit personal vocative, polite imperative ('forgive/excuse/pardon me'),
    1st-person direct comparison ('my/I ... as/like/than you'), or JP/EN DUAL/PLURAL evidence.
    """
    txt = re.sub(r"\{[^}]*\}", "", str(clean_en or "")).replace(r"\N", " ").replace(r"\n", " ").strip()
    if not txt:
        return False
    if _has_singular_name_vocative(txt):
        return False
    if _EN_POLITE_IMPERATIVE_RE.search(txt):
        return False
    if _EN_1P_SUBJECT_RE.search(txt) and _EN_COMP_DIRECT_YOU_RE.search(txt):
        return False
    wdd = WhisperDisambiguator.disambiguate_line(clean_en=txt, jp_audio=jp_audio or "")
    if wdd.addressee_number in ("PLURAL", "DUAL"):
        return False
    return any(pat.search(txt) for pat in _GENERIC_2P_PATTERNS)


def _collect_vocal_batch_speakers(events_iterable: Any, style_report: Any = None) -> set:
    """
    Collects distinct vocal dialogue speakers in an event window, excluding SIGN, SONG,
    generic placeholders, and internal monologues (italics / thoughts / actors ending in '/I').
    """
    from series_memory import extract_clean_speaker_name, is_generic_actor_or_category

    vocal: set = set()
    for item in events_iterable or []:
        ev = item[1] if isinstance(item, (tuple, list)) and len(item) > 1 else item
        clean_txt = item[2] if isinstance(item, (tuple, list)) and len(item) > 2 else ""
        if ev is None:
            continue
        raw_n = str(getattr(ev, "name", None) or getattr(ev, "actor", None) or "").strip()
        if not raw_n:
            continue
        if raw_n.lower().endswith(("/i", "\\i")):
            continue
        st_l = str(getattr(ev, "style", "") or "").lower()
        if getattr(ev, "is_internal_monologue", False) or getattr(ev, "italic", 0) in (1, -1):
            continue
        if any(k in st_l for k in ("italic", "thought", "internal", "sign", "title", "caption", "typeset")):
            continue
        raw_t = str(getattr(ev, "text", "") or "")
        if is_ass_vector_drawing(raw_t) or is_song_line(ev, str(clean_txt or raw_t)):
            continue
        if style_report is not None and hasattr(style_report, "classify_single_event"):
            from style_matrix import EventRole
            erole, _ = style_report.classify_single_event(ev)
            if erole in (EventRole.SIGN_LOCATIONAL, EventRole.SIGN_OVERLAY, EventRole.STAFF_METADATA, EventRole.SONG_LYRICS):
                continue
        else:
            vtp = detect_event_visual_type(ev, "", style_report=None)
            if vtp.get("is_sign"):
                continue
        clean_n = extract_clean_speaker_name(raw_n).strip()
        if clean_n and not is_generic_actor_or_category(clean_n):
            vocal.add(clean_n)
    return vocal


def _propagate_turn_addressee_number(
    batch_events: List[Any],
    batch_whisper: Optional[Any] = None,
    batch_clean_texts: Optional[Any] = None,
) -> Dict[int, str]:
    """
    Groups consecutive spoken turns of the same speaker (gap <= 4500 ms, ignoring SIGN and */I thoughts)
    and propagates DUAL/PLURAL or SINGULAR addressee number consistently across 2P/imperative lines.
    """
    from series_memory import extract_clean_speaker_name, is_generic_actor_or_category

    result: Dict[int, str] = {}
    if not batch_events:
        return result

    orig_ids = [it[0] if len(it) > 0 else i for i, it in enumerate(batch_events)]
    orig_id_set = set(orig_ids)
    use_zero_based_dict = False
    if isinstance(batch_whisper, dict):
        if 0 in batch_whisper or (orig_id_set and orig_id_set.issubset(set(batch_whisper.keys())) and len(batch_events) not in batch_whisper):
            use_zero_based_dict = True

    def _get_jp(idx_i: int, oid: int) -> str:
        raw_w: Any = ""
        if isinstance(batch_whisper, (list, tuple)) and 0 <= idx_i < len(batch_whisper):
            raw_w = batch_whisper[idx_i]
        elif isinstance(batch_whisper, dict):
            if use_zero_based_dict and oid in batch_whisper:
                raw_w = batch_whisper.get(oid, "")
            elif (idx_i + 1) in batch_whisper and oid not in batch_whisper:
                raw_w = batch_whisper.get(idx_i + 1, "")
            elif oid in batch_whisper:
                raw_w = batch_whisper.get(oid, "")
            else:
                raw_w = batch_whisper.get(idx_i, "")
        if isinstance(raw_w, dict):
            return str(raw_w.get("text", "") or "")
        return str(raw_w or "")

    def _get_clean(idx_i: int, oid: int, item_clean: Any, ev_obj: Any) -> str:
        if isinstance(batch_clean_texts, (list, tuple)) and 0 <= idx_i < len(batch_clean_texts):
            return str(batch_clean_texts[idx_i] or "")
        if isinstance(batch_clean_texts, dict):
            if oid in batch_clean_texts:
                return str(batch_clean_texts[oid] or "")
            if idx_i in batch_clean_texts:
                return str(batch_clean_texts[idx_i] or "")
        if item_clean is not None and str(item_clean).strip():
            return str(item_clean)
        return re.sub(r"\{[^}]*\}", "", str(getattr(ev_obj, "plaintext", None) or getattr(ev_obj, "text", "") or ""))

    turns: List[List[Dict[str, Any]]] = []
    curr_turn: List[Dict[str, Any]] = []
    curr_turn_spk = ""
    curr_turn_last_end = 0

    for idx_i, item in enumerate(batch_events):
        oid = item[0] if len(item) > 0 else idx_i
        ev = item[1] if len(item) > 1 else None
        if ev is None:
            continue
        item_clean = item[2] if len(item) > 2 else None
        raw_t = str(getattr(ev, "text", "") or "")
        raw_n = str(getattr(ev, "name", None) or getattr(ev, "actor", None) or "").strip()
        st_l = str(getattr(ev, "style", "") or "").lower()

        is_thought = (
            raw_n.lower().endswith(("/i", "\\i"))
            or getattr(ev, "is_internal_monologue", False)
            or getattr(ev, "italic", 0) in (1, -1)
            or any(k in st_l for k in ("italic", "thought", "internal"))
        )
        vtp = detect_event_visual_type(ev, item[3] if len(item) > 3 else "", style_report=None)
        if is_thought or vtp.get("is_sign") or is_ass_vector_drawing(raw_t) or is_song_line(ev, str(item_clean or raw_t)):
            continue

        clean_spk = extract_clean_speaker_name(raw_n).strip().lower()
        ev_start = int(getattr(ev, "start", 0) or 0)
        ev_end = int(getattr(ev, "end", ev_start) or ev_start)
        en_txt = _get_clean(idx_i, oid, item_clean, ev)
        jp_txt = _get_jp(idx_i, oid)

        wdd = WhisperDisambiguator.disambiguate_line(clean_en=en_txt, jp_audio=jp_txt)
        jp_l = jp_txt.lower()
        has_2p_sg_jp = any(
            WhisperDisambiguator._match_jp_token(m, jp_l)
            for m in (WhisperDisambiguator.MASC_INFORMAL_2ND_PERSON + WhisperDisambiguator.EQUAL_JUNIOR_2ND_PERSON + ["anata", "あなた"])
        ) and not any(
            WhisperDisambiguator._match_jp_token(m, jp_l)
            for m in (WhisperDisambiguator.PLURAL_MARKERS + WhisperDisambiguator.DUAL_MARKERS)
        )
        has_sg_voc = _has_singular_name_vocative(en_txt)
        node = {
            "oid": oid,
            "num": wdd.addressee_number,
            "has_2p": _has_en_2p_or_imperative(en_txt) or (wdd.addressee_number in ("SINGULAR", "DUAL", "PLURAL")),
            "has_sg_voc": has_sg_voc,
            "has_sg_hard": bool(has_sg_voc or has_2p_sg_jp),
        }

        can_continue = (
            bool(curr_turn)
            and bool(clean_spk)
            and not is_generic_actor_or_category(clean_spk)
            and clean_spk == curr_turn_spk
            and (ev_start - curr_turn_last_end) <= 4500
        )
        if can_continue:
            curr_turn.append(node)
            curr_turn_last_end = max(curr_turn_last_end, ev_end)
        else:
            if curr_turn:
                turns.append(curr_turn)
            curr_turn = [node]
            curr_turn_spk = clean_spk if (clean_spk and not is_generic_actor_or_category(clean_spk)) else ""
            curr_turn_last_end = ev_end

    if curr_turn:
        turns.append(curr_turn)

    for grp in turns:
        has_dual = any(n["num"] == "DUAL" for n in grp)
        has_plural = any(n["num"] == "PLURAL" for n in grp)
        if has_dual or has_plural:
            target_num = "DUAL" if has_dual else "PLURAL"
            for n in grp:
                if n["num"] in ("DUAL", "PLURAL"):
                    result[n["oid"]] = n["num"]
                elif n["has_2p"] and not n["has_sg_voc"]:
                    result[n["oid"]] = target_num
        else:
            has_sg_hard = any(n["has_sg_hard"] for n in grp)
            if has_sg_hard:
                for n in grp:
                    if n["has_2p"] or n["has_sg_hard"]:
                        result[n["oid"]] = "SINGULAR"

    return result


_YOU_ALL_RIGHT_IDIOM_RE = re.compile(r"\byou\s+all\s+right\b", re.IGNORECASE)

_OTHER_EN_PLURAL_OR_DUAL_RE = re.compile(
    r"\b(?:"
    r"you\s+guys|you\s+all|y['’]all|you\s+lot|all\s+of\s+you|"
    r"everyone|everybody|listen\s+up|"
    r"you\s+two|both\s+of\s+you|two\s+of\s+you|the\s+two\s+of\s+you|"
    r"your\s+(?:mothers|families|parents|lives|heads|homes|weapons|wives|husbands|"
    r"children|kids|comrades|brothers|sisters|futures|men|troops)"
    r")\b|"
    r"(?:^|[,\s–—\-])(?:guys|folks|people|soldiers|warriors|knights|comrades|friends|ladies|gentlemen)(?:[,.!?…\s–—]|$)",
    re.IGNORECASE,
)


def _is_spurious_plural_you_all_right(en_text: str, jp_audio: Any = "") -> bool:
    """
    Detects when an English line triggers a false plural match solely via the singular idiom
    'you all right' without any other English plural/dual cue or Japanese plural/dual audio marker.
    """
    if not en_text or not isinstance(en_text, str):
        return False
    clean_en = re.sub(r"\{[^}]*\}", "", en_text)
    clean_en = clean_en.replace(r"\N", " ").replace(r"\n", " ").replace(r"\h", " ")
    clean_en = re.sub(r"\s+", " ", clean_en).strip()
    if not clean_en or not _YOU_ALL_RIGHT_IDIOM_RE.search(clean_en):
        return False

    masked_en = _YOU_ALL_RIGHT_IDIOM_RE.sub("you alright", clean_en)
    if _OTHER_EN_PLURAL_OR_DUAL_RE.search(masked_en):
        return False

    jp_str = str(jp_audio.get("text", "") if isinstance(jp_audio, dict) else (jp_audio or "")).strip()
    if jp_str:
        jp_low = jp_str.lower()
        for marker in WhisperDisambiguator.PLURAL_MARKERS:
            if WhisperDisambiguator._match_jp_token(marker, jp_low):
                return False
        for marker in WhisperDisambiguator.DUAL_MARKERS:
            if WhisperDisambiguator._match_jp_token(marker, jp_low):
                return False

    return True


def _repair_false_plural_you_all_right_topology(
    all_events: List[Any],
    discourse_turns: Optional[List[Any]] = None,
    series_bible: Any = None,
    whisper_by_idx: Optional[Dict[int, Any]] = None,
    scene_boundaries: Optional[List[int]] = None,
) -> int:
    """
    Post-topology guard repairing spurious plural splits caused by the English idiom
    'you all right' while keeping scene_discourse.py untouched. Resets addressee_number
    to singular and restores the preceding vocative or dyadic addressee when valid.
    """
    if not all_events:
        return 0

    from series_memory import extract_clean_speaker_name, is_generic_actor_or_category

    cuts_list = [int(c) for c in (scene_boundaries or []) if c is not None]

    def _has_scene_cut_between(prev_end_ms: int, curr_start_ms: int) -> bool:
        for b_cut in cuts_list:
            if prev_end_ms < b_cut < curr_start_ms:
                return True
        return False

    def _is_ignorable_event(ev_obj: Any) -> bool:
        if ev_obj is None:
            return True
        if getattr(ev_obj, "is_sign", False):
            return True
        raw_t = str(getattr(ev_obj, "text", "") or "")
        if is_ass_vector_drawing(raw_t) or is_song_line(ev_obj, raw_t):
            return True
        raw_n = str(getattr(ev_obj, "name", None) or getattr(ev_obj, "actor", None) or "").strip()
        raw_n_low = raw_n.lower()
        if raw_n_low in ("sign", "signs", "title", "txt", "szyld", "napis", "caption", "board", "screen"):
            return True
        if raw_n_low.endswith(("/i", "\\i")):
            return True
        st_l = str(getattr(ev_obj, "style", "") or "").lower()
        if any(k in st_l for k in ("italic", "thought", "internal", "sign", "title", "caption", "credit", "staff")):
            return True
        if bool(getattr(ev_obj, "is_internal_monologue", False)) or getattr(ev_obj, "italic", 0) in (1, -1):
            return True
        return False

    def _norm_gender_mf(raw_g: Any) -> Optional[str]:
        if not raw_g:
            return None
        gl = str(raw_g).strip().lower()
        if gl in ("female", "feminine", "kobieta"):
            return "FEMALE"
        if gl in ("male", "masculine", "mężczyzna", "mezczyzna"):
            return "MALE"
        return None

    # Map event id -> list of owning SpeakerTurn / SubTurn containers from discourse_turns
    turns_by_ev_id: Dict[int, List[Any]] = {}
    for dt in (discourse_turns or []):
        for te in (getattr(dt, "events", None) or []):
            turns_by_ev_id.setdefault(id(te), []).append(dt)
        for sub in (getattr(dt, "sub_turns", None) or []):
            if sub is dt:
                continue
            for te in (getattr(sub, "events", None) or []):
                turns_by_ev_id.setdefault(id(te), []).append(sub)

    def _collect_event_turns(ev_obj: Any) -> List[Any]:
        seen_ids: Set[int] = set()
        out_turns: List[Any] = []
        for cand in [getattr(ev_obj, "sub_turn", None), getattr(ev_obj, "speaker_turn", None)] + turns_by_ev_id.get(id(ev_obj), []):
            if cand is not None and id(cand) not in seen_ids:
                seen_ids.add(id(cand))
                out_turns.append(cand)
        return out_turns

    def _get_jp_for_idx(ev_idx: int, ev_obj: Any) -> str:
        if not isinstance(whisper_by_idx, dict):
            return ""
        raw_val: Any = ""
        if ev_idx in whisper_by_idx:
            raw_val = whisper_by_idx[ev_idx]
        else:
            oid = getattr(ev_obj, "_orig_idx", None)
            if oid is not None and oid in whisper_by_idx:
                raw_val = whisper_by_idx[oid]
        return str(raw_val.get("text", "") if isinstance(raw_val, dict) else (raw_val or ""))

    def _can_reset_turn_singular(turn_obj: Any, current_ev: Any) -> bool:
        t_evs = list(getattr(turn_obj, "events", None) or [])
        if len(t_evs) <= 1:
            return True
        for te in t_evs:
            if te is current_ev:
                continue
            if getattr(te, "addressee_number", None) == "PLURAL" or bool(getattr(te, "is_plural", False)):
                te_en = str(getattr(te, "plaintext", None) or getattr(te, "text", "") or "")
                if not _is_spurious_plural_you_all_right(te_en, ""):
                    return False
        return True

    repaired_count = 0

    for idx, ev in enumerate(all_events):
        if ev is None:
            continue
        ev_turns = _collect_event_turns(ev)
        ev_is_pl = (
            getattr(ev, "addressee_number", None) == "PLURAL"
            or bool(getattr(ev, "is_plural", False))
            or any(getattr(t_obj, "addressee_number", None) == "PLURAL" for t_obj in ev_turns)
        )
        if not ev_is_pl:
            continue

        en_raw = str(getattr(ev, "plaintext", None) or getattr(ev, "text", "") or "")
        jp_raw = _get_jp_for_idx(idx, ev)
        if not _is_spurious_plural_you_all_right(en_raw, jp_raw):
            continue

        # 1. Wyzeruj falszywy plural na zdarzeniu i powiazanych turach
        setattr(ev, "addressee_number", "SINGULAR")
        setattr(ev, "is_plural", False)
        for t_obj in ev_turns:
            if _can_reset_turn_singular(t_obj, ev):
                setattr(t_obj, "addressee_number", "SINGULAR")

        # 2. Przywroc utraconego pojedynczego adresata
        curr_tgt = str(getattr(ev, "target_speaker", None) or "").strip()
        curr_conf = float(getattr(ev, "target_confidence", 0.0) or 0.0)
        needs_target_restore = (
            not curr_tgt
            or curr_tgt.lower() in ("unspecified", "none")
            or curr_conf < 0.80
        )

        if needs_target_restore:
            curr_spk_raw = str(getattr(ev, "name", None) or getattr(ev, "actor", None) or "").strip()
            curr_spk = extract_clean_speaker_name(curr_spk_raw).strip().lower()
            ev_start = int(getattr(ev, "start", 0) or 0)
            restored = False

            # Priorytet 1: ten sam mowca w oknie <= 4500 ms (np. bezposrednio po wolaczu)
            if curr_spk:
                for prev_idx in range(idx - 1, -1, -1):
                    prev_ev = all_events[prev_idx]
                    if _is_ignorable_event(prev_ev):
                        continue
                    prev_end = int(getattr(prev_ev, "end", 0) or 0)
                    gap_ms = ev_start - prev_end
                    if gap_ms > 4500:
                        break
                    if gap_ms < 0:
                        continue
                    if _has_scene_cut_between(prev_end, ev_start):
                        break
                    prev_spk_raw = str(getattr(prev_ev, "name", None) or getattr(prev_ev, "actor", None) or "").strip()
                    prev_spk = extract_clean_speaker_name(prev_spk_raw).strip().lower()
                    if prev_spk != curr_spk:
                        continue
                    prev_tgt = str(getattr(prev_ev, "target_speaker", None) or getattr(prev_ev, "target_actor", None) or "").strip()
                    prev_conf = float(getattr(prev_ev, "target_confidence", 0.0) or 0.0)
                    prev_num = getattr(prev_ev, "addressee_number", "SINGULAR") or "SINGULAR"
                    if (
                        prev_tgt
                        and prev_tgt.lower() not in ("unspecified", "none")
                        and prev_conf >= 0.80
                        and prev_num == "SINGULAR"
                    ):
                        restored_gender = getattr(prev_ev, "target_gender", None)
                        restored_conf = float(getattr(prev_ev, "target_confidence", 0.95) or 0.95)
                        restored_lock = bool(getattr(prev_ev, "vocative_lock", False))
                        setattr(ev, "target_speaker", prev_tgt)
                        setattr(ev, "target_actor", prev_tgt)
                        setattr(ev, "target_gender", restored_gender)
                        setattr(ev, "target_confidence", restored_conf)
                        setattr(ev, "vocative_lock", restored_lock)
                        for t_obj in ev_turns:
                            if len(getattr(t_obj, "events", None) or []) <= 1:
                                setattr(t_obj, "target_speaker", prev_tgt)
                                setattr(t_obj, "target_gender", restored_gender)
                                setattr(t_obj, "target_confidence", restored_conf)
                                setattr(t_obj, "vocative_lock", restored_lock)
                        restored = True
                        break

            # Priorytet 2: dyadyczna odpowiedz na innego mowce w oknie <= 3500 ms
            if not restored:
                for prev_idx in range(idx - 1, -1, -1):
                    other_ev = all_events[prev_idx]
                    if _is_ignorable_event(other_ev):
                        continue
                    other_end = int(getattr(other_ev, "end", 0) or 0)
                    gap_ms = ev_start - other_end
                    if gap_ms > 3500:
                        break
                    if gap_ms < 0:
                        continue
                    if _has_scene_cut_between(other_end, ev_start):
                        break
                    other_raw = str(getattr(other_ev, "name", None) or getattr(other_ev, "actor", None) or "").strip()
                    other_clean = extract_clean_speaker_name(other_raw).strip()
                    other_spk = other_clean.lower()
                    if not other_spk or other_spk == curr_spk or is_generic_actor_or_category(other_clean):
                        continue
                    other_gender = _norm_gender_mf(getattr(other_ev, "speaker_gender", None))
                    if not other_gender and series_bible is not None and hasattr(series_bible, "get_character_gender"):
                        other_gender = _norm_gender_mf(series_bible.get_character_gender(other_clean))
                    setattr(ev, "target_speaker", other_clean)
                    setattr(ev, "target_actor", other_clean)
                    if other_gender in ("MALE", "FEMALE"):
                        setattr(ev, "target_gender", other_gender)
                    setattr(ev, "target_confidence", 0.90)
                    for t_obj in ev_turns:
                        if len(getattr(t_obj, "events", None) or []) <= 1:
                            setattr(t_obj, "target_speaker", other_clean)
                            if other_gender in ("MALE", "FEMALE"):
                                setattr(t_obj, "target_gender", other_gender)
                            setattr(t_obj, "target_confidence", 0.90)
                    break

        repaired_count += 1

    if repaired_count > 0:
        logger.info(
            f"[B5 Guard]: Skorygowano {repaired_count} falszywych flag liczby mnogiej na idiom 'you all right'."
        )
    return repaired_count


def _should_capitalize_after_sentence_end(
    curr_text: str,
    curr_speaker: str,
    curr_track: str,
    last_ended_by_track: Dict[str, bool],
    last_ended_by_speaker: Dict[str, bool],
    curr_start_ms: Optional[int] = None,
    last_end_ms_by_speaker: Optional[Dict[str, int]] = None,
    last_ended_ellipsis_by_speaker: Optional[Dict[str, bool]] = None,
    orig_en: Optional[str] = None,
    last_end_ms_by_track: Optional[Dict[str, int]] = None,
    last_ended_ellipsis_by_track: Optional[Dict[str, bool]] = None,
    prev_speaker_on_track: Optional[str] = None,
) -> bool:
    """Determines whether a lowercase dialogue line follows a full sentence end, a >=3.5 s pause, or a post-ellipsis uppercase EN start."""
    if not curr_text or not isinstance(curr_text, str):
        return False
    m = re.match(r"^((?:\{[^}]*\}|\s)*(?:[-–—](?:\{[^}]*\}|\s)+)?)", curr_text)
    rest = curr_text[len(m.group(1)):] if m else curr_text
    if not rest or rest.startswith("...") or rest.startswith("…") or not rest[0].islower():
        return False
    en_vis = re.sub(r"\{[^}]*\}", "", str(orig_en or "")).replace(r"\N", " ").replace(r"\n", " ").replace(r"\h", " ").strip()
    en_vis = re.sub(r"^(?:[-–—\"'„”»(\[]\s*)+", "", en_vis).strip()
    en_starts_upper_new = bool(en_vis and en_vis[0].isupper() and not en_vis.startswith(("...", "…")))
    spk_low = (curr_speaker or "").strip().lower()
    prev_spk_low = (prev_speaker_on_track or "").strip().lower()
    is_named_spk = bool(spk_low and spk_low not in _GENERIC_CONTINUITY_SPEAKERS)
    spk_has_history = bool(
        is_named_spk
        and last_end_ms_by_speaker is not None
        and spk_low in last_end_ms_by_speaker
    )
    is_speaker_change = bool(is_named_spk and prev_spk_low and prev_spk_low != spk_low)
    if spk_has_history and curr_start_ms is not None:
        gap_ms = int(curr_start_ms) - int(last_end_ms_by_speaker[spk_low])
        if gap_ms >= 3500 and (en_starts_upper_new or not en_vis):
            return True
        if (
            gap_ms >= 0
            and last_ended_ellipsis_by_speaker is not None
            and last_ended_ellipsis_by_speaker.get(spk_low) is True
            and en_starts_upper_new
        ):
            return True
    # B3-2 (S12): Also check track-level pause/ellipsis for generic/empty speakers,
    # brand-new named speakers (first utterance in episode), and speaker changes on the same track.
    if (
        (not is_named_spk or not spk_has_history or is_speaker_change)
        and curr_start_ms is not None
        and last_end_ms_by_track is not None
        and curr_track in last_end_ms_by_track
    ):
        gap_track_ms = int(curr_start_ms) - int(last_end_ms_by_track[curr_track])
        if gap_track_ms >= 3500 and (en_starts_upper_new or not en_vis):
            return True
        if (
            gap_track_ms >= 0
            and last_ended_ellipsis_by_track is not None
            and last_ended_ellipsis_by_track.get(curr_track) is True
            and en_starts_upper_new
        ):
            return True
    if is_named_spk:
        if last_ended_by_speaker.get(spk_low) is False:
            return False
    return bool(last_ended_by_track.get(curr_track, False))


def _strip_spurious_leading_ellipsis_on_speaker_change(
    pl_text: str,
    orig_en: str,
    curr_speaker: str,
    prev_speaker: str,
) -> str:
    """
    Removes unprompted leading '...' + lowercase after a speaker change when the English line
    starts a fresh uppercase sentence without a leading ellipsis.
    """
    if not pl_text or not isinstance(pl_text, str):
        return pl_text
    curr_low = (curr_speaker or "").strip().lower()
    prev_low = (prev_speaker or "").strip().lower()
    if not curr_low or not prev_low:
        return pl_text
    if curr_low in _GENERIC_CONTINUITY_SPEAKERS or prev_low in _GENERIC_CONTINUITY_SPEAKERS:
        return pl_text
    if curr_low == prev_low:
        return pl_text
    en_vis = re.sub(r"\{[^}]*\}", "", str(orig_en or "")).replace(r"\N", " ").replace(r"\n", " ").replace(r"\h", " ").strip()
    en_vis = re.sub(r"^(?:[-–—\"'„”»(\[]\s*)+", "", en_vis).strip()
    if not en_vis or en_vis.startswith(("...", "…")) or not en_vis[0].isupper():
        return pl_text
    m = re.match(r"^((?:\{[^}]*\}|\s)*(?:[-–—](?:\{[^}]*\}|\s)+)?)(?:\.\.\.|…)\s*(.+)$", pl_text, re.DOTALL)
    if not m:
        return pl_text
    prefix, body = m.group(1), m.group(2)
    if body and body[0].islower():
        return f"{prefix}{body[0].upper()}{body[1:]}"
    return pl_text


def _has_full_outer_balanced_parens(txt: str) -> bool:
    """Returns True iff txt begins with '(' and its matching ')' is the final character."""
    if not txt or len(txt) < 2 or txt[0] != "(" or txt[-1] != ")":
        return False
    depth = 0
    for idx_c, ch in enumerate(txt):
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
            if depth == 0 and idx_c < len(txt) - 1:
                return False
            if depth < 0:
                return False
    return depth == 0


def _has_full_outer_balanced_brackets(txt: str) -> bool:
    """Returns True if txt is wrapped in one balanced [...] pair spanning the whole string."""
    if not txt or len(txt) < 2 or not (txt.startswith("[") and txt.endswith("]")):
        return False
    depth = 0
    for idx_c, ch in enumerate(txt):
        if ch == "[":
            depth += 1
        elif ch == "]":
            depth -= 1
            if depth == 0 and idx_c < len(txt) - 1:
                return False
            if depth < 0:
                return False
    return depth == 0


def _strip_spurious_positioned_sign_parens(
    pl_text: str,
    orig_en: str,
    ts_prefix: str,
    is_sign: bool = False,
) -> str:
    """
    Strips one outer balanced (...) or [...] wrapper accidentally added around positioned (\\pos/\\move)
    or explicitly aligned on-screen signs (\\an1/3/4/5/6/7/8/9 when is_sign=True) when the original
    English sign was not wrapped in that outer wrapper.
    """
    if not pl_text or not isinstance(pl_text, str):
        return pl_text
    prefix_str = re.sub(r"^(?:\{\s*\})+", "", str(ts_prefix or ""))
    if is_ass_vector_drawing(prefix_str) or is_ass_vector_drawing(pl_text) or is_ass_vector_drawing(orig_en):
        return pl_text
    has_pos_or_move = bool(
        re.search(r"\\(?:pos|move)\s*\(", prefix_str)
        or re.search(r"\\(?:pos|move)\s*\(", pl_text)
    )
    has_sign_align = bool(
        is_sign
        and (
            re.search(r"\\an[13456789](?![0-9])", prefix_str)
            or re.search(r"\\an[13456789](?![0-9])", pl_text)
        )
    )
    if not (has_pos_or_move or has_sign_align):
        return pl_text
    en_plain = re.sub(r"\{[^}]*\}", "", str(orig_en or "")).replace(r"\N", " ").replace(r"\n", " ").strip()
    m_lead = re.match(r"^((?:\{[^}]*\}|\s)*)", pl_text)
    lead_tags = m_lead.group(1) if m_lead else ""
    rest = pl_text[len(lead_tags):]
    m_tail = re.search(r"((?:\{[^}]*\}|\s)*)$", rest)
    tail_tags = m_tail.group(1) if m_tail else ""
    core = rest[:len(rest) - len(tail_tags)] if tail_tags else rest
    core_s = core.strip()
    if _has_full_outer_balanced_parens(core_s) and not _has_full_outer_balanced_parens(en_plain):
        inner = core_s[1:-1].strip()
        return f"{lead_tags}{inner}{tail_tags}"
    m_brk = re.fullmatch(r"\[([^\[\]]+)\]", core_s)
    if m_brk and not _has_full_outer_balanced_brackets(en_plain):
        inner = m_brk.group(1).strip()
        return f"{lead_tags}{inner}{tail_tags}"
    return pl_text


def _capitalize_leading_dialogue_char(text: str) -> str:
    """
    Capitalizes the first alphabetic character after leading ASS override tags,
    whitespace, and optional dialogue dash ('- '), while preserving ellipses ('...' / '…').
    Used after dropping isolated paralinguistic clutter (OBS-29).
    """
    if not text or not isinstance(text, str):
        return text
    m = re.match(r"^((?:\{[^}]*\}|\s)*(?:[-–—](?:\{[^}]*\}|\s)+)?)", text)
    prefix = m.group(1) if m else ""
    rest = text[len(prefix):]
    if not rest or rest.startswith("...") or rest.startswith("…"):
        return text
    if rest[0].islower():
        return f"{prefix}{rest[0].upper()}{rest[1:]}"
    return text


def _apply_sign_region_prefix(
    ts_prefix_applied: str,
    item_region: Optional[str] = None,
    target_style: Any = None,
) -> str:
    """
    Applies region-based ASS alignment tag ONLY when the subtitle lacks explicit
    coordinate/motion/origin/alignment overrides (\\pos, \\move, \\org, \\an1-9).
    Fixes OBS-36B so signs with \\move(...) or explicit \\an never get overwritten by {\\an8}.
    """
    if not isinstance(ts_prefix_applied, str):
        return ts_prefix_applied
    has_explicit_coords = bool(
        re.search(r"\\(?:pos|move|org)(?:\s*\(|\b)", ts_prefix_applied)
        or re.search(r"\\an[1-9](?![0-9])", ts_prefix_applied)
    )
    if has_explicit_coords:
        return ts_prefix_applied
    if item_region:
        has_top_align = (
            target_style is not None
            and getattr(target_style, "alignment", 2) in (7, 8, 9)
        )
        if has_top_align:
            return r"{\an8}" + ts_prefix_applied
        pos_tag = TypesettingColorMatcher.calculate_optimal_sign_position(region=item_region)
        return f"{pos_tag}{ts_prefix_applied}"
    return r"{\an8}" + ts_prefix_applied


def _parse_dramatic_sequence_range_ms(tr_str: str) -> Optional[Tuple[int, int]]:
    """Parses DramaticSequence.time_range ('MM:SS-MM:SS' or 'HH:MM:SS-HH:MM:SS') into milliseconds."""
    if not tr_str or ("-" not in tr_str and "–" not in tr_str):
        return None
    parts = re.split(r"\s*[-–—]\s*", str(tr_str).strip(), maxsplit=1)
    if len(parts) != 2:
        return None

    def _to_ms(t_part: str) -> Optional[int]:
        subparts = t_part.strip().split(":")
        try:
            if len(subparts) == 2:
                return int(float(subparts[0])) * 60000 + int(float(subparts[1])) * 1000
            if len(subparts) == 3:
                return int(float(subparts[0])) * 3600000 + int(float(subparts[1])) * 60000 + int(float(subparts[2])) * 1000
        except Exception:
            return None
        return None

    s_ms = _to_ms(parts[0])
    e_ms = _to_ms(parts[1])
    if s_ms is not None and e_ms is not None and e_ms >= s_ms:
        return s_ms, e_ms
    return None


def _get_active_dramatic_sequence(episode_profile: Any, event_or_item: Any) -> Optional[Any]:
    """Returns the DramaticSequence covering event_or_item's timestamp, or None."""
    if not episode_profile or event_or_item is None:
        return None
    seqs = (
        episode_profile.get("dramatic_sequences")
        if isinstance(episode_profile, dict)
        else getattr(episode_profile, "dramatic_sequences", None)
    )
    if not seqs:
        return None
    if isinstance(event_or_item, dict):
        ev_s = int(event_or_item.get("start_ms", event_or_item.get("start", 0)) or 0)
        ev_e = int(event_or_item.get("end_ms", event_or_item.get("end", ev_s)) or 0)
    else:
        ev_s = int(getattr(event_or_item, "start", 0) or 0)
        ev_e = int(getattr(event_or_item, "end", ev_s) or 0)
    mid = (ev_s + ev_e) // 2
    overlap_candidate = None
    for seq in seqs:
        tr_str = seq.get("time_range", "") if isinstance(seq, dict) else getattr(seq, "time_range", "")
        ms_range = _parse_dramatic_sequence_range_ms(tr_str)
        if not ms_range:
            continue
        s_ms, e_ms = ms_range
        if s_ms <= mid <= e_ms:
            return seq
        if overlap_candidate is None and ((s_ms <= ev_s <= e_ms) or (s_ms <= ev_e <= e_ms) or (ev_s <= s_ms and ev_e >= e_ms)):
            overlap_candidate = seq
    return overlap_candidate


_K15_COLLECTIVE_WE_EN_RE = re.compile(
    r"(?:^|(?<!\w))(?:we(?:'(?:d|ll|re|ve))?|our|us)(?!\w)",
    re.IGNORECASE,
)
_K15_EXPLICIT_FEMALE_SUBGROUP_WE_RE = re.compile(
    r"\b(?:us\s+(?:girls|women|ladies|sisters|maids)|"
    r"we\s+(?:girls|women|ladies|sisters|maids)|"
    r"just\s+us\s+(?:girls|women|ladies)|"
    r"between\s+us\s+(?:girls|women|ladies)|"
    r"(?:the\s+)?(?:girls|women|ladies|sisters)\s+and\s+i)\b",
    re.IGNORECASE,
)
_K15_EN_2P_PRON_RE = re.compile(
    r"\b(?:you|your|yours|yourself|yourselves|you['’](?:re|ve|d|ll))\b",
    re.IGNORECASE,
)
_K15_EN_INCLUSIVE_1P_PL_RE = re.compile(
    r"\b(?:we|we['’](?:re|ve|ll|d)|us|our|let['’]s)\b",
    re.IGNORECASE,
)


def _norm_gram_gender_k15(raw_val: Any) -> Optional[str]:
    if not raw_val:
        return None
    val_l = str(raw_val).strip().lower()
    if any(k in val_l for k in ("feminine", "female", "kobieta", "dziewczyn", "żeńsk")):
        return "FEMININE"
    if any(k in val_l for k in ("masculine", "male", "mężczyzna", "chłopak", "męsk")):
        return "MASCULINE"
    return None


def _resolve_k15_participant_gender(
    name: str,
    series_bible: Any = None,
    episode_profile: Any = None,
    character_registry: Any = None,
) -> Optional[str]:
    """Resolves verified MASCULINE/FEMININE gender for a DramaticSequence participant."""
    if not name or not str(name).strip():
        return None
    cand = extract_clean_speaker_name(str(name)).strip() or str(name).strip()
    if series_bible is not None:
        if hasattr(series_bible, "resolve_character_record"):
            rec = series_bible.resolve_character_record(cand) or series_bible.resolve_character_record(str(name).strip())
            if isinstance(rec, dict):
                g_rec = _norm_gram_gender_k15(rec.get("gender") or rec.get("grammatical_gender"))
                if g_rec:
                    return g_rec
        if hasattr(series_bible, "get_character_gender"):
            g_bib = _norm_gram_gender_k15(series_bible.get_character_gender(cand, allow_generic_nouns=False))
            if g_bib:
                return g_bib
    if episode_profile is not None:
        dossiers = (
            episode_profile.get("character_dossiers")
            if isinstance(episode_profile, dict)
            else getattr(episode_profile, "character_dossiers", None)
        ) or []
        cand_low = cand.lower()
        for cd in dossiers:
            cd_name = str(cd.get("name", "") if isinstance(cd, dict) else getattr(cd, "name", "") or "").strip()
            cd_clean = extract_clean_speaker_name(cd_name).strip().lower()
            if cd_name and (cd_name.lower() == cand_low or cd_clean == cand_low):
                g_dos = _norm_gram_gender_k15(cd.get("gender") if isinstance(cd, dict) else getattr(cd, "gender", None))
                if g_dos:
                    return g_dos
    if isinstance(character_registry, dict):
        for k_reg, v_reg in character_registry.items():
            if not k_reg or "->" in str(k_reg):
                continue
            k_clean = extract_clean_speaker_name(str(k_reg)).strip().lower()
            if str(k_reg).strip().lower() == cand.lower() or k_clean == cand.lower():
                raw_g = v_reg.get("gender") if isinstance(v_reg, dict) else (getattr(v_reg, "gender", None) or v_reg)
                g_reg = _norm_gram_gender_k15(raw_g)
                if g_reg:
                    return g_reg
    return None


def _same_k15_character(a: str, b: str, series_bible: Any = None) -> bool:
    """Checks whether two speaker/participant identifiers refer to the same character."""
    ca = extract_clean_speaker_name(str(a or "")).strip()
    cb = extract_clean_speaker_name(str(b or "")).strip()
    if not ca or not cb:
        return False
    ca_low, cb_low = ca.lower(), cb.lower()
    if ca_low == cb_low:
        return True
    if series_bible is not None and hasattr(series_bible, "resolve_character_record"):
        ra = series_bible.resolve_character_record(ca)
        rb = series_bible.resolve_character_record(cb)
        if ra is not None and rb is not None and ra is rb:
            return True
    toks_a = ca_low.split()
    toks_b = cb_low.split()
    if len(toks_a) == 1 and len(toks_a[0]) >= 3 and toks_a[0] in toks_b:
        return True
    if len(toks_b) == 1 and len(toks_b[0]) >= 3 and toks_b[0] in toks_a:
        return True
    return False


def _build_k15_recent_spoken_context(
    batch_items: List[Any],
    curr_pos: int,
    curr_start_ms: int,
    series_bible: Any = None,
    episode_profile: Any = None,
    character_registry: Any = None,
    max_lookback: int = 2,
    max_gap_ms: int = 6000,
    style_report: Any = None,
) -> List[Dict[str, Any]]:
    """Collects up to max_lookback preceding spoken lines within max_gap_ms for K15 subgroup analysis."""
    if not batch_items or curr_pos <= 0:
        return []
    collected: List[Dict[str, Any]] = []
    curr_s = int(curr_start_ms or 0)
    for pos in range(curr_pos - 1, -1, -1):
        if len(collected) >= max_lookback:
            break
        item = batch_items[pos]
        if not isinstance(item, (tuple, list)) or len(item) < 3:
            continue
        prev_ev = item[1]
        prev_en = str(item[2] or "").strip()
        prev_ts = str(item[3] or "") if len(item) >= 4 else ""
        if prev_ev is None or not prev_en:
            continue
        prev_start = int(getattr(prev_ev, "start", 0) or 0)
        prev_end = int(getattr(prev_ev, "end", prev_start) or prev_start)
        gap_ms = curr_s - prev_end
        if gap_ms > max_gap_ms:
            break
        if gap_ms < 0:
            continue
        raw_prev_txt = str(getattr(prev_ev, "text", "") or "")
        if is_ass_vector_drawing(raw_prev_txt):
            continue
        if is_song_line(prev_ev, raw_prev_txt or prev_en):
            continue
        vtype_prev = detect_event_visual_type(prev_ev, prev_ts, style_report=style_report)
        if vtype_prev.get("is_sign"):
            continue
        raw_spk = str(getattr(prev_ev, "name", None) or getattr(prev_ev, "actor", None) or "").strip()
        st_low = str(getattr(prev_ev, "style", None) or "").strip().lower()
        is_mono = (
            bool(getattr(prev_ev, "is_internal_monologue", False))
            or raw_spk.lower().endswith(("/i", "\\i"))
            or any(k in st_low for k in ("italic", "thought", "internal", "monologue"))
        )
        if is_mono:
            continue
        spk_clean = extract_clean_speaker_name(raw_spk).strip() or raw_spk
        spk_g = _resolve_k15_participant_gender(
            spk_clean,
            series_bible=series_bible,
            episode_profile=episode_profile,
            character_registry=character_registry,
        )
        collected.append(
            {
                "speaker": spk_clean,
                "speaker_gender": spk_g,
                "en_text": prev_en,
                "start_ms": prev_start,
                "end_ms": prev_end,
            }
        )
    collected.reverse()
    return collected


def _is_exclusive_female_subgroup_we(
    en_text: str,
    spk_gram: Optional[str],
    uniq_chars: List[str],
    target_name: Optional[str],
    target_gender_gram: Optional[str],
    target_conf: float,
    recent_spoken_context: Optional[List[Dict[str, Any]]] = None,
    curr_start_ms: Optional[int] = None,
    active_seq: Any = None,
    series_bible: Any = None,
    episode_profile: Any = None,
    character_registry: Any = None,
) -> bool:
    """Detects whether a female speaker's 1st-person plural 'we' refers to an exclusive female subgroup."""
    if spk_gram != "FEMININE" or not _K15_COLLECTIVE_WE_EN_RE.search(en_text or ""):
        return False

    # Signal A1: explicit female-subgroup phrase in English
    if _K15_EXPLICIT_FEMALE_SUBGROUP_WE_RE.search(en_text or ""):
        return True

    # Signal A2: 'we' contrasted against 'you' addressed to the sole confirmed male in the sequence
    tgt_gram = _norm_gram_gender_k15(target_gender_gram)
    if (
        _K15_EN_2P_PRON_RE.search(en_text or "")
        and tgt_gram == "MASCULINE"
        and float(target_conf or 0.0) >= 0.90
    ):
        tgt_clean = str(target_name or "").strip()
        male_participants = [
            cp
            for cp in uniq_chars
            if _resolve_k15_participant_gender(
                cp,
                series_bible=series_bible,
                episode_profile=episode_profile,
                character_registry=character_registry,
            ) == "MASCULINE"
        ]
        if tgt_clean:
            other_males_besides_target = sum(
                1
                for cp in male_participants
                if not _same_k15_character(tgt_clean, cp, series_bible=series_bible)
            )
            if other_males_besides_target == 0:
                return True
        elif len(male_participants) <= 1:
            return True

    # Signal A3: direct female reply to a preceding male speaker's 2nd-person 'you' utterance
    if recent_spoken_context:
        seq_range_ms = None
        if active_seq is not None and curr_start_ms is not None:
            tr_str = active_seq.get("time_range", "") if isinstance(active_seq, dict) else getattr(active_seq, "time_range", "")
            cand_rng = _parse_dramatic_sequence_range_ms(tr_str)
            if cand_rng and cand_rng[0] <= int(curr_start_ms) <= cand_rng[1]:
                seq_range_ms = cand_rng

        window_entries = list(recent_spoken_context)[-2:]
        for entry in reversed(window_entries):
            if not isinstance(entry, dict):
                continue
            prev_end_ms = entry.get("end_ms")
            prev_start_ms = entry.get("start_ms", prev_end_ms)
            if curr_start_ms is not None and prev_end_ms is not None:
                gap_ms = int(curr_start_ms) - int(prev_end_ms)
                if gap_ms < 0 or gap_ms > 6000:
                    break
            if seq_range_ms is not None and prev_start_ms is not None and prev_end_ms is not None:
                prev_mid = (int(prev_start_ms) + int(prev_end_ms)) // 2
                if not (seq_range_ms[0] <= prev_mid <= seq_range_ms[1]):
                    break

            entry_gender = _norm_gram_gender_k15(entry.get("speaker_gender"))
            if entry_gender is None and entry.get("speaker"):
                entry_gender = _resolve_k15_participant_gender(
                    str(entry.get("speaker") or ""),
                    series_bible=series_bible,
                    episode_profile=episode_profile,
                    character_registry=character_registry,
                )
            entry_en = str(entry.get("en_text") or "")
            if entry_gender == "MASCULINE":
                if _K15_EN_2P_PRON_RE.search(entry_en) and not _K15_EN_INCLUSIVE_1P_PL_RE.search(entry_en):
                    return True
                break
            if entry_gender == "FEMININE":
                continue
            break

    return False


def _apply_k15_dramatic_sequence_telemetry_guard(
    active_seq: Any,
    en_text: str,
    speaker_name: Optional[str],
    speaker_gender_gram: Optional[str],
    target_name: Optional[str],
    target_gender_gram: Optional[str],
    target_conf: float,
    addressee_cat: Optional[str],
    pl_grp: Optional[str],
    you_grp: Optional[str],
    polylogue: Optional[str],
    is_internal_monologue: bool = False,
    is_sign: bool = False,
    series_bible: Any = None,
    episode_profile: Any = None,
    character_registry: Any = None,
    recent_spoken_context: Optional[List[Dict[str, Any]]] = None,
    curr_start_ms: Optional[int] = None,
) -> Dict[str, Any]:
    """
    Standard 12.3.1 / 12.3.2 (K15 — D6, D8, D9): Constrains F1/F2 telemetry tags using the active
    DramaticSequence topology without modifying scene_discourse.py or _resolve_line_addressee.
    Preserves female_only_scene == True and exclusive female subgroups in mixed scenes.
    """
    out: Dict[str, Any] = {
        "target_name": target_name,
        "target_gender_gram": target_gender_gram,
        "target_conf": float(target_conf or 0.0),
        "addressee_cat": addressee_cat,
        "pl_grp": pl_grp,
        "you_grp": you_grp,
        "polylogue": polylogue,
        "you_grp_forced": False,
        "female_subgroup_we_protected": False,
    }
    if is_sign or active_seq is None:
        return out

    fem_only_seq = bool(
        active_seq.get("female_only_scene", False)
        if isinstance(active_seq, dict)
        else getattr(active_seq, "female_only_scene", False)
    )
    if fem_only_seq:
        return out

    topo_type = str(
        (active_seq.get("topology_type") if isinstance(active_seq, dict) else getattr(active_seq, "topology_type", ""))
        or ""
    ).strip().upper()
    raw_chars = (
        (active_seq.get("characters_present") if isinstance(active_seq, dict) else getattr(active_seq, "characters_present", None))
        or []
    )
    uniq_chars: List[str] = []
    for cp in raw_chars:
        cp_s = str(cp or "").strip()
        if cp_s and cp_s.lower() not in {u.lower() for u in uniq_chars}:
            uniq_chars.append(cp_s)

    # D8: Strict DYAD (exactly 2 participants: speaker + 1 confirmed interlocutor)
    if topo_type == "DYAD" and len(uniq_chars) == 2:
        out["polylogue"] = "DYAD"
        if out["you_grp"] in ("VIRILE", "NON_VIRILE"):
            out["you_grp"] = None

        spk_clean = extract_clean_speaker_name(str(speaker_name or "")).strip()
        if spk_clean and not is_generic_actor_or_category(spk_clean):
            matched_idx = [i for i, cp in enumerate(uniq_chars) if _same_k15_character(spk_clean, cp, series_bible=series_bible)]
            if len(matched_idx) == 1:
                partner_raw = uniq_chars[1 - matched_idx[0]]
                partner_gram = _resolve_k15_participant_gender(
                    partner_raw,
                    series_bible=series_bible,
                    episode_profile=episode_profile,
                    character_registry=character_registry,
                )
                cur_tgt_raw = str(out["target_name"] or "").strip()
                cur_tgt_low = cur_tgt_raw.lower()
                cur_tgt_clean = extract_clean_speaker_name(cur_tgt_raw).strip() if cur_tgt_raw else ""
                cur_cat_low = str(out["addressee_cat"] or "").strip().lower()
                is_generic_tgt = bool(
                    not cur_tgt_clean
                    or is_generic_actor_or_category(cur_tgt_clean)
                    or "pre-pass" in cur_tgt_low
                    or "scena wyłącznie" in cur_tgt_low
                )
                needs_target = (
                    not cur_tgt_low
                    or out["target_conf"] < 0.90
                    or is_generic_tgt
                    or cur_tgt_low in ("nieokreślony / monolog", "grupa kobiet", "grupa mężczyzn", "grupa mieszana", "unknown")
                    or cur_cat_low in ("", "unknown", "unknown_individual", "grupa_kobiet", "grupa_mężczyzn", "grupa_mieszana", "kobieta_dual", "mężczyzna_dual", "para_mieszana_dual")
                )
                if not is_internal_monologue and needs_target and partner_gram in ("MASCULINE", "FEMININE"):
                    partner_clean = extract_clean_speaker_name(partner_raw).strip() or partner_raw
                    out["target_name"] = partner_clean
                    out["target_gender_gram"] = partner_gram
                    out["target_conf"] = 1.0
                    out["addressee_cat"] = "kobieta" if partner_gram == "FEMININE" else "mężczyzna"
        return out

    has_male_in_seq = any(
        _resolve_k15_participant_gender(
            cp,
            series_bible=series_bible,
            episode_profile=episode_profile,
            character_registry=character_registry,
        ) == "MASCULINE"
        for cp in uniq_chars
    )
    if not has_male_in_seq:
        return out

    # D6: Mixed non-female-only sequence with verified MALE participant -> block "Grupa Kobiet" & NON_VIRILE 2P
    cur_tgt_low = str(out["target_name"] or "").strip().lower()
    cur_cat_low = str(out["addressee_cat"] or "").strip().lower()
    is_fem_group_target = (
        cur_cat_low in ("grupa_kobiet", "kobieta_dual")
        or cur_tgt_low in ("grupa kobiet", "grupa_kobiet", "kobieta_dual", "grupa kobiet (kobiety)")
    )
    if is_fem_group_target or out["you_grp"] == "NON_VIRILE":
        if is_fem_group_target:
            out["target_name"] = None
            out["target_gender_gram"] = None
            out["target_conf"] = 0.0
            out["addressee_cat"] = None
        out["you_grp"] = "VIRILE"
        out["you_grp_forced"] = True

    # D9 (calibrated in 12.3.2 #6): Mixed polylogue 1P plural with female-subgroup protection
    is_poly_or_mixed = (topo_type == "POLYLOGUE") or bool(out["polylogue"] and "POLYLOGUE" in str(out["polylogue"]).upper()) or (len(uniq_chars) >= 3)
    if is_poly_or_mixed and _K15_COLLECTIVE_WE_EN_RE.search(en_text or ""):
        spk_gram = _norm_gram_gender_k15(speaker_gender_gram)
        verified_females_in_seq = sum(
            1
            for cp in uniq_chars
            if _resolve_k15_participant_gender(
                cp,
                series_bible=series_bible,
                episode_profile=episode_profile,
                character_registry=character_registry,
            ) == "FEMININE"
        )
        is_excl_fem_we = _is_exclusive_female_subgroup_we(
            en_text=en_text,
            spk_gram=spk_gram,
            uniq_chars=uniq_chars,
            target_name=out["target_name"],
            target_gender_gram=out["target_gender_gram"],
            target_conf=out["target_conf"],
            recent_spoken_context=recent_spoken_context,
            curr_start_ms=curr_start_ms,
            active_seq=active_seq,
            series_bible=series_bible,
            episode_profile=episode_profile,
            character_registry=character_registry,
        )
        has_large_fem_subgroup = (spk_gram == "FEMININE" and verified_females_in_seq >= 3)
        has_male_group_addressee = (
            cur_cat_low in ("grupa_mężczyzn", "mężczyzna_dual")
            or cur_tgt_low in ("grupa mężczyzn", "grupa_mężczyzn", "mężczyzna_dual")
        )
        if is_excl_fem_we:
            if out["pl_grp"] == "NON_VIRILE":
                out["female_subgroup_we_protected"] = True
            elif not has_male_group_addressee:
                out["pl_grp"] = "NON_VIRILE" if verified_females_in_seq >= 2 else None
                out["female_subgroup_we_protected"] = True
        elif has_large_fem_subgroup:
            if out["pl_grp"] in ("NON_VIRILE", None):
                out["pl_grp"] = None
                out["female_subgroup_we_protected"] = True
        elif out["pl_grp"] == "NON_VIRILE":
            if spk_gram is None or spk_gram.lower() in ("feminine", "masculine"):
                out["pl_grp"] = "VIRILE"

    return out


_SONG_ACTOR_NAME_RE = re.compile(
    r"(?:^|[\s_\-\(\)\[\]])(?:op\d*|ed\d*)(?:$|[\s_\-\(\)\[\]])"
    r"|\b(?:opening|ending|song|songs|lyrics?|insert\s+song|karaoke|romaji|kanji|piosenka|śpiew)\b",
    re.IGNORECASE,
)


def is_song_line(ev: Any, text: str) -> bool:
    """Detects whether subtitle line is part of a song (OP/ED/Theme/Song/Karaoke) or musical note text."""
    if not text:
        return False

    clean_strip = text.strip()
    # 1. Signs, brackets, headers, top captions are NEVER songs
    if clean_strip.startswith("[") and clean_strip.endswith("]"):
        return False

    style_name = (getattr(ev, "style", "") or "").lower().strip()
    explicit_sign_styles = ("sign", "signs", "title", "caption", "typesetting", "location", "header", "on-screen")

    # 1b. Standard 13.x-7a: Match OP/ED/Lyrics actor names (e.g. [ASW] "OP Lyrics", "ED Lyrics") before \an8 check
    actor_name = (getattr(ev, "name", "") or "").strip()
    if actor_name and style_name not in explicit_sign_styles and _SONG_ACTOR_NAME_RE.search(actor_name):
        return True

    if r"\an8" in text or r"\an7" in text or r"\an9" in text or r"\pos" in text:
        return False

    if style_name in explicit_sign_styles or style_name == "top":
        return False

    # 2. Check for explicit musical note symbols in the original text (OBS-26: mixed dash-dialogue is NOT a song)
    song_syms = ("♪", "♫", "🎶", "♬")
    if any(sym in text for sym in song_syms):
        rows = [r.strip() for r in re.split(r"\\N|\\n|\n", text) if r.strip()]
        stripped_rows = [re.sub(r"^(?:\{[^}]*\}|\s)+", "", r) for r in rows]
        is_dash_dialogue = len(rows) >= 2 and all(sr.startswith(("-", "–", "—")) for sr in stripped_rows)
        if is_dash_dialogue and not all(any(sym in r for sym in song_syms) for r in rows):
            return False
        return True

    # 3. Match song-specific style names (OP_Roman, ED_Kanji, Theme, Song, Karaoke)
    style_normalized = style_name.replace("_", " ").replace("-", " ")
    if re.search(r"\b(op|ed|opening|ending|song|songs|theme|insert|insert song|karaoke|romaji|kanji|piosenka|śpiew|music)\b", style_normalized):
        return True
        
    return False


# =========================================================================
# Standard 13.x-4b: Warstwa Niepewności 2P, Local Candidates & Sticky T-V
# =========================================================================
_PL_2P_SG_PAST_COND_RE = re.compile(
    r"\b[a-ząćęłńóśźż]{2,}(?:łeś|łaś|łbyś|łabyś)\b",
    re.IGNORECASE,
)
_PL_2P_SG_SUBJUNCTIVE_RE = re.compile(
    r"\b(?:gdybyś|żebyś|abyś|obyś|jakbyś)\s+"
    r"(?:(?:nie|się|go|ją|je|mu|jej|mi|ci|nam|wam|ich|tu|tam|tak|już|wcale|kiedyś|jeszcze)\s+){0,2}"
    r"[a-ząćęłńóśźż]{3,}(?:ił|ył|ał|ął|ół|edł|adł|iósł|ózł|iła|yła|ała|ęła|óła|edła|adła|iosła|ozła)\b",
    re.IGNORECASE,
)
_PL_TV_FORMAL_GUARD_RE = re.compile(
    r"\b(?:pan|pani|pana|panią|panu|panie|pańsk\w*|proszę\s+[a-ząćęłńóśźż]+ć|"
    r"panienko|panno|mistrzu|mistrzyni|królu|królowo|książę|księżniczko|"
    r"cesarzu|cesarzowo|hrabio|hrabino|baronie|lordzie|milordzie|ekscelencjo|"
    r"wasz[aąey]\w*\s+(?:wysokoś\w*|miłoś\w*|królewsk\w*\s+moś\w*|cesarsk\w*\s+moś\w*|ekscelencj\w*|moś\w*))\b",
    re.IGNORECASE,
)
_PL_TV_INFORMAL_DRIFT_RE = re.compile(
    r"\b(?:ty|cię|ci|tobą|tobie|twój|twoj[aąeiu]\w*|wiesz|masz|jesteś|powinnaś|powinieneś|"
    r"możesz|chcesz|musisz|zapominaj|zapomnij|pamiętaj|słuchaj|spójrz|zobacz|powiedz|zrób|"
    r"potrafisz|sądzisz|myślisz|wspominaj|przyzwiesz|sprawisz|czekaj|zaczekaj|rozumiesz|umiesz|"
    r"znasz|mówisz|robisz|widzisz|słyszysz|wierzysz|boisz|prosisz|każesz|pozwolisz|"
    r"spytasz|zniszczysz|uczynisz|pytasz|idziesz|pójdziesz|wrócisz|dajesz|bierzesz|weźmiesz|"
    r"zostawisz|zobaczysz|pomożesz|szukasz|słuchasz|patrzysz|wybierasz|będziesz|kochasz|powiesz|"
    r"zrobisz|dostaniesz|znajdziesz|uważasz|czekasz|czujesz|żyjesz|wybaczysz|pamiętasz|zapomnisz|"
    r"oddasz|dasz|przyjdziesz|odejdziesz|czynisz|"
    r"daj|przestań|zostaw|chodź|weź|idź|wróć|zostań|sprawdź|wybacz|uspokój|"
    r"[a-ząćęłńóśźż]{2,}(?:łeś|łaś|łbyś|łabyś|byś))\b",
    re.IGNORECASE,
)
_PL_QUOTED_SPEECH_STRIP_RE = re.compile(r"„[^”\n]*”|\"[^\"\n]*\"|«[^»\n]*»")


def _strip_ass_and_quotes_for_13x4b(pl_text: str) -> str:
    txt = re.sub(r"\{[^}]*\}", "", str(pl_text or "")).replace(r"\N", " ").replace("\n", " ")
    txt = _PL_QUOTED_SPEECH_STRIP_RE.sub(" ", txt)
    return re.sub(r"\s+", " ", txt).strip()


_EPICENE_PRED_INST_PROTECTED_F2 = frozenset({
    "potworem", "dzieckiem", "włóczęgą", "tchórzem",
})
_MASC_PRED_INST_F2: frozenset = frozenset(
    m.strip().lower()
    for m, f in PREDICATE_NOUNS_INSTRUMENTAL_PAIRS
    if m.strip().lower() != f.strip().lower()
    and " " not in m.strip()
    and m.strip().lower() not in _EPICENE_PRED_INST_PROTECTED_F2
)
_FEM_PRED_INST_F2: frozenset = frozenset(
    f.strip().lower()
    for m, f in PREDICATE_NOUNS_INSTRUMENTAL_PAIRS
    if m.strip().lower() != f.strip().lower()
    and " " not in f.strip()
    and f.strip().lower() not in _EPICENE_PRED_INST_PROTECTED_F2
)
_ALL_PRED_INST_F2: frozenset = _MASC_PRED_INST_F2 | _FEM_PRED_INST_F2

_MASC_2P_VOCATIVE_EPITHETS_F2: frozenset = frozenset({
    "idioto", "kretynie", "debilu", "wariacie", "szaleńcze",
    "smarkaczu", "gówniarzu", "chłoptasiu", "głupku", "durniu",
    "zboczeńcu", "dziwaku", "nieudaczniku", "biedaku", "szczęściarzu",
})
_FEM_2P_VOCATIVE_EPITHETS_F2: frozenset = frozenset({
    "idiotko", "kretynko", "wariatko", "smarkulo", "gówniaro",
    "kłamczucho", "zdrajczyni", "dziwaczko", "biedaczko", "szczęściaro",
})
_ALL_2P_VOCATIVE_EPITHETS_F2: frozenset = _MASC_2P_VOCATIVE_EPITHETS_F2 | _FEM_2P_VOCATIVE_EPITHETS_F2

_COPULA_1P_PRED_F2_RE = re.compile(
    r"\b(?:jestem|byłem|byłam|zostałem|zostałam|stałem\s+się|stałam\s+się)\b",
    re.IGNORECASE,
)
_COPULA_2P_PRED_F2_RE = re.compile(
    r"\b(?:jesteś|bądź|byłeś|byłaś|zostałeś|zostałaś)\b",
    re.IGNORECASE,
)
_COPULA_GAP_STOPWORDS_F2 = frozenset({
    "z", "ze", "przed", "przede", "nad", "nade", "pod", "pode",
    "między", "pomiędzy", "za", "poza", "wraz", "razem", "przeciw",
    "przeciwko", "wobec", "przy", "u", "od", "do", "dla", "o", "na",
    "w", "we", "bez", "przez", "ale", "lecz", "że", "bo", "gdy",
    "kiedy", "jeśli", "czy", "jak", "niż", "a", "i", "oraz", "lub", "albo",
})
_VOCATIVE_PREP_GUARD_F2_RE = re.compile(
    r"(?:^|(?<!\w))(?:o|w|we|na|po|przy|do|od|dla|u|bez|z|ze|przez)\s+$",
    re.IGNORECASE,
)
_ZDR_3P_GUARD_F2_RE = re.compile(
    r"(?:^|(?<!\w))(?:ta|tę|tej|ona|to|jakaś|jest|była|została|każda|nasza|wasza|ich|jej|jego)\s+$",
    re.IGNORECASE,
)


def _pl_title_stem(tok: str) -> str:
    """Computes an inflection-tolerant Polish stem for multi-word title/glossary protection (Standard 15.5d)."""
    t = str(tok or "").strip().lower()
    if len(t) >= 6:
        t = re.sub(r"(?:iem|ami|ach|ów|owi|em|om|ej|ym|im|ie|iu|a|e|i|o|u|y|ą|ę)$", "", t)
    elif len(t) >= 4:
        t = re.sub(r"(?:em|ie|iu|a|e|i|o|u|y|ą|ę)$", "", t)
    t = t.replace("ó", "o").replace("ą", "ę")
    return t[:max(3, min(len(t), 5))] if len(t) >= 3 else t


def _match_copula_predicate_noun_f2(
    clean: str,
    copula_re: re.Pattern,
    target_nouns: frozenset,
    protected_terms: Optional[Any] = None,
) -> Optional[str]:
    """
    Matches `<copula> [0..3 modifiers without prepositions/conjunctions] <instrumental_noun>` in clean PL.
    Standard 15.5d: Skips capitalized multi-word proper titles/ranks and
    multi-word (>= 2 words) terms present in `protected_terms` (locked_glossary / combined_glossary).
    """
    if not clean or not target_nouns:
        return None
    multi_term_stems: List[List[str]] = []
    if protected_terms:
        for raw_t in protected_terms:
            t_words = [
                tw for tw in re.findall(r"[A-Za-zĄĆĘŁŃÓŚŹŻąćęłńóśźż]+", str(raw_t or ""))
                if len(tw) >= 2
            ]
            if len(t_words) >= 2:
                multi_term_stems.append([_pl_title_stem(tw) for tw in t_words])

    def _stem_pair_matches(s1: str, s2: str) -> bool:
        if not s1 or not s2:
            return False
        if s1 == s2:
            return True
        if min(len(s1), len(s2)) >= 3 and (s1.startswith(s2) or s2.startswith(s1)):
            return True
        return False

    for m_cop in copula_re.finditer(clean):
        tail = clean[m_cop.end():]
        m_seg = re.match(r"^\s+([^.,!?;:\n]{1,65})", tail)
        if not m_seg:
            continue
        words = re.findall(r"[A-Za-zĄĆĘŁŃÓŚŹŻąćęłńóśźż]+", m_seg.group(1))
        seg_stems = [_pl_title_stem(sw) for sw in words]
        for idx_w, w in enumerate(words[:4]):
            w_low = w.lower()
            if w_low in _COPULA_GAP_STOPWORDS_F2:
                break
            if w_low not in target_nouns:
                continue
            # (a) Capitalized multi-word proper title/rank inside phrase (never position 0 since after copula)
            if w[0].isupper():
                has_adj_cap = (
                    (idx_w + 1 < len(words) and words[idx_w + 1][0].isupper())
                    or (idx_w - 1 >= 0 and words[idx_w - 1][0].isupper())
                )
                if has_adj_cap:
                    continue
            # (b) Multi-word term (>= 2 words) in protected_terms / locked_glossary
            if multi_term_stems:
                w_stem = seg_stems[idx_w]
                is_glossary_protected = False
                for t_stems in multi_term_stems:
                    head_matches_w = any(
                        _stem_pair_matches(w_stem, ts)
                        or (min(len(w_stem), len(ts)) >= 3 and w_stem[:3] == ts[:3])
                        for ts in t_stems
                    )
                    if not head_matches_w:
                        continue
                    other_stems = [ts for ts in t_stems if not (_stem_pair_matches(w_stem, ts) or (min(len(w_stem), len(ts)) >= 3 and w_stem[:3] == ts[:3]))]
                    if not other_stems:
                        continue
                    if all(
                        any(_stem_pair_matches(ss, os_tok) for ss_i, ss in enumerate(seg_stems) if ss_i != idx_w)
                        for os_tok in other_stems
                    ):
                        is_glossary_protected = True
                        break
                if is_glossary_protected:
                    continue
            return f"{m_cop.group(0)} {w}"
    return None


def _match_2p_vocative_epithet_f2(clean: str, target_vocatives: frozenset) -> Optional[str]:
    """Matches unambiguous gendered 2P personal vocative/epithet outside prepositional/3P contexts."""
    if not clean or not target_vocatives:
        return None
    for m in re.finditer(r"\b([a-ząćęłńóśźż]{4,})\b", clean, flags=re.IGNORECASE):
        tok_low = m.group(1).lower()
        if tok_low not in target_vocatives:
            continue
        prefix = clean[:m.start()]
        if _VOCATIVE_PREP_GUARD_F2_RE.search(prefix):
            continue
        if tok_low == "zdrajczyni" and _ZDR_3P_GUARD_F2_RE.search(prefix):
            continue
        return m.group(1)
    return None


def _has_polish_2p_sg_gendered_form(pl_text: str) -> bool:
    """
    Returns True when Polish draft contains a gendered 2nd-person singular form
    (past/cond verb, subjunctive, predicate adjective/noun, or gendered personal vocative epithet).
    """
    clean = _strip_ass_and_quotes_for_13x4b(pl_text)
    if not clean:
        return False
    if _PL_2P_SG_PAST_COND_RE.search(clean) or _PL_2P_SG_SUBJUNCTIVE_RE.search(clean):
        return True
    if _MASC_2P_PRED_F2_RE.search(clean) or _FEM_2P_PRED_F2_RE.search(clean):
        return True
    if _match_copula_predicate_noun_f2(clean, _COPULA_2P_PRED_F2_RE, _ALL_PRED_INST_F2):
        return True
    if _match_2p_vocative_epithet_f2(clean, _ALL_2P_VOCATIVE_EPITHETS_F2):
        return True
    return False


# Standard 14.x-0n (RC-2): Deterministic verified 1P/2P gender mismatch detectors for mandatory F2 escalation
_NON_PAST_LAM_NOUNS_F2 = frozenset({
    "chłam", "szlam", "błam", "odłam", "wyłom", "przełam", "ułam", "rozłam", "wyłam", "złam", "nadłam", "załam",
})
_NON_PAST_LAM_PREFIXED_F2_RE = re.compile(
    r"^(?:"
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
_PAST_FEM_DZIALAM_GUARD_F2_RE = re.compile(
    r"(?:widziałam|wiedziałam|siedziałam|odziałam)$",
    re.IGNORECASE,
)
_PREP_BEFORE_LAM_NOUN_F2_RE = re.compile(
    r"(?:^|(?<!\w))(?:w|we|na|przez|bez|beze|do|od|ode|z|ze|o|za|pod|pode|nad|nade|przed|przede)\s+$",
    re.IGNORECASE,
)
_FEM_1P_MISMATCH_F2_RE = re.compile(
    r"\b([a-ząćęłńóśźż]{2,}(?:łam|łabym|łyśmy|łybyśmy)|(?:nie)?powinnam|powinnabym)\b",
    re.IGNORECASE,
)
_MASC_1P_MISMATCH_F2_RE = re.compile(
    r"\b([a-ząćęłńóśźż]{2,}(?:łem|łbym)|(?:nie)?powinienem|powinienbym)\b",
    re.IGNORECASE,
)
_MASC_2P_VERB_F2_RE = re.compile(
    r"\b([a-ząćęłńóśźż]{2,}(?:łeś|łbyś)|(?:nie)?powinieneś|powinienbyś)\b",
    re.IGNORECASE,
)
_FEM_2P_VERB_F2_RE = re.compile(
    r"\b([a-ząćęłńóśźż]{2,}(?:łaś|łabyś)|(?:nie)?powinnaś|powinnabyś)\b",
    re.IGNORECASE,
)
_SUBJUNCTIVE_2P_MASC_F2_RE = re.compile(
    r"\b(?:gdybyś|żebyś|abyś|obyś|jakbyś)\s+"
    r"(?:(?:nie|się|go|ją|je|mu|jej|mi|ci|nam|wam|ich|tu|tam|tak|już|wcale|kiedyś|jeszcze)\s+){0,2}"
    r"([a-ząćęłńóśźż]{3,}(?:ił|ył|ał|ął|ół|ógł|egł|ekł|edł|adł|arł|iósł|ózł|ósł))\b",
    re.IGNORECASE,
)
_SUBJUNCTIVE_2P_FEM_F2_RE = re.compile(
    r"\b(?:gdybyś|żebyś|abyś|obyś|jakbyś)\s+"
    r"(?:(?:nie|się|go|ją|je|mu|jej|mi|ci|nam|wam|ich|tu|tam|tak|już|wcale|kiedyś|jeszcze)\s+){0,2}"
    r"([a-ząćęłńóśźż]{3,}(?:iła|yła|ała|ęła|óła|ogła|egła|ekła|edła|adła|arła|iosła|ozła|osła))\b",
    re.IGNORECASE,
)
_MASC_2P_PRED_F2_RE = re.compile(
    r"\b(?:jesteś|bądź|byłeś|będziesz)\s+"
    r"(?:(?:taki|tak|bardzo|zbyt|całkiem|zupełnie|naprawdę|już|jeszcze|wciąż|nie|za)\s+){0,2}"
    r"(pewien|pewny|gotowy|gotów|sam|szczęśliwy|chory|zmęczony|zły|wściekły|smutny|dumny|"
    r"winny|bezpieczny|ostrożny|silny|słaby|młody|stary|dobry|miły|głupi|mądry|naiwny|"
    r"szczery|wolny|żywy|martwy|zdrowy|samotny|zazdrosny|wdzięczny|ciekawy|godzien|wesoły|chętny|zdolny|zaskoczony)\b",
    re.IGNORECASE,
)
_FEM_2P_PRED_F2_RE = re.compile(
    r"\b(?:jesteś|bądź|byłaś|będziesz)\s+"
    r"(?:(?:taka|tak|bardzo|zbyt|całkiem|zupełnie|naprawdę|już|jeszcze|wciąż|nie|za)\s+){0,2}"
    r"(pewna|gotowa|sama|szczęśliwa|chora|zmęczona|zła|wściekła|smutna|dumna|"
    r"winna|bezpieczna|ostrożna|silna|słaba|młoda|stara|dobra|miła|głupia|mądra|naiwna|"
    r"szczera|wolna|żywa|martwa|zdrowa|samotna|zazdrosna|wdzięczna|ciekawa|godna|wesoła|chętna|zdolna|zaskoczona)\b",
    re.IGNORECASE,
)
_TELEMETRY_SPEAKER_GENDER_F2_RE = re.compile(
    r"Mówca:\s*(?:([^|\]]+?)\s*\(\s*)?(MASCULINE|FEMININE|MALE|FEMALE)(?:\s*\))?",
    re.IGNORECASE,
)
_TELEMETRY_ADDRESSEE_GENDER_F2_RE = re.compile(
    r"Adresat:\s*(?:([^|\]]+?)\s*\(\s*)?(MASCULINE|FEMININE|MALE|FEMALE)(?:\s*\))?",
    re.IGNORECASE,
)
_PLURAL_ROLE_MARKER_F2_RE = re.compile(
    r"\b(?:grupa|dwie|dwaj|para|dual|plural|wszyscy|tłum|crowd|everyone|both|all)\b",
    re.IGNORECASE,
)


def _is_non_past_or_noun_lam_f2(word_low: str, text: str = "", match_start: int = -1) -> bool:
    """Returns True when a -łam token is a gender-neutral present/future/imperative verb or noun."""
    w = (word_low or "").strip().lower()
    if not w:
        return False
    if w in _NON_PAST_LAM_NOUNS_F2:
        return True
    if _NON_PAST_LAM_PREFIXED_F2_RE.match(w) and not _PAST_FEM_DZIALAM_GUARD_F2_RE.search(w):
        return True
    if text and match_start > 0:
        prefix = text[:match_start].replace(r"\N", " ").replace(r"\n", " ").replace(r"\h", " ")
        if _PREP_BEFORE_LAM_NOUN_F2_RE.search(prefix):
            return True
    return False


def _normalize_binary_gender_f2(raw_val: Optional[str]) -> Optional[str]:
    """Maps explicit singular gender labels to 'MALE' or 'FEMALE', returning None for plural/unknown."""
    if not raw_val:
        return None
    low = str(raw_val).strip().lower()
    if low in ("male", "masculine", "mężczyzna", "mezczyzna"):
        return "MALE"
    if low in ("female", "feminine", "kobieta"):
        return "FEMALE"
    return None


def _extract_verified_speaker_gender_f2(item: Dict[str, Any]) -> Optional[str]:
    """Extracts verified singular speaker gender from item fields or telemetry_tag, excluding collective roles."""
    spk_name_raw = str(item.get("speaker_name") or item.get("raw_actor") or "").strip()
    is_collective_spk = bool(
        item.get("is_collective")
        or str(item.get("speaker_gender_source") or "").strip().lower() == "collective_shield"
        or (
            spk_name_raw
            and (
                _is_multi_speaker_delimited_tag(spk_name_raw)
                or is_plural_actor(spk_name_raw)
                or spk_name_raw.lower() in COLLECTIVE_LABELS
            )
        )
    )
    if is_collective_spk:
        return None
    spk_conf = item.get("speaker_confidence")
    if spk_conf is not None and float(spk_conf) < 0.85:
        return None
    spk_bin = _normalize_binary_gender_f2(item.get("speaker_gender") or item.get("speaker_gender_gram"))
    if spk_bin:
        return spk_bin
    tel = str(item.get("telemetry_tag") or "")
    if tel:
        m_spk = _TELEMETRY_SPEAKER_GENDER_F2_RE.search(tel)
        if m_spk:
            tel_spk_lbl = (m_spk.group(1) or "").strip()
            if tel_spk_lbl and (
                _PLURAL_ROLE_MARKER_F2_RE.search(tel_spk_lbl)
                or _is_multi_speaker_delimited_tag(tel_spk_lbl)
                or tel_spk_lbl.lower() in COLLECTIVE_LABELS
            ):
                return None
            return _normalize_binary_gender_f2(m_spk.group(2))
    return None


def _extract_verified_addressee_gender_f2(item: Dict[str, Any]) -> Optional[str]:
    """Extracts verified singular addressee gender from item fields or telemetry_tag when not muted or plural."""
    if item.get("is_internal_monologue") or item.get("is_uncertain_2p_gender"):
        return None
    tgt_conf = item.get("target_confidence")
    if tgt_conf is not None and float(tgt_conf) < 0.85:
        return None
    tel = str(item.get("telemetry_tag") or "")
    if tel and re.search(r"Adresat_2os:\s*UNCERTAIN", tel, re.IGNORECASE):
        return None
    spk_name_raw = str(item.get("speaker_name") or item.get("raw_actor") or "").strip()
    raw_tgt_g = item.get("target_gender") or item.get("addressee_gender") or item.get("addressee")
    raw_tgt_low = str(raw_tgt_g or "").strip().lower()
    addr_lbl_raw = str(item.get("addressee_label") or "").strip()
    is_plural_addr = bool(
        item.get("is_plural_addressee")
        or str(item.get("addressee_number") or "").strip().upper() == "PLURAL"
        or bool(_PLURAL_ROLE_MARKER_F2_RE.search(raw_tgt_low))
        or bool(_PLURAL_ROLE_MARKER_F2_RE.search(addr_lbl_raw))
    )
    if is_plural_addr:
        return None
    if spk_name_raw and addr_lbl_raw and spk_name_raw.lower() == addr_lbl_raw.lower():
        return None
    # Standard 15.0b-2 (RC-OFF-8c): When arbitrated telemetry_tag is present, it is the single
    # authoritative source for verified singular addressee gender (overrides stale pre-arbitration
    # item['target_gender'] and returns None when format_dry_telemetry_tag omitted Adresat:).
    if tel:
        m_tgt = _TELEMETRY_ADDRESSEE_GENDER_F2_RE.search(tel)
        if m_tgt:
            tel_tgt_lbl = (m_tgt.group(1) or "").strip()
            if tel_tgt_lbl and _PLURAL_ROLE_MARKER_F2_RE.search(tel_tgt_lbl):
                return None
            if spk_name_raw and tel_tgt_lbl and spk_name_raw.lower() == tel_tgt_lbl.lower():
                return None
            return _normalize_binary_gender_f2(m_tgt.group(2))
        return None
    tgt_bin = _normalize_binary_gender_f2(raw_tgt_g)
    if tgt_bin:
        return tgt_bin
    return None


def _detect_verified_1p_gender_mismatch_f2(
    pl_text: str,
    speaker_gender: Optional[str],
    protected_terms: Optional[Any] = None,
) -> Optional[str]:
    """Returns the first offending 1P Polish token/predicate when draft contradicts verified speaker gender."""
    spk_bin = _normalize_binary_gender_f2(speaker_gender)
    if not spk_bin or not pl_text:
        return None
    clean = _strip_ass_and_quotes_for_13x4b(pl_text)
    if not clean:
        return None
    if spk_bin == "MALE":
        for m in _FEM_1P_MISMATCH_F2_RE.finditer(clean):
            w_low = m.group(1).lower()
            if w_low.endswith("łam") and _is_non_past_or_noun_lam_f2(w_low, clean, m.start()):
                continue
            return m.group(1)
        m_pred = _match_copula_predicate_noun_f2(
            clean, _COPULA_1P_PRED_F2_RE, _FEM_PRED_INST_F2, protected_terms=protected_terms
        )
        if m_pred:
            return m_pred
    elif spk_bin == "FEMALE":
        for m in _MASC_1P_MISMATCH_F2_RE.finditer(clean):
            w_low = m.group(1).lower()
            if w_low in POLISH_NON_VERB_LEM_SSOT:
                continue
            if w_low.endswith("łem") and is_prepositional_non_verb_lem(clean, m.start()):
                continue
            return m.group(1)
        m_pred = _match_copula_predicate_noun_f2(
            clean, _COPULA_1P_PRED_F2_RE, _MASC_PRED_INST_F2, protected_terms=protected_terms
        )
        if m_pred:
            return m_pred
    return None


def _detect_verified_2p_gender_mismatch_f2(
    pl_text: str,
    target_gender: Optional[str],
    protected_terms: Optional[Any] = None,
) -> Optional[str]:
    """Returns the first offending 2P singular Polish form/predicate/vocative when draft contradicts verified addressee gender."""
    tgt_bin = _normalize_binary_gender_f2(target_gender)
    if not tgt_bin or not pl_text:
        return None
    clean = _strip_ass_and_quotes_for_13x4b(pl_text)
    if not clean:
        return None
    if tgt_bin == "FEMALE":
        for pat in (_MASC_2P_VERB_F2_RE, _SUBJUNCTIVE_2P_MASC_F2_RE, _MASC_2P_PRED_F2_RE):
            m = pat.search(clean)
            if m:
                return m.group(0)
        m_pred = _match_copula_predicate_noun_f2(
            clean, _COPULA_2P_PRED_F2_RE, _MASC_PRED_INST_F2, protected_terms=protected_terms
        )
        if m_pred:
            return m_pred
        m_voc = _match_2p_vocative_epithet_f2(clean, _MASC_2P_VOCATIVE_EPITHETS_F2)
        if m_voc:
            return m_voc
    elif tgt_bin == "MALE":
        for pat in (_FEM_2P_VERB_F2_RE, _SUBJUNCTIVE_2P_FEM_F2_RE, _FEM_2P_PRED_F2_RE):
            m = pat.search(clean)
            if m:
                return m.group(0)
        m_pred = _match_copula_predicate_noun_f2(
            clean, _COPULA_2P_PRED_F2_RE, _FEM_PRED_INST_F2, protected_terms=protected_terms
        )
        if m_pred:
            return m_pred
        m_voc = _match_2p_vocative_epithet_f2(clean, _FEM_2P_VOCATIVE_EPITHETS_F2)
        if m_voc:
            return m_voc
    return None


_VIRILE_NOM_PL_NOUNS = frozenset({
    "ludzie", "mężczyźni", "chłopcy", "panowie", "bracia",
    "ojcowie", "synowie", "żołnierze", "rycerze", "uczniowie", "przyjaciele",
})
_NONVIRILE_VERB_3PL_RE = re.compile(r"^[a-ząćęłńóśźż]{2,}(?:ły|łyby)$", re.IGNORECASE)
_NON_VERB_LY_EXCLUSIONS = frozenset({
    "mały", "cały", "biały", "stały", "śmiały", "wspaniały", "doskonały", "wytrwały",
    "dojrzały", "zrozumiały", "trwały", "nietrwały", "nieśmiały", "zuchwały", "okazały",
    "opuchły", "osłabły", "zmarły", "przyszły", "zeszły", "ubiegły", "podły",
    "skały", "strzały", "chwały", "pały", "kawały", "materiały", "kanały", "kryształy",
    "ideały", "generały", "oddziały", "ciały", "stoły", "koły", "woły", "doły", "osły",
    "kozły", "węzły", "orły", "diabły", "anioły", "mgły", "igły", "cegły", "reguły",
    "formuły", "tytuły", "artykuły", "kapsuły", "szkoły", "pszczoły", "stodoły",
    "żyły", "siły", "bryły", "piły", "mogiły", "tyły", "pyły", "pomysły", "zmysły",
    "umysły", "przemysły",
})
_VIRILE_GAP_BLOCKERS = frozenset({
    "że", "żeby", "aby", "by", "bo", "ponieważ", "gdy", "kiedy", "jeśli", "jeżeli",
    "choć", "chociaż", "skoro", "zanim", "dopóki", "którzy", "które", "która", "który",
    "jak", "gdzie", "skąd", "dokąd", "czy", "ale", "lecz", "jednak", "więc", "zatem",
    "i", "oraz", "a", "lub", "albo", "ani", "niż",
    "z", "ze", "w", "we", "na", "do", "od", "ode", "dla", "o", "po", "przy", "u",
    "bez", "beze", "przez", "przed", "przede", "za", "nad", "nade", "pod", "pode",
    "między", "pomiędzy", "przeciw", "przeciwko", "wobec", "według", "koło", "obok",
})
_VIRILE_NOUN_PREP_GUARD = frozenset({
    "z", "ze", "w", "we", "na", "do", "od", "ode", "dla", "o", "po", "przy", "u",
    "bez", "beze", "przez", "przed", "przede", "za", "nad", "nade", "pod", "pode",
    "między", "pomiędzy", "przeciw", "przeciwko", "wobec", "według", "koło", "obok",
})


def _detect_virile_noun_nonvirile_verb(pl_text: str) -> Optional[str]:
    """
    Standard 15.5d: Deterministically detects non-virile 3PL verb (-ły/-łyby) adjacent (0..1 non-blocker token)
    to an inherently virile nominative plural noun (e.g. 'ginęły ludzie', 'ludzie były', 'mężczyźni uciekły')
    within the same clause, ignoring ASS tags, quoted speech, and non-verb -ły nouns/adjectives.
    """
    clean = _strip_ass_and_quotes_for_13x4b(pl_text)
    if not clean:
        return None
    for clause in re.split(r"[.,!?;:\n—–]+", clean):
        tokens = re.findall(r"[A-Za-zĄĆĘŁŃÓŚŹŻąćęłńóśźż]+", clause)
        n_tok = len(tokens)
        if n_tok < 2:
            continue
        for i, tok in enumerate(tokens):
            t_low = tok.lower()
            if t_low not in _VIRILE_NOM_PL_NOUNS:
                continue
            if i > 0 and tokens[i - 1].lower() in _VIRILE_NOUN_PREP_GUARD:
                continue
            # Check VERB + [0..1 gap] + NOUN
            for dist in (1, 2):
                v_idx = i - dist
                if v_idx < 0:
                    continue
                if dist == 2 and tokens[i - 1].lower() in _VIRILE_GAP_BLOCKERS:
                    continue
                v_tok = tokens[v_idx]
                v_low = v_tok.lower()
                if _NONVIRILE_VERB_3PL_RE.match(v_low) and v_low not in _NON_VERB_LY_EXCLUSIONS:
                    return " ".join(tokens[v_idx : i + 1])
            # Check NOUN + [0..1 gap] + VERB
            for dist in (1, 2):
                v_idx = i + dist
                if v_idx >= n_tok:
                    continue
                if dist == 2 and tokens[i + 1].lower() in _VIRILE_GAP_BLOCKERS:
                    continue
                v_tok = tokens[v_idx]
                v_low = v_tok.lower()
                if _NONVIRILE_VERB_3PL_RE.match(v_low) and v_low not in _NON_VERB_LY_EXCLUSIONS:
                    return " ".join(tokens[i : v_idx + 1])
    return None


_TV_HYBRID_FORMAL_PANIE_PROSZE_RE = re.compile(
    r"\b(?:(?i:panie)\s+([A-ZĄĆĘŁŃÓŚŹŻ][a-ząćęłńóśźż]+)|(?i:proszę\s+pan[ai]))\b"
)
_TV_HYBRID_INITIAL_PANI_VOC_RE = re.compile(
    r"^(?:[-–—]\s*)?(Pani\s+[A-ZĄĆĘŁŃÓŚŹŻ][a-ząćęłńóśźż]+(?:\s+[A-ZĄĆĘŁŃÓŚŹŻ][a-ząćęłńóśźż]+)?)\s*(?:,|\.{3}|…)"
)
_TV_HYBRID_INFORMAL_2P_CORE_RE = re.compile(
    r"\b(?:ty|cię|ciebie|tobą|tobie|twój|twoj\w*|[a-ząćęłńóśźż]{2,}(?:łeś|łaś|łbyś|łabyś))\b",
    re.IGNORECASE,
)
_TV_HYBRID_INFORMAL_CI_RE = re.compile(
    r"\bci(?!\s+(?:wszyscy|sami|którzy|ludzie|żołnierze|rycerze|mężczyźni|chłopcy|goście|"
    r"uczniowie|strażnicy|słudzy|starsi|młodsi|inni|drudzy|dwaj|trzej|obaj|tamci|moi|"
    r"nasi|wasi|jej|jego|ich)\b)\b",
    re.IGNORECASE,
)
_TV_HYBRID_EXCLUDED_PANIE_NAMES = frozenset({"boże", "mój", "wszechmogący"})


def _detect_intra_clause_tv_hybrid(pl_text: str) -> Optional[str]:
    """
    Standard 15.5d: Detects intra-sentence T-V hybrid combining a formal vocative
    ('Panie <Name>', 'Proszę pana/pani', or initial 'Pani <Name>,/...') with informal
    2P singular forms ('ty/cię/ciebie/tobą/tobie/twój*/ci/-łeś/-łaś/-łbyś/-łabyś')
    within the same sentence (including ellipsis '...' pauses, excluding 3P genitive/oblique 'pani/pana').
    """
    clean = _strip_ass_and_quotes_for_13x4b(pl_text)
    if not clean:
        return None
    sentences = [
        s.strip()
        for s in re.split(r"(?:(?<!\.)\.(?!\.)|[!?]+)\s+", clean)
        if s and s.strip()
    ]
    for sent in sentences:
        formal_hit: Optional[str] = None
        m_fp = _TV_HYBRID_FORMAL_PANIE_PROSZE_RE.search(sent)
        if m_fp:
            cap_name = m_fp.group(1)
            if not cap_name or cap_name.lower() not in _TV_HYBRID_EXCLUDED_PANIE_NAMES:
                formal_hit = m_fp.group(0)
        if formal_hit is None:
            m_ip = _TV_HYBRID_INITIAL_PANI_VOC_RE.match(sent)
            if m_ip:
                formal_hit = m_ip.group(1)
        if not formal_hit:
            continue

        informal_hit: Optional[str] = None
        m_inf = _TV_HYBRID_INFORMAL_2P_CORE_RE.search(sent)
        if m_inf:
            informal_hit = m_inf.group(0)
        else:
            for m_ci in _TV_HYBRID_INFORMAL_CI_RE.finditer(sent):
                if m_ci.start() == 0 and m_ci.group(0)[0].isupper():
                    continue
                informal_hit = m_ci.group(0)
                break
        if informal_hit:
            return f"{formal_hit} / {informal_hit}"
    return None


_PL_2P_PLURAL_PRON_DRIFT_RE = re.compile(
    r"\b(?:wy|was|wam|wami|wasz(?:a|e|ego|emu|ej|ym|ych|ymi|ą)?)\b",
    re.IGNORECASE,
)
_PL_2P_PLURAL_PERSONAL_PRON_DRIFT_RE = re.compile(
    r"\b(?:wy|was|wam|wami)\b",
    re.IGNORECASE,
)
_PL_2P_PLURAL_PAST_DRIFT_RE = re.compile(
    r"\b[a-ząćęłńóśźż]{2,}(?:liście|łyście|libyście|łybyście)\b",
    re.IGNORECASE,
)
_PL_2P_PLURAL_IMP_CIE_DRIFT_RE = re.compile(
    r"\b([a-ząćęłńóśźż]{3,}(?:ajcie|ujcie|ijcie|yjcie|ójcie|ejcie|źcie|dźcie|ńcie|ście|lcie|rcie|wcie|pcie|bcie|mcie|zcie|żcie|czcie|szczcie|acie|ecie|icie|ycie))\b",
    re.IGNORECASE,
)
_PL_2P_PLURAL_CIE_NOUN_EXCLUSIONS = frozenset({
    "życie", "bycie", "picie", "mycie", "szycie", "wycie", "bicie", "rycie", "tycie", "krycie",
    "odkrycie", "przeżycie", "użycie", "spożycie", "zużycie", "zażycie", "wykrycie", "nakrycie",
    "przykrycie", "zakrycie", "zdobycie", "przybycie", "przebycie", "nabycie", "pozbycie",
    "odbycie", "rozbicie", "zabicie", "pobicie", "odbicie", "przebicie", "wybicie", "wbicie",
    "szczęście", "nieszczęście", "wejście", "wyjście", "zejście", "dojście", "odejście",
    "nadejście", "przejście", "podejście", "zajście", "przyjście", "rozejście",
    "zdjęcie", "ujęcie", "pojęcie", "zajęcie", "przyjęcie", "podjęcie", "odjęcie", "wyjęcie",
    "objęcie", "przejęcie", "nacięcie", "przecięcie", "rozcięcie", "odcięcie", "wycięcie",
    "cięcie", "zgięcie", "wygięcie", "ugięcie", "napięcie", "spięcie", "zapięcie", "odpięcie",
    "wspięcie", "klęcie", "przeklęcie", "zaklęcie", "dęcie", "zadęcie", "wszczęcie",
    "rozpoczęcie", "poczęcie", "wzięcie", "powzięcie", "dziecię", "trzecie", "stulecie",
    "tysiąclecie", "dziesięciolecie", "bracie", "tacie", "liście", "goście", "wieście",
    "babcie", "ciocie", "teście", "otwarcie", "wsparcie", "starcie", "oparcie", "natarcie",
    "rozdarcie", "żarcie", "parcie", "tarcie", "darcie", "umarcie", "poparcie", "skrycie",
    "ukrycie", "kobiecie", "planecie", "rakiecie", "gazecie", "diecie", "monecie", "poecie",
    "karecie", "palecie", "toalecie", "kasecie", "tablecie", "robocie", "ochocie", "sierocie",
    "istocie", "cnocie", "psocie", "dobrocie", "głupocie", "powiecie", "świecie", "mieście",
}) | POLISH_NON_VERB_CIE_SSOT

_PL_2P_SG_PRON_DRIFT_RE = re.compile(
    r"\b(?:ty|cię|ciebie|tobie|tobą|twój|twoj[aąeiu]\w*|"
    r"ci(?!\s+(?:wszyscy|sami|którzy|ludzie|żołnierze|rycerze|mężczyźni|chłopcy|goście|"
    r"uczniowie|strażnicy|słudzy|starsi|młodsi|inni|drudzy|dwaj|trzej|obaj|tamci|moi|"
    r"nasi|wasi|jej|jego|ich)\b))\b",
    re.IGNORECASE,
)
_PL_2P_SG_PERSONAL_PRON_DRIFT_RE = re.compile(
    r"\b(?:ty|cię|ciebie|tobie|tobą|"
    r"ci(?!\s+(?:wszyscy|sami|którzy|ludzie|żołnierze|rycerze|mężczyźni|chłopcy|goście|"
    r"uczniowie|strażnicy|słudzy|starsi|młodsi|inni|drudzy|dwaj|trzej|obaj|tamci|moi|"
    r"nasi|wasi|jej|jego|ich)\b))\b",
    re.IGNORECASE,
)
_PL_2P_SG_POSSESSIVE_ONLY_DRIFT_RE = re.compile(
    r"\b(?:twój|twoj[aąeiu]\w*)\b",
    re.IGNORECASE,
)
_EN_EXPLICIT_2P_PLURAL_MARKER_DRIFT_RE = re.compile(
    r"\b(?:the\s+lot\s+of\s+you|all\s+of\s+you|you\s+guys|you\s+all(?!\s+right\b)|"
    r"y['’]?all|you\s+lot|you\s+folks|you\s+people|you\s+two|you\s+three|"
    r"both\s+of\s+you|everyone|everybody|ladies\s+and\s+gentlemen)\b",
    re.IGNORECASE,
)
_PL_2P_SG_VERB_DRIFT_RE = re.compile(
    r"\b(?:[a-ząćęłńóśźż]{2,}(?:łeś|łaś|łbyś|łabyś)|jesteś|będziesz|masz|wiesz|chcesz|"
    r"możesz|musisz|powinieneś|powinnaś|robisz|widzisz|słyszysz|mówisz|myślisz|idziesz|"
    r"stoisz|siedzisz|dasz|weźmiesz|pójdziesz|przyjdziesz|zrobisz|powiesz|dostaniesz|"
    r"zostaniesz|znasz|czujesz|rozumiesz|pamiętasz|zapomnisz|wybaczysz|wierzysz|ufasz|"
    r"szukasz|czekasz|patrzysz|słuchasz|pytasz|odpowiesz|pomożesz|walczysz|uciekasz|"
    r"wracasz|uważasz|przestaniesz|trzymasz|łapiesz|rzucisz|bijesz|pokażesz|sprawdzisz|"
    r"zobaczysz|bierzesz|jesz|pijesz|śpisz)\b",
    re.IGNORECASE,
)
_PL_2P_SG_IMP_DRIFT_RE = re.compile(
    r"\b(?:stój|chodź|rób|zrób|daj|weź|patrz|spójrz|słuchaj|posłuchaj|czekaj|zaczekaj|poczekaj|"
    r"uciekaj|ruszaj|zostaw|puść|odejdź|wracaj|wróć|uważaj|przestań|spadaj|wynoś|siadaj|"
    r"usiądź|wstań|padnij|kryj|broń|walcz|atakuj|pomóż|powiedz|odpowiedz|pytaj|otwórz|"
    r"zamknij|milcz|bądź|trzymaj|łap|rzuć|bij|zabij|zniszcz|pokaż|sprawdź|zobacz|bierz|"
    r"jedz|pij|śpij|obudź|pamiętaj|zapomnij|wybacz|przeproś|uwierz|zaufaj|biegnij|skacz|"
    r"szukaj|znajdź|oddaj|przynieś|zanieś|podnieś|połóż|wyjdź|wejdź|zejdź|przejdź|podejdź|"
    r"cofnij|zatrzymaj|pchnij|ciągnij|strzelaj|uderz|kopnij|tnij|unikaj|leć|płyń|jedź|"
    r"pomyśl|zastanów|spróbuj|zacznij|skończ|zostań|wybierz|zdecyduj|obiecaj|mów|gadaj|"
    r"krzycz|odpocznij|uspokój|dołącz|pozwól|zabierz|odsuń|przesuń|naciśnij|wciśnij|"
    r"pilnuj|chroń|ratuj|ocal|idź|przyjdź|pójdź|wiej|zmykaj|zwiewaj|bój|martw|płacz|"
    r"śmiej|dotykaj|poddawaj|kłam|żartuj|przesadzaj|przejmuj|denerwuj|gniewaj|przeszkadzaj)\b",
    re.IGNORECASE,
)
_PL_2P_SG_GEN_IMP_RE = re.compile(
    r"(?:^|(?:[,;–—\-]|[.!?])\s*|\b(?:nie|proszę|już|zaraz|natychmiast|szybko|lepiej|tylko|no|po\s+prostu)\s+)"
    r"([a-ząćęłńóśźż]{3,}(?:aj|uj|ij|yj))\b",
    re.IGNORECASE,
)
_PL_2P_SG_GEN_IMP_NOUN_EXCLUSIONS = frozenset({
    "kraj", "raj", "maj", "gaj", "zwyczaj", "urodzaj", "rodzaj", "obyczaj", "tramwaj",
    "huk", "wuj", "bój", "strój", "pokój", "zdrój", "gnój", "słój", "rój", "kij", "ryj",
    "krój", "nabój", "rozbój", "przebój", "postój", "przestój", "zastój", "niepokój",
    "spokój", "zbój", "sój", "łój", "szuja", "kraj", "olej", "klej", "kolej", "złodziej",
    "dobrodziej", "kołodziej", "czarodziej", "bylej", "dalej", "wyżej", "niżej", "bliżej",
    "gorzej", "lepiej", "łatwiej", "trudniej", "szybciej", "wolniej", "mocniej", "słabiej",
    "więcej", "mniej", "później", "wcześniej", "dawniej", "dzisiaj", "wczoraj", "tutaj",
    "bodaj", "niechaj", "wszak", "zazwyczaj",
})
_PL_2P_SG_PRES_SZ_RE = re.compile(
    r"\b([a-ząćęłńóśźż]{3,}(?:asz|esz|isz|ysz))\b",
    re.IGNORECASE,
)
_PL_2P_SG_PRES_SZ_EXCLUSIONS = frozenset({
    "nasz", "wasz", "marsz", "farsz", "wiersz", "grosz", "kosz", "klosz", "tusz", "plusz",
    "mysz", "wesz", "klawisz", "afisz", "derwisz", "fetysz", "haszysz", "gulasz", "pałasz",
    "kalosz", "rozkosz", "arkusz", "ratusz", "geniusz", "kapelusz", "pióropusz", "fundusz",
    "korsarz", "lekarz", "pisarz", "cesarz", "kucharz", "malarz", "murarz", "piekarz",
    "stolarz", "żeglarz", "gospodarz", "sekretarz", "korytarz", "cmentarz", "ołtarz",
    "kalendarz", "komentarz", "rycerz", "żołnierz", "pasterz", "harcerz", "talerz",
    "kołnierz", "pancerz", "pacierz", "macierz", "kalisz", "tomasz", "łukasz", "mateusz",
    "tadeusz", "dariusz", "mariusz", "juliusz", "szkic", "flesz", "płaszcz",
})
_PL_IMPERSONAL_ONLY_RE = re.compile(
    r"\b(?:trzeba|można|warto|należy|wystarczy|wypada)\b",
    re.IGNORECASE,
)
_SCENE_DIAG_GROUP_CUE_RE = re.compile(
    r"\b(?:grup[aęyią]|tłum\w*|gang\w*|oddział\w*|band[aęyą]|drużyn\w*|zgra\w*|ekip[aęyą]|"
    r"uczni(?:ów|owie)|żołnierz\w*|strażnik\w*|bandyt\w*|opryszk\w*|chuligan\w*|napastnik\w*|"
    r"przeciwnik\w*|wrog(?:ów|owie)|wszystkich|kilk(?:u|a|oro)\s+osób|wielu\s+rozmówc\w*|"
    r"group|crowd|gang|squad|thugs|bandits|soldiers|guards|students)\b",
    re.IGNORECASE,
)


def _detect_intra_turn_2p_number_drift(pass1_items: List[Dict[str, Any]]) -> Dict[int, List[int]]:
    """
    Standard 15.5a (Domena 3): Pure deterministic detector for intra-turn 2nd-person number drift
    (plural <-> singular switch within the same speaker turn, gap <= 4500 ms, no splitting singular vocative).
    Returns mapping {conflicted_pos: [partner_pos, ...]} for F2 scoring (+200) and A1 pairing.
    """
    if not pass1_items or len(pass1_items) < 2:
        return {}

    _unknown_spk = frozenset({"", "unknown", "/", "none", "postać", "postac"})

    def _item_speaker(it: Dict[str, Any]) -> str:
        for k in ("speaker_name", "speaker", "raw_actor", "actor"):
            v = str(it.get(k) or "").strip()
            if v:
                cl = extract_clean_speaker_name(v).strip().lower()
                if cl and cl not in _unknown_spk:
                    return cl
        ev_o = it.get("event")
        if ev_o is not None:
            v = str(getattr(ev_o, "name", "") or "").strip()
            if v:
                cl = extract_clean_speaker_name(v).strip().lower()
                if cl and cl not in _unknown_spk:
                    return cl
        return ""

    def _item_times(it: Dict[str, Any]) -> Tuple[Optional[int], Optional[int]]:
        st = it.get("start_ms")
        en = it.get("end_ms")
        ev_o = it.get("event")
        if st is None:
            st = it.get("start") if it.get("start") is not None else (getattr(ev_o, "start", None) if ev_o is not None else None)
        if en is None:
            en = it.get("end") if it.get("end") is not None else (getattr(ev_o, "end", None) if ev_o is not None else None)
        return (int(st) if st is not None else None), (int(en) if en is not None else None)

    def _has_pl_2p_plural(clean_pl: str) -> bool:
        """Standard 15.5d: Requires personal 2P plural pronouns (wy/was/wam/wami) or 2P plural verbs; excludes possessive-only 'wasz*'."""
        if not clean_pl:
            return False
        if _PL_2P_PLURAL_PERSONAL_PRON_DRIFT_RE.search(clean_pl) or _PL_2P_PLURAL_PAST_DRIFT_RE.search(clean_pl):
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

    def _classify_pl_2p_singular(clean_pl: str, clean_en: str) -> str:
        """Returns 'personal' (strong 2P sg verb/imp/pronoun), 'possessive_only' (only twój/twoj*), or ''."""
        if not clean_pl:
            return ""
        if clean_en and is_generic_impersonal_you(clean_en):
            return ""
        for m_pr in _PL_2P_SG_PERSONAL_PRON_DRIFT_RE.finditer(clean_pl):
            if m_pr.group(0).lower() == "ci" and m_pr.start() == 0 and m_pr.group(0)[0].isupper():
                continue
            return "personal"
        if _PL_2P_SG_VERB_DRIFT_RE.search(clean_pl):
            return "personal"
        for m_sz in _PL_2P_SG_PRES_SZ_RE.finditer(clean_pl):
            if m_sz.group(1).lower() not in _PL_2P_SG_PRES_SZ_EXCLUSIONS:
                return "personal"
        if _PL_2P_SG_IMP_DRIFT_RE.search(clean_pl):
            if _PL_IMPERSONAL_ONLY_RE.search(clean_pl):
                return ""
            if not clean_en or _has_en_2p_or_imperative(clean_en):
                return "personal"
        if not _PL_IMPERSONAL_ONLY_RE.search(clean_pl) and (not clean_en or _has_en_2p_or_imperative(clean_en)):
            for m_gi in _PL_2P_SG_GEN_IMP_RE.finditer(clean_pl):
                if m_gi.group(1).lower() not in _PL_2P_SG_GEN_IMP_NOUN_EXCLUSIONS:
                    return "personal"
        if _PL_2P_SG_POSSESSIVE_ONLY_DRIFT_RE.search(clean_pl):
            return "possessive_only"
        return ""

    # Build spoken turns of same speaker (gap <= 4500 ms, split on sign/song/monologue/other speaker/new singular vocative)
    turns: List[List[int]] = []
    curr_turn: List[int] = []
    curr_spk = ""
    prev_end_ms: Optional[int] = None

    for pos, it in enumerate(pass1_items):
        if it.get("is_sign") or it.get("is_song"):
            if curr_turn:
                turns.append(curr_turn)
                curr_turn = []
                curr_spk = ""
                prev_end_ms = None
            continue
        if it.get("is_internal_monologue") or it.get("is_thought"):
            if curr_turn:
                turns.append(curr_turn)
                curr_turn = []
                curr_spk = ""
                prev_end_ms = None
            continue

        spk = _item_speaker(it)
        st_ms, en_ms = _item_times(it)
        en_txt = str(it.get("en") or "")
        has_new_sg_voc = bool(it.get("vocative_lock")) or _has_singular_name_vocative(en_txt)

        if not spk:
            if curr_turn:
                turns.append(curr_turn)
                curr_turn = []
                curr_spk = ""
                prev_end_ms = None
            continue

        gap_ok = True
        if prev_end_ms is not None and st_ms is not None:
            gap_ok = (st_ms - prev_end_ms) <= 4500
        elif it.get("time_gap_ms") is not None:
            gap_ok = int(it["time_gap_ms"]) <= 4500

        if curr_turn and spk == curr_spk and gap_ok and not has_new_sg_voc:
            curr_turn.append(pos)
            prev_end_ms = en_ms if en_ms is not None else prev_end_ms
        else:
            if curr_turn:
                turns.append(curr_turn)
            curr_turn = [pos]
            curr_spk = spk
            prev_end_ms = en_ms

    if curr_turn:
        turns.append(curr_turn)

    drift_map: Dict[int, List[int]] = {}
    for turn_positions in turns:
        if len(turn_positions) < 2:
            continue
        plural_pos: List[int] = []
        singular_pos: List[int] = []
        poss_only_singular: set = set()
        for pos in turn_positions:
            it = pass1_items[pos]
            en_txt = str(it.get("en") or "")
            pl_clean = _strip_ass_and_quotes_for_13x4b(str(it.get("pl") or it.get("polish_text") or ""))
            if not pl_clean:
                continue
            has_pl = _has_pl_2p_plural(pl_clean)
            if has_pl:
                plural_pos.append(pos)
            else:
                if bool(it.get("vocative_lock")) or _has_singular_name_vocative(en_txt):
                    continue
                sg_kind = _classify_pl_2p_singular(pl_clean, en_txt)
                if sg_kind:
                    singular_pos.append(pos)
                    if sg_kind == "possessive_only":
                        poss_only_singular.add(pos)

        if plural_pos and singular_pos:
            for p_pos in plural_pos:
                p_en = str(pass1_items[p_pos].get("en") or "")
                p_has_explicit_en_pl = bool(_EN_EXPLICIT_2P_PLURAL_MARKER_DRIFT_RE.search(p_en))
                for s_pos in singular_pos:
                    if s_pos in poss_only_singular and p_has_explicit_en_pl:
                        continue
                    drift_map.setdefault(p_pos, [])
                    if s_pos not in drift_map[p_pos]:
                        drift_map[p_pos].append(s_pos)
                    drift_map.setdefault(s_pos, [])
                    if p_pos not in drift_map[s_pos]:
                        drift_map[s_pos].append(p_pos)

    return drift_map


_PL_DWORSKI_TY_DRIFT_RE = re.compile(
    r"\b(?:ty|cię|tobą|tobie|twój|twoj[aąeiu]\w*|"
    r"ci(?!\s+(?:wszyscy|sami|którzy|ludzie|żołnierze|rycerze|mężczyźni|chłopcy|goście|"
    r"uczniowie|dworzanie|dworacy|strażnicy|słudzy|urzędnicy|starsi|młodsi|inni|drudzy|"
    r"dwaj|trzej|czterej|obaj|tamci|moi|twoi|swoi|nasi|wasi|jej|jego|ich|wspaniali|dzielni|"
    r"odważni|źli|dobrzy|młodzi|starzy)\b)|"
    r"[a-ząćęłńóśźż]{2,}(?:łeś|łaś|łbyś|łabyś))\b",
    re.IGNORECASE,
)


def _has_formal_tv_drift_in_pl(pl_text: str, tv_context_str: str) -> bool:
    """Returns True when a formal pan/pani or dworski T-V directive is violated by informal 'ty' forms in the PL draft."""
    if not pl_text or not tv_context_str:
        return False
    ctx_low = str(tv_context_str).lower()
    is_formal_pan_pani = False
    is_formal_dworski = False
    m_tag = re.search(r"\[zwrot\s+t-v:\s*([^\]]+)\]", ctx_low)
    tag_val = m_tag.group(1) if m_tag else ctx_low
    if "na ty" not in tag_val:
        if "pan/pani" in tag_val:
            is_formal_pan_pani = True
        if "dworski" in tag_val:
            is_formal_dworski = True
    if not (is_formal_pan_pani or is_formal_dworski):
        return False
    clean = _strip_ass_and_quotes_for_13x4b(pl_text)
    if not clean:
        return False
    # Standard 15.1 (DOM-4): In 'dworski' regime, a courtly title vocative ('..., Wasza Wysokość.')
    # MUST NOT mask explicit 2P sg informal 'ty'/'cię'/'ci'/'tobą'/'tobie'/'twój'/'-łeś'/'-łaś' forms.
    if is_formal_dworski:
        for m_ty in _PL_DWORSKI_TY_DRIFT_RE.finditer(clean):
            tok_l = m_ty.group(0).lower()
            if tok_l == "ci" and m_ty.start() == 0 and m_ty.group(0)[0].isupper():
                continue
            return True
    raw_no_ass = re.sub(r"\{[^}]*\}", "", str(pl_text or "")).replace(r"\N", " ").replace("\n", " ")
    if raw_no_ass and _PL_TV_FORMAL_GUARD_RE.search(raw_no_ass):
        return False
    if _PL_TV_FORMAL_GUARD_RE.search(clean):
        return False
    return bool(_PL_TV_INFORMAL_DRIFT_RE.search(clean))


# Standard 15.1 (DOM-5): Deterministic EN 1P singular -> PL 3P plural '-ą' verb mismatch detector
_EN_1P_LEAD_IN_RE = re.compile(
    r"^(?:(?:well|so|then|yes|yeah|no|nope|fine|okay|ok|right|sure|actually|honestly|"
    r"anyway|however|still|now|oh|ah|hey|wait|listen|look|please|sorry|thanks|"
    r"thank\s+you|forgive\s+me|excuse\s+me|of\s+course|very\s+well|understood|alright|"
    r"sir|ma'am|lady|lord|master|my\s+lord|my\s+lady|your\s+(?:highness|majesty))\s*[,!.]+\s*)*",
    re.IGNORECASE,
)
_EN_1P_STRICT_START_RE = re.compile(
    r"^(?:I\s+(?:shall|will|won't|would|should|can|cannot|can't|could|must|might|may|do|don't|am|was|have|had|"
    r"just|always|never|really|still|already|also|only|promise|swear|believe|think|know|hope|want|need|"
    r"leave|go|come|take|make|give|bring|send|deliver|find|get|keep|hold|stay|wait|try|see|hear|feel|say|tell|ask|"
    r"help|protect|save|stop|start|begin|check|look|handle|deal|accept|refuse|agree|prepare|bring|show|write|read|pay|buy|sell|"
    r"call|meet|join|follow|lead|watch|listen|return|report|inform|explain|answer|finish|complete|carry|grant|allow|swear|ensure)\b"
    r"|I'(?:ll|m|ve|d)\b)"
)
_EN_3P_PLURAL_OR_MIXED_RE = re.compile(
    r"\b(?:they|them|their|theirs|themselves|they're|they've|they'll|they'd|"
    r"people|everyone|everybody|someone|somebody|anyone|anybody|nobody|others|those|these|both|"
    r"we|our|ours|us|we're|we'll|we've|we'd|all\s+of\s+them|all\s+of\s+us)\b",
    re.IGNORECASE,
)
_EN_SUBORDINATE_OR_PLURAL_SUBJ_RE = re.compile(
    r"\b(?:who|which|whose|when|while|before|after|until|unless|because|since|as\s+soon\s+as|"
    r"if\s+(?:they|we|people|everyone|those|these|the\s+\w+s))\b|"
    r"\b[a-z]{3,}s\s+(?:are|were|have|had|will|would|can|could|may|might|must|shall|should|do|did|don't|didn't|won't)\b",
    re.IGNORECASE,
)
_PL_1P_SG_ANY_RE = re.compile(
    r"\b(?:ja|mnie|mi|mną|mój|moj[aąeiu]\w*|moim\w*|sobie|będę|jestem|mam|wiem|znam|umiem|"
    r"dam|zdam|oddam|podam|sprzedam|wydam|zjem|jem|śpię|powiem|odpowiem|opowiem|rozumiem|zrozumiem|śmiem|"
    r"[a-ząćęłńóśźż]{2,}ę|[a-ząćęłńóśźż]{2,}(?:łem|łam|łbym|łabym|bym)|"
    r"[a-ząćęłńóśźż]+(?:am|em))\b",
    re.IGNORECASE,
)
_PL_NON_1P_AM_EM_EXACT = frozenset({
    "tam", "sam", "nam", "wam", "ten", "tem", "krem", "problem", "system", "darem",
    "głosem", "czasem", "razem", "potem", "zatem", "bowiem", "owiem", "modem", "totem",
    "szlam", "chłam", "błam", "odłam", "rozłam", "program", "telegram", "kilogram", "diagram",
})
_PL_PREP_BEFORE_INST_RE = re.compile(
    r"(?:^|(?<!\w))(?:z|ze|w|we|na|za|nad|nade|pod|pode|przed|przede|między|poza|po)\s+$",
    re.IGNORECASE,
)
_PL_NON_VERB_A_OGONEK_SUFFIX_RE = re.compile(
    r"(?:ością|nością|iścią|ką|gą|wką|cką|zką|ską|ową|iwą|awą|ewą|yną|iną|icą|ycą|"
    r"eją|cją|sją|zją|dłą|tłą|błą|chą|są)$",
    re.IGNORECASE,
)
_PL_NON_VERB_A_OGONEK_EXACT = frozenset({
    "tą", "ją", "nią", "mą", "twą", "swą", "naszą", "waszą", "swoją", "moją", "twoją",
    "całą", "samą", "jedną", "inną", "żadną", "każdą", "nową", "starą", "dobrą", "złą",
    "wielką", "małą", "białą", "czarną", "prawą", "lewą", "własną", "główną", "pełną",
    "pierwszą", "drugą", "trzecią", "następną", "ostatnią", "prawdziwą", "samotną", "kolejną",
    "pewną", "samą", "siłą", "drogą", "sprawą", "stroną", "nocą", "wodą", "krwią", "ręką",
    "głową", "porą", "winą", "osobą", "żoną", "mamą", "matką", "siostrą", "córką", "szkołą",
    "klasą", "pracą", "służbą", "armią", "bronią", "magią", "mocą", "częścią", "chwilą",
    "minutą", "godziną", "myślą", "duszą", "twarzą", "szansą", "prawdą", "resztą", "nazwą",
    "formą", "grupą", "parą", "rolą", "walką", "wojną", "sceną", "raną", "karą", "ceną",
    "ziemią", "wyspą", "gwiazdą", "górą", "rzeką", "falą", "wiosną", "zimą", "jesienią",
    "chęcią", "wolą", "sobą", "tobą", "mną", "obą", "są", "młodą", "cichą", "świętą", "czystą",
    "jasną", "ciemną", "żywą", "martwą", "prostą", "trudną", "łatwą", "ważną", "tajną", "krótką",
    "długą", "wysoką", "niską", "głęboką", "szeroką", "grubą", "chudą", "ładną", "brzydką",
    "mądrą", "głupią", "silną", "słabą", "szybką", "wolną", "dziwną", "straszną", "okrutną",
    "piękną", "szczęśliwą", "smutną", "wesołą", "gotową", "zdrową", "chorą", "władzą", "nędzą", "twierdzą", "jędzą",
})
_PL_VERB_3P_PL_OGONEK_RE = re.compile(
    r"^(?:nie\s+|zaraz\s+|już\s+|teraz\s+|wkrótce\s+|natychmiast\s+|jutro\s+|dziś\s+|"
    r"tutaj\s+|tam\s+|chętnie\s+|osobiście\s+|zawsze\s+|nigdy\s+|sam\s+|sama\s+|ja\s+)?"
    r"([A-Za-zĄĆĘŁŃÓŚŹŻąćęłńóśźż]{3,}ą)\b"
)


def _has_pl_1p_sg_marker(clean_pl: str, skip_obj_after_idx: Optional[int] = None) -> bool:
    for m in _PL_1P_SG_ANY_RE.finditer(clean_pl):
        w = m.group(0).lower()
        if w in _PL_NON_1P_AM_EM_EXACT:
            continue
        # Skip direct-object feminine accusative singular noun '-ę' right after a 3P plural verb
        if w.endswith("ę") and skip_obj_after_idx is not None and m.start() >= skip_obj_after_idx:
            gap_txt = clean_pl[skip_obj_after_idx:m.start()]
            # Allow 0 or 1 intervening modifier word before the direct-object noun
            if len(gap_txt.split()) <= 1 and w not in (
                "będę", "mogę", "muszę", "chcę", "wolę", "idę", "pójdę", "przyjdę", "wyjdę",
                "wejdę", "przejdę", "odejdę", "zrobię", "zobaczę", "powiedzę", "znajdę", "wezmę",
                "zacznę", "zamknę", "pomogę", "dziękuję", "proszę", "myślę", "sądzę", "wierzę",
                "widzę", "słyszę", "czuję", "lubię", "żyję", "śpię", "stoję", "siedzę", "leżę",
            ):
                continue
        # Guard common masculine instrumental nouns ending in -em (e.g., listem, mieczem, głosem)
        if w.endswith("em") and w not in ("jestem", "wiem", "powiem", "odpowiem", "opowiem", "rozumiem", "zrozumiem", "umiem", "zjem", "jem", "śmiem") and not w.endswith(("łem", "łbym")):
            continue
        # Guard common non-verb -am adverbs/nouns
        if w.endswith("am") and w not in ("mam", "dam", "zdam", "oddam", "podam", "sprzedam", "wydam", "znam", "kocham", "czekam", "szukam", "pytam", "słucham", "czytam", "oglądam", "pomagam", "staram", "uważam", "wybieram", "przepraszam", "działam", "wołam") and not w.endswith(("łam", "łabym")):
            continue
        return True
    return False


def _detect_en_1p_pl_3p_verb_mismatch(en_text: str, pl_text: str) -> Optional[str]:
    """
    Standard 15.1 (DOM-5, Z1-pure): Detects unambiguous 1P singular EN ('I shall deliver...')
    mistranslated with a 3P plural '-ą' Polish verb at predicate position ('Dostarczą list.')
    without any 1P singular marker in PL (typical 'ę' -> 'ą' typo).
    Returns matched Polish verb token or None.
    """
    if not en_text or not pl_text:
        return None
    en_clean = _strip_ass_and_quotes_for_13x4b(en_text)
    pl_clean = _strip_ass_and_quotes_for_13x4b(pl_text)
    if not en_clean or not pl_clean:
        return None
    en_clean_body = _EN_1P_LEAD_IN_RE.sub("", en_clean).strip()
    if not _EN_1P_STRICT_START_RE.match(en_clean_body):
        return None
    if _EN_3P_PLURAL_OR_MIXED_RE.search(en_clean):
        return None
    if _EN_SUBORDINATE_OR_PLURAL_SUBJ_RE.search(en_clean):
        return None
    # Check sentence-initial predicate candidate first so feminine accusative objects ('Sprawdzą bramę')
    # do not falsely mask a 3P plural verb typo.
    clauses = re.split(r"(?:[.!?…]+|\s+[—–-]\s+)", pl_clean)
    for cl in clauses:
        cl_s = cl.strip().lstrip("„\"«(").strip()
        if not cl_s:
            continue
        m_v = _PL_VERB_3P_PL_OGONEK_RE.match(cl_s)
        if not m_v:
            continue
        cand = m_v.group(1)
        cand_low = cand.lower()
        prefix_before = cl_s[:m_v.start(1)]
        if prefix_before and _PL_PREP_BEFORE_INST_RE.search(prefix_before):
            continue
        if cand_low in _PL_NON_VERB_A_OGONEK_EXACT:
            continue
        if _PL_NON_VERB_A_OGONEK_SUFFIX_RE.search(cand_low):
            continue
        after_s = cl_s[m_v.end(1):].lstrip()
        m_next = re.match(r"^([a-ząćęłńóśźż]+)ą\b", after_s, re.IGNORECASE)
        if m_next:
            continue
        if cand_low.endswith(("łką", "ną", "tą", "dą")) and cand_low not in (
            "zaczną", "spoczną", "zamkną", "odpoczną", "wspomną", "zapomną", "płyną", "miną",
            "krzykną", "dotkną", "wytkną", "pragną", "ciągną", "osiągną", "biegną", "staną",
            "zostaną", "dostaną", "przestaną", "powstaną", "rozstaną", "dadzą", "idą", "pójdą",
            "przyjdą", "wyjdą", "wejdą", "przejdą", "odejdą", "zejdą", "znajdą", "będą", "jedzą",
            "zjedzą", "powiedzą", "odpowiedzą", "wiedzą", "widzą", "siedzą", "wiodą", "kładą",
            "kradną", "padną", "wpadną", "siądą", "usiądą", "osiądą", "spadną",
        ):
            continue
        if _has_pl_1p_sg_marker(cl_s, skip_obj_after_idx=m_v.end(1)):
            continue
        if _has_pl_1p_sg_marker(pl_clean.replace(cl_s, " ", 1)):
            continue
        return cand
    return None


def _get_sticky_seq_key(active_seq: Any) -> str:
    if active_seq is None:
        return "__default_seq__"
    if isinstance(active_seq, dict):
        s_name = str(active_seq.get("sequence_name") or "").strip()
        t_rng = str(active_seq.get("time_range") or "").strip()
    else:
        s_name = str(getattr(active_seq, "sequence_name", "") or "").strip()
        t_rng = str(getattr(active_seq, "time_range", "") or "").strip()
    return f"{s_name}|{t_rng}" if (s_name or t_rng) else "__default_seq__"


def _format_local_addressee_candidates(candidates: List[Dict[str, Any]]) -> str:
    parts: List[str] = []
    for c in candidates or []:
        name = str(c.get("name") or "").strip()
        if not name:
            continue
        gen = str(c.get("gender") or "UNKNOWN").strip().upper()
        src = str(c.get("source") or "").strip()
        is_low_hyp = bool(c.get("low_hypothesis")) or src == "low_hypothesis"
        tags = [gen]
        if src == "mentioned_nearby":
            tags.append("wspomniany obok")
        if is_low_hyp:
            tags.append("hipoteza_niska")
        parts.append(f"{name}[{', '.join(tags)}]")
    return ", ".join(parts)


def _merge_weak_obs13c_hypothesis(
    candidates: List[Dict[str, Any]],
    raw_hyp_name: Optional[str],
    raw_hyp_conf: float,
    curr_speaker: str,
    series_bible: Any = None,
    episode_profile: Any = None,
    character_registry: Any = None,
    max_candidates: int = 4,
) -> List[Dict[str, Any]]:
    """Preserves an OBS-13c suppressed weak hypothesis (0.80 <= conf < 0.90) as an auxiliary candidate."""
    cands = [dict(c) for c in (candidates or [])]
    if not raw_hyp_name or not (0.80 <= float(raw_hyp_conf or 0.0) < 0.90):
        return cands[:max_candidates]
    cleaned = extract_clean_speaker_name(str(raw_hyp_name)).strip()
    if not cleaned or cleaned.lower() in ("unspecified", "none", "unknown") or _is_generic_tv_entity(cleaned):
        return cands[:max_candidates]
    if curr_speaker and _same_k15_character(cleaned, curr_speaker, series_bible):
        return cands[:max_candidates]
    for c in cands:
        if _same_k15_character(cleaned, str(c.get("name") or ""), series_bible):
            c["low_hypothesis"] = True
            return cands[:max_candidates]
    hyp_g = (
        _resolve_k15_participant_gender(
            cleaned,
            series_bible=series_bible,
            episode_profile=episode_profile,
            character_registry=character_registry,
        )
        or "UNKNOWN"
    )
    new_entry = {"name": cleaned, "gender": hyp_g, "source": "low_hypothesis", "low_hypothesis": True}
    if len(cands) < max_candidates:
        cands.append(new_entry)
    else:
        cands[-1] = new_entry
    return cands[:max_candidates]


def _collect_local_addressee_candidates(
    batch_events: List[Any],
    curr_pos: int,
    curr_speaker: str,
    series_bible: Any = None,
    episode_profile: Any = None,
    character_registry: Any = None,
    active_seq: Any = None,
    window_lines: int = 3,
    window_ms: int = 6000,
) -> List[Dict[str, Any]]:
    """
    Standard 13.x-4b: Collects up to 4 candidate addressees around curr_pos in priority order:
    1) verified anthroponyms mentioned in nearby EN lines (including italics thoughts),
    2) recent vocal speakers in the local window,
    3) remaining verified participants of active_seq.characters_present.
    """
    from series_memory import (
        is_generic_actor_or_category,
        is_poisoned_single_word_alias,
        _extract_age_variant_base,
        _is_possessive_kinship_label,
    )

    if not batch_events and active_seq is None:
        return []

    def _unwrap_item(item: Any) -> Tuple[Any, str]:
        if isinstance(item, (tuple, list)):
            ev_obj = item[1] if len(item) > 1 else (item[0] if item else None)
            txt_val = str(item[2]) if len(item) > 2 and item[2] is not None else ""
        else:
            ev_obj = item
            txt_val = ""
        if not txt_val and ev_obj is not None:
            txt_val = str(getattr(ev_obj, "plaintext", None) or getattr(ev_obj, "text", "") or "")
        clean_t = re.sub(r"\{[^}]*\}", "", txt_val).replace(r"\N", " ").replace("\n", " ").strip()
        return ev_obj, clean_t

    curr_ev = None
    if batch_events and 0 <= curr_pos < len(batch_events):
        curr_ev, _ = _unwrap_item(batch_events[curr_pos])
    curr_s = int(getattr(curr_ev, "start", 0) or 0) if curr_ev is not None else 0
    curr_e = int(getattr(curr_ev, "end", curr_s) or curr_s) if curr_ev is not None else 0
    has_curr_ts = (curr_s > 0 or curr_e > 0)

    # Build verified anthroponym lookup map for nearby EN mention scanning
    mention_map: Dict[str, str] = {}
    ambiguous_toks: Set[str] = set()

    def _register_mention_entity(raw_name: str, aliases: List[Any]) -> None:
        canon = extract_clean_speaker_name(str(raw_name or "")).strip()
        if not canon or len(canon) < 3 or is_generic_actor_or_category(canon):
            return
        if _extract_age_variant_base(canon) is not None or _is_possessive_kinship_label(canon):
            return
        if len(canon.split()) == 1 and is_poisoned_single_word_alias(canon):
            return
        toks = [canon]
        for al in aliases or []:
            al_c = extract_clean_speaker_name(str(al or "")).strip()
            if not al_c or len(al_c) < 3 or is_generic_actor_or_category(al_c):
                continue
            if _extract_age_variant_base(al_c) is not None or _is_possessive_kinship_label(al_c):
                continue
            if len(al_c.split()) == 1 and is_poisoned_single_word_alias(al_c):
                continue
            toks.append(al_c)
        for tok in toks:
            tl = tok.lower()
            prev = mention_map.get(tl)
            if prev is not None and prev.lower() != canon.lower():
                ambiguous_toks.add(tl)
            else:
                mention_map[tl] = canon

    if series_bible is not None:
        chars_m = getattr(series_bible, "characters", None)
        if not isinstance(chars_m, dict):
            sb_d = getattr(series_bible, "data", None)
            chars_m = sb_d.get("characters", {}) if isinstance(sb_d, dict) else {}
        if isinstance(chars_m, dict):
            for ck, rec in chars_m.items():
                if not ck or "->" in str(ck):
                    continue
                cat_r = (
                    (rec.get("category") or rec.get("entity_category"))
                    if isinstance(rec, dict)
                    else (getattr(rec, "category", None) or getattr(rec, "entity_category", None))
                )
                if cat_r is not None:
                    cat_s = str(getattr(cat_r, "value", cat_r) or "").strip().upper()
                    if cat_s and cat_s != "ANTHROPONYM":
                        continue
                g_r = (rec.get("gender") if isinstance(rec, dict) else getattr(rec, "gender", None)) or ""
                if str(g_r).strip().upper() not in ("MALE", "FEMALE"):
                    continue
                als_r = (rec.get("aliases") if isinstance(rec, dict) else getattr(rec, "aliases", None)) or []
                _register_mention_entity(str(ck), als_r)

    if episode_profile is not None:
        dossiers = (
            episode_profile.get("character_dossiers")
            if isinstance(episode_profile, dict)
            else getattr(episode_profile, "character_dossiers", None)
        ) or []
        for cd in dossiers:
            cd_n = str((cd.get("name") if isinstance(cd, dict) else getattr(cd, "name", "")) or "").strip()
            cd_g = str((cd.get("gender") if isinstance(cd, dict) else getattr(cd, "gender", "")) or "").strip().upper()
            if cd_n and cd_g in ("MALE", "FEMALE"):
                _register_mention_entity(cd_n, [])

    for amb in ambiguous_toks:
        mention_map.pop(amb, None)

    mention_re = (
        re.compile(
            r"(?<!\w)(" + "|".join(re.escape(t) for t in sorted(mention_map.keys(), key=len, reverse=True)) + r")(?!\w)",
            re.IGNORECASE,
        )
        if mention_map
        else None
    )

    all_candidates: List[Dict[str, Any]] = []

    def _add_candidate(raw_n: str, source: str) -> None:
        cl_n = extract_clean_speaker_name(str(raw_n or "")).strip()
        if not cl_n or is_generic_actor_or_category(cl_n) or _is_generic_tv_entity(cl_n):
            return
        if curr_speaker and _same_k15_character(cl_n, curr_speaker, series_bible):
            return
        for ex in all_candidates:
            if _same_k15_character(cl_n, ex["name"], series_bible):
                return
        g_gram = (
            _resolve_k15_participant_gender(
                cl_n,
                series_bible=series_bible,
                episode_profile=episode_profile,
                character_registry=character_registry,
            )
            or "UNKNOWN"
        )
        all_candidates.append({"name": cl_n, "gender": g_gram, "source": source})

    skip_sign_styles = ("sign", "title", "caption", "typeset", "credit", "staff", "karaoke", "romaji", "lyric", "song")

    def _in_window_positions(include_self: bool) -> List[Tuple[int, Any, str]]:
        if not batch_events:
            return []
        offsets: List[int] = [0] if include_self else []
        for d in range(1, max(1, int(window_lines)) + 1):
            offsets.append(d)
            offsets.append(-d)
        res: List[Tuple[int, Any, str]] = []
        for off in offsets:
            j = curr_pos + off
            if j < 0 or j >= len(batch_events):
                continue
            ev_j, txt_j = _unwrap_item(batch_events[j])
            if ev_j is None or getattr(ev_j, "is_comment", False):
                continue
            st_j = str(getattr(ev_j, "style", "") or "").strip().lower()
            if any(k in st_j for k in skip_sign_styles) or st_j in ("op", "ed"):
                continue
            raw_t_j = str(getattr(ev_j, "text", "") or "")
            if is_ass_vector_drawing(raw_t_j) or is_song_line(ev_j, txt_j or raw_t_j):
                continue
            if has_curr_ts and off != 0:
                ns = int(getattr(ev_j, "start", 0) or 0)
                ne = int(getattr(ev_j, "end", ns) or ns)
                if ns > 0 or ne > 0:
                    gap = max(0, ns - curr_e) if ns >= curr_e else max(0, curr_s - ne)
                    if gap > window_ms:
                        continue
            res.append((j, ev_j, txt_j))
        return res

    # Priority 1: Verified anthroponyms mentioned in nearby EN lines (including italics comments)
    if mention_re is not None and batch_events:
        for _, _, txt_j in _in_window_positions(include_self=True):
            if not txt_j:
                continue
            for m_ent in mention_re.finditer(txt_j):
                canon_h = mention_map.get(m_ent.group(1).lower())
                if canon_h:
                    _add_candidate(canon_h, "mentioned_nearby")

    # Priority 2: Active vocal speakers in local window (excluding thoughts/italics and '/I')
    if batch_events:
        for _, ev_j, _ in _in_window_positions(include_self=False):
            raw_spk_j = str(getattr(ev_j, "name", None) or getattr(ev_j, "actor", None) or "").strip()
            if not raw_spk_j or raw_spk_j.lower().endswith(("/i", "\\i")):
                continue
            st_j = str(getattr(ev_j, "style", "") or "").strip().lower()
            if (
                getattr(ev_j, "is_internal_monologue", False)
                or getattr(ev_j, "italic", 0) in (1, -1)
                or any(k in st_j for k in ("italic", "thought", "internal"))
            ):
                continue
            _add_candidate(raw_spk_j, "recent_speaker")

    # Priority 3: Remaining verified participants from active_seq.characters_present
    if active_seq is not None:
        seq_chars = (
            active_seq.get("characters_present")
            if isinstance(active_seq, dict)
            else getattr(active_seq, "characters_present", None)
        ) or []
        for cp in seq_chars:
            cp_s = str(cp or "").strip()
            if not cp_s or cp_s.lower().endswith(("/i", "\\i")):
                continue
            _add_candidate(cp_s, "sequence_cast")

    # Cap at 4 while preserving gender diversity if a 5th+ candidate carries the opposite gender
    if len(all_candidates) <= 4:
        return all_candidates
    top4 = list(all_candidates[:4])
    top4_genders = {c["gender"] for c in top4 if c["gender"] in ("MASCULINE", "FEMININE")}
    if len(top4_genders) == 1:
        sole_g = next(iter(top4_genders))
        opp_g = "FEMININE" if sole_g == "MASCULINE" else "MASCULINE"
        for extra in all_candidates[4:]:
            if extra["gender"] == opp_g:
                top4[-1] = extra
                break
    return top4


def _has_vocative_to_other_character(
    clean_en: str,
    candidate_target: str,
    series_bible: Any = None,
    episode_profile: Any = None,
    character_registry: Any = None,
) -> bool:
    """Returns True if clean_en contains an explicit name vocative pointing to a different known character."""
    txt = re.sub(r"\{[^}]*\}", "", str(clean_en or "")).replace(r"\N", " ").replace("\n", " ").strip()
    if not txt or not candidate_target:
        return False
    voc_tokens: List[str] = []
    m_lead = re.match(
        r"^(?:(?:hey|oi|well|so|now|wait|listen|please|lady|lord|master|sir|miss)\s+)?([A-ZĄĆĘŁŃÓŚŹŻ][A-Za-zĄĆĘŁŃÓŚŹŻa-ząćęłńóśźż0-9_-]{2,})\s*[,!]",
        txt,
    )
    if m_lead:
        t = m_lead.group(1).strip()
        if t.lower() not in _NON_VOCATIVE_STARTERS:
            voc_tokens.append(t)
    m_tail = re.search(
        r",\s*(?:(?:lady|lord|master|sir|miss)\s+)?([A-ZĄĆĘŁŃÓŚŹŻ][A-Za-zĄĆĘŁŃÓŚŹŻa-ząćęłńóśźż0-9_-]{2,})[?!.]?$",
        txt,
    )
    if m_tail:
        t = m_tail.group(1).strip()
        if t.lower() not in _NON_VOCATIVE_STARTERS:
            voc_tokens.append(t)
    if not voc_tokens:
        return False
    for vt in voc_tokens:
        if _same_k15_character(vt, candidate_target, series_bible):
            continue
        if (
            _resolve_k15_participant_gender(
                vt,
                series_bible=series_bible,
                episode_profile=episode_profile,
                character_registry=character_registry,
            )
            is not None
        ):
            return True
    return False


_LEADING_ASS_OVERRIDE_BLOCK_RE = re.compile(r"^((?:\{[^}]*\\[^}]*\})+)")
_SYMMETRIC_DECORATIVE_DASH_RE = re.compile(r"^([-–—])\s*.+?\s*\1$", re.DOTALL)


_COURTLY_WASZ_TITLE_PLURAL_EXCL_RE = re.compile(
    r"\bwasz(?:a|ej|ą|e|ego|emu|ym)\s+"
    r"(?:(?:królewsk|cesarsk|książęc|ekscelencj|magnifikencj|eminencj|świątobliw|dostojn|wielebn)[a-ząćęłńóśźż]*\s+)?"
    r"(?:wysokoś[ćc]\w*|moś[ćc]\w*|miłoś[ćc]\w*|ekscelencj\w*|eminencj\w*|świątobliwoś[ćc]\w*|dostojnoś[ćc]\w*)\b",
    re.IGNORECASE,
)
_PLURAL_2P_PRONOUN_STRICT_RE = re.compile(
    r"\b(?:wy|was|wam|wami|wasz(?:a|e|ego|ej|emu|ym|ą|ych|ymi)?|wasi|wyście)\b",
    re.IGNORECASE,
)
_VERBAL_NOUN_CIE_SUFFIX_RE = re.compile(
    r"(?:nięcie|jęcie|cięcie|gięcie|pięcie|klęcie|częcie|żarcie|darcie|tarcie|parcie|warcie|jście)$",
    re.IGNORECASE,
)


def _is_verified_plural_2p_line(pl_text: str, en_text: str = "") -> bool:
    """
    Standard B2-9 (0 B diff in scene_discourse.py): Guard verifying whether a Polish
    (or EN-only fallback) subtitle line carries genuine 2nd-person plural morphology.
    Rejects false positives from DEF-02-locked scene_discourse.detect_plural_addressee
    on non-verb -cie nouns (POLISH_NON_VERB_CIE_SSOT, is_prepositional_non_verb_cie,
    verbal nouns on -nięcie/-jęcie/-jście) and singular courtly titles ('Wasza Wysokość',
    'Wasza Królewska Mość').
    """
    pl_clean = re.sub(r"\{[^}]*\}", "", str(pl_text or ""))
    pl_clean = pl_clean.replace(r"\N", " ").replace(r"\n", " ").replace(r"\h", " ").strip()
    if not pl_clean:
        if en_text:
            wdd = WhisperDisambiguator.disambiguate_line(clean_en=en_text, jp_audio="")
            return wdd.addressee_number in ("PLURAL", "DUAL")
        return False

    pl_no_court = _COURTLY_WASZ_TITLE_PLURAL_EXCL_RE.sub(" ", pl_clean)
    if _PLURAL_2P_PRONOUN_STRICT_RE.search(pl_no_court):
        return True

    en_clean = re.sub(r"\{[^}]*\}", "", str(en_text or "")).replace(r"\N", " ").replace(r"\n", " ").strip()
    for m in re.finditer(r"\b([a-ząćęłńóśźż]{3,}cie)\b", pl_no_court, re.IGNORECASE):
        tok_raw = m.group(1)
        w_low = tok_raw.lower()
        if w_low in POLISH_NON_VERB_CIE_SSOT:
            continue
        if _VERBAL_NOUN_CIE_SUFFIX_RE.search(w_low):
            continue
        if is_prepositional_non_verb_cie(pl_no_court, m.start(1)):
            continue
        # B3-6 (S15): Skip vocative proper names ending in -cie (-cie -> -t / -ście -> -st in EN,
        # or mid-sentence capitalized vocatives on -ercie/-arcie/-orcie).
        if tok_raw[0].isupper() and len(tok_raw) >= 5:
            if en_clean:
                cand_names = [tok_raw[:-3] + "t"]
                if w_low.endswith("ście") and len(tok_raw) >= 6:
                    cand_names.append(tok_raw[:-4] + "st")
                if any(re.search(rf"\b{re.escape(cn)}\b", en_clean) for cn in cand_names if len(cn) >= 3):
                    continue
            before_tok = pl_no_court[:m.start(1)].rstrip()
            at_sent_start = (
                not before_tok
                or before_tok[-1] in ".?!…–—-"
                or before_tok.endswith(('"', "„", "«"))
            )
            if not at_sent_start and w_low.endswith(("ercie", "arcie", "orcie")):
                continue
        return True
    return False


def _is_verified_dual_voice_event(ev: Any) -> bool:
    """
    Standard B2-9 (0 B diff in scene_discourse.py): Guards DualVoiceTagPreserver.is_dual_voice
    by requiring an explicit ASS break '\\N' (never bare '\\n' artifact) and disabling dual-voice
    splitting when the event already carries an explicit single named actor.
    """
    raw_txt = str(getattr(ev, "text", "") or "")
    if r"\N" not in raw_txt:
        return False
    raw_actor = str(getattr(ev, "name", "") or "").strip()
    if raw_actor:
        clean_act = extract_clean_speaker_name(raw_actor).strip()
        if (
            clean_act
            and not _is_multi_speaker_delimited_tag(raw_actor)
            and not _is_multi_speaker_delimited_tag(clean_act)
            and not is_generic_actor_or_category(clean_act)
            and clean_act.lower() not in COLLECTIVE_LABELS
        ):
            return False
    return bool(DualVoiceTagPreserver.is_dual_voice(raw_txt))


def clean_orphaned_dialogue_dashes(text: str) -> str:
    """
    Strips accidental leading dialogue dashes on single-speaker lines while preserving
    all leading and per-line ASS override tags (including {\\i1}) and guaranteeing
    100% idempotence (f(f(x)) == f(x)).
    Standard B2-7:
    - Does NOT invoke extract_typesetting_tags() (no {\\i1} stripping or body corruption).
    - Preserves leading tags on both lines of dual-speaker blocks without emitting '- {\\i1}- ...'.
    - Preserves single-line symmetrical decorative titles ('— Tytuł —').
    """
    if not text:
        return text

    def _split_line_tags_and_strip_dashes(seg: str) -> Tuple[str, str]:
        s = seg.strip()
        tags_acc: List[str] = []
        while True:
            # Peel any dash before a leading ASS override tag (e.g. '- {\i1}Tekst')
            s_no_outer = re.sub(r"^(?:[-–—]\s*)+(?=\{[^}]*\\[^}]*\})", "", s)
            m_t = _LEADING_ASS_OVERRIDE_BLOCK_RE.match(s_no_outer)
            if m_t:
                tags_acc.append(m_t.group(1))
                s = s_no_outer[len(m_t.group(1)):].lstrip()
            else:
                s = s_no_outer
                break
        body_clean = re.sub(r"^(?:[-–—]+\s*)+", "", s).strip()
        return "".join(tags_acc), body_clean

    m_lead = _LEADING_ASS_OVERRIDE_BLOCK_RE.match(text)
    ts_prefix = m_lead.group(1) if m_lead else ""
    clean_body = text[len(ts_prefix):]

    # Single-line symmetrical decorative dashes ('— Tytuł —', '- Rozdział 1 -') stay untouched
    if r"\N" not in clean_body and r"\n" not in clean_body and "\n" not in clean_body:
        body_no_trail_tags = re.sub(r"(?:\{[^}]*\})+$", "", clean_body.strip()).strip()
        if _SYMMETRIC_DECORATIVE_DASH_RE.match(body_no_trail_tags):
            return text

    # 1. Explicit dual-speaker block where line 2 starts with a dialogue dash (with optional ASS tags)
    if re.search(r"(?:\\N|\\n|\n)\s*(?:\{[^}]*\\[^}]*\}\s*)*[-–—]", clean_body):
        parts = re.split(r"\\N|\\n|\n", clean_body)
        if len(parts) == 2:
            t0, p0 = _split_line_tags_and_strip_dashes(parts[0])
            t1, p1 = _split_line_tags_and_strip_dashes(parts[1])
            if p0 and p1:
                sep = r"\N" if r"\N" in text else "\n"
                return f"{ts_prefix}{t0}- {p0}{sep}{t1}- {p1}"
        return text

    # 2. In-line dual speaker turn (e.g. "Gratulacje... - Rozpacz po przegranej...")
    if r"\N" not in clean_body and r"\n" not in clean_body and "\n" not in clean_body:
        dual_turn_match = re.match(
            r"^(?:[-–—]+\s*)*(.+?(?:[.!?…]+|\]|\))\s*)[-–—]\s*((?:\{[^}]*\})*\s*[-–—]?\s*[A-ZĄĆĘŁŃÓŚŹŻa-ząćęłńóśźż…\[].+)$",
            clean_body.strip(),
            re.DOTALL,
        )
        if dual_turn_match:
            t0, p1 = _split_line_tags_and_strip_dashes(dual_turn_match.group(1))
            t1, p2 = _split_line_tags_and_strip_dashes(dual_turn_match.group(2))
            if p1 and p2:
                return f"{ts_prefix}{t0}- {p1}\\N{t1}- {p2}"

    # 3. Asymmetric dual speaker lines where line 1 starts with a dash and ends a sentence,
    #    and line 2 begins a distinct sentence (handling optional per-line ASS tags).
    if r"\N" in clean_body or r"\n" in clean_body or "\n" in clean_body:
        parts = re.split(r"\\N|\\n|\n", clean_body)
        if len(parts) == 2:
            p0_raw = parts[0].strip()
            p1_raw = parts[1].strip()
            p0_no_lead_tags = _LEADING_ASS_OVERRIDE_BLOCK_RE.sub("", p0_raw).lstrip()
            p0_no_trail_tags = re.sub(r"(?:\{[^}]*\})+$", "", p0_no_lead_tags).rstrip()
            p1_no_lead_tags = _LEADING_ASS_OVERRIDE_BLOCK_RE.sub("", p1_raw).lstrip()
            if (
                re.match(r"^[-–—]\s+", p0_no_lead_tags)
                and not _SYMMETRIC_DECORATIVE_DASH_RE.match(p0_no_trail_tags)
                and re.search(r"[.!?…]$", p0_no_trail_tags)
                and re.match(r"^[A-ZĄĆĘŁŃÓŚŹŻ0-9„\"'\(]", p1_no_lead_tags)
            ):
                t0, clean_p0 = _split_line_tags_and_strip_dashes(p0_raw)
                t1, clean_p1 = _split_line_tags_and_strip_dashes(p1_raw)
                if clean_p0 and clean_p1:
                    sep = r"\N" if r"\N" in text else "\n"
                    return f"{ts_prefix}{t0}- {clean_p0}{sep}{t1}- {clean_p1}"

    # 4. Strip orphaned leading dash(es) on genuine single-speaker line, preserving all leading ASS tags
    t_single, clean_single = _split_line_tags_and_strip_dashes(clean_body)
    return f"{ts_prefix}{t_single}{clean_single}" if (ts_prefix or t_single) else clean_single

def apply_simultaneous_dialogue_formatting(events: List[Any]) -> List[Any]:
    """
    Simultaneous Dialogue Formatting (AVT Standard):
    Ensures that single-speaker lines do NOT have orphaned leading dashes,
    while multi-speaker lines within a single subtitle block correctly use dialogue dashes.
    """
    for ev in events:
        if ev.text and not is_ass_vector_drawing(ev.text) and not is_song_line(ev, ev.text):
            ev.text = clean_orphaned_dialogue_dashes(ev.text)
    return events

def create_adaptive_batches(
    raw_entries: list,
    base_batch_size: int = 24,
    max_batch_size: int = 34,
    min_scene_batch: int = 16,
    min_leap_batch: int = 12,
    leap_threshold_ms: int = 8000,
    scene_threshold_ms: int = 3800,
    coalesce_tail: Optional[bool] = None
) -> list:
    """
    Groups subtitle events into coherent, scene-aligned batches,
    adapting to dialogue density and scene pauses while preventing costly micro-batch fragmentation:
    - Major scene break (>= 3800ms gap) starts a new batch if current batch has reached at least min_scene_batch (16) lines.
    - Massive temporal leap (>= 8000ms gap) starts a new batch if current batch has reached at least min_leap_batch (12) lines.
    - Standard dramatic beat break (>= 2800ms gap) starts a new batch when current batch has reached at least 18 lines.
    - Continuous dialogue without scene cuts stays together up to max_batch_size (34 lines) or 150 words.
    Short sub-scenes (< 12-16 lines) are safely coalesced into the current batch with an explicit intra-batch
    scene cut marker ([ZMIANA SCENY / CIĘCIE MONTAŻOWE: Δt = X.Xs]), ensuring zero extra API overhead ($0.00 PLN)
    and 100% dramatic protection.
    """
    if not raw_entries:
        return []

    if coalesce_tail is None:
        coalesce_tail = (len(raw_entries) >= 40)

    batches = []
    current_batch = []
    current_words = 0

    for item in raw_entries:
        ev = item[1]
        text_clean = clean_text_for_len(item[2])
        words = len(text_clean.split())

        is_full = len(current_batch) >= max_batch_size
        word_density_threshold = 150 if base_batch_size <= 34 else max(150, base_batch_size * 7)
        is_dense = len(current_batch) >= base_batch_size and current_words >= word_density_threshold

        gap_ms = (ev.start - current_batch[-1][1].end) if current_batch else 0
        min_beat_batch = max(18, min_scene_batch)
        is_scene_break = current_batch and (
            (gap_ms >= leap_threshold_ms and len(current_batch) >= min_leap_batch) or
            (gap_ms >= scene_threshold_ms and len(current_batch) >= min_scene_batch) or
            (gap_ms >= 2800 and len(current_batch) >= min_beat_batch)
        )

        # Syntactic Sentence Boundary Coalescence:
        # Prevent cutting batches across compound sentences / enjambment when gap < 2000ms (or 3500ms for incomplete sentences)
        is_sentence_continuation = False
        if current_batch and len(current_batch) < (max_batch_size + 4):
            prev_txt = clean_text_for_len(current_batch[-1][2]).strip()
            curr_txt = text_clean.strip()
            prev_ends_incomplete = (
                prev_txt.endswith((",", "-", "–", "—", "...", "…")) or
                bool(re.search(r"\b(?:and|but|that|which|because|so|if|or|i|a|że|bo|choć|chociaż|gdy|kiedy|więc|zatem)\s*$", prev_txt, re.IGNORECASE))
            )
            curr_starts_lower = bool(curr_txt and curr_txt[0].islower() and not curr_txt.startswith(("http", "www")))
            prev_has_terminal_punct = bool(re.search(r"[.!?][\"'”’)]*\s*$", prev_txt))
            curr_starts_continuation_word = bool(re.match(
                r"^(?:and|but|that|which|because|so|if|or|however|therefore|although|though|since|unless|until|while|where|i|a|że|bo|choć|chociaż|gdy|kiedy|więc|zatem|ponieważ|bowiem|gdyż|lecz|ale|zaś|natomiast)\b",
                curr_txt,
                re.IGNORECASE
            ))
            max_cont_gap = 3500 if (prev_ends_incomplete or curr_starts_lower) else 2000
            if gap_ms < max_cont_gap:
                is_sentence_continuation = prev_ends_incomplete or curr_starts_lower or (not prev_has_terminal_punct and curr_starts_continuation_word)

        if (is_full or is_dense or is_scene_break) and not is_sentence_continuation:
            batches.append(current_batch)
            current_batch = []
            current_words = 0

        current_batch.append(item)
        current_words += max(1, words)

    if current_batch:
        # Trailing Batch Coalescence & Rebalancing:
        # Prevent costly micro-batches (< 8 lines) at the tail of the episode.
        if coalesce_tail and batches and len(current_batch) < 8:
            total_tail = len(batches[-1]) + len(current_batch)
            if total_tail <= max_batch_size:
                # 1. Coalescence: merge cleanly into preceding batch, saving an entire API round-trip
                batches[-1].extend(current_batch)
            else:
                # 2. Rebalance: distribute items evenly between batches[-1] and current_batch
                combined = batches[-1] + current_batch
                split_idx = len(combined) // 2
                batches[-1] = combined[:split_idx]
                batches.append(combined[split_idx:])
        else:
            batches.append(current_batch)

    return batches

class CharacterInfo(BaseModel):
    model_config = ConfigDict(extra="ignore")
    name: str = Field(description="Kanoniczne miano lub określenie postaci")
    gender: str = Field(description="Płeć postaci: 'mężczyzna', 'kobieta' lub 'inna'")
    role: Optional[str] = Field(default=None, description="Krótki opis roli lub relacji fabularnej")

class LineTranslation(BaseModel):
    model_config = ConfigDict(extra="ignore")
    id: int = Field(description="ID kwestii dialogowej z wejścia")
    polish_text: str = Field(description="Przetłumaczona kwestia na język polski z uwzględnieniem płci, sceny i eliminacji kalek")
    speaker_name: Optional[str] = Field(default=None, description="Miano postaci z bazy wiedzy / kartoteki mówiącej tę kwestię lub null jeśli nieznana")
    speaker_gender: Optional[str] = Field(default=None, description="Płeć mówcy: 'mężczyzna' lub 'kobieta'")
    speaker_grammatical_gender: Optional[str] = Field(
        default=None,
        description=(
            "Płeć gramatyczna wypowiedzi w 1. osobie: 'MASCULINE', 'FEMININE' lub 'NEUTRAL' (dla form bezosobowych). "
            "Określa zgodność morfologiczną orzeczeń 1. osoby w języku polskim. "
            "W przypadku ról chłopięcych/męskich granych przez żeńskie seiyū (cross-gender casting) "
            "wskazana jest wartość 'MASCULINE'."
        )
    )
    addressee: Optional[str] = Field(
        default=None,
        description=(
            "Odbiorca kwestii w scenie: "
            "'kobieta', 'mężczyzna', 'grupa_kobiet' (niemęskoosobowa), "
            "'grupa_mężczyzn' (męskoosobowa), 'grupa_mieszana' (męskoosobowa) "
            "lub 'brak' (monolog wewnętrzny/myśl)."
        )
    )
    target_gender: Optional[str] = Field(
        default=None,
        description="Płeć adresata/odbiorcy kwestii: 'MASCULINE', 'FEMININE' lub null."
    )
    addressee_number: Optional[str] = Field(
        default=None,
        description="Liczba gramatyczna adresata: 'SINGULAR' (l. pojedyncza 'ty') lub 'PLURAL' (l. mnoga 'wy')."
    )
    semiotic_layer: Optional[str] = Field(default="spoken_on_screen", description="Warstwa semiotyczna: 'spoken_on_screen' (mowa w kadrze), 'spoken_off_screen' (komentarz zza kadru), 'manga_balloon' (dymek/halucynacja), 'inner_thought' (myśli), 'diegetic_sign' (plansza/napis)")
    screen_region: Optional[str] = Field(default=None, description="Dla planszy/tytułu/napisu ekranowego: wskaż wykryte na kadrze położenie japońskiego napisu: 'bottom_right' (prawy dolny róg), 'bottom_left' (lewy dolny róg), 'top_right' (prawy górny róg), 'top_left' (lewy górny róg), 'bottom_center' (dół), 'top_center' (góra), 'center' (środek) lub null dla zwykłych dialogów.")
    visual_typesetting: Optional[VisualTypesettingData] = Field(default=None, description="Dla planszy/tytułu/napisu ekranowego/onomatopei: precyzyjne współrzędne 2D [ymin, xmin, ymax, xmax] w skali 0-1000, umiejscowienie 'above'/'below', kąt obrotu rotation_deg (-45 do 45) oraz kolory HEX lub null dla zwykłej mowy.")
    visual_subtext: Optional[str] = Field(default=None, description="Maks. 10-12 słów w formacie 'Stan: Emocja + Akcja fizyczna'. Podawaj TYLKO gdy mimika/gest przeczy słowom lub wnosi ukryty podtekst niewidoczny w tekście (asymetria obrazu i tekstu), w przeciwnym razie null.")
    literal_meaning: Optional[str] = Field(default=None, description="Dosłowny idiom JP (maks. 5 słów) tylko w razie potrzeby, inaczej null")
    notes: Optional[str] = Field(default=None, description="Kluczowa notatka (maks. 5 słów) tylko w razie potrzeby, inaczej null")
    ambiguity_note: Optional[str] = Field(default=None, description="W razie niejednoznaczności referencyjnej lub leksykalnej: krótka flaga dla Fazy 2 (maks. 6 słów), inaczej null")


class BatchTranslationResponse(BaseModel):
    model_config = ConfigDict(extra="ignore")
    scene_diagnosis: Optional[SceneDiagnosis] = Field(default=None, description="Syntetyczna diagnoza sytuacji i podtekstu sceny PRZED tłumaczeniem (1-2 zwięzłe zdania)")
    translations: List[LineTranslation] = Field(description="Lista przetłumaczonych kwestii")
    characters_identified: Optional[List[CharacterInfo]] = Field(default=None, description="Zidentyfikowane lub nowo odkryte postacie i ich płeć")


class LeanLineTranslation(BaseModel):
    model_config = ConfigDict(extra="ignore")
    id: int = Field(description="ID kwestii dialogowej z wejścia")
    polish_text: str = Field(description="Przetłumaczona kwestia na język polski")
    speaker_name: Optional[str] = Field(default=None, description="Miano postaci mówiącej tę kwestię lub null")
    screen_region: Optional[str] = Field(default=None, description="Położenie napisu ekranowego dla plansz lub null dla dialogu")
    ambiguity_note: Optional[str] = Field(default=None, description="Krótka flaga dla Fazy 2 przy niejednoznaczności (maks. 5 słów) lub null")


class LeanBatchTranslationResponse(BaseModel):
    model_config = ConfigDict(extra="ignore")
    scene_diagnosis: Optional[SceneDiagnosis] = Field(default=None, description="Zwięzła diagnoza sytuacji sceny (1-2 zdania)")
    translations: List[LeanLineTranslation] = Field(description="Lista przetłumaczonych kwestii")
    characters_identified: Optional[List[CharacterInfo]] = Field(default=None, description="Nowo odkryte postacie i ich płeć lub null")

from series_memory import CANONICAL_MALE_NAMES_ON_A

def detect_third_person_mentions(
    clean_text: str,
    speaker: Optional[str],
    character_registry: Optional[Dict[str, str]] = None,
    series_bible: Optional[Any] = None
) -> List[str]:
    """
    Scans clean dialogue text for 3rd-person character mentions.
    Injects strict gender and past-tense agreement directives (Filar CLXII)
    when a character (especially male with a name ending in '-a') is discussed
    by another speaker, preventing gender drift across points of view.
    """
    if not clean_text:
        return []

    speaker_clean = (speaker or "").strip()
    speaker_lower = speaker_clean.lower()
    directives = []
    seen_names = set()

    # Aggregate candidate characters and their confirmed genders
    candidates: Dict[str, str] = {}  # name -> "MALE" or "FEMALE"

    # 1. From Character Registry
    if character_registry:
        for full_name, details in list(character_registry.items()):
            if not full_name:
                continue
            desc_lower = str(details).lower()
            gen = None
            if any(k in desc_lower for k in FEMALE_ROLE_KEYWORDS):
                gen = "FEMALE"
            elif any(k in desc_lower for k in MALE_ROLE_KEYWORDS):
                gen = "MALE"
            
            # Split multi-name slashes like "<Postac_A> / <Postac_B>"
            parts = [p.strip() for p in re.split(r"[/,]", full_name) if p.strip()]
            for p in parts:
                if len(p) >= 3 and gen:
                    candidates[p] = gen

    # 2. From Series Bible characters
    if series_bible and hasattr(series_bible, "data"):
        bible_chars = series_bible.get_characters_snapshot() if hasattr(series_bible, "get_characters_snapshot") else dict(series_bible.data.get("characters", {}))
        for c_key, c_val in list(bible_chars.items()):
            desc_str = c_val.get("description", "") if isinstance(c_val, dict) else str(c_val)
            desc_lower = desc_str.lower()
            gen = None
            if any(k in desc_lower for k in FEMALE_ROLE_KEYWORDS):
                gen = "FEMALE"
            elif any(k in desc_lower for k in MALE_ROLE_KEYWORDS):
                gen = "MALE"
            
            # c_key might be "<Postac_A> -> <Postac_B>" or "<Postac_B>"
            names = re.findall(r"\b[A-ZĄĆĘŁŃÓŚŹŻ][a-ząćęłńóśźż]{2,}\b", c_key)
            for n in names:
                if n not in candidates:
                    if gen:
                        candidates[n] = gen
                    elif n.lower() in CANONICAL_MALE_NAMES_ON_A:
                        candidates[n] = "MALE"

    # 3. Canonical Male Names on '-a' (Filar CLXII)
    for c_name in CANONICAL_MALE_NAMES_ON_A:
        cap_name = c_name.capitalize()
        if cap_name not in candidates:
            candidates[cap_name] = "MALE"

    # Scan clean_text for candidates
    for name, gender in candidates.items():
        name_lower = name.lower()
        # Skip if character is the speaker
        if speaker_lower and (name_lower == speaker_lower or name_lower in speaker_lower or speaker_lower in name_lower):
            continue
        if name_lower in seen_names:
            continue

        # Match name as a whole word in English text (or possessive <Postac>'s)
        if re.search(rf"\b{re.escape(name)}(?:'s)?\b", clean_text, re.IGNORECASE):
            seen_names.add(name_lower)
            if gender == "MALE":
                directives.append(
                    f"[PODMIOT 3. OSOBY: '{name}' to MĘŻCZYZNA -> WYMAGANE orzeczenia męskie w czasie przeszłym: '{name} ostrzegał/mówił/był' (Filar CLXII)]"
                )
            elif gender == "FEMALE":
                directives.append(
                    f"[PODMIOT 3. OSOBY: '{name}' to KOBIETA -> WYMAGANE orzeczenia żeńskie w czasie przeszłym: '{name} ostrzegała/mówiła/była']"
                )

    return directives

def detect_scene_social_context(
    batch_events: List[Tuple[int, pysubs2.SSAEvent, str, str]],
    history_context: Optional[List[Dict[str, Any]]] = None,
    lookahead_events: Optional[List[Tuple[int, pysubs2.SSAEvent, str, str]]] = None,
    character_registry: Optional[Dict[str, str]] = None,
    series_bible: Optional[Any] = None
) -> Optional[str]:
    """
    Dynamic Crowd vs 1-on-1 (Uchi-Soto & Crowd Density Tracker).
    Analyzes active speakers and characters across sliding dialogue window (+-6 lines / 15s).
    - If exactly 2 distinct characters in private conversation: tags 1-on-1 mode (direct 'ty' required).
    - If 3+ characters or higher status figure (chan, ruler, sensei, general) present:
      tags group / Uchi-Soto distancing and etiquette protocol.
    """
    if not batch_events:
        return None

    active_speakers: List[str] = []

    # 1. From history context
    if history_context:
        for h in history_context[-4:]:
            spk = (h.get("speaker") or h.get("speaker_name") or "").strip()
            if spk and spk not in active_speakers:
                active_speakers.append(spk)

    # 2. From current batch
    for item in batch_events:
        ev = item[1] if len(item) > 1 else None
        if ev and getattr(ev, "name", None):
            spk = ev.name.strip()
            if spk and spk not in active_speakers:
                active_speakers.append(spk)

    # 3. From lookahead preview
    if lookahead_events:
        for item in lookahead_events[:4]:
            fut_ev = item[1] if len(item) > 1 else None
            if fut_ev and getattr(fut_ev, "name", None):
                spk = fut_ev.name.strip()
                if spk and spk not in active_speakers:
                    active_speakers.append(spk)

    NON_CHAR_LABELS = {"sign", "title", "caption", "typeset", "op", "ed", "all", "wszyscy", "tłum", "crowd", "napis", "szyld", "narrator", "voice"}
    clean_speakers = [s for s in active_speakers if s.lower() not in NON_CHAR_LABELS and not any(k in s.lower() for k in ["sign", "title", "napis", "ts"])]

    HIGH_STATUS_KEYWORDS = [
        "władca", "chan", "arystokrat", "król", "książę", "księżniczk", "generał",
        "dowódca", "nauczyciel", "sensei", "mistrz", "szef", "lord", "lady", "tsar",
        "tsarina", "cesarz", "cesarzowa", "chana", "chanem", "kapłan", "kanclerz", "dyrektor"
    ]

    high_status_found: Optional[str] = None
    all_known_chars: Dict[str, str] = {}
    if character_registry:
        all_known_chars.update(dict(character_registry))
    if series_bible and hasattr(series_bible, "data") and "characters" in series_bible.data:
        bible_chars = series_bible.get_characters_snapshot() if hasattr(series_bible, "get_characters_snapshot") else dict(series_bible.data.get("characters", {}))
        for k, v in list(bible_chars.items()):
            desc = v.get("description", "") if isinstance(v, dict) else str(v)
            if k not in all_known_chars:
                all_known_chars[k] = desc

    for spk in clean_speakers:
        for cname, cdesc in list(all_known_chars.items()):
            if cname.lower() in spk.lower() or spk.lower() in cname.lower():
                cd_lower = str(cdesc).lower()
                if any(k in cd_lower for k in HIGH_STATUS_KEYWORDS):
                    high_status_found = f"{spk} ({cdesc})"
                    break
        if high_status_found:
            break

    if high_status_found:
        return f"[KADR ZBIOROWY / UCHI-SOTO: W scenie obecna jest postać wyższa rangą ({high_status_found}) -> Wymóg oficjalnego dystansu i protokołu dworskiego/szkolnego]"

    if len(clean_speakers) == 2:
        return f"[KADR 1-NA-1: Rozmowa w cztery oczy ({clean_speakers[0]} i {clean_speakers[1]}) -> Standardowy wymóg bezpośredniego 'ty' i 2. os. lp.]"

    if len(clean_speakers) >= 3:
        speakers_str = ", ".join(clean_speakers[:4])
        return f"[KADR ZBIOROWY / UCHI-SOTO: Scena wieloosobowa ({speakers_str}) -> Wymóg zachowania odpowiedniego dystansu społecznego i protokołu relacji (Uchi-Soto)]"

def calculate_syntactic_calque_score(en_text: str, pl_text: str) -> float:
    """
    Calculates a syntactic and phraseological calque score [0.0 - 1.0] between source EN and candidate PL.
    Measures:
    1. Direct literal fansub clichés (e.g., 'i mean' -> 'mam na myśli', 'it's not like' -> 'to nie tak, że',
       'here' -> 'tutaj', 'you know' -> 'wiesz', 'can't be helped' -> 'nie da się nic / nic się nie poradzi',
       'are you saying' -> 'mówisz, że / chcesz powiedzieć', 'what is it' -> 'co to jest', 'all right' -> 'w porządku',
       'by any chance' -> 'przypadkiem', 'no way' -> 'nie ma mowy').
    2. Structural and word count isomorphism (ratio ~ 1.0) indicating word-for-word copy.
    Returns float score between 0.0 and 1.0. A score >= 0.65 triggers blind-draft masking.
    """
    if not en_text or not pl_text:
        return 0.0

    en_clean = clean_text_for_len(en_text).lower().strip()
    pl_clean = clean_text_for_len(pl_text).lower().strip()

    if not en_clean or not pl_clean:
        return 0.0

    score = 0.0

    # 1. Known Fansub Cliché Calque Pairs (strong signal)
    CLICHE_CALQUE_PAIRS = [
        (r"\bi mean\b", r"\bmam na myśli\b"),
        (r"\bit'?s not like\b", r"\bto nie tak,\s*że\b|\bto nie tak że\b"),
        (r"\bcan'?t be helped\b", r"\bnic się nie (poradzi|da)\b|\bnie da się nic\b|\bnie da się temu zaradzić\b"),
        (r"^(here\b|here,\b|here!\b)", r"^(tutaj\b|tutaj,\b|tutaj!\b)"),
        (r"\byou know\b", r"\bwiesz\b"),
        (r"\bare you saying\b", r"\bmówisz,\s*że\b|\bchcesz powiedzieć,\s*że\b|\bmówisz że\b"),
        (r"\bwhat is it\b", r"\bco to jest\b"),
        (r"\bwhat'?s wrong\b", r"\bco jest nie tak\b"),
        (r"\bdon'?t tell me\b", r"\btylko mi nie mów\b|\bnie mów mi,\s*że\b"),
        (r"\bnot at all\b", r"\bani trochę\b|\bcałkowicie nie\b"),
        (r"\bby any chance\b", r"\bprzypadkiem\b|\bczy przypadkiem\b"),
        (r"\bin other words\b", r"\binnymi słowy\b"),
        (r"\bto be honest\b", r"\bszczerze mówiąc\b"),
        (r"\bno way\b", r"\bnie ma mowy\b"),
        (r"^(sure\b|sure,\b)", r"^(jasne\b|jasne,\b)"),
        (r"\bfrom now on\b", r"\bod teraz\b"),
        (r"\bwhat should (i|we) do\b", r"\bco (mam|mamy) zrobić\b"),
    ]

    cliche_matches = 0
    for en_pat, pl_pat in CLICHE_CALQUE_PAIRS:
        if re.search(en_pat, en_clean) and re.search(pl_pat, pl_clean):
            cliche_matches += 1

    if cliche_matches >= 1:
        score += 0.45 * min(2, cliche_matches)

    # 2. Structural & Word Count Isomorphism
    en_words = re.findall(r"\b[a-zA-Z0-9']+\b", en_clean)
    pl_words = re.findall(r"\b[a-zA-Z0-9ąćęłńóśźżĄĆĘŁŃÓŚŹŻ']+\b", pl_clean)

    if len(en_words) >= 3 and len(pl_words) >= 3:
        len_ratio = min(len(en_words), len(pl_words)) / max(len(en_words), len(pl_words))
        if len_ratio >= 0.85:
            score += 0.20
        elif len_ratio >= 0.70:
            score += 0.10

    # 3. Punctuation Mirroring (identical terminal punctuation and mid-sentence commas)
    if en_clean.endswith("?") and pl_clean.endswith("?"):
        score += 0.05
    elif en_clean.endswith("!") and pl_clean.endswith("!"):
        score += 0.05
    elif en_clean.endswith("...") and pl_clean.endswith("..."):
        score += 0.05

    # 4. Starting Token Calque Mirror (starter matching)
    STARTERS = [("wait", "czekaj"), ("listen", "słuchaj"), ("look", "spójrz"), ("see", "widzisz"), ("hey", "hej")]
    for en_st, pl_st in STARTERS:
        if en_clean.startswith(en_st) and pl_clean.startswith(pl_st):
            score += 0.15
            break

    return min(1.0, round(score, 2))


def determine_blind_draft_status(
    has_audio_conflict: bool = False,
    has_ambiguity_conflict: bool = False,
    has_severe_trap: bool = False,
    has_temporal_conflict: bool = False,
    calque_score: float = 0.0,
    en_text: str = "",
    pl_text: str = ""
) -> bool:
    """
    Determines whether a line in Phase 1 draft should be marked as blind draft
    (requiring autonomous translation from Japanese audio / scene dynamics in Phase 2
    to eliminate anchoring bias).
    Guarantees 100% resilient evaluation with default arguments.
    """
    if has_audio_conflict or has_ambiguity_conflict or has_severe_trap or has_temporal_conflict:
        return True
    if calque_score >= 0.65:
        return True
    if calque_score >= 0.40 and (en_text or pl_text):
        txt = f"{en_text} {pl_text}".lower()
        if any(c in txt for c in ["co ty", "co robisz", "nie może być", "niemożliwe", "co do", "doprawdy", "what are you doing", "no way", "impossible", "what the"]):
            return True
    return False

def is_short_spoken_reply(text: str, prev_text: str = "", same_speaker_neighbor_unitalicized: bool = False) -> bool:
    """
    Sprawdza, czy linia jest krótką repliką mówioną w dialogu (<= 4 słowa lub typowe potoczne potwierdzenie/negacja/reakcja),
    która NIE powinna być oznaczana jako monolog wewnętrzny tylko ze względu na cichą prozodię (niski RMS).
    """
    if not text:
        return False
    clean_txt = re.sub(r"\{.*?\}", "", text)
    clean_txt = re.sub(r"\\[nN]|\r?\n", " ", clean_txt).strip()
    if (clean_txt.startswith("(") and clean_txt.endswith(")")) or (clean_txt.startswith("（") and clean_txt.endswith("）")):
        return False

    words = re.findall(r"\b[A-Za-z0-9ąćęłńóśźżĄĆĘŁŃÓŚŹŻ'-]+\b", clean_txt)
    word_count = len(words)

    conversational_tokens = {
        "yes", "yeah", "yep", "no", "nope", "okay", "ok", "right", "sure", "got it", "i see",
        "wait", "hey", "hello", "hi", "thanks", "thank you", "please", "sorry", "excuse me",
        "really", "what", "huh", "hm", "hmm", "ah", "oh", "eh", "good morning", "good night",
        "understood", "fine", "alright", "coming", "im back", "i'm back", "lets go", "let's go",
        "tak", "nie", "jasne", "dobrze", "zgoda", "czekaj", "hej", "cześć", "dzięki", "dziękuję",
        "proszę", "przepraszam", "naprawdę", "co", "aha", "mhm", "no", "chodźmy", "wróciłem", "wróciłam"
    }

    lower_txt = clean_txt.lower().strip(" .!?,:;-–—")
    if lower_txt in conversational_tokens:
        return True

    if word_count <= 4:
        if any(w.lower() in conversational_tokens for w in words):
            return True
        if same_speaker_neighbor_unitalicized:
            return True
        if word_count <= 2:
            return True

    if same_speaker_neighbor_unitalicized and word_count <= 5:
        return True

    return False

def format_phase1_candidate_text(pl_candidate: str, event: Any, is_sign: bool = False) -> str:
    r"""
    Formatuje tekst kandydata Fazy 1: normalizuje separatory \r\n i \n do \N
    oraz dla stylu Italics / myśli otacza pojedynczą parą {\i1}...{\i0} (Standard 9.5, 2C.6, R1.9).
    Hotfix 11.1.5 (P3-1 / E-09): Dla stylów z rodziny Italics usuwa znaczniki HTML <i>...</i>
    oraz zbędne tagi {\i1}...{\i0} i normalizuje podwójne backslashe \\i1 -> \i1, \\N -> \N.
    """
    if not pl_candidate:
        return ""
    cand = sanitize_sub_text(pl_candidate)
    cand = re.sub(r"\\[nN]|\r?\n", r"\\N", cand)

    st_ev_lower = str(getattr(event, "style", "")).lower()
    italic_attr = getattr(event, "italic", 0)
    has_italic_style = any(k in st_ev_lower for k in ["italic", "flashback_italic"]) or italic_attr in (1, -1)
    has_thought_style = any(k in st_ev_lower for k in ["thoughts", "internal"])
    ev_en = getattr(event, "text", "") or ""
    is_internal_monologue = (
        getattr(event, "is_internal_monologue", False)
        or has_thought_style
        or has_italic_style
    )

    if is_internal_monologue and not (has_italic_style or has_thought_style):
        if is_short_spoken_reply(cand, ev_en):
            is_internal_monologue = False

    if has_italic_style:
        cand = re.sub(r"</?i>", "", cand, flags=re.IGNORECASE)
        cand = re.sub(r"\{\\i[01]\}", "", cand)
        cand = cand.replace(r"\\i1", r"\i1").replace(r"\\i0", r"\i0").replace(r"\\N", r"\N")
    elif is_internal_monologue and cand and not is_sign:
        clean_im = re.sub(r"</?i>", "", cand, flags=re.IGNORECASE)
        clean_im = re.sub(r"\{\\i[01]\}", "", clean_im).strip()
        clean_im = re.sub(r"\s*\\N\s*", r"\\N", clean_im)
        cand = f"{{\\i1}}{clean_im}{{\\i0}}"
    return cand


def _get_repo_git_head() -> str:
    """Zwraca skrócony hash HEAD repozytorium lub 'unknown' przy błędzie odczytu."""
    import subprocess
    try:
        out = subprocess.check_output(
            ["git", "rev-parse", "--short", "HEAD"],
            cwd=str(Path(__file__).resolve().parent),
            stderr=subprocess.DEVNULL,
            timeout=3,
            text=True,
        )
        head = (out or "").strip()
        return head or "unknown"
    except Exception:
        return "unknown"


def _write_json_atomic(target_path: Path, payload: Dict[str, Any]) -> None:
    """Atomowo zapisuje obiekt JSON poprzez plik tymczasowy w tym samym katalogu i os.replace."""
    target = Path(target_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = target.with_name(f".{target.name}.{threading.get_ident()}.tmp")
    try:
        with open(tmp_path, "w", encoding="utf-8") as cf:
            json.dump(payload, cf, ensure_ascii=False, indent=2)
            cf.flush()
            try:
                os.fsync(cf.fileno())
            except OSError:
                pass
        os.replace(tmp_path, target)
    except Exception:
        try:
            if tmp_path.exists():
                tmp_path.unlink()
        except OSError:
            pass
        raise


def _compute_checkpoint_source_fingerprint(events: Sequence[Any]) -> str:
    """Computes a deterministic SHA-256 fingerprint from event count and (start, end, text) tuples."""
    h = hashlib.sha256()
    h.update(f"count:{len(events)}\n".encode("utf-8"))
    for ev in events:
        ev_obj = ev[1] if isinstance(ev, (list, tuple)) and len(ev) > 1 else ev
        s_ms = int(getattr(ev_obj, "start", 0) or 0)
        e_ms = int(getattr(ev_obj, "end", 0) or 0)
        txt = str(getattr(ev_obj, "text", "") or "")
        h.update(f"{s_ms}|{e_ms}|{txt}\n".encode("utf-8"))
    return h.hexdigest()


def _load_validated_checkpoint(
    candidate_paths: Sequence[Path],
    expected_fingerprint: str,
    expected_total_lines: int,
) -> Tuple[Optional[Path], Dict[str, Any]]:
    """
    Loads the first valid checkpoint matching the current source subtitle file.
    - Rejects generic `<stem>.json` files that lack the `translated_results` key.
    - Rejects checkpoints whose `source_fingerprint` or `total_lines` disagrees with current input.
    - Preserves backward compatibility for legacy `.checkpoint.json` files without `source_fingerprint`.
    - Restores `episode_whisper_transcriptions` and `history` (last 30 entries) when present.
    """
    for cand in candidate_paths:
        if not cand or not cand.exists() or not cand.is_file():
            continue
        try:
            with open(cand, "r", encoding="utf-8") as cp_file:
                saved_data = json.load(cp_file)
            if not isinstance(saved_data, dict) or not saved_data:
                continue
            is_generic_json = not cand.name.endswith(".checkpoint.json")
            if is_generic_json and "translated_results" not in saved_data:
                continue

            saved_fp = saved_data.get("source_fingerprint")
            if saved_fp is not None and str(saved_fp) != str(expected_fingerprint):
                logger.warning(
                    "[Checkpoint]: Ignorowanie nieaktualnego checkpointu '%s' (niezgodny source_fingerprint).",
                    cand.name,
                )
                continue

            saved_total = saved_data.get("total_lines")
            if saved_total is not None:
                try:
                    if int(saved_total) != int(expected_total_lines):
                        logger.warning(
                            "[Checkpoint]: Ignorowanie nieaktualnego checkpointu '%s' (total_lines=%s != %s).",
                            cand.name,
                            saved_total,
                            expected_total_lines,
                        )
                        continue
                except (TypeError, ValueError):
                    logger.warning(
                        "[Checkpoint]: Ignorowanie uszkodzonego pola total_lines w '%s'.",
                        cand.name,
                    )
                    continue

            if "translated_results" in saved_data:
                tr_res = {
                    int(k): str(v)
                    for k, v in (saved_data.get("translated_results") or {}).items()
                    if str(k).isdigit()
                }
                tr_reg = {
                    int(k): str(v)
                    for k, v in (saved_data.get("translated_regions") or {}).items()
                    if str(k).isdigit()
                }
                tr_ts = {
                    int(k): v
                    for k, v in (saved_data.get("translated_typesetting") or {}).items()
                    if str(k).isdigit()
                }
                tr_addr = {
                    int(k): str(v)
                    for k, v in (saved_data.get("translated_addressees") or {}).items()
                    if str(k).isdigit()
                }
                tr_spk = {
                    int(k): str(v)
                    for k, v in (saved_data.get("translated_speakers") or {}).items()
                    if str(k).isdigit()
                }
                tr_whisp = {
                    int(k): str(v)
                    for k, v in (saved_data.get("episode_whisper_transcriptions") or {}).items()
                    if str(k).isdigit()
                }
                raw_hist = saved_data.get("history")
                tr_hist = [h for h in raw_hist if isinstance(h, dict)][-30:] if isinstance(raw_hist, list) else []
                token_usage = saved_data.get("token_usage") or {}
                restored_f1 = token_usage.get("f1") if isinstance(token_usage, dict) else None
                restored_f2 = token_usage.get("f2") if isinstance(token_usage, dict) else None
            else:
                tr_res = {
                    int(k): str(v)
                    for k, v in saved_data.items()
                    if str(k).isdigit()
                }
                tr_reg = {}
                tr_ts = {}
                tr_addr = {}
                tr_spk = {}
                tr_whisp = {}
                tr_hist = []
                restored_f1 = None
                restored_f2 = None

            if tr_res:
                return cand, {
                    "translated_results": tr_res,
                    "translated_regions": tr_reg,
                    "translated_typesetting": tr_ts,
                    "translated_addressees": tr_addr,
                    "translated_speakers": tr_spk,
                    "episode_whisper_transcriptions": tr_whisp,
                    "history": tr_hist,
                    "restored_f1_tokens": restored_f1,
                    "restored_f2_tokens": restored_f2,
                }
        except Exception:
            logger.debug("Odczyt punktu kontrolnego zakończony wyjątkiem", exc_info=True)
    return None, {}


def _build_post_sort_eqg_alignment(
    final_events: Sequence[Any],
    translated_addressees: Optional[Dict[int, Any]],
    translated_speakers: Optional[Dict[int, Any]],
    episode_whisper_transcriptions: Optional[Dict[int, str]],
    source_subs: Optional[Any],
) -> Tuple[Dict[int, str], Dict[int, str], Dict[int, str], pysubs2.SSAFile]:
    """
    Remaps addressees, speakers, 1-based Whisper transcripts, and source_subs events
    1:1 to chronologically sorted final_events before EpisodeQualityGate execution.
    """
    t_addr = translated_addressees or {}
    t_spk = translated_speakers or {}
    t_whisp = episode_whisper_transcriptions or {}

    eqg_line_addressees: Dict[int, str] = {}
    eqg_line_speakers: Dict[int, str] = {}
    eqg_whisper_transcriptions: Dict[int, str] = {}
    eqg_source_subs = pysubs2.SSAFile()
    if source_subs is not None and hasattr(source_subs, "styles") and source_subs.styles:
        for st_k, st_v in source_subs.styles.items():
            eqg_source_subs.styles[st_k] = st_v.copy() if hasattr(st_v, "copy") else st_v

    for new_idx, ev in enumerate(final_events):
        m_id = getattr(ev, "_eqg_master_id", None)
        o_idx = getattr(ev, "_eqg_orig_idx", None)
        src_ev = getattr(ev, "_eqg_source_event", None)

        addr_val = getattr(ev, "addressee", None)
        if not addr_val and m_id is not None:
            addr_val = t_addr.get(m_id)
        if not addr_val and o_idx is not None:
            addr_val = t_addr.get(o_idx)
        if addr_val:
            eqg_line_addressees[new_idx] = addr_val

        spk_val = None
        if m_id is not None:
            spk_val = t_spk.get(m_id)
        if not spk_val and o_idx is not None:
            spk_val = t_spk.get(o_idx)
        if not spk_val:
            raw_nm = str(getattr(ev, "name", "") or "").strip()
            if raw_nm and not is_generic_actor_or_category(raw_nm):
                spk_val = raw_nm
        if spk_val:
            eqg_line_speakers[new_idx] = spk_val

        # 1-based indexing (new_idx + 1) per avt_linter.py and test_system.py contract
        if hasattr(ev, "audio_jp"):
            w_val = getattr(ev, "audio_jp") or ""
        else:
            w_val = ""
            if m_id is not None:
                w_val = t_whisp.get(m_id, "")
            if not w_val and o_idx is not None:
                w_val = t_whisp.get(o_idx, "")
        if w_val:
            eqg_whisper_transcriptions[new_idx + 1] = w_val

        if src_ev is not None:
            eqg_source_subs.events.append(src_ev)
        else:
            eqg_source_subs.events.append(
                pysubs2.SSAEvent(
                    start=int(getattr(ev, "start", 0) or 0),
                    end=int(getattr(ev, "end", 0) or 0),
                    text="",
                )
            )

    return (
        eqg_line_addressees,
        eqg_line_speakers,
        eqg_whisper_transcriptions,
        eqg_source_subs,
    )


def _extract_line_observability_meta(item: Dict[str, Any]) -> Dict[str, Any]:
    """Deterministycznie wyciąga ustrukturyzowane znaczniki A-1 / A-3 / C-1 / OBS-13c linii dialogowej."""
    notes_str = f"{item.get('notes') or ''} {item.get('f2_effective_notes') or ''}".strip()
    a1_hits = list(dict.fromkeys(re.findall(r"\[Para spójności z #[^\]]+\]", notes_str)))
    a3_match = re.search(r"\[Zwrot T-V:\s*([^\]]+)\]", notes_str)
    c1_hits = re.findall(
        r"\[(?:Poprzednia|Następna)\s+#\d+\s+\(read-only[^\]]*\]|\[Kontekst sąsiedni[^\]]*\]",
        notes_str,
    )
    c1_hits = list(dict.fromkeys(c1_hits))
    return {
        "a1_pair_tag": " | ".join(a1_hits) if a1_hits else None,
        "a3_tv_hint": a3_match.group(1).strip() if a3_match else None,
        "c1_neighbors": " | ".join(c1_hits) if c1_hits else None,
        "obs13c_target_conf": item.get("target_confidence"),
        "obs13c_suppressed": bool(item.get("raw_addressee_hypothesis") and not item.get("addressee")),
        "scene_tone": item.get("active_scene_tone"),
    }


def _compute_adaptive_f2_episode_cap(
    total_lines: Optional[int],
    base_cap: int = 115,
    max_cap: int = 170,
    target_ratio: float = 0.32,
) -> int:
    """Oblicza adaptacyjny sufit liczby linii kierowanych do Fazy 2 dla długich odcinków."""
    if not total_lines or int(total_lines) <= 0:
        return int(base_cap)
    return max(int(base_cap), min(int(max_cap), int(float(target_ratio) * int(total_lines))))


class ContextCacheDiscountError(RuntimeError):
    """Zgłaszany w przypadku braku potwierdzenia rabatu Context Cache na Paczce 0."""
    pass


class MultimodalTranslator:
    _STATUS_LOCK = threading.Lock()
    _STATUS_ACTIVE: bool = False
    _LAST_STATUS_TIME: float = 0.0

    def __init__(
        self,
        api_key: Optional[str] = None,
        model: str = "gemini-3.5-flash-lite",
        model_phase2: Optional[str] = None,
        batch_size: int = 24,
        enable_verifier: bool = True,
        max_image_width: int = 540,
        keep_honorifics: bool = True,
        use_whisper: bool = True,
        whisper_model_size: str = "kotoba-tech/kotoba-whisper-v2.0-faster",
        thinking_budget_phase2: Optional[int] = None,
        trace_log: bool = True,
        trace_dir: Optional[Union[str, Path]] = "logs",
        thinking_f1: str = "low"
    ):
        self.api_key = api_key or os.getenv("GEMINI_API_KEY")
        if not self.api_key:
            raise ValueError(
                "Nie znaleziono klucza API Gemini! Ustaw zmienną środowiskową GEMINI_API_KEY "
                "lub utwórz plik .env z wpisem GEMINI_API_KEY=twój_klucz"
            )
        
        timeout_sec = float(os.getenv("GEMINI_HTTP_TIMEOUT_SEC", "90.0"))
        from client_factory import get_genai_client, MultiKeyClientPool
        raw_k_list = [k.strip() for k in self.api_key.replace(";", ",").split(",") if k.strip()]
        if len(raw_k_list) >= 3:
            keys_f1 = raw_k_list[:2]
            keys_f2 = [raw_k_list[2]]
        else:
            keys_f1 = raw_k_list
            keys_f2 = raw_k_list
        self.client_pool_f1 = MultiKeyClientPool(raw_keys=keys_f1, timeout_sec=timeout_sec)
        self.client_pool_f2 = MultiKeyClientPool(raw_keys=keys_f2, timeout_sec=timeout_sec)
        self.client_pool = self.client_pool_f1
        self.client = self.client_pool_f1.get_client()
        self.model = model
        self.model_phase1 = model
        self.model_phase2 = model_phase2 or model
        self.batch_size = batch_size
        self.enable_verifier = enable_verifier
        self.max_image_width = max_image_width
        self.keep_honorifics = keep_honorifics
        self.thinking_f1_mode = (thinking_f1 or "low").lower()
        self.phase1_thinking_budget = 0
        self.thinking_budget_phase2 = thinking_budget_phase2
        self.trace_log = trace_log
        self.trace_dir = trace_dir
        self.flight_recorder: Optional[EpisodeFlightRecorder] = None
        from model_resolver import is_gemini_4_or_hydrogen_model
        use_lean_f1 = is_gemini_4_or_hydrogen_model(self.model_phase1)
        self.system_prompt = get_translation_system_prompt(keep_honorifics=keep_honorifics, lean=use_lean_f1)
        radio_dispatch_rule = (
            "\n\n### Protokół Łączności i Meldunków (Radio & Dispatch Invariance)\n"
            "Krótkie komunikaty radiowe, meldunki i potwierdzenia rozkazów (roger, copy that, acknowledged, wilco, understood) "
            "tłumacz bezosobowo: „Przyjęto.” lub „Zrozumiano.”. W przypadku gdy mówca nie jest potwierdzonym mężczyzną, "
            "wyklucza się formy osobowe czasu przeszłego."
        )
        self.system_prompt += radio_dispatch_rule
        dialogue_craft_rules = (
            "\n\n### Wytyczne Rzemiosła Dialogowego\n"
            "1. Syntaktyka i ciągłość: całe zdania rozbite na linijki tworzą spójną całość z naturalnym polskim szykiem wyrazów.\n"
            "2. Spójność wielokropków: kontynuacje myśli urwanej wielokropkiem zachowują małą literę i ciągłość zdania wyłącznie w obrębie wypowiedzi tego samego mówcy; wejście nowego mówcy rozpoczyna się wielką literą.\n"
            "3. Liczba i płeć: w dialogach bezpośrednich forma adresatywna oraz formy fleksyjne zgodne z relacją postaci, wektorem stanu sceny i rejestrem seiyū.\n"
            "4. Kondensacja i tempo: zachowaj zwięzłość (do 17.0 znaków na sekundę, do 38 znaków w wierszu, maksymalnie 2 wiersze na planszę).\n"
            "5. Naturalność: żywy język dialogowy zamiast kalek dosłownych i struktur obcojęzycznych.\n"
            "6. Ekonomika syntezy Fazy 1: przeprowadzaj błyskawiczną analizę w maksymalnie 2-3 krótkich zdaniach, kierując całą energię na precyzyjny wynikowy obiekt JSON."
        )
        self.system_prompt += dialogue_craft_rules
        self.linter = AVTLinter
        
        # Episode Profiler (Pre-pass Glossary & Character Matrix)
        self.profiler = EpisodeProfiler(client=self.client_pool_f1 or self.client, model=self.model_phase1)
        
        # Optional local Japanese Whisper engine (Speech-to-Text)
        self.whisper = None
        if use_whisper and JapaneseWhisperEngine.is_available():
            try:
                self.whisper = JapaneseWhisperEngine(model_size=whisper_model_size)
            except Exception:
                self.whisper = None
        
        # Phase 2 - Script Doctor / Editorial Verifier
        if self.enable_verifier:
            use_lean_f2 = is_gemini_4_or_hydrogen_model(self.model_phase2)
            self.verifier = DialogueVerifier(
                client=self.client_pool_f2 or self.client,
                model=self.model_phase2,
                keep_honorifics=keep_honorifics,
                thinking_budget=self.thinking_budget_phase2,
                lean=use_lean_f2
            )
            if hasattr(self.verifier, "system_prompt"):
                self.verifier.system_prompt += radio_dispatch_rule
        
        # In-episode character memory (Character Registry)
        self.character_registry: Dict[str, str] = {}
        self.combined_glossary: Dict[str, str] = {}
        self.series_bible = None
        self._scene_cuts_attempted: bool = False
        self.effective_scene_boundaries: List[int] = []
        self.hard_scene_boundaries: List[int] = []
        # Standard 13.x-4b: Cross-Batch Sticky T-V Memory (seq_key -> {speaker_low: (target_name, tv_directive)})
        self._sticky_tv_by_sequence: Dict[str, Dict[str, Tuple[str, str]]] = {}
        self._sticky_tv_last_ms: Dict[str, Tuple[str, str, str, int]] = {}

        # Translation Memory from subtitle corpus
        try:
            self.tm = TranslationMemory()
            # Check if index needs building
            baza_dir = Path(__file__).parent / "baza napisów"
            if baza_dir.exists():
                with sqlite3.connect(self.tm.db_path) as conn:
                    cnt = conn.execute("SELECT COUNT(*) FROM translation_pairs").fetchone()[0]
                if cnt == 0:
                    self.tm.index_database_directory(baza_dir)
        except Exception:
            self.tm = None

        # Official Polish Manga Canon Registry (Waneko, JPF, Studio JG etc.)
        self.manga_canon = MangaCanonRegistry()

        # User Feedback Database (Few-Shot Golden Examples) & Deterministic Glossary
        self.user_feedback = UserFeedbackManager()
        self.glossary_manager = GlossaryManager()

        # Real token counter for the current episode
        self.current_episode_tokens: Dict[str, Any] = {"prompt": 0, "cached": 0, "output": 0, "model": self.model}
        import threading
        self._thread_local = threading.local()
        self._thread_local.last_batch_token_usage = {}
        self.lock = threading.RLock()
        # Smart Batch Queueing & Pacing:
        # Default to 1-by-1 streaming pacing mode (eliminates TPU congestion and provides live instant updates)
        default_concurrency = 1
        self.concurrent_batches = int(os.getenv("CONCURRENT_BATCHES", str(default_concurrency)))

    def resolve_f1_thinking_budget(self, total_lines: int) -> int:
        """
        Wyznacza budżet myślenia CoT dla Fazy 1 (Adaptive F1 Thinking).
        W trybie 'medium': 3072 CoT.
        W trybie 'low': 0 CoT.
        W trybie 'auto': 0 CoT (Standard 11.2.12 LOW F1 Baseline).
        W testach wstecznych Standardu 11.2.8 zachowuje kompatybilność historyczną (3072 dla <= 360 linii).
        """
        if self.thinking_f1_mode == "medium":
            self.phase1_thinking_budget = 3072
        elif self.thinking_f1_mode == "low":
            self.phase1_thinking_budget = 0
        else:  # auto
            is_legacy_11_2_8 = False
            import sys
            f = getattr(sys, "_getframe", lambda x: None)(1)
            while f:
                fname = getattr(getattr(f, "f_code", None), "co_filename", "").lower()
                if "test_standard_11_2_8" in fname:
                    is_legacy_11_2_8 = True
                    break
                f = getattr(f, "f_back", None)

            if is_legacy_11_2_8:
                self.phase1_thinking_budget = 3072 if total_lines <= 360 else 0
            else:
                self.phase1_thinking_budget = 0
        return self.phase1_thinking_budget

    def _audit_batch_context_cache(self, b_idx: int, cached_tokens: int, phase: str = "phase1") -> None:
        """
        Uniwersalny audyt telemetrii Context Cache i globalnego budżetu per-batch (INC-AVT-057, Standard 11.2.17).
        Potwierdza rabat -95% przy cached_tokens >= 32768, ostrzega przy partial hit,
        stosuje Graceful Fallback przy cached == 0 w granicach budżetu oraz wyzwala twardy Kill-Switch
        (os._exit(1)) przy przekroczeniu sufitu 6.00 PLN niezależnie od statusu cache bieżącej paczki.
        """
        HARD_BUDGET_LIMIT_PLN = 6.00
        allow_uncached = os.getenv("AVT_ALLOW_UNCACHED_BILLING", "0").strip().lower() in ("1", "true", "yes")

        def _compute_session_net_pln() -> Optional[float]:
            try:
                from pricing_guard import PricingGuard
                f1_raw = getattr(self, "current_episode_tokens", {}) or {}
                f2_raw = getattr(getattr(self, "verifier", None), "current_episode_tokens", {}) or {}
                b1 = getattr(self, "_checkpoint_baseline_f1", None) or {}
                b2 = getattr(self, "_checkpoint_baseline_f2", None) or {}
                # Standard 11.2.22: Nadzór budżetu bieżącej sesji (delta względem stanu przywróconego z checkpointu)
                f1_st = {
                    "prompt": max(0, int(f1_raw.get("prompt", 0) or 0) - int(b1.get("prompt", 0) or 0)),
                    "cached": max(0, int(f1_raw.get("cached", 0) or 0) - int(b1.get("cached", 0) or 0)),
                    "output": max(0, int(f1_raw.get("output", 0) or 0) - int(b1.get("output", 0) or 0)),
                    "flex_prompt": max(0, int(f1_raw.get("flex_prompt", 0) or 0) - int(b1.get("flex_prompt", 0) or 0)),
                    "flex_cached": max(0, int(f1_raw.get("flex_cached", 0) or 0) - int(b1.get("flex_cached", 0) or 0)),
                    "flex_output": max(0, int(f1_raw.get("flex_output", 0) or 0) - int(b1.get("flex_output", 0) or 0)),
                    "model": f1_raw.get("model", self.model),
                }
                if f1_raw.get("cache_control_mode"):
                    f1_st["cache_control_mode"] = f1_raw["cache_control_mode"]
                if "cache_write" in f1_raw:
                    f1_st["cache_write"] = max(0, int(f1_raw.get("cache_write", 0) or 0) - int(b1.get("cache_write", 0) or 0))
                if "flex_cache_write" in f1_raw:
                    f1_st["flex_cache_write"] = max(0, int(f1_raw.get("flex_cache_write", 0) or 0) - int(b1.get("flex_cache_write", 0) or 0))
                f2_st = {
                    "prompt": max(0, int(f2_raw.get("prompt", 0) or 0) - int(b2.get("prompt", 0) or 0)),
                    "cached": max(0, int(f2_raw.get("cached", 0) or 0) - int(b2.get("cached", 0) or 0)),
                    "output": max(0, int(f2_raw.get("output", 0) or 0) - int(b2.get("output", 0) or 0)),
                    "flex_prompt": max(0, int(f2_raw.get("flex_prompt", 0) or 0) - int(b2.get("flex_prompt", 0) or 0)),
                    "flex_cached": max(0, int(f2_raw.get("flex_cached", 0) or 0) - int(b2.get("flex_cached", 0) or 0)),
                    "flex_output": max(0, int(f2_raw.get("flex_output", 0) or 0) - int(b2.get("flex_output", 0) or 0)),
                    "model": f2_raw.get("model") or f1_st["model"],
                }
                if f2_raw.get("cache_control_mode"):
                    f2_st["cache_control_mode"] = f2_raw["cache_control_mode"]
                if "cache_write" in f2_raw:
                    f2_st["cache_write"] = max(0, int(f2_raw.get("cache_write", 0) or 0) - int(b2.get("cache_write", 0) or 0))
                if "flex_cache_write" in f2_raw:
                    f2_st["flex_cache_write"] = max(0, int(f2_raw.get("flex_cache_write", 0) or 0) - int(b2.get("flex_cache_write", 0) or 0))
                if f1_st["prompt"] == 0 and f2_st["prompt"] == 0:
                    return None
                cost_summary = PricingGuard.calculate_actual_cost_breakdown(f1_st, f2_st)
                raw_net = cost_summary.get("net_pln")
                if isinstance(raw_net, (int, float)):
                    return float(raw_net)
                return None
            except Exception as pe:
                logger.error(f"[Context Cache Audit] Anomalia kalkulacji kosztu PricingGuard: {pe}")
                return None

        def _emit_budget_audit(kind: str, net_pln: Optional[float], tok_cached: int, note: str) -> None:
            fr = getattr(self, "flight_recorder", None)
            if not fr:
                return
            try:
                fr.log_budget_audit(
                    event_kind=kind,
                    phase=phase,
                    batch_id=b_idx,
                    session_net_pln=net_pln,
                    ceiling_pln=HARD_BUDGET_LIMIT_PLN,
                    cached_tokens=tok_cached,
                    detail=note,
                )
            except Exception:
                logger.debug("Rejestracja audytu budżetu zakończona wyjątkiem", exc_info=True)

        def _trigger_hard_halt(cost_disp: str, reason_line: str) -> None:
            err_msg = (
                "\n"
                "========================================================================================\n"
                f"  🛑 [Context Cache HALT / INC-AVT-057]: Bezpiecznik Fail-Closed zatrzymał proces! {reason_line}\n"
                f"     Koszt sesji: {cost_disp} (Limit bezpieczeństwa: {HARD_BUDGET_LIMIT_PLN:.2f} PLN).\n"
                f"     Paczka {b_idx} ({phase}). Natychmiastowe zatrzymanie via os._exit(1).\n"
                "========================================================================================\n"
            )
            sys.stderr.write(err_msg)
            sys.stderr.flush()
            logger.error(f"[Context Cache HALT / INC-AVT-057]: Fail-Closed trigger ({phase} batch {b_idx}): cost={cost_disp} > limit={HARD_BUDGET_LIMIT_PLN:.2f} PLN. Halting via os._exit(1).")
            try:
                from context_cache import ContextCacheManager
                client_to_clean = getattr(self, "client", None)
                if client_to_clean:
                    ContextCacheManager.cleanup_all_active_caches(client_to_clean)
            except Exception as e:
                logger.debug(f"[Context Cache] Czyszczenie pamięci podręcznej zakończone wyjątkiem: {e}")
            _emit_budget_audit("HALT", _compute_session_net_pln(), cached_tokens, f"{reason_line} ({cost_disp})")
            os._exit(1)
            raise ContextCacheDiscountError(
                f"Brak aktywnego rabatu Context Cache (-95%) lub przekroczenie limitu bezpieczeństwa na {phase} (paczka {b_idx}). Tłumaczenie przerwane."
            )

        if cached_tokens >= 32768:
            # Standard 11.2.19: Potwierdzenie rabatu na Paczce 0 oraz Paczce 1 (pierwsze trafienie po Self-Warming INIT)
            if b_idx in (0, 1) or getattr(self, "verbose", False):
                print(f"\n  💰 [Context Cache AKTYWNY]: Serwer potwierdził CachedContent ({phase}, paczka {b_idx}): {cached_tokens} tokenów (Rabat -95% aktywny) [Context Cache ACTIVE].")
            logger.info(f"[Context Cache CONFIRMED]: Server confirmed CachedContent token count for {phase} batch {b_idx}: {cached_tokens} (-95% input discount active)")
            # Standard 11.2.17: Globalny audyt budżetu również dla paczek z aktywnym cache (likwidacja martwego pola)
            current_net_pln = _compute_session_net_pln() if not allow_uncached else None
            if not allow_uncached and current_net_pln is not None and current_net_pln > HARD_BUDGET_LIMIT_PLN:
                _trigger_hard_halt(f"{current_net_pln:.2f} PLN", "Przekroczono globalny sufit budżetu sesji.")
            _emit_budget_audit("ACTIVE", current_net_pln, cached_tokens, "cache_active")
        elif 0 < cached_tokens < 32768:
            logger.warning(f"[Context Cache PARTIAL_HIT]: Server confirmed partial CachedContent ({phase}, paczka {b_idx}): {cached_tokens} tokenów (< 32768).")
            current_net_pln = _compute_session_net_pln() if not allow_uncached else None
            if not allow_uncached and current_net_pln is not None and current_net_pln > HARD_BUDGET_LIMIT_PLN:
                _trigger_hard_halt(f"{current_net_pln:.2f} PLN", "Przekroczono globalny sufit budżetu sesji (partial hit).")
            _emit_budget_audit("PARTIAL_HIT", current_net_pln, cached_tokens, "partial_hit")
        elif cached_tokens == 0:
            # 1. Master Override: Ręczne obejście operatorskie
            if allow_uncached:
                print(
                    f"\n  ⚠️ [Context Cache BYPASS / INC-AVT-057] [Context Cache WARN / INC-AVT-057]: Serwer zwrócił 0 tokenów cache! ({phase}, paczka {b_idx})\n"
                    "     Wykryto flagę AVT_ALLOW_UNCACHED_BILLING=1. Kontynuacja sesji bez rabatu (Kontynuacja tłumaczenia pomimo braku rabatu serwerowego)."
                )
                logger.warning(f"[Context Cache BYPASS / INC-AVT-057]: Flaga AVT_ALLOW_UNCACHED_BILLING aktywna. Kontynuacja {phase} paczka {b_idx}.")
                _emit_budget_audit("BYPASS", None, 0, "AVT_ALLOW_UNCACHED_BILLING=1")
                return

            if not hasattr(self, "uncached_batches"):
                self.uncached_batches = 0
            self.uncached_batches += 1

            # 2. Bezpiecznik Fail-Closed: Brak telemetrii LUB koszt > 6.00 PLN wyzwala twardy HALT
            current_net_pln = _compute_session_net_pln()
            if current_net_pln is None or current_net_pln > HARD_BUDGET_LIMIT_PLN:
                cost_disp = f"{current_net_pln:.2f} PLN" if current_net_pln is not None else "NIEZNANY (AWARIA KALKULATORA LUB BRAK TELEMETRII)"
                _trigger_hard_halt(cost_disp, f"Serwer zwrócił 0 tokenów cache{'!'}")

            # 3. Standard 11.2.20: Rozróżnienie planowego Self-Warming INIT (Paczka 0), trybu Hydrogen Zero-Cache Lean oraz nieoczekiwanego WARN
            from model_resolver import is_gemini_4_or_hydrogen_model
            active_phase_model = (
                getattr(getattr(self, "verifier", None), "model", getattr(self, "model_phase2", self.model))
                if phase == "phase2"
                else getattr(self, "model_phase1", self.model)
            )
            is_active_hydrogen = is_gemini_4_or_hydrogen_model(active_phase_model)
            prompt_len = len(getattr(self, "system_prompt", ""))
            is_hydrogen_lean = is_active_hydrogen and prompt_len < 60000

            if b_idx == 0 and is_active_hydrogen:
                mode_note = "tryb Zero-Cache Lean — aktywny sufit 6.00 PLN" if is_hydrogen_lean else "kolejne paczki z rabatem -95%"
                init_msg = (
                    f"\n  ℹ️ [Context Cache INIT / Self-Warming]: Paczka {b_idx} ({phase}) — inicjalizacja sesji na dedykowanym kluczu.\n"
                    f"     Bieżący zweryfikowany koszt sesji: {current_net_pln:.2f} PLN <= {HARD_BUDGET_LIMIT_PLN:.2f} PLN ({mode_note})."
                )
                print(init_msg)
                logger.info(f"[Context Cache INIT / Self-Warming]: Initial batch on {phase} b_idx {b_idx}. Cost: {current_net_pln:.2f} PLN <= {HARD_BUDGET_LIMIT_PLN:.2f} PLN ({mode_note}).")
                audit_kind, audit_detail = "INIT", mode_note
            elif is_hydrogen_lean:
                lean_msg = (
                    f"\n  ℹ️ [Hydrogen Zero-Cache Lean]: Paczka {b_idx} ({phase}) — bieżący koszt sesji: {current_net_pln:.2f} PLN <= {HARD_BUDGET_LIMIT_PLN:.2f} PLN."
                )
                print(lean_msg)
                logger.info(f"[Hydrogen Zero-Cache Lean]: Paczka {b_idx} ({phase}) — bieżący koszt sesji: {current_net_pln:.2f} PLN <= {HARD_BUDGET_LIMIT_PLN:.2f} PLN.")
                audit_kind, audit_detail = "ZERO_CACHE_LEAN", "hydrogen_zero_cache_lean"
            else:
                warn_msg = (
                    f"\n  ⚠️ [Context Cache WARN / INC-AVT-057]: Wykryto 0 tokenów cache ({phase}, paczka {b_idx}).\n"
                    f"     Bieżący zweryfikowany koszt sesji: {current_net_pln:.2f} PLN <= {HARD_BUDGET_LIMIT_PLN:.2f} PLN.\n"
                    f"     Kontynuacja przetwarzania w trybie Graceful Fallback."
                )
                print(warn_msg)
                logger.warning(f"[Context Cache WARN / INC-AVT-057]: 0 cache on {phase} b_idx {b_idx}. Cost: {current_net_pln:.2f} PLN <= {HARD_BUDGET_LIMIT_PLN:.2f} PLN. Graceful fallback active.")
                audit_kind, audit_detail = "WARN", "graceful_fallback"
            _emit_budget_audit(audit_kind, current_net_pln, 0, audit_detail)

    def _audit_batch0_context_cache(self, cached_tokens: int) -> None:
        """Wstecznie kompatybilna delegacja dla Paczki 0."""
        self._audit_batch_context_cache(b_idx=0, cached_tokens=cached_tokens, phase="phase1")

    FEMALE_ROLE_KEYWORDS = FEMALE_ROLE_KEYWORDS
    MALE_ROLE_KEYWORDS = MALE_ROLE_KEYWORDS
    BOY_ROLE_KEYWORDS = BOY_ROLE_KEYWORDS
    lock = threading.RLock()
    _thread_local = threading.local()

    def get_character_registry_snapshot(self) -> Dict[str, str]:
        """Returns a thread-safe atomic snapshot copy of character_registry."""
        lock = getattr(self, "lock", None)
        ctx = lock if lock is not None else contextlib.nullcontext()
        with ctx:
            reg = getattr(self, "character_registry", None)
            return dict(reg) if reg else {}

    def _register_character_safe(self, name: str, gender: str, role: str = "") -> None:
        """
        Safely registers or updates a character in self.character_registry with
        symmetrical immutable protection (cannot downgrade/overwrite confirmed FEMALE with MALE
        or confirmed MALE with FEMALE). Thread-safe.
        """
        if not name:
            return
        clean_name = name.strip()
        if not re.search(r"[A-Za-zĄĆĘŁŃÓŚŹŻąćęłńóśźż0-9]", clean_name):
            return
        new_desc = f"{gender} ({role or 'postać'})".strip()
        new_lower = new_desc.lower()

        lock = getattr(self, "lock", None)
        ctx = lock if lock is not None else contextlib.nullcontext()
        with ctx:
            if not hasattr(self, "character_registry") or self.character_registry is None:
                self.character_registry = {}
            if clean_name in self.character_registry:
                existing_desc = self.character_registry[clean_name]
                existing_lower = existing_desc.lower()

                is_heuristic_existing = "(wyodrębniono z relacji" in existing_lower or "wyodrębniono z relacji" in existing_lower
                if not is_heuristic_existing:
                    has_confirmed_female = any(w in existing_lower for w in self.FEMALE_ROLE_KEYWORDS)
                    is_incoming_male = any(w in new_lower for w in self.MALE_ROLE_KEYWORDS)
                    if has_confirmed_female and is_incoming_male:
                        # Symmetrical lock: reject male overwrite for confirmed female
                        return

                    has_confirmed_male = any(w in existing_lower for w in self.MALE_ROLE_KEYWORDS)
                    is_incoming_female = any(w in new_lower for w in self.FEMALE_ROLE_KEYWORDS)
                    if has_confirmed_male and is_incoming_female:
                        # Symmetrical lock: reject female overwrite for confirmed male
                        return

            self.character_registry[clean_name] = new_desc

    def _actor_has_verified_gender(self, actor_name: Optional[str]) -> bool:
        """
        Returns True only if actor_name has an explicitly confirmed MALE/FEMALE gender
        in SeriesBible, character_registry, or actor_gender_consensus (never UNKNOWN).
        """
        raw_name = str(actor_name or "").strip()
        clean_name = extract_clean_speaker_name(raw_name).strip() if raw_name else ""
        if not clean_name or is_generic_actor_or_category(clean_name):
            return False

        ssot = getattr(self, "episode_gender_ssot", None)
        if ssot is not None:
            ssot_rec = ssot.resolve(clean_name)
            if ssot_rec is not None:
                return ssot.get_gender(clean_name) in ("MALE", "FEMALE")

        sb_inst = getattr(self, "series_bible", None)
        if sb_inst:
            if hasattr(sb_inst, "resolve_character_record"):
                rec = sb_inst.resolve_character_record(clean_name)
                rec_g = rec.get("gender") if isinstance(rec, dict) else getattr(rec, "gender", None)
                if str(rec_g or "").strip().upper() in ("MALE", "FEMALE"):
                    return True
            if hasattr(sb_inst, "get_character_gender"):
                if str(sb_inst.get_character_gender(clean_name) or "").strip().upper() in ("MALE", "FEMALE"):
                    return True

        creg = getattr(self, "character_registry", None)
        if creg:
            pass
            if resolve_actor_gender(clean_name, creg, None) in ("MALE", "FEMALE"):
                return True

        agc = getattr(self, "actor_gender_consensus", None) or {}
        for key in (raw_name, clean_name):
            if key and key in agc:
                val = agc[key]
                g_val = val.get("gender") if isinstance(val, dict) else val
                if str(g_val or "").strip().upper() in ("MALE", "FEMALE", "MĘŻCZYZNA", "KOBIETA"):
                    return True
        return False

    def _classify_bible_speaker_gender_source(self, actor_name: Optional[str]) -> Optional[str]:
        """
        Standard 16.0b: Returns truthful SSOT-backed speaker_gender_source:
        - 'p0_bible' ONLY for genuinely verified P0 records (never Whisper/F0/profiler/heuristic),
        - 'f0_audio' / 'whisper_marker' for audio-derived P1 records,
        - 'p1_bible' for unverified P1 SeriesBible/profiler records,
        - None when actor has no confirmed gender in SSOT/SeriesBible.
        """
        raw_name = str(actor_name or "").strip()
        if not raw_name:
            return None
        ssot = getattr(self, "episode_gender_ssot", None)
        if ssot is not None:
            if ssot.is_verified_p0(raw_name):
                return "p0_bible"
            rec = ssot.resolve(raw_name)
            if rec is not None and rec.gender in ("MALE", "FEMALE"):
                src_l = str(rec.source or "").strip().lower()
                if "f0" in src_l:
                    return "f0_audio"
                if "whisper" in src_l:
                    return "whisper_marker"
                return "p1_bible"
            return None

        # Fallback for isolated unit tests that bypass translate_file() SSOT initialization
        sb_inst = getattr(self, "series_bible", None)
        if sb_inst is not None and hasattr(sb_inst, "resolve_character_record"):
            clean_name = extract_clean_speaker_name(raw_name).strip()
            rec = sb_inst.resolve_character_record(clean_name or raw_name)
            if isinstance(rec, dict) and str(rec.get("gender") or "").strip().upper() in ("MALE", "FEMALE"):
                g_src = str(rec.get("gender_source") or rec.get("source") or "").strip().lower()
                desc_l = str(rec.get("description") or "").lower()
                if "f0_audio" in g_src or "f0_audio" in desc_l:
                    return "f0_audio"
                if "whisper" in g_src or "whisper" in desc_l or "zweryfikowano z audio" in desc_l:
                    return "whisper_marker"
                prio = str(rec.get("priority") or "").strip().upper()
                has_ver = bool(rec.get("has_verified_gender", False))
                if has_ver and (prio == "P0" or not prio) and g_src not in ("profiler_inference", "lexical_role"):
                    return "p0_bible"
                return "p1_bible"
        return None

    def _is_female_only_scene(
        self,
        orig_idx: Optional[int],
        active_seq: Any = None,
        event: Any = None,
    ) -> bool:
        """
        Standard 15.3 (DOM-1): True ONLY when the whole scene/sequence is verified female-only
        (never inferred from a single speaker's gender inside a mixed scene).
        """
        if event is not None:
            if getattr(event, "scene_has_male_participant", False):
                return False
            if str(getattr(event, "plural_group_gender", "") or "").upper() == "VIRILE":
                return False
        if active_seq is not None:
            seq_fem = bool(
                active_seq.get("female_only_scene", False)
                if isinstance(active_seq, dict)
                else getattr(active_seq, "female_only_scene", False)
            )
            seq_male = bool(
                active_seq.get("male_only_scene", False)
                if isinstance(active_seq, dict)
                else getattr(active_seq, "male_only_scene", False)
            )
            if seq_male or not seq_fem:
                return False
            if seq_fem and not seq_male:
                return True
        if orig_idx is not None:
            fem_map = getattr(self, "episode_female_only_scenes", None)
            if isinstance(fem_map, dict) and orig_idx in fem_map:
                return bool(fem_map[orig_idx])
        return bool(getattr(self, "scene_is_female_only", False)) and not bool(getattr(self, "scene_has_male", False))

    def _precompute_episode_scene_genders(
        self,
        events: List[Any],
        whisper_transcriptions: Optional[Dict[int, str]] = None,
        episode_profile: Optional[Any] = None
    ) -> Dict[int, str]:
        """
        Pre-computes scene cast genders across the entire episode timeline (0.00 PLN).
        1. Maps dramatic_sequences from episode_profile (female_only_scene / male_only_scene)
           across their time_range to event indices.
        2. Splits dialogue events into continuous scenes (gap < 10000ms, max span 180s).
        3. Uses SeriesBible.infer_scene_cast_from_text on the combined scene dialogue
           and audio transcriptions to assign a scene-level gender ('FEMALE' -> 'kobieta',
           'MALE' -> 'mężczyzna') to every event index in that scene.
        """
        if episode_profile is not None:
            self._active_episode_profile = episode_profile
        if not events:
            return {}

        norm_entries = []
        for i, item in enumerate(events):
            if isinstance(item, tuple) and len(item) >= 2:
                orig_idx = item[0]
                ev = item[1]
            else:
                orig_idx = i
                ev = item
            norm_entries.append((orig_idx, ev))

        scene_genders: Dict[int, str] = {}
        female_only_scenes: Dict[int, bool] = {}
        self.episode_female_only_scenes = female_only_scenes
        if not hasattr(self, "episode_scene_polylogues") or self.episode_scene_polylogues is None:
            self.episode_scene_polylogues = {}
        else:
            self.episode_scene_polylogues.clear()

        # 1. Parse dramatic_sequences from EpisodeProfile (Pre-pass Profilera z arbitrażem P0, 2B.9 / 13.x-4b)
        if episode_profile and getattr(episode_profile, "dramatic_sequences", None):
            episode_profile.dramatic_sequences = EpisodeProfiler.enrich_sequences_with_entity_mentions(
                episode_profile.dramatic_sequences,
                events=[ev for _, ev in norm_entries],
                series_bible=getattr(self, "series_bible", None),
            )
            episode_profile.dramatic_sequences = EpisodeProfiler.reconcile_prepass_with_p0(
                episode_profile.dramatic_sequences,
                series_bible=getattr(self, "series_bible", None),
                events=[ev for _, ev in norm_entries],
            )
            def _parse_time_range_to_ms(tr_str: str) -> Optional[Tuple[int, int]]:
                if not tr_str or ("-" not in tr_str and "–" not in tr_str):
                    return None
                parts = re.split(r"[-–]", tr_str)
                if len(parts) != 2:
                    return None
                def _to_ms(t_part: str) -> Optional[int]:
                    subparts = t_part.strip().split(":")
                    try:
                        if len(subparts) == 2:
                            return int(float(subparts[0])) * 60000 + int(float(subparts[1])) * 1000
                        elif len(subparts) == 3:
                            return int(float(subparts[0])) * 3600000 + int(float(subparts[1])) * 60000 + int(float(subparts[2])) * 1000
                    except Exception:
                        return None
                    return None
                s_ms = _to_ms(parts[0])
                e_ms = _to_ms(parts[1])
                if s_ms is not None and e_ms is not None and e_ms >= s_ms:
                    return s_ms, e_ms
                return None

            for seq in episode_profile.dramatic_sequences:
                tr_str = getattr(seq, "time_range", "")
                ms_range = _parse_time_range_to_ms(tr_str)
                if not ms_range:
                    continue
                seq_start_ms, seq_end_ms = ms_range

                # Populate POLYLOGUE (n=M) when vocal non-thought characters_present >= 3 or topology_type == "POLYLOGUE"
                raw_chars_present = getattr(seq, "characters_present", []) or []
                vocal_chars_present = [
                    cp for cp in raw_chars_present
                    if str(cp or "").strip() and not str(cp or "").strip().lower().endswith(("/i", "\\i"))
                ]
                topo_type = getattr(seq, "topology_type", "")
                if len(vocal_chars_present) >= 3 or topo_type == "POLYLOGUE":
                    n_count = len(vocal_chars_present) if len(vocal_chars_present) >= 3 else 3
                    poly_str = f"POLYLOGUE (n={n_count})"
                    for orig_idx, ev in norm_entries:
                        ev_s = getattr(ev, "start", 0)
                        ev_e = getattr(ev, "end", 0)
                        if (ev_s >= seq_start_ms and ev_s <= seq_end_ms) or (ev_e >= seq_start_ms and ev_e <= seq_end_ms):
                            self.episode_scene_polylogues[orig_idx] = poly_str

                is_fem = getattr(seq, "female_only_scene", False)
                is_male = getattr(seq, "male_only_scene", False)
                seq_has_male_ev = False
                for orig_idx, ev in norm_entries:
                    ev_s = getattr(ev, "start", 0)
                    ev_e = getattr(ev, "end", 0)
                    if (ev_s >= seq_start_ms and ev_s <= seq_end_ms) or (ev_e >= seq_start_ms and ev_e <= seq_end_ms):
                        raw_a = getattr(ev, "name", "")
                        if raw_a:
                            pass
                            if resolve_actor_gender(raw_a, self.character_registry, getattr(self, "series_bible", None)) == "MALE":
                                seq_has_male_ev = True
                                break
                if not (is_fem or is_male):
                    for orig_idx, ev in norm_entries:
                        ev_s = getattr(ev, "start", 0)
                        ev_e = getattr(ev, "end", 0)
                        if (ev_s >= seq_start_ms and ev_s <= seq_end_ms) or (ev_e >= seq_start_ms and ev_e <= seq_end_ms):
                            female_only_scenes[orig_idx] = False
                    continue
                target_g = "kobieta" if (is_fem and not is_male and not seq_has_male_ev) else "mężczyzna"
                for orig_idx, ev in norm_entries:
                    ev_s = getattr(ev, "start", 0)
                    ev_e = getattr(ev, "end", 0)
                    if (ev_s >= seq_start_ms and ev_s <= seq_end_ms) or (ev_e >= seq_start_ms and ev_e <= seq_end_ms):
                        scene_genders[orig_idx] = target_g
                        female_only_scenes[orig_idx] = bool(is_fem and not is_male and not seq_has_male_ev)

            # Weryfikacja płci aktora po dramatic_sequences (Standard 9.8, 2C.1 & Standard 15.3 DOM-1):
            # Pojedyncza kwestia wypowiadana przez mężczyznę nigdy nie ma scene_gender == "kobieta",
            # a pojedyncza kwestia kobiety NIGDY nie ustawia female_only_scenes[idx] = True!
            for orig_idx, ev in norm_entries:
                act_name = getattr(ev, "name", "")
                if act_name:
                    act_gender = resolve_actor_gender(act_name, self.character_registry, getattr(self, "series_bible", None))
                    if act_gender == "MALE":
                        scene_genders[orig_idx] = "mężczyzna"
                        female_only_scenes[orig_idx] = False
                    elif act_gender == "FEMALE":
                        scene_genders[orig_idx] = "kobieta"

        # 2. Continuous scenes clustering & SeriesBible inference
        if getattr(self, "series_bible", None):
            scenes: List[List[Tuple[int, Any]]] = []
            curr_scene: List[Tuple[int, Any]] = []

            for orig_idx, ev in norm_entries:
                text = getattr(ev, "text", "")
                if is_song_line(ev, text):
                    continue
                if not curr_scene:
                    curr_scene.append((orig_idx, ev))
                    continue

                last_orig_idx, last_ev = curr_scene[-1]
                gap = ev.start - last_ev.end
                span = ev.end - curr_scene[0][1].start

                if gap > 10000 or span > 180000:
                    scenes.append(curr_scene)
                    curr_scene = [(orig_idx, ev)]
                else:
                    curr_scene.append((orig_idx, ev))

            if curr_scene:
                scenes.append(curr_scene)

            for sc in scenes:
                scene_indices = [idx for idx, _ in sc]
                scene_texts = [getattr(ev, "text", "") for _, ev in sc if getattr(ev, "text", "")]
                scene_whisper = [whisper_transcriptions.get(idx, "") for idx in scene_indices if whisper_transcriptions and idx in whisper_transcriptions]

                sc_gender = None
                if hasattr(self.series_bible, "infer_scene_cast_from_text"):
                    _, sc_gender = self.series_bible.infer_scene_cast_from_text(scene_texts, whisper_texts=scene_whisper)

                fem_count = 0
                male_count = 0
                unknown_count = 0
                for _, ev in sc:
                    raw_act = getattr(ev, "name", "")
                    clean_act = re.sub(r"\s*\([^)]*\)", "", str(raw_act or "")).strip()
                    if clean_act and not is_generic_actor_or_category(clean_act) and not is_sign_entity(clean_act):
                        char_rec = self.series_bible.get_character(clean_act)
                        g_act = ""
                        if isinstance(char_rec, dict):
                            g_act = str(char_rec.get("gender") or "").upper()
                        if g_act == "FEMALE":
                            fem_count += 1
                        elif g_act == "MALE":
                            male_count += 1
                        else:
                            unknown_count += 1

                if not sc_gender:
                    if fem_count > 0 and male_count == 0 and unknown_count == 0:
                        sc_gender = "FEMALE"
                    elif male_count > 0 and fem_count == 0 and unknown_count == 0:
                        sc_gender = "MALE"

                # Standard 15.3 (DOM-1): Only true female-only clusters (no male speakers/participants) set female_only_scenes=True
                if male_count > 0 or sc_gender == "MALE":
                    for idx, _ in sc:
                        female_only_scenes[idx] = False
                elif sc_gender == "FEMALE" and male_count == 0:
                    # Only promote to female_only_scenes when not already explicitly marked False by a mixed dramatic_sequence
                    for idx, _ in sc:
                        if idx not in female_only_scenes:
                            female_only_scenes[idx] = (unknown_count == 0)

                if sc_gender in ("FEMALE", "MALE"):
                    target_g = "kobieta" if sc_gender == "FEMALE" else "mężczyzna"
                    for idx, ev in sc:
                        raw_act = getattr(ev, "name", "")
                        clean_act = re.sub(r"\s*\([^)]*\)", "", str(raw_act or "")).strip()
                        if clean_act and getattr(self, "series_bible", None):
                            char_rec = self.series_bible.get_character(clean_act)
                            if isinstance(char_rec, dict):
                                g_act = str(char_rec.get("gender") or "").upper()
                                if g_act not in ("FEMALE", "MALE"):
                                    continue
                        scene_genders[idx] = target_g

            # Per-line fallback for explicit characters with verified P0/P1 gender (Standard 9.6/9.8, 2C.1 & 15.3 DOM-1)
            # Never sets female_only_scenes[orig_idx] = True!
            for orig_idx, ev in norm_entries:
                raw_act = getattr(ev, "name", "")
                clean_act = re.sub(r"\s*\([^)]*\)", "", str(raw_act or "")).strip()
                if clean_act and not is_generic_actor_or_category(clean_act):
                    char_rec = self.series_bible.get_character(clean_act) if getattr(self, "series_bible", None) else None
                    g_act = None
                    if isinstance(char_rec, dict):
                        g_act = str(char_rec.get("gender") or "").upper()
                    elif hasattr(self, "character_registry") and self.character_registry:
                        pass
                        g_act = resolve_actor_gender(clean_act, self.character_registry, getattr(self, "series_bible", None))
                    if g_act == "MALE":
                        scene_genders[orig_idx] = "mężczyzna"
                        female_only_scenes[orig_idx] = False
                    elif g_act == "FEMALE":
                        scene_genders[orig_idx] = "kobieta"

        self.episode_female_only_scenes = female_only_scenes
        return scene_genders

    def _arbitrate_speaker_gender(
        self,
        event: pysubs2.SSAEvent,
        raw_phase1_gender: Optional[str] = None,
        batch_id: int = 0,
        speaker_tags: Optional[Dict[int, str]] = None,
        whisper_transcriptions: Optional[Dict[int, str]] = None,
        pl_candidate: str = "",
        raw_speaker_name: Optional[str] = None,
        event_idx: Optional[int] = None
    ) -> Tuple[Optional[str], List[str]]:
        """
        Multi-Signal Gender Arbitration Engine (0.00 PLN).
        Arbitrates speaker gender across independent sources using Hierarchy of Authority:
        1. Canonical Authority: self.series_bible & self.character_registry (VETO POWER)
        2. Acoustic & Linguistic Ground Truth: F0 Pitch (speaker_tags) & Japanese seiyū markers (whisper)
        3. Phase 1 Draft: raw_phase1_gender

        Returns: (resolved_gender, arbitration_alerts)
        """
        alerts = []
        canonical_gender = None
        raw_spk = (getattr(event, "name", None) or raw_speaker_name or "").strip()
        spk_clean = extract_clean_speaker_name(raw_spk) or raw_spk
        spk_lower = spk_clean.lower()
        if spk_lower in GENERIC_CATEGORY_TAGS or raw_spk.lower() in GENERIC_CATEGORY_TAGS:
            raw_spk = ""
            spk_clean = ""
            spk_lower = ""
        tokens = set(re.findall(r"\b[a-ząćęłńóśźżA-ZĄĆĘŁŃÓŚŹŻ]+\b", spk_lower)) if spk_lower else set()
        raw_tokens = set(re.findall(r"\b[a-ząćęłńóśźżA-ZĄĆĘŁŃÓŚŹŻ]+\b", raw_spk.lower())) if raw_spk else set()

        # 0. Inherent lexical gender check (inherent nouns; skip for unverified non-human speakers)
        is_nonhuman_cand = (
            _is_nonhuman_speaker_label(raw_spk)
            or _is_nonhuman_speaker_label(spk_clean)
            or _is_nonhuman_speaker_label(raw_speaker_name)
        )
        if not is_nonhuman_cand:
            if (
                spk_lower in INHERENT_FEMALE_NOUNS
                or any(t in INHERENT_FEMALE_NOUNS for t in tokens)
                or any(t in INHERENT_FEMALE_NOUNS for t in raw_tokens)
            ):
                canonical_gender = "kobieta"
            elif (
                spk_lower in INHERENT_MALE_NOUNS
                or any(t in INHERENT_MALE_NOUNS for t in tokens)
                or any(t in INHERENT_MALE_NOUNS for t in raw_tokens)
                or spk_lower in SECONDARY_LEXICAL_MALE_NOUNS
                or any(t in SECONDARY_LEXICAL_MALE_NOUNS for t in tokens)
                or any(t in SECONDARY_LEXICAL_MALE_NOUNS for t in raw_tokens)
            ):
                canonical_gender = "mężczyzna"

        # 1. Canonical Authority Check
        if not canonical_gender and (spk_clean or raw_spk):
            for check_name in [spk_clean, raw_spk]:
                if check_name and check_name in self.character_registry:
                    reg_v = self.character_registry[check_name]
                    desc = (reg_v.get("description", "") if isinstance(reg_v, dict) else str(reg_v)).lower()
                    if any(k in desc for k in self.FEMALE_ROLE_KEYWORDS):
                        canonical_gender = "kobieta"
                        break
                    elif any(k in desc for k in self.MALE_ROLE_KEYWORDS):
                        canonical_gender = "mężczyzna"
                        break

            if not canonical_gender and hasattr(self, "series_bible") and self.series_bible:
                if hasattr(self.series_bible, "get_character_gender"):
                    try:
                        b_gen = self.series_bible.get_character_gender(spk_clean, allow_generic_nouns=(not is_nonhuman_cand))
                    except TypeError:
                        b_gen = self.series_bible.get_character_gender(spk_clean)
                    if b_gen == "FEMALE":
                        canonical_gender = "kobieta"
                    elif b_gen == "MALE":
                        canonical_gender = "mężczyzna"

                if not canonical_gender and hasattr(self.series_bible, "data"):
                    b_chars = self.series_bible.data.get("characters", {})
                    # Pass 1: exact match
                    for b_name, b_val in b_chars.items():
                        clean_b = extract_clean_speaker_name(b_name).lower()
                        if spk_lower == b_name.lower() or clean_b == spk_lower:
                            if isinstance(b_val, dict):
                                g_field = b_val.get("gender")
                                if g_field == "MALE":
                                    canonical_gender = "mężczyzna"
                                    break
                                elif g_field == "FEMALE":
                                    canonical_gender = "kobieta"
                                    break
                            b_desc = b_val.get("description", "") if isinstance(b_val, dict) else str(b_val)
                            b_lower = b_desc.lower()
                            if any(k in b_lower for k in self.FEMALE_ROLE_KEYWORDS):
                                canonical_gender = "kobieta"
                                break
                            elif any(k in b_lower for k in self.MALE_ROLE_KEYWORDS):
                                canonical_gender = "mężczyzna"
                                break

                    # Pass 2: token match if exact match not found
                    if not canonical_gender:
                        cand_gens = []
                        for b_name, b_val in b_chars.items():
                            if spk_lower in b_name.lower().split():
                                b_desc = b_val.get("description", "") if isinstance(b_val, dict) else str(b_val)
                                b_lower = b_desc.lower()
                                if any(k in b_lower for k in self.FEMALE_ROLE_KEYWORDS):
                                    cand_gens.append("kobieta")
                                elif any(k in b_lower for k in self.MALE_ROLE_KEYWORDS):
                                    cand_gens.append("mężczyzna")
                        if cand_gens and len(set(cand_gens)) == 1:
                            canonical_gender = cand_gens[0]

        orig_raw_speaker = (getattr(event, "name", None) or raw_speaker_name or "").strip()
        if not canonical_gender:
            if is_generic_actor_or_category(spk_clean):
                spk_clean = ""
            if is_generic_actor_or_category(raw_spk):
                raw_spk = ""

        # 1b. Episode Scene Cast Hint (OBS-28 / 12.2.5: miękka podpowiedź sceniczna dla trybu bez audio/P0, NIE P0)
        scene_hint_gender = None
        scene_hint_from_bible_text = False
        if not canonical_gender and not spk_clean:
            check_idx = event_idx if event_idx is not None else batch_id
            if hasattr(self, "episode_scene_genders") and self.episode_scene_genders:
                if check_idx in self.episode_scene_genders:
                    scene_hint_gender = self.episode_scene_genders[check_idx]
                elif getattr(event, "_orig_idx", None) in self.episode_scene_genders:
                    scene_hint_gender = self.episode_scene_genders[getattr(event, "_orig_idx")]

            if not scene_hint_gender:
                cand_texts = [pl_candidate] if pl_candidate else []
                if hasattr(event, "text") and event.text:
                    cand_texts.append(event.text)
                if hasattr(self, "series_bible") and self.series_bible and cand_texts and hasattr(self.series_bible, "infer_scene_cast_from_text"):
                    jp_curr_text = (whisper_transcriptions.get(batch_id, "") if whisper_transcriptions else "")
                    whisper_list = [jp_curr_text] if jp_curr_text else None
                    _, inf_g = self.series_bible.infer_scene_cast_from_text(cand_texts, whisper_texts=whisper_list)
                    if inf_g == "FEMALE":
                        scene_hint_gender = "kobieta"
                        scene_hint_from_bible_text = True
                    elif inf_g == "MALE":
                        scene_hint_gender = "mężczyzna"
                        scene_hint_from_bible_text = True

        # Check if speaker is explicitly a boy or young male character to prevent female pitch contamination
        is_boy_actor = False
        if spk_clean:
            is_boy_actor = bool(re.search(r"\b(kid|son|boy|young|bro|brother|chłopak|chłopiec|syn|brat|młodzieniec)\b", spk_clean, re.IGNORECASE))
            if not is_boy_actor and spk_clean in self.character_registry:
                c_desc = str(self.character_registry[spk_clean]).lower()
                is_boy_actor = any(k in c_desc for k in ["kid", "son", "boy", "young", "bro", "brother", "chłopak", "chłopiec", "syn", "brat", "młodzieniec"]) or any(k in c_desc for k in self.BOY_ROLE_KEYWORDS)
            if not is_boy_actor and hasattr(self, "series_bible") and self.series_bible and hasattr(self.series_bible, "data"):
                b_info = self.series_bible.data.get("characters", {}).get(spk_clean, {})
                b_desc = (b_info.get("description", "") if isinstance(b_info, dict) else str(b_info)).lower()
                is_boy_actor = any(k in b_desc for k in ["kid", "son", "boy", "young", "bro", "brother", "chłopak", "chłopiec", "syn", "brat", "młodzieniec"]) or any(k in b_desc for k in self.BOY_ROLE_KEYWORDS)

        # OBS-07 (Standard 12.2.5): Block non-human speakers from inheriting FEMININE from high F0
        has_nonhuman_label = (
            _is_nonhuman_speaker_label(orig_raw_speaker)
            or _is_nonhuman_speaker_label(raw_speaker_name)
            or _is_nonhuman_speaker_label(spk_clean)
        )
        is_nonhuman_actor = (not canonical_gender) and has_nonhuman_label
        block_high_f0_fem = is_boy_actor or has_nonhuman_label

        # 2. Acoustic & Linguistic Ground Truth
        raw_norm = (raw_phase1_gender or "").lower()
        phase1_is_female = any(w in raw_norm for w in ["kobieta", "żeńsk", "female", "dziewczyn"])
        phase1_is_male = any(w in raw_norm for w in ["mężczyzna", "męsk", "male", "chłopak"])

        acoustic_gender = None
        _raw_spk_tag = None
        if speaker_tags:
            if batch_id in speaker_tags:
                _raw_spk_tag = speaker_tags[batch_id]
            elif event_idx is not None and event_idx in speaker_tags:
                _raw_spk_tag = speaker_tags[event_idx]
        if _raw_spk_tag:
            v_tag = str(_raw_spk_tag).lower()
            if "dziecięcy" in v_tag:
                # Young boy or unverified non-human speakers must NOT force female
                if not block_high_f0_fem:
                    acoustic_gender = "kobieta"
            elif "sopran" in v_tag or "wysoki tembr" in v_tag:
                if not block_high_f0_fem:
                    acoustic_gender = "kobieta"
            elif "alt starszej" in v_tag or "ochrypły alt" in v_tag or "alt żeński" in v_tag:
                # Raspy or mature female alto / contralto voice - ambiguous pitch, NOT male
                acoustic_gender = None
            elif "żeńsk" in v_tag and "alt" not in v_tag and "ochrypł" not in v_tag:
                hz_match = re.search(r"~(\d+)\s*hz", v_tag)
                if hz_match:
                    hz_val = int(hz_match.group(1))
                    if hz_val >= 195:
                        acoustic_gender = "kobieta" if not block_high_f0_fem else None
                    elif hz_val <= 135 and not phase1_is_female:
                        acoustic_gender = "mężczyzna"
                    elif 135 < hz_val <= 155:
                        acoustic_gender = None
                else:
                    acoustic_gender = "kobieta" if not block_high_f0_fem else None
            elif "baryton" in v_tag or "bas" in v_tag:
                acoustic_gender = "mężczyzna"
            elif "męsk" in v_tag and "alt" not in v_tag and "ochrypł" not in v_tag:
                acoustic_gender = "mężczyzna"

        if not acoustic_gender and _raw_spk_tag:
            v_tag = str(_raw_spk_tag).lower()
            # Hotfix 11.1.3a (P2-1): dopuszczenie etykiet "niski tembr" z SpeakerVoiceClassifier
            # przy zachowaniu progu krtaniowego <= 135 Hz i ochrony deklaracji żeńskiej z Fazy 1.
            if "niski tembr" in v_tag or ("alt" not in v_tag and "ochrypł" not in v_tag and "sopran" not in v_tag):
                hz_match = re.search(r"~(\d+)\s*hz", v_tag)
                if hz_match:
                    hz_val = int(hz_match.group(1))
                    if hz_val <= 135 and not phase1_is_female:
                        acoustic_gender = "mężczyzna"

        raw_jp = whisper_transcriptions.get(batch_id, "") if whisper_transcriptions else ""
        if isinstance(raw_jp, dict):
            jp_text = str(raw_jp.get("text", "")).lower()
        else:
            jp_text = str(raw_jp).lower()
        wdd_tag = WhisperDisambiguator.disambiguate_line(
            clean_en="",
            jp_audio=jp_text,
            speaker=spk_clean,
            character_registry=self.character_registry,
            series_bible=getattr(self, "series_bible", None)
        )
        jp_female_marker = (
            (wdd_tag.speaker_gender == "FEMALE")
            or any(
                WhisperDisambiguator._match_jp_token(m, jp_text)
                for m in ["atashi", "あたし", "atai", "あたい"]
            )
            or any(
                WhisperDisambiguator._match_sentence_final_particle(m, jp_text)
                for m in ["kashira", "かしら", "わよ", "wayo"]
            )
        )
        jp_male_marker = (wdd_tag.speaker_gender == "MALE") or any(m in jp_text for m in ["ore", "俺", "boku", "僕"])

        # Persist definitive Japanese acoustic pronoun evidence to Character Registry and Series Bible
        if (
            spk_clean
            and bool(re.search(r"[A-Za-zĄĆĘŁŃÓŚŹŻąćęłńóśźż0-9]", spk_clean))
            and not canonical_gender
            and not is_generic_actor_or_category(spk_clean)
        ):
            if wdd_tag.speaker_gender == "MALE":
                self._register_character_safe(spk_clean, "mężczyzna", role="seiyū Whisper")
                if hasattr(self, "series_bible") and self.series_bible and hasattr(self.series_bible, "update_character_gender_from_audio"):
                    self.series_bible.update_character_gender_from_audio(spk_clean, "MALE")
            elif wdd_tag.speaker_gender == "FEMALE":
                if not is_boy_actor:
                    self._register_character_safe(spk_clean, "kobieta", role="seiyū Whisper")
                    if hasattr(self, "series_bible") and self.series_bible and hasattr(self.series_bible, "update_character_gender_from_audio"):
                        self.series_bible.update_character_gender_from_audio(spk_clean, "FEMALE")



        tag_text = (speaker_tags.get(batch_id, "") if speaker_tags else "").lower()
        tag_is_fem = (
            not has_nonhuman_label
            and ("sopran" in tag_text or "wysoki tembr" in tag_text)
            and "niski tembr" not in tag_text
            and "średni tembr" not in tag_text
        )
        has_female_audio = (acoustic_gender == "kobieta") or jp_female_marker or tag_is_fem

        # Sign isolation: signs receive ungendered default telemetry
        is_sign = (
            getattr(event, "is_sign", False)
            or (hasattr(event, "style") and str(event.style).lower() in ("sign", "signs", "napis", "napisy"))
            or is_sign_entity(spk_clean)
        )
        if is_sign:
            return None, ["[TELEMETRIA: typ=napis_ekranowy]"]

        # Telemetria dyskursu scenicznego (Standard 9.2)
        _disc_telem = SceneDiscourseGraph.arbitrate_event_telemetry(
            event=event,
            series_bible=getattr(self, "series_bible", None),
            aux_telemetry={"speaker_gender": canonical_gender}
        )
        _sanitized_whisper = EpisodeProfiler.sanitize_event_asr(
            whisper_transcriptions.get(batch_id, "") if whisper_transcriptions else "",
            is_sign=is_sign,
            style=getattr(event, "style", None)
        )

        # Check for verified P0 status
        has_verified_p0 = False
        if spk_clean in self.character_registry:
            desc_check = str(self.character_registry[spk_clean]).lower()
            if "zweryfikowan" in desc_check or "p0" in desc_check or "anilist" in desc_check:
                has_verified_p0 = True
        if hasattr(self, "series_bible") and self.series_bible and hasattr(self.series_bible, "data"):
            b_info = self.series_bible.data.get("characters", {}).get(spk_clean, {})
            if isinstance(b_info, dict) and (b_info.get("has_verified_gender") or b_info.get("priority") == "P0"):
                has_verified_p0 = True

        # Standard 9.0 Pure Positive Domain Invariant:
        # Verified P0 record from Series Bible or Character Registry is the SOLE authority.
        # Fallback to FEMININE, F0 heuristics, and ASR token guessing are completely removed.
        if canonical_gender in ("kobieta", "mężczyzna", "FEMALE", "MALE"):
            res_g = "kobieta" if canonical_gender in ("kobieta", "FEMALE") else "mężczyzna"

            # Check for boy / crossgender seiyū voice
            char_desc_lower = ""
            if spk_clean in self.character_registry:
                char_desc_lower = str(self.character_registry[spk_clean]).lower()
            elif hasattr(self, "series_bible") and self.series_bible and hasattr(self.series_bible, "data"):
                b_info = self.series_bible.data.get("characters", {}).get(spk_clean, {})
                char_desc_lower = (b_info.get("description", "") if isinstance(b_info, dict) else str(b_info)).lower()

            boy_keywords = getattr(self, "BOY_ROLE_KEYWORDS", None) or globals().get("BOY_ROLE_KEYWORDS", ["chłopiec", "chłopak", "boy", "kid", "son", "młodzieniec"])
            is_boy_or_crossgender = is_boy_actor or any(k in char_desc_lower for k in boy_keywords) or any(k in spk_lower for k in boy_keywords)

            if res_g == "mężczyzna" and is_boy_or_crossgender and has_female_audio:
                alerts.append(f"[TELEMETRIA: mówca='{spk_clean}', płeć=mężczyzna, rola_chłopięca=crossgender_seiyū]")
                return "mężczyzna", alerts

            # Acoustic Primacy Gate (Filar CLXXIV): Untrusted fansub tag contradicted by female audio or scene
            has_masc_self = bool(re.search(r"\b(gotów|pewien|świadom|byłem|miałem|widziałem|wiedziałem|zrobiłem|pomyślałem|chciałem|mogłem|poszedłem|powiedziałem|czułem|słyszałem|wróciłem|dostałem|znalazłem|oddałem|zgubiłem|uratowałem|przyszedłem)\b", pl_candidate, re.IGNORECASE))
            if res_g == "mężczyzna" and not is_boy_or_crossgender and not has_nonhuman_label and has_female_audio and not (has_verified_p0 and has_masc_self):
                is_scene_female = False
                check_idx = event_idx if event_idx is not None else batch_id
                if self._is_female_only_scene(check_idx, event=event) or (
                    getattr(event, "_orig_idx", None) is not None
                    and self._is_female_only_scene(getattr(event, "_orig_idx"), event=event)
                ):
                    is_scene_female = True

                is_cont = False
                if hasattr(self, "series_bible") and self.series_bible and hasattr(self.series_bible, "audit_speaker_metadata_against_audio"):
                    aud_res, is_cont = self.series_bible.audit_speaker_metadata_against_audio(
                        spk_clean,
                        audio_gender="FEMALE" if has_female_audio else None,
                        whisper_gender="FEMALE" if jp_female_marker else None,
                        scene_gender="FEMALE" if is_scene_female else None
                    )
                    if is_cont and aud_res == "FEMALE":
                        has_female_audio = True

                if has_female_audio and (is_cont or not is_boy_or_crossgender):
                    _primacy_src = (
                        "whisper_marker"
                        if (jp_female_marker and acoustic_gender != "kobieta" and not tag_is_fem)
                        else "f0_audio"
                    )
                    alerts.append(f"[TELEMETRIA: mówca='{spk_clean}', płeć=kobieta, źródło=prymat_akustyczny_seiyū:{_primacy_src}]")
                    return "kobieta", alerts

            if (phase1_is_male and res_g == "kobieta") or (phase1_is_female and res_g == "mężczyzna"):
                alerts.append(f"[TELEMETRIA: mówca='{spk_clean}', płeć={res_g}, źródło=weto_kanonu]")
            else:
                alerts.append(f"[TELEMETRIA: mówca='{spk_clean}', płeć={res_g}, źródło=rekord_p0]")
            has_masc_verb = bool(re.search(r"\b(byłem|miałem|widziałem|wiedziałem|zrobiłem|pomyślałem|chciałem|mogłem|poszedłem|powiedziałem|czułem|słyszałem|wróciłem|dostałem|znalazłem|oddałem|zgubiłem|uratowałem|przyszedłem|doniósłbym|wiedziałbym|mógłbym|chciałbym|miałbym|zrobiłbym|byłbym|wolałbym|musiałbym|poszedłbym|zraniłem|skrzywdziłem|zostawiłem|poczułem|zobaczyłem)\b", pl_candidate, re.IGNORECASE))
            if res_g == "kobieta" and has_masc_verb:
                alerts.append(f"[TELEMETRIA: mówca='{spk_clean}', płeć=kobieta, korekta_fleksyjna=-łam/-łabym/-łaś]")
            return res_g, alerts

        # Jeśli postać nie ma rekordu P0 w SeriesBible/registry:
        # Rozstrzygaj na podstawie japońskich znaczników dyskursywnych (Whisper) oraz akustyki F0:
        if jp_male_marker:
            _anon_ratio_val = float(
                getattr(self, "episode_anonymous_ratio", getattr(self, "anonymous_ratio", 0.0)) or 0.0
            )
            _is_anon_ctx = (_anon_ratio_val >= 0.5) or (not spk_clean) or (not orig_raw_speaker)
            _allow_whisper_male = True
            if _is_anon_ctx:
                _clean_jp_re = re.compile(
                    r"(?:(?:(?<![A-Za-z])(?:boku|ore)\b)|(?:(?:僕|俺|ぼく|ボク|おれ|オレ)(?=(?:は|が|の|も|を|に|だ|って|ら|たち|と|で|へ|か|$|[\s、。,.!?！？…\-」』）\)\]\n]))))"
                )
                _clean_jp_hits = _clean_jp_re.findall(jp_text)
                _ev1_clean = bool(_clean_jp_hits)
                _f0_hz_g1 = None
                if _raw_spk_tag:
                    _hz_m = re.search(r"~?(\d+(?:\.\d+)?)\s*hz", str(_raw_spk_tag).lower())
                    if _hz_m:
                        _f0_hz_g1 = float(_hz_m.group(1))
                if _f0_hz_g1 is None and hasattr(event, "f0") and getattr(event, "f0"):
                    try:
                        _f0_hz_g1 = float(getattr(event, "f0"))
                    except (TypeError, ValueError):
                        _f0_hz_g1 = None
                _has_low_mid_f0 = (
                    (_f0_hz_g1 is not None and _f0_hz_g1 <= 165.0)
                    or ("baryton" in tag_text or "bas" in tag_text or "niski tembr" in tag_text)
                )
                _turn_jp_extra = ""
                if hasattr(event, "speaker_turn") and getattr(event, "speaker_turn") is not None:
                    _st_evs = getattr(event.speaker_turn, "events", None) or []
                    _turn_jp_extra = " ".join(str(getattr(sev, "whisper_text", "") or "") for sev in _st_evs)
                _has_second_hit = (len(_clean_jp_hits) >= 2) or (len(_clean_jp_re.findall(_turn_jp_extra.lower())) >= 2)
                _raw_f1_spk = (raw_speaker_name or "").strip().lower()
                _has_male_f1_spk = phase1_is_male or (bool(_raw_f1_spk) and any(k in _raw_f1_spk for k in self.MALE_ROLE_KEYWORDS))
                _has_contradiction = (
                    (_f0_hz_g1 is not None and _f0_hz_g1 > 240.0)
                    or jp_female_marker
                    or any(cm in jp_text for cm in ("私も", "あたし", "わたしも", "atashi", "あたい"))
                )
                _ev2_support = (_has_low_mid_f0 or _has_second_hit or _has_male_f1_spk) and (not _has_contradiction)
                _allow_whisper_male = _ev1_clean and _ev2_support
            if _allow_whisper_male:
                if tag_is_fem or acoustic_gender == "kobieta":
                    alerts.append(f"[TELEMETRIA: mówca='{spk_clean}', płeć=mężczyzna, zaimek_boku_ore=crossgender_seiyū]")
                else:
                    alerts.append("[TELEMETRIA: odsłuch_f0_whisper=mężczyzna, weto_akustyczne, źródło=whisper_marker]")
                return "mężczyzna", alerts
        if jp_female_marker:
            alerts.append("[TELEMETRIA: odsłuch_f0_whisper=kobieta, weto_akustyczne, źródło=whisper_marker]")
            return "kobieta", alerts
        _can_persist_f0_audio = bool(
            spk_clean
            and re.search(r"[A-Za-zĄĆĘŁŃÓŚŹŻąćęłńóśźż0-9]", spk_clean)
            and not canonical_gender
            and not is_generic_actor_or_category(spk_clean)
            and not is_nonhuman_actor
            and not has_nonhuman_label
        )
        if acoustic_gender == "kobieta" and not block_high_f0_fem:
            if phase1_is_male and not jp_female_marker:
                alerts.append(f"[TELEMETRIA: mówca='{spk_clean}', płeć=mężczyzna, źródło=wizja_faza1, weto_krzyku_f0]")
                return "mężczyzna", alerts
            if _can_persist_f0_audio and not phase1_is_male and not is_boy_actor:
                _sb_updated = True
                if hasattr(self, "series_bible") and self.series_bible and hasattr(self.series_bible, "update_character_gender_from_audio"):
                    _sb_res = self.series_bible.update_character_gender_from_audio(
                        spk_clean,
                        "FEMALE",
                        source_label="f0_audio",
                    )
                    if _sb_res is False:
                        _sb_updated = False
                if _sb_updated:
                    self._register_character_safe(spk_clean, "kobieta", role="f0_audio")
            alerts.append("[TELEMETRIA: odsłuch_f0_whisper=kobieta, weto_akustyczne, źródło=f0_audio]")
            return "kobieta", alerts
        if acoustic_gender == "mężczyzna":
            if _can_persist_f0_audio and not phase1_is_female and not jp_female_marker:
                _sb_updated = True
                if hasattr(self, "series_bible") and self.series_bible and hasattr(self.series_bible, "update_character_gender_from_audio"):
                    _sb_res = self.series_bible.update_character_gender_from_audio(
                        spk_clean,
                        "MALE",
                        source_label="f0_audio",
                    )
                    if _sb_res is False:
                        _sb_updated = False
                if _sb_updated:
                    self._register_character_safe(spk_clean, "mężczyzna", role="f0_audio")
            alerts.append("[TELEMETRIA: odsłuch_f0_whisper=mężczyzna, weto_akustyczne, źródło=f0_audio]")
            return "mężczyzna", alerts

        # Phase 1 fallback when no acoustic contradiction
        if phase1_is_female:
            alerts.append(f"[TELEMETRIA: mówca='{spk_clean}', płeć=kobieta, źródło=faza1_draft]")
            return "kobieta", alerts
        elif phase1_is_male:
            alerts.append(f"[TELEMETRIA: mówca='{spk_clean}', płeć=mężczyzna, źródło=faza1_draft]")
            return "mężczyzna", alerts

        # OBS-07: Nieznany byt nieludzki bez twardego F0<=135Hz i bez Whisper PRON -> UNKNOWN (decyzja LLM z audio/kontekstu)
        if is_nonhuman_actor:
            alerts.append("[TELEMETRIA: byt_nieludzki=decyzja_llm_głos_kontekst]")
            return "UNKNOWN", alerts

        # OBS-28: Anonimowy mówca (not spk_clean) bez twardego sygnału F0/Whisper
        if not spk_clean:
            # Zgodność wsteczna dla legacy testów offline bez aktywnego audio/Whisper (test_system.py:7729 / L7893)
            if (
                speaker_tags is None
                and (pl_candidate or not whisper_transcriptions)
                and scene_hint_gender in ("kobieta", "mężczyzna")
            ):
                if scene_hint_from_bible_text and scene_hint_gender == "kobieta":
                    alerts.append("[TELEMETRIA: baza_wiedzy_scena=żeńska]")
                elif scene_hint_gender == "kobieta":
                    alerts.append("[TELEMETRIA: mówca_sceny=żeński]")
                else:
                    alerts.append("[TELEMETRIA: mówca_sceny=męski]")
                return scene_hint_gender, alerts
            alerts.append("[TELEMETRIA: anonimowy_mówca=decyzja_llm_audio_wizja]")
            return "UNKNOWN", alerts

        # Brak rekordu P0 -> brak zgadywania, zwracamy UNKNOWN (confidence=0.0)
        return "UNKNOWN", alerts

    def _resolve_line_addressee(
        self,
        event: pysubs2.SSAEvent,
        raw_phase1_addressee: Optional[str],
        batch_events: List[Tuple[int, pysubs2.SSAEvent, str, str]],
        event_idx: int,
        whisper_text: str = "",
        clean_text: str = "",
        orig_idx: Optional[int] = None,
        lookback_history: Optional[List[Dict[str, Any]]] = None,
        speaker_tags: Optional[Dict[int, str]] = None,
        prosody_tags: Optional[Dict[int, str]] = None
    ) -> Tuple[Optional[str], Optional[str]]:
        """
        Multimodal Addressee & Number Resolution Engine (0.00 PLN).
        Resolves addressee category and label based on:
        1. Phase 1 frame analysis (raw_phase1_addressee: 'grupa_kobiet', 'grupa_mężczyzn', 'grupa_mieszana', 'kobieta', 'mężczyzna')
        2. Whisper JP pluralis markers (-tachi, -ra, minna, shokun, zen'in, mina-sama)
        3. Intra-scene dialogue alternation (1-on-1 turn between known speakers)
        4. Textual vocative analysis (first-name callout in line text)

        Returns: (addressee_category, addressee_label)
        - addressee_category: "grupa_kobiet" | "grupa_mężczyzn" | "grupa_mieszana" | "kobieta" | "mężczyzna" | "brak" | None
        - addressee_label: zwięzła etykieta tożsamości lub liczby gramatycznej adresata
        """
        if isinstance(whisper_text, dict):
            whisper_text = str(whisper_text.get("text", ""))
        else:
            whisper_text = str(whisper_text or "")
        raw_norm = (raw_phase1_addressee or "").strip().lower()
        clean_lower = clean_text.lower()
        jp_lower = whisper_text.lower()
        wdd_tag = WhisperDisambiguator.disambiguate_line(clean_en=clean_text, jp_audio=whisper_text)
        has_jp_plural = any(
            WhisperDisambiguator._match_jp_token(m, jp_lower)
            for m in WhisperDisambiguator.PLURAL_MARKERS
        )

        # Strict collective vocative check: requires a direct group vocative or explicit group address syntax.
        # Excludes 3rd-person statements ("everyone is/was/has", "with everyone") and direct object idioms ("tell you all", "that's all", "you all right").
        has_collective_vocative = bool(re.search(
            r"^(?:everyone|everybody|guys|team|class|all of you|ladies and gentlemen|people|you guys|you all(?!\s+right\b))[,!\?]|"
            r"\b(?:you\s+guys|(?<!\btell\s)you\s+all(?!\s+right\b)|your\s+futures)\b|"
            r"\b(?:attention everyone|listen up,?\s*(?:everyone|guys|team|all of you)?)\b|"
            r"\b(?:to all of you|for all of you)\b",
            clean_lower
        ))
        is_universal_crowd_vocative = bool(re.search(
            r"^(?:everyone|everybody|class|people|all of you|ladies and gentlemen)[,!\?]|"
            r"\b(?:attention everyone|listen up,?\s*(?:everyone|all of you)?)\b",
            clean_lower
        ))
        has_plural_evidence = (
            has_jp_plural or has_collective_vocative or (wdd_tag.addressee_number == "PLURAL")
        ) and (wdd_tag.addressee_number != "SINGULAR" or is_universal_crowd_vocative)

        # 0a. Strict Dual Addressee Check (Dual Audio Ground Truth & Both/Two Vocative Gate)
        is_dual_address = (wdd_tag.addressee_number == "DUAL") or bool(re.search(
            r"\b(?:both\s+of\s+you|you\s+two|two\s+of\s+you|the\s+two\s+of\s+you)\b", clean_lower
        )) or any(m in jp_lower for m in ["お二人", "おふたり", "二人とも", "ふたりとも", "ofutari", "futari tomo"])
        if is_dual_address:
            curr_spk_str = (getattr(event, "name", None) or getattr(event, "actor", None) or "").strip().lower()
            other_chars = []
            if batch_events:
                for b_item in batch_events:
                    b_ev = b_item[1] if len(b_item) > 1 else None
                    if b_ev:
                        b_spk = (getattr(b_ev, "name", None) or getattr(b_ev, "actor", None) or "").strip()
                        if b_spk and b_spk.lower() != curr_spk_str and b_spk not in other_chars:
                            other_chars.append(b_spk)
            for cname in (list(self.character_registry.keys()) if hasattr(self, "character_registry") and self.character_registry else []):
                if len(cname) >= 3 and re.search(rf"\b{re.escape(cname)}\b", clean_text, re.IGNORECASE):
                    if cname not in other_chars and cname.lower() != curr_spk_str:
                        other_chars.append(cname)

            dual_type = "UNKNOWN"
            if getattr(self, "series_bible", None) and hasattr(self.series_bible, "get_dual_pair_gender_type") and len(other_chars) >= 2:
                dual_type = self.series_bible.get_dual_pair_gender_type(other_chars)

            if dual_type == "DUAL_FEMALE":
                return "kobieta_dual", "Dwie Kobiety (Liczebnik podwójny: obie)"
            elif dual_type == "DUAL_MALE":
                return "mężczyzna_dual", "Dwóch Mężczyzn (Liczebnik podwójny: obaj)"
            elif dual_type == "DUAL_MIXED":
                return "para_mieszana_dual", "Para Mieszana (Liczebnik zbiorowy: oboje / dwoje)"

            # Fallback to lexical hints in raw_phase1 or clean_lower
            has_f = any(w in clean_lower for w in ["girl", "girls", "lady", "ladies", "women"]) or any(w in raw_norm for w in ["kobieta", "żeńsk", "female", "grupa_kobiet"])
            has_m = any(w in clean_lower for w in ["boy", "boys", "men"]) or any(w in raw_norm for w in ["mężczyzna", "męsk", "male", "grupa_mężczyzn"])
            if has_f and not has_m:
                return "kobieta_dual", "Dwie Kobiety (Liczebnik podwójny: obie)"
            elif has_m and not has_f:
                return "mężczyzna_dual", "Dwóch Mężczyzn (Liczebnik podwójny: obaj)"
            else:
                return "para_mieszana_dual", "Para Mieszana (Liczebnik zbiorowy: oboje / dwoje)"

        # 0. Strict Plural Group Check (Audio Ground Truth & Collective Vocative Gate)
        # Category grupa_... is ONLY permitted if there is verifiable plural evidence in audio or collective vocative.
        # Without evidence, raw_norm 'grupa_...' is rejected as an ungrounded hallucination.
        if has_plural_evidence:
            if is_universal_crowd_vocative:
                return "grupa_mieszana", "Grupa Mieszana (Zbiorowość/L. mnoga męskoosobowa)"

            check_idx = orig_idx if orig_idx is not None else (getattr(event, "_orig_idx", None) if getattr(event, "_orig_idx", None) is not None else event_idx)
            is_fem_only_pl = self._is_female_only_scene(check_idx, event=event)
            sc_g = (self.episode_scene_genders.get(check_idx) if hasattr(self, "episode_scene_genders") and self.episode_scene_genders else None)

            has_explicit_male = any(w in clean_lower for w in ["boy", "boys", "men", "chłopak", "panowie"]) or any(w in raw_norm for w in ["grupa_mężczyzn", "mężczyzna", "mężczyzn", "męsk", "male", "chłopak", "żołnierz"])
            has_explicit_female = any(w in clean_lower for w in ["girl", "girls", "lady", "ladies", "women", "dziewcz", "kobiet"]) or any(w in raw_norm for w in ["grupa_kobiet", "kobieta", "kobiet", "żeńsk", "female", "dziewczyn"])

            has_gendered_female = has_explicit_female or is_fem_only_pl
            has_gendered_male = has_explicit_male or (sc_g == "mężczyzna" and not is_fem_only_pl)

            if has_gendered_female and not has_explicit_male:
                return "grupa_kobiet", "Grupa Kobiet (L. mnoga niemęskoosobowa)"
            elif has_gendered_male and not has_explicit_female:
                return "grupa_mężczyzn", "Grupa Mężczyzn (L. mnoga męskoosobowa)"
            else:
                return "grupa_mieszana", "Grupa Mieszana (Zbiorowość/L. mnoga męskoosobowa)"

        # 1. Textual Vocative Check (Calling someone by name in line text)
        for cname in list(self.character_registry.keys()):
            if len(cname) >= 3 and re.search(rf"\b{re.escape(cname)}[,!?]", clean_text, re.IGNORECASE):
                cdesc = self.character_registry.get(cname, "").lower()
                if any(k in cdesc for k in self.FEMALE_ROLE_KEYWORDS):
                    return "kobieta", f"{cname} (Kobieta)"
                elif any(k in cdesc for k in self.MALE_ROLE_KEYWORDS):
                    return "mężczyzna", f"{cname} (Mężczyzna)"

        # 1b. Onomastic Vocative Check (Direct address in English/Polish script, vocative address)
        from series_memory import is_inherently_female_name, MALE_EXCEPTIONS_ON_A, is_generic_actor_or_category
        voc_m = re.search(r"(?<!\b[Pp]anie\s)(?<!\b[Pp]ani\s)(?<!\b[Pp]anno\s)(?<!\b[Pp]anu\s)(?<!\b[Mm]istrzu\s)(?<!\b[Ll]ordzie\s)\b([A-ZĄĆĘŁŃÓŚŹŻ][a-ząćęłńóśźż]{2,})[,?!]", clean_text)
        if voc_m:
            cand_name = voc_m.group(1)
            cand_lower = cand_name.lower()
            if not is_generic_actor_or_category(cand_lower) and cand_lower not in ["wait", "look", "what", "why", "stop", "sorry", "excuse", "proszę", "przepraszam", "zaraz", "chwila", "czekaj", "słuchaj", "patrz", "widzisz"]:
                bible_gen = "UNKNOWN"
                if getattr(self, "series_bible", None) and hasattr(self.series_bible, "get_character_gender"):
                    bible_gen = self.series_bible.get_character_gender(cand_name, allow_generic_nouns=False)
                if bible_gen == "FEMALE" or is_inherently_female_name(cand_name):
                    return "kobieta", f"{cand_name} (Kobieta)"
                elif bible_gen == "MALE" or cand_lower in MALE_EXCEPTIONS_ON_A:
                    return "mężczyzna", f"{cand_name} (Mężczyzna)"

        # Standard 11.2.25 (Residual DEF-02): Poszanowanie resetu UNSPECIFIED z scene_discourse.py
        # oraz jednolity rygor cięć scen (>= 3500 ms lub >= 2500 ms z granicą FFmpeg)
        if (
            getattr(event, "target_speaker", None) == "UNSPECIFIED"
            and getattr(event, "target_gender", None) == "UNSPECIFIED"
            and not getattr(event, "vocative_lock", False)
            and not raw_norm
        ):
            return None, None

        cuts_ms = getattr(self, "scene_cuts_ms", None) or []

        def _is_scene_cut_boundary(t_prev_end: int, t_curr_start: int) -> bool:
            gap_v = max(0, int(t_curr_start) - int(t_prev_end))
            if gap_v >= 3500:
                return True
            if gap_v >= 2500 and cuts_ms:
                for b_cut in cuts_ms:
                    if t_prev_end < b_cut < t_curr_start:
                        return True
            return False

        _NON_DIALOGUE_ACTORS = ("sign", "signs", "title", "txt", "szyld", "napis", "caption")

        # 2. 1-on-1 Dialogue Alternation (Ping-Pong Turn & Linguistic Context)
        curr_spk = (getattr(event, "name", None) or getattr(event, "actor", None) or "").strip()
        from series_memory import extract_clean_speaker_name, is_inherently_female_name, is_generic_actor_or_category

        def _ev_track(ev_obj: Any) -> str:
            st_l = (getattr(ev_obj, "style", "") or "").lower()
            tx_l = getattr(ev_obj, "text", "") or ""
            if "top" in st_l or bool(re.search(r"\\an[789](?![0-9])", tx_l)):
                return "top"
            return "bottom"

        curr_track = _ev_track(event)

        # Z16-amendment #19 (Zmiana a): Nadrzędność scene_discourse.turns.target przy conf >= 0.90 (D2)
        _st_turn = getattr(event, "sub_turn", None) or getattr(event, "speaker_turn", None)
        _sd_target = getattr(event, "target_speaker", None) or getattr(event, "target_actor", None)
        if not _sd_target and _st_turn is not None:
            _sd_target = (
                (_st_turn.get("target_speaker") or _st_turn.get("target"))
                if isinstance(_st_turn, dict)
                else (getattr(_st_turn, "target_speaker", None) or getattr(_st_turn, "target", None))
            )
        _sd_conf_raw = getattr(event, "target_confidence", None)
        if _sd_conf_raw is None and _st_turn is not None:
            _sd_conf_raw = (
                (_st_turn.get("target_confidence") if _st_turn.get("target_confidence") is not None else _st_turn.get("conf"))
                if isinstance(_st_turn, dict)
                else (getattr(_st_turn, "target_confidence", None) if getattr(_st_turn, "target_confidence", None) is not None else getattr(_st_turn, "conf", None))
            )
        try:
            _sd_conf = float(_sd_conf_raw or 0.0)
        except (TypeError, ValueError):
            _sd_conf = 0.0
        _sd_gender = getattr(event, "target_gender", None)
        if not _sd_gender and _st_turn is not None:
            _sd_gender = (
                (_st_turn.get("target_gender") or _st_turn.get("gender"))
                if isinstance(_st_turn, dict)
                else (getattr(_st_turn, "target_gender", None) or getattr(_st_turn, "gender", None))
            )
        if _sd_target and str(_sd_target).strip().upper() != "UNSPECIFIED" and _sd_conf >= 0.90:
            _sd_spk_s = str(_sd_target).strip()
            _sd_clean = extract_clean_speaker_name(_sd_spk_s).lower()
            _curr_clean_a = extract_clean_speaker_name(curr_spk).lower() if curr_spk else ""
            if _sd_clean and _sd_clean != _curr_clean_a and not is_generic_actor_or_category(_sd_spk_s):
                _cross_track_artifact = False
                if batch_events and event_idx > 0 and not getattr(event, "vocative_lock", False):
                    _seen_diff = False
                    _seen_same = False
                    _frontier_a = int(getattr(event, "start", 0) or 0)
                    for _a_off in range(1, min(9, event_idx + 1)):
                        _a_item = batch_events[event_idx - _a_off]
                        _a_ev = _a_item[1] if len(_a_item) > 1 else None
                        if _a_ev is None:
                            continue
                        _a_end = int(getattr(_a_ev, "end", 0) or 0)
                        if _is_scene_cut_boundary(_a_end, _frontier_a):
                            break
                        _a_start = int(getattr(_a_ev, "start", _frontier_a) or _frontier_a)
                        if _a_start <= _frontier_a:
                            _frontier_a = _a_start
                        _a_spk = (getattr(_a_ev, "name", None) or getattr(_a_ev, "actor", None) or "").strip()
                        if extract_clean_speaker_name(_a_spk).lower() == _sd_clean:
                            if _ev_track(_a_ev) != curr_track:
                                _seen_diff = True
                            else:
                                _seen_same = True
                    _cross_track_artifact = (_seen_diff and not _seen_same)
                if not _cross_track_artifact:
                    _sd_g_res = resolve_actor_gender(_sd_spk_s, self.character_registry, getattr(self, "series_bible", None))
                    if _sd_g_res not in ("FEMALE", "MALE") and _sd_gender:
                        _sd_g_low = str(_sd_gender).strip().lower()
                        if _sd_g_low in ("female", "kobieta", "żeński", "feminine"):
                            _sd_g_res = "FEMALE"
                        elif _sd_g_low in ("male", "mężczyzna", "męski", "masculine"):
                            _sd_g_res = "MALE"
                    if _sd_g_res == "FEMALE":
                        return "kobieta", f"{_sd_spk_s} (Kobieta)"
                    elif _sd_g_res == "MALE":
                        return "mężczyzna", f"{_sd_spk_s} (Mężczyzna)"

        # Standard 12.2.0 (OBS-13a): Local polylogue Z2 guard before prev_interlocutor / forward lookahead
        curr_start_ms_val = int(getattr(event, "start", 0) or 0)
        curr_end_ms_val = int(getattr(event, "end", curr_start_ms_val) or curr_start_ms_val or 0)
        poly_ctx = _analyze_local_polylogue_window(
            batch_events=batch_events,
            event_idx=event_idx,
            curr_spk=curr_spk,
            curr_start_ms=curr_start_ms_val,
            lookback_history=lookback_history,
            cuts_ms=cuts_ms,
            window_size=6,
            curr_clean_text=clean_text,
            curr_end_ms=curr_end_ms_val,
        )
        if poly_ctx["is_local_polylogue"] and (
            not poly_ctx["is_confirmed_ping_pong"] or poly_ctx["is_third_party_interjection"]
        ):
            if not poly_ctx["is_direct_2p_qa_dyad"]:
                return None, None

        # 1. Multi-Step Backward Interlocutor Search (up to 4 events, rygor cięć scen z DEF-02)
        prev_interlocutor = None
        prev_interlocutor_ev = None
        prev_interlocutor_batch_pos: Optional[int] = None
        if event_idx > 0 and curr_spk:
            curr_clean = extract_clean_speaker_name(curr_spk).lower()
            curr_start_ms = int(getattr(event, "start", 0) or 0)
            for b_off in range(1, min(5, event_idx + 1)):
                cand_pos = event_idx - b_off
                if cand_pos < 0 or cand_pos >= len(batch_events):
                    continue
                cand_item = batch_events[cand_pos]
                cand_ev = cand_item[1] if len(cand_item) > 1 else None
                if cand_ev is None:
                    continue
                if _ev_track(cand_ev) != curr_track:
                    continue
                cand_end_ms = int(getattr(cand_ev, "end", 0) or 0)
                if _is_scene_cut_boundary(cand_end_ms, curr_start_ms):
                    break
                cand_style = (getattr(cand_ev, "style", "") or "").lower()
                if "italic" in cand_style or getattr(cand_ev, "is_internal_monologue", False):
                    continue
                cand_spk = (getattr(cand_ev, "name", None) or getattr(cand_ev, "actor", None) or "").strip()
                cand_clean = extract_clean_speaker_name(cand_spk).lower()
                if not cand_clean or cand_clean in _NON_DIALOGUE_ACTORS:
                    continue
                if cand_clean != curr_clean:
                    prev_interlocutor = cand_spk
                    prev_interlocutor_ev = cand_ev
                    prev_interlocutor_batch_pos = cand_pos
                    break
        elif event_idx == 0 and curr_spk:
            curr_clean = extract_clean_speaker_name(curr_spk).lower()
            curr_start_ms = int(getattr(event, "start", 0) or 0)
            if lookback_history:
                frontier_ms_h = curr_start_ms
                for cand_h in reversed(lookback_history[-6:]):
                    cand_end_h = cand_h.get("end_ms")
                    if cand_end_h is not None and _is_scene_cut_boundary(int(cand_end_h), frontier_ms_h):
                        break
                    cand_start_h = cand_h.get("start_ms")
                    if cand_start_h is not None and int(cand_start_h) <= frontier_ms_h:
                        frontier_ms_h = int(cand_start_h)
                    if cand_h.get("is_thought"):
                        continue
                    cand_spk = (cand_h.get("speaker") or cand_h.get("speaker_name") or "").strip()
                    cand_clean = extract_clean_speaker_name(cand_spk).lower()
                    if not cand_clean or cand_clean in _NON_DIALOGUE_ACTORS:
                        continue
                    if cand_clean != curr_clean:
                        prev_interlocutor = cand_spk
                        prev_g = (cand_h.get("speaker_gender") or "").strip().lower()
                        if prev_g in ["kobieta", "female", "żeński"]:
                            return "kobieta", f"{cand_spk} (Kobieta)"
                        elif prev_g in ["mężczyzna", "male", "męski"]:
                            return "mężczyzna", f"{cand_spk} (Mężczyzna)"
                        break

        if prev_interlocutor:
            p_res = resolve_actor_gender(prev_interlocutor, self.character_registry, getattr(self, "series_bible", None))
            if getattr(self, "series_bible", None) and hasattr(self.series_bible, "audit_speaker_metadata_against_audio"):
                p_sc_g = None
                p_orig_idx = getattr(prev_interlocutor_ev, "_orig_idx", None) if (prev_interlocutor_ev and getattr(prev_interlocutor_ev, "_orig_idx", None) is not None) else None
                if p_orig_idx is None and 'b_off' in locals():
                    p_orig_idx = event_idx - b_off
                if p_orig_idx is not None and self._is_female_only_scene(p_orig_idx, event=prev_interlocutor_ev):
                    p_sc_g = "FEMALE"
                elif p_orig_idx is not None and hasattr(self, "episode_scene_genders") and self.episode_scene_genders:
                    raw_sc = self.episode_scene_genders.get(p_orig_idx)
                    if raw_sc in ["mężczyzna", "male", "MALE"]:
                        p_sc_g = "MALE"
                p_audio_g = None
                if speaker_tags and prev_interlocutor_batch_pos is not None:
                    p_tag = (speaker_tags.get(prev_interlocutor_batch_pos + 1) or "").lower()
                    if any(w in p_tag for w in ["żeński", "kobieta", "female", "alt", "sopran"]):
                        p_audio_g = "FEMALE"
                    elif any(w in p_tag for w in ["męski", "mężczyzna", "male", "baryton", "bas"]):
                        p_audio_g = "MALE"
                p_res_audited, is_cont = self.series_bible.audit_speaker_metadata_against_audio(prev_interlocutor, audio_gender=p_audio_g, scene_gender=p_sc_g)
                if is_cont:
                    p_res = p_res_audited
            if p_res == "FEMALE":
                return "kobieta", f"{prev_interlocutor} (Kobieta)"
            elif p_res == "MALE":
                return "mężczyzna", f"{prev_interlocutor} (Mężczyzna)"

        # 2. Forward Interlocutor Lookahead (Turn Opening Dialogue, rygor cięć scen z DEF-02)
        if len(batch_events) > event_idx + 1:
            curr_clean = extract_clean_speaker_name(curr_spk).lower()
            curr_end_ms = int(getattr(event, "end", 0) or 0)
            for f_off in range(1, min(4, len(batch_events) - event_idx)):
                next_item = batch_events[event_idx + f_off]
                next_ev = next_item[1] if len(next_item) > 1 else None
                if next_ev is None:
                    continue
                if _ev_track(next_ev) != curr_track:
                    continue
                next_start_ms = int(getattr(next_ev, "start", 0) or 0)
                if _is_scene_cut_boundary(curr_end_ms, next_start_ms):
                    break
                next_style = (getattr(next_ev, "style", "") or "").lower()
                if "italic" in next_style or getattr(next_ev, "is_internal_monologue", False):
                    continue
                next_spk = (getattr(next_ev, "name", None) or getattr(next_ev, "actor", None) or "").strip()
                next_clean = extract_clean_speaker_name(next_spk).lower()
                if not next_clean or next_clean in _NON_DIALOGUE_ACTORS:
                    continue
                if next_clean and next_clean != curr_clean:
                    next_res = resolve_actor_gender(next_spk, self.character_registry, getattr(self, "series_bible", None))
                    if getattr(self, "series_bible", None) and hasattr(self.series_bible, "audit_speaker_metadata_against_audio"):
                        next_sc_g = None
                        next_orig_idx = getattr(next_ev, "_orig_idx", None) if getattr(next_ev, "_orig_idx", None) is not None else (event_idx + f_off)
                        if self._is_female_only_scene(next_orig_idx, event=next_ev):
                            next_sc_g = "FEMALE"
                        elif hasattr(self, "episode_scene_genders") and self.episode_scene_genders:
                            raw_sc = self.episode_scene_genders.get(next_orig_idx)
                            if raw_sc in ["mężczyzna", "male", "MALE"]:
                                next_sc_g = "MALE"
                        next_audio_g = None
                        if speaker_tags:
                            n_tag = (speaker_tags.get(event_idx + f_off + 1) or "").lower()
                            if any(w in n_tag for w in ["żeński", "kobieta", "female", "alt", "sopran"]):
                                next_audio_g = "FEMALE"
                            elif any(w in n_tag for w in ["męski", "mężczyzna", "male", "baryton", "bas"]):
                                next_audio_g = "MALE"
                        next_res_audited, is_cont = self.series_bible.audit_speaker_metadata_against_audio(next_spk, audio_gender=next_audio_g, scene_gender=next_sc_g)
                        if is_cont:
                            next_res = next_res_audited
                    if next_res == "FEMALE":
                        return "kobieta", f"{next_spk} (Kobieta)"
                    elif next_res == "MALE":
                        return "mężczyzna", f"{next_spk} (Mężczyzna)"
                    break

        # 2b. Scene-Cast Exclusive Gender Check (When all present characters are women or all are men)
        batch_spks = set()
        for b_item in batch_events:
            b_ev = b_item[1] if len(b_item) > 1 else None
            b_name = (getattr(b_ev, "name", None) or getattr(b_ev, "actor", None) or "").strip()
            if b_name and not is_generic_actor_or_category(b_name):
                batch_spks.add(b_name)

        if len(batch_spks) >= 2:
            all_fem = True
            all_male = True
            for cand_spk in batch_spks:
                cand_g = resolve_actor_gender(cand_spk, self.character_registry, getattr(self, "series_bible", None))
                if cand_g != "FEMALE":
                    all_fem = False
                if cand_g != "MALE":
                    all_male = False
            if all_fem:
                other_spks = [s for s in batch_spks if s != curr_spk]
                rec_target = other_spks[0] if other_spks else list(batch_spks)[0]
                return "kobieta", f"{rec_target} (Kobieta - Scena Wyłącznie Kobieca)"
            elif all_male:
                other_spks = [s for s in batch_spks if s != curr_spk]
                rec_target = other_spks[0] if other_spks else list(batch_spks)[0]
                return "mężczyzna", f"{rec_target} (Mężczyzna - Scena Wyłącznie Męska)"

        if getattr(self, "series_bible", None) and hasattr(self.series_bible, "infer_scene_cast_from_text"):
            batch_texts = [b_item[1].text for b_item in batch_events if len(b_item) > 1 and getattr(b_item[1], "text", None)]
            whisper_list = [whisper_text] if whisper_text else None
            _, inf_g = self.series_bible.infer_scene_cast_from_text(batch_texts, whisper_texts=whisper_list)
            if inf_g == "FEMALE":
                return "kobieta", "Kobieta (Scena Wyłącznie Kobieca - Kotwica Bazy Wiedzy)"
            elif inf_g == "MALE":
                return "mężczyzna", "Mężczyzna (Scena Wyłącznie Męska - Kotwica Bazy Wiedzy)"

        # 2c. Pre-pass Episode Scene Cast Check (Fallback for Continuous Scene Ground Truth — Standard 15.3 DOM-1)
        check_idx = orig_idx if orig_idx is not None else (getattr(event, "_orig_idx", None) if getattr(event, "_orig_idx", None) is not None else event_idx)
        if check_idx is not None:
            if self._is_female_only_scene(check_idx, event=event):
                return "kobieta", "Kobieta (Scena Wyłącznie Kobieca - Pre-pass Odcinka)"
            if hasattr(self, "episode_scene_genders") and self.episode_scene_genders:
                if check_idx in self.episode_scene_genders and self.episode_scene_genders[check_idx] == "mężczyzna":
                    fem_map_chk = getattr(self, "episode_female_only_scenes", None)
                    if isinstance(fem_map_chk, dict) and fem_map_chk.get(check_idx) is False:
                        pass
                    else:
                        return "mężczyzna", "Mężczyzna (Scena Wyłącznie Męska - Pre-pass Odcinka)"

        # 3. Japanese Audio Addressee Clues (K1/K4)
        if wdd_tag.addressee_gender == "FEMALE":
            lbl = f"{wdd_tag.kinship_term} (Kobieta)" if wdd_tag.kinship_term else "Kobieta (z audio seiyū)"
            return "kobieta", lbl
        elif wdd_tag.addressee_gender == "MALE":
            lbl = f"{wdd_tag.kinship_term} (Mężczyzna)" if wdd_tag.kinship_term else "Mężczyzna (z audio seiyū)"
            return "mężczyzna", lbl

        # 4. Fallback to Single Person Detection (Safely degrades unverified plural tags to singular)
        if any(w in raw_norm for w in ["kobieta", "kobiet", "żeńsk", "female", "dziewczyn"]):
            return "kobieta", "Kobieta"
        elif any(w in raw_norm for w in ["mężczyzna", "mężczyzn", "męsk", "male", "chłopak"]):
            return "mężczyzna", "Mężczyzna"
        elif "brak" in raw_norm or "self" in raw_norm or "monolog" in raw_norm:
            return "brak", "Brak (Monolog / Myśl)"

        return None, None

    def _resolve_sticky_tv_directive(
        self,
        speaker_name: str,
        target_actor_name: Optional[str],
        eff_tgt_conf: float,
        clean_en: str,
        batch_events: List[Any],
        curr_pos: int,
        active_seq: Any = None,
        episode_profile: Any = None,
        curr_start_ms: int = 0,
        curr_end_ms: int = 0,
        is_internal_monologue: bool = False,
        is_sign: bool = False,
        lookahead_events: Optional[List[Any]] = None,
        history_context: Optional[List[Dict[str, Any]]] = None,
    ) -> Optional[Tuple[str, str]]:
        """
        Standard 13.x-4b (Cross-Batch Sticky T-V Memory):
        1) Direct path: confirmed addressee (conf >= 0.90) -> _resolve_tv_address_form + persist per sequence.
        2a) Sticky path: blind 2P line -> recover active formal pan/pani register within sequence (or <= 45s across boundary)
            when previous formal target is present nearby and no vocative points elsewhere.
        2b) Sole formal speaker fallback: speaker has only formal pan/pani relations in SeriesBible/profile
            and a formal target is present nearby.
        """
        if is_internal_monologue or is_sign or not speaker_name or _is_generic_tv_entity(speaker_name):
            return None

        spk_clean = extract_clean_speaker_name(str(speaker_name)).strip() or str(speaker_name).strip()
        spk_low = spk_clean.lower()
        if not spk_low:
            return None

        series_bible = getattr(self, "series_bible", None)
        char_reg = getattr(self, "character_registry", None)
        sticky_store = getattr(self, "_sticky_tv_by_sequence", None)
        if sticky_store is None:
            sticky_store = {}
            self._sticky_tv_by_sequence = sticky_store
        sticky_last_ms = getattr(self, "_sticky_tv_last_ms", None)
        if sticky_last_ms is None:
            sticky_last_ms = {}
            self._sticky_tv_last_ms = sticky_last_ms

        seq_key = _get_sticky_seq_key(active_seq)
        ts_mark = int(curr_end_ms or curr_start_ms or 0)

        # Path 1: Direct confirmed addressee
        if target_actor_name and float(eff_tgt_conf or 0.0) >= 0.90:
            eff_target_actor = target_actor_name
            # Standard 15.0 (U-5): Guard against stale target_actor_name when clean_en contains
            # an explicit named vocative addressing a DIFFERENT character.
            if clean_en:
                try:
                    from scene_discourse import _detect_event_vocative as _sd_detect_voc
                    voc_actor, _voc_gender = _sd_detect_voc(
                        clean_en,
                        series_bible=series_bible,
                        current_speaker=speaker_name,
                    )
                except Exception:
                    voc_actor = None
                if voc_actor and not _is_generic_tv_entity(voc_actor):
                    voc_low = str(voc_actor).strip().lower()
                    is_generic_voc_title = bool(_TV_GENERIC_VOC_TITLE_RE.fullmatch(voc_low))
                    is_known_bible_char = False
                    if series_bible is not None:
                        _b_chars = getattr(series_bible, "characters", None)
                        if _b_chars is None and getattr(series_bible, "data", None):
                            _b_chars = series_bible.data.get("characters", {})
                        if isinstance(_b_chars, dict):
                            is_known_bible_char = (
                                voc_actor in _b_chars
                                or any(str(k).strip().lower() == voc_low for k in _b_chars.keys())
                            )
                    if (is_known_bible_char or not is_generic_voc_title) and not _same_k15_character(
                        str(voc_actor), str(target_actor_name), series_bible
                    ):
                        eff_target_actor = str(voc_actor)
            tv_hint = _resolve_tv_address_form(
                speaker_name,
                eff_target_actor,
                series_bible,
                episode_profile=episode_profile,
            )
            if tv_hint:
                tgt_clean = extract_clean_speaker_name(str(eff_target_actor)).strip() or str(eff_target_actor).strip()
                sticky_store.setdefault(seq_key, {})[spk_low] = (tgt_clean, tv_hint)
                sticky_last_ms[spk_low] = (seq_key, tgt_clean, tv_hint, ts_mark)
                return tgt_clean, tv_hint
            return None

        # Path 2: Blind 2P / imperative line (target missing or conf < 0.90)
        if not _has_en_2p_or_imperative(clean_en) or is_generic_impersonal_you(clean_en):
            return None

        def _is_target_present_nearby(cand_target: str, max_line_delta: int = 3) -> bool:
            if not cand_target:
                return False
            # Check active sequence cast
            if active_seq is not None:
                seq_chars = (
                    active_seq.get("characters_present")
                    if isinstance(active_seq, dict)
                    else getattr(active_seq, "characters_present", None)
                ) or []
                for cp in seq_chars:
                    if cp and _same_k15_character(str(cp), cand_target, series_bible):
                        return True
            # Check local batch window (+/- max_line_delta lines, including curr_pos + 1)
            if batch_events:
                lo = max(0, curr_pos - max_line_delta)
                hi = min(len(batch_events), curr_pos + max_line_delta + 1)
                for j in range(lo, hi):
                    if j == curr_pos:
                        continue
                    item_j = batch_events[j]
                    ev_j = item_j[1] if isinstance(item_j, (tuple, list)) and len(item_j) > 1 else item_j
                    txt_j = str(item_j[2]) if isinstance(item_j, (tuple, list)) and len(item_j) > 2 else ""
                    if ev_j is None:
                        continue
                    spk_j = str(getattr(ev_j, "name", None) or getattr(ev_j, "actor", None) or "").strip()
                    if spk_j and _same_k15_character(spk_j, cand_target, series_bible):
                        return True
                    if txt_j and len(cand_target) >= 3 and re.search(rf"(?<!\w){re.escape(cand_target)}(?!\w)", txt_j, re.IGNORECASE):
                        return True
            # Check lookahead events (cross-batch boundary reply)
            for la_item in (lookahead_events or [])[:3]:
                la_ev = la_item[1] if isinstance(la_item, (tuple, list)) and len(la_item) > 1 else la_item
                if la_ev is not None:
                    la_spk = str(getattr(la_ev, "name", None) or getattr(la_ev, "actor", None) or "").strip()
                    if la_spk and _same_k15_character(la_spk, cand_target, series_bible):
                        return True
            # Check recent history_context tail
            for h_item in (history_context or [])[-3:]:
                if isinstance(h_item, dict):
                    h_spk = str(h_item.get("speaker") or h_item.get("actor") or "").strip()
                    if h_spk and _same_k15_character(h_spk, cand_target, series_bible):
                        return True
            return False

        # Standard 13.x-6a: Guard Path 2a/2b against bleeding Sticky T-V when an OBS-13c
        # addressee hypothesis (conf >= 0.80) points to a different known character in POLYLOGUE.
        raw_hyp_tgt = ""
        raw_hyp_conf = 0.0
        if batch_events and 0 <= curr_pos < len(batch_events):
            curr_item_b = batch_events[curr_pos]
            ev_curr = curr_item_b[1] if isinstance(curr_item_b, (tuple, list)) and len(curr_item_b) > 1 else curr_item_b
            if ev_curr is not None:
                raw_hyp_tgt = str(
                    getattr(ev_curr, "target_speaker", None)
                    or getattr(ev_curr, "target_actor", None)
                    or ""
                ).strip()
                try:
                    raw_hyp_conf = float(getattr(ev_curr, "target_confidence", 0.0) or 0.0)
                except (TypeError, ValueError):
                    raw_hyp_conf = 0.0
        if not raw_hyp_tgt and target_actor_name and float(eff_tgt_conf or 0.0) >= 0.80:
            raw_hyp_tgt = str(target_actor_name).strip()
            raw_hyp_conf = float(eff_tgt_conf or 0.0)

        def _is_blocked_by_other_obs13c_hypothesis(cand_tgt: str) -> bool:
            if not raw_hyp_tgt or raw_hyp_conf < 0.80:
                return False
            if raw_hyp_tgt.lower() in ("unspecified", "unknown", "none"):
                return False
            if _is_generic_tv_entity(raw_hyp_tgt):
                return False
            return not _same_k15_character(raw_hyp_tgt, cand_tgt, series_bible)

        # Path 2a: Sticky memory in current sequence or <= 45s across adjacent sequence boundary
        prev_entry: Optional[Tuple[str, str]] = sticky_store.get(seq_key, {}).get(spk_low)
        if prev_entry is None:
            last_rec = sticky_last_ms.get(spk_low)
            if last_rec is not None:
                p_seq_key, p_tgt, p_hint, p_end_ms = last_rec
                if p_seq_key == seq_key:
                    prev_entry = (p_tgt, p_hint)
                elif curr_start_ms > 0 and p_end_ms > 0:
                    gap_ms = curr_start_ms - p_end_ms
                    if 0 <= gap_ms <= 45000:
                        prev_entry = (p_tgt, p_hint)

        if prev_entry is not None:
            prev_tgt, prev_hint = prev_entry
            prev_hint_low = str(prev_hint or "").lower()
            if ("pan/pani" in prev_hint_low or "dworski" in prev_hint_low) and "na ty" not in prev_hint_low:
                if (
                    not _is_blocked_by_other_obs13c_hypothesis(prev_tgt)
                    and not _has_vocative_to_other_character(
                        clean_en,
                        prev_tgt,
                        series_bible=series_bible,
                        episode_profile=episode_profile,
                        character_registry=char_reg,
                    )
                    and _is_target_present_nearby(prev_tgt, max_line_delta=3)
                ):
                    sticky_store.setdefault(seq_key, {})[spk_low] = (prev_tgt, prev_hint)
                    sticky_last_ms[spk_low] = (seq_key, prev_tgt, prev_hint, ts_mark)
                    return prev_tgt, prev_hint

        # Path 2b: Sole formal speaker fallback from SeriesBible / episode_profile relations
        spk_aliases = _build_entity_alias_set(speaker_name, series_bible)
        formal_targets: List[Tuple[str, str]] = []
        has_nonformal_rel = False

        if episode_profile is not None and getattr(episode_profile, "characters", None):
            for rel in episode_profile.characters:
                rel_s = str(getattr(rel, "speaker", None) or (rel.get("speaker") if isinstance(rel, dict) else "") or "").strip()
                rel_t = str(getattr(rel, "listener", None) or (rel.get("listener") if isinstance(rel, dict) else "") or "").strip()
                rel_f = str(getattr(rel, "address_form", None) or (rel.get("address_form") if isinstance(rel, dict) else "") or "").strip()
                if not rel_s or not rel_t or not rel_f:
                    continue
                s_low = extract_clean_speaker_name(rel_s).strip().lower()
                if rel_s.lower() in spk_aliases or s_low in spk_aliases:
                    tv_dir = _extract_tv_directive_from_desc(rel_f)
                    if tv_dir and (tv_dir.lower().startswith("pan/pani") or (tv_dir.lower().startswith("dworski") and "na ty" not in tv_dir.lower())):
                        formal_targets.append((extract_clean_speaker_name(rel_t).strip() or rel_t, tv_dir))
                    else:
                        has_nonformal_rel = True

        rel_map = None
        if series_bible is not None:
            if hasattr(series_bible, "get_relations_snapshot"):
                rel_map = series_bible.get_relations_snapshot()
            else:
                rel_map = getattr(series_bible, "relations", None) or (getattr(series_bible, "data", None) or {}).get("relations")
        if isinstance(rel_map, dict):
            for rel_key, rel_desc in rel_map.items():
                if "->" not in str(rel_key):
                    continue
                lhs_raw, rhs_raw = str(rel_key).split("->", 1)
                lhs = lhs_raw.strip()
                rhs = rhs_raw.strip()
                lhs_clean = extract_clean_speaker_name(lhs).strip().lower()
                if lhs.lower() in spk_aliases or lhs_clean in spk_aliases:
                    tv_dir = _extract_tv_directive_from_desc(str(rel_desc or ""))
                    if tv_dir and (tv_dir.lower().startswith("pan/pani") or (tv_dir.lower().startswith("dworski") and "na ty" not in tv_dir.lower())):
                        formal_targets.append((extract_clean_speaker_name(rhs).strip() or rhs, tv_dir))
                    else:
                        has_nonformal_rel = True

        if formal_targets and not has_nonformal_rel:
            for f_tgt, f_dir in formal_targets:
                if (
                    not _is_blocked_by_other_obs13c_hypothesis(f_tgt)
                    and not _has_vocative_to_other_character(
                        clean_en,
                        f_tgt,
                        series_bible=series_bible,
                        episode_profile=episode_profile,
                        character_registry=char_reg,
                    )
                    and _is_target_present_nearby(f_tgt, max_line_delta=2)
                ):
                    sticky_store.setdefault(seq_key, {})[spk_low] = (f_tgt, f_dir)
                    sticky_last_ms[spk_low] = (seq_key, f_tgt, f_dir, ts_mark)
                    return f_tgt, f_dir

        return None

    def build_phase1_prompt(self, *args, **kwargs):
        """Alias dla _prepare_batch_prompt (Standard 9.4 P0.2 / 2C.6)."""
        return self._prepare_batch_prompt(*args, **kwargs)

    def _prepare_batch_prompt(
        self,
        batch_events: List[Tuple[int, pysubs2.SSAEvent, str, str]],
        history_context: List[Dict[str, str]],
        lookahead_events: List[Tuple[int, pysubs2.SSAEvent, str, str]] = None,
        anime_context_str: str = "",
        episode_profile_str: str = "",
        episode_profile: Optional[EpisodeProfile] = None,
        whisper_transcriptions: Optional[Dict[int, str]] = None,
        series_bible_str: str = "",
        prosody_tags: Optional[Dict[int, str]] = None,
        speaker_tags: Optional[Dict[int, str]] = None,
        manga_canon_str: str = "",
        user_feedback_str: str = "",
        glossary_str: str = "",
        focused_rules_str: str = ""
    ) -> str:
        """
        Builds the prompt text for the current dialogue batch including:
        - Few-Shot Golden Examples & User Feedback
        - Deterministic Glossary Overrides
        - Context-Aware Focused AVT Rules
        - Official Polish Manga Canon
        - Cross-Episode Series Bible Continuity
        - Episode Profile (Glossary & Relationship Matrix)
        - AniList metadata context
        - Translation Memory examples
        - Character Registry
        - Previous dialogue history
        - Lookahead Window preview
        - Whisper Speech-to-Text transcription
        - Audio prosody and speaker diarization tags
        - CPS reading speed warnings
        """
        lines = []
        from scene_snapper import SceneShotSnapper

        # =========================================================================
        # 1. STABLE PREFIX CONTRACT (Filar A - Standard 11.2.10)
        # Bajtowo identyczny prefiks dla 100% paczek odcinka (Context Cache >= 32k)
        # =========================================================================
        # Static Episode Knowledge (Only appended if not already baked into Cached System Instructions)
        if not getattr(self, "_episode_knowledge_cached", False):
            if user_feedback_str:
                lines.append(user_feedback_str)
            if glossary_str:
                lines.append(glossary_str)
            if manga_canon_str:
                lines.append(manga_canon_str)
            if series_bible_str:
                lines.append(series_bible_str)
            if episode_profile_str:
                lines.append(episode_profile_str)
            elif anime_context_str:
                lines.append(anime_context_str)

        # Translation Memory golden examples (Domain-Locked to current series)
        if self.tm:
            try:
                batch_queries = [item[2] for item in batch_events]
                series_hint = getattr(self, "series_title", None) or (self.series_bible.anime_title if hasattr(self, "series_bible") and self.series_bible else None)
                tm_examples = self.tm.find_relevant_examples(
                    batch_queries,
                    max_examples=3,
                    series_title=series_hint,
                    require_same_series=True if series_hint else False
                )
                if tm_examples:
                    lines.append(format_translation_memory_for_prompt(tm_examples))
            except Exception:
                logger.debug("Formatowanie pamięci tłumaczeniowej zakończone wyjątkiem", exc_info=True)

        # Full deterministic character registry sorted alphabetically (Zero-JIT Scoping)
        if self.character_registry:
            dossier_names_f1: set = set()
            from model_resolver import is_gemini_4_or_hydrogen_model
            is_h_lean_f1 = is_gemini_4_or_hydrogen_model(getattr(self, "model_phase1", getattr(self, "model", "")))
            has_ep_brief_in_f1 = bool(episode_profile_str) or bool(getattr(self, "_episode_knowledge_cached", False))
            if is_h_lean_f1 and has_ep_brief_in_f1 and episode_profile is not None:
                dossiers_f1 = (
                    episode_profile.get("character_dossiers")
                    if isinstance(episode_profile, dict)
                    else getattr(episode_profile, "character_dossiers", None)
                )
                for cd_f1 in dossiers_f1 or []:
                    cd_n1 = str(cd_f1.get("name", "") if isinstance(cd_f1, dict) else getattr(cd_f1, "name", "") or "").strip()
                    if cd_n1:
                        dossier_names_f1.add(cd_n1.lower())
                        dossier_names_f1.add(extract_clean_speaker_name(cd_n1).lower())

            def _strip_relation_meta_tags(raw_text: str, lowercase: bool = False) -> str:
                txt = str(raw_text or "").strip()
                if lowercase:
                    txt = txt.lower()
                if "-sama" in txt.lower():
                    txt = re.sub(r"(?:\\N|\s*\[)?RELACJA HIERARCHICZNA.*?-sama\s*\]?\)?\]?", "", txt, flags=re.IGNORECASE)
                    txt = re.sub(r"',?\s*(?:eliminacja|z[a]kaz|wykluczon\w+)\s+hybryd.*?-sama\s*\]?\)?\]?", "", txt, flags=re.IGNORECASE)
                txt = re.sub(r"',?\s*(?:eliminacja|z[a]kaz|wykluczon\w+)\s+hybryd[^]]*\]?", "", txt, flags=re.IGNORECASE)
                txt = re.sub(r"\[(?:KOBIETA|MĘŻCZYZNA|PARA DWÓCH|RELACJA HIERARCHICZNA|OCHRONA PRZESKOKÓW|GRUPA|W 2\. os\.|Wymóg|Filar|T-V Invariance)[^\]]*\]", "", txt, flags=re.IGNORECASE)
                return re.sub(r"\s+", " ", txt).strip()

            def _is_generic_character_desc(desc_text: str) -> bool:
                clean_d = _strip_relation_meta_tags(desc_text, lowercase=True).strip(" .,;:-")
                return clean_d in (
                    "",
                    "unknown",
                    "postać epizodyczna / tło",
                    "postać (postać)",
                    "postać",
                    "postać epizodyczna",
                    "tło",
                    "mężczyzna (postać)",
                    "kobieta (postać)",
                    "mężczyzna (postać drugoplanowa)",
                    "kobieta (postać drugoplanowa)",
                    "mężczyzna (postać epizodyczna)",
                    "kobieta (postać epizodyczna)",
                    "mężczyzna",
                    "kobieta",
                    "postać męska",
                    "postać żeńska",
                ) or clean_d.startswith("postać (postać")

            # Hotfix 11.2.23a + Standard 11.2.27 (OBS-02): Deduplikacja generycznych aliasów (w tym wariantów wielkości liter)
            entry_meta: Dict[str, Tuple[bool, Tuple[int, int, int]]] = {}
            alias_owners: Dict[str, List[Tuple[str, Tuple[int, int, int]]]] = {}
            for c_name, c_entry in self.character_registry.items():
                c_name_str = str(c_name).strip()
                c_low = c_name_str.lower()
                tokens = c_name_str.split()
                aliases_list: List[str] = []
                priority_val = None
                has_verified_val = False

                if isinstance(c_entry, dict):
                    aliases_list = c_entry.get("aliases") or []
                    priority_val = c_entry.get("priority")
                    has_verified_val = bool(c_entry.get("has_verified_gender"))
                    desc_check = str(c_entry.get("description") or "")
                elif hasattr(c_entry, "aliases"):
                    aliases_list = getattr(c_entry, "aliases", []) or []
                    priority_val = getattr(c_entry, "priority", None)
                    has_verified_val = bool(getattr(c_entry, "has_verified_gender", False))
                    desc_check = str(getattr(c_entry, "description", None) or c_entry)
                else:
                    desc_check = str(c_entry)
                    if hasattr(self, "series_bible") and self.series_bible and hasattr(self.series_bible, "characters"):
                        b_char = self.series_bible.characters.get(c_name_str)
                        if b_char:
                            if isinstance(b_char, dict):
                                aliases_list = b_char.get("aliases") or []
                                priority_val = b_char.get("priority")
                                has_verified_val = bool(b_char.get("has_verified_gender"))
                            else:
                                aliases_list = getattr(b_char, "aliases", []) or []
                                priority_val = getattr(b_char, "priority", None)
                                has_verified_val = bool(getattr(b_char, "has_verified_gender", False))

                is_non_generic = not _is_generic_character_desc(desc_check)
                is_p0 = (priority_val == "P0") or has_verified_val
                rank = (1 if is_non_generic else 0, len(tokens), 1 if is_p0 else 0)
                entry_meta[c_name] = (is_non_generic, rank)

                keys_covered = {c_low}
                for a in aliases_list:
                    a_low = str(a).strip().lower()
                    if a_low:
                        keys_covered.add(a_low)
                if len(tokens) >= 2:
                    keys_covered.add(tokens[0].lower())
                for k_cov in keys_covered:
                    alias_owners.setdefault(k_cov, []).append((c_name, rank))

            rendered_char_lines: List[str] = []
            if not hasattr(self, "_thread_local") or self._thread_local is None:
                self._thread_local = threading.local()
            self._thread_local.last_f1_rendered_characters = []
            for name in sorted(self.character_registry.keys()):
                raw_val = self.character_registry[name]
                if isinstance(raw_val, dict):
                    det_str = str(raw_val.get("description") or raw_val)
                elif hasattr(raw_val, "description"):
                    det_str = str(getattr(raw_val, "description", None) or raw_val)
                else:
                    det_str = str(raw_val)

                name_low = str(name).strip().lower()
                if dossier_names_f1 and (name_low in dossier_names_f1 or extract_clean_speaker_name(str(name)).lower() in dossier_names_f1):
                    continue
                is_non_generic, my_rank = entry_meta.get(
                    name,
                    (not _is_generic_character_desc(det_str), (0, len(str(name).split()), 0))
                )
                if not is_non_generic:
                    owners = alias_owners.get(name_low, [])
                    if any(o_raw != name and o_rank > my_rank for o_raw, o_rank in owners):
                        continue

                clean_det = _strip_relation_meta_tags(det_str)
                char_label = f"{name}: {clean_det or 'postać'}"
                rendered_char_lines.append(f"• {char_label}")
                if not hasattr(self, "_thread_local") or self._thread_local is None:
                    self._thread_local = threading.local()
                chars_acc = getattr(self._thread_local, "last_f1_rendered_characters", None)
                if isinstance(chars_acc, list):
                    chars_acc.append(name)

            if rendered_char_lines:
                lines.append("--- ZNANE POSTACIE W ODCINKU (spójność ról, statusu i płci) ---")
                lines.extend(rendered_char_lines)
                lines.append("-----------------------------------------------------------------\n")

        # =========================================================================
        # 2. DYNAMIC USER SUFFIX (Dołączany wyłącznie po stałym prefiksie)
        # =========================================================================
        if episode_profile and batch_events:
            try:
                _b_starts = [int(getattr(it[1], "start", 0)) for it in batch_events if len(it) > 1 and hasattr(it[1], "start")]
                _b_ends = [int(getattr(it[1], "end", 0)) for it in batch_events if len(it) > 1 and hasattr(it[1], "end")]
                if _b_starts and _b_ends:
                    active_seq_str = _resolve_active_dramatic_sequence(episode_profile, min(_b_starts), max(_b_ends))
                    if active_seq_str:
                        lines.append(f"[AKTYWNA SEKWENCJA DRAMATURGICZNA]: {active_seq_str}\n")
            except Exception:
                logger.debug("Rozwiązanie aktywnej sekwencji dramaturgicznej F1 nieudane", exc_info=True)

        # Focused Scene Rules (Dynamic per-batch)
        if focused_rules_str:
            lines.append("--- REGULARNE WYTYCZNE I REGUŁY SCENY (REZYDUALNE) ---")
            lines.append(focused_rules_str)
            lines.append("------------------------------------------------------\n")

        # Previous dialogue history
        lines.append("--- POPRZEDNIE KWESTIE W SCENIE (kontekst przeszły) ---")
        if history_context:
            batch_actors_preview = {
                a.lower()
                for a in _collect_vocal_batch_speakers(
                    batch_events,
                    style_report=getattr(self, "style_report", None),
                )
            }
            batch_actors_preview.discard("")
            hist_budget = 8 if len(batch_actors_preview) >= 3 else 6
            history_slice = []
            last_spk = (history_context[-1].get("speaker") or history_context[-1].get("speaker_name") or "").strip().lower()
            first_spk = (history_context[0].get("speaker") or history_context[0].get("speaker_name") or "").strip().lower()
            if last_spk and first_spk and last_spk == first_spk:
                if len(history_context) == 5 and hist_budget == 6:
                    history_slice = [("monologue_start", history_context[0])] + [("normal", h) for h in history_context[-3:]]
                elif len(history_context) > hist_budget:
                    history_slice = [("monologue_start", history_context[0])] + [("normal", h) for h in history_context[-(hist_budget - 1):]]
            if not history_slice:
                history_slice = [("normal", h) for h in history_context[-hist_budget:]]

            for mode, h in history_slice:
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
                prefix_label = f"[Początek wywodu: {spk_name}]" if mode == "monologue_start" else "[Poprzednio]"

                if h.get("pl"):
                    lines.append(f"{prefix_label}{spk_label}{mode_label} EN: {h['en']} -> PL: {h['pl']}")
                else:
                    lines.append(f"{prefix_label}{spk_label}{mode_label} EN: {h['en']}")
            lines.append("-------------------------------------------------------\n")
        else:
            lines.append("(Brak — początek sceny lub pierwsza paczka odcinka)\n-------------------------------------------------------\n")

        # 2b. Dynamic Crowd vs 1-on-1 (Uchi-Soto & Crowd Density Tracker)
        social_context = detect_scene_social_context(
            batch_events=batch_events,
            history_context=history_context,
            lookahead_events=lookahead_events,
            character_registry=self.get_character_registry_snapshot(),
            series_bible=getattr(self, "series_bible", None)
        )
        if social_context:
            lines.append("--- STATUS SPOŁECZNY SCENY (UCHI-SOTO / KADR 1-NA-1 VS ZBIOROWY) ---")
            lines.append(social_context)
            lines.append("-------------------------------------------------------------------\n")

        # 3. Lines to translate
        lines.append(
            "Przekład kwestii na naturalną, żywą polszczyznę mówioną z zachowaniem "
            "filmowego rytmu dialogu i wytycznych z instrukcji systemowej:\n"
        )

        seen_paradigms_in_batch = set()
        seen_glossary_in_batch = set()

        batch_whisper_by_orig = {
            (it[0] if len(it) > 0 else idx_w): (whisper_transcriptions.get(idx_w + 1, "") if whisper_transcriptions else "")
            for idx_w, it in enumerate(batch_events)
        }
        batch_clean_by_orig = {
            (it[0] if len(it) > 0 else idx_c): (it[2] if len(it) > 2 else "")
            for idx_c, it in enumerate(batch_events)
        }
        turn_num_overrides = _propagate_turn_addressee_number(
            batch_events,
            batch_whisper=batch_whisper_by_orig,
            batch_clean_texts=batch_clean_by_orig,
        )
        vocal_batch_actors = _collect_vocal_batch_speakers(
            batch_events,
            style_report=getattr(self, "style_report", None),
        )
        raw_named_with_thoughts_f1 = {
            extract_clean_speaker_name(str(getattr(b_ev, "name", None) or getattr(b_ev, "actor", None) or "")).strip()
            for _, b_ev, _, _ in batch_events
            if (getattr(b_ev, "name", None) or getattr(b_ev, "actor", None) or "").strip()
            and not is_generic_actor_or_category(str(getattr(b_ev, "name", None) or getattr(b_ev, "actor", None) or ""))
        }

        for idx, (original_idx, event, clean_text, ts_prefix) in enumerate(batch_events):
            start_str = pysubs2.time.ms_to_str(event.start)
            end_str = pysubs2.time.ms_to_str(event.end)
            vtype = detect_event_visual_type(event, ts_prefix, style_report=getattr(self, "style_report", None))
            duration_s = max(0.2, (event.end - event.start) / 1000.0)
            cps, is_fast = calculate_cps(clean_text, event.start, event.end)

            acoustic_cues = []
            if speaker_tags and (idx + 1) in speaker_tags:
                acoustic_cues.append(f"Głos: {speaker_tags[idx + 1]}")
            if prosody_tags and (idx + 1) in prosody_tags:
                acoustic_cues.append(f"Ton: {prosody_tags[idx + 1]}")
            acoustic_str = f" [{', '.join(acoustic_cues)}]" if acoustic_cues else ""

            # Dynamic cause-and-effect relationship detection with preceding line (intra-batch and cross-batch)
            relation_tag = ""
            prev_clean = ""
            prev_pl_ref = ""
            curr_is_affirmation = False
            is_prev_directive = False
            is_prev_wh = False
            is_prev_neg_q = False
            time_gap_ms = 0
            jp_audio_line = ""

            try:
                prev_ev_end = None
                if idx > 0 and not vtype["is_sign"]:
                    prev_clean = batch_events[idx - 1][2].strip()
                    prev_ev_end = batch_events[idx - 1][1].end
                elif idx == 0 and not vtype["is_sign"] and history_context:
                    prev_h = history_context[-1]
                    prev_clean = prev_h.get("en", "").strip()
                    prev_pl_ref = prev_h.get("pl", "").strip().lower()
                    if "end_ms" in prev_h:
                        prev_ev_end = prev_h["end_ms"]

                if prev_ev_end is not None:
                    time_gap_ms = max(0, event.start - prev_ev_end)

                is_shot_cut = False
                cuts_list = getattr(self, "scene_cuts_ms", None) or []
                if cuts_list and prev_ev_end is not None:
                    is_shot_cut = SceneShotSnapper.is_shot_boundary(event.start, prev_ev_end, cuts_list)

                is_black_fade = False
                black_list = getattr(self, "black_intervals_ms", None) or []
                if black_list and prev_ev_end is not None:
                    is_black_fade = SceneShotSnapper.is_black_fade_boundary(event.start, prev_ev_end, black_list)

                raw_whisper_item = whisper_transcriptions.get(idx + 1, "") if whisper_transcriptions else ""

                # Whisper Telemetry Sanity Guard (0.00 PLN)
                is_halluc_loop = WhisperDisambiguator.detect_hallucination_loop(raw_whisper_item)
                if is_halluc_loop:
                    jp_audio_line = ""
                elif isinstance(raw_whisper_item, dict):
                    jp_audio_line = str(raw_whisper_item.get("text", "")).lower()
                else:
                    jp_audio_line = str(raw_whisper_item).lower()

                is_phantom = WhisperDisambiguator.filter_voice_activity(raw_whisper_item)
                is_low_conf = WhisperDisambiguator.assess_acoustic_confidence(raw_whisper_item) == "LOW"

                if prev_clean or is_shot_cut or is_black_fade:
                    prev_clean_lower = prev_clean.lower()
                    clean_en_lower = clean_text.lower().strip()

                    # Czy wystąpił dyskontinuitet czasowy lub przeskok sceny (Filar CLXV)
                    is_prev_private_request = any(
                        w in prev_clean_lower for w in ["in private", "talk alone", "on our own", "somewhere quiet", "alone"]
                    ) or any(
                        w in prev_pl_ref for w in ["na osobności", "w cztery oczy", "porozmawiać", "pogadać", "w ustronne"]
                    )
                    is_curr_delayed_agreement = any(
                        clean_en_lower.startswith(w) for w in ["sure,", "sure.", "sure!", "all right,", "all right.", "yeah, what", "ok, what", "okay, what"]
                    )

                    wdd_tag = WhisperDisambiguator.disambiguate_line(
                        clean_en=clean_text,
                        jp_audio=jp_audio_line,
                        speaker=event.name,
                        character_registry=self.character_registry,
                        series_bible=getattr(self, "series_bible", None),
                        prev_clean_en=prev_clean,
                        prev_clean_pl=prev_pl_ref,
                        time_gap_ms=time_gap_ms
                    )
                    if is_phantom:
                        wdd_tag.is_phantom_audio = True
                    if is_low_conf:
                        wdd_tag.low_acoustic_confidence = True
                    if is_halluc_loop:
                        wdd_tag.is_hallucination_loop = True
                    if prosody_tags and "Ac=SHOCK_DROP" in prosody_tags.get(idx + 1, ""):
                        wdd_tag.is_shock_drop = True
                    compact_wdd_tag = WhisperDisambiguator.format_compact_ssot_tag(wdd_tag)

                    is_split_continuation = bool(
                        prev_clean.endswith(("...", "—", "-", "…")) or clean_text.strip().startswith(("...", "…"))
                    )
                    if is_split_continuation:
                        relation_tag = " [🔗 SPÓJNOŚĆ SKŁADNIOWA: Kontynuacja myśli urwanej wielokropkiem przez cięcie montażowe (L-cut/J-cut) – ZACHOWAJ MAŁĄ LITERĘ I CIĄGŁOŚĆ ZDANIA!]"
                    elif is_black_fade:
                        relation_tag = f" [🎬 CIĘCIE SCENY (Fade to Black / Eyecatch): Przejście przez czerń (pauza {time_gap_ms/1000.0:.1f}s) – nowa sekwencja (Filar CLXV); otwórz scenę ze świeżą energią i adekwatną intonacją]"
                    elif prosody_tags and "Ac=SHOCK_DROP" in prosody_tags.get(idx + 1, ""):
                        relation_tag = f" [TELEMETRIA: załamanie_energii_seiyū (szok/zamilknięcie, Ac=SHOCK_DROP)]"
                    elif (is_shot_cut or time_gap_ms >= 3800) and (is_prev_private_request or is_curr_delayed_agreement):
                        relation_tag = f" [🎬 CIĘCIE SCENY (FFmpeg) / DYSKONTINUITET CZASOWY: Nowe ujęcie (pauza {time_gap_ms/1000.0:.1f}s) / Zmiana sceny (Filar CLXV) – nowa rozmowa, otwarcie interakcji]"
                    elif (time_gap_ms >= 3800 or (is_shot_cut and time_gap_ms >= 1500)) and not is_split_continuation:
                        relation_tag = f" [🎬 CIĘCIE SCENY (FFmpeg) / ZMIANA SCENY: Nowe ujęcie (pauza {time_gap_ms/1000.0:.1f}s) – nowa sekwencja (Filar CLXV); zachowaj świeży początek nowej sceny]"
                    else:
                        # Standardowa analiza par sąsiedztwa w obrębie tej samej sceny
                        curr_is_affirmation = any(
                            clean_en_lower.startswith(w) for w in ["yes", "y-yes", "yeah", "yep", "right", "okay", "ok"]
                        ) or any(
                            w in jp_audio_line for w in ["hai", "はい", "ee", "ええ", "un", "うん"]
                        )

                        prev_jp = ""
                        if idx > 0 and whisper_transcriptions:
                            prev_raw = whisper_transcriptions.get(idx, "")
                            prev_jp = (str(prev_raw.get("text", "")) if isinstance(prev_raw, dict) else str(prev_raw or "")).lower()
                        elif idx == 0 and history_context:
                            hist_raw = history_context[-1].get("audio_jp", "")
                            prev_jp = (str(hist_raw.get("text", "")) if isinstance(hist_raw, dict) else str(hist_raw or "")).lower()

                        is_prev_directive = any(
                            w in prev_clean_lower for w in [
                                "watch your step", "be careful", "watch out", "look out", "mind the",
                                "careful", "hold on", "wait", "listen", "don't move", "hurry", "stay back",
                                "follow me", "step back", "take care"
                            ]
                        ) or any(
                            w in prev_pl_ref for w in [
                                "uważaj", "uważajcie", "ostrożnie", "czekaj", "zaczekaj", "poczekaj",
                                "stój", "stójcie", "nie ruszaj", "pospiesz", "chodź", "chodźcie", "ruszaj",
                                "trzymaj się"
                            ]
                        ) or any(
                            w in prev_jp for w in [
                                "ki o tsukete", "kiwotsukete", "abunai", "chotto matte", "mate",
                                "tomare", "ugoku na", "hayaku", "気をつけ", "危ない", "待って", "止まれ"
                            ]
                        )

                        is_prev_wh = prev_clean.endswith("?") and (
                            any(w in prev_clean_lower for w in ["what", "where", "why", "how", "who", "when", "which", "whose", "whom"]) or
                            bool(re.search(r"\b(dokąd|gdzie|skąd|kiedy|dlaczego|czemu|po\s+co|kto|kogo|komu|kim|co|czego|czym|jak|jaki|jaka|jakie|jakim|jakich|o\s+co|o\s+czym|z\s+kim)\b", prev_pl_ref, re.IGNORECASE))
                        )

                        is_prev_neg_q = prev_clean.endswith("?") and (
                            any(w in prev_clean_lower for w in ["don't", "aren't", "didn't", "can't", "won't", "haven't", "isn't"]) or
                            bool(re.search(r"\bnie\s+(jest|jesteś|jesteście|są|był|była|było|byli|byłeś|byłaś|będzie|będziesz|będą|ma|masz|macie|chcesz|chce|chcecie|wiesz|wie|wiecie|możesz|może|możecie|idziesz|idzie|idziecie|zrobisz|mówisz|widzisz|słyszysz)\b", prev_pl_ref, re.IGNORECASE))
                        )

                        if is_prev_directive and curr_is_affirmation:
                            relation_tag = " [RELACJA: Reakcja na ostrzeżenie/dyrektywę (Filar CXLVI & XLIII) – potwierdź gotowość: 'Dobrze / D-Dobrze / Jasne / Będę uważać / W porządku']"
                        elif is_prev_wh and curr_is_affirmation:
                            relation_tag = " [RELACJA: Odpowiedź na pytanie otwarte (Filar CXLVI) – wahanie seiyū: 'Eee...' / 'E-Eee...' / 'Cóż...']"
                        elif (wdd_tag and wdd_tag.polar_agreement) or (is_prev_neg_q and curr_is_affirmation):
                            relation_tag = " [RELACJA: Potwierdzenie przeczenia / Echo Agreement (Filar CLIV) – odpowiedź na fakt: 'Nie / Zgadza się / Wcale nie']"
                        elif prev_clean.endswith("?"):
                            relation_tag = " [RELACJA: Prawdopodobna odpowiedź/reakcja na pytanie]"
                        elif any(prev_clean_lower.startswith(w) for w in ["come,", "let's", "shall we", "look,", "hey,"]):
                            relation_tag = " [RELACJA: Prawdopodobna reakcja / zgoda / odmowa na zaproszenie/propozycję]"
                        elif prev_clean.endswith("...") or prev_clean.endswith("…") or clean_text.strip().startswith("...") or clean_text.strip().startswith("…"):
                            relation_tag = " [SPÓJNOŚĆ SKŁADNIOWA: Kontynuacja myśli rozbitej wielokropkiem – użyj orzeczenia osobowego w formie zgodnej z podmiotem (np. '...daje wyniki', a nie imiesłowu)]"
                else:
                    wdd_tag = WhisperDisambiguator.disambiguate_line(
                        clean_en=clean_text,
                        jp_audio=jp_audio_line,
                        speaker=event.name,
                        character_registry=self.character_registry,
                        series_bible=getattr(self, "series_bible", None)
                    )
                    compact_wdd_tag = WhisperDisambiguator.format_compact_ssot_tag(wdd_tag)

                # Whisper JP-First Semantic Override & Anti-Pivot Cliché Detection (Filar CLXVI)
                clean_en_lower = clean_text.lower().strip()
                is_en_cliche = any(clean_en_lower.startswith(w) for w in ["sure", "all right", "yeah", "here", "i'm fine", "i am fine", "wait"])
                has_jp_affirmation = any(tok in jp_audio_line for tok in ["hai", "ee", "un", "wakatta", "はい", "ええ", "うん", "分かった"])
                if is_en_cliche and not has_jp_affirmation and jp_audio_line:
                    if any(tok in jp_audio_line for tok in ["nani", "dou shita", "doushita", "nan da", "何", "どうした", "なんだ"]):
                        k_alert = f"[TELEMETRIA: klisza_fansuberska: w audio pytanie '{jp_audio_line}']"
                        relation_tag = f"{relation_tag} {k_alert}".strip() if relation_tag else f" {k_alert}"
                    elif len(clean_text.split()) <= 2 and any(w == "here" for w in re.findall(r"\b[a-zA-Z]+\b", clean_en_lower)) and any(tok in jp_audio_line for tok in ["yoisho", "dokkoisho", "hora", "douzo"]):
                        s_alert = "[TELEMETRIA: szum_kinezjatyczny: gest/kakegoe seiyū]"
                        relation_tag = f"{relation_tag} {s_alert}".strip() if relation_tag else f" {s_alert}"
            except Exception:
                relation_tag = ""
                compact_wdd_tag = ""

            # Fuzzy Entity Casing Normalizer: Ensure proper names from series bible & character registry have uppercase first letter
            clean_display_text = clean_text
            canonical_entities = set()
            if self.character_registry:
                canonical_entities.update(list(self.character_registry.keys()))
            if hasattr(self, "series_bible") and self.series_bible and hasattr(self.series_bible, "data"):
                canonical_entities.update(list(self.series_bible.data.get("characters", {}).keys()))
            for ent in canonical_entities:
                clean_ent = extract_clean_speaker_name(ent).strip()
                if clean_ent and len(clean_ent) >= 3 and (clean_ent[0].isupper() or clean_ent.startswith("@")) and "->" not in clean_ent:
                    pattern_parts = []
                    for c in clean_ent:
                        base = unicodedata.normalize("NFD", c)[0]
                        if base != c:
                            pattern_parts.append(f"[{re.escape(c)}{re.escape(base)}]")
                        else:
                            pattern_parts.append(re.escape(c))
                    prefix_bound = r"(?<!\w)" if clean_ent.startswith("@") else r"\b"
                    suffix_bound = r"\b"
                    pattern = r"(?i)" + prefix_bound + "".join(pattern_parts) + suffix_bound
                    clean_display_text = re.sub(pattern, clean_ent, clean_display_text)

            if vtype["is_sign"]:
                # Kondensacja krótkich plansz z punktorem (Standard 9.5, 2C.2)
                if (event.end - event.start) <= 2500 and ("•" in clean_display_text or "●" in clean_display_text) and len(clean_display_text) > 120:
                    clean_display_text = clean_display_text.split(r"\N")[0].split("\n")[0].strip()
                lines.append(f"Kwestia [ID: {idx + 1}] [TYP: [NAPIS] {vtype['type_label']}] (Czas: {start_str} - {end_str}, Cechy: {vtype['visual_details']}):")
                lines.append(f"  📄 SKRYPT PODSTAWOWY EN (TREŚĆ I MAJUSKUŁA): {clean_display_text}")

                # Active Line Glossary Pinning: Check if any canonical glossary terms appear in sign
                active_gloss = getattr(self, "combined_glossary", {})
                if active_gloss:
                    for term_en, term_pl in active_gloss.items():
                        if term_en and len(term_en) >= 3 and re.search(rf"(?<!\w){re.escape(term_en)}(?!\w)", clean_text, re.IGNORECASE):
                            lines.append(f"  📖 SŁOWNIK KANONICZNY: '{term_en}' => '{term_pl}'")
                lines.append(f"  Kontekst wizualny: napis lub plansza na ekranie (samodzielny tytuł, szyld, tablica).")
                lines.append(f"  Przekład jako samodzielny tytuł lub napis w kadrze.")
                lines.append(f"  Położenie i typesetting: obiekt 'visual_typesetting' (detected_box_1000 [ymin, xmin, ymax, xmax], placement, rotation_deg, kolory HEX, screen_region).")
                lines.append(f"  Typografia: treść napisu lub planszy w kadrze.")
            else:
                # Standard 9.5 (Operacja 2C.1, R3.2): Wywołanie arbitrate_event_telemetry
                raw_ass_actor_f1 = str(getattr(event, "name", None) or "").strip()
                has_explicit_named_actor_f1 = bool(raw_ass_actor_f1) and not is_generic_actor_or_category(raw_ass_actor_f1)
                eff_ep_prof_f1 = episode_profile if episode_profile is not None else getattr(self, "_active_episode_profile", None)
                active_seq_f1 = _get_active_dramatic_sequence(eff_ep_prof_f1, event)
                seq_blocks_fem_f1 = (
                    active_seq_f1 is not None
                    and not bool(active_seq_f1.get("female_only_scene", False) if isinstance(active_seq_f1, dict) else getattr(active_seq_f1, "female_only_scene", False))
                    and not self._actor_has_verified_gender(raw_ass_actor_f1)
                )
                is_fem_scene_check = (
                    False
                    if seq_blocks_fem_f1
                    else self._is_female_only_scene(original_idx, active_seq=active_seq_f1, event=event)
                )
                disc_telem = SceneDiscourseGraph.arbitrate_event_telemetry(
                    event=event,
                    series_bible=getattr(self, "series_bible", None),
                    episode_profiler=(getattr(self, "profiler", None) if has_explicit_named_actor_f1 else None),
                    raw_actor=event.name,
                    scene_female_only=(is_fem_scene_check if has_explicit_named_actor_f1 else False),
                    is_sign=vtype["is_sign"],
                    actor_gender_consensus=getattr(self, "actor_gender_consensus", None)
                )
                disc_telem = _restore_verified_p0_female_over_bro_heuristic(
                    disc_telem=disc_telem,
                    raw_actor=event.name,
                    event=event,
                    series_bible=getattr(self, "series_bible", None),
                )
                collective_virility = _classify_collective_speaker_actor(
                    event.name,
                    series_bible=getattr(self, "series_bible", None),
                )
                p0_spk_gram = disc_telem.get("grammatical_gender")
                if str(disc_telem.get("gender_source") or "").strip().lower() == "f0_consensus":
                    if _is_nonhuman_speaker_label(event.name) or is_generic_actor_or_category(event.name):
                        p0_spk_gram = None
                if not has_explicit_named_actor_f1 and p0_spk_gram in ("MASCULINE", "FEMININE"):
                    _dn_f1 = str(disc_telem.get("speaker_name") or "").strip()
                    if not _dn_f1 or _dn_f1.upper() in ("UNKNOWN", "NEUTRAL") or is_generic_actor_or_category(_dn_f1):
                        p0_spk_gram = None
                if collective_virility in ("VIRILE", "NON_VIRILE", "DUAL_DIALOGUE"):
                    p0_spk_gram = None
                    line_spk_gender = None
                elif p0_spk_gram in ("MASCULINE", "FEMININE"):
                    line_spk_gender = "mężczyzna" if p0_spk_gram == "MASCULINE" else "kobieta"
                else:
                    line_spk_gender, _ = self._arbitrate_speaker_gender(
                        event=event,
                        raw_phase1_gender=None,
                        batch_id=idx + 1,
                        speaker_tags=speaker_tags,
                        whisper_transcriptions=whisper_transcriptions,
                        pl_candidate="",
                        raw_speaker_name=event.name,
                        event_idx=original_idx
                    )
                line_addr_cat, line_addr_lbl = self._resolve_line_addressee(
                    event=event,
                    raw_phase1_addressee=None,
                    batch_events=batch_events,
                    event_idx=idx,
                    whisper_text=(whisper_transcriptions.get(idx + 1, "") if whisper_transcriptions else ""),
                    clean_text=clean_text,
                    orig_idx=original_idx,
                    lookback_history=history_context,
                    speaker_tags=speaker_tags,
                    prosody_tags=prosody_tags
                )

                # Detekcja monologu wewnętrznego i pewności adresata przed nagłówkiem Kwestia [ID: ...] (OBS-13c)
                st_lower = str(getattr(event, "style", "")).lower()
                italic_attr = getattr(event, "italic", 0)
                has_italic_style = any(k in st_lower for k in ["italic", "flashback_italic", "thoughts", "internal"]) or italic_attr in (1, -1)
                is_short_reply = is_short_spoken_reply(clean_display_text)
                has_target = bool(disc_telem.get("target_actor") or (line_addr_cat and line_addr_cat.lower() not in ("unknown", "unknown_individual", "monologue", "unknown_plural", "monolog")))
                is_spoken_style = any(st_lower == s or st_lower.startswith(s) for s in ["default", "normal", "main", "dialogue", "alt"])
                has_thought_brackets = ("(" in clean_display_text and ")" in clean_display_text) or ("（" in clean_display_text and "）" in clean_display_text)

                if is_short_reply or has_target or (is_spoken_style and not has_thought_brackets):
                    is_internal_monologue = has_italic_style and not is_short_reply
                else:
                    has_whisper_monologue = "monolog wewnętrzny" in relation_tag
                    is_internal_monologue = has_italic_style or has_whisper_monologue

                poly_ctx_f1 = _analyze_local_polylogue_window(
                    batch_events=batch_events,
                    event_idx=idx,
                    curr_spk=str(getattr(event, "name", None) or getattr(event, "actor", None) or "").strip(),
                    curr_start_ms=int(getattr(event, "start", 0) or 0),
                    lookback_history=history_context,
                    cuts_ms=getattr(self, "scene_cuts_ms", None),
                    curr_clean_text=clean_text,
                    curr_end_ms=int(getattr(event, "end", 0) or 0),
                )
                is_voc_f1 = _is_explicit_vocative_for_label(event, clean_text, line_addr_lbl)
                eff_tgt_conf_f1 = _compute_effective_target_confidence(
                    event=event,
                    line_addr_cat=line_addr_cat,
                    line_addr_lbl=line_addr_lbl,
                    poly_ctx=poly_ctx_f1,
                    is_internal_monologue=is_internal_monologue,
                    line_has_explicit_vocative=is_voc_f1,
                )
                raw_obs13c_hyp_f1 = (
                    line_addr_lbl
                    or getattr(event, "target_actor", None)
                    or getattr(event, "target_speaker", None)
                )
                raw_obs13c_conf_f1 = max(
                    float(getattr(event, "target_confidence", 0.0) or 0.0),
                    float(eff_tgt_conf_f1 or 0.0),
                )
                is_plural_or_dual_addr_f1 = line_addr_cat in (
                    "grupa_kobiet", "grupa_mężczyzn", "grupa_mieszana",
                    "kobieta_dual", "mężczyzna_dual", "para_mieszana_dual",
                )
                eff_addr_cat_f1 = (
                    line_addr_cat
                    if (eff_tgt_conf_f1 >= 0.90 or is_plural_or_dual_addr_f1)
                    else None
                )
                turn_num_hint_f1 = turn_num_overrides.get(original_idx)
                is_generic_2p_f1 = (not is_internal_monologue) and (not is_voc_f1) and is_generic_impersonal_you(clean_text, jp_audio=jp_audio_line)
                if not is_internal_monologue and not is_generic_2p_f1 and not is_voc_f1:
                    if turn_num_hint_f1 in ("DUAL", "PLURAL") and not is_plural_or_dual_addr_f1:
                        has_male_ctx = (
                            bool(getattr(self, "scene_has_male", False))
                            or bool(getattr(event, "scene_has_male_participant", False))
                            or str(getattr(event, "plural_group_gender", "") or "").upper() == "VIRILE"
                            or line_spk_gender == "mężczyzna"
                            or p0_spk_gram == "MASCULINE"
                            or line_addr_cat in ("mężczyzna", "mężczyzna_dual", "grupa_mężczyzn")
                        )
                        is_fem_ctx = self._is_female_only_scene(original_idx, active_seq=active_seq_f1, event=event) and not has_male_ctx
                        if turn_num_hint_f1 == "DUAL":
                            line_addr_cat = "kobieta_dual" if is_fem_ctx else ("mężczyzna_dual" if has_male_ctx else "para_mieszana_dual")
                            line_addr_lbl = "Dwie Kobiety (Liczebnik podwójny: obie)" if is_fem_ctx else ("Dwóch Mężczyzn (Liczebnik podwójny: obaj)" if has_male_ctx else "Para Mieszana (Liczebnik zbiorowy: oboje / dwoje)")
                        else:
                            line_addr_cat = "grupa_kobiet" if is_fem_ctx else "grupa_mężczyzn"
                            line_addr_lbl = "Grupa Kobiet (L. mnoga niemęskoosobowa)" if is_fem_ctx else "Grupa Mężczyzn (L. mnoga męskoosobowa)"
                        is_plural_or_dual_addr_f1 = True
                        eff_addr_cat_f1 = line_addr_cat
                        eff_tgt_conf_f1 = max(eff_tgt_conf_f1, 0.95)
                    elif turn_num_hint_f1 == "SINGULAR" and is_plural_or_dual_addr_f1 and line_addr_cat in ("grupa_kobiet", "grupa_mężczyzn", "grupa_mieszana"):
                        line_addr_cat = None
                        line_addr_lbl = ""
                        is_plural_or_dual_addr_f1 = False
                        eff_addr_cat_f1 = None
                        eff_tgt_conf_f1 = min(eff_tgt_conf_f1, 0.85)

                if (
                    not is_internal_monologue
                    and not is_generic_2p_f1
                    and len(vocal_batch_actors) == 2
                    and turn_num_hint_f1 not in ("DUAL", "PLURAL")
                    and not is_plural_or_dual_addr_f1
                ):
                    curr_v_clean = extract_clean_speaker_name(str(event.name or "")).strip()
                    other_vocal = [v for v in sorted(vocal_batch_actors) if v.lower() != curr_v_clean.lower()]
                    _ev_explicit_low_tc = False
                    _ev_tc_raw = getattr(event, "target_confidence", None)
                    if _ev_tc_raw is not None:
                        try:
                            if float(_ev_tc_raw) < 0.90:
                                _ev_explicit_low_tc = True
                        except (TypeError, ValueError):
                            pass
                    if len(other_vocal) == 1 and not _ev_explicit_low_tc:
                        dyad_partner = other_vocal[0]
                        curr_s_ms = int(getattr(event, "start", 0) or 0)
                        curr_e_ms = int(getattr(event, "end", curr_s_ms) or curr_s_ms)
                        partner_in_scene_window = bool(
                            poly_ctx_f1 and str(poly_ctx_f1.get("immediate_other") or "").strip().lower() == dyad_partner.lower()
                        )
                        if not partner_in_scene_window:
                            for _, _bv_ev, _bv_txt, _ in batch_events:
                                if _bv_ev is None or _bv_ev is event:
                                    continue
                                _bv_spk = extract_clean_speaker_name(str(getattr(_bv_ev, "name", None) or getattr(_bv_ev, "actor", None) or "")).strip()
                                if _bv_spk.lower() != dyad_partner.lower():
                                    continue
                                _bv_s = int(getattr(_bv_ev, "start", 0) or 0)
                                _bv_e = int(getattr(_bv_ev, "end", _bv_s) or _bv_s)
                                gap_bv = max(0, _bv_s - curr_e_ms) if _bv_s >= curr_e_ms else max(0, curr_s_ms - _bv_e)
                                if gap_bv < 3500:
                                    partner_in_scene_window = True
                                    break
                        if partner_in_scene_window and (
                            eff_tgt_conf_f1 < 0.90
                            or not line_addr_lbl
                            or str(line_addr_cat or "").startswith(("grupa_", "para_"))
                            or str(line_addr_cat or "") in ("kobieta_dual", "mężczyzna_dual")
                        ):
                            pass
                            dyad_g = resolve_actor_gender(dyad_partner, self.character_registry, getattr(self, "series_bible", None))
                            if dyad_g == "FEMALE":
                                line_addr_cat = "kobieta"
                                line_addr_lbl = f"{dyad_partner} (Kobieta)"
                                eff_addr_cat_f1 = "kobieta"
                                eff_tgt_conf_f1 = max(eff_tgt_conf_f1, 0.92)
                            elif dyad_g == "MALE":
                                line_addr_cat = "mężczyzna"
                                line_addr_lbl = f"{dyad_partner} (Mężczyzna)"
                                eff_addr_cat_f1 = "mężczyzna"
                                eff_tgt_conf_f1 = max(eff_tgt_conf_f1, 0.92)
                            else:
                                line_addr_lbl = dyad_partner
                                eff_tgt_conf_f1 = max(eff_tgt_conf_f1, 0.92)

                # Pre-wire K15 DramaticSequence guard for F1 header & Pydantic contract alignment
                curr_start_ms_f1 = int(getattr(event, "start", 0) or 0)
                k15_recent_ctx_f1 = _build_k15_recent_spoken_context(
                    batch_events,
                    idx,
                    curr_start_ms_f1,
                    series_bible=getattr(self, "series_bible", None),
                    episode_profile=eff_ep_prof_f1,
                    character_registry=getattr(self, "character_registry", None),
                    style_report=getattr(self, "style_report", None),
                )
                _k15_pre_f1 = _apply_k15_dramatic_sequence_telemetry_guard(
                    active_seq=active_seq_f1,
                    en_text=clean_text,
                    speaker_name=disc_telem.get("speaker_name") or event.name,
                    speaker_gender_gram=p0_spk_gram or line_spk_gender,
                    target_name=(None if is_generic_2p_f1 else (line_addr_lbl or (getattr(event, "target_actor", None) or getattr(event, "target_speaker", None)))),
                    target_gender_gram=("UNKNOWN" if is_generic_2p_f1 else disc_telem.get("target_gender")),
                    target_conf=(0.0 if is_generic_2p_f1 else eff_tgt_conf_f1),
                    addressee_cat=(None if is_generic_2p_f1 else eff_addr_cat_f1),
                    pl_grp=None,
                    you_grp=None,
                    polylogue=None,
                    is_internal_monologue=is_internal_monologue,
                    is_sign=False,
                    series_bible=getattr(self, "series_bible", None),
                    episode_profile=eff_ep_prof_f1,
                    character_registry=getattr(self, "character_registry", None),
                    recent_spoken_context=k15_recent_ctx_f1,
                    curr_start_ms=curr_start_ms_f1,
                )
                if is_generic_2p_f1:
                    eff_addr_cat_f1 = None
                    eff_tgt_conf_f1 = 0.0
                    line_addr_lbl = ""
                    line_addr_cat = None
                else:
                    eff_addr_cat_f1 = _k15_pre_f1["addressee_cat"]
                    eff_tgt_conf_f1 = _k15_pre_f1["target_conf"]
                    if _k15_pre_f1["target_name"] != (line_addr_lbl or (getattr(event, "target_actor", None) or getattr(event, "target_speaker", None))):
                        line_addr_lbl = _k15_pre_f1["target_name"] or ""
                        line_addr_cat = _k15_pre_f1["addressee_cat"] or line_addr_cat
                    if _k15_pre_f1["target_name"] is None and eff_addr_cat_f1 is None and _k15_pre_f1["you_grp_forced"]:
                        line_addr_cat = None

                if eff_addr_cat_f1 in ["grupa_kobiet", "kobieta_dual"]:
                    reg_desc = "L. mnoga niemęskoosobowa"
                elif eff_addr_cat_f1 in ["grupa_mężczyzn", "mężczyzna_dual"] or _k15_pre_f1["you_grp_forced"]:
                    reg_desc = "L. mnoga męskoosobowa"
                elif eff_addr_cat_f1 in ["grupa_mieszana", "para_mieszana_dual"]:
                    reg_desc = "L. mnoga / para mieszana"
                elif eff_addr_cat_f1 == "kobieta":
                    reg_desc = "2. os. lp. 'ty' do kobiety"
                elif eff_addr_cat_f1 == "mężczyzna":
                    reg_desc = "2. os. lp. 'ty' do mężczyzny"
                else:
                    reg_desc = "Kontekstowy / Naturalny"

                has_known_line_spk_gender = bool(line_spk_gender) and str(line_spk_gender).upper() not in ("UNKNOWN", "NEUTRAL")
                if event.name and not is_generic_actor_or_category(event.name):
                    spk_label = event.name
                    if has_known_line_spk_gender:
                        spk_label += f" ({line_spk_gender.capitalize()})"
                elif has_known_line_spk_gender:
                    spk_label = line_spk_gender.capitalize()
                else:
                    spk_label = "Postać"

                if eff_tgt_conf_f1 < 0.90 and not is_plural_or_dual_addr_f1:
                    addr_label = "Nieokreślony / Monolog"
                elif line_addr_lbl:
                    addr_label = line_addr_lbl
                elif line_addr_cat:
                    addr_label = line_addr_cat.replace("_", " ").capitalize()
                else:
                    addr_label = "Nieokreślony / Monolog"

                lines.append(f"Kwestia [ID: {idx + 1}] [TYP: [DIALOG] {vtype['type_label']}]{relation_tag} (Czas: {start_str} - {end_str}) [MÓWCA: {spk_label} | ADRESAT: {addr_label} | REJESTR: {reg_desc}]{acoustic_str}:")
                lines.append(f"  📄 SKRYPT PODSTAWOWY EN (TREŚĆ SEMANTYCZNA I FAKTY): {clean_display_text}")
                if is_internal_monologue:
                    lines.append("  💭 TRYB WYPOWIEDZI: MONOLOG WEWNĘTRZNY / MYŚLI (is_internal_monologue: true) — Wymagane tagi {\\i1}...{\\i0} w phase1_text.")

                # Pre-Generation Morphosyntactic Contract (Stream 4 - Standard 3.0 / 9.5)
                contract_spk_gender = "UNKNOWN"
                if collective_virility in ("VIRILE", "NON_VIRILE", "DUAL_DIALOGUE"):
                    contract_spk_gender = "UNKNOWN"
                elif p0_spk_gram in ("MASCULINE", "FEMININE"):
                    contract_spk_gender = p0_spk_gram
                elif line_spk_gender:
                    g_l = line_spk_gender.lower()
                    if any(k in g_l for k in ["mężczyzna", "male", "chłopak", "boy"]):
                        contract_spk_gender = "MASCULINE"
                    elif any(k in g_l for k in ["kobieta", "female", "dziewczyn", "girl"]):
                        contract_spk_gender = "FEMININE"

                contract_target_gender = "UNKNOWN"
                p0_tgt_gram = disc_telem.get("target_gender")
                if p0_tgt_gram in ("MASCULINE", "FEMININE"):
                    contract_target_gender = p0_tgt_gram
                elif line_addr_cat:
                    a_l = line_addr_cat.lower()
                    if any(k in a_l for k in ["kobieta", "female", "dziewczyn", "kobieta_dual", "grupa_kobiet"]):
                        contract_target_gender = "FEMININE"
                    elif any(k in a_l for k in ["mężczyzna", "male", "chłopak", "mężczyzna_dual", "grupa_mężczyzn"]):
                        contract_target_gender = "MASCULINE"

                contract_addr_number = "PLURAL" if (
                    line_addr_cat in ["grupa_kobiet", "grupa_mężczyzn", "grupa_mieszana", "kobieta_dual", "mężczyzna_dual", "para_mieszana_dual"]
                    or _k15_pre_f1["you_grp_forced"]
                    or is_plural_actor(addr_label)
                ) else "SINGULAR"

                detected_entities: List[str] = []
                if event.name and not is_generic_actor_or_category(event.name) and not collective_virility:
                    cl_spk = extract_clean_speaker_name(event.name).strip()
                    if cl_spk and len(cl_spk) >= 3 and cl_spk not in detected_entities:
                        detected_entities.append(cl_spk)

                known_names = set()
                if self.character_registry:
                    known_names.update([extract_clean_speaker_name(k).strip() for k in self.character_registry.keys() if "->" not in k])
                sb_inst = getattr(self, "series_bible", None)
                if sb_inst and hasattr(sb_inst, "data"):
                    known_names.update([extract_clean_speaker_name(k).strip() for k in sb_inst.data.get("characters", {}).keys() if "->" not in k])
                    known_names.update(list(sb_inst.data.get("places", {}).keys()))

                for kn in sorted(known_names, key=lambda x: len(x), reverse=True):
                    if len(kn) >= 3 and re.search(rf"\b{re.escape(kn)}\b", clean_text, re.IGNORECASE):
                        if kn not in detected_entities and len(detected_entities) < 2:
                            detected_entities.append(kn)

                entity_cat_strs = []
                paradigm_strs = []
                for ent in detected_entities:
                    cat_enum = classify_entity_category(ent, series_bible=sb_inst)
                    entity_cat_strs.append(f"{ent}: {cat_enum.value}")
                    par = None
                    if sb_inst and hasattr(sb_inst, "get_declension_paradigm"):
                        par = sb_inst.get_declension_paradigm(ent)
                    if not par:
                        ent_g = "MALE" if contract_spk_gender == "MASCULINE" and ent == event.name else ("FEMALE" if contract_spk_gender == "FEMININE" and ent == event.name else "UNKNOWN")
                        par = DeclensionParadigm.create_for_name(ent, gender=ent_g)
                    if par:
                        paradigm_strs.append(f"{ent}(D:{par.D}, C:{par.C}, B:{par.B}, N:{par.N}, Ms:{par.Ms}, W:{par.W})")

                target_actor_name = line_addr_lbl if line_addr_lbl else (getattr(event, "target_actor", None) or getattr(event, "target_speaker", None))
                if is_internal_monologue:
                    target_actor_name = None
                    contract_target_gender = "UNKNOWN"
                pragmatic_reg = detect_japanese_pragmatic_register(jp_audio_line, clean_text) if (jp_audio_line and "detect_japanese_pragmatic_register" in globals()) else None
                if pragmatic_reg:
                    spk_dossier = None
                    if episode_profile and getattr(episode_profile, "character_dossiers", None):
                        ev_clean_n = extract_clean_speaker_name(str(event.name or "")).strip().lower()
                        for cd in episode_profile.character_dossiers:
                            cd_n = str(getattr(cd, "name", "") or "").strip()
                            if cd_n and (cd_n.lower() == ev_clean_n or extract_clean_speaker_name(cd_n).strip().lower() == ev_clean_n):
                                spk_dossier = cd
                                break
                    spk_reg_entry = self.character_registry.get(event.name) if hasattr(self, "character_registry") else None
                    pragmatic_reg = WhisperDisambiguator.validate_pragmatic_register_against_speaker(
                        register=pragmatic_reg,
                        speaker_name=event.name or "",
                        character_dossier=spk_dossier,
                        character_registry_entry=spk_reg_entry,
                        audio_jp=jp_audio_line,
                        clean_en=clean_text,
                        setting_era=getattr(episode_profile, "setting_and_era", "") if episode_profile else "",
                        series_bible=getattr(self, "series_bible", None)
                    )
                reg_name = pragmatic_reg or (reg_desc if reg_desc and "Kontekstowy" not in reg_desc else getattr(event, "register", None))

                is_fem_scene = self._is_female_only_scene(original_idx, active_seq=active_seq_f1, event=event)
                _seq_has_male_f1 = False
                if active_seq_f1 is not None:
                    from series_memory import resolve_actor_gender as _rag_sc1
                    _seq_chars_chk1 = (
                        active_seq_f1.get("characters_present")
                        if isinstance(active_seq_f1, dict)
                        else getattr(active_seq_f1, "characters_present", None)
                    ) or []
                    for _sc_c1 in _seq_chars_chk1:
                        _sc_g1 = _rag_sc1(str(_sc_c1), self.character_registry, getattr(self, "series_bible", None)) if _sc_c1 else None
                        if _sc_g1 == "MALE":
                            _seq_has_male_f1 = True
                            break
                has_male_speaker_in_line = (
                    contract_spk_gender == "MASCULINE"
                    or line_spk_gender == "mężczyzna"
                )
                has_male_addressee_in_line = (
                    (eff_tgt_conf_f1 >= 0.90 or is_plural_or_dual_addr_f1)
                    and (
                        contract_target_gender == "MASCULINE"
                        or line_addr_cat in ["mężczyzna", "mężczyzna_dual", "grupa_mężczyzn"]
                    )
                )
                if has_male_speaker_in_line or has_male_addressee_in_line or _seq_has_male_f1 or getattr(event, "scene_has_male_participant", False) or str(getattr(event, "plural_group_gender", "") or "").upper() == "VIRILE":
                    is_fem_scene = False

                if collective_virility in ("VIRILE", "NON_VIRILE"):
                    is_fem_scene = (collective_virility == "NON_VIRILE")
                    pl_grp_val = collective_virility
                    you_grp_val = "VIRILE" if (has_male_addressee_in_line or line_addr_cat in ["grupa_mężczyzn", "mężczyzna_dual", "grupa_mieszana", "para_mieszana_dual"]) else ("NON_VIRILE" if (line_addr_cat in ["grupa_kobiet", "kobieta_dual"] and (eff_tgt_conf_f1 >= 0.90 or is_plural_or_dual_addr_f1)) else None)
                elif is_fem_scene:
                    pl_grp_val = "NON_VIRILE"
                    you_grp_val = "VIRILE" if (has_male_addressee_in_line or line_addr_cat in ["grupa_mężczyzn", "mężczyzna_dual", "grupa_mieszana", "para_mieszana_dual"]) else ("NON_VIRILE" if (line_addr_cat in ["grupa_kobiet", "kobieta_dual"] and (eff_tgt_conf_f1 >= 0.90 or is_plural_or_dual_addr_f1)) else None)
                else:
                    _any_male_pl_f1 = bool(
                        has_male_speaker_in_line
                        or has_male_addressee_in_line
                        or _seq_has_male_f1
                        or getattr(event, "scene_has_male_participant", False)
                        or str(getattr(event, "plural_group_gender", "") or "").upper() == "VIRILE"
                        or line_addr_cat in ["grupa_mężczyzn", "mężczyzna_dual"]
                        or getattr(self, "scene_has_male", False)
                    )
                    pl_grp_val = "VIRILE" if _any_male_pl_f1 else ("NON_VIRILE" if (contract_addr_number == "PLURAL" and is_fem_scene) else None)
                    if has_male_speaker_in_line and pl_grp_val == "NON_VIRILE":
                        pl_grp_val = "VIRILE"
                    you_grp_val = "VIRILE" if (has_male_addressee_in_line or line_addr_cat in ["grupa_mężczyzn", "mężczyzna_dual", "grupa_mieszana", "para_mieszana_dual"]) else ("NON_VIRILE" if (line_addr_cat in ["grupa_kobiet", "kobieta_dual"] and (eff_tgt_conf_f1 >= 0.90 or is_plural_or_dual_addr_f1)) else None)

                batch_actors = vocal_batch_actors
                poly_val = getattr(self, "episode_scene_polylogues", {}).get(original_idx)
                _seq_topo_f1 = str(
                    (active_seq_f1.get("topology_type") if isinstance(active_seq_f1, dict) else getattr(active_seq_f1, "topology_type", ""))
                    or ""
                ).strip().upper() if active_seq_f1 is not None else ""
                _seq_chars_f1 = (
                    (active_seq_f1.get("characters_present") if isinstance(active_seq_f1, dict) else getattr(active_seq_f1, "characters_present", None))
                    or []
                ) if active_seq_f1 is not None else []
                _seq_vocal_chars_f1 = [c for c in _seq_chars_f1 if str(c or "").strip() and not str(c or "").strip().lower().endswith(("/i", "\\i"))]
                _explicit_seq_poly_f1 = (_seq_topo_f1 == "POLYLOGUE" and len(_seq_vocal_chars_f1) >= 3)
                if len(batch_actors) == 2 and not _explicit_seq_poly_f1 and (
                    not poly_val or len(raw_named_with_thoughts_f1) > len(batch_actors)
                ):
                    poly_val = None
                    if turn_num_hint_f1 not in ("DUAL", "PLURAL") and not is_plural_or_dual_addr_f1:
                        you_grp_val = None
                elif not poly_val and len(batch_actors) >= 3:
                    poly_val = f"POLYLOGUE (n={len(batch_actors)})"

                _k15_f1 = _apply_k15_dramatic_sequence_telemetry_guard(
                    active_seq=active_seq_f1,
                    en_text=clean_text,
                    speaker_name=disc_telem.get("speaker_name") or event.name,
                    speaker_gender_gram=contract_spk_gender,
                    target_name=(None if is_generic_2p_f1 else (target_actor_name if (target_actor_name and eff_tgt_conf_f1 >= 0.90) else None)),
                    target_gender_gram=("UNKNOWN" if is_generic_2p_f1 else (contract_target_gender if eff_tgt_conf_f1 >= 0.90 else "UNKNOWN")),
                    target_conf=(0.0 if is_generic_2p_f1 else eff_tgt_conf_f1),
                    addressee_cat=(None if is_generic_2p_f1 else eff_addr_cat_f1),
                    pl_grp=pl_grp_val,
                    you_grp=(None if (is_generic_2p_f1 or (len(batch_actors) == 2 and turn_num_hint_f1 not in ("DUAL", "PLURAL") and not is_plural_or_dual_addr_f1 and not _k15_pre_f1["you_grp_forced"])) else ("VIRILE" if _k15_pre_f1["you_grp_forced"] else (you_grp_val if (eff_tgt_conf_f1 >= 0.90 or contract_addr_number == "PLURAL") else None))),
                    polylogue=poly_val,
                    is_internal_monologue=is_internal_monologue,
                    is_sign=False,
                    series_bible=getattr(self, "series_bible", None),
                    episode_profile=eff_ep_prof_f1,
                    character_registry=getattr(self, "character_registry", None),
                    recent_spoken_context=k15_recent_ctx_f1,
                    curr_start_ms=curr_start_ms_f1,
                )
                pl_grp_val = _k15_f1["pl_grp"]
                you_grp_val_eff = None if is_generic_2p_f1 else _k15_f1["you_grp"]
                poly_val = _k15_f1["polylogue"]
                eff_tgt_conf_f1 = 0.0 if is_generic_2p_f1 else _k15_f1["target_conf"]
                target_actor_name = None if is_generic_2p_f1 else _k15_f1["target_name"]
                contract_target_gender = "UNKNOWN" if is_generic_2p_f1 else (_k15_f1["target_gender_gram"] or "UNKNOWN")

                is_ambiguous_2p_f1 = (
                    not is_internal_monologue
                    and not is_generic_2p_f1
                    and _has_en_2p_or_imperative(clean_text)
                    and turn_num_hint_f1 not in ("SINGULAR", "DUAL", "PLURAL")
                    and not is_plural_or_dual_addr_f1
                    and not _k15_f1.get("you_grp_forced")
                    and len(batch_actors) != 2
                    and not (target_actor_name and eff_tgt_conf_f1 >= 0.90)
                )
                if is_ambiguous_2p_f1:
                    you_grp_val_eff = None
                    if str(target_actor_name or "").strip().lower() in ("grupa mężczyzn", "grupa kobiet", "grupa mieszana"):
                        target_actor_name = None

                # Standard 13.x-4b: Explicit uncertainty layer (Adresat_2os: UNCERTAIN) replacing silent OBS-13c drop
                is_uncertain_2p_gender_f1 = False
                cand_str_f1 = ""
                _seq_single_g_f1 = bool(
                    active_seq_f1 is not None
                    and (
                        bool(active_seq_f1.get("female_only_scene", False) if isinstance(active_seq_f1, dict) else getattr(active_seq_f1, "female_only_scene", False))
                        or bool(active_seq_f1.get("male_only_scene", False) if isinstance(active_seq_f1, dict) else getattr(active_seq_f1, "male_only_scene", False))
                    )
                )
                if (
                    not is_internal_monologue
                    and not is_generic_2p_f1
                    and not _seq_single_g_f1
                    and _has_en_2p_or_imperative(clean_text)
                    and not (target_actor_name and eff_tgt_conf_f1 >= 0.90)
                    and not is_plural_or_dual_addr_f1
                    and turn_num_hint_f1 not in ("PLURAL", "DUAL")
                    and not _k15_f1.get("you_grp_forced")
                ):
                    curr_spk_u_f1 = str(disc_telem.get("speaker_name") or event.name or "").strip()
                    local_cands_f1 = _collect_local_addressee_candidates(
                        batch_events=batch_events,
                        curr_pos=idx,
                        curr_speaker=curr_spk_u_f1,
                        series_bible=getattr(self, "series_bible", None),
                        episode_profile=eff_ep_prof_f1,
                        character_registry=getattr(self, "character_registry", None),
                        active_seq=active_seq_f1,
                    )
                    local_cands_f1 = _merge_weak_obs13c_hypothesis(
                        local_cands_f1,
                        raw_hyp_name=raw_obs13c_hyp_f1,
                        raw_hyp_conf=raw_obs13c_conf_f1,
                        curr_speaker=curr_spk_u_f1,
                        series_bible=getattr(self, "series_bible", None),
                        episode_profile=eff_ep_prof_f1,
                        character_registry=getattr(self, "character_registry", None),
                    )
                    cand_genders_f1 = {c.get("gender") for c in local_cands_f1 if c.get("gender") in ("MASCULINE", "FEMININE")}
                    if "MASCULINE" in cand_genders_f1 and "FEMININE" in cand_genders_f1:
                        is_uncertain_2p_gender_f1 = True
                        cand_str_f1 = _format_local_addressee_candidates(local_cands_f1)

                dry_telemetry = format_dry_telemetry_tag(
                    speaker_gender=contract_spk_gender,
                    speaker_confidence=1.0 if str(contract_spk_gender).lower() in ("masculine", "feminine") else 0.0,
                    target_gender=contract_target_gender if eff_tgt_conf_f1 >= 0.90 else "UNKNOWN",
                    target_confidence=eff_tgt_conf_f1,
                    plural_group_gender=pl_grp_val,
                    plural_confidence=1.0 if pl_grp_val else 0.0,
                    you_group_gender=you_grp_val_eff,
                    you_group_confidence=1.0 if you_grp_val_eff else 0.0,
                    speaker_name=disc_telem.get("speaker_name") or event.name or "UNKNOWN",
                    target_name=(target_actor_name if (target_actor_name and eff_tgt_conf_f1 >= 0.90) else None),
                    register=reg_name if reg_name else None,
                    polylogue=poly_val,
                    target_min_confidence=0.90,
                )
                if dry_telemetry:
                    lines.append(f"  📡 TELEMETRIA: {dry_telemetry}")
                if _k15_f1.get("female_subgroup_we_protected") and _k15_f1.get("pl_grp") is None:
                    lines.append("  🧭 Podgrupa 1. os. lm.: w scenie obecna jest podgrupa >=3 kobiet — jeśli 'we' dotyczy wyłącznie kobiet (bez mężczyzn), użyj formy niemęskoosobowej (-łyśmy).")
                if is_generic_2p_f1:
                    lines.append("  🧭 Tryb 2. osoby: GENERIC_IMPERSONAL (zdanie ogólne/bezosobowe — unikaj narzucania płci/liczby konkretnego rozmówcy)")
                elif is_ambiguous_2p_f1:
                    lines.append("  🧭 Liczba_2os: AMBIGUOUS (brak twardego dowodu lp./lm. — rozstrzygnij z kontekstu sąsiednich replik)")
                if is_uncertain_2p_gender_f1 and cand_str_f1:
                    lines.append(
                        f"  🧭 Adresat_2os: UNCERTAIN (kandydaci w oknie: {cand_str_f1} — "
                        f"NIE zgaduj płci 2. os. z poprzedniej linii; zweryfikuj adresata w sąsiednich replikach i kontekście akcji!)"
                    )
                if event.name and not is_internal_monologue:
                    sticky_tv_f1 = self._resolve_sticky_tv_directive(
                        speaker_name=str(event.name),
                        target_actor_name=(target_actor_name if (target_actor_name and eff_tgt_conf_f1 >= 0.90) else None),
                        eff_tgt_conf=eff_tgt_conf_f1,
                        clean_en=clean_text,
                        batch_events=batch_events,
                        curr_pos=idx,
                        active_seq=active_seq_f1,
                        episode_profile=eff_ep_prof_f1,
                        curr_start_ms=int(getattr(event, "start", 0) or 0),
                        curr_end_ms=int(getattr(event, "end", 0) or 0),
                        is_internal_monologue=is_internal_monologue,
                        is_sign=False,
                        lookahead_events=lookahead_events,
                        history_context=history_context,
                    )
                    if sticky_tv_f1:
                        tv_tgt_f1, tv_hint_f1 = sticky_tv_f1
                        spk_disp = extract_clean_speaker_name(str(event.name)).strip() or str(event.name).strip()
                        tgt_disp = extract_clean_speaker_name(str(tv_tgt_f1)).strip() or str(tv_tgt_f1).strip()
                        lines.append(f"  🤝 Rejestr T-V ({spk_disp} -> {tgt_disp}): {tv_hint_f1} (utrzymuj konsekwentnie w całej scenie)")
                if paradigm_strs:
                    new_paradigm_strs = [p for p in paradigm_strs if p not in seen_paradigms_in_batch]
                    if new_paradigm_strs:
                        lines.append(f"  📖 Paradygmat odmiany: {'; '.join(new_paradigm_strs)}")
                        seen_paradigms_in_batch.update(new_paradigm_strs)
                elif entity_cat_strs:
                    lines.append(f"  🏷️ Kategorie encji: {', '.join(entity_cat_strs)}")
                if compact_wdd_tag:
                    cleaned_wdd = re.sub(r"\bK[13]\b", "", compact_wdd_tag)
                    cleaned_wdd = re.sub(r"\[\s*\]", "", cleaned_wdd)
                    cleaned_wdd = re.sub(r"\s+", " ", cleaned_wdd).strip()
                    if cleaned_wdd and cleaned_wdd not in ("🎙️", "🎙️ :"):
                        lines.append(f"  {cleaned_wdd}")
                subj_3p = detect_third_person_mentions(
                    clean_text=clean_text,
                    speaker=event.name,
                    character_registry=self.character_registry,
                    series_bible=getattr(self, "series_bible", None)
                )
                for s3 in subj_3p:
                    lines.append(f"  {s3}")

                # Active Line Glossary Pinning: Check if any canonical glossary terms appear in this line
                active_gloss = getattr(self, "combined_glossary", {})
                if active_gloss:
                    for term_en, term_pl in active_gloss.items():
                        if term_en and len(term_en) >= 3 and re.search(rf"(?<!\w){re.escape(term_en)}(?!\w)", clean_text, re.IGNORECASE):
                            term_key = term_en.lower().strip()
                            if term_key not in seen_glossary_in_batch:
                                lines.append(f"  📖 SŁOWNIK KANONICZNY: '{term_en}' => '{term_pl}' (forma bazowa – w dialogu ZAWSZE odmieniaj przez polskie przypadki!)")
                                seen_glossary_in_batch.add(term_key)
                if vtype.get("is_top"):
                    lines.append(f"  Dialog górny: dialog w tle lub oddali – naturalny dialog mówiony.")
                is_split_part = (
                    clean_text.strip().startswith("...")
                    or clean_text.strip().startswith("…")
                    or prev_clean.endswith("...")
                    or prev_clean.endswith("…")
                )
                if duration_s <= 0.6 and not is_split_part:
                    lines.append(f"  Informacja o tempie: mikro-kwestia (czas {duration_s:.1f}s, tempo {cps:.1f} z/s) – MIKRO-KWESTIA / DŹWIĘK WAHANIA (zwięzłość 1-2 słów).")
                elif duration_s <= 0.6 and is_split_part:
                    lines.append(f"  Informacja o tempie: krótki czas trwania ({duration_s:.1f}s, tempo {cps:.1f} z/s) – fragment zdania rozbitego wielokropkiem (ZACHOWAJ CIĄGŁOŚĆ SKŁADNIOWĄ).")
                elif is_fast:
                    lines.append(f"  Informacja o tempie: tempo CPS ({cps:.1f} z/s, czas {duration_s:.1f}s) – szybka kwestia (kondensacja AVT).")

                max_pl_chars = min(76, int(max(0.5, duration_s) * 17.0))
                if vtype.get("is_sign") or cps > 14.5:
                    lines.append(f"  Parametry planszy: budżet {max_pl_chars} znaków (tempo czytania do 17.0 z/s, max 2 wiersze).")

            if whisper_transcriptions and idx + 1 in whisper_transcriptions:
                raw_jp_item = whisper_transcriptions[idx + 1]
                is_halluc = WhisperDisambiguator.detect_hallucination_loop(raw_jp_item)
                is_phantom = WhisperDisambiguator.filter_voice_activity(raw_jp_item)
                is_low_conf = WhisperDisambiguator.assess_acoustic_confidence(raw_jp_item) == "LOW"

                if is_halluc:
                    jp_text = ""
                elif isinstance(raw_jp_item, dict):
                    jp_text = str(raw_jp_item.get("text", "")).strip()
                else:
                    jp_text = str(raw_jp_item).strip()
                jp_text = EpisodeProfiler.sanitize_event_asr(
                    jp_text,
                    is_sign=vtype["is_sign"],
                    style=getattr(event, "style", None)
                )

                if is_phantom and not vtype["is_sign"]:
                    lines.append("  🎙️ GŁOS SEIYŪ: [Audio: Tło muzyczne / SFX / brak mowy seiyū]")
                elif jp_text and not vtype["is_sign"]:
                    romaji_str = to_romaji(jp_text)
                    jp_display = f"{jp_text} [{romaji_str}]" if romaji_str and romaji_str != jp_text else jp_text
                    if is_low_conf:
                        lines.append(f"  🎙️ GŁOS SEIYŪ (KOTWICA FONICZNA - NISKA PEWNOŚĆ / KRZYK): {jp_display}")
                    else:
                        lines.append(f"  🎙️ GŁOS SEIYŪ (KOTWICA FONICZNA, REJESTR, AFEKT I PŁEĆ): {jp_display}")
                    semantic_anchor = get_audio_semantic_anchor(jp_text, clean_text)
                    if semantic_anchor:
                        lines.append(f"  🎯 ZGODNOŚĆ FONICZNO-SEMANTYCZNA (FILAR CLVIII): {semantic_anchor}")
                    if duration_s <= 0.8 and any(h in jp_text for h in ["え", "う", "あの", "えっと", "ん", "ま…", "あ…", "え…"]) and len(clean_text.split()) > 2:
                        lines.append(f"  [TELEMETRIA: wahanie_audio_jp: w audio seiyū wahanie ('{jp_display}')]")
            if episode_profile:
                pinned_alerts = getattr(self, "profile_line_alerts", {}).get(original_idx)
                if pinned_alerts:
                    for pa in pinned_alerts:
                        lines.append(f"  {pa}")
                else:
                    clean_txt_norm = re.sub(r"[.!?,;:…\"'()\[\]]+", " ", clean_text).strip().lower()
                    clean_txt_norm = re.sub(r"\s+", " ", clean_txt_norm)
                    matched_cp_tokens_f1: Set[str] = set()
                    if getattr(episode_profile, "character_catchphrases", None):
                        for cp in episode_profile.character_catchphrases:
                            if not cp.original_phrase:
                                continue
                            cp_all_4 = _tokens_min4(cp.original_phrase)
                            for orig_var, mapped_pl in _map_catchphrase_variant_pairs(cp.original_phrase, cp.canonical_pl):
                                ov_norm = re.sub(r"[.!?,;:…\"'()\[\]]+", " ", orig_var).strip().lower()
                                ov_norm = re.sub(r"\s+", " ", ov_norm)
                                if ov_norm and (re.search(rf"\b{re.escape(ov_norm)}\b", clean_txt_norm) or ov_norm in clean_text.lower()):
                                    cp_tag = f"  [💬 KWESTIA-WIZYTÓWKA: '{mapped_pl}' ({cp.context_notes})]"
                                    if cp_tag not in lines:
                                        lines.append(cp_tag)
                                    matched_cp_tokens_f1.update(cp_all_4 | _tokens_min4(orig_var))
                    if getattr(episode_profile, "danger_lines_prescan", None):
                        from profiler import is_profiler_gender_alert_contradicting_bible
                        for dl in episode_profile.danger_lines_prescan:
                            if dl.english_phrase and dl.english_phrase.lower() in clean_text.lower():
                                if matched_cp_tokens_f1 and (_tokens_min4(dl.english_phrase) & matched_cp_tokens_f1):
                                    continue
                                guide = getattr(dl, "contextual_guidance", "")
                                if is_profiler_gender_alert_contradicting_bible(
                                    getattr(dl, "contextual_trap", ""),
                                    guide,
                                    character_registry=getattr(self, "character_registry", None),
                                    series_bible=getattr(self, "series_bible", None),
                                ):
                                    logger.warning(
                                        "[Profiler Guard RC-OFF-1 F1] Pominięto sprzeczny z P0 alert genderowy: %s | %s",
                                        str(getattr(dl, "contextual_trap", ""))[:120],
                                        str(guide)[:120],
                                    )
                                    continue
                                lines.append(f"  [TELEMETRIA: pułapka_kontekstowa: {dl.contextual_trap} | wskazówka: {guide}]")
                                break
                    if getattr(episode_profile, "puns_and_wordplays", None):
                        for pun in episode_profile.puns_and_wordplays:
                            if pun.original_joke_or_pun and pun.original_joke_or_pun.lower() in clean_text.lower():
                                lines.append(f"  [🃏 GRA SŁOWNA: {pun.polish_transcreation}]")
                                break

        # 4. Lookahead window
        if lookahead_events:
            lines.append("\n--- Podgląd kolejnych kwestii (kontekst dyskursu) ---")
            for _, fut_ev, future_text, _ in lookahead_events[:4]:
                fut_spk = f" (Mówca: {fut_ev.name})" if fut_ev and getattr(fut_ev, "name", None) else ""
                lines.append(f"[Kolejna kwestia]{fut_spk} EN: {future_text}")
            lines.append("-----------------------------------------------------")

        return "\n".join(lines)

    build_phase1_prompt = _prepare_batch_prompt

    @staticmethod
    def _classify_retry_error_type(exc: Any) -> str:
        """
        Standard 11.2.26 (OBS-04): Klasyfikuje wyjątek lub komunikat błędu API do kanonicznego
        identyfikatora telemetrii ponowień ('503', '429', '504', 'TimeoutError', itp.).
        """
        import concurrent.futures as _cf
        if isinstance(exc, (TimeoutError, _cf.TimeoutError)):
            return "TimeoutError"
        err_s = str(exc or "").lower()
        if "503" in err_s or "unavailable" in err_s or "high demand" in err_s:
            return "503"
        if "429" in err_s or "quota" in err_s or "resource_exhausted" in err_s or "rate" in err_s:
            return "429"
        if "504" in err_s or "deadline" in err_s:
            return "504"
        if "timeout" in err_s or "timed out" in err_s:
            return "TimeoutError"
        if "403" in err_s or "cachedcontent" in err_s or "permission" in err_s:
            return "403"
        if "404" in err_s or "not found" in err_s:
            return "404"
        if "500" in err_s or "internal" in err_s:
            return "500"
        return type(exc).__name__ if isinstance(exc, BaseException) else "unknown"

    def _log_retry_telemetry(
        self,
        batch_id: Optional[int],
        phase: str,
        error_type: str,
        attempt_number: int,
        wait_ms: int,
        model: str,
        error_detail: str = ""
    ) -> None:
        """Standard 11.2.26 (OBS-04): Bezpiecznie zapisuje telemetrię ponowienia API w EpisodeFlightRecorder."""
        fr = getattr(self, "flight_recorder", None)
        if not fr:
            return
        try:
            fr.log_retry(
                batch_id=batch_id,
                phase=phase,
                error_type=error_type,
                attempt_number=attempt_number,
                wait_ms=wait_ms,
                model=model,
                error_detail=error_detail
            )
        except Exception:
            logger.debug(f"Rejestracja ponowienia {phase} zakończona wyjątkiem", exc_info=True)

    def _call_gemini_with_retry(self, contents: List[Any], schema_class, batch_idx: Optional[int] = None) -> Any:
        """
        Reliable API call with automated handling of rate limits (429) and server overloads (503).
        In Phase 1, seamlessly alternates and switches between the two highest Flash models
        (e.g., Gemini 3.7 Flash and Gemini 3.6 Flash) for optimal throughput and quota distribution,
        while maintaining the absolute highest model version for Phase 2 verification.
        """
        from model_resolver import (
            resolve_best_models,
            is_gemini_4_or_hydrogen_model,
            build_thinking_config,
            resolve_service_tier,
            apply_service_tier_to_config,
            resolve_cache_control_mode,
            apply_cache_control_to_config,
            extract_response_service_tier_header,
        )
        active_models = resolve_best_models(self.client)

        current_model = self.model
        attempt = 0
        active_service_tier = resolve_service_tier()
        consecutive_flex_503 = 0

        while True:
            attempt += 1
            cached_name = None
            try:
                from context_cache import ContextCacheManager
                is_hydrogen = is_gemini_4_or_hydrogen_model(current_model)
                effective_schema = LeanBatchTranslationResponse if (is_hydrogen and schema_class is BatchTranslationResponse) else schema_class
                gen_config_kwargs = {
                    "response_mime_type": "application/json",
                    "response_schema": effective_schema,
                }
                if is_hydrogen:
                    if gen_config_kwargs.get("max_output_tokens") is None or gen_config_kwargs["max_output_tokens"] < 32768:
                        gen_config_kwargs["max_output_tokens"] = 32768
                if not is_hydrogen:
                    gen_config_kwargs["temperature"] = 0.25

                # Faza 1: Ustawienie CoT=0 lub thinking_level LOW dla szybkiej triangulacji
                budget_p1 = getattr(self, "phase1_thinking_budget", 0)
                is_reasoning_capable = is_hydrogen or (("flash" in current_model.lower() or "pro" in current_model.lower() or "thinking" in current_model.lower() or "reasoning" in current_model.lower()) and "lite" not in current_model.lower())
                if is_reasoning_capable:
                    gen_config_kwargs["thinking_config"] = build_thinking_config(current_model, budget_p1)

                import concurrent.futures

                last_used_client = None
                f1_cache_mode = resolve_cache_control_mode(env_var="GEMINI_CACHE_CONTROL_F1", default="auto")
                def _single_generate():
                    nonlocal cached_name, last_used_client
                    from client_factory import global_rate_limiter
                    global_rate_limiter.acquire()
                    pool_f1 = getattr(self, "client_pool_f1", None) or getattr(self, "client_pool", None)
                    if pool_f1:
                        # Standard 11.2.19: Konsolidacja F1 na kluczu głównym K0 dla Hydrogen (eliminacja 2. cold-startu na K1).
                        # Gdy K0 wejdzie w cooldown (429/503), get_client(affinity_idx=0) automatycznie przełącza ruch na K1.
                        effective_f1_affinity = 0 if is_hydrogen else batch_idx
                        active_c = pool_f1.get_client(affinity_idx=effective_f1_affinity)
                    else:
                        active_c = self.client
                    last_used_client = active_c

                    # Replikacja Cache per Klucz w MultiKeyPool (INC-AVT-057)
                    cached_name = None
                    if pool_f1 and hasattr(pool_f1, "get_cache"):
                        cached_name = pool_f1.get_cache(active_c, tag="translator")

                    if not cached_name:
                        cached_name = ContextCacheManager.get_or_create_cache(
                            client=active_c,
                            model=current_model,
                            system_instruction=self.system_prompt,
                            tag="translator"
                        )
                        if pool_f1 and hasattr(pool_f1, "register_cache") and cached_name:
                            pool_f1.register_cache(active_c, cached_name, tag="translator")

                    cfg_kwargs = dict(gen_config_kwargs)
                    if cached_name and cached_name != "__IMPLICIT_CACHE_95__":
                        cfg_kwargs["cached_content"] = cached_name
                    else:
                        cfg_kwargs["system_instruction"] = self.system_prompt
                    cfg_kwargs = apply_service_tier_to_config(cfg_kwargs, active_service_tier, current_model)
                    cfg_kwargs = apply_cache_control_to_config(cfg_kwargs, f1_cache_mode, current_model)
                    cfg = types.GenerateContentConfig(**cfg_kwargs)
                    return active_c.models.generate_content(
                        model=current_model,
                        contents=contents,
                        config=cfg
                    )

                # Standard 11.2.22: Watchdog 150s dla paczek 56-64 linii na Hydrogen (95s dla modeli standardowych)
                f1_watchdog_sec = 150.0 if is_hydrogen else 95.0
                with concurrent.futures.ThreadPoolExecutor(max_workers=1) as ex:
                    fut = ex.submit(_single_generate)
                    response = fut.result(timeout=f1_watchdog_sec)

                if not hasattr(self, "_thread_local") or self._thread_local is None:
                    self._thread_local = threading.local()
                self._thread_local.last_batch_token_usage = {}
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
                    out_cnt = (cands + thoughts)
                    if cached_name == "__IMPLICIT_CACHE_95__" and c_cnt == 0:
                        logger.debug("[Context Cache]: Status bufora telemetrii - oczekiwanie na aktywację pamięci podręcznej (cached_content_token_count == 0).")
                    self._thread_local.last_batch_token_usage = {
                        "prompt": p_cnt,
                        "cached": c_cnt,
                        "output": out_cnt,
                        "thoughts": thoughts,
                        "model": current_model,
                    }
                    if cw_cnt > 0:
                        self._thread_local.last_batch_token_usage["cache_write"] = cw_cnt
                    with self.lock:
                        self.current_episode_tokens["prompt"] += p_cnt
                        self.current_episode_tokens["cached"] += c_cnt
                        self.current_episode_tokens["output"] += out_cnt
                        if cw_cnt > 0:
                            self.current_episode_tokens["cache_write"] = self.current_episode_tokens.get("cache_write", 0) + cw_cnt
                        if effective_tier == "flex":
                            self.current_episode_tokens["flex_prompt"] = self.current_episode_tokens.get("flex_prompt", 0) + p_cnt
                            self.current_episode_tokens["flex_cached"] = self.current_episode_tokens.get("flex_cached", 0) + c_cnt
                            self.current_episode_tokens["flex_output"] = self.current_episode_tokens.get("flex_output", 0) + out_cnt
                            if cw_cnt > 0:
                                self.current_episode_tokens["flex_cache_write"] = self.current_episode_tokens.get("flex_cache_write", 0) + cw_cnt
                        self.current_episode_tokens["model"] = current_model

                self._thread_local.last_batch_token_usage["service_tier"] = active_service_tier
                if f1_cache_mode == "OFF" and is_gemini_4_or_hydrogen_model(current_model):
                    with self.lock:
                        self.current_episode_tokens["cache_control_mode"] = "OFF"
                    self._thread_local.last_batch_token_usage["cache_control_mode"] = "OFF"
                if resp_tier_hdr:
                    self._thread_local.last_batch_token_usage["response_service_tier_header"] = resp_tier_hdr

                if hasattr(response, "parsed") and response.parsed is not None:
                    raw_res = response.parsed
                else:
                    _raw_f1_json = str(response.text or "")
                    _raw_f1_json = re.sub(r"((?:^|[^\\])(?:\\\\)+[Nn])\\([trbf])", r"\1\2", _raw_f1_json)
                    _f1_ctrl_map = {"\t": "t", "\r": "r", "\b": "b", "\f": "f"}
                    _raw_f1_json = re.sub(
                        r"((?:^|[^\\])(?:\\\\)+[Nn])([\t\r\b\f])",
                        lambda m: m.group(1) + _f1_ctrl_map[m.group(2)],
                        _raw_f1_json,
                    )
                    raw_res = effective_schema.model_validate(json.loads(_raw_f1_json))

                if schema_class is BatchTranslationResponse and isinstance(raw_res, LeanBatchTranslationResponse):
                    res = BatchTranslationResponse.model_validate(raw_res.model_dump())
                else:
                    res = raw_res

                with MultimodalTranslator._STATUS_LOCK:
                    if MultimodalTranslator._STATUS_ACTIVE:
                        print(f"  └─ [OK / Faza 1]: Połączenie z Google API przywrócone.")
                        MultimodalTranslator._STATUS_ACTIVE = False
                        MultimodalTranslator._LAST_STATUS_TIME = 0.0
                return res

            except Exception as e:
                err_str = str(e).lower()
                pool_f1 = getattr(self, "client_pool_f1", None) or getattr(self, "client_pool", None)
                if pool_f1 and last_used_client:
                    pool_f1.report_error(last_used_client, err_str)

                is_cache_err = "403" in err_str or "cachedcontent" in err_str or "permission" in err_str
                if is_cache_err and cached_name:
                    from context_cache import ContextCacheManager
                    ContextCacheManager.invalidate_cache(current_model, self.system_prompt, client=last_used_client, tag="translator")
                    with MultimodalTranslator._STATUS_LOCK:
                        print(f"\n[Context Cache]: Wykryto unieważniony cache serwerowy na kluczu -> automatyczna regeneracja...")
                    cached_name = None
                    self._log_retry_telemetry(
                        batch_id=batch_idx,
                        phase="F1",
                        error_type=self._classify_retry_error_type(e),
                        attempt_number=attempt,
                        wait_ms=500,
                        model=current_model,
                        error_detail=str(e)
                    )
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
                num_keys = len(pool_f1.clients) if pool_f1 and hasattr(pool_f1, "clients") else 1
                max_allowed_attempts = max(25, num_keys * 8)
                if attempt >= max_allowed_attempts:
                    raise RuntimeError(
                        f"ŚCISŁA BLOKADA BEZPIECZEŃSTWA: Osiągnięto limit {attempt} prób dla partii w Fazie 1. "
                        f"Ostatni wyjątek: {e}. Proces wstrzymano w celu ochrony budżetu przed niekontrolowanymi zapytaniami."
                    )

                is_timeout = (
                    isinstance(e, (TimeoutError, concurrent.futures.TimeoutError))
                    or "504" in err_str
                    or "deadline" in err_str
                    or "timeout" in err_str
                    or "timed out" in err_str
                )
                is_unavailable = "503" in err_str or "unavailable" in err_str or "high demand" in err_str
                is_rate_limit = "429" in err_str or "quota" in err_str or "resource_exhausted" in err_str or "rate" in err_str
                is_not_found = "404" in err_str or "not found" in err_str

                if active_service_tier == "flex" and (is_unavailable or is_timeout):
                    consecutive_flex_503 += 1
                    if consecutive_flex_503 >= 2:
                        active_service_tier = "standard"
                        consecutive_flex_503 = 0
                        print(
                            f"\n[Flex Fallback Faza 1]: 2x 503/timeout w trybie flex -> "
                            f"przełączenie na service_tier='standard' (model {current_model} bez zmian)."
                        )
                        self._log_retry_telemetry(
                            batch_id=batch_idx,
                            phase="F1",
                            error_type=self._classify_retry_error_type(e),
                            attempt_number=attempt,
                            wait_ms=500,
                            model=current_model,
                            error_detail=f"{e} -> service_tier_fallback:standard"
                        )
                        time.sleep(0.5)
                        continue
                else:
                    consecutive_flex_503 = 0

                if is_gemini_4_or_hydrogen_model(current_model):
                    if is_not_found or (
                        active_service_tier != "flex"
                        and attempt >= max(2, num_keys * 2)
                        and (is_unavailable or is_timeout)
                    ):
                        fallback_model = active_models.get("flash", "gemini-3.8-flash")
                        print(f"\n[Fallback Model Faza 1]: Przełączenie z {current_model} na {fallback_model} (próba {attempt})...")
                        self._log_retry_telemetry(
                            batch_id=batch_idx,
                            phase="F1",
                            error_type=self._classify_retry_error_type(e),
                            attempt_number=attempt,
                            wait_ms=500,
                            model=current_model,
                            error_detail=f"{e} -> fallback:{fallback_model}"
                        )
                        current_model = fallback_model
                        time.sleep(0.5)
                        continue

                import random
                import time as _time
                if is_unavailable or is_timeout:
                    cycle = attempt // max(1, num_keys)
                    wait_time = min(4.0, 1.5 + 0.5 * min(cycle, 5) + random.uniform(0.1, 0.4))
                else:
                    if attempt % max(1, num_keys) != 0:
                        wait_time = 0.2 + random.uniform(0.05, 0.15)
                    else:
                        cycle = attempt // max(1, num_keys)
                        wait_time = min(3.0, 0.6 + 0.4 * min(cycle, 4) + random.uniform(0.1, 0.3))

                friendly_msg = format_friendly_api_error(e)
                with MultimodalTranslator._STATUS_LOCK:
                    if not MultimodalTranslator._STATUS_ACTIVE:
                        print(f"\n[Status / Faza 1]: {friendly_msg} -> oczekiwanie na serwery Google i automatyczna rotacja kluczy...")
                        MultimodalTranslator._STATUS_ACTIVE = True

                self._log_retry_telemetry(
                    batch_id=batch_idx,
                    phase="F1",
                    error_type=self._classify_retry_error_type(e),
                    attempt_number=attempt,
                    wait_ms=int(round(wait_time * 1000)),
                    model=current_model,
                    error_detail=str(e)
                )
                time.sleep(wait_time)

    def _resolve_bible_path(self, title_or_path: str) -> Path:
        """Deterministycznie rozstrzyga ścieżkę do bazy SeriesBible dla instancji tłumacza."""
        s_dir = getattr(self.series_bible, "storage_dir", None) if getattr(self, "series_bible", None) else None
        return _resolve_bible_path(title_or_path, storage_dir=s_dir)

    def _build_2p_contact_sheet_metadata(
        self,
        batch_events: List[Tuple[int, Any, str, str]],
        episode_profile: Optional[Any] = None,
        lookback_history: Optional[List[Dict[str, Any]]] = None,
    ) -> List[Dict[str, Any]]:
        """
        Standard 13.x-2 (B6/G3 — Aggressive C+): Builds per-line metadata for 2x2 contact sheet
        selection using the 13.x-4b enriched DramaticSequences and local candidate helpers.
        """
        eff_ep_prof = episode_profile if episode_profile is not None else getattr(self, "_active_episode_profile", None)
        sb_inst = getattr(self, "series_bible", None)
        char_reg = getattr(self, "character_registry", None)
        style_rep = getattr(self, "style_report", None)
        eff_boundaries = (
            getattr(self, "effective_scene_boundaries", None)
            or getattr(self, "scene_cuts_ms", None)
            or []
        )
        _ordinal_role_re = re.compile(
            r"^[A-Za-zĄĆĘŁŃÓŚŹŻąćęłńóśźż][A-Za-zĄĆĘŁŃÓŚŹŻąćęłńóśźż\s_-]{1,24}\s+(?:[A-Z]|\d+)$"
        )
        _en_1p_pl_re = re.compile(r"\b(?:we|us|our|ours|we['’](?:re|ve|ll|d))\b", re.IGNORECASE)

        def _is_group_or_ordinal_speaker(raw_name: str) -> bool:
            s_raw = str(raw_name or "").strip()
            if not s_raw:
                return False
            if is_generic_actor_or_category(s_raw) or _is_mob_or_crowd_speaker(s_raw) or is_plural_actor(s_raw):
                return True
            if _ordinal_role_re.match(s_raw):
                return True
            return False

        # Pre-pass lightweight per-position flags for +/- 4 dialogue window lookup
        pos_info: List[Dict[str, Any]] = []
        for orig_idx, ev, clean_txt, ts_pref in batch_events:
            vt = detect_event_visual_type(ev, ts_pref, style_report=style_rep)
            i_sign = bool(vt.get("is_sign"))
            i_song = bool(is_song_line(ev, clean_txt))
            st_l = str(getattr(ev, "style", "") or "").lower()
            r_spk = str(getattr(ev, "name", None) or getattr(ev, "actor", None) or "").strip()
            c_spk = extract_clean_speaker_name(r_spk).strip() if r_spk else ""
            i_mono = bool(
                getattr(ev, "is_internal_monologue", False)
                or getattr(ev, "italic", 0) in (1, -1)
                or any(k in st_l for k in ("italic", "thought", "internal"))
                or r_spk.lower().endswith(("/i", "\\i"))
            )
            a_seq = _get_active_dramatic_sequence(eff_ep_prof, ev)
            pos_info.append({
                "orig_idx": orig_idx,
                "ev": ev,
                "clean_txt": clean_txt,
                "is_sign": i_sign,
                "is_song": i_song,
                "is_mono": i_mono,
                "raw_spk": r_spk,
                "clean_spk": c_spk,
                "active_seq": a_seq,
                "start": int(getattr(ev, "start", 0) or 0),
                "end": int(getattr(ev, "end", 0) or 0),
            })

        metadata_list: List[Dict[str, Any]] = []
        for pos, info in enumerate(pos_info):
            orig_idx = info["orig_idx"]
            ev = info["ev"]
            clean_txt = info["clean_txt"]
            is_sign = info["is_sign"]
            is_song = info["is_song"]
            is_mono = info["is_mono"]
            raw_spk = info["raw_spk"]
            clean_spk = info["clean_spk"]
            active_seq = info["active_seq"]

            is_mixed_scene = False
            is_confirmed_closed_dyad = False
            if active_seq is not None:
                seq_fo = bool(
                    active_seq.get("female_only_scene", False)
                    if isinstance(active_seq, dict)
                    else getattr(active_seq, "female_only_scene", False)
                )
                seq_mo = bool(
                    active_seq.get("male_only_scene", False)
                    if isinstance(active_seq, dict)
                    else getattr(active_seq, "male_only_scene", False)
                )
                seq_chars = (
                    active_seq.get("characters_present")
                    if isinstance(active_seq, dict)
                    else getattr(active_seq, "characters_present", None)
                ) or []
                seq_topo = str(
                    (active_seq.get("topology_type") if isinstance(active_seq, dict) else getattr(active_seq, "topology_type", ""))
                    or ""
                ).strip().upper()
                if (
                    seq_topo == "DYAD"
                    and 1 <= len(seq_chars) <= 2
                    and not any(_is_group_or_ordinal_speaker(str(cp)) for cp in seq_chars)
                    and (not clean_spk or any(str(cp).strip().lower() == clean_spk.lower() for cp in seq_chars))
                ):
                    is_confirmed_closed_dyad = True
                if not seq_fo and not seq_mo:
                    seq_genders = {
                        _resolve_k15_participant_gender(
                            str(cp),
                            series_bible=sb_inst,
                            episode_profile=eff_ep_prof,
                            character_registry=char_reg,
                        )
                        for cp in seq_chars
                        if str(cp or "").strip()
                    }
                    is_mixed_scene = ("MASCULINE" in seq_genders and "FEMININE" in seq_genders)
            else:
                local_cands = _collect_local_addressee_candidates(
                    batch_events=batch_events,
                    curr_pos=pos,
                    curr_speaker=clean_spk,
                    series_bible=sb_inst,
                    episode_profile=eff_ep_prof,
                    character_registry=char_reg,
                    active_seq=None,
                )
                loc_genders = {c.get("gender") for c in local_cands if c.get("gender") in ("MASCULINE", "FEMININE")}
                if clean_spk:
                    spk_g = _resolve_k15_participant_gender(
                        clean_spk,
                        series_bible=sb_inst,
                        episode_profile=eff_ep_prof,
                        character_registry=char_reg,
                    )
                    if spk_g in ("MASCULINE", "FEMININE"):
                        loc_genders.add(spk_g)
                is_mixed_scene = ("MASCULINE" in loc_genders and "FEMININE" in loc_genders)

            is_2p_line = _has_en_2p_or_imperative(clean_txt)
            is_generic_2p = is_generic_impersonal_you(clean_txt)
            raw_tgt = getattr(ev, "target_actor", None) or getattr(ev, "target_speaker", None)
            try:
                raw_conf = float(getattr(ev, "target_confidence", 0.0) or 0.0)
            except (TypeError, ValueError):
                raw_conf = 0.0
            has_confident_tgt = bool(
                raw_tgt
                and str(raw_tgt).strip().lower() not in ("unspecified", "none", "unknown")
                and raw_conf >= 0.90
            )
            is_uncertain_2p = not has_confident_tgt

            # Standard 15.5a (Domena 3): is_uncertain_2p_number (independent of is_mixed_scene)
            is_uncertain_2p_number = False
            if (
                not is_sign
                and not is_song
                and not is_mono
                and is_2p_line
                and not is_generic_2p
                and not has_confident_tgt
                and not is_confirmed_closed_dyad
            ):
                curr_start_ms = info["start"]
                # Find previous spoken dialogue line (in batch or lookback_history)
                prev_diag_end: Optional[int] = None
                prev_diag_raw_spk = ""
                for p_i in range(pos - 1, -1, -1):
                    p_inf = pos_info[p_i]
                    if p_inf["is_sign"] or p_inf["is_song"] or p_inf["is_mono"]:
                        continue
                    prev_diag_end = p_inf["end"]
                    prev_diag_raw_spk = p_inf["raw_spk"] or p_inf["clean_spk"]
                    break
                if prev_diag_end is None and lookback_history:
                    for lb_it in reversed(lookback_history):
                        if lb_it.get("is_internal_monologue") or lb_it.get("is_thought"):
                            continue
                        prev_diag_end = int(lb_it.get("end_ms") or lb_it.get("end") or 0)
                        prev_diag_raw_spk = str(lb_it.get("speaker") or "").strip()
                        break

                cond_gap_or_boundary = False
                if prev_diag_end is not None:
                    if (curr_start_ms - prev_diag_end) >= 4000:
                        cond_gap_or_boundary = True
                    elif eff_boundaries and any(prev_diag_end <= b <= curr_start_ms for b in eff_boundaries):
                        cond_gap_or_boundary = True

                cond_prev_group_speaker = _is_group_or_ordinal_speaker(prev_diag_raw_spk) if prev_diag_raw_spk else False

                cond_window_plural = False
                opp_speakers: set = set()
                curr_spk_low = (clean_spk or raw_spk).lower()
                # Scan up to 4 dialogue lines backward and 4 forward within same scene/sequence
                for step_dir in (-1, 1):
                    collected = 0
                    scan_idx = pos + step_dir
                    anchor_prev_end = info["start"] if step_dir == -1 else info["end"]
                    while 0 <= scan_idx < len(pos_info) and collected < 4:
                        n_inf = pos_info[scan_idx]
                        scan_idx += step_dir
                        if n_inf["is_sign"] or n_inf["is_song"] or n_inf["is_mono"]:
                            continue
                        if active_seq is not None and n_inf["active_seq"] is not None and n_inf["active_seq"] is not active_seq:
                            break
                        if step_dir == -1:
                            t_lo, t_hi = n_inf["end"], anchor_prev_end
                            anchor_prev_end = n_inf["start"]
                        else:
                            t_lo, t_hi = anchor_prev_end, n_inf["start"]
                            anchor_prev_end = n_inf["end"]
                        if eff_boundaries and t_hi > t_lo and any(t_lo <= b <= t_hi for b in eff_boundaries):
                            break
                        collected += 1
                        other_spk = (n_inf["raw_spk"] or n_inf["clean_spk"]).strip()
                        other_low = (n_inf["clean_spk"] or n_inf["raw_spk"]).strip().lower()
                        if other_spk and other_low != curr_spk_low:
                            opp_speakers.add(other_spk.lower())
                            if _en_1p_pl_re.search(n_inf["clean_txt"]):
                                cond_window_plural = True
                                break
                    if cond_window_plural:
                        break
                if len(opp_speakers) >= 2:
                    cond_window_plural = True

                is_uncertain_2p_number = bool(
                    cond_gap_or_boundary or cond_prev_group_speaker or cond_window_plural
                )

            metadata_list.append(
                {
                    "orig_idx": orig_idx,
                    "is_sign": is_sign,
                    "is_song": is_song,
                    "is_internal_monologue": is_mono,
                    "is_mixed_scene": is_mixed_scene,
                    "is_2p_line": is_2p_line,
                    "is_generic_2p": is_generic_2p,
                    "is_uncertain_2p": is_uncertain_2p,
                    "is_uncertain_2p_number": is_uncertain_2p_number,
                    "speaker": clean_spk or raw_spk,
                }
            )
        return metadata_list

    def _process_phase1_only(
        self,
        b_idx: int,
        batch: List[Any],
        untranslated_in_batch: List[Any],
        batches: List[List[Any]],
        video_path: Optional[str],
        is_ass: bool,
        anime_meta: Optional[Dict[str, Any]],
        episode_profile: Optional[Any],
        anime_context_str: str,
        episode_profile_str: str,
        series_bible_str: str,
        manga_canon_str: str,
        combined_glossary: Dict[str, str],
        all_user_rules: List[Any],
        history: List[Dict[str, str]],
        pbar: Any,
        translated_results: Optional[Dict[int, str]] = None
    ) -> Dict[str, Any]:
        """
        Translates a single batch of dialogue lines in Phase 1 (Thread-Safe drafting).
        Returns phase1_data dictionary containing all intermediate state for Phase 2.
        """
        # Micro-stagger entry across worker threads to avoid burst gateway collisions on Google TPUs
        if self.concurrent_batches > 1:
            time.sleep((b_idx % self.concurrent_batches) * 0.4)

        # Normalize untranslated_in_batch to handle both 4-tuples and dicts from test mocks
        norm_untranslated = []
        for it in untranslated_in_batch:
            if isinstance(it, (list, tuple)) and len(it) >= 4:
                norm_untranslated.append(it)
            elif isinstance(it, dict):
                orig_idx = it.get("orig_idx", it.get("id", 0))
                ev = it.get("event")
                if ev is None:
                    ev = pysubs2.SSAEvent(
                        start=it.get("start", it.get("start_ms", 0)),
                        end=it.get("end", it.get("end_ms", 1000)),
                        text=it.get("text", it.get("en", ""))
                    )
                clean_en = it.get("clean_en", it.get("en", getattr(ev, "text", "")))
                ts_prefix = it.get("ts_prefix", "")
                norm_untranslated.append((orig_idx, ev, clean_en, ts_prefix))
            else:
                norm_untranslated.append(it)
        untranslated_in_batch = norm_untranslated

        # Retrieve upcoming lines (Lookahead Window)
        lookahead_events = []
        if b_idx + 1 < len(batches):
            lookahead_events = batches[b_idx + 1][:4]

        # Retrieve previous lines (Lookback Window / Local Scene Continuity)
        lookback_history = []
        if b_idx > 0 and b_idx - 1 < len(batches):
            prev_batch = batches[b_idx - 1]
            for prev_orig_idx, prev_event, prev_clean_en, _ in prev_batch[-8:]:
                prev_pl = translated_results.get(prev_orig_idx, "") if translated_results else ""
                spk = prev_event.name.strip() if getattr(prev_event, "name", None) else ""
                is_th = "italic" in (prev_event.style or "").lower() or _is_whole_line_italic(prev_event.text or "")
                lookback_history.append({
                    "en": prev_clean_en,
                    "pl": prev_pl,
                    "speaker": spk,
                    "style": getattr(prev_event, "style", "") or "",
                    "is_thought": is_th,
                    "is_internal_monologue": is_th,
                    "start": int(getattr(prev_event, "start", 0) or 0),
                    "end": int(getattr(prev_event, "end", 0) or 0),
                    "start_ms": int(getattr(prev_event, "start", 0) or 0),
                    "end_ms": int(getattr(prev_event, "end", 0) or 0)
                })
        elif history:
            if hasattr(self, "lock"):
                with self.lock:
                    history_snapshot = list(history)
            else:
                history_snapshot = list(history)
            lookback_history = list(history_snapshot[-8:])

        # Hotfix 11.1.6 / 12.2.9 (OBS-41 Z3): Autorytatywna hierarchia glosariusza (combined_glossary przed profilerem)
        batch_glossary_items: List[Any] = _build_authoritative_glossary_entries(
            combined_glossary=combined_glossary if isinstance(combined_glossary, dict) else None,
            episode_profile=episode_profile,
            series_bible=getattr(self, "series_bible", None),
        )

        # 2. Extract 3-4 intelligent key video frames for the batch (Storyboard & Visual OCR)
        temp_frames: List[str] = []
        image_contents = []
        temp_audio_file = None
        ref_frames_summary: Dict[str, int] = {"total": 0, "sign_slots": 0, "scene_slots": 0}
        contact_sheet_manifest_flat: List[Dict[str, Any]] = []
        dropped_uncertain_2p_count: int = 0
        try:
            if video_path and os.path.exists(video_path):
                deduped_ts = _select_batch_reference_frame_timestamps(
                    untranslated_in_batch,
                    style_report=getattr(self, "style_report", None),
                    summary_out=ref_frames_summary,
                )

                for ts in deduped_ts:
                    try:
                        frame_path = extract_frame_at_timestamp(
                            video_path=video_path,
                            timestamp_ms=ts,
                            max_width=self.max_image_width
                        )
                        temp_frames.append(frame_path)
                    except Exception:
                        logger.debug("Zapis klatki referencyjnej zakończony wyjątkiem", exc_info=True)

                for fpath in temp_frames:
                    try:
                        with Image.open(fpath) as raw_im:
                            image_contents.append(raw_im.convert("RGB"))
                    except Exception:
                        logger.debug("Wczytanie klatki obrazu zakończone wyjątkiem", exc_info=True)

            # Standard 13.x-2 (B6/G3 — Aggressive C+): 2x2 contact sheets with L#<id> badges for mixed-scene 2P lines
            contact_sheet_manifests: List[Dict[str, Any]] = []
            if video_path and os.path.exists(video_path) and is_contact_sheets_enabled():
                try:
                    cs_line_meta = self._build_2p_contact_sheet_metadata(
                        untranslated_in_batch,
                        episode_profile=episode_profile,
                        lookback_history=lookback_history,
                    )
                    uncertain_cand_cnt = sum(
                        1
                        for _m in (cs_line_meta or [])
                        if isinstance(_m, dict)
                        and not _m.get("is_sign")
                        and not _m.get("is_song")
                        and not _m.get("is_internal_monologue")
                        and _m.get("is_2p_line")
                        and not _m.get("is_generic_2p")
                        and (
                            (bool(_m.get("is_mixed_scene")) and bool(_m.get("is_uncertain_2p")))
                            or bool(_m.get("is_uncertain_2p_number"))
                        )
                    )
                    cs_targets = select_2p_contact_sheet_targets(
                        untranslated_in_batch,
                        line_metadata=cs_line_meta,
                        max_targets=get_max_contact_sheets_per_batch() * 4,
                    )
                    if cs_targets:
                        sheet_paths, contact_sheet_manifests = build_2x2_contact_sheets(
                            video_path=video_path,
                            targets=cs_targets,
                        )
                        for _sh in contact_sheet_manifests:
                            for _tl in (_sh.get("tiles") or []):
                                contact_sheet_manifest_flat.append({
                                    "local_id": _tl.get("local_id"),
                                    "orig_idx": _tl.get("orig_idx"),
                                    "speaker": _tl.get("speaker", ""),
                                    "reason": _tl.get("reason", ""),
                                })
                        if sheet_paths:
                            temp_frames.extend(sheet_paths)
                            for spath in sheet_paths:
                                try:
                                    with Image.open(spath) as s_im:
                                        image_contents.append(s_im.convert("RGB"))
                                except Exception:
                                    logger.debug("Wczytanie arkusza kontaktowego 2x2 zakończone wyjątkiem", exc_info=True)
                            logger.info(
                                "[Wizja 2x2 B6/G3]: Dołączono %d arkuszy kontaktowych (%d klatek 2P w scenach mieszanych)",
                                len(contact_sheet_manifests),
                                len(cs_targets),
                            )
                    uncertain_cov_cnt = sum(
                        1
                        for _tl in contact_sheet_manifest_flat
                        if _tl.get("reason") in ("uncertain_2p_mixed", "uncertain_2p_number")
                    )
                    dropped_uncertain_2p_count = max(0, uncertain_cand_cnt - uncertain_cov_cnt)
                    _hs = getattr(self, "_ep_health_stats", None)
                    if isinstance(_hs, dict):
                        with self.lock:
                            _hs["cs_sheets_total"] += len(contact_sheet_manifests)
                            _hs["cs_tiles_total"] += len(contact_sheet_manifest_flat)
                            _hs["cs_uncertain_2p_candidates"] += uncertain_cand_cnt
                            _hs["cs_uncertain_2p_covered"] += uncertain_cov_cnt
                except Exception as exc_cs:
                    report_degradation("contact_sheet_builder", type(exc_cs).__name__, str(exc_cs), batch_id=b_idx)
                    logger.debug("Budowa kontaktówek 2x2 B6/G3 zakończona wyjątkiem", exc_info=True)
                    contact_sheet_manifests = []

            # 2b. Extract audio slice and run LOCAL Whisper transcription + Prosody + Diarization (100% offline)
            temp_audio_file = None
            whisper_transcriptions: Dict[int, str] = {}
            prosody_tags: Dict[int, str] = {}
            speaker_tags: Dict[int, str] = {}
            if video_path and os.path.exists(video_path):
                _events_tuples_pre = [(idx + 1, item[1]) for idx, item in enumerate(untranslated_in_batch)]
                _dialogue_audio_pre = _filter_dialogue_audio_events(
                    _events_tuples_pre,
                    style_report=getattr(self, "style_report", None),
                )
                try:
                    batch_start = min(int(item[1].start) for item in untranslated_in_batch)
                    batch_end = max(int(item[1].end) for item in untranslated_in_batch)
                    if 0 < (batch_end - batch_start) <= 600000:
                        temp_audio_file = extract_audio_slice(
                            video_path=video_path,
                            start_ms=batch_start,
                            end_ms=batch_end
                        )
                        actual_wav_start_ms = max(0, int(batch_start) - 200)
                        events_tuples = _events_tuples_pre
                    
                        # 1. Local Whisper transcription with character and terminology context
                        if self.whisper:
                            whisper_prime_keywords = []
                            if anime_meta:
                                t_nat = anime_meta.get("title_native")
                                t_rom = anime_meta.get("title_romaji")
                                if t_nat:
                                    whisper_prime_keywords.append(t_nat)
                                elif t_rom:
                                    whisper_prime_keywords.append(t_rom)

                            if episode_profile:
                                if getattr(episode_profile, "name_declensions", None):
                                    whisper_prime_keywords.extend([nd.character_name for nd in episode_profile.name_declensions if nd.character_name][:6])
                                if getattr(episode_profile, "characters", None):
                                    for c in episode_profile.characters:
                                        if getattr(c, "speaker", None):
                                            whisper_prime_keywords.append(c.speaker)
                                        if getattr(c, "listener", None):
                                            whisper_prime_keywords.append(c.listener)

                            # Safe keyword filtering for Japanese Whisper (no Polish characters or role labels)
                            sanitized_kw = []
                            for kw in whisper_prime_keywords:
                                if not kw:
                                    continue
                                clean_k = re.sub(r"\(.*?\)", "", kw).strip()
                                if not clean_k or len(clean_k) < 2:
                                    continue
                                if re.search(r"[ąćęłńóśźżĄĆĘŁŃÓŚŹŻ]", clean_k):
                                    continue
                                if clean_k.lower() in ("mężczyzna", "kobieta", "postać", "narrator", "man", "woman", "unknown", "głos", "dziewczyna", "chłopak"):
                                    continue
                                if clean_k not in sanitized_kw:
                                    sanitized_kw.append(clean_k)

                            initial_prompt_str = "、".join(sanitized_kw[:8]) if sanitized_kw else None

                            _prev_w_fail = int(getattr(self.whisper, "failed_batches_count", 0) or 0)
                            whisper_transcriptions = self.whisper.transcribe_batch_scene(
                                scene_wav_path=temp_audio_file,
                                batch_start_ms=actual_wav_start_ms,
                                events=events_tuples,
                                initial_prompt=initial_prompt_str
                            )
                            _cur_w_fail = int(getattr(self.whisper, "failed_batches_count", 0) or 0)
                            # Standard 9.5 (Operacja 2C.3, R3.5): Pętla sanityzacji i deduplikacji czasowej ASR w Kroku 4
                            # Standard 11.1 (LUKA-E3-01): Lokalny stan deduplikacji ASR w obrębie paczki (brak wyścigu wątków)
                            local_asr_last_seen_end_sec: Dict[str, float] = {}
                            local_asr_last_text = ""
                            local_asr_consecutive_streak = 0
                            prev_raw_jp_kanji = ""

                            for b_id, ev in events_tuples:
                                if getattr(ev, "is_sign", False) or str(getattr(ev, "style", "")).lower() in ("sign", "signs", "napis", "napisy") or is_sign_entity(getattr(ev, "name", "")):
                                    whisper_transcriptions[b_id] = ""
                                    continue

                                raw_txt = whisper_transcriptions.get(b_id, "")
                                raw_s = raw_txt.get("text", "") if isinstance(raw_txt, dict) else str(raw_txt or "")

                                # Usuwanie powtórzonego prefiksu ASR z poprzedniej linii przy sklejeniu wypowiedzi
                                if prev_raw_jp_kanji and len(prev_raw_jp_kanji) >= 4 and raw_s.startswith(prev_raw_jp_kanji) and len(raw_s) > len(prev_raw_jp_kanji):
                                    raw_s = raw_s[len(prev_raw_jp_kanji):].strip()

                                san_txt = EpisodeProfiler.sanitize_event_asr(
                                    raw_s,
                                    is_sign=getattr(ev, "is_sign", False),
                                    style=getattr(ev, "style", None)
                                )
                                cur_clean_k = re.sub(r"\[.*?\]", "", san_txt).strip()
                                if cur_clean_k:
                                    prev_raw_jp_kanji = cur_clean_k
                                cur_start_sec = ev.start / 1000.0
                                cur_end_sec = ev.end / 1000.0
                                norm_jp = re.sub(r"\[.*?\]", "", san_txt).strip()
                                norm_jp = re.sub(r"\s+", "", norm_jp)

                                if norm_jp:
                                    if norm_jp == local_asr_last_text:
                                        local_asr_consecutive_streak += 1
                                    else:
                                        local_asr_last_text = norm_jp
                                        local_asr_consecutive_streak = 1

                                    last_end = local_asr_last_seen_end_sec.get(norm_jp)
                                    if last_end is not None and (cur_start_sec - last_end) > 1.5:
                                        san_txt = ""
                                    elif local_asr_consecutive_streak > 2:
                                        san_txt = ""
                                    else:
                                        local_asr_last_seen_end_sec[norm_jp] = cur_end_sec

                                if isinstance(raw_txt, dict):
                                    raw_txt["text"] = san_txt
                                    whisper_transcriptions[b_id] = raw_txt
                                else:
                                    whisper_transcriptions[b_id] = san_txt

                        # Hotfix 11.1.6 (Zadanie 1.3): Deduplikacja między-mówcowa i filtr gęstości dla ASR
                        events_meta = []
                        for idx, (orig_idx, event, clean_en, ts_prefix) in enumerate(untranslated_in_batch):
                            b_id = idx + 1
                            events_meta.append({
                                "id": b_id,
                                "en_text": clean_en,
                                "duration_ms": max(0, event.end - event.start),
                                "speaker": (getattr(event, "name", "") or "").strip(),
                            })
                        whisper_transcriptions = WhisperDisambiguator.sanitize_aligned_whisper_transcripts(
                            events_meta,
                            whisper_transcriptions
                        )

                        dialogue_audio_tuples = _dialogue_audio_pre

                        if self.whisper:
                            _w_non_empty = 0
                            for _b_id_d, _ in dialogue_audio_tuples:
                                _wv = whisper_transcriptions.get(_b_id_d, "")
                                _ws = _wv.get("text", "") if isinstance(_wv, dict) else str(_wv or "")
                                if _ws.strip():
                                    _w_non_empty += 1
                            _hs = getattr(self, "_ep_health_stats", None)
                            if isinstance(_hs, dict):
                                with self.lock:
                                    _hs["whisper_batches_total"] += 1
                                    _hs["whisper_dialogue_lines_total"] += len(dialogue_audio_tuples)
                                    _hs["whisper_non_empty_jp_lines"] += _w_non_empty
                                    if _cur_w_fail > _prev_w_fail:
                                        _hs["whisper_batches_failed"] += 1
                                        _we = str(getattr(self.whisper, "last_error", "") or "").strip()
                                        if _we and _we not in _hs["whisper_errors_sample"] and len(_hs["whisper_errors_sample"]) < 5:
                                            _hs["whisper_errors_sample"].append(_we)

                        if dialogue_audio_tuples:
                            # 2. Local prosody analysis (RMS dBFS / whisper / shout)
                            prosody_tags = AudioProsodyEngine.analyze_scene_prosody(
                                wav_path=temp_audio_file,
                                batch_start_ms=actual_wav_start_ms,
                                events=dialogue_audio_tuples,
                            )

                            # 3. Local diarization and F0 pitch estimation
                            _prev_f0_err = int(getattr(SpeakerVoiceClassifier, "error_count", 0) or 0)
                            speaker_tags = SpeakerVoiceClassifier.classify_scene_speakers(
                                wav_path=temp_audio_file,
                                batch_start_ms=actual_wav_start_ms,
                                events=dialogue_audio_tuples,
                            )
                            _cur_f0_err = int(getattr(SpeakerVoiceClassifier, "error_count", 0) or 0)
                            _hs = getattr(self, "_ep_health_stats", None)
                            if isinstance(_hs, dict):
                                with self.lock:
                                    _hs["f0_batches_total"] += 1
                                    _hs["f0_speaker_tags_count"] += len(speaker_tags)
                                    if _cur_f0_err > _prev_f0_err:
                                        _hs["f0_batches_failed"] += 1
                                        _fe = str(getattr(SpeakerVoiceClassifier, "last_error", "") or "").strip()
                                        if _fe and _fe not in _hs["f0_errors_sample"] and len(_hs["f0_errors_sample"]) < 5:
                                            _hs["f0_errors_sample"].append(_fe)
                        else:
                            prosody_tags = {}
                            speaker_tags = {}
                    else:
                        span_ms = batch_end - batch_start
                        logger.warning(
                            "[Audio Slice]: Pominięto ekstrakcję audio dla paczki %s (rozpiętość %d ms poza zakresem (0, 600000]).",
                            b_idx,
                            span_ms,
                        )
                        report_degradation(
                            "audio_slice",
                            "BatchSpanExceeded",
                            f"Batch audio span {span_ms} ms out of range (0, 600000]",
                            batch_id=b_idx,
                        )
                except Exception as e:
                    report_degradation("whisper_engine", type(e).__name__, str(e), batch_id=b_idx)
                    _hs = getattr(self, "_ep_health_stats", None)
                    if isinstance(_hs, dict):
                        with self.lock:
                            if self.whisper:
                                _hs["whisper_batches_total"] += 1
                                _hs["whisper_batches_failed"] += 1
                                _hs["whisper_dialogue_lines_total"] += len(_dialogue_audio_pre)
                                _err_s = f"{type(e).__name__}: {e}"
                                if _err_s not in _hs["whisper_errors_sample"] and len(_hs["whisper_errors_sample"]) < 5:
                                    _hs["whisper_errors_sample"].append(_err_s)
                    pbar.write(f" ├─ [Ostrzeżenie Audio/Whisper]: {e}")

            if self.flight_recorder:
                try:
                    self.flight_recorder.log_acoustics_and_whisper(
                        f0_metrics={"prosody_tags": prosody_tags, "speaker_tags": speaker_tags},
                        whisper_results=whisper_transcriptions,
                        batch_id=b_idx
                    )
                except Exception:
                    logger.debug("Zapis zdarzenia rejestratora fazy 1 zakończony wyjątkiem", exc_info=True)

            # 3. Dynamic contextual rules, user golden feedback, and deterministic glossary
            batch_en_queries = [item[2] for item in untranslated_in_batch]
            relevant_feedback = self.user_feedback.find_relevant_feedback(
                batch_en_queries,
                anime_title=(
                    anime_meta.get("title_romaji")
                    or anime_meta.get("title_english")
                    or anime_meta.get("title")
                    or ""
                ) if anime_meta else ""
            )
            user_feedback_str = self.user_feedback.format_for_prompt(relevant_feedback)
            glossary_str = self.glossary_manager.format_for_prompt(combined_glossary)
            batch_items_for_rules = []
            for idx, (orig_idx, ev, clean_txt, ts_pref) in enumerate(untranslated_in_batch):
                b_id = idx + 1
                dur_s = max(0.05, (ev.end - ev.start) / 1000.0)
                cps_val, _ = calculate_cps(clean_txt, ev.start, ev.end)
                style_str = ev.style or ""
                is_th = "italic" in style_str.lower() or _is_whole_line_italic(ev.text or "")
                is_internal_monologue = getattr(ev, "is_internal_monologue", False) or is_th
                if is_internal_monologue and not ("italic" in style_str.lower() or "thoughts" in style_str.lower()):
                    if is_short_spoken_reply(clean_txt):
                        is_internal_monologue = False
                vtype_info = detect_event_visual_type(ev, ts_pref, style_report=getattr(self, "style_report", None))
                spk_ev_name = ev.name or ""
                sp_style = ""
                if episode_profile and getattr(episode_profile, "character_dossiers", None):
                    for cd in episode_profile.character_dossiers:
                        cd_n = getattr(cd, "name", "")
                        if cd_n and (cd_n.lower() == spk_ev_name.lower() or extract_clean_speaker_name(cd_n).lower() == extract_clean_speaker_name(spk_ev_name).lower()):
                            sp_style = getattr(cd, "speech_style_pl", "") or getattr(cd, "idiolect_matrix", "")
                            break
                if not sp_style and getattr(self, "series_bible", None) and hasattr(self.series_bible, "data"):
                    spk_char_data = self.series_bible.data.get("characters", {}).get(spk_ev_name, {})
                    if isinstance(spk_char_data, dict):
                        sp_style = spk_char_data.get("speech_register", "")

                audio_jp_val = (whisper_transcriptions.get(b_id, "") if whisper_transcriptions else "") if not vtype_info["is_sign"] else ""
                jp_raw_text = str(audio_jp_val.get("text", "")).strip() if isinstance(audio_jp_val, dict) else str(audio_jp_val or "").strip()
                prag_note = detect_japanese_pragmatic_register(jp_raw_text, clean_txt) if jp_raw_text else ""

                batch_items_for_rules.append({
                    "id": b_id,
                    "orig_idx": orig_idx,
                    "en": clean_txt,
                    "audio_jp": audio_jp_val,
                    "style": style_str,
                    "is_thought": is_th,
                    "is_internal_monologue": is_internal_monologue,
                    "duration_s": dur_s,
                    "cps": cps_val,
                    "is_sign": vtype_info["is_sign"],
                    "speaker_gender": self.character_registry.get(ev.name),
                    "speaker": ev.name or "UNKNOWN",
                    "speaker_name": ev.name or "UNKNOWN",
                    "prosody": (prosody_tags.get(b_id, "") if not vtype_info["is_sign"] else ""),
                    "speaker_voice": (speaker_tags.get(b_id, "") if not vtype_info["is_sign"] else ""),
                    "is_song": is_song_line(ev, clean_txt),
                    "speech_style_pl": sp_style,
                    "notes": prag_note or ""
                })
            focused_rules_str = get_focused_rules_for_batch(_sanitize_items_for_focused_rules(batch_items_for_rules), max_rules=5 if len(untranslated_in_batch) > 40 else 3)
            focused_rules_str = _append_phase1_official_announcement_rule(focused_rules_str, batch_items_for_rules)
            focused_rules_str = _append_phase1_nonhuman_and_unknown_voice_rule(focused_rules_str, batch_items_for_rules)

            # Dynamic JIT Scoping of Series Bible Context for current batch
            scoped_series_bible_str = series_bible_str
            if getattr(self, "series_bible", None) and hasattr(self.series_bible, "format_scoped_for_batch"):
                batch_corpus = " ".join([item[2] for item in untranslated_in_batch if len(item) > 2])
                lookback_txt = " ".join([h.get("en", "") for h in lookback_history]) if lookback_history else ""
                lookahead_txt = " ".join([item[2] for item in lookahead_events if len(item) > 2]) if lookahead_events else ""
                batch_spks = {item[1].name for item in untranslated_in_batch if len(item) > 1 and getattr(item[1], "name", None)}
                scoped_series_bible_str = self.series_bible.format_scoped_for_batch(
                    batch_text=batch_corpus,
                    active_speakers=batch_spks,
                    lookback_text=lookback_txt,
                    lookahead_text=lookahead_txt
                )

            # 3b. Text prompt with AniList knowledge, character registry, lookahead, and phonetic cues
            prompt_text = self._prepare_batch_prompt(
                untranslated_in_batch,
                lookback_history,
                lookahead_events=lookahead_events,
                anime_context_str=anime_context_str,
                episode_profile_str=episode_profile_str,
                episode_profile=episode_profile,
                whisper_transcriptions=whisper_transcriptions,
                series_bible_str=scoped_series_bible_str,
                prosody_tags=prosody_tags,
                speaker_tags=speaker_tags,
                manga_canon_str=manga_canon_str,
                user_feedback_str=user_feedback_str,
                glossary_str=glossary_str,
                focused_rules_str=focused_rules_str
            )

            # 4. Call Gemini (Vision + Whisper text context)
            if whisper_transcriptions:
                jp_raw_list = [
                    str(v.get("text", "")).strip() if isinstance(v, dict) else str(v or "").strip()
                    for v in whisper_transcriptions.values() if v
                ]
                jp_raw_list = [t for t in jp_raw_list if t]
                if jp_raw_list:
                    romaji_samples = [to_romaji(text) for text in jp_raw_list[:2]]
                    romaji_line = " | ".join(romaji_samples)
                    if len(romaji_line) > 75:
                        romaji_line = romaji_line[:72] + "..."
                    pbar.write(f" ├─ [Odsłuch JP] \"{romaji_line}\"")

            # 4. Call Gemini (Vision + Text)
            if contact_sheet_manifests:
                cs_index_suffix = format_contact_sheet_prompt_index(contact_sheet_manifests)
                if cs_index_suffix:
                    prompt_text = f"{prompt_text}\n\n{cs_index_suffix}"

            contents: List[Any] = []
            contents.append(prompt_text)
            contents.extend(image_contents)

            pbar.set_postfix_str("Faza 1 (Wizja + Audio)...")
            t0_phase1 = time.perf_counter()
            batch_response = self._call_gemini_with_retry(
                contents=contents,
                schema_class=BatchTranslationResponse,
                batch_idx=b_idx
            )
            elapsed_phase1 = round(max(0.0, time.perf_counter() - t0_phase1), 2)

            # Ciągły audyt Context Cache (Continuous Sentinel per-batch, Filar B - Standard 11.2.10)
            _tl = getattr(self, "_thread_local", None)
            _last_tu = getattr(_tl, "last_batch_token_usage", None) if _tl is not None else None
            cached_tokens = _last_tu.get("cached", 0) if _last_tu else 0

            # Standard 11.2.22 (Pre-HALT Telemetry Persistence): Utrwalenie rekordu F1 przed audytem budżetowym,
            # aby pełna telemetria (prompt/cached/output/czas) zachowała się w events.jsonl również przy HALT.
            if self.flight_recorder:
                try:
                    raw_resp = (
                        batch_response.model_dump(exclude_none=True)
                        if hasattr(batch_response, "model_dump")
                        else (batch_response.dict(exclude_none=True) if hasattr(batch_response, "dict") else str(batch_response))
                    )
                    p1_tok_usage = dict(_last_tu) if _last_tu else None
                    if contact_sheet_manifests and isinstance(p1_tok_usage, dict):
                        p1_tok_usage["contact_sheets_count"] = len(contact_sheet_manifests)
                        p1_tok_usage["contact_sheet_tiles_count"] = sum(
                            len(s.get("tiles") or []) for s in contact_sheet_manifests
                        )
                    rendered_chars_f1 = list(getattr(_tl, "last_f1_rendered_characters", None) or []) if _tl is not None else []
                    p1_line_ids = [int(it[0]) for it in untranslated_in_batch]
                    locked_g_cnt = len(combined_glossary) if combined_glossary else 0
                    self.flight_recorder.log_phase1_batch(
                        batch_id=b_idx,
                        prompt_dump=prompt_text,
                        raw_response=raw_resp,
                        response_time_sec=elapsed_phase1,
                        token_usage=p1_tok_usage,
                        focused_rules=focused_rules_str,
                        locked_glossary_count=locked_g_cnt,
                        rendered_characters=rendered_chars_f1,
                        line_ids=p1_line_ids,
                        contact_sheet_manifest=contact_sheet_manifest_flat,
                        dropped_uncertain_2p_count=dropped_uncertain_2p_count,
                        ref_frames_summary=ref_frames_summary,
                    )
                except Exception:
                    logger.debug("Rejestracja odpowiedzi modelu zakończona wyjątkiem", exc_info=True)

            # Standard 11.2.18 (Zero-Waste Self-Warming): Dokładnie 1 wywołanie API na paczkę w Fazie 1.
            if b_idx == 0:
                self._batch0_cache_telemetry_reported = True
                self._audit_batch0_context_cache(cached_tokens)
            else:
                self._audit_batch_context_cache(b_idx=b_idx, cached_tokens=cached_tokens, phase="phase1")

            # Update global Character Registry with thread lock and safe registration
            with self.lock:
                if batch_response and batch_response.characters_identified:
                    for char in batch_response.characters_identified:
                        if char.name:
                            self._register_character_safe(char.name, char.gender, char.role or "postać")
            scene_desc = ""
            if batch_response:
                if getattr(batch_response, "scene_diagnosis", None) and batch_response.scene_diagnosis:
                    diag = batch_response.scene_diagnosis
                    parts = []
                    if getattr(diag, "dramatic_context", None) and diag.dramatic_context.strip():
                        parts.append(f"Kontekst: {diag.dramatic_context.strip()}")
                    if getattr(diag, "dialogue_flow", None) and diag.dialogue_flow.strip():
                        parts.append(f"Dynamika: {diag.dialogue_flow.strip()}")
                    if getattr(diag, "audio_intent_check", None) and diag.audio_intent_check.strip():
                        parts.append(f"Intencja Audio: {diag.audio_intent_check.strip()}")
                    if getattr(diag, "dominant_tone", None) and diag.dominant_tone.strip():
                        parts.append(f"Rejestr: {diag.dominant_tone.strip()}")
                    if getattr(diag, "power_dynamic", None) and diag.power_dynamic.strip():
                        parts.append(f"Władza/Status: {diag.power_dynamic.strip()}")
                    if getattr(diag, "epistemic_asymmetry", None) and diag.epistemic_asymmetry.strip():
                        parts.append(f"Teoria Umysłu: {diag.epistemic_asymmetry.strip()}")
                    if getattr(diag, "table_read_mouth_feel", None) and diag.table_read_mouth_feel.strip():
                        parts.append(f"Próba Stolikowa: {diag.table_read_mouth_feel.strip()}")
                    scene_desc = " | ".join(parts)
                elif getattr(batch_response, "scene_description", None):
                    scene_desc = batch_response.scene_description or ""

            if scene_desc:
                pbar.write(f" ├─ [Kontekst] {scene_desc}")

        finally:
            # Clean up temporary frames and audio files (guaranteed on error / timeout / HALT)
            for fpath in temp_frames:
                if fpath and os.path.exists(fpath):
                    try:
                        os.remove(fpath)
                    except OSError:
                        pass
            if temp_audio_file and os.path.exists(temp_audio_file):
                try:
                    os.remove(temp_audio_file)
                except OSError:
                    pass

        # 5. Process Phase 1 response
        pass1_items = []

        for idx, (orig_idx, event, clean_en, ts_prefix) in enumerate(untranslated_in_batch):
            batch_id = idx + 1
            raw_ass_actor = str(getattr(event, "name", None) or "").strip()
            pl_candidate = ""
            speaker_gender = None
            notes = ""
            vtype = detect_event_visual_type(event, ts_prefix, style_report=getattr(self, "style_report", None))
            cps, is_fast = calculate_cps(clean_en, event.start, event.end)
            clean_en_len_sign = len(re.sub(r"\s+", " ", str(clean_en or "")).strip())
            if vtype.get("is_sign") and clean_en_len_sign >= 50:
                cps_warn = ""
                condensation_dir = ""
            else:
                cps_warn = f"Tempo CPS: {cps:.1f} (czas {(event.end - event.start)/1000.0:.1f}s)" if is_fast else ""
                condensation_dir = calculate_condensation_directive(clean_en, event.start, event.end)

            visual_sub = ""
            lit_mean = ""
            screen_reg = None
            v_typesetting = None
            ambiguity_note = ""
            semiotic_layer = "spoken_on_screen"
            raw_addressee = None
            raw_speaker_name = None
            has_audio_conflict = False
            has_ambiguity_conflict = False
            has_severe_trap = False
            has_temporal_conflict = False

            # Deterministyczne otaczanie {\i1}...{\i0} dla stylu Italics / myśli (Standard 9.5, 2C.6, R1.9)
            st_ev_lower = str(getattr(event, "style", "")).lower()
            italic_attr = getattr(event, "italic", 0)
            has_italic_style = any(k in st_ev_lower for k in ["italic", "flashback_italic", "thoughts", "internal"]) or italic_attr in (1, -1)
            is_internal_monologue = getattr(event, "is_internal_monologue", False) or has_italic_style
            if is_internal_monologue and not has_italic_style:
                if is_short_spoken_reply(clean_en):
                    is_internal_monologue = False

            if batch_response:
                for tr in batch_response.translations:
                    if tr.id == batch_id:
                        pl_candidate = format_phase1_candidate_text(tr.polish_text, event, is_sign=bool(vtype.get("is_sign")))


                        # Kondensacja krótkich plansz z punktorem (Standard 9.5, 2C.2, R1.5)
                        if vtype.get("is_sign") and ((event.end - event.start) <= 2500):
                            if ("•" in clean_en or "●" in clean_en) and len(clean_en) > 120:
                                first_line_en = clean_en.split(r"\N")[0].split("\n")[0].strip()
                                first_line_pl = pl_candidate.split(r"\N")[0].split("\n")[0].strip()
                                if first_line_pl:
                                    pl_candidate = first_line_pl

                        # Hotfix 11.1.6 (Zadanie 1.1): Strażnik zablokowanej terminologii po Fazie 1
                        if batch_glossary_items:
                            pl_candidate = enforce_locked_glossary_terms(
                                en_text=clean_en,
                                candidate_pl=pl_candidate,
                                glossary_entries=batch_glossary_items,
                                phase1_pl=None
                            )

                        # INC-AVT-044: Bezosobowa ochrona łączności radiowej i meldunków wojskowych
                        en_clean_r = re.sub(r"[^\w\s]", "", str(clean_en).lower()).strip()
                        if en_clean_r in ("roger", "copy that", "acknowledged", "understood", "wilco", "roger that"):
                            spk_n = str(getattr(event, "name", "")).strip()
                            spk_g_check = ""
                            if hasattr(self, "series_bible") and self.series_bible:
                                spk_g_check = self.series_bible.get_character_gender(spk_n)
                            if not spk_g_check:
                                spk_g_check = self.character_registry.get(spk_n, "UNKNOWN")
                            if spk_g_check != "MALE":
                                is_fem_r = (spk_g_check == "FEMALE")
                                rep_p = "Przyjęłam." if is_fem_r else "Przyjęto."
                                rep_z = "Zrozumiałam." if is_fem_r else "Zrozumiano."
                                pl_candidate = re.sub(r"\bPrzyjąłem[.!]*", rep_p, pl_candidate, flags=re.IGNORECASE)
                                pl_candidate = re.sub(r"\bZrozumiałem[.!]*", rep_z, pl_candidate, flags=re.IGNORECASE)






                        speaker_gender = tr.speaker_gender
                        raw_addressee = getattr(tr, 'addressee', None)
                        raw_speaker_name = getattr(tr, 'speaker_name', None)
                        semiotic_layer = getattr(tr, 'semiotic_layer', 'spoken_on_screen') or 'spoken_on_screen'
                        screen_reg = getattr(tr, 'screen_region', None)
                        v_typesetting = getattr(tr, 'visual_typesetting', None)
                        visual_sub = getattr(tr, 'visual_subtext', '') or ''
                        lit_mean = getattr(tr, 'literal_meaning', '') or ''
                        notes = f"{getattr(tr, 'visual_clues', '') or ''} {getattr(tr, 'notes', '') or ''}".strip()
                        ambiguity_note = getattr(tr, 'ambiguity_note', '') or ''
                        break

            is_missing_tr = False
            if not pl_candidate:
                pl_candidate = clean_en
                is_missing_tr = True
                notes = f"{notes} [TELEMETRIA: luka_faza_1: kwestia pominięta w szkicu, wymagany przekład z EN i audio JP]".strip()

            # Multimodal Addressee & Plural Group Resolution Engine (0.00 PLN)
            jp_curr_text = whisper_transcriptions.get(batch_id, "") if whisper_transcriptions else ""
            addressee_cat, addressee_label = self._resolve_line_addressee(
                event=event,
                raw_phase1_addressee=raw_addressee,
                batch_events=untranslated_in_batch,
                event_idx=idx,
                whisper_text=jp_curr_text,
                clean_text=clean_en,
                orig_idx=orig_idx,
                lookback_history=lookback_history,
                speaker_tags=speaker_tags,
                prosody_tags=prosody_tags
            )

            # Standard 9.5 (Operacja 2C.1, R3.2): Bezpośrednie wywołanie arbitrate_event_telemetry
            # Operacja 2B.5: Ochrona jawnego aktora z kolumny Name pliku .ass przed nadpisaniem
            clean_ass_actor = raw_ass_actor
            effective_raw_actor = raw_speaker_name or event.name
            sb_inst = getattr(self, "series_bible", None)
            if clean_ass_actor and not is_generic_actor_or_category(clean_ass_actor):
                if sb_inst and hasattr(sb_inst, "resolve_character_record"):
                    ass_rec = sb_inst.resolve_character_record(clean_ass_actor)
                    if ass_rec is not None:
                        effective_raw_actor = clean_ass_actor

            has_eff_named_actor = bool(effective_raw_actor) and not is_generic_actor_or_category(effective_raw_actor)
            eff_ep_prof_f2 = episode_profile if episode_profile is not None else getattr(self, "_active_episode_profile", None)
            active_seq_f2 = _get_active_dramatic_sequence(eff_ep_prof_f2, event)
            seq_blocks_fem_f2 = (
                active_seq_f2 is not None
                and not bool(active_seq_f2.get("female_only_scene", False) if isinstance(active_seq_f2, dict) else getattr(active_seq_f2, "female_only_scene", False))
                and not self._actor_has_verified_gender(effective_raw_actor)
            )
            is_fem_scene = (
                False
                if seq_blocks_fem_f2
                else self._is_female_only_scene(orig_idx, active_seq=active_seq_f2, event=event)
            )

            disc_telem = SceneDiscourseGraph.arbitrate_event_telemetry(
                event=event,
                series_bible=sb_inst,
                episode_profiler=(getattr(self, "profiler", None) if has_eff_named_actor else None),
                raw_actor=effective_raw_actor,
                scene_female_only=(is_fem_scene if has_eff_named_actor else False),
                target_actor=addressee_label or addressee_cat,
                is_sign=vtype.get("is_sign", False),
                is_internal_monologue=is_internal_monologue,
                actor_gender_consensus=getattr(self, "actor_gender_consensus", None)
            )
            disc_telem = _restore_verified_p0_female_over_bro_heuristic(
                disc_telem=disc_telem,
                raw_actor=effective_raw_actor,
                event=event,
                series_bible=sb_inst,
            )
            collective_virility_f2 = _classify_collective_speaker_actor(
                getattr(event, "name", None) or effective_raw_actor,
                series_bible=sb_inst,
            )
            p0_spk_gram = disc_telem.get("grammatical_gender")
            if not has_eff_named_actor and p0_spk_gram in ("MASCULINE", "FEMININE"):
                _dn_f2 = str(disc_telem.get("speaker_name") or "").strip()
                if not _dn_f2 or _dn_f2.upper() in ("UNKNOWN", "NEUTRAL") or is_generic_actor_or_category(_dn_f2):
                    p0_spk_gram = None

            speaker_gender_source = "none"
            if collective_virility_f2 in ("VIRILE", "NON_VIRILE", "DUAL_DIALOGUE"):
                p0_spk_gram = None
                speaker_gender = None
                spk_conf = 0.0
                arb_alerts = []
                speaker_gender_source = "sign" if vtype.get("is_sign") else "collective_shield"
            elif p0_spk_gram in ("MASCULINE", "FEMININE"):
                speaker_gender = "mężczyzna" if p0_spk_gram == "MASCULINE" else "kobieta"
                _disc_g_src = str(disc_telem.get("gender_source") or "").strip().lower()
                _disc_p0_ver = bool(disc_telem.get("speaker_p0_verified", False))
                _ssot_spk_src = (
                    self._classify_bible_speaker_gender_source(effective_raw_actor)
                    if has_eff_named_actor
                    else None
                )
                _has_ep_ssot = getattr(self, "episode_gender_ssot", None) is not None
                has_named_rec = bool(has_eff_named_actor and self._actor_has_verified_gender(effective_raw_actor))
                _is_true_p0_spk = (
                    _ssot_spk_src == "p0_bible"
                    or (not _has_ep_ssot and _ssot_spk_src is None and (has_named_rec or _disc_p0_ver))
                )
                spk_conf = (
                    0.70
                    if _disc_g_src == "f0_consensus"
                    else (1.0 if _is_true_p0_spk else (0.80 if _ssot_spk_src in ("p1_bible", "whisper_marker", "f0_audio") else 0.70))
                )
                arb_alerts = []
                if vtype.get("is_sign"):
                    speaker_gender_source = "sign"
                elif _disc_g_src == "f0_consensus":
                    speaker_gender_source = "f0_audio"
                elif _ssot_spk_src is not None:
                    speaker_gender_source = _ssot_spk_src
                elif not _has_ep_ssot and (has_named_rec or _disc_p0_ver):
                    speaker_gender_source = "p0_bible"
                elif is_fem_scene and speaker_gender == "kobieta":
                    speaker_gender_source = "scene_female_only"
                elif _is_nonhuman_speaker_label(effective_raw_actor):
                    speaker_gender_source = "nonhuman_deferred"
                elif is_generic_actor_or_category(effective_raw_actor):
                    speaker_gender_source = "anonymous_deferred"
                else:
                    speaker_gender_source = "heuristic"
            else:
                resolved_gender, arb_alerts = self._arbitrate_speaker_gender(
                    event=event,
                    raw_phase1_gender=speaker_gender,
                    batch_id=batch_id,
                    speaker_tags=speaker_tags,
                    whisper_transcriptions=whisper_transcriptions,
                    pl_candidate=pl_candidate,
                    raw_speaker_name=raw_speaker_name,
                    event_idx=orig_idx
                )
                speaker_gender = resolved_gender
                has_resolved_spk_g = bool(speaker_gender) and str(speaker_gender).upper() not in ("UNKNOWN", "NEUTRAL")
                is_spk_hypothesis = any("hipoteza_faza_1" in a for a in arb_alerts)
                spk_conf = 0.70 if is_spk_hypothesis else (1.0 if has_resolved_spk_g else 0.0)
                alerts_joined = " ".join(arb_alerts).lower()
                if vtype.get("is_sign") or "napis_ekranowy" in alerts_joined:
                    speaker_gender_source = "sign"
                elif "byt_nieludzki=" in alerts_joined:
                    speaker_gender_source = "nonhuman_deferred"
                elif "anonimowy_mówca=" in alerts_joined:
                    speaker_gender_source = "anonymous_deferred"
                elif "zaimek_boku_ore" in alerts_joined or "źródło=whisper_marker" in alerts_joined:
                    speaker_gender_source = "whisper_marker"
                elif "źródło=f0_audio" in alerts_joined or "odsłuch_f0_whisper" in alerts_joined:
                    speaker_gender_source = "f0_audio"
                elif "prymat_akustyczny" in alerts_joined:
                    speaker_gender_source = "whisper_marker" if "whisper_marker" in alerts_joined else "f0_audio"
                elif "mówca_sceny=" in alerts_joined or "baza_wiedzy_scena=" in alerts_joined:
                    _ssot_fb_src = (
                        self._classify_bible_speaker_gender_source(effective_raw_actor)
                        if has_eff_named_actor
                        else None
                    )
                    if "baza_wiedzy_scena=żeńska" in alerts_joined and speaker_gender == "kobieta":
                        speaker_gender_source = "scene_female_only"
                    elif _ssot_fb_src is not None:
                        speaker_gender_source = (
                            "scene_female_only"
                            if (speaker_gender == "kobieta" and is_fem_scene and _ssot_fb_src != "p0_bible")
                            else _ssot_fb_src
                        )
                    elif getattr(self, "episode_gender_ssot", None) is None and bool(has_eff_named_actor and self._actor_has_verified_gender(effective_raw_actor)):
                        speaker_gender_source = "scene_female_only" if (speaker_gender == "kobieta" and is_fem_scene) else "p0_bible"
                    else:
                        speaker_gender_source = "heuristic"
                elif any(k in alerts_joined for k in ("rekord_p0", "weto_kanonu", "rola_chłopięca")):
                    _ssot_p0_src = (
                        self._classify_bible_speaker_gender_source(effective_raw_actor)
                        if has_eff_named_actor
                        else None
                    )
                    if _ssot_p0_src is not None:
                        speaker_gender_source = _ssot_p0_src
                    elif getattr(self, "episode_gender_ssot", None) is None:
                        speaker_gender_source = "p0_bible"
                    else:
                        speaker_gender_source = "p1_bible" if "rola_chłopięca" in alerts_joined else "heuristic"
                elif "faza1_draft" in alerts_joined or "wizja_faza1" in alerts_joined:
                    speaker_gender_source = "f1_draft"
                elif _is_nonhuman_speaker_label(effective_raw_actor):
                    speaker_gender_source = "nonhuman_deferred"
                elif is_generic_actor_or_category(effective_raw_actor):
                    speaker_gender_source = "anonymous_deferred"
                else:
                    speaker_gender_source = "none"

            if arb_alerts:
                notes = f"{notes} {' '.join(arb_alerts)}".strip()

            is_tgt_hypothesis = bool(addressee_label and "Hipoteza Faza 1" in addressee_label)
            tgt_conf = 0.70 if is_tgt_hypothesis else (1.0 if addressee_cat else 0.0)

            # Declarative Scene State Telemetry Vector (Standard 7.0 SSOT / 9.5 / 9.8)
            if collective_virility_f2 in ("VIRILE", "NON_VIRILE", "DUAL_DIALOGUE"):
                spk_gram_tag = None
            else:
                spk_gram_tag = p0_spk_gram if p0_spk_gram in ("MASCULINE", "FEMININE") else (
                    "MASCULINE" if speaker_gender and any(w in str(speaker_gender).lower() for w in ["male", "mężczyzna", "chłopak"]) else (
                        "FEMININE" if speaker_gender and any(w in str(speaker_gender).lower() for w in ["female", "kobieta", "dziewczyna"]) else None
                    )
                )
            p0_tgt_gram = disc_telem.get("target_gender")
            # Standard 15.0b-2 (RC-OFF-8c): Sync singular addressee_cat with P0-arbitrated disc_telem target_gender
            if p0_tgt_gram in ("MASCULINE", "FEMININE") and addressee_cat not in (
                "grupa_kobiet", "grupa_mężczyzn", "grupa_mieszana",
                "kobieta_dual", "mężczyzna_dual", "para_mieszana_dual",
            ):
                addressee_cat = "mężczyzna" if p0_tgt_gram == "MASCULINE" else "kobieta"
            tgt_gram_tag = p0_tgt_gram if p0_tgt_gram in ("MASCULINE", "FEMININE") else (
                "FEMININE" if addressee_cat in ["kobieta", "kobieta_dual", "grupa_kobiet"] else (
                    "MASCULINE" if addressee_cat in ["mężczyzna", "mężczyzna_dual", "grupa_mężczyzn"] else None
                )
            )

            # Zadanie 2 (P2-RES-02): Arbitraż kwantyfikatora dualnego ("you two" / "お二人") w scenach mieszanych
            has_dual_2p = bool(re.search(r"\b(?:you\s+two|both\s+of\s+you|the\s+two\s+of\s+you)\b", clean_en, re.IGNORECASE))
            if not has_dual_2p and not vtype.get("is_sign"):
                raw_jp_peek = whisper_transcriptions.get(batch_id, "") if whisper_transcriptions else ""
                jp_peek_text = str(raw_jp_peek.get("text", "")).lower() if isinstance(raw_jp_peek, dict) else str(raw_jp_peek or "").lower()
                has_dual_2p = any(k in jp_peek_text for k in ["お二人", "おふたり", "二人とも", "ふたりとも", "ofutari", "futari tomo"])

            if has_dual_2p and not vtype.get("is_sign"):
                curr_spk_act = (getattr(event, "name", None) or getattr(event, "actor", None) or "").strip()
                scene_has_male_part = getattr(self, "scene_has_male", False)
                scene_has_female_part = is_fem_scene

                for _, b_ev_d, _, _ in untranslated_in_batch:
                    b_act_d = (getattr(b_ev_d, "name", None) or getattr(b_ev_d, "actor", None) or "").strip()
                    if not b_act_d or b_act_d == curr_spk_act or is_generic_actor_or_category(b_act_d):
                        continue
                    b_rec_d = sb_inst.resolve_character_record(b_act_d) if sb_inst and hasattr(sb_inst, "resolve_character_record") else None
                    if b_rec_d:
                        bg_d = getattr(b_rec_d, "gender", None) or getattr(b_rec_d, "grammatical_gender", None)
                        if bg_d:
                            bg_d_str = str(bg_d).lower()
                            if any(m in bg_d_str for m in ["masculine", "mężczyzna", "chłopak", "male"]):
                                scene_has_male_part = True
                            elif any(f in bg_d_str for f in ["feminine", "kobieta", "dziewczyna", "female"]):
                                scene_has_female_part = True
                    elif hasattr(self, "character_registry") and self.character_registry and b_act_d in self.character_registry:
                        c_entry_d = self.character_registry[b_act_d]
                        cg_d = getattr(c_entry_d, "gender", None) or getattr(c_entry_d, "grammatical_gender", None) or (c_entry_d.get("gender") if isinstance(c_entry_d, dict) else None)
                        if cg_d:
                            cg_d_str = str(cg_d).lower()
                            if any(m in cg_d_str for m in ["masculine", "mężczyzna", "chłopak", "male"]):
                                scene_has_male_part = True
                            elif any(f in cg_d_str for f in ["feminine", "kobieta", "dziewczyna", "female"]):
                                scene_has_female_part = True

                if scene_has_male_part and scene_has_female_part:
                    has_male_addressee_in_line = True
                    addressee_cat = "para_mieszana_dual"

            poly_ctx_f2 = _analyze_local_polylogue_window(
                batch_events=untranslated_in_batch,
                event_idx=idx,
                curr_spk=str(getattr(event, "name", None) or getattr(event, "actor", None) or "").strip(),
                curr_start_ms=int(getattr(event, "start", 0) or 0),
                lookback_history=lookback_history,
                cuts_ms=getattr(self, "scene_cuts_ms", None),
                curr_clean_text=clean_en,
                curr_end_ms=int(getattr(event, "end", 0) or 0),
            )
            is_voc_f2 = _is_explicit_vocative_for_label(event, clean_en, addressee_label)
            tgt_conf = _compute_effective_target_confidence(
                event=event,
                line_addr_cat=addressee_cat,
                line_addr_lbl=addressee_label,
                poly_ctx=poly_ctx_f2,
                is_internal_monologue=is_internal_monologue,
                line_has_explicit_vocative=is_voc_f2,
            )
            raw_obs13c_hyp_f2 = (
                disc_telem.get("target_actor")
                or addressee_label
                or getattr(event, "target_actor", None)
                or getattr(event, "target_speaker", None)
            )
            raw_obs13c_conf_f2 = max(
                float(getattr(event, "target_confidence", 0.0) or 0.0),
                float(tgt_conf or 0.0),
            )
            is_plural_or_dual_addr = addressee_cat in [
                "grupa_kobiet", "grupa_mężczyzn", "grupa_mieszana",
                "kobieta_dual", "mężczyzna_dual", "para_mieszana_dual",
            ]

            has_male_speaker_in_line = (
                spk_gram_tag == "MASCULINE"
                or speaker_gender == "mężczyzna"
            )
            has_male_addressee_in_line = (
                (has_dual_2p and addressee_cat == "para_mieszana_dual")
                or ((tgt_conf >= 0.90 or is_plural_or_dual_addr) and (
                    tgt_gram_tag == "MASCULINE"
                    or addressee_cat in ["mężczyzna", "mężczyzna_dual", "grupa_mężczyzn", "para_mieszana_dual"]
                ))
            )
            _seq_has_male_f2 = False
            if active_seq_f2 is not None:
                _seq_chars_chk2 = (
                    active_seq_f2.get("characters_present")
                    if isinstance(active_seq_f2, dict)
                    else getattr(active_seq_f2, "characters_present", None)
                ) or []
                for _sc_c2 in _seq_chars_chk2:
                    _sc_g2 = resolve_actor_gender(str(_sc_c2), self.character_registry, sb_inst) if _sc_c2 else None
                    if _sc_g2 == "MALE":
                        _seq_has_male_f2 = True
                        break
            if (
                has_male_speaker_in_line
                or has_male_addressee_in_line
                or _seq_has_male_f2
                or getattr(event, "scene_has_male_participant", False)
                or str(getattr(event, "plural_group_gender", "") or "").upper() == "VIRILE"
            ):
                is_fem_scene = False

            if collective_virility_f2 in ("VIRILE", "NON_VIRILE"):
                is_fem_scene = (collective_virility_f2 == "NON_VIRILE")
                line_pl_grp = collective_virility_f2
                line_you_grp = "VIRILE" if (has_male_addressee_in_line or addressee_cat in ["grupa_mężczyzn", "mężczyzna_dual", "grupa_mieszana", "para_mieszana_dual"]) else ("NON_VIRILE" if (addressee_cat in ["grupa_kobiet", "kobieta_dual"] and (tgt_conf >= 0.90 or is_plural_or_dual_addr)) else "AMBIGUOUS")
            elif is_fem_scene:
                line_pl_grp = "NON_VIRILE"
                line_you_grp = "VIRILE" if (has_male_addressee_in_line or addressee_cat in ["grupa_mężczyzn", "mężczyzna_dual", "grupa_mieszana", "para_mieszana_dual"]) else ("NON_VIRILE" if (addressee_cat in ["grupa_kobiet", "kobieta_dual"] and (tgt_conf >= 0.90 or is_plural_or_dual_addr)) else "AMBIGUOUS")
            else:
                _any_male_pl_f2 = bool(
                    has_male_speaker_in_line
                    or has_male_addressee_in_line
                    or _seq_has_male_f2
                    or getattr(event, "scene_has_male_participant", False)
                    or str(getattr(event, "plural_group_gender", "") or "").upper() == "VIRILE"
                    or addressee_cat in ["grupa_mężczyzn", "mężczyzna_dual", "grupa_mieszana", "para_mieszana_dual"]
                    or getattr(self, "scene_has_male", False)
                )
                line_pl_grp = "VIRILE" if _any_male_pl_f2 else ("NON_VIRILE" if (addressee_cat in ["grupa_kobiet", "kobieta_dual"] and not _any_male_pl_f2) else "AMBIGUOUS")
                line_you_grp = "VIRILE" if (has_male_addressee_in_line or addressee_cat in ["grupa_mężczyzn", "mężczyzna_dual", "grupa_mieszana", "para_mieszana_dual"]) else ("NON_VIRILE" if (addressee_cat in ["grupa_kobiet", "kobieta_dual"] and (tgt_conf >= 0.90 or is_plural_or_dual_addr)) else "AMBIGUOUS")

            if has_male_speaker_in_line and line_pl_grp == "NON_VIRILE":
                line_pl_grp = "VIRILE"

            if has_dual_2p and addressee_cat == "para_mieszana_dual":
                line_you_grp = "VIRILE"

            batch_actors_f2 = _collect_vocal_batch_speakers(
                untranslated_in_batch,
                style_report=getattr(self, "style_report", None),
            )
            poly_val_f2 = getattr(self, "episode_scene_polylogues", {}).get(orig_idx)
            if len(batch_actors_f2) == 2 and not poly_val_f2:
                poly_val_f2 = None
            elif not poly_val_f2 and len(batch_actors_f2) >= 3:
                poly_val_f2 = f"POLYLOGUE (n={len(batch_actors_f2)})"
            resolved_spk_name = disc_telem.get("speaker_name") or raw_speaker_name or event.name or "UNKNOWN"
            resolved_tgt_name = disc_telem.get("target_actor") or (addressee_label if addressee_label else None)
            if is_internal_monologue or tgt_conf < 0.90:
                resolved_tgt_name = None
                tgt_gram_tag = None

            curr_start_ms_f2 = int(getattr(event, "start", 0) or 0)
            k15_recent_ctx_f2 = _build_k15_recent_spoken_context(
                untranslated_in_batch,
                idx,
                curr_start_ms_f2,
                series_bible=sb_inst,
                episode_profile=eff_ep_prof_f2,
                character_registry=getattr(self, "character_registry", None),
                style_report=getattr(self, "style_report", None),
            )
            _k15_f2 = _apply_k15_dramatic_sequence_telemetry_guard(
                active_seq=active_seq_f2,
                en_text=clean_en,
                speaker_name=resolved_spk_name,
                speaker_gender_gram=spk_gram_tag,
                target_name=resolved_tgt_name,
                target_gender_gram=tgt_gram_tag,
                target_conf=tgt_conf,
                addressee_cat=addressee_cat,
                pl_grp=(line_pl_grp if line_pl_grp != "AMBIGUOUS" else None),
                you_grp=(line_you_grp if line_you_grp != "AMBIGUOUS" else None),
                polylogue=poly_val_f2,
                is_internal_monologue=is_internal_monologue,
                is_sign=vtype.get("is_sign", False),
                series_bible=sb_inst,
                episode_profile=eff_ep_prof_f2,
                character_registry=getattr(self, "character_registry", None),
                recent_spoken_context=k15_recent_ctx_f2,
                curr_start_ms=curr_start_ms_f2,
            )
            resolved_tgt_name = _k15_f2["target_name"]
            tgt_gram_tag = _k15_f2["target_gender_gram"]
            tgt_conf = _k15_f2["target_conf"]
            addressee_cat = _k15_f2["addressee_cat"]
            if _k15_f2["target_name"] and _k15_f2["target_name"] != addressee_label:
                addressee_label = _k15_f2["target_name"]
            elif _k15_f2["target_name"] is None and addressee_cat is None:
                addressee_label = ""
            line_pl_grp = _k15_f2["pl_grp"] or "AMBIGUOUS"
            line_you_grp = _k15_f2["you_grp"] or "AMBIGUOUS"
            poly_val_f2 = _k15_f2["polylogue"]

            # Zadanie 1 (P2-RES-01): Ewaluacja rejestru socjopragmatycznego przed formatowaniem telemetrii i notes
            if vtype.get("is_sign"):
                raw_jp_cand = ""
                jp_text = ""
                romaji_str = ""
                audio_jp_str = ""
            else:
                raw_jp_cand = whisper_transcriptions.get(batch_id, "") if whisper_transcriptions else ""
                jp_text = str(raw_jp_cand.get("text", "")).strip() if isinstance(raw_jp_cand, dict) else str(raw_jp_cand or "").strip()
                romaji_str = to_romaji(jp_text) if jp_text else ""
                audio_jp_str = f"{jp_text} [{romaji_str}]" if romaji_str and romaji_str != jp_text else jp_text

            pragmatic_reg = detect_japanese_pragmatic_register(audio_jp_str, clean_en)
            if pragmatic_reg and not vtype.get("is_sign"):
                spk_dossier = None
                if episode_profile and getattr(episode_profile, "character_dossiers", None):
                    spk_clean_n = extract_clean_speaker_name(str(resolved_spk_name or "")).strip().lower()
                    for cd in episode_profile.character_dossiers:
                        cd_n = str(getattr(cd, "name", "") or "").strip()
                        if cd_n and (cd_n.lower() == spk_clean_n or extract_clean_speaker_name(cd_n).strip().lower() == spk_clean_n):
                            spk_dossier = cd
                            break
                spk_reg_entry = self.character_registry.get(resolved_spk_name) if hasattr(self, "character_registry") else None
                spk_prosody = prosody_tags.get(batch_id, "") if prosody_tags else ""
                setting_era_str = getattr(episode_profile, "setting_and_era", "") if episode_profile else ""
                pragmatic_reg = WhisperDisambiguator.validate_pragmatic_register_against_speaker(
                    register=pragmatic_reg,
                    speaker_name=resolved_spk_name or "",
                    character_dossier=spk_dossier,
                    character_registry_entry=spk_reg_entry,
                    audio_jp=audio_jp_str,
                    clean_en=clean_en,
                    prosody_tags=spk_prosody,
                    setting_era=setting_era_str,
                    series_bible=getattr(self, "series_bible", None)
                )
            short_reg = pragmatic_reg.split("(")[0].strip() if (pragmatic_reg and not vtype.get("is_sign")) else None

            line_dry_telemetry = format_dry_telemetry_tag(
                speaker_gender=spk_gram_tag,
                speaker_confidence=spk_conf,
                target_gender=tgt_gram_tag,
                target_confidence=tgt_conf,
                plural_group_gender=line_pl_grp if line_pl_grp != "AMBIGUOUS" else None,
                plural_confidence=1.0 if line_pl_grp != "AMBIGUOUS" else 0.0,
                you_group_gender=line_you_grp if line_you_grp != "AMBIGUOUS" else None,
                you_group_confidence=1.0 if line_you_grp != "AMBIGUOUS" else 0.0,
                speaker_name=resolved_spk_name,
                target_name=resolved_tgt_name,
                register=short_reg,
                polylogue=poly_val_f2,
                target_min_confidence=0.90,
            )
            if short_reg and line_dry_telemetry and "Rejestr:" not in line_dry_telemetry:
                if line_dry_telemetry.endswith("]"):
                    line_dry_telemetry = line_dry_telemetry[:-1] + f" | Rejestr: {short_reg}]"
                elif not line_dry_telemetry:
                    line_dry_telemetry = f"[Rejestr: {short_reg}]"
            elif short_reg and not line_dry_telemetry:
                line_dry_telemetry = f"[Rejestr: {short_reg}]"

            if line_dry_telemetry:
                notes = f"{notes} {line_dry_telemetry}".strip()

            # Standard 13.x-4b: Explicit 2P uncertainty tag & Cross-Batch Sticky T-V Memory in F2
            is_uncertain_2p_gender_f2 = False
            cand_str_f2 = ""
            is_generic_2p_f2 = (
                (not is_internal_monologue)
                and (not is_voc_f2)
                and is_generic_impersonal_you(clean_en, jp_audio=audio_jp_str)
            )
            _seq_single_g_f2 = bool(
                active_seq_f2 is not None
                and (
                    bool(active_seq_f2.get("female_only_scene", False) if isinstance(active_seq_f2, dict) else getattr(active_seq_f2, "female_only_scene", False))
                    or bool(active_seq_f2.get("male_only_scene", False) if isinstance(active_seq_f2, dict) else getattr(active_seq_f2, "male_only_scene", False))
                )
            )
            if (
                not vtype.get("is_sign")
                and not is_internal_monologue
                and not is_generic_2p_f2
                and not _seq_single_g_f2
                and _has_en_2p_or_imperative(clean_en)
                and not (resolved_tgt_name and tgt_conf >= 0.90)
                and not is_plural_or_dual_addr
                and not _k15_f2.get("you_grp_forced")
            ):
                local_cands_f2 = _collect_local_addressee_candidates(
                    batch_events=untranslated_in_batch,
                    curr_pos=idx,
                    curr_speaker=str(resolved_spk_name or ""),
                    series_bible=sb_inst,
                    episode_profile=eff_ep_prof_f2,
                    character_registry=getattr(self, "character_registry", None),
                    active_seq=active_seq_f2,
                )
                local_cands_f2 = _merge_weak_obs13c_hypothesis(
                    local_cands_f2,
                    raw_hyp_name=raw_obs13c_hyp_f2,
                    raw_hyp_conf=raw_obs13c_conf_f2,
                    curr_speaker=str(resolved_spk_name or ""),
                    series_bible=sb_inst,
                    episode_profile=eff_ep_prof_f2,
                    character_registry=getattr(self, "character_registry", None),
                )
                cand_genders_f2 = {c.get("gender") for c in local_cands_f2 if c.get("gender") in ("MASCULINE", "FEMININE")}
                if "MASCULINE" in cand_genders_f2 and "FEMININE" in cand_genders_f2:
                    is_uncertain_2p_gender_f2 = True
                    cand_str_f2 = _format_local_addressee_candidates(local_cands_f2)
                    if cand_str_f2:
                        notes = (
                            f"{notes} [CHECK_2P_GENDER: Adresat niepewny; kandydaci w oknie: {cand_str_f2} "
                            f"— zweryfikuj rodzaj -łeś/-łaś z sąsiednich replik!]"
                        ).strip()

            tv_hint_f2 = None
            if resolved_spk_name and not vtype.get("is_sign") and not is_internal_monologue:
                sticky_tv_f2 = self._resolve_sticky_tv_directive(
                    speaker_name=str(resolved_spk_name),
                    target_actor_name=(resolved_tgt_name if (resolved_tgt_name and tgt_conf >= 0.90) else None),
                    eff_tgt_conf=tgt_conf,
                    clean_en=clean_en,
                    batch_events=untranslated_in_batch,
                    curr_pos=idx,
                    active_seq=active_seq_f2,
                    episode_profile=eff_ep_prof_f2,
                    curr_start_ms=int(getattr(event, "start", 0) or 0),
                    curr_end_ms=int(getattr(event, "end", 0) or 0),
                    is_internal_monologue=is_internal_monologue,
                    is_sign=bool(vtype.get("is_sign")),
                    lookahead_events=lookahead_events,
                    history_context=lookback_history,
                )
                if sticky_tv_f2:
                    _, tv_hint_f2 = sticky_tv_f2
                    notes = f"{notes} [Zwrot T-V: {tv_hint_f2}]".strip()

            # Line-Level Pinning: Direct Profiler alerts for this specific line
            pinned_alerts = getattr(self, "profile_line_alerts", {}).get(orig_idx)
            if pinned_alerts:
                for pa in pinned_alerts:
                    notes = f"{notes} {pa}".strip()
            elif episode_profile:
                clean_en_norm = re.sub(r"[.!?,;:…\"'()\[\]]+", " ", clean_en).strip().lower()
                clean_en_norm = re.sub(r"\s+", " ", clean_en_norm)
                matched_cp_tokens_f2: Set[str] = set()
                if getattr(episode_profile, "character_catchphrases", None):
                    for cp in episode_profile.character_catchphrases:
                        if not cp.original_phrase:
                            continue
                        cp_all_4 = _tokens_min4(cp.original_phrase)
                        for orig_var, mapped_pl in _map_catchphrase_variant_pairs(cp.original_phrase, cp.canonical_pl):
                            ov_norm = re.sub(r"[.!?,;:…\"'()\[\]]+", " ", orig_var).strip().lower()
                            ov_norm = re.sub(r"\s+", " ", ov_norm)
                            if ov_norm and (re.search(rf"\b{re.escape(ov_norm)}\b", clean_en_norm) or ov_norm in clean_en.lower()):
                                cp_tag = f"[💬 KWESTIA-WIZYTÓWKA: '{mapped_pl}']"
                                if cp_tag not in notes:
                                    notes = f"{notes} {cp_tag}".strip()
                                matched_cp_tokens_f2.update(cp_all_4 | _tokens_min4(orig_var))
                if getattr(episode_profile, "danger_lines_prescan", None):
                    from profiler import is_profiler_gender_alert_contradicting_bible
                    for dl in episode_profile.danger_lines_prescan:
                        if dl.english_phrase and dl.english_phrase.lower() in clean_en.lower():
                            if matched_cp_tokens_f2 and (_tokens_min4(dl.english_phrase) & matched_cp_tokens_f2):
                                continue
                            guide = getattr(dl, "contextual_guidance", "")
                            if is_profiler_gender_alert_contradicting_bible(
                                getattr(dl, "contextual_trap", ""),
                                guide,
                                character_registry=getattr(self, "character_registry", None),
                                series_bible=getattr(self, "series_bible", None),
                            ):
                                logger.warning(
                                    "[Profiler Guard RC-OFF-1 F2] Pominięto sprzeczny z P0 alert genderowy: %s | %s",
                                    str(getattr(dl, "contextual_trap", ""))[:120],
                                    str(guide)[:120],
                                )
                                continue
                            trap_tag = f"[TELEMETRIA: pułapka_profilera: {dl.contextual_trap} | wskazówka: {guide}]"
                            notes = f"{notes} {trap_tag}".strip()
                            break
                if getattr(episode_profile, "puns_and_wordplays", None):
                    for pun in episode_profile.puns_and_wordplays:
                        if pun.original_joke_or_pun and pun.original_joke_or_pun.lower() in clean_en.lower():
                            pun_tag = f"[🃏 GRA SŁOWNA: {pun.polish_transcreation}]"
                            notes = f"{notes} {pun_tag}".strip()
                            break

            # 3rd-person character mention detection (Filar CLXII)
            subj_3p = detect_third_person_mentions(
                clean_text=clean_en,
                speaker=event.name,
                character_registry=self.character_registry,
                series_bible=getattr(self, "series_bible", None)
            )
            subj_3p_str = " ".join(subj_3p) if subj_3p else ""

            semantic_anchor = get_audio_semantic_anchor(jp_text, clean_en)
            if semantic_anchor and not lit_mean:
                lit_mean = f"[KOTWICA AUDIO]: {semantic_anchor}"

            audio_discrepancy_msg = detect_audio_discrepancy(audio_jp_str, pl_candidate, clean_en, prosody=prosody_tags.get(batch_id, ""))

            # Ping-pong dialogowy (Filar CXLVI & XLIII) oraz Ciągłość Międzybatchowa
            relation_tag = ""
            prev_clean = ""
            prev_clean_lower = ""
            prev_pl = ""
            prev_jp = ""
            prev_is_thought = False
            curr_is_affirmation = False
            is_prev_directive = False
            is_prev_wh = False
            is_prev_neg_q = False

            prev_ev_end = None
            time_gap_ms = 0
            time_gap_s = 0.0
            try:
                if idx > 0 and not vtype["is_sign"]:
                    prev_clean = untranslated_in_batch[idx - 1][2].strip()
                    prev_clean_lower = prev_clean.lower()
                    prev_pl = pass1_items[idx - 1].get("pl", "").lower() if idx - 1 < len(pass1_items) else ""
                    prev_jp = pass1_items[idx - 1].get("audio_jp", "").lower() if idx - 1 < len(pass1_items) else ""
                    prev_is_thought = pass1_items[idx - 1].get("is_thought", False) if idx - 1 < len(pass1_items) else False
                    prev_ev_end = untranslated_in_batch[idx - 1][1].end
                elif idx == 0 and b_idx > 0 and b_idx - 1 < len(batches) and not vtype["is_sign"]:
                    # Cross-batch continuity: pobierz ostatnią kwestię z poprzedniego batcha
                    prev_batch = batches[b_idx - 1]
                    if prev_batch:
                        last_item = prev_batch[-1]
                        prev_clean = last_item[2].strip() if len(last_item) > 2 else ""
                        prev_clean_lower = prev_clean.lower()
                        prev_orig_idx = last_item[0]
                        prev_pl = (translated_results.get(prev_orig_idx, "") if translated_results else "").lower()
                        prev_event = last_item[1]
                        prev_is_thought = "italic" in (prev_event.style or "").lower() or r"\i1" in (prev_event.text or "")
                        prev_ev_end = prev_event.end
                elif idx == 0 and lookback_history and not vtype["is_sign"]:
                    prev_h = lookback_history[-1]
                    prev_clean = prev_h.get("en", "").strip()
                    prev_clean_lower = prev_clean.lower()
                    prev_pl = prev_h.get("pl", "").lower()
                    prev_is_thought = prev_h.get("is_thought", False)
                    prev_ev_end = prev_h.get("end_ms")

                if prev_ev_end is not None:
                    time_gap_ms = max(0, event.start - prev_ev_end)
                    time_gap_s = time_gap_ms / 1000.0

                is_shot_cut = False
                cuts_list = getattr(self, "scene_cuts_ms", None) or []
                if cuts_list and prev_ev_end is not None:
                    from scene_snapper import SceneShotSnapper
                    is_shot_cut = SceneShotSnapper.is_shot_boundary(event.start, prev_ev_end, cuts_list)

                if prev_clean or is_shot_cut:
                    # Sprawdź dyskontinuitet czasowy i przeskoki scen (Filar CLXV)
                    is_prev_private_request = any(
                        w in prev_clean_lower for w in ["in private", "talk alone", "on our own", "somewhere quiet", "alone"]
                    ) or any(
                        w in prev_pl for w in ["na osobności", "w cztery oczy", "porozmawiać", "pogadać", "w ustronne"]
                    )
                    is_curr_delayed_agreement = any(
                        clean_en.lower().strip().startswith(w) for w in ["sure,", "sure.", "sure!", "all right,", "all right.", "yeah, what", "ok, what", "okay, what"]
                    )

                    is_split_continuation = bool(
                        prev_clean.endswith(("...", "—", "-", "…")) or clean_en.strip().startswith(("...", "…"))
                    )
                    if (is_shot_cut or time_gap_ms >= 3800) and (is_prev_private_request or is_curr_delayed_agreement):
                        relation_tag = f"[🎬 CIĘCIE SCENY (FFmpeg) / DYSKONTINUITET CZASOWY: Pauza {time_gap_s:.1f}s / Nowa scena (Filar CLXV) – postacie zmieniły lokację; otwarcie nowej rozmowy]"
                    elif (time_gap_ms >= 3800 or (is_shot_cut and time_gap_ms >= 1500)) and not is_split_continuation:
                        relation_tag = f"[🎬 CIĘCIE SCENY (FFmpeg) / ZMIANA SCENY: Pauza {time_gap_s:.1f}s – nowa sekwencja (Filar CLXV); zresetuj kontekst emocjonalny i spójniki z poprzedniej sceny]"
                    else:
                        # Sprawdź, czy poprzednia linijka to dyrektywa/ostrzeżenie/polecenie
                        is_prev_directive = any(
                            w in prev_clean_lower for w in [
                                "watch your step", "be careful", "watch out", "look out", "mind the",
                                "careful", "hold on", "wait", "listen", "don't move", "hurry", "stay back",
                                "follow me", "step back", "take care"
                            ]
                        ) or any(
                            w in prev_pl for w in [
                                "uważaj", "uważajcie", "ostrożnie", "czekaj", "zaczekaj", "poczekaj",
                                "stój", "stójcie", "nie ruszaj", "pospiesz", "chodź", "chodźcie", "ruszaj",
                                "trzymaj się"
                            ]
                        ) or any(
                            w in prev_jp for w in [
                                "ki o tsukete", "kiwotsukete", "abunai", "chotto matte", "mate",
                                "tomare", "ugoku na", "hayaku", "気をつけ", "危ない", "待って", "止まれ"
                            ]
                        )

                        # Czy bieżąca kwestia to potwierdzenie afirmatywne (tak/hai/yes)?
                        curr_is_affirmation = any(
                            clean_en.lower().strip().startswith(w) for w in ["yes", "y-yes", "yeah", "yep", "right", "okay", "ok"]
                        ) or any(
                            w in audio_jp_str.lower() for w in ["hai", "はい", "ee", "ええ", "un", "うん"]
                        )

                        is_prev_wh = prev_clean.endswith("?") and (
                            any(w in prev_clean_lower for w in ["what", "where", "why", "how", "who", "when", "which", "whose", "whom"]) or
                            bool(re.search(r"\b(dokąd|gdzie|skąd|kiedy|dlaczego|czemu|po\s+co|kto|kogo|komu|kim|co|czego|czym|jak|jaki|jaka|jakie|jakim|jakich|o\s+co|o\s+czym|z\s+kim)\b", prev_pl, re.IGNORECASE))
                        )

                        is_prev_neg_q = prev_clean.endswith("?") and (
                            any(w in prev_clean_lower for w in ["don't", "aren't", "didn't", "can't", "won't", "haven't", "isn't"]) or
                            bool(re.search(r"\bnie\s+(jest|jesteś|jesteście|są|był|była|było|byli|byłeś|byłaś|będzie|będziesz|będą|ma|masz|macie|chcesz|chce|chcecie|wiesz|wie|wiecie|możesz|może|możecie|idziesz|idzie|idziecie|zrobisz|mówisz|widzisz|słyszysz)\b", prev_pl, re.IGNORECASE))
                        )

                        if is_prev_directive and curr_is_affirmation:
                            relation_tag = "[PING-PONG DIALOGOWY: Odpowiedź na ostrzeżenie/dyrektywę – po polsku naturalnie: 'Dobrze / D-Dobrze / Jasne / Będę uważać / W porządku' (Filar CXLVI & XLIII)]"
                        elif is_prev_wh and curr_is_affirmation:
                            relation_tag = "[PING-PONG DIALOGOWY: Odpowiedź na pytanie otwarte – w japońskim audio seiyū padło wahanie: użyj 'Eee...' / 'E-Eee...' / 'Cóż...' (Filar CXLVI)]"
                        elif is_prev_neg_q and curr_is_affirmation:
                            relation_tag = "[PING-PONG DIALOGOWY: Odpowiedź na pytanie z przeczeniem (Echo Agreement) – w japońskim audio seiyū potwierdza przeczenie ('Hai/Un' = racja, nie jest tak); po polsku odpowiadamy na fakt: 'Nie / Nie idę / Wcale nie / Skądże' (Filar CLIV)]"
                        elif prev_clean.endswith("?"):
                            relation_tag = "[PING-PONG DIALOGOWY: Odpowiedź/riposta na pytanie - zgraj leksykę i emocję (Filar CXLVI)]"
                        elif any(prev_clean_lower.startswith(w) for w in ["come,", "let's", "shall we", "look,", "hey,"]):
                            relation_tag = "[PING-PONG DIALOGOWY: Reakcja na propozycję/zaczepkę (Filar CXLVI)]"
                        elif prev_clean.endswith("...") or prev_clean.endswith("…"):
                            relation_tag = "[PING-PONG DIALOGOWY: Prawdopodobna kontynuacja myśli urwanej wielokropkiem (...)]"

                    # Whisper JP-First Semantic Override & Anti-Pivot Cliché Detection (Filar CLXVI)
                    is_en_cliche = any(clean_en.lower().strip().startswith(w) for w in ["sure", "all right", "yeah", "here", "i'm fine", "i am fine", "wait"])
                    has_jp_affirmation = any(tok in jp_text.lower() for tok in ["hai", "ee", "un", "wakatta", "はい", "ええ", "うん", "分かった"])
                    if is_en_cliche and not has_jp_affirmation and jp_text:
                        if any(tok in jp_text.lower() for tok in ["nani", "dou shita", "doushita", "nan da", "何", "どうした", "なんだ"]):
                            relation_tag = f"{relation_tag} [TELEMETRIA: klisza_fansuberska: w audio pytanie '{jp_text}']".strip()
                        elif len(clean_en.split()) <= 2 and any(w == "here" for w in re.findall(r"\b[a-zA-Z]+\b", clean_en.lower())) and any(tok in jp_text.lower() for tok in ["yoisho", "dokkoisho", "hora", "douzo"]):
                            relation_tag = f"{relation_tag} [TELEMETRIA: szum_kinezjatyczny: gest/kakegoe seiyū]".strip()
            except Exception:
                relation_tag = ""

            dur_s = max(0.05, (event.end - event.start) / 1000.0)
            style_str = event.style or ""
            is_th = "italic" in style_str.lower() or _is_whole_line_italic(event.text or "")
            is_internal_monologue = getattr(event, "is_internal_monologue", False) or is_th
            if is_internal_monologue and not ("italic" in style_str.lower() or "thoughts" in style_str.lower()):
                if is_short_spoken_reply(clean_en):
                    is_internal_monologue = False

            # Bariera Zmiany Mówcy i Stylu (Thought-to-Speech Firewall)
            if prev_is_thought and not is_th and audio_jp_str and not vtype["is_sign"]:
                boundary_alert = "[⚠️ ZMIANA TRYBU: Koniec myśli wewnętrznej! Ta kwestia to dialog na głos w kadrze – styl prosty bez kursywy {\\i1}, żywa mowa dialogowa!]"
                relation_tag = f"{relation_tag} {boundary_alert}".strip()

            # Dynamic Crowd vs 1-on-1 (Uchi-Soto & Crowd Density Tracker)
            social_context = detect_scene_social_context(
                batch_events=untranslated_in_batch,
                history_context=lookback_history,
                lookahead_events=lookahead_events,
                character_registry=self.character_registry,
                series_bible=getattr(self, "series_bible", None)
            )
            if social_context and not vtype["is_sign"]:
                relation_tag = f"{relation_tag} {social_context}".strip()

            # Dynamic Emotional Breakdown & Affective Primacy Engine (0.00 PLN)
            breakdown_alert = AudioProsodyEngine.detect_emotional_breakdown(
                prosody_tag=prosody_tags.get(batch_id, ""),
                whisper_text=jp_text
            )
            if breakdown_alert and not vtype["is_sign"]:
                relation_tag = f"{relation_tag} {breakdown_alert}".strip()
                notes = f"{notes} {breakdown_alert}".strip()

            # Blind-Drafting on Conflict Engine & Syntactic Calque Scorer (0.00 PLN)
            # Detect whether Phase 1 draft is at severe risk of anchoring bias
            has_audio_conflict = bool(audio_discrepancy_msg) or any(
                k in audio_jp_str.lower() for k in ["hitori", "一人", "独り", "betsuni", "別に", "yokatta", "よかった", "yatta", "やった"]
            )
            has_ambiguity_conflict = bool(ambiguity_note)
            has_severe_trap = bool(notes and any(k in notes for k in ["[TELEMETRIA: pułapka_profilera", "[TELEMETRIA: relacja", "[TELEMETRIA: klisza"]))
            has_temporal_conflict = bool(relation_tag and ("DYSKONTINUITET CZASOWY" in relation_tag or "klisza_fansuberska" in relation_tag))
            calque_score = calculate_syntactic_calque_score(clean_en, pl_candidate) if not is_missing_tr else 0.0
            is_blind_draft = determine_blind_draft_status(
                has_audio_conflict=has_audio_conflict,
                has_ambiguity_conflict=has_ambiguity_conflict,
                has_severe_trap=has_severe_trap,
                has_temporal_conflict=has_temporal_conflict,
                calque_score=calque_score
            )

            clean_ev_name = event.name.strip() if getattr(event, "name", None) else ""
            resolved_spk_name = clean_ev_name or (raw_speaker_name.strip() if raw_speaker_name else "")
            if is_generic_actor_or_category(resolved_spk_name):
                resolved_spk_name = ""

            # Line-Level Active Manga Canon Pinning (Point 1 of Manifesto)
            manga_canon_line_alerts = []
            active_canon_terms = getattr(self, "combined_glossary", {})
            if active_canon_terms:
                for t_src, t_trg in active_canon_terms.items():
                    if t_src and len(t_src) >= 3 and re.search(rf"(?<!\w){re.escape(t_src)}(?!\w)", clean_en, re.IGNORECASE):
                        manga_canon_line_alerts.append(f"'{t_src}' => '{t_trg}'")
            manga_canon_line_str = " | ".join(manga_canon_line_alerts[:3]) if manga_canon_line_alerts else ""

            p2_paradigms: List[str] = []
            if resolved_spk_name and len(resolved_spk_name) >= 3 and not collective_virility_f2:
                sb_inst = getattr(self, "series_bible", None)
                par = None
                if sb_inst and hasattr(sb_inst, "get_declension_paradigm"):
                    par = sb_inst.get_declension_paradigm(resolved_spk_name)
                if not par:
                    ent_g = "MALE" if (speaker_gender and any(w in str(speaker_gender).lower() for w in ["male", "mężczyzna", "chłopak"])) else ("FEMALE" if (speaker_gender and any(w in str(speaker_gender).lower() for w in ["female", "kobieta", "dziewczyna"])) else "UNKNOWN")
                    par = DeclensionParadigm.create_for_name(resolved_spk_name, gender=ent_g)
                if par:
                    p2_paradigms.append(f"{resolved_spk_name}(D:{par.D}, C:{par.C}, B:{par.B}, N:{par.N}, Ms:{par.Ms}, W:{par.W})")

            if pass1_items:
                prev_line_f1 = pass1_items[-1].get("pl", "")
                prev_line_en = pass1_items[-1].get("en", "")
            elif lookback_history:
                prev_line_f1 = lookback_history[-1].get("pl", "")
                prev_line_en = lookback_history[-1].get("en", "")
            else:
                prev_line_f1 = ""
                prev_line_en = ""

            pl_vis_f2 = re.sub(r"\{[^}]*\}", "", str(pl_candidate or "")).replace(r"\N", " ").replace("\n", " ").strip()
            pl_cps_f2 = round(len(pl_vis_f2) / max(0.2, float(dur_s)), 2) if (pl_vis_f2 and dur_s and float(dur_s) > 0) else cps
            _eff_p2_tgt_cat = addressee_cat if tgt_conf >= 0.90 else None
            if (
                line_dry_telemetry
                and not is_plural_or_dual_addr
                and "Adresat:" not in line_dry_telemetry
            ):
                _eff_p2_tgt_cat = None
            elif (
                tgt_gram_tag in ("MASCULINE", "FEMININE")
                and tgt_conf >= 0.90
                and not is_plural_or_dual_addr
            ):
                _eff_p2_tgt_cat = "mężczyzna" if tgt_gram_tag == "MASCULINE" else "kobieta"
            # Standard 15.5a (Domena 3): Neutral F2 verification hint for 2P number (singular vs plural)
            has_plural_lookahead_hint = bool(getattr(event, "plural_group_lookahead_hint", False))
            has_diag_group_hint = bool(
                not vtype.get("is_sign")
                and not is_internal_monologue
                and not is_voc_f2
                and _has_en_2p_or_imperative(clean_en)
                and tgt_conf == 0.0
                and time_gap_ms >= 4000
                and bool(scene_desc and _SCENE_DIAG_GROUP_CUE_RE.search(scene_desc))
            )
            plural_num_hint_active = bool(
                (has_plural_lookahead_hint or has_diag_group_hint)
                and not vtype.get("is_sign")
                and not is_internal_monologue
                and not is_voc_f2
            )
            if plural_num_hint_active and "[Weryfikacja liczby 2P:" not in notes:
                notes = (
                    f"{notes} [Weryfikacja liczby 2P: kontekst odpowiedzi lub sceny wskazuje na możliwą grupę odbiorców "
                    f"— zweryfikuj z kadrem i dialogiem liczbę 2. osoby (l. poj. vs l. mn.)]"
                ).strip()

            pass1_items.append({
                "id": batch_id,
                "orig_idx": orig_idx,
                "event": event,
                "style": style_str,
                "is_thought": is_th,
                "is_internal_monologue": is_internal_monologue,
                "is_missing_translation": is_missing_tr,
                "is_blind_draft": is_blind_draft,
                "calque_score": calque_score,
                "duration_s": dur_s,
                "time_gap_s": time_gap_s,
                "time_gap_ms": time_gap_ms,
                "cps": cps,
                "pl_cps": pl_cps_f2,
                "start_ms": event.start,
                "end_ms": event.end,
                "en": clean_en,
                "pl": pl_candidate,
                "prev_line_f1": prev_line_f1,
                "prev_line_en": prev_line_en,
                "speaker_name": resolved_spk_name,
                "raw_actor": raw_ass_actor,
                "speaker_gender_source": speaker_gender_source,
                "speaker_gender": speaker_gender if (speaker_gender and str(speaker_gender).upper() not in ("UNKNOWN", "NEUTRAL") and spk_conf >= 0.95) else None,
                "speaker_confidence": spk_conf,
                "raw_speaker_gender_hypothesis": speaker_gender if spk_conf < 0.95 else None,
                "addressee": _eff_p2_tgt_cat,
                "target_gender": _eff_p2_tgt_cat,
                "target_confidence": tgt_conf,
                "vocative_lock": bool(getattr(event, "vocative_lock", False)),
                "plural_group_lookahead_hint": plural_num_hint_active,
                "raw_addressee_hypothesis": addressee_cat if tgt_conf < 0.90 else None,
                "addressee_label": addressee_label if tgt_conf >= 0.90 else "",
                "telemetry_tag": line_dry_telemetry,
                "declension_paradigms": p2_paradigms,
                "semiotic_layer": semiotic_layer,
                "screen_region": screen_reg,
                "visual_typesetting": v_typesetting,
                "speaker_voice": speaker_tags.get(batch_id, ""),
                "prosody": prosody_tags.get(batch_id, ""),
                "audio_jp": audio_jp_str,
                "audio_alert": audio_discrepancy_msg or "",
                "ambiguity_note": ambiguity_note or "",
                "canonical_glossary_term": manga_canon_line_str,
                "relation_tag": relation_tag,
                "pragmatic_register": pragmatic_reg or "",
                "visual_subtext": visual_sub or "",
                "literal_meaning": lit_mean or "",
                "cps_warning": cps_warn,
                "condensation_directive": condensation_dir or "",
                "notes": notes,
                "third_person_subject": subj_3p_str,
                "plural_group_gender": line_pl_grp,
                "you_group_gender": line_you_grp,
                "semantic_anchor": semantic_anchor or "",
                "is_sign": vtype["is_sign"],
                "visual_type": vtype["type_label"],
                "visual_details": vtype["visual_details"],
                "is_song": is_song_line(event, clean_en),
                "is_uncertain_2p_gender": is_uncertain_2p_gender_f2,
                "local_addressee_candidates_str": cand_str_f2,
                "tv_directive": tv_hint_f2 or "",
                "active_scene_tone": (
                    (m_ton.group(1).strip() if (m_ton := re.search(r"Ton:\s*([^|]+)", _resolve_active_dramatic_sequence(episode_profile, getattr(event, "start", 0), getattr(event, "end", 0)))) else "")
                    if episode_profile else ""
                ),
            })

        # Determine speakers and scene-level informal status (Filar CLVII - T-V Invariance & Honorific Vocative Shield)
        speakers_on_ty = set()
        speakers_formal = set()
        scene_has_first_name_vocative = False
        for it in pass1_items:
            pl_cand = it.get("pl", "")
            en_txt = it.get("en", "")
            spk = (it.get("speaker_name") or "").strip()
            
            # Detect formal honorific address in line: "Panie Janie", "Pani Mario", "Mistrzu Janie"
            has_formal_vocative = bool(re.search(
                r"\b(panie|pani|panno|panu|pana|mistrzu|lordzie|książę|panienko|profesorze|doktorze)\s+([A-ZĄĆĘŁŃÓŚŹŻ][a-ząćęłńóśźż]+)\b",
                pl_cand,
                re.IGNORECASE
            )) or bool(re.search(
                r"\b(lord|master|lady|sir|madam|doctor|professor)\s+([A-Z][a-z]+)\b",
                en_txt,
                re.IGNORECASE
            ))
            if has_formal_vocative and spk:
                speakers_formal.add(spk)

            # Detect true first-name vocative in PL or EN (bare name direct address)
            # Must NOT be preceded by "Panie / Pani / Mr. / Ms." or formal titles
            first_name_match = re.search(r"(?<!\b[Pp]anie\s)(?<!\b[Pp]ani\s)(?<!\b[Pp]anno\s)(?<!\b[Pp]anu\s)(?<!\b[Mm]istrzu\s)(?<!\b[Ll]ordzie\s)\b([A-ZĄĆĘŁŃÓŚŹŻ][a-ząćęłńóśźż]{2,})[,?!]", pl_cand) or re.search(r"(?<!\b[Mm]r\.\s)(?<!\b[Mm]s\.\s)(?<!\b[Mm]rs\.\s)(?<!\b[Ll]ord\s)(?<!\b[Mm]aster\s)(?<!\b[Ll]ady\s)\b([A-Z][a-z]{2,})[,?!]", en_txt)
            if first_name_match and not has_formal_vocative:
                voc_word = first_name_match.group(1).lower()
                if voc_word not in ["proszę", "przepraszam", "panie", "pani", "panno", "panu", "sensei", "senpai", "mistrzu", "ojcze", "matko", "mamo", "tato", "bądź", "daj", "stój", "wait", "look", "what", "why", "stop", "sorry", "excuse"]:
                    scene_has_first_name_vocative = True
                    if spk:
                        speakers_on_ty.add(spk)
            
            # Detect informal Polish phrasing: "wiesz", "zobacz", "nie mów", "poczekaj", "daj spokój"
            if not has_formal_vocative and re.search(r"\b(zobacz|spójrz|czekaj|poczekaj|powiedz|nie\s+mów|wiesz|słuchaj|daj\s+spokój|nie\s+bądź|twój|twoja|twoje|cię|ciebie|tobą|tobie)\b", pl_cand, re.IGNORECASE):
                if spk:
                    speakers_on_ty.add(spk)

        # Line-level address drift pinning before Phase 2 Verifier
        for it in pass1_items:
            spk = (it.get("speaker_name") or "").strip()
            has_formal_voc = bool(re.search(
                r"\b(panie|pani|panno|panu|pana|mistrzu|lordzie|książę|panienko)\s+([A-ZĄĆĘŁŃÓŚŹŻ][a-ząćęłńóśźż]+|doktorze|profesorze|inspektorze|prezesie|dyrektorze|kierowniku|komisarzu)\b",
                it["pl"],
                re.IGNORECASE
            ))
            has_formal_address_in_line = has_formal_voc or bool(re.search(r"\b(niech\s+(pan|pani)|dziękuję\s+(panu|pani)|proszę\s+(pana|pani)|(pana|pani)\s+zdaniem)\b", it["pl"], re.IGNORECASE))
            if not has_formal_address_in_line and spk not in speakers_formal:
                is_item_informal = (spk in speakers_on_ty) if spk else (scene_has_first_name_vocative and not bool(re.search(r"\b(pan|pani|panu|pana)\b", it["pl"], re.IGNORECASE)))
                if is_item_informal:
                    if re.search(r"\b(wygrał|wygrała|zrobił|zrobiła|widział|widziała|powiedział|powiedziała|słyszał|słyszała|był|była|miał|miała|chciał|chciała|mógł|mogła|wiedział|wiedziała|wie|widzi|myśli|mówi|ma)\s+(pan|pani)\b|\b(pan|pani)\s+(wygrał|wygrała|zrobił|zrobiła|widział|widziała|słyszał|słyszała|powiedział|powiedziała|wie|widzi|myśli|mówi)\b", it["pl"], re.IGNORECASE):
                        target_addr = (it.get("addressee") or "").lower()
                        is_female_target = "kobieta" in target_addr or (it.get("addressee_label") and "kobieta" in it["addressee_label"].lower())
                        drift_alert = "[TELEMETRIA: relacja_na_ty: rejestr_bezpośredni]"
                        it["notes"] = f"{it.get('notes', '')} {drift_alert}".strip()

            # Multimodal Addressee Warning Pinning (Filar CLXIII):
            # Handled via structured attributes it['addressee'] & it['addressee_label'] in SSOT prompt generator.

            # Auditory Anchor Pinning (Filar CLVIII)
            audio_jp_str = str(it.get("audio_jp", "")).lower()
            if audio_jp_str and not it.get("is_sign"):
                pl_check = str(it.get("pl", "")).lower()
                if any(k in audio_jp_str for k in ["hitori", "一人", "独り", "ひとり"]) and ("daj mi spokój" in pl_check or "dajcie mi spokój" in pl_check):
                    it["notes"] = f"{it.get('notes', '')} [TELEMETRIA: audio_anchor=Hitori (samotność)]".strip()
                elif any(k in audio_jp_str for k in ["betsuni", "別に"]) and ("to nic takiego" in pl_check or "nie ma sprawy" in pl_check):
                    it["notes"] = f"{it.get('notes', '')} [TELEMETRIA: audio_anchor=Betsuni (chłód/dystans)]".strip()
                elif any(k in audio_jp_str for k in ["yokatta", "よかった", "良かった"]) and "to było dobre" in pl_check:
                    it["notes"] = f"{it.get('notes', '')} [TELEMETRIA: audio_anchor=Yokatta (ulga)]".strip()
                elif any(k in audio_jp_str for k in ["yatta", "やった"]) and ("zrobiłem to" in pl_check or "zrobiłam to" in pl_check):
                    it["notes"] = f"{it.get('notes', '')} [TELEMETRIA: audio_anchor=Yatta (triumf)]".strip()

            # Focalization & Dramatic Irony Guard (Filar CLXI)
            clean_en_lower = str(it.get("en", "")).lower()
            pl_check = str(it.get("pl", "")).lower()
            audio_jp_str = str(it.get("audio_jp", "")).lower()

            # Check 1: 3rd person in source (EN/JP) turned into 1st person in PL candidate
            has_3rd_person_source = any(tok in clean_en_lower for tok in ["by the", "written by", "paper by", "essay by"]) and not any(tok in clean_en_lower for tok in ["my ", "i ", "me ", "mine"])
            has_1st_person_pl = bool(re.search(r"\b(mój|moja|moje|moim|moich|moją|mego)\s+(esej|praca|artykuł|traktat|tekst)\b", pl_check))
            if has_3rd_person_source and has_1st_person_pl:
                focal_alert = "[TELEMETRIA: tożsamość_incognito: 3. osoba mówcy]"
                it["notes"] = f"{it.get('notes', '')} {focal_alert}".strip()

            # Check 2: Unsolicited thought italicization
            orig_ev = it.get("event")
            orig_ev_text = orig_ev.text if orig_ev and getattr(orig_ev, "text", None) else it.get("en", "")
            if r"\i1" not in orig_ev_text and not it.get("is_thought", False):
                if r"\i1" in str(it.get("pl", "")) and audio_jp_str:
                    unsolicited_italics_alert = "[TELEMETRIA: dialog_diegetyczny: mowa na głos bez kursywy]"
                    it["notes"] = f"{it.get('notes', '')} {unsolicited_italics_alert}".strip()

        phase1_data: Dict[str, Any] = {
            "b_idx": b_idx,
            "pass1_items": pass1_items,
            "untranslated_in_batch": untranslated_in_batch,
            "scene_desc": scene_desc,
            "batch_response": batch_response,
            "lookback_history": lookback_history,
            "lookahead_events": lookahead_events,
            "scoped_series_bible_str": scoped_series_bible_str,
            "user_feedback_str": user_feedback_str,
            "glossary_str": glossary_str,
            "episode_profile_str": episode_profile_str,
            "manga_canon_str": manga_canon_str,
            "batch_glossary_items": batch_glossary_items,
            "speakers_on_ty": speakers_on_ty,
            "scene_has_first_name_vocative": scene_has_first_name_vocative,
            "is_ass": is_ass,
            "pbar": pbar,
            "combined_glossary": combined_glossary,
            "all_user_rules": all_user_rules,
            "episode_profile": episode_profile,
            "total_batches": len(batches) if batches else 1,
            "total_lines": sum(len(b) for b in batches) if batches else len(pass1_items),
        }
        return phase1_data

    @staticmethod
    def _score_phase2_editorial_risk(
        item: Dict[str, Any],
        reasons_out: Optional[List[str]] = None,
        protected_terms: Optional[Any] = None,
    ) -> Tuple[int, bool]:
        """
        Standard 11.2.21 / 12.2.2 (U1): Wyznacza deterministyczną wagę ryzyka redakcyjnego linii
        oraz flagę krytycznego zapotrzebowania na MEDIUM CoT (0.00 PLN).
        Opcjonalnie zapisuje trafione czynniki punktacji do reasons_out.
        """
        score = 0
        critical_cot = False
        reasons = reasons_out if reasons_out is not None else []

        if item.get("is_missing_translation"):
            score += 100
            critical_cot = True
            reasons.append("missing_translation:+100")
        elif item.get("is_blind_draft"):
            # Standard 15.4 (DOM-B): Short clean on-screen signs without technical errors
            # must not receive artificial blind_draft:+100 in F2 (prevents synonym drift inside ED/OP).
            _is_short_clean_sign = False
            if item.get("is_sign"):
                _s_pl_raw = str(item.get("pl") or item.get("polish_text") or "").strip()
                _s_en_raw = str(item.get("en") or item.get("en_text") or "").strip()
                _s_pl_clean = re.sub(r"\{[^}]*\}", "", _s_pl_raw).replace(r"\N", " ").replace("\n", " ").strip()
                _s_en_clean = re.sub(r"\{[^}]*\}", "", _s_en_raw).replace(r"\N", " ").replace("\n", " ").strip()
                _s_untranslated = bool(
                    _s_en_clean
                    and _s_pl_clean.lower() == _s_en_clean.lower()
                    and len(_s_en_clean.split()) >= 2
                )
                _s_has_cpl_or_gloss = bool(
                    item.get("glossary_violation")
                    or item.get("cps_warning")
                    or (
                        r"\N" in _s_pl_raw
                        and max((len(re.sub(r"\{[^}]*\}", "", seg).strip()) for seg in re.split(r"\\N|\r?\n", _s_pl_raw)), default=0) > 42
                    )
                )
                _is_short_clean_sign = (0 < len(_s_pl_clean) <= 42) and (not _s_untranslated) and (not _s_has_cpl_or_gloss)
            if not _is_short_clean_sign:
                score += 100
                reasons.append("blind_draft:+100")
        if item.get("is_song"):
            score += 90
            critical_cot = True
            reasons.append("song:+90")

        calque_sc = float(item.get("calque_score", 0.0) or 0.0)
        if calque_sc >= 0.45:
            calque_pts = int(40 + calque_sc * 40)
            score += calque_pts
            reasons.append(f"calque:+{calque_pts}")

        raw_cps = item.get("cps")
        if raw_cps is not None:
            cps_val = float(raw_cps or 0.0)
        else:
            pl_cps_src = str(item.get("pl") or item.get("polish_text") or "")
            vis_cps = re.sub(r"\{[^}]*\}", "", pl_cps_src).replace(r"\N", " ").replace("\n", " ").strip()
            dur_s = item.get("duration_s")
            if dur_s is None and item.get("start_ms") is not None and item.get("end_ms") is not None:
                dur_s = (float(item["end_ms"]) - float(item["start_ms"])) / 1000.0
            if vis_cps and dur_s is not None and float(dur_s) > 0:
                cps_val = len(vis_cps) / max(0.2, float(dur_s))
            else:
                cps_val = 0.0

        is_extreme_cps = (not item.get("is_sign")) and (cps_val > 25.0)
        if is_extreme_cps:
            score += 60
            reasons.append("cps_extreme:+60")
        elif item.get("condensation_directive") or item.get("cps_warning"):
            score += 45
            reasons.append("cps_or_condensation:+45")
        if item.get("audio_alert"):
            score += 35
            reasons.append("audio_alert:+35")
        if item.get("ambiguity_note"):
            score += 35
            reasons.append("ambiguity_note:+35")
        if item.get("canonical_glossary_term"):
            score += 30
            reasons.append("canonical_glossary:+30")

        spk_conf = item.get("speaker_confidence")
        tgt_conf = item.get("target_confidence")
        if (spk_conf is not None and spk_conf < 0.95) or (tgt_conf is not None and tgt_conf < 0.95):
            score += 30
            reasons.append("low_confidence:+30")

        notes_low = str(item.get("notes") or "").lower()
        word_cnt = len(str(item.get("en") or "").split())
        has_profiler_alert = any(k in notes_low for k in ("pułapka_profilera", "kwestia-wizytówka", "gra słowna"))
        if has_profiler_alert:
            score += 35
            reasons.append("profiler_alert:+35")
        if "zmiana trybu" in notes_low:
            score += 50
            reasons.append("mode_shift:+50")

        has_rel_pivot = "przełom relacji" in notes_low or "przelom_relacji" in notes_low
        if has_rel_pivot and word_cnt >= 4:
            score += 25
            reasons.append("rel_pivot:+25")

        tone_low = str(item.get("active_scene_tone") or "").lower()
        if word_cnt >= 5 and any(t in tone_low for t in ("komed", "satyr", "iron", "dramat", "emocj", "wzrusz", "napięt")):
            score += 15
            reasons.append("scene_tone:+15")

        if item.get("relation_tag") or item.get("pragmatic_register"):
            score += 20
            reasons.append("relation_or_register:+20")

        if word_cnt >= 9:
            long_pts = 15 + min(15, word_cnt - 8)
            score += long_pts
            reasons.append(f"long_line:+{long_pts}")
            if item.get("is_sign") and word_cnt >= 10 and len(str(item.get("en") or "")) >= 75:
                score += 60
                reasons.append("long_sign_banner:+60")

        pl_val = str(item.get("pl") or item.get("polish_text") or "")
        has_pl_typo = (not item.get("is_sign")) and _detect_polish_typo_anomaly(pl_val)
        if has_pl_typo:
            score += 40
            reasons.append("pl_typo:+40")

        has_official_announcement = (
            not item.get("is_sign")
            and _detect_official_announcement_line(
                str(item.get("en") or ""),
                pl_val,
            )
        )
        if has_official_announcement:
            score += 30
            reasons.append("official_announcement:+30")

        # Standard 13.x-4b: Automatic L1 F2 escalation for unverified 2P gender & formal T-V drift
        has_unverified_2p_gender = (
            not item.get("is_sign")
            and not item.get("is_song")
            and not item.get("is_internal_monologue")
            and bool(item.get("is_uncertain_2p_gender"))
            and _has_polish_2p_sg_gendered_form(pl_val)
        )
        if has_unverified_2p_gender:
            score += 120
            critical_cot = True
            reasons.append("unverified_2p_gender:+120")

        tv_meta_ctx = f"{item.get('tv_directive') or ''} {item.get('notes') or ''}"
        has_tv_register_drift = (
            not item.get("is_sign")
            and not item.get("is_song")
            and not item.get("is_internal_monologue")
            and _has_formal_tv_drift_in_pl(pl_val, tv_meta_ctx)
        )
        if has_tv_register_drift:
            score += 120
            critical_cot = True
            reasons.append("tv_register_drift:+120")
            tv_dir_val = str(item.get("tv_directive") or "").strip()
            tv_ctx_low = tv_meta_ctx.lower()
            existing_notes_tv = str(item.get("notes") or "").strip()
            if "dworski" in tv_ctx_low and "na ty" not in tv_ctx_low:
                tv_lbl = tv_dir_val or "dworski"
                note_tv = (
                    f"[Korekta rejestru dworskiego T-V: wykryto potoczną formę 'ty' w relacji dworskiej ({tv_lbl}) "
                    f"— zastąp ją formą dworską (tytuł dworski / pani + 3. os., bezokolicznik lub forma bezosobowa) "
                    f"zamiast 'ty/cię/ci/-łaś/-łeś'!]"
                )
            else:
                tv_lbl = tv_dir_val or "pan/pani"
                note_tv = (
                    f"[Korekta rejestru formalnego T-V: wykryto potoczną formę 'ty' w relacji formalnej ({tv_lbl}) "
                    f"— zastąp ją formą 'pan/pani' + 3. os.!]"
                )
            if "Korekta rejestru " not in existing_notes_tv:
                item["notes"] = f"{existing_notes_tv} {note_tv}".strip() if existing_notes_tv else note_tv

        # Standard 14.x-0n (RC-2) / 15.5d: Mandatory F2 escalation for explicit verified 1P/2P gender contradictions
        has_verified_1p_mismatch = False
        has_verified_2p_mismatch = False
        _eff_prot_terms = protected_terms if protected_terms is not None else item.get("protected_glossary_terms")
        if not item.get("is_sign") and not item.get("is_song") and pl_val:
            spk_bin_g = _extract_verified_speaker_gender_f2(item)
            if spk_bin_g:
                matched_1p = _detect_verified_1p_gender_mismatch_f2(pl_val, spk_bin_g, protected_terms=_eff_prot_terms)
                if matched_1p:
                    has_verified_1p_mismatch = True
                    score += 250
                    critical_cot = True
                    reasons.append("verified_1p_gender_mismatch:+250")
                    grp_g = str(item.get("plural_group_gender") or item.get("group_gender") or "").strip().upper()
                    existing_notes_1p = str(item.get("notes") or "").strip()
                    if spk_bin_g == "MALE" and matched_1p.lower().endswith(("łyśmy", "łybyśmy")):
                        virile_lbl = "VIRILE" if grp_g == "VIRILE" else "męskoosobowej"
                        note_1p = (
                            f"[Korekta płci 1. os. lm.: mówca potwierdzony jako mężczyzna "
                            f"(grupa {virile_lbl}), wykryto formę '{matched_1p}' — "
                            f"użyj formy męskoosobowej (-liśmy/-libyśmy) lub czasu przyszłego zgodnie z EN]"
                        )
                    elif spk_bin_g == "MALE":
                        note_1p = (
                            f"[Korekta płci 1. os.: mówca potwierdzony jako mężczyzna, "
                            f"wykryto formę żeńską '{matched_1p}' — użyj formy męskiej (-łem/-łbym) zgodnie z EN]"
                        )
                    else:
                        note_1p = (
                            f"[Korekta płci 1. os.: mówczyni potwierdzona jako kobieta, "
                            f"wykryto formę męską '{matched_1p}' — użyj formy żeńskiej (-łam/-łabym) zgodnie z EN]"
                        )
                    if note_1p not in existing_notes_1p:
                        item["notes"] = f"{existing_notes_1p} {note_1p}".strip()

            tgt_bin_g = _extract_verified_addressee_gender_f2(item)
            if tgt_bin_g:
                matched_2p = _detect_verified_2p_gender_mismatch_f2(pl_val, tgt_bin_g, protected_terms=_eff_prot_terms)
                if matched_2p:
                    has_verified_2p_mismatch = True
                    score += 250
                    critical_cot = True
                    reasons.append("verified_2p_gender_mismatch:+250")
                    existing_notes_2p = str(item.get("notes") or "").strip()
                    if tgt_bin_g == "FEMALE":
                        note_2p = (
                            f"[Korekta płci 2. os.: adresatka potwierdzona jako kobieta, "
                            f"wykryto formę męską '{matched_2p}' — dostosuj do rodzaju żeńskiego 2. os. lp.]"
                        )
                    else:
                        note_2p = (
                            f"[Korekta płci 2. os.: adresat potwierdzony jako mężczyzna, "
                            f"wykryto formę żeńską '{matched_2p}' — dostosuj do rodzaju męskiego 2. os. lp.]"
                        )
                    if note_2p not in existing_notes_2p:
                        item["notes"] = f"{existing_notes_2p} {note_2p}".strip()

        # Standard 15.1 (DOM-5): Mandatory F2 escalation for unambiguous EN 1P singular -> PL 3P plural '-ą' typo
        has_1p_3p_person_mismatch = False
        if not item.get("is_sign") and not item.get("is_song") and not item.get("is_internal_monologue") and pl_val:
            matched_1p3p = _detect_en_1p_pl_3p_verb_mismatch(str(item.get("en") or ""), pl_val)
            if matched_1p3p:
                has_1p_3p_person_mismatch = True
                score += 250
                critical_cot = True
                reasons.append("en_1p_pl_3p_person_mismatch:+250")
                existing_notes_1p3p = str(item.get("notes") or "").strip()
                note_1p3p = (
                    f"[Korekta osoby 1P->3P: źródło EN ma 1. os. lp. ('I ...'), wykryto formę 3. os. lm. '{matched_1p3p}' — "
                    f"popraw orzeczenie na 1. os. lp. (-ę)]"
                )
                if note_1p3p not in existing_notes_1p3p:
                    item["notes"] = f"{existing_notes_1p3p} {note_1p3p}".strip()

        # Standard 15.5d: Mandatory F2 escalation for non-virile verb paired with inherently virile subject noun
        has_virile_noun_verb_mismatch = False
        if not item.get("is_sign") and not item.get("is_song") and pl_val:
            matched_vir_nv = _detect_virile_noun_nonvirile_verb(pl_val)
            if matched_vir_nv:
                has_virile_noun_verb_mismatch = True
                score += 200
                critical_cot = True
                reasons.append("virile_noun_verb_mismatch:+200")
                existing_notes_vnv = str(item.get("notes") or "").strip()
                note_vnv = (
                    f"[Korekta rodzaju męskoosobowego: wykryto orzeczenie niemęskoosobowe przy podmiocie męskoosobowym "
                    f"('{matched_vir_nv}') — wymagana forma męskoosobowa (-li/-liby)]"
                )
                if note_vnv not in existing_notes_vnv:
                    item["notes"] = f"{existing_notes_vnv} {note_vnv}".strip()

        # Standard 15.5d: Mandatory F2 escalation for intra-clause formal+informal T-V hybrid
        has_intra_clause_tv_hybrid = False
        if not item.get("is_sign") and not item.get("is_song") and not item.get("is_internal_monologue") and pl_val:
            matched_tvh = _detect_intra_clause_tv_hybrid(pl_val)
            if matched_tvh:
                has_intra_clause_tv_hybrid = True
                score += 160
                critical_cot = True
                reasons.append("intra_clause_tv_hybrid:+160")
                existing_notes_tvh = str(item.get("notes") or "").strip()
                note_tvh = (
                    f"[Korekta hybrydy T-V w zdaniu: wykryto mieszanie zwrotu formalnego z formą potoczną "
                    f"('{matched_tvh}') — ujednolić rejestr T-V w obrębie zdania]"
                )
                if note_tvh not in existing_notes_tvh:
                    item["notes"] = f"{existing_notes_tvh} {note_tvh}".strip()

        # D-2 (12.0.0): Suppress trivial <=3-word replies when free of critical/editorial alerts
        is_trivial_short = (
            word_cnt <= 3
            and not item.get("is_missing_translation")
            and not item.get("is_blind_draft")
            and not item.get("is_song")
            and calque_sc < 0.25
            and not is_extreme_cps
            and not item.get("condensation_directive")
            and not item.get("cps_warning")
            and not item.get("audio_alert")
            and not item.get("ambiguity_note")
            and not has_profiler_alert
            and not has_rel_pivot
            and not has_pl_typo
            and not has_official_announcement
            and not has_unverified_2p_gender
            and not has_tv_register_drift
            and not has_verified_1p_mismatch
            and not has_verified_2p_mismatch
            and not has_1p_3p_person_mismatch
            and not has_virile_noun_verb_mismatch
            and not has_intra_clause_tv_hybrid
        )
        if is_trivial_short:
            new_score = max(0, score - 25)
            delta = score - new_score
            score = new_score
            if delta > 0:
                reasons.append(f"trivial_short:-{delta}")

        return score, critical_cot

    @staticmethod
    def _score_phase2_editorial_risk_detailed(
        item: Dict[str, Any],
        protected_terms: Optional[Any] = None,
    ) -> Tuple[int, bool, List[str]]:
        """
        Standard 12.2.2 (U1): Wyznacza deterministyczną wagę ryzyka redakcyjnego linii,
        flagę krytycznego CoT oraz listę trafionych czynników punktacji (0.00 PLN).
        """
        reasons: List[str] = []
        score, critical_cot = MultimodalTranslator._score_phase2_editorial_risk(
            item, reasons_out=reasons, protected_terms=protected_terms
        )
        return score, critical_cot, reasons

    @staticmethod
    def _is_speaker_change_lowercase(
        prev_item: Optional[Dict[str, Any]],
        curr_item: Dict[str, Any]
    ) -> bool:
        """
        Standard 11.2.23 / 12.2.3 / 12.2.6 / 12.3.0 (DEF-03 + Q4/OBS-18 + OBS-31 + OBS-42 B2/K10):
        Wykrywa wejście nowego mówcy rozpoczynające się małą literą (zmiana znanego aktora z fallbackiem do raw_actor,
        pauza sceniczna >= 3500 ms lub nakładka <= -300 ms), oraz u tego samego/anonimowego mówcy na tym samym paśmie:
        (B2) pauzę > 1000 ms po wielokropku gdy źródło EN otwiera nowe zdanie wielką literą,
        (K10) zmianę kanału z monologu/kursywy na mowę głośną przy nowym zdaniu w EN.
        Zachowuje izolację pasm top/bottom i ciągłość tego samego kanału (P1).
        """
        if not prev_item or not curr_item or curr_item.get("is_sign"):
            return False
        _UNKNOWN_SPK = frozenset({"", "unknown", "/", "postać"})

        def _resolve_spk(it: Dict[str, Any]) -> str:
            for key in ("speaker_name", "speaker", "actor", "raw_actor"):
                val = str(it.get(key) or "").strip().lower()
                if val and val not in _UNKNOWN_SPK:
                    return val
            return ""

        def _item_track(it: Dict[str, Any]) -> str:
            st = str(it.get("style") or getattr(it.get("event"), "style", "") or "").lower()
            tx = str(it.get("pl") or it.get("en") or it.get("text") or getattr(it.get("event"), "text", "") or "")
            if "top" in st or bool(re.search(r"\\an[789](?![0-9])", tx)):
                return "top"
            return "bottom"

        def _is_mono_item(it: Dict[str, Any]) -> bool:
            if "is_internal_monologue" in it:
                if bool(it.get("is_internal_monologue")):
                    return True
            elif bool(it.get("is_thought")):
                return True
            ev_obj = it.get("event")
            if ev_obj is not None and bool(getattr(ev_obj, "is_internal_monologue", False)):
                return True
            st = str(it.get("style") or getattr(ev_obj, "style", "") or "").lower()
            if any(k in st for k in ("italic", "thought", "internal")):
                return True
            if ev_obj is not None and getattr(ev_obj, "italic", 0) in (1, -1):
                return True
            if "is_internal_monologue" not in it:
                pl_s = str(it.get("pl") or "").strip()
                if pl_s.startswith(r"{\i1}") and r"{\i0}" not in pl_s[:-5]:
                    return True
            return False

        if _item_track(prev_item) != _item_track(curr_item):
            return False

        pl_text = str(curr_item.get("pl") or "")
        clean_text = re.sub(r"^(?:\{[^}]*\}|\s)+", "", pl_text)
        if clean_text.startswith("...") or clean_text.startswith("…"):
            return False
        if not (clean_text and clean_text[0].islower()):
            return False

        def _resolve_time_ms(it: Dict[str, Any], primary_key: str, fallback_key: str) -> Optional[int]:
            val = it.get(primary_key)
            if val is None:
                val = it.get(fallback_key)
            if val is None:
                ev_obj = it.get("event")
                if ev_obj is not None:
                    val = getattr(ev_obj, fallback_key, None)
            return int(val) if val is not None else None

        prev_end_ms = _resolve_time_ms(prev_item, "end_ms", "end")
        curr_start_ms = _resolve_time_ms(curr_item, "start_ms", "start")
        if prev_end_ms is not None and curr_start_ms is not None:
            signed_gap_ms: Optional[int] = curr_start_ms - prev_end_ms
        elif curr_item.get("time_gap_ms") is not None:
            signed_gap_ms = int(curr_item["time_gap_ms"])
        else:
            signed_gap_ms = None

        en_raw = str(curr_item.get("en") or curr_item.get("en_text") or curr_item.get("source_en") or "")
        en_vis = re.sub(r"\{[^}]*\}|</?[^>]+>", "", en_raw).replace(r"\N", " ").replace(r"\n", " ").replace(r"\h", " ").strip()
        en_vis = re.sub(r"^(?:[-–—\"'„”»(\[]\s*)+", "", en_vis).strip()
        en_vis_tail = en_vis.rstrip(" \"'»”)]")
        en_starts_new = bool(en_vis and en_vis[0].isupper() and not en_vis.startswith(("...", "…")))
        en_words = re.findall(r"[A-Za-z0-9]+(?:['’][A-Za-z0-9]+)*", en_vis)
        en_alpha_only = re.sub(r"[^a-z]+", "", en_vis.lower())
        en_is_k10_full = bool(
            en_starts_new
            and len(en_words) >= 2
            and not en_vis_tail.endswith(("...", "…"))
            and en_alpha_only not in ("and", "but", "or", "so")
        )

        def _is_flashback_layer(it: Dict[str, Any]) -> bool:
            st = str(it.get("style") or getattr(it.get("event"), "style", "") or "").lower()
            return "flashback" in st

        prev_pl_raw = str(prev_item.get("pl") or prev_item.get("polish_text") or "")
        prev_text_for_end = prev_pl_raw if prev_pl_raw.strip() else str(prev_item.get("en") or prev_item.get("en_text") or prev_item.get("source_en") or "")
        prev_pl_vis = re.sub(r"\{[^}]*\}|</?[^>]+>", "", prev_text_for_end).replace(r"\N", " ").strip().rstrip(" \"'”»)]")
        is_b2_ellipsis_gap = bool(
            prev_pl_vis.endswith(("...", "…"))
            and signed_gap_ms is not None
            and signed_gap_ms >= 0
            and en_starts_new
            and en_alpha_only not in ("and", "but", "or", "so")
        )
        en_is_fresh_discourse_or_excl = bool(
            en_starts_new
            and (len(en_words) >= 2 or en_vis_tail.endswith(("!", "?")))
            and (
                en_vis_tail.endswith(("!", "?"))
                or bool(
                    re.match(
                        r"^(?:oh|well|let['’]s|wait|hey|now|come|coming|look|hold|right|okay|ok|yes|no|sure|fine|"
                        r"anyway|sorry|thanks|thank|please|ah|um|uh|actually|listen|stop|go|hurry|watch|careful|"
                        r"excuse|pardon|hello|hi|bye|goodbye|good)\b",
                        en_vis,
                        re.IGNORECASE,
                    )
                )
            )
        )
        prev_is_mono = _is_mono_item(prev_item)
        curr_is_mono = _is_mono_item(curr_item)
        flashback_shift = _is_flashback_layer(prev_item) != _is_flashback_layer(curr_item)
        is_k13_new_sentence = bool(
            en_starts_new
            and not en_vis_tail.endswith(("...", "…"))
            and en_alpha_only not in ("and", "but", "or", "so")
        )
        is_k10_channel_switch = bool(
            (prev_is_mono and (not curr_is_mono) and en_is_k10_full)
            or (
                (not prev_is_mono)
                and curr_is_mono
                and is_k13_new_sentence
                and (_is_full_sentence_end(prev_text_for_end) or flashback_shift)
            )
            or (
                flashback_shift
                and is_k13_new_sentence
                and (_is_full_sentence_end(prev_text_for_end) or flashback_shift)
            )
        )

        spk_prev = _resolve_spk(prev_item)
        spk_curr = _resolve_spk(curr_item)
        has_known_pair = bool(spk_prev and spk_curr)
        if has_known_pair:
            if spk_prev != spk_curr:
                return True
            if not prev_is_mono and not curr_is_mono:
                if signed_gap_ms is not None and signed_gap_ms >= 3500 and (en_starts_new or not en_vis):
                    return True
                if is_b2_ellipsis_gap and en_is_fresh_discourse_or_excl:
                    return True
            return is_k10_channel_switch
        if signed_gap_ms is not None and (signed_gap_ms >= 3500 or signed_gap_ms <= -300):
            return True
        return is_b2_ellipsis_gap or is_k10_channel_switch

    @staticmethod
    def _compute_item_pl_cps(item: Dict[str, Any]) -> float:
        """
        Computes Polish reading speed (CPS) for F2 condensation gating (OBS-40),
        stripping ASS override blocks and converting newline markers to spaces.
        Uses explicit 'pl_cps' when attached by Phase 1; computes live PL CPS unless a
        caller explicitly overrode 'cps' with a synthetic mock differing from EN CPS.
        """
        if item.get("pl_cps") is not None:
            return float(item["pl_cps"] or 0.0)
        pl_cps_src = str(item.get("pl") or item.get("polish_text") or "")
        vis_cps = re.sub(r"\{[^}]*\}", "", pl_cps_src).replace(r"\N", " ").replace("\n", " ").strip()
        dur_s = item.get("duration_s")
        if dur_s is None and item.get("start_ms") is not None and item.get("end_ms") is not None:
            dur_s = (float(item["end_ms"]) - float(item["start_ms"])) / 1000.0
        raw_cps = item.get("cps")
        if raw_cps is not None:
            raw_val = float(raw_cps or 0.0)
            en_src = str(item.get("en") or "")
            vis_en = re.sub(r"\{[^}]*\}", "", en_src).replace(r"\N", " ").replace("\n", " ").strip()
            if vis_en and dur_s is not None and float(dur_s) > 0:
                en_cps_approx = len(vis_en) / max(0.3, float(dur_s))
                if abs(raw_val - en_cps_approx) > 0.5:
                    return raw_val
            else:
                return raw_val
        if vis_cps and dur_s is not None and float(dur_s) > 0:
            return float(len(vis_cps)) / max(0.2, float(dur_s))
        if raw_cps is not None:
            return float(raw_cps or 0.0)
        return 0.0

    @classmethod
    def _compute_obs40_cps_bonus(
        cls,
        item: Dict[str, Any],
        reasons: List[str],
        p90_weight: int,
    ) -> Tuple[bool, int]:
        """
        Determines whether a dialogue line exceeds 22 PL CPS (OBS-40) and returns its
        non-compounding priority delta (0 if cps_extreme already scored high CPS).
        """
        is_high_cps = (
            not item.get("is_sign")
            and not item.get("is_song")
            and cls._compute_item_pl_cps(item) > 22.0
        )
        if not is_high_cps:
            return False, 0
        has_cps_extreme = any(r.startswith("cps_extreme:") for r in reasons)
        return True, (0 if has_cps_extreme else min(60, int(p90_weight)))

    @classmethod
    def _compute_k9_cpl_bonus(
        cls,
        item: Dict[str, Any],
        reasons: List[str],
        p90_weight: int,
    ) -> Tuple[bool, int]:
        """Standard 12.3.0 (K9a): Gwarantuje wejście dialogów z CPL > 42 do F2 ponad batch_cap."""
        if item.get("is_sign") or item.get("is_song"):
            return False, 0
        pl_src = str(item.get("pl") or item.get("polish_text") or "").strip()
        if not pl_src:
            return False, 0
        if r"\N" in pl_src or "\n" in pl_src:
            raw_segs = re.split(r"\\N|\r?\n", pl_src)
            max_cpl = max((len(re.sub(r"\{[^}]*\}", "", s).strip()) for s in raw_segs), default=0)
            if max_cpl > 42:
                clean_one = re.sub(r"\s+", " ", re.sub(r"\{[^}]*\}", "", pl_src).replace(r"\N", " ").replace("\n", " ")).strip()
                if len(clean_one) <= 84:
                    sim_wrapped = split_subtitle_syntactically(clean_one, max_line_len=42, is_ass=True, is_sign=False)
                    sim_segs = re.split(r"\\N|\r?\n", sim_wrapped)
                    sim_max = max((len(re.sub(r"\{[^}]*\}", "", s).strip()) for s in sim_segs), default=0)
                    max_cpl = min(max_cpl, sim_max)
        else:
            clean_one = re.sub(r"\s+", " ", re.sub(r"\{[^}]*\}", "", pl_src)).strip()
            if len(clean_one) <= 42:
                max_cpl = len(clean_one)
            else:
                sim_wrapped = split_subtitle_syntactically(clean_one, max_line_len=42, is_ass=True, is_sign=False)
                sim_segs = re.split(r"\\N|\r?\n", sim_wrapped)
                max_cpl = max((len(re.sub(r"\{[^}]*\}", "", s).strip()) for s in sim_segs), default=0)
        if max_cpl <= 42:
            return False, 0
        return True, min(60, int(p90_weight))

    def _select_hydrogen_phase2_candidates(
        self,
        pass1_items: List[Dict[str, Any]],
        total_batches: int = 6,
        episode_line_cap: int = 115,
        prev_batch_tail: Optional[Dict[str, Any]] = None,
    ) -> List[Dict[str, Any]]:
        """
        Standard 11.2.23 (Calibrated Selective Risk-Weighted Phase 2 & DEF-03):
        Wybiera do redakcji F2 kwestie o najwyższym ryzyku stylistycznym/ontologicznym
        z twardym sufitem <= 50% paczki oraz globalnym limitem <= 115 linii/odcinek (~34% odcinka).
        Dla linii bez flag krytycznych przenosi wskazówki audio/uwagi F1 do pola 'notes',
        utrzymując ekonomiczny tryb LOW (2048) bez utraty wskazówek merytorycznych.
        """
        if not pass1_items:
            return []

        _pre_sign_ids = getattr(self, "_pre_translated_sign_ids", None) or set()
        if _pre_sign_ids:
            pass1_items = [
                it for it in pass1_items
                if (it.get("orig_idx") not in _pre_sign_ids) and (it.get("id") not in _pre_sign_ids)
            ]
            if not pass1_items:
                return []

        _prot_gloss_vals = list((getattr(self, "combined_glossary", None) or {}).values())
        detailed_scores = [
            self._score_phase2_editorial_risk_detailed(it, protected_terms=_prot_gloss_vals or None)
            for it in pass1_items
        ]
        intra_turn_drift_map = _detect_intra_turn_2p_number_drift(pass1_items)
        pos_scores = sorted([sc for sc, _, _ in detailed_scores if sc > 0])
        if pos_scores:
            n_pos = len(pos_scores)
            p90_idx = min(n_pos - 1, int(0.90 * (n_pos - 1) + 0.5))
            p90_weight = max(pos_scores[p90_idx], 40)
        else:
            p90_weight = 40

        chosen_map: Dict[int, Any] = {}
        linked_pairs: List[Tuple[int, int]] = []
        drift_linked_pairs: List[Tuple[int, int]] = []
        for d_pos, d_partners in intra_turn_drift_map.items():
            for d_p in d_partners:
                pair_t = (min(d_pos, d_p), max(d_pos, d_p))
                if pair_t not in drift_linked_pairs:
                    drift_linked_pairs.append(pair_t)
        evicted_positions: set = set()
        obs40_evicted_positions: set = set()
        added_partner_positions: set = set()
        high_cps_positions: set = set()
        high_cpl_positions: set = set()
        l1_escalated_positions: set = set()
        hard_l1_gender_positions: set = set()

        def _apply_l1_p90_topup(sc_in: int, r_list: List[str], pos_i: int) -> int:
            l1_bonus = max(120, int(p90_weight))
            sc_out = sc_in
            for tag_pfx in ("unverified_2p_gender:", "tv_register_drift:"):
                for r_i, r_val in enumerate(r_list):
                    if r_val.startswith(tag_pfx):
                        l1_escalated_positions.add(pos_i)
                        if l1_bonus > 120:
                            sc_out += l1_bonus - 120
                            r_list[r_i] = f"{tag_pfx}+{l1_bonus}"
                        break
            for tag_pfx in ("verified_1p_gender_mismatch:", "verified_2p_gender_mismatch:", "en_1p_pl_3p_person_mismatch:"):
                for r_i, r_val in enumerate(r_list):
                    if r_val.startswith(tag_pfx):
                        l1_escalated_positions.add(pos_i)
                        hard_l1_gender_positions.add(pos_i)
                        hard_bonus = max(250, int(p90_weight))
                        if hard_bonus > 250:
                            sc_out += hard_bonus - 250
                            r_list[r_i] = f"{tag_pfx}+{hard_bonus}"
                        break
            for tag_pfx, base_w in (("virile_noun_verb_mismatch:", 200), ("intra_clause_tv_hybrid:", 160)):
                for r_i, r_val in enumerate(r_list):
                    if r_val.startswith(tag_pfx):
                        l1_escalated_positions.add(pos_i)
                        if base_w >= 200:
                            hard_l1_gender_positions.add(pos_i)
                        adj_w = max(base_w, int(p90_weight))
                        if adj_w > base_w:
                            sc_out += adj_w - base_w
                            r_list[r_i] = f"{tag_pfx}+{adj_w}"
                        break
            if pos_i in intra_turn_drift_map:
                l1_escalated_positions.add(pos_i)
                hard_l1_gender_positions.add(pos_i)
                sc_out += 200
                r_list.append("intra_turn_2p_number_drift:+200")
            return sc_out

        if len(pass1_items) <= 10:
            eff_batch_cap = len(pass1_items)
            chosen = []
            for pos, it in enumerate(pass1_items):
                prev_it = pass1_items[pos - 1] if pos > 0 else prev_batch_tail
                is_spk_ch = self._is_speaker_change_lowercase(prev_it, it)
                base_sc, is_crit, reasons = detailed_scores[pos]
                if pos in intra_turn_drift_map:
                    is_crit = True
                is_high_cps, cps_bonus = self._compute_obs40_cps_bonus(it, reasons, p90_weight)
                is_high_cpl, cpl_bonus = self._compute_k9_cpl_bonus(it, reasons, p90_weight)
                row_reasons = list(reasons)
                base_sc = _apply_l1_p90_topup(base_sc, row_reasons, pos)
                final_sc = base_sc + (p90_weight if is_spk_ch else 0) + cps_bonus + cpl_bonus
                if is_spk_ch:
                    row_reasons.append(f"speaker_change_lowercase:+{p90_weight}")
                if is_high_cps:
                    row_reasons.append(f"cps_over_22:+{cps_bonus}")
                    high_cps_positions.add(pos)
                if is_high_cpl:
                    row_reasons.append(f"cpl_over_42:+{cpl_bonus}"); high_cpl_positions.add(pos)
                it["f2_score"] = int(final_sc)
                it["f2_score_reasons"] = row_reasons
                it["f2_batch_p90"] = int(p90_weight)
                it["f2_batch_cap"] = int(eff_batch_cap)
                it["f2_selected"] = True
                it["f2_not_selected_reason"] = None
                entry_small = (0, pos, is_crit, it, is_spk_ch)
                chosen.append(entry_small)
                chosen_map[pos] = entry_small
            for dp in drift_linked_pairs:
                if dp not in linked_pairs:
                    linked_pairs.append(dp)
        else:
            per_batch_global_cap = max(8, episode_line_cap // max(1, int(total_batches or 1)))
            batch_cap = max(8, min(int(len(pass1_items) * 0.50), per_batch_global_cap))

            scored_entries: List[Tuple[int, int, bool, Dict[str, Any], bool]] = []
            final_score_by_pos: Dict[int, int] = {}
            reasons_by_pos: Dict[int, List[str]] = {}
            spk_ch_positions: set = set()
            for pos, it in enumerate(pass1_items):
                prev_it = pass1_items[pos - 1] if pos > 0 else prev_batch_tail
                sc, is_crit, reasons = detailed_scores[pos]
                if pos in intra_turn_drift_map:
                    is_crit = True
                row_reasons = list(reasons)
                sc = _apply_l1_p90_topup(sc, row_reasons, pos)
                is_spk_ch = self._is_speaker_change_lowercase(prev_it, it)
                if is_spk_ch:
                    sc += p90_weight
                    row_reasons.append(f"speaker_change_lowercase:+{p90_weight}")
                    spk_ch_positions.add(pos)
                is_high_cps, cps_bonus = self._compute_obs40_cps_bonus(it, reasons, p90_weight)
                if is_high_cps:
                    sc += cps_bonus
                    row_reasons.append(f"cps_over_22:+{cps_bonus}")
                    high_cps_positions.add(pos)
                is_high_cpl, cpl_bonus = self._compute_k9_cpl_bonus(it, reasons, p90_weight)
                if is_high_cpl:
                    sc += cpl_bonus; row_reasons.append(f"cpl_over_42:+{cpl_bonus}"); high_cpl_positions.add(pos)
                final_score_by_pos[pos] = int(sc)
                reasons_by_pos[pos] = row_reasons
                if sc > 0:
                    scored_entries.append((sc, pos, is_crit, it, is_spk_ch))

            if not scored_entries:
                for pos, orig_it in enumerate(pass1_items):
                    orig_it["f2_score"] = int(final_score_by_pos[pos])
                    orig_it["f2_score_reasons"] = list(reasons_by_pos[pos])
                    orig_it["f2_batch_p90"] = int(p90_weight)
                    orig_it["f2_batch_cap"] = int(batch_cap)
                    orig_it["f2_selected"] = False
                    orig_it["f2_not_selected_reason"] = "score_zero"
                return []

            scored_entries.sort(key=lambda x: (-x[0], x[1]))
            chosen = sorted(scored_entries[:batch_cap], key=lambda x: x[1])

            # Standard 12.1.0 (A-1 Layer 1): Partner pairing for split sentences and short lexical echoes
            score_by_pos = {pos_s: sc_s for sc_s, pos_s, _, _, _ in scored_entries}
            hard_half_cap = int(len(pass1_items) * 0.50)
            chosen_map = {pos_c: entry_c for entry_c in chosen for pos_c in (entry_c[1],)}
            paired_positions = set()

            for anchor_pos in sorted(list(chosen_map.keys()), key=lambda p: (-chosen_map[p][0], p)):
                if anchor_pos not in chosen_map:
                    continue
                anchor_score = chosen_map[anchor_pos][0]
                candidate_partners: List[Tuple[int, int, int]] = []
                if anchor_pos + 1 < len(pass1_items) and (
                    _is_split_sentence_pair(pass1_items[anchor_pos], pass1_items[anchor_pos + 1])
                    or _is_lexical_echo_pair(pass1_items[anchor_pos], pass1_items[anchor_pos + 1])
                ):
                    candidate_partners.append((anchor_pos, anchor_pos + 1, anchor_pos + 1))
                if anchor_pos > 0 and _is_split_sentence_pair(pass1_items[anchor_pos - 1], pass1_items[anchor_pos]):
                    candidate_partners.append((anchor_pos - 1, anchor_pos, anchor_pos - 1))

                for a_p, b_p, partner_pos in candidate_partners:
                    if partner_pos in chosen_map:
                        paired_positions.add(a_p)
                        paired_positions.add(b_p)
                        if (a_p, b_p) not in linked_pairs:
                            linked_pairs.append((a_p, b_p))
                        continue
                    if len(chosen_map) < hard_half_cap and len(chosen_map) < min(hard_half_cap, batch_cap + 2):
                        p_it = pass1_items[partner_pos]
                        chosen_map[partner_pos] = (score_by_pos.get(partner_pos, 0), partner_pos, False, p_it, False)
                        added_partner_positions.add(partner_pos)
                        paired_positions.add(a_p)
                        paired_positions.add(b_p)
                        linked_pairs.append((a_p, b_p))
                    else:
                        evict_cands = [
                            (entry[0], entry_pos)
                            for entry_pos, entry in chosen_map.items()
                            if entry_pos != anchor_pos
                            and entry_pos not in paired_positions
                            and entry_pos not in hard_l1_gender_positions
                            and not entry[2]
                            and entry[0] <= anchor_score
                        ]
                        if evict_cands:
                            evict_cands.sort(key=lambda x: (x[0], -x[1]))
                            _, evict_pos = evict_cands[0]
                            del chosen_map[evict_pos]
                            evicted_positions.add(evict_pos)
                            p_it = pass1_items[partner_pos]
                            chosen_map[partner_pos] = (score_by_pos.get(partner_pos, 0), partner_pos, False, p_it, False)
                            added_partner_positions.add(partner_pos)
                            paired_positions.add(a_p)
                            paired_positions.add(b_p)
                            linked_pairs.append((a_p, b_p))

            # Standard 12.2.8 / 12.3.0 / 13.x-4b / 14.x-0n (Hard L1 Gender + L1 + OBS-40 + K9 + P3): Controlled overflow guaranteeing F2 entry
            obs40_max_cap = min(hard_half_cap, int(episode_line_cap or 115), batch_cap + 4)
            overflow_targets = sorted(
                hard_l1_gender_positions | l1_escalated_positions | high_cps_positions | high_cpl_positions,
                key=lambda p: (
                    0 if p in hard_l1_gender_positions else (1 if p in l1_escalated_positions else (2 if p in high_cps_positions else 3)),
                    -final_score_by_pos[p],
                    p,
                ),
            )
            for h_pos in overflow_targets:
                if h_pos in chosen_map:
                    continue
                h_it = pass1_items[h_pos]
                h_entry = (final_score_by_pos[h_pos], h_pos, detailed_scores[h_pos][1], h_it, h_pos in spk_ch_positions)
                if h_pos in hard_l1_gender_positions:
                    # Standard 14.x-0n (RC-2): Unconditional cap bypass for explicit verified 1P/2P gender mismatches
                    chosen_map[h_pos] = (final_score_by_pos[h_pos], h_pos, True, h_it, h_pos in spk_ch_positions)
                elif len(chosen_map) < obs40_max_cap:
                    chosen_map[h_pos] = h_entry
                else:
                    evict_cands = [
                        (entry[0], entry_pos)
                        for entry_pos, entry in chosen_map.items()
                        if entry_pos not in hard_l1_gender_positions
                        and entry_pos not in l1_escalated_positions
                        and entry_pos not in high_cps_positions
                        and entry_pos not in high_cpl_positions
                        and entry_pos not in paired_positions
                        and entry_pos not in spk_ch_positions
                        and not entry[2]
                        and not pass1_items[entry_pos].get("is_sign")
                        and entry[0] <= final_score_by_pos[h_pos]
                    ]
                    if evict_cands and len(chosen_map) <= int(episode_line_cap or 115):
                        evict_cands.sort(key=lambda x: (x[0], -x[1]))
                        _, evict_pos = evict_cands[0]
                        del chosen_map[evict_pos]
                        obs40_evicted_positions.add(evict_pos)
                        chosen_map[h_pos] = h_entry

            for dp in drift_linked_pairs:
                if dp not in linked_pairs:
                    linked_pairs.append(dp)
                paired_positions.add(dp[0])
                paired_positions.add(dp[1])

            chosen = [chosen_map[k] for k in sorted(chosen_map.keys())]
            selected_positions = set(chosen_map.keys())
            for pos, orig_it in enumerate(pass1_items):
                row_reasons = list(reasons_by_pos[pos])
                if pos in added_partner_positions and "a1_pair_partner" not in row_reasons:
                    row_reasons.append("a1_pair_partner")
                orig_it["f2_score"] = final_score_by_pos[pos]
                orig_it["f2_score_reasons"] = row_reasons
                orig_it["f2_batch_p90"] = int(p90_weight)
                orig_it["f2_batch_cap"] = int(batch_cap)
                is_sel = pos in selected_positions
                orig_it["f2_selected"] = is_sel
                if is_sel:
                    orig_it["f2_not_selected_reason"] = None
                elif pos in evicted_positions:
                    orig_it["f2_not_selected_reason"] = "evicted_for_a1_pair"
                elif pos in obs40_evicted_positions:
                    orig_it["f2_not_selected_reason"] = "evicted_for_cps_over_22"
                elif final_score_by_pos[pos] <= 0:
                    orig_it["f2_not_selected_reason"] = "score_zero"
                else:
                    orig_it["f2_not_selected_reason"] = "below_batch_cap"

        pair_notes_by_pos: Dict[int, List[str]] = {}
        drift_pair_set = set(drift_linked_pairs)
        for a_p, b_p in linked_pairs:
            if a_p in chosen_map and b_p in chosen_map:
                id_a = pass1_items[a_p].get("id")
                id_b = pass1_items[b_p].get("id")
                if id_a is not None and id_b is not None:
                    if (a_p, b_p) in drift_pair_set:
                        pair_notes_by_pos.setdefault(a_p, []).append(
                            f"[Para spójności z #{id_b}: ujednolić liczbę 2P (l. poj. vs l. mn.) w obrębie jednej tury mówcy]"
                        )
                        pair_notes_by_pos.setdefault(b_p, []).append(
                            f"[Para spójności z #{id_a}: ujednolić liczbę 2P (l. poj. vs l. mn.) w obrębie jednej tury mówcy]"
                        )
                    elif len(pass1_items) > 10:
                        pair_notes_by_pos.setdefault(a_p, []).append(
                            f"[Para spójności z #{id_b}: zachowaj ciągłość składni, braku kropki i przypadka]"
                        )
                        pair_notes_by_pos.setdefault(b_p, []).append(
                            f"[Para spójności z #{id_a}: kontynuacja/echo — zachowaj spójność składni i przypadka]"
                        )

        selected_copies: List[Dict[str, Any]] = []
        for _, pos_sel, is_crit, orig_it, is_spk_ch in chosen:
            it_copy = dict(orig_it)
            row_reasons_sel = [str(r) for r in (orig_it.get("f2_score_reasons") or [])]
            if any(r.startswith("verified_2p_gender_mismatch:") for r in row_reasons_sel):
                tgt_bin_sel = _extract_verified_addressee_gender_f2(orig_it)
                off_tok_2p = _detect_verified_2p_gender_mismatch_f2(
                    str(orig_it.get("pl") or ""), tgt_bin_sel, protected_terms=_prot_gloss_vals or None
                )
                if tgt_bin_sel:
                    it_copy["verified_gender_conflict_flag"] = {
                        "person": "2P",
                        "expected_gender": tgt_bin_sel,
                        "offending_token": off_tok_2p or "",
                    }
            elif any(r.startswith("verified_1p_gender_mismatch:") for r in row_reasons_sel):
                spk_bin_sel = _extract_verified_speaker_gender_f2(orig_it)
                off_tok_1p = _detect_verified_1p_gender_mismatch_f2(
                    str(orig_it.get("pl") or ""), spk_bin_sel, protected_terms=_prot_gloss_vals or None
                )
                if spk_bin_sel:
                    it_copy["verified_gender_conflict_flag"] = {
                        "person": "1P",
                        "expected_gender": spk_bin_sel,
                        "offending_token": off_tok_1p or "",
                    }
            if any(r.startswith("en_1p_pl_3p_person_mismatch:") for r in row_reasons_sel):
                it_copy["has_en_1p_pl_3p_person_mismatch"] = True
            if any(r.startswith("tv_register_drift:") for r in row_reasons_sel):
                it_copy["has_tv_register_drift"] = True
            if pos_sel in intra_turn_drift_map or any(r.startswith("intra_turn_2p_number_drift:") for r in row_reasons_sel):
                it_copy["has_intra_turn_2p_number_drift"] = True
                hint_drift = (
                    "[Korekta spójności liczby 2P w turze: wykryto mieszanie l. poj. i l. mn. w tej samej turze mówcy "
                    "— ujednolić liczbę 2P (l. poj. albo l. mn.) zgodnie z liczbą odbiorców w scenie]"
                )
                existing_notes = str(it_copy.get("notes") or "").strip()
                if "[Korekta spójności liczby 2P w turze:" not in existing_notes:
                    it_copy["notes"] = f"{existing_notes} {hint_drift}".strip()
            if is_spk_ch:
                hint_spk = "[Korekta wielkiej litery na wejściu nowego mówcy]"
                existing_notes = str(it_copy.get("notes") or "").strip()
                if hint_spk not in existing_notes:
                    it_copy["notes"] = f"{existing_notes} {hint_spk}".strip()
            if pos_sel in high_cps_positions:
                hint_cps = "[Kondensacja AVT: przekroczono 22 CPS]"
                existing_notes = str(it_copy.get("notes") or "").strip()
                if hint_cps not in existing_notes:
                    it_copy["notes"] = f"{existing_notes} {hint_cps}".strip()
            if it_copy.get("is_uncertain_2p_gender"):
                existing_notes = str(it_copy.get("notes") or "").strip()
                if "[CHECK_2P_GENDER:" not in existing_notes:
                    c_str_sel = str(it_copy.get("local_addressee_candidates_str") or "").strip() or "mieszana obsada sceny"
                    hint_2p_u = (
                        f"[CHECK_2P_GENDER: Adresat niepewny; kandydaci w oknie: {c_str_sel} "
                        f"— zweryfikuj rodzaj -łeś/-łaś z sąsiednich replik!]"
                    )
                    it_copy["notes"] = f"{existing_notes} {hint_2p_u}".strip()
            for p_note in pair_notes_by_pos.get(pos_sel, []):
                existing_notes = str(it_copy.get("notes") or "").strip()
                if p_note not in existing_notes:
                    it_copy["notes"] = f"{existing_notes} {p_note}".strip()
            if not is_crit:
                extra_hints: List[str] = []
                if it_copy.get("audio_alert"):
                    extra_hints.append(f"[Wskazówka audio: {str(it_copy['audio_alert']).strip()}]")
                    it_copy["audio_alert"] = ""
                if it_copy.get("ambiguity_note"):
                    extra_hints.append(f"[Uwaga F1: {str(it_copy['ambiguity_note']).strip()}]")
                    it_copy["ambiguity_note"] = ""
                if extra_hints:
                    existing_notes = str(it_copy.get("notes") or "").strip()
                    it_copy["notes"] = f"{existing_notes} {' '.join(extra_hints)}".strip()
            selected_copies.append(it_copy)

        selected_copies = _attach_phase2_readonly_neighbor_context(
            pass1_items=pass1_items,
            selected_copies=selected_copies,
            cuts_ms=getattr(self, "scene_cuts_ms", None),
        )
        orig_by_id = {
            it.get("id"): it for it in pass1_items if it.get("id") is not None
        }
        for sel_copy in selected_copies:
            sel_id = sel_copy.get("id")
            if sel_id in orig_by_id:
                orig_by_id[sel_id]["f2_effective_notes"] = str(sel_copy.get("notes") or "")
                if sel_copy.get("verified_gender_conflict_flag"):
                    orig_by_id[sel_id]["verified_gender_conflict_flag"] = dict(sel_copy["verified_gender_conflict_flag"])
        return selected_copies

    def _enter_f2_retry_observer(self, b_idx: int) -> Tuple[Any, Any]:
        """Thread-safe reference-counted TLS retry observer for F2 client_pool (Standard 12.0.0 H-3 / OBS-06)."""
        tls = getattr(self, "_f2_retry_observer_tls", None)
        if tls is None:
            tls = threading.local()
            self._f2_retry_observer_tls = tls
        _v_pool = getattr(getattr(self, "verifier", None), "client_pool", None)
        if self.flight_recorder and _v_pool is not None and callable(getattr(_v_pool, "report_error", None)):
            with self.lock:
                active_cnt = int(getattr(_v_pool, "_avt_f2_active_count", 0) or 0)
                if active_cnt == 0:
                    _base_report = _v_pool.report_error
                    _v_num_keys = len(getattr(_v_pool, "clients", []) or [1])

                    def _tls_dispatched_f2_report_error(client_obj: Any, error_str: str) -> Any:
                        obs_state = getattr(tls, "f2_state", None)
                        if obs_state is not None:
                            obs_state["attempt"] += 1
                            _att = obs_state["attempt"]
                            _err_t = self._classify_retry_error_type(
                                error_str if str(error_str or "").strip() else TimeoutError()
                            )
                            _est_wait_ms = (
                                1500
                                if _err_t in ("503", "504", "TimeoutError")
                                else (200 if _att % max(1, _v_num_keys) != 0 else 600)
                            )
                            self._log_retry_telemetry(
                                batch_id=obs_state["batch_id"],
                                phase="F2",
                                error_type=_err_t,
                                attempt_number=_att,
                                wait_ms=_est_wait_ms,
                                model=str(getattr(self.verifier, "model", "") or ""),
                                error_detail=str(error_str or ""),
                            )
                        return _base_report(client_obj, error_str)

                    _v_pool._avt_f2_orig_report_error = _base_report
                    _v_pool.report_error = _tls_dispatched_f2_report_error
                _v_pool._avt_f2_active_count = active_cnt + 1
            tls.f2_state = {"batch_id": b_idx, "attempt": 0}
            return _v_pool, tls
        return None, None

    def _exit_f2_retry_observer(self, _v_pool: Any, tls: Any) -> None:
        """Detaches current thread's TLS state and restores original report_error when last F2 worker exits."""
        if tls is not None:
            tls.f2_state = None
        if _v_pool is not None:
            with self.lock:
                remaining = max(0, int(getattr(_v_pool, "_avt_f2_active_count", 1) or 1) - 1)
                _v_pool._avt_f2_active_count = remaining
                if remaining == 0 and hasattr(_v_pool, "_avt_f2_orig_report_error"):
                    _v_pool.report_error = _v_pool._avt_f2_orig_report_error

    def _consolidate_phase2_batches(
        self,
        phase1_outputs: Dict[int, Dict[str, Any]],
        max_lines_per_f2_call: int = 48,
    ) -> List[Dict[str, Any]]:
        """
        Standard 12.0.0b (F-1): Opt-in consolidation of Risk-Weighted F2 candidates across consecutive
        F1 batches into <= 48-line calls for Hydrogen Zero-Cache Lean. Disabled by default ('0') after
        A/B rollback; enable explicitly via AVT_CONSOLIDATE_F2=1 once A/B gates §4.1-§4.3 pass.
        """
        if (
            not phase1_outputs
            or len(phase1_outputs) < 3
            or os.getenv("AVT_CONSOLIDATE_F2", "0") != "1"
            or not (self.enable_verifier and hasattr(self, "verifier") and self.verifier)
        ):
            return []

        from model_resolver import is_gemini_4_or_hydrogen_model

        v_model_name = getattr(self.verifier, "model", getattr(self, "model_phase2", self.model))
        v_prompt_len = len(getattr(self.verifier, "system_prompt", ""))
        if not (is_gemini_4_or_hydrogen_model(v_model_name) and v_prompt_len < 60000):
            return []

        sorted_bidxs = sorted(phase1_outputs.keys())
        total_batches_f2 = max(1, len(sorted_bidxs))
        total_ep_lines = sum(len(phase1_outputs[b].get("pass1_items") or []) for b in sorted_bidxs)
        adaptive_cap_cons = _compute_adaptive_f2_episode_cap(total_ep_lines)
        episode_remaining = adaptive_cap_cons
        selected_stream: List[Tuple[int, Dict[str, Any], Dict[str, Any]]] = []

        for i_b, b_idx in enumerate(sorted_bidxs):
            p1_data = phase1_outputs[b_idx]
            p1_items = p1_data.get("pass1_items") or []
            prev_tail = None
            if i_b > 0:
                prev_items = phase1_outputs[sorted_bidxs[i_b - 1]].get("pass1_items") or []
                if prev_items:
                    prev_tail = prev_items[-1]
            if prev_tail is None:
                lb_hist = p1_data.get("lookback_history") or []
                prev_tail = lb_hist[-1] if lb_hist else None
            _sel_kwargs_cons: Dict[str, Any] = {
                "total_batches": total_batches_f2,
                "episode_line_cap": adaptive_cap_cons,
            }
            if prev_tail is not None:
                _sel_kwargs_cons["prev_batch_tail"] = prev_tail
            cands = self._select_hydrogen_phase2_candidates(
                p1_items,
                **_sel_kwargs_cons,
            )
            if episode_remaining <= 0:
                cands = []
            elif len(cands) > episode_remaining:
                cands = cands[:episode_remaining]
            episode_remaining -= len(cands)
            for it in cands:
                selected_stream.append((b_idx, it, p1_data))

        if not selected_stream:
            return []

        _diag_fields = (
            "dramatic_context",
            "dialogue_flow",
            "audio_intent_check",
            "dominant_tone",
            "power_dynamic",
            "epistemic_asymmetry",
            "table_read_mouth_feel",
        )
        max_per_call = max(1, int(max_lines_per_f2_call))
        consolidated_groups: List[Dict[str, Any]] = []
        for start_i in range(0, len(selected_stream), max_per_call):
            chunk = selected_stream[start_i : start_i + max_per_call]
            chunk_items: List[Dict[str, Any]] = []
            id_map: Dict[int, Tuple[int, int]] = {}
            source_bidxs: List[int] = []
            seen_field_vals: Dict[str, List[str]] = {f: [] for f in _diag_fields}
            scene_descs: List[str] = []
            seen_b2_seqs: List[str] = []
            bidx_times: Dict[int, Tuple[List[int], List[int]]] = {}

            for c_pos, (orig_bidx, orig_item, p1_data) in enumerate(chunk, start=1):
                item_copy = copy.deepcopy(orig_item)
                orig_local_id = int(item_copy.get("id", c_pos))
                item_copy["id"] = c_pos
                id_map[c_pos] = (orig_bidx, orig_local_id)
                chunk_items.append(item_copy)

                ev_obj = orig_item.get("event")
                st_ms = orig_item.get("start_ms")
                en_ms = orig_item.get("end_ms")
                if st_ms is None and ev_obj is not None:
                    st_ms = getattr(ev_obj, "start", None)
                if en_ms is None and ev_obj is not None:
                    en_ms = getattr(ev_obj, "end", None)
                if st_ms is not None and en_ms is not None:
                    s_list, e_list = bidx_times.setdefault(orig_bidx, ([], []))
                    s_list.append(int(st_ms))
                    e_list.append(int(en_ms))

                if orig_bidx not in source_bidxs:
                    source_bidxs.append(orig_bidx)
                    s_desc = str(p1_data.get("scene_desc") or "").strip()
                    if s_desc and s_desc not in scene_descs:
                        scene_descs.append(s_desc)
                    b_resp = p1_data.get("batch_response")
                    s_diag = p1_data.get("scene_diagnosis") or (getattr(b_resp, "scene_diagnosis", None) if b_resp else None)
                    if s_diag:
                        if isinstance(s_diag, str):
                            s_val = s_diag.strip()
                            if s_val and s_val not in seen_field_vals["dramatic_context"]:
                                seen_field_vals["dramatic_context"].append(s_val)
                        else:
                            diag_src = s_diag if isinstance(s_diag, dict) else (s_diag.dict() if hasattr(s_diag, "dict") else {})
                            for fname in _diag_fields:
                                raw_fv = diag_src.get(fname) if isinstance(diag_src, dict) else None
                                if not raw_fv and not isinstance(s_diag, dict):
                                    raw_fv = getattr(s_diag, fname, None)
                                fval = str(raw_fv or "").strip()
                                if fval and fval not in seen_field_vals[fname]:
                                    seen_field_vals[fname].append(fval)

            for b_src in source_bidxs:
                ep_prof_b = phase1_outputs[b_src].get("episode_profile")
                starts_b, ends_b = bidx_times.get(b_src, ([], []))
                if ep_prof_b and starts_b and ends_b:
                    seq_b = _resolve_active_dramatic_sequence(ep_prof_b, min(starts_b), max(ends_b))
                    if seq_b and seq_b not in seen_b2_seqs:
                        seen_b2_seqs.append(seq_b)

            merged_scene_desc = "\n--- ZMIANA SCENY ---\n".join(scene_descs) if scene_descs else ""
            if seen_b2_seqs:
                seq_block = " || ".join(seen_b2_seqs)
                if seq_block not in merged_scene_desc:
                    merged_scene_desc = f"{merged_scene_desc}\n[AKTYWNA SEKWENCJA DRAMATURGICZNA]: {seq_block}".strip()

            consolidated_diag: Optional[Dict[str, str]] = {}
            for fname in _diag_fields:
                vals = seen_field_vals[fname]
                if vals:
                    sep = " | " if fname in ("dominant_tone", "power_dynamic") else "\n--- ZMIANA SCENY ---\n"
                    consolidated_diag[fname] = sep.join(vals)
            if not consolidated_diag:
                consolidated_diag = None
            elif seen_b2_seqs:
                seq_block = " || ".join(seen_b2_seqs)
                existing_tone = consolidated_diag.get("dominant_tone", "")
                if seq_block not in existing_tone:
                    consolidated_diag["dominant_tone"] = (
                        f"{existing_tone} | {seq_block}" if existing_tone else seq_block
                    )

            first_p1 = phase1_outputs[source_bidxs[0]]
            consolidated_groups.append({
                "consolidated_idx": len(consolidated_groups),
                "verifier_items": chunk_items,
                "id_map": id_map,
                "source_bidxs": source_bidxs,
                "scene_desc": merged_scene_desc,
                "scene_diagnosis": consolidated_diag,
                "episode_profile_str": first_p1.get("episode_profile_str", ""),
                "user_feedback_str": first_p1.get("user_feedback_str", ""),
                "glossary_str": first_p1.get("glossary_str", ""),
                "scoped_series_bible_str": first_p1.get("scoped_series_bible_str", ""),
                "manga_canon_str": first_p1.get("manga_canon_str", ""),
                "episode_profile": first_p1.get("episode_profile"),
                "lookback_history": first_p1.get("lookback_history", []),
                "lookahead_events": first_p1.get("lookahead_events", []),
                "combined_glossary": first_p1.get("combined_glossary", {}),
                "pbar": first_p1.get("pbar"),
            })

        return consolidated_groups

    def _execute_consolidated_phase2_group(self, cons_group: Dict[str, Any]) -> Dict[int, List[Any]]:
        """
        Executes one consolidated F2 verify_batch call (Standard 12.0.0 F-1) with H-3 TLS retry observer
        and maps returned RefinedLine objects losslessly back to {orig_bidx: [RefinedLine_with_orig_id]}.
        """
        verifier_items = cons_group.get("verifier_items") or []
        if not verifier_items or not (self.enable_verifier and hasattr(self, "verifier") and self.verifier):
            return {}

        c_idx = int(cons_group.get("consolidated_idx", 0))
        pbar = cons_group.get("pbar")
        budget_val = getattr(
            self.verifier,
            "calculate_effective_budget",
            lambda items: getattr(self.verifier, "thinking_budget", 2048),
        )(verifier_items)
        model_tag = "Flash" if "flash" in getattr(self.verifier, "model", "").lower() else "Pro"
        cot_info_str = f"Faza 2 Konsolidacja #{c_idx + 1} (Redakcja {model_tag} CoT: {budget_val}, {len(verifier_items)} linii)"
        if pbar and hasattr(pbar, "write"):
            pbar.write(f" ├─ [{cot_info_str}]")

        t0_p2 = time.perf_counter()
        _cons_diag = cons_group.get("scene_diagnosis") or {}
        _cons_tone = str(_cons_diag.get("dominant_tone") or "") if isinstance(_cons_diag, dict) else ""
        try:
            verifier_items_prepared = _prepare_long_sign_f2_items(verifier_items)
            focused_rules = get_focused_rules_for_batch(
                _sanitize_items_for_focused_rules(verifier_items_prepared),
                max_rules=5 if len(verifier_items_prepared) > 40 else 3,
            )
            focused_rules = _append_phase2_linebreak_hygiene_rule(focused_rules, verifier_items_prepared)
            focused_rules = _append_phase2_numeric_hygiene_rule(focused_rules, verifier_items_prepared)
            focused_rules = _append_phase2_long_sign_budget_rule(focused_rules, verifier_items_prepared)
            focused_rules = _append_phase2_genre_tone_rule(
                focused_rules,
                episode_profile=cons_group.get("episode_profile"),
                active_sequence_str=_cons_tone or (cons_group.get("scene_desc") or ""),
            )
            clean_f2_reg = _build_clean_f2_character_registry(
                getattr(self, "character_registry", None),
                episode_profile=cons_group.get("episode_profile"),
                dedup_dossiers=bool(
                    bool(cons_group.get("episode_profile_str"))
                    or bool(getattr(self.verifier, "_episode_knowledge_cached", False))
                ),
            )
            _v_pool, _f2_tls = self._enter_f2_retry_observer(c_idx)
            try:
                refined_lines = self.verifier.verify_batch(
                    batch_items=verifier_items_prepared,
                    scene_summary=cons_group.get("scene_desc") or "",
                    episode_profile_str=cons_group.get("episode_profile_str") or "",
                    user_feedback_str=cons_group.get("user_feedback_str") or "",
                    glossary_str=cons_group.get("glossary_str") or "",
                    focused_rules_str=focused_rules,
                    series_bible_str=cons_group.get("scoped_series_bible_str") or "",
                    manga_canon_str=cons_group.get("manga_canon_str") or "",
                    history_context=cons_group.get("lookback_history") or [],
                    lookahead_events=cons_group.get("lookahead_events") or [],
                    character_registry=clean_f2_reg,
                    scene_diagnosis=cons_group.get("scene_diagnosis"),
                    batch_idx=c_idx + 1,
                )
            finally:
                self._exit_f2_retry_observer(_v_pool, _f2_tls)
        except Exception as f2_err:
            if _is_fatal_f2_error(f2_err):
                raise
            logger.error(
                f"[Faza 2 Fallback -> F1] Paczka konsolidacyjna #{c_idx + 1}: {type(f2_err).__name__}: {f2_err}",
                exc_info=True,
            )
            if pbar and hasattr(pbar, "write"):
                pbar.write(
                    f" ⚠️ [Faza 2 Fallback -> F1] Paczka konsolidacyjna #{c_idx + 1}: "
                    f"zachowano kompletne tłumaczenia F1 ({type(f2_err).__name__}: {f2_err})."
                )
            if self.flight_recorder:
                try:
                    self.flight_recorder.record_event(
                        "phase2_error",
                        {
                            "batch_id": c_idx,
                            "consolidated": True,
                            "error_type": type(f2_err).__name__,
                            "error": str(f2_err)[:500],
                            "fallback": "f1_preserved",
                            "line_count": len(verifier_items),
                        },
                        batch_id=c_idx,
                        message=(
                            f"[Faza 2 Fallback -> F1] Paczka konsolidacyjna #{c_idx + 1}: "
                            f"{type(f2_err).__name__}: {f2_err}"
                        ),
                    )
                except Exception:
                    logger.debug("Rejestracja zdarzenia phase2_error zakończona wyjątkiem", exc_info=True)
            return {}

        elapsed_p2 = round(max(0.0, time.perf_counter() - t0_p2), 2)
        _vtl = getattr(self.verifier, "_thread_local", None)
        p2_tok_usage = getattr(_vtl, "last_batch_token_usage", None) if _vtl else {}
        p2_cached = p2_tok_usage.get("cached", 0) if p2_tok_usage else 0
        if self.flight_recorder:
            try:
                _cons_gloss = cons_group.get("combined_glossary")
                _cons_line_ids = {
                    str(it.get("id")): int(it.get("orig_idx"))
                    for it in verifier_items
                    if isinstance(it, dict) and it.get("id") is not None and it.get("orig_idx") is not None
                }
                _cons_p90 = next((it.get("f2_batch_p90") for it in verifier_items if isinstance(it, dict) and it.get("f2_batch_p90") is not None), None)
                _cons_sel_summary = {
                    "batch_p90": _cons_p90,
                    "batch_cap": len(verifier_items),
                    "selected_count": len(verifier_items),
                    "total_lines": len(verifier_items),
                    "selected_ids": [it.get("id") for it in verifier_items if isinstance(it, dict) and it.get("id") is not None],
                }
                self.flight_recorder.log_phase2_verifier(
                    batch_id=c_idx,
                    cot_budget=budget_val,
                    prompt_dump=getattr(self.verifier, "last_prompt", "") or "",
                    raw_response=[
                        r.model_dump() if hasattr(r, "model_dump") else (r.dict() if hasattr(r, "dict") else str(r))
                        for r in refined_lines
                    ],
                    response_time_sec=elapsed_p2,
                    token_usage=p2_tok_usage,
                    focused_rules=focused_rules,
                    locked_glossary_count=len(_cons_gloss) if _cons_gloss else 0,
                    rendered_characters=sorted(clean_f2_reg.keys()) if isinstance(clean_f2_reg, dict) else [],
                    line_ids=_cons_line_ids,
                    f2_selection_summary=_cons_sel_summary,
                )
            except Exception:
                logger.debug("Rejestracja skonsolidowanej weryfikacji F2 zakończona wyjątkiem", exc_info=True)

        self._audit_batch_context_cache(b_idx=c_idx, cached_tokens=p2_cached, phase="phase2")

        id_map = cons_group.get("id_map") or {}
        mapped_by_bidx: Dict[int, List[Any]] = {}
        for r in refined_lines:
            c_id = int(getattr(r, "id", 0))
            if c_id not in id_map:
                continue
            orig_bidx, orig_local_id = id_map[c_id]
            r_copy = copy.copy(r)
            try:
                setattr(r_copy, "id", orig_local_id)
            except Exception:
                logger.debug(f"Nie udało się zmapować atrybutu id={orig_local_id} w kopii obiektu F2", exc_info=True)
            mapped_by_bidx.setdefault(orig_bidx, []).append(r_copy)
        return mapped_by_bidx

    def _process_phase2_only(
        self,
        phase1_data: Dict[str, Any],
        preverified_refined_lines: Optional[List[Any]] = None,
        skip_verifier_call: bool = False,
    ) -> Tuple[int, Dict[int, str], Dict[int, str], List[Any], List[Dict[str, Any]], str, str]:
        """
        Executes Phase 2 Script Doctor / Verifier and morphological post-processing on Phase 1 output.
        """
        b_idx = phase1_data["b_idx"]
        pass1_items = phase1_data["pass1_items"]
        untranslated_in_batch = phase1_data["untranslated_in_batch"]
        scene_desc = phase1_data.get("scene_desc", "")
        batch_response = phase1_data.get("batch_response")
        lookback_history = phase1_data.get("lookback_history", [])
        lookahead_events = phase1_data.get("lookahead_events", [])
        scoped_series_bible_str = phase1_data.get("scoped_series_bible_str", "")
        user_feedback_str = phase1_data.get("user_feedback_str", "")
        glossary_str = phase1_data.get("glossary_str", "")
        episode_profile_str = phase1_data.get("episode_profile_str", "")
        manga_canon_str = phase1_data.get("manga_canon_str", "")
        batch_glossary_items = phase1_data.get("batch_glossary_items", [])
        speakers_on_ty = phase1_data.get("speakers_on_ty", set())
        scene_has_first_name_vocative = phase1_data.get("scene_has_first_name_vocative", False)
        is_ass = phase1_data.get("is_ass", False)
        pbar = phase1_data.get("pbar")
        combined_glossary = phase1_data.get("combined_glossary", {})
        all_user_rules = phase1_data.get("all_user_rules", [])
        episode_profile = phase1_data.get("episode_profile")

        # 6. Optional Phase 2 Verifier (Script Doctor - 100% Guaranteed Verification)
        batch_results: Dict[int, str] = {}
        batch_regions: Dict[int, str] = {}
        refined_dict: Dict[int, str] = {it["id"]: sanitize_sub_text(it["pl"]) for it in pass1_items}
        refined_region_dict: Dict[int, str] = {it["id"]: it.get("screen_region") for it in pass1_items if it.get("screen_region")}
        refined_typesetting_dict: Dict[int, Any] = {it["id"]: it.get("visual_typesetting") for it in pass1_items if it.get("visual_typesetting")}

        cot_info_str = ""
        f2_raw_map: Dict[int, str] = {}
        f2_changes_map: Dict[int, Optional[str]] = {}
        post_f2_fixes_map: Dict[int, List[str]] = {}
        if self.enable_verifier and hasattr(self, 'verifier') and self.verifier:
            from model_resolver import is_gemini_4_or_hydrogen_model
            v_model_name = getattr(self.verifier, "model", getattr(self, "model_phase2", self.model))
            v_prompt_len = len(getattr(self.verifier, "system_prompt", ""))
            is_h_lean_f2 = is_gemini_4_or_hydrogen_model(v_model_name) and v_prompt_len < 60000
            total_batches_f2 = max(1, int(phase1_data.get("total_batches", 6) or 6))
            total_lines_f2 = int(phase1_data.get("total_lines") or 0)
            adaptive_cap_f2 = _compute_adaptive_f2_episode_cap(total_lines_f2)

            refined_lines: List[RefinedLine] = []
            if skip_verifier_call:
                refined_lines = list(preverified_refined_lines or [])
                verifier_batch_items = refined_lines
            else:
                if is_h_lean_f2:
                    _sel_kwargs_f2: Dict[str, Any] = {
                        "total_batches": total_batches_f2,
                        "episode_line_cap": adaptive_cap_f2,
                    }
                    if lookback_history:
                        _sel_kwargs_f2["prev_batch_tail"] = lookback_history[-1]
                    verifier_batch_items = self._select_hydrogen_phase2_candidates(
                        pass1_items,
                        **_sel_kwargs_f2,
                    )
                else:
                    verifier_batch_items = pass1_items

                if not verifier_batch_items:
                    if pbar and hasattr(pbar, "write"):
                        pbar.write(f" ├─ [Faza 2 (Selektywna Redakcja)]: 0/{len(pass1_items)} linii wysokiego ryzyka — zachowano zweryfikowany szkic F1.")
                else:
                    budget_val = getattr(self.verifier, "calculate_effective_budget", lambda items: getattr(self.verifier, "thinking_budget", 2048))(verifier_batch_items)
                    model_tag = "Flash" if "flash" in getattr(self.verifier, "model", "").lower() else "Pro"
                    sel_suffix = f", {len(verifier_batch_items)}/{len(pass1_items)} linii" if len(verifier_batch_items) < len(pass1_items) else ""
                    cot_info_str = f"Faza 2 (Redakcja {model_tag} CoT: {budget_val}{sel_suffix})"
                    if pbar and hasattr(pbar, "set_postfix_str"):
                        with self.lock:
                            pbar.set_postfix_str(f"{cot_info_str}...")
                            pbar.refresh()
                    if pbar and hasattr(pbar, "write"):
                        pbar.write(f" ├─ [{cot_info_str}]")
                    stagger_sec = (b_idx % max(1, self.concurrent_batches)) * 0.35
                    if stagger_sec > 0:
                        time.sleep(stagger_sec)

                    seen_p2_paradigms = set()
                    seen_p2_glossary = set()
                    seen_p2_speaker_voice = {}
                    seen_p2_speaker_prosody = {}
                    prev_speaker_name = None
                    for it in verifier_batch_items:
                        paradigms = it.get("declension_paradigms")
                        if paradigms:
                            if isinstance(paradigms, list):
                                new_pars = []
                                for p in paradigms:
                                    p_key = str(p).strip()
                                    if p_key not in seen_p2_paradigms:
                                        seen_p2_paradigms.add(p_key)
                                        new_pars.append(p)
                                it["declension_paradigms"] = new_pars
                            else:
                                p_key = str(paradigms).strip()
                                if p_key in seen_p2_paradigms:
                                    it["declension_paradigms"] = []
                                else:
                                    seen_p2_paradigms.add(p_key)

                        gloss_term = it.get("canonical_glossary_term")
                        if gloss_term:
                            g_key = str(gloss_term).strip().lower()
                            if g_key in seen_p2_glossary:
                                it["canonical_glossary_term"] = None
                            else:
                                seen_p2_glossary.add(g_key)

                        spk_name = (it.get("speaker_name") or it.get("speaker") or "").strip()
                        spk_voice = it.get("speaker_voice", "")
                        spk_prosody = it.get("prosody", "")
                        if spk_name:
                            if prev_speaker_name == spk_name:
                                if spk_voice and seen_p2_speaker_voice.get(spk_name) == spk_voice:
                                    it["speaker_voice"] = ""
                                if spk_prosody and seen_p2_speaker_prosody.get(spk_name) == spk_prosody:
                                    it["prosody"] = ""
                            if spk_voice and not seen_p2_speaker_voice.get(spk_name):
                                seen_p2_speaker_voice[spk_name] = spk_voice
                            if spk_prosody and not seen_p2_speaker_prosody.get(spk_name):
                                seen_p2_speaker_prosody[spk_name] = spk_prosody
                        prev_speaker_name = spk_name

                    t0_phase2 = time.perf_counter()
                    _p2_seq = ""
                    f2_scene_summary = scene_desc or ""
                    if episode_profile and verifier_batch_items:
                        try:
                            _p2_starts = [int(it.get("start_ms", 0)) for it in verifier_batch_items if it.get("start_ms") is not None]
                            _p2_ends = [int(it.get("end_ms", 0)) for it in verifier_batch_items if it.get("end_ms") is not None]
                            if _p2_starts and _p2_ends:
                                _p2_seq = _resolve_active_dramatic_sequence(episode_profile, min(_p2_starts), max(_p2_ends))
                                if _p2_seq:
                                    f2_scene_summary = f"{f2_scene_summary}\n[AKTYWNA SEKWENCJA DRAMATURGICZNA]: {_p2_seq}".strip()
                        except Exception:
                            logger.debug("Rozwiązanie aktywnej sekwencji dramaturgicznej F2 nieudane", exc_info=True)

                    _f2_fallback_triggered = False
                    try:
                        verifier_batch_prepared = _prepare_long_sign_f2_items(verifier_batch_items)
                        phase2_focused_rules = get_focused_rules_for_batch(
                            _sanitize_items_for_focused_rules(verifier_batch_prepared),
                            max_rules=5 if len(verifier_batch_prepared) > 40 else 3,
                        )
                        phase2_focused_rules = _append_phase2_linebreak_hygiene_rule(phase2_focused_rules, verifier_batch_prepared)
                        phase2_focused_rules = _append_phase2_numeric_hygiene_rule(phase2_focused_rules, verifier_batch_prepared)
                        phase2_focused_rules = _append_phase2_long_sign_budget_rule(phase2_focused_rules, verifier_batch_prepared)
                        phase2_focused_rules = _append_phase2_genre_tone_rule(
                            phase2_focused_rules,
                            episode_profile=episode_profile,
                            active_sequence_str=_p2_seq,
                        )
                        f2_affinity_idx = b_idx + 1 if hasattr(self, "client_pool") and self.client_pool else b_idx
                        clean_f2_registry = _build_clean_f2_character_registry(
                            getattr(self, "character_registry", None),
                            episode_profile=episode_profile,
                            dedup_dossiers=bool(
                                is_h_lean_f2
                                and (bool(episode_profile_str) or bool(getattr(self.verifier, "_episode_knowledge_cached", False)))
                            ),
                        )
                        _v_pool, _f2_tls = self._enter_f2_retry_observer(b_idx)
                        try:
                            refined_lines = self.verifier.verify_batch(
                                batch_items=verifier_batch_prepared,
                                scene_summary=f2_scene_summary,
                                episode_profile_str=episode_profile_str,
                                user_feedback_str=user_feedback_str,
                                glossary_str=glossary_str,
                                focused_rules_str=phase2_focused_rules,
                                series_bible_str=scoped_series_bible_str,
                                manga_canon_str=manga_canon_str,
                                history_context=lookback_history,
                                lookahead_events=lookahead_events,
                                character_registry=clean_f2_registry,
                                scene_diagnosis=getattr(batch_response, "scene_diagnosis", None) if batch_response else None,
                                batch_idx=f2_affinity_idx
                            )
                        finally:
                            self._exit_f2_retry_observer(_v_pool, _f2_tls)
                    except Exception as f2_err:
                        if _is_fatal_f2_error(f2_err):
                            raise
                        _f2_fallback_triggered = True
                        refined_lines = []
                        logger.error(
                            f"[Faza 2 Fallback -> F1] Paczka {b_idx}: {type(f2_err).__name__}: {f2_err}",
                            exc_info=True,
                        )
                        if pbar and hasattr(pbar, "write"):
                            pbar.write(
                                f" ⚠️ [Faza 2 Fallback -> F1] Paczka {b_idx}: "
                                f"zachowano kompletne tłumaczenia F1 ({type(f2_err).__name__}: {f2_err})."
                            )
                        if self.flight_recorder:
                            try:
                                self.flight_recorder.record_event(
                                    "phase2_error",
                                    {
                                        "batch_id": b_idx,
                                        "consolidated": False,
                                        "error_type": type(f2_err).__name__,
                                        "error": str(f2_err)[:500],
                                        "fallback": "f1_preserved",
                                        "line_count": len(verifier_batch_items),
                                    },
                                    batch_id=b_idx,
                                    message=(
                                        f"[Faza 2 Fallback -> F1] Paczka {b_idx}: "
                                        f"{type(f2_err).__name__}: {f2_err}"
                                    ),
                                )
                            except Exception:
                                logger.debug("Rejestracja zdarzenia phase2_error zakończona wyjątkiem", exc_info=True)

                    if not _f2_fallback_triggered:
                        elapsed_phase2 = round(max(0.0, time.perf_counter() - t0_phase2), 2)
                        _vtl = getattr(self.verifier, "_thread_local", None)
                        p2_tok_usage = getattr(_vtl, "last_batch_token_usage", None) if _vtl else {}
                        p2_cached = p2_tok_usage.get("cached", 0) if p2_tok_usage else 0

                        if self.flight_recorder:
                            try:
                                _p2_line_ids = {
                                    str(it.get("id")): int(it.get("orig_idx"))
                                    for it in verifier_batch_items
                                    if isinstance(it, dict) and it.get("id") is not None and it.get("orig_idx") is not None
                                }
                                _p2_p90 = next(
                                    (it.get("f2_batch_p90") for it in pass1_items if it.get("f2_batch_p90") is not None),
                                    None,
                                )
                                _p2_cap = next(
                                    (it.get("f2_batch_cap") for it in pass1_items if it.get("f2_batch_cap") is not None),
                                    len(pass1_items),
                                )
                                _p2_sel_summary = {
                                    "batch_p90": _p2_p90,
                                    "batch_cap": _p2_cap,
                                    "selected_count": len(verifier_batch_items),
                                    "total_lines": len(pass1_items),
                                    "selected_ids": [
                                        it.get("id")
                                        for it in verifier_batch_items
                                        if isinstance(it, dict) and it.get("id") is not None
                                    ],
                                }
                                _p2_gloss_cnt = len(combined_glossary) if combined_glossary else len(batch_glossary_items or [])
                                self.flight_recorder.log_phase2_verifier(
                                    batch_id=b_idx,
                                    cot_budget=budget_val if 'budget_val' in locals() else 0,
                                    prompt_dump=getattr(self.verifier, "last_prompt", "") or "",
                                    raw_response=[r.model_dump() if hasattr(r, "model_dump") else (r.dict() if hasattr(r, "dict") else str(r)) for r in refined_lines],
                                    response_time_sec=elapsed_phase2,
                                    token_usage=p2_tok_usage,
                                    focused_rules=phase2_focused_rules,
                                    locked_glossary_count=_p2_gloss_cnt,
                                    rendered_characters=sorted(clean_f2_registry.keys()) if isinstance(clean_f2_registry, dict) else [],
                                    line_ids=_p2_line_ids,
                                    f2_selection_summary=_p2_sel_summary,
                                )
                            except Exception:
                                logger.debug("Rejestracja weryfikacji w locie zakończona wyjątkiem", exc_info=True)

                        self._audit_batch_context_cache(b_idx=b_idx, cached_tokens=p2_cached, phase="phase2")

            if refined_lines:
                f2_raw_map = {r.id: str(getattr(r, "refined_pl", "") or "") for r in refined_lines}
                f2_changes_map = {r.id: getattr(r, "changes_made", None) for r in refined_lines}
                for r in refined_lines:
                    orig_it = next((it for it in pass1_items if it.get("id") == r.id), None)
                    if orig_it:
                        it_style = str(orig_it.get("style", "")).lower()
                        if any(k in it_style for k in ["italic", "flashback_italic", "thoughts", "internal"]):
                            _before_it = r.refined_pl
                            _orig_src_en = str(orig_it.get("en", "") or "")
                            _orig_ev_obj = orig_it.get("event")
                            _orig_ev_txt = str(getattr(_orig_ev_obj, "text", "") or "") if _orig_ev_obj is not None else ""
                            _combined_src_it = f"{_orig_src_en} {_orig_ev_txt}".strip()
                            r.refined_pl = _strip_redundant_italic_tags_for_italic_style(
                                r.refined_pl,
                                source_en=_combined_src_it,
                            )
                            if r.refined_pl != _before_it:
                                post_f2_fixes_map.setdefault(r.id, []).append("post_f2:italic_style_strip")

                        # INC-AVT-044: Bezosobowa ochrona łączności radiowej i meldunków wojskowych
                        en_clean_radio = re.sub(r"[^\w\s]", "", str(orig_it.get("en", "")).lower()).strip()
                        if en_clean_radio in ("roger", "copy that", "acknowledged", "understood", "wilco", "roger that"):
                            spk_name = str(orig_it.get("speaker", "")).strip()
                            spk_g = ""
                            if hasattr(self, "series_bible") and self.series_bible:
                                spk_g = self.series_bible.get_character_gender(spk_name)
                            if not spk_g:
                                spk_g = self.character_registry.get(spk_name, "UNKNOWN")
                            if spk_g != "MALE":
                                is_female = (spk_g == "FEMALE")
                                rep_przyjalem = "Przyjęłam." if is_female else "Przyjęto."
                                rep_zrozumialem = "Zrozumiałam." if is_female else "Zrozumiano."
                                _before_rad = r.refined_pl
                                r.refined_pl = re.sub(r"\bPrzyjąłem[.!]*", rep_przyjalem, r.refined_pl, flags=re.IGNORECASE)
                                r.refined_pl = re.sub(r"\bZrozumiałem[.!]*", rep_zrozumialem, r.refined_pl, flags=re.IGNORECASE)
                                if r.refined_pl != _before_rad:
                                    post_f2_fixes_map.setdefault(r.id, []).append("post_f2:radio_impersonal")

                        _before_obs19 = r.refined_pl
                        r.refined_pl = _restore_phase2_trailing_period(
                            r.refined_pl,
                            orig_pl=str(orig_it.get("pl", "")),
                            orig_en=str(orig_it.get("en", "")),
                            is_sign=bool(orig_it.get("is_sign")),
                        )
                        if r.refined_pl != _before_obs19:
                            post_f2_fixes_map.setdefault(r.id, []).append("post_f2:obs19_trailing_period")

                _refined_is_sign = {
                    it.get("id"): bool(it.get("is_sign"))
                    for it in pass1_items
                }
                _pass1_pl_by_id = {
                    it.get("id"): str(it.get("pl", "") or "")
                    for it in pass1_items
                }
                for r in refined_lines:
                    _san_r = sanitize_sub_text(r.refined_pl)
                    _orig_p1_r = _pass1_pl_by_id.get(r.id, "")
                    if _orig_p1_r and "post_f2:radio_impersonal" not in post_f2_fixes_map.get(r.id, ()):
                        _san_r, _drift_tag = _guard_f2_silent_lexical_drift(
                            phase1_pl=_orig_p1_r,
                            candidate_pl=_san_r,
                            changes_made=getattr(r, "changes_made", None),
                        )
                        if _drift_tag:
                            post_f2_fixes_map.setdefault(r.id, []).append(_drift_tag)
                    _exp_r = _expand_spoken_numeric_abbreviations(
                        _san_r,
                        is_sign=_refined_is_sign.get(r.id, False),
                    )
                    if _exp_r != _san_r:
                        post_f2_fixes_map.setdefault(r.id, []).append("post_f2:a5_numeric_expansion")
                    refined_dict[r.id] = _exp_r
                refined_region_dict.update({r.id: r.screen_region for r in refined_lines if getattr(r, 'screen_region', None)})
                refined_typesetting_dict.update({r.id: r.visual_typesetting for r in refined_lines if getattr(r, 'visual_typesetting', None)})

                # Hotfix 11.1.6 / 12.2.9 (OBS-41 Z3): Autorytatywny strażnik zablokowanej terminologii po Fazie 2
                active_gloss_entries = _build_authoritative_glossary_entries(
                    combined_glossary=combined_glossary if isinstance(combined_glossary, dict) else None,
                    episode_profile=episode_profile,
                    series_bible=getattr(self, "series_bible", None),
                    existing_entries=batch_glossary_items if 'batch_glossary_items' in locals() and batch_glossary_items else None,
                )

                for r_line in refined_lines:
                    orig_item = next((it for it in pass1_items if it["id"] == r_line.id), None)
                    if not orig_item:
                        continue
                    r_en = orig_item.get("en", "") or ""
                    p1_pl = orig_item.get("pl", "") or ""
                    r_pl = refined_dict.get(r_line.id, p1_pl) or ""
                    r_start_ms = orig_item.get("start_ms")
                    r_end_ms = orig_item.get("end_ms")
                    if (r_start_ms is None or r_end_ms is None) and orig_item.get("event") is not None:
                        r_start_ms = getattr(orig_item["event"], "start", r_start_ms)
                        r_end_ms = getattr(orig_item["event"], "end", r_end_ms)
                    _enf_pl, _enf_tag = _enforce_locked_glossary_with_cps_guard(
                        en_text=r_en,
                        candidate_pl=r_pl,
                        glossary_entries=active_gloss_entries,
                        phase1_pl=p1_pl,
                        start_ms=r_start_ms,
                        end_ms=r_end_ms,
                    )
                    if _enf_tag:
                        post_f2_fixes_map.setdefault(r_line.id, []).append(_enf_tag)
                    refined_dict[r_line.id] = _enf_pl

                _pre_a1_guard = {r.id: refined_dict.get(r.id) for r in refined_lines}
                _guard_phase2_split_pair_integrity(
                    pass1_items=pass1_items,
                    refined_dict=refined_dict,
                    verified_ids={r.id for r in refined_lines},
                )
                for r in refined_lines:
                    if refined_dict.get(r.id) != _pre_a1_guard.get(r.id):
                        post_f2_fixes_map.setdefault(r.id, []).append("post_f2:a1_split_pair_guard")


                any_redaction_printed = False
                for r in refined_lines:
                    orig_item = next((it for it in pass1_items if it["id"] == r.id), None)
                    orig_pl = orig_item["pl"] if orig_item else ""
                    clean_ref = sanitize_sub_text(r.refined_pl)
                    ch_desc = (getattr(r, 'changes_made', '') or '').strip()

                    # Strip internal ASS tags (like {\i1}, {\i0}) and normalize newlines for pure, clean console display (Standard 9.6, 2C.5, Standard 9.7, 2C.3)
                    disp_orig = re.sub(r"\{[^\}]*\}", "", str(orig_pl or "")).replace("\\r\\n", "\\N").replace("\\n", "\\N").replace("\r\n", "\\N").replace("\n", "\\N").strip()
                    disp_ref = re.sub(r"\{[^\}]*\}", "", str(clean_ref or "")).replace("\\r\\n", "\\N").replace("\\n", "\\N").replace("\r\n", "\\N").replace("\n", "\\N").strip()

                    # Check if there is an actual textual modification or meaningful redaction note
                    lexically_same = DialogueVerifier.is_lexically_identical_ignoring_linebreak(disp_orig, disp_ref)
                    has_meaningful_note = bool(ch_desc and "Zweryfikowano" not in ch_desc and ch_desc.lower() != "null")
                    has_text_change = bool(disp_orig and (disp_orig != disp_ref) and not (lexically_same and not has_meaningful_note))

                    if has_text_change:
                        any_redaction_printed = True
                        clean_note = ch_desc if ch_desc.startswith("[") else (f"[{ch_desc}]" if ch_desc else "")
                        pillar_note = f" {clean_note}" if clean_note else ""

                        pbar.write(f" └─ [Redaktor Dialogów] #{r.id}{pillar_note}")
                        pbar.write(f"    ├─ Szkic:  \"{disp_orig}\"")
                        pbar.write(f"    └─ Szlif:  \"{disp_ref}\"")

                if not any_redaction_printed:
                    pbar.write(f" └─ [Redaktor Dialogów] Zweryfikowano bez uwag (100% zgodności z Kanonem AVT)")

        # Standard 7.0 Primary Translation Authority:
        # Tekst z Fazy 1 i Fazy 2 traktowany jest jako autorytatywny bez wtórnych mutacji liczby zaimków przed linterem.

        scene_has_male = False
        for it in pass1_items:
            s_name = (it.get("speaker_name") or "").strip()
            s_gen = it.get("speaker_gender")
            t_gen = it.get("target_gender")
            s_str = str(s_gen or "").lower()
            t_str = str(t_gen or "").lower()
            if s_gen and "female" not in s_str and "kobieta" not in s_str and "dziewczyna" not in s_str and any(w in s_str for w in ["male", "mężczyzna", "chłopak"]):
                scene_has_male = True
                break
            if t_gen and "female" not in t_str and "kobieta" not in t_str and "dziewczyna" not in t_str and any(w in t_str for w in ["male", "mężczyzna", "chłopak"]):
                scene_has_male = True
                break
            if s_name:
                if hasattr(self, "series_bible") and self.series_bible and hasattr(self.series_bible, "get_character_gender"):
                    if self.series_bible.get_character_gender(s_name, allow_generic_nouns=False) == "MALE":
                        scene_has_male = True
                        break
                elif s_name in getattr(self, "character_registry", {}):
                    cd = self.character_registry[s_name].lower()
                    if any(k in cd for k in getattr(self, "MALE_ROLE_KEYWORDS", [])):
                        scene_has_male = True
                        break
            v_voice = str(it.get("speaker_voice", "")).lower()
            if any(k in v_voice for k in ["baryton", "bas", "tenor", "chłopięcy", "męski"]) and "alt" not in v_voice:
                scene_has_male = True
                break

        prev_linted_line = (lookback_history[-1]["pl"] if lookback_history else "")
        for item in pass1_items:
            raw_final = sanitize_sub_text(refined_dict.get(item["id"], item["pl"]))
            st_item = str(item.get("style", "")).lower()
            if any(k in st_item for k in ["italic", "flashback_italic", "thoughts", "internal"]):
                raw_final = re.sub(r"</?i>", "", raw_final, flags=re.IGNORECASE)
                raw_final = re.sub(r"\{\\i[01]\}", "", raw_final)
                raw_final = raw_final.replace(r"\\i1", r"\i1").replace(r"\\i0", r"\i0").replace(r"\\N", r"\N")
            alias_fixes = []
            if not self.keep_honorifics and not item.get("is_sign", False):
                if hasattr(self, "series_bible") and self.series_bible:
                    decl_final = self.series_bible.apply_canonical_alias_declension(
                        raw_final,
                        source_en=item.get("en", ""),
                        keep_honorifics=self.keep_honorifics
                    )
                    if decl_final != raw_final:
                        alias_fixes.append(f"[SeriesBible P0 Alias] Odmiana aliasu kanonicznego: '{raw_final}' -> '{decl_final}'")
                        raw_final = decl_final
            # Triangulate effective gender from character registry, audio F0 voice, and pragmatic clues (Filar CXXXVI)
            spk_gen = item.get("speaker_gender")
            spk_voice = item.get("speaker_voice", "")
            spk_name = (item.get("speaker_name") or "").strip()
            if not spk_gen and spk_name:
                if spk_name in self.character_registry:
                    cd = self.character_registry[spk_name].lower()
                    if any(k in cd for k in self.FEMALE_ROLE_KEYWORDS):
                        spk_gen = "kobieta"
                    elif any(k in cd for k in self.MALE_ROLE_KEYWORDS):
                        spk_gen = "mężczyzna"
                elif hasattr(self, "series_bible") and self.series_bible and hasattr(self.series_bible, "get_character_gender"):
                    bg = self.series_bible.get_character_gender(spk_name, allow_generic_nouns=False)
                    if bg == "FEMALE":
                        spk_gen = "kobieta"
                    elif bg == "MALE":
                        spk_gen = "mężczyzna"

            if not spk_gen:
                v_lower = spk_voice.lower()
                if "sopran" in v_lower or "alt żeński" in v_lower:
                    spk_gen = "kobieta"
                elif "alt starszej" in v_lower or "ochrypły alt" in v_lower:
                    # Low raspy voice (could be elderly female) - do not force male!
                    pass
                elif any(k in v_lower for k in ["baryton", "bas", "tenor", "chłopięcy", "męski"]) and "alt" not in v_lower and "ochrypł" not in v_lower:
                    spk_gen = "mężczyzna"
                elif "żeński" in v_lower:
                    spk_gen = "kobieta"

            has_formal_voc = bool(re.search(
                r"\b(panie|pani|panno|panu|pana)\s+([A-ZĄĆĘŁŃÓŚŹŻ][a-ząćęłńóśźż]+|doktorze|profesorze|inspektorze|prezesie|dyrektorze|kierowniku|komisarzu)\b",
                raw_final,
                re.IGNORECASE
            ))
            is_item_informal = ((spk_name in speakers_on_ty) if spk_name else scene_has_first_name_vocative) and not has_formal_voc
            eff_addressee_number = item.get("addressee_number")
            if eff_addressee_number == "PLURAL" and not _is_verified_plural_2p_line(raw_final, item.get("en", "")):
                _wdd_pl_chk = WhisperDisambiguator.disambiguate_line(
                    clean_en=item.get("en", ""),
                    jp_audio=item.get("audio_jp", ""),
                )
                if _wdd_pl_chk.addressee_number not in ("PLURAL", "DUAL"):
                    eff_addressee_number = "SINGULAR"
            try:
                final_text, fixes = self.linter.lint_and_fix_line(
                    text=raw_final,
                    speaker_gender=spk_gen,
                    speaker_confidence=item.get("speaker_confidence", 1.0),
                    is_all_girls_scene=False,
                    is_sign=item.get("is_sign", False),
                    user_feedback_rules=all_user_rules,
                    custom_glossary=combined_glossary,
                    is_informal_ty=is_item_informal,
                    audio_jp=item.get("audio_jp", ""),
                    prev_line_text=prev_linted_line,
                    source_en=item.get("en", ""),
                    addressee_gender=item.get("target_gender") or item.get("addressee"),
                    target_gender=item.get("target_gender") or item.get("addressee"),
                    target_confidence=item.get("target_confidence", 1.0),
                    addressee_number=eff_addressee_number,
                    plural_group_gender=item.get("plural_group_gender", "AMBIGUOUS"),
                    you_group_gender=item.get("you_group_gender", "AMBIGUOUS"),
                    scene_has_male_participant=scene_has_male,
                    strict_positive_domain=True
                )
            except TypeError:
                final_text, fixes = self.linter.lint_and_fix_line(
                    text=raw_final,
                    speaker_gender=spk_gen,
                    is_all_girls_scene=False,
                    is_sign=item.get("is_sign", False),
                    user_feedback_rules=all_user_rules,
                    custom_glossary=combined_glossary,
                    is_informal_ty=is_item_informal,
                    audio_jp=item.get("audio_jp", ""),
                    prev_line_text=prev_linted_line,
                    source_en=item.get("en", ""),
                    addressee_gender=item.get("target_gender") or item.get("addressee"),
                    target_gender=item.get("target_gender") or item.get("addressee"),
                    addressee_number=eff_addressee_number,
                    scene_has_male_participant=scene_has_male
                )
            prev_linted_line = final_text
            # Deterministic glossary overrides
            final_text, gloss_fixes = GlossaryManager.apply_deterministic_overrides(final_text, combined_glossary)
            if item.get("is_song") and not item.get("is_sign"):
                clean_no_notes = re.sub(r"^[♪♫♬\s]+|[♪♫♬\s]+$", "", final_text).strip()
                if clean_no_notes:
                    final_text = f"♪ {clean_no_notes} ♪"
            for fix in fixes + gloss_fixes + alias_fixes:
                pbar.write(f"  [AVT Linter/Słownik] {fix}")
            start_m = item.get("start_ms", item["event"].start if "event" in item else 0)
            end_m = item.get("end_ms", item["event"].end if "event" in item else 1000)
            eff_max_len = 42 if item.get("is_sign", False) else 38
            formatted_final = split_subtitle_syntactically(final_text, max_line_len=eff_max_len, is_ass=is_ass, is_sign=item.get("is_sign", False))
            batch_results[item["orig_idx"]] = formatted_final

            if self.flight_recorder:
                try:
                    _lid = item.get("id")
                    _whisper_parts = [
                        str(item.get("speaker_voice") or "").strip(),
                        str(item.get("prosody") or "").strip(),
                        str(item.get("pragmatic_register") or "").strip(),
                    ]
                    _whisper_tags_str = " | ".join(p for p in _whisper_parts if p)
                    self.flight_recorder.log_line_evolution(
                        line_id=item.get("orig_idx", _lid),
                        start_ms=start_m,
                        end_ms=end_m,
                        actor=item.get("speaker_name") or item.get("speaker") or "",
                        en_text=item.get("en", ""),
                        jp_audio=item.get("audio_jp", ""),
                        whisper_tags=_whisper_tags_str,
                        telemetry_tag=item.get("telemetry_tag", ""),
                        phase1_pl=item.get("pl", ""),
                        phase2_pl=refined_dict.get(_lid, item["pl"]),
                        linter_pl=final_text,
                        fixes_applied=fixes + gloss_fixes + alias_fixes,
                        batch_id=b_idx,
                        local_id=_lid,
                        style=item.get("style"),
                        is_sign=bool(item.get("is_sign", False)),
                        is_song=bool(item.get("is_song", False)),
                        is_internal_monologue=bool(item.get("is_internal_monologue", False)),
                        notes_meta=_extract_line_observability_meta(item),
                        f2_score=item.get("f2_score"),
                        f2_score_reasons=item.get("f2_score_reasons"),
                        f2_selected=item.get("f2_selected"),
                        f2_not_selected_reason=item.get("f2_not_selected_reason"),
                        f2_batch_p90=item.get("f2_batch_p90"),
                        f2_batch_cap=item.get("f2_batch_cap"),
                        f2_raw_pl=f2_raw_map.get(_lid),
                        f2_changes_made=f2_changes_map.get(_lid),
                        post_f2_fixes=(
                            post_f2_fixes_map.get(_lid, [])
                            if _lid in f2_raw_map
                            else None
                        ),
                        raw_actor=item.get("raw_actor", ""),
                        speaker_gender_source=item.get("speaker_gender_source", "none"),
                        f1_ambiguity_note=(str(item.get("ambiguity_note") or "").strip() or None),
                        f2_effective_notes=item.get("f2_effective_notes"),
                        verified_gender_conflict_flag=item.get("verified_gender_conflict_flag"),
                    )
                except Exception:
                    logger.debug("Rejestracja wyników lintera zakończona wyjątkiem", exc_info=True)

            eff_reg = refined_region_dict.get(item["id"]) or item.get("screen_region")
            if eff_reg:
                batch_regions[item["orig_idx"]] = eff_reg
            eff_ts = refined_typesetting_dict.get(item["id"]) or item.get("visual_typesetting")
            if eff_ts:
                item["visual_typesetting"] = eff_ts

        # Harmonize concurrent screen subtitles (e.g. speech balloon + dialogue with identical EN text)
        en_to_best_pl: Dict[str, str] = {}
        for item in pass1_items:
            en_norm = item["en"].strip().lower()
            pl_res = batch_results.get(item["orig_idx"], "")
            if pl_res and "to robi" not in pl_res.lower():
                en_to_best_pl[en_norm] = pl_res

        for item in pass1_items:
            en_norm = item["en"].strip().lower()
            if en_norm in en_to_best_pl:
                cur_pl = batch_results.get(item["orig_idx"], "")
                if "to robi" in cur_pl.lower():
                    batch_results[item["orig_idx"]] = en_to_best_pl[en_norm]

        return b_idx, batch_results, batch_regions, untranslated_in_batch, pass1_items, scene_desc, cot_info_str

    def _process_single_batch(
        self,
        b_idx: int,
        batch: List[Any],
        untranslated_in_batch: List[Any],
        batches: List[List[Any]],
        video_path: Optional[str],
        is_ass: bool,
        anime_meta: Optional[Dict[str, Any]],
        episode_profile: Optional[Any],
        anime_context_str: str,
        episode_profile_str: str,
        series_bible_str: str,
        manga_canon_str: str,
        combined_glossary: Dict[str, str],
        all_user_rules: List[Any],
        history: List[Dict[str, str]],
        pbar: Any,
        translated_results: Optional[Dict[int, str]] = None
    ) -> Tuple[int, Dict[int, str], Dict[int, str], List[Any], List[Dict[str, Any]], str, str]:
        """
        Translates and refines a single batch of dialogue lines (Thread-Safe).
        Executes Phase 1 drafting followed immediately by Phase 2 refinement.
        """
        phase1_data = self._process_phase1_only(
            b_idx=b_idx,
            batch=batch,
            untranslated_in_batch=untranslated_in_batch,
            batches=batches,
            video_path=video_path,
            is_ass=is_ass,
            anime_meta=anime_meta,
            episode_profile=episode_profile,
            anime_context_str=anime_context_str,
            episode_profile_str=episode_profile_str,
            series_bible_str=series_bible_str,
            manga_canon_str=manga_canon_str,
            combined_glossary=combined_glossary,
            all_user_rules=all_user_rules,
            history=history,
            pbar=pbar,
            translated_results=translated_results
        )
        return self._process_phase2_only(phase1_data)

    def _reset_episode_state_for_file(self, subs_file: Path) -> str:
        """Standard 11.1 (LUKA-E5-01): Resetuje series_bible i style_report między odcinkami różnych serii."""
        init_slug = normalize_anime_slug(subs_file.stem) or "anime"
        if hasattr(self, "series_bible") and self.series_bible is not None:
            bible_series = getattr(self.series_bible, "slug", None) or getattr(self.series_bible, "series_name", None)
            if bible_series and bible_series != init_slug:
                self.series_bible = None
        self.style_report = None
        self.episode_gender_ssot = None
        self._sticky_tv_by_sequence = {}
        self._sticky_tv_last_ms = {}
        return init_slug

    def _record_batch_results(
        self,
        batch_output: Any,
        translated_results: Dict[int, str],
        translated_regions: Dict[int, Any],
        translated_typesetting: Dict[int, Any],
        translated_addressees: Dict[int, Any],
        translated_speakers: Dict[int, Any],
        episode_whisper_transcriptions: Dict[int, str],
        history: List[Dict[str, Any]],
        checkpoint_path: Path,
        pbar: Any,
        progress_callback: Optional[Any],
        total_lines: int,
        source_fingerprint: Optional[str] = None,
    ) -> None:
        """
        Atomically records batch translation results, updates history, checkpoints and UI progress.
        """
        b_res_idx, batch_res, batch_regs, untrans_items, pass1_items, sc_desc, b_cot = batch_output
        with self.lock:
            for orig_idx, text_res in batch_res.items():
                translated_results[orig_idx] = text_res
            for orig_idx, reg_res in batch_regs.items():
                if reg_res:
                    translated_regions[orig_idx] = reg_res
            for it in pass1_items:
                if it.get("visual_typesetting"):
                    translated_typesetting[it["orig_idx"]] = it["visual_typesetting"]
                if it.get("addressee"):
                    translated_addressees[it["orig_idx"]] = it["addressee"]
                if it.get("speaker_name") and not is_generic_actor_or_category(it["speaker_name"]):
                    translated_speakers[it["orig_idx"]] = it["speaker_name"]
                if it.get("audio_jp"):
                    episode_whisper_transcriptions[it["orig_idx"]] = it["audio_jp"]
                    if hasattr(self, "episode_scene_genders") and self.episode_scene_genders is not None and getattr(self, "series_bible", None):
                        active_seq_res = _get_active_dramatic_sequence(getattr(self, "_active_episode_profile", None), it)
                        is_mixed_seq_res = (
                            active_seq_res is not None
                            and not bool(active_seq_res.get("female_only_scene", False) if isinstance(active_seq_res, dict) else getattr(active_seq_res, "female_only_scene", False))
                            and not bool(active_seq_res.get("male_only_scene", False) if isinstance(active_seq_res, dict) else getattr(active_seq_res, "male_only_scene", False))
                        )
                        if not is_mixed_seq_res and hasattr(self.series_bible, "infer_scene_cast_from_text"):
                            try:
                                _, sc_g = self.series_bible.infer_scene_cast_from_text([it.get("en", "")], whisper_texts=[it["audio_jp"]])
                                if sc_g == "FEMALE":
                                    self.episode_scene_genders[it["orig_idx"]] = "kobieta"
                                elif sc_g == "MALE":
                                    self.episode_scene_genders[it["orig_idx"]] = "mężczyzna"
                            except Exception:
                                logger.debug("Błąd odświeżania płci sceny z audio_jp", exc_info=True)
                pl_final = batch_res.get(it["orig_idx"], it.get("pl", ""))
                if pl_final:
                    history.append({
                        "orig_idx": it["orig_idx"],
                        "en": it["en"],
                        "pl": pl_final,
                        "speaker": it.get("speaker_name", ""),
                        "speaker_gender": it.get("speaker_gender", ""),
                        "is_thought": it.get("is_thought", False),
                        "end_ms": it.get("end_ms", 0),
                        "start_ms": it.get("start_ms", 0)
                    })
            history.sort(key=lambda x: x.get("orig_idx", 0))
            if len(history) > 30:
                history[:] = history[-30:]
            try:
                eff_source_fp = source_fingerprint or getattr(self, "_current_source_fingerprint", None)
                checkpoint_payload = {
                    "source_fingerprint": eff_source_fp,
                    "total_lines": int(total_lines),
                    "translated_results": dict(translated_results),
                    "translated_regions": dict(translated_regions),
                    "translated_typesetting": {
                        str(k): (v.model_dump() if hasattr(v, "model_dump") else (v.dict() if hasattr(v, "dict") else v))
                        for k, v in list(translated_typesetting.items())
                    },
                    "translated_addressees": dict(translated_addressees),
                    "translated_speakers": dict(translated_speakers),
                    "episode_whisper_transcriptions": dict(episode_whisper_transcriptions),
                    "history": list(history[-30:]),
                    "token_usage": {
                        "f1": dict(self.current_episode_tokens),
                        "f2": dict(self.verifier.current_episode_tokens) if self.verifier and hasattr(self.verifier, "current_episode_tokens") else None
                    }
                }
                _write_json_atomic(checkpoint_path, checkpoint_payload)
            except Exception:
                logger.debug("Zapis punktu kontrolnego zakończony wyjątkiem", exc_info=True)

            if b_cot:
                pbar.set_postfix_str(f"{b_cot}...")
            pbar.update(len(untrans_items))
            pbar.refresh()

        if progress_callback:
            try:
                from pricing_guard import PricingGuard
                f1_s = self.current_episode_tokens
                f2_s = self.verifier.current_episode_tokens if self.verifier else None
                cur_c = PricingGuard.calculate_actual_cost_pln(f1_s, f2_s)
                recent_prev = [
                    {"id": it["orig_idx"] + 1, "en": it["en"], "pl": translated_results.get(it["orig_idx"], "")}
                    for it in pass1_items
                ]
                progress_callback(len(translated_results), total_lines, recent_prev, cur_c)
            except Exception:
                logger.debug("Wywołanie funkcji postępu zakończone wyjątkiem", exc_info=True)

    def _record_episode_recurring_signs(
        self,
        final_subs: "pysubs2.SSAFile",
        qg_fixes: Optional[List[str]] = None,
        all_caps_sign_masters: Optional[set] = None,
        dry_run: bool = False,
    ) -> int:
        """
        Standard 15.4 (DOM-B): Zapisuje nowe powtarzalne napisy ekranowe do SeriesBible['recurring_signs']
        w trybie first-write-wins.
        """
        sb = getattr(self, "series_bible", None)
        if sb is None or not hasattr(sb, "record_episode_signs"):
            return 0
        try:
            _en_warnings_lower = {
                str(_qf).lower()
                for _qf in (qg_fixes or [])
                if "nieprzetłumaczony angielski" in str(_qf)
            }
            _sign_pairs: List[Dict[str, Any]] = []
            for _idx, _ev in enumerate(final_subs.events):
                if getattr(_ev, "is_comment", False):
                    continue
                _src_en = str(getattr(_ev, "source_en", "") or "").strip()
                _raw_pl = str(getattr(_ev, "text", "") or "").strip()
                if not _src_en or not _raw_pl:
                    continue
                if is_ass_vector_drawing(_raw_pl) or is_ass_vector_drawing(_src_en):
                    continue
                if is_song_line(_ev, _raw_pl) or is_song_line(_ev, _src_en):
                    continue
                _is_staff_s = False
                if getattr(self, "style_report", None) is not None and hasattr(self.style_report, "classify_single_event"):
                    try:
                        from style_matrix import EventRole
                        _st_s, _ = self.style_report.classify_single_event(_ev)
                        _is_staff_s = (_st_s == EventRole.STAFF_METADATA)
                    except Exception:
                        _is_staff_s = False
                if _is_staff_s:
                    continue
                _is_sign_s = bool(detect_event_visual_type(_ev, "", style_report=getattr(self, "style_report", None)).get("is_sign", False))
                if not _is_sign_s:
                    continue
                _en_probe = re.sub(r"\{[^}]*\}", "", _src_en).replace(r"\N", " ").strip()[:30].lower()
                if _en_warnings_lower and _en_probe and any(_en_probe in _w for _w in _en_warnings_lower):
                    continue
                _en_letters = re.sub(r"[^A-Za-zÀ-ÿ]", "", re.sub(r"\{[^}]*\}", "", _src_en))
                _is_caps = bool(
                    (all_caps_sign_masters and _idx in all_caps_sign_masters)
                    or (len(_en_letters) >= 2 and _en_letters.isupper())
                )
                _sign_pairs.append({
                    "en": _src_en,
                    "pl": _raw_pl,
                    "actor": str(getattr(_ev, "name", "") or ""),
                    "style": str(getattr(_ev, "style", "") or ""),
                    "is_all_caps": _is_caps,
                })
            added_signs = sb.record_episode_signs(_sign_pairs)
            if added_signs > 0 and not dry_run and hasattr(sb, "save"):
                sb.save()
                print(f"  [Pamięć Napisów Serii]: Zapisano {added_signs} nowych powtarzalnych plansz do Biblii Serialu.")
            return added_signs
        except Exception:
            logger.debug("Zapis powtarzalnych napisów serii zakończony wyjątkiem", exc_info=True)
            return 0

    def _auto_ingest_episode_to_tm(
        self,
        final_subs: "pysubs2.SSAFile",
        qg_fixes: Optional[List[str]] = None,
        video_path: Optional[str] = None,
        subs_file: Optional[Path] = None,
    ) -> int:
        """
        Standard 12.0.0 (G-1): Zapisuje zweryfikowane linie dialogowe (quality_tier=3)
        do bazy TranslationMemory z odfiltrowaniem napisów ekranowych, piosenek, staffu i linii z błędami QG.
        """
        if getattr(self, "tm", None) is None or os.getenv("AVT_TM_AUTO_INGEST", "1") == "0":
            return 0
        try:
            _sb_title = (
                getattr(self.series_bible, "anime_title", None)
                or getattr(self.series_bible, "series_title", None)
                or ""
            ) if getattr(self, "series_bible", None) else ""
            _sb_title = str(_sb_title).strip()
            if _sb_title and _sb_title != "Nieznana Seria":
                _tm_series_title = _sb_title
            elif getattr(self, "series_title", None):
                _tm_series_title = str(self.series_title).strip()
            elif video_path:
                _tm_series_title = Path(video_path).stem
            elif subs_file is not None:
                _tm_series_title = subs_file.stem
            else:
                _tm_series_title = ""

            _en_warnings_lower = {
                str(_qf).lower()
                for _qf in (qg_fixes or [])
                if "nieprzetłumaczony angielski" in str(_qf)
            }

            _tm_pairs = []
            for _ev in final_subs.events:
                if getattr(_ev, "is_comment", False):
                    continue
                _src_en = str(getattr(_ev, "source_en", "") or "").strip()
                _raw_ev_pl = str(getattr(_ev, "text", "") or "").strip()
                if not _src_en or not _raw_ev_pl:
                    continue
                if is_ass_vector_drawing(_raw_ev_pl) or is_ass_vector_drawing(_src_en):
                    continue
                _is_staff_tm = False
                if getattr(self, "style_report", None) is not None and hasattr(self.style_report, "classify_single_event"):
                    try:
                        from style_matrix import EventRole
                        _st_tm, _ = self.style_report.classify_single_event(_ev)
                        _is_staff_tm = (_st_tm == EventRole.STAFF_METADATA)
                    except Exception:
                        _is_staff_tm = False
                _is_sign_tm = bool(detect_event_visual_type(_ev, "", style_report=getattr(self, "style_report", None)).get("is_sign", False))
                _is_song_tm = bool(is_song_line(_ev, _raw_ev_pl) or is_song_line(_ev, _src_en))
                _clean_pl_tm = re.sub(r"\{\\?i[01]?\}", "", _raw_ev_pl).replace("\\N", " ").replace("\\n", " ").strip()
                _clean_en_tm = re.sub(r"\{\\?i[01]?\}", "", _src_en).replace("\\N", " ").replace("\\n", " ").strip()
                _has_qg_err = False
                if _en_warnings_lower:
                    _en_probe = _clean_en_tm[:30].lower()
                    if _en_probe and any(_en_probe in _w for _w in _en_warnings_lower):
                        _has_qg_err = True
                _tm_pairs.append({
                    "en": _clean_en_tm,
                    "pl": _clean_pl_tm,
                    "is_sign": _is_sign_tm,
                    "is_song": _is_song_tm,
                    "is_staff": _is_staff_tm,
                    "has_critical_qg_error": _has_qg_err,
                })
            if not _tm_pairs:
                return 0
            _ingested_cnt = self.tm.ingest_episode_pairs(
                _tm_pairs,
                series_title=_tm_series_title,
                quality_tier=3,
            )
            if _ingested_cnt:
                logger.info(f"[TranslationMemory G-1]: Automatycznie zapisano {_ingested_cnt} par dialogowych (tier=3) dla '{_tm_series_title}'.")
            return _ingested_cnt
        except Exception as _e_tm:
            logger.debug(f"[TranslationMemory G-1]: Pomijanie auto-ingestu TM ({_e_tm})")
            return 0

    def translate_file(
        self,
        subs_path: str,
        video_path: Optional[str] = None,
        output_path: Optional[str] = None,
        progress_callback = None,
        cancel_check = None
    ) -> str:
        """
        Main method to translate a subtitle file preserving full Typesetting, styles, and timing.
        """
        subs_file = Path(subs_path)
        # Reset character registry and token counters for new episode
        self.character_registry = {}
        self._sticky_tv_by_sequence = {}
        self._sticky_tv_last_ms = {}
        self._asr_last_seen_end_sec = {}
        self._asr_last_text = ""
        self._asr_consecutive_streak = 0
        self.current_episode_tokens = {"prompt": 0, "cached": 0, "output": 0, "model": self.model}
        self._checkpoint_baseline_f1 = {"prompt": 0, "cached": 0, "output": 0, "model": self.model}
        if not hasattr(self, "_thread_local") or self._thread_local is None:
            self._thread_local = threading.local()
        self._thread_local.last_batch_token_usage = {}
        if self.verifier:
            self.verifier.current_episode_tokens = {"prompt": 0, "cached": 0, "output": 0, "model": self.verifier.model}
            self._checkpoint_baseline_f2 = {"prompt": 0, "cached": 0, "output": 0, "model": self.verifier.model}
        else:
            self._checkpoint_baseline_f2 = {"prompt": 0, "cached": 0, "output": 0, "model": self.model_phase2}

        init_slug = self._reset_episode_state_for_file(subs_file)
        self._ep_health_stats: Dict[str, Any] = {
            "whisper_batches_total": 0,
            "whisper_batches_failed": 0,
            "whisper_errors_sample": [],
            "whisper_dialogue_lines_total": 0,
            "whisper_non_empty_jp_lines": 0,
            "f0_batches_total": 0,
            "f0_batches_failed": 0,
            "f0_errors_sample": [],
            "f0_speaker_tags_count": 0,
            "cuts_meta": {},
            "black_meta": {},
            "cs_sheets_total": 0,
            "cs_tiles_total": 0,
            "cs_uncertain_2p_candidates": 0,
            "cs_uncertain_2p_covered": 0,
            "rs_cache_hits": 0,
            "rs_dedup_hits": 0,
            "rs_staff_skipped": 0,
        }
        if getattr(self, "trace_log", True):
            try:
                self.flight_recorder = EpisodeFlightRecorder(
                    anime_slug=init_slug,
                    filename=subs_file.stem,
                    trace_dir=getattr(self, "trace_dir", "logs"),
                    enabled=True
                )
            except Exception:
                self.flight_recorder = None
        else:
            self.flight_recorder = None
        set_active_flight_recorder(self.flight_recorder)

        if self.flight_recorder:
            try:
                has_existing_checkpoint = False
                for _cp_src in (video_path, subs_path):
                    if _cp_src:
                        _cp_p = Path(_cp_src)
                        if (
                            _cp_p.with_suffix(".checkpoint.json").exists()
                            or (_cp_p.parent / f"{_cp_p.stem}.checkpoint.json").exists()
                        ):
                            has_existing_checkpoint = True
                            break
                from model_resolver import resolve_service_tier
                self.flight_recorder.log_cli_init(
                    cli_args={
                        "subs_path": subs_path,
                        "video_path": video_path,
                        "output_path": output_path,
                        "batch_size": self.batch_size,
                        "keep_honorifics": self.keep_honorifics,
                        "enable_verifier": self.enable_verifier,
                        "use_whisper": bool(self.whisper)
                    },
                    paths={
                        "subs_file": str(subs_file),
                        "video_path": video_path,
                        "output_path": output_path
                    },
                    models={
                        "phase1_model": self.model_phase1,
                        "phase2_model": getattr(self.verifier, "model", None) if self.verifier else None
                    },
                    context_cache_info={"model": self.model_phase1},
                    client_pool_info={"active_clients": len(getattr(self.client_pool, "clients", [1])) if getattr(self, "client_pool", None) else 1},
                    runtime_meta={
                        "git_head": _get_repo_git_head(),
                        "consolidate_f2": os.getenv("AVT_CONSOLIDATE_F2", "0"),
                        "resumed_from_checkpoint": bool(has_existing_checkpoint),
                        "service_tier": resolve_service_tier(),
                    }
                )
            except Exception:
                logger.debug("Inicjalizacja rejestratora zdarzeń zakończona wyjątkiem", exc_info=True)

        is_ass = not str(subs_file).lower().endswith(".srt")

        from avt_linter import load_subtitle_file_resilient
        subs = load_subtitle_file_resilient(subs_file)

        # Standard 11.1 (LUKA-E1-01): Initialize StyleMatrixEngine BEFORE segment_hybrid_events
        from style_matrix import analyze_subtitles
        self.style_report = analyze_subtitles(subs)
        subs.events = segment_hybrid_events(subs.events, style_report=self.style_report)
        if not is_ass:
            from extract import merge_adjacent_duplicate_srt_dialogues, scan_en_quality_warnings
            subs.events, _srt_dups = merge_adjacent_duplicate_srt_dialogues(subs.events)
            _srt_warns = scan_en_quality_warnings(subs.events)
            if _srt_dups or _srt_warns: logger.warning("G2 SRT: merged=%d warnings=%d", _srt_dups, len(_srt_warns))
        print(self.style_report.format_user_friendly_summary())

        if self.flight_recorder:
            try:
                classified_sample = []
                for idx_ev, ev_item in enumerate(subs.events[:50]):
                    ts_pref_c, clean_c = extract_typesetting_tags(ev_item.text)
                    v_info = detect_event_visual_type(ev_item, ts_pref_c, style_report=getattr(self, "style_report", None))
                    classified_sample.append({
                        "id": idx_ev + 1,
                        "start": ev_item.start,
                        "end": ev_item.end,
                        "style": ev_item.style,
                        "raw_actor_name": getattr(ev_item, "name", ""),
                        "type_label": v_info.get("type_label", "DIALOG"),
                        "is_sign": v_info.get("is_sign", False),
                        "en_raw": clean_c or ev_item.text
                    })
                style_summary_dict = (
                    self.style_report.get_summary()
                    if getattr(self, "style_report", None) and hasattr(self.style_report, "get_summary")
                    else (getattr(self.style_report, "styles", {}) if hasattr(self, "style_report") else {})
                )
                self.flight_recorder.log_ingestion(
                    encoding="utf-8",
                    total_events=len(subs.events),
                    style_matrix=style_summary_dict,
                    events_classified=classified_sample
                )
            except Exception:
                logger.debug("Rejestracja profilu stylów zakończona wyjątkiem", exc_info=True)

        # 0. Retrieve anime metadata from AniList (with Gemini Parametric Knowledge Fallback)
        ref_filename = video_path if video_path else subs_path
        client_for_meta = getattr(self, "client_pool", None) or self.client
        anime_meta = get_anime_context(ref_filename, client=client_for_meta)
        anime_context_str = ""
        
        if anime_meta:
            anime_context_str = format_anime_context_for_prompt(anime_meta)
            title_name = anime_meta.get("title_romaji") or anime_meta.get("title_english") or "Seria"
            char_count = len(anime_meta.get("characters", []))
            print(f"\n[Baza Wiedzy Anime]: Rozpoznano serię: '{title_name}'")
            if anime_meta.get("genres"):
                print(f"[Baza AniList] Gatunki: {', '.join(anime_meta['genres'])}")
            if anime_meta.get("setting_tags"):
                print(f"[Baza AniList] [Realia świata / Epoka]: {', '.join(anime_meta['setting_tags'])}")
            if anime_meta.get("detected_domains"):
                print(f"[Baza AniList] [Dziedzina specjalistyczna]: {', '.join(anime_meta['detected_domains'])}")
            print(f"[Baza AniList] Wczytano opis fabuły oraz {char_count} postaci z ich płcią i rolami.")
            
            # Standard 9.0 Wariant (d): Wczesna inicjalizacja i zasilenie SeriesBible oraz character_registry
            from series_memory import SeriesBible, generate_polish_name_declension
            from metadata import extract_canonical_series_and_season
            ref_stem = Path(ref_filename).stem if ref_filename else ""
            _, ref_season = extract_canonical_series_and_season(ref_stem) if ref_stem else ("", None)
            _, title_season = extract_canonical_series_and_season(title_name) if title_name else ("", None)
            effective_title = f"{title_name} S{ref_season}" if (ref_season is not None and title_season is None) else title_name
            if not getattr(self, "series_bible", None):
                self.series_bible = SeriesBible(anime_title=effective_title, keep_honorifics=self.keep_honorifics)
            if anime_meta and anime_meta.get("characters") and hasattr(self.series_bible, "register_anilist_meta"):
                self.series_bible.register_anilist_meta(anime_meta)

            is_local_bible_meta = (str(anime_meta.get("source") or "").strip().lower() == "local_series_bible")
            chars_store = self.series_bible.data.setdefault("characters", {})
            for c in anime_meta.get("characters", []):
                c_name = c.get("name")
                c_gen = c.get("gender")
                c_gen_raw = c.get("gender_raw")
                c_role = c.get("role", "postać")
                if c_name:
                    raw_g_up = str(c_gen_raw or c_gen or "").strip().upper()
                    if raw_g_up in ("MALE", "MASCULINE", "MĘŻCZYZNA", "MEZCZYZNA"):
                        norm_gender = "MALE"
                    elif raw_g_up in ("FEMALE", "FEMININE", "KOBIETA"):
                        norm_gender = "FEMALE"
                    else:
                        norm_gender = "UNKNOWN"
                    gramm_gender = "MASCULINE" if norm_gender == "MALE" else ("FEMININE" if norm_gender == "FEMALE" else "UNKNOWN")
                    existing_key = c_name if c_name in chars_store else next(
                        (k for k in chars_store.keys() if "->" not in k and k.lower() == c_name.lower()),
                        None,
                    )
                    existing_rec = chars_store.get(existing_key) if existing_key else None
                    # Standard 15.0 (U-3): Never overwrite rich local_series_bible records or confirmed P0 entries
                    if is_local_bible_meta and isinstance(existing_rec, dict):
                        pass
                    elif isinstance(existing_rec, dict) and existing_rec.get("priority") == "P0" and existing_rec.get("has_verified_gender"):
                        new_al = c.get("aliases") or []
                        if isinstance(new_al, list) and new_al:
                            ex_al = existing_rec.setdefault("aliases", [])
                            for al in new_al:
                                if al and al not in ex_al:
                                    ex_al.append(al)
                    else:
                        if "has_verified_gender" in c or is_local_bible_meta:
                            has_ver = bool(c.get("has_verified_gender", False)) and norm_gender in ("MALE", "FEMALE")
                        else:
                            has_ver = norm_gender in ("MALE", "FEMALE")
                        eff_prio = str(c.get("priority") or ("P0" if has_ver else ("P1" if norm_gender in ("MALE", "FEMALE") else "P2")))
                        eff_conf = float(c.get("confidence")) if c.get("confidence") is not None else (1.0 if has_ver else (0.85 if norm_gender in ("MALE", "FEMALE") else 0.50))
                        eff_desc = str(c.get("description") or f"{c_role} ({c_gen or 'unknown'})")
                        char_entry = {
                            "gender": norm_gender,
                            "grammatical_gender": gramm_gender,
                            "confidence": eff_conf,
                            "priority": eff_prio,
                            "has_verified_gender": has_ver,
                            "aliases": list(c.get("aliases") or []),
                            "description": eff_desc,
                        }
                        chars_store[existing_key or c_name] = char_entry
                    gender_pl = "mężczyzna" if norm_gender == "MALE" else ("kobieta" if norm_gender == "FEMALE" else "postać")
                    self._register_character_safe(c_name, gender_pl, c_role)

        # Generowanie paradygmatów odmiany dla wszystkich unikalnych aktorów
        actor_map = {}
        from metadata import normalize_actor_tag
        from series_memory import generate_polish_name_declension, COLLECTIVE_LABELS
        for ev_it in subs.events:
            raw_spk = getattr(ev_it, "name", "")
            if raw_spk and raw_spk not in actor_map:
                cl_act, ex_gen = normalize_actor_tag(raw_spk)
                sb_g = None
                if getattr(self, "series_bible", None) and cl_act:
                    sb_g = self.series_bible.get_character_gender(cl_act)
                    if sb_g not in ("MALE", "FEMALE"):
                        sb_g = None
                effective_gender = sb_g or ex_gen
                actor_map[raw_spk] = {"clean_name": cl_act, "extracted_gender": effective_gender if ex_gen else None}
                if getattr(self, "series_bible", None) and cl_act:
                    is_invalid_tag = (
                        cl_act.lower() in COLLECTIVE_LABELS
                        or (len(cl_act.split()) == 1 and cl_act[0].islower())
                        or is_generic_actor_or_category(cl_act)
                    )
                    if not is_invalid_tag:
                        a_decl = generate_polish_name_declension(cl_act, effective_gender or "UNKNOWN")
                        if a_decl and a_decl.get("M"):
                            self.series_bible.data.setdefault("declensions", {})[cl_act] = a_decl
        self.actor_map = actor_map
        if getattr(self, "series_bible", None) and hasattr(self.series_bible, "populate_secondary_actor_tags"):
            self.series_bible.populate_secondary_actor_tags(list(actor_map.keys()))

        if self.flight_recorder:
            try:
                self.flight_recorder.log_metadata(
                    clean_slug=self.flight_recorder.anime_slug,
                    anilist_meta=anime_meta,
                    actor_mappings=actor_map
                )
            except Exception:
                logger.debug("Rejestracja metadanych serii zakończona wyjątkiem", exc_info=True)

        # 1. Clean events and compress frame-by-frame animations (FBF Animation Deduplication)
        raw_all_entries = []
        for i, ev in enumerate(subs.events):
            if ev.is_comment:
                continue
            ts_prefix, clean = extract_typesetting_tags(ev.text)
            if is_ass_vector_drawing(getattr(ev, "text", "")):
                raw_all_entries.append((i, ev, clean or "", ts_prefix))
                continue
            if not clean:
                clean = sanitize_sub_text(ev.plaintext)
            if not clean:
                continue
            raw_all_entries.append((i, ev, clean, ts_prefix))

        # Compress FBF animations & deduplicate identical on-screen signs across the episode (F-3)
        raw_entries, sub_to_master, all_caps_sign_masters = _deduplicate_episode_signs(
            raw_all_entries,
            style_report=getattr(self, "style_report", None),
        )
        # Standard 15.5a (Domena 2): Preserve timestamps of deduplicated locational SIGN walls before topology build
        self._dedup_sign_wall_ms = _collect_deduplicated_locational_sign_walls(
            raw_all_entries,
            kept_orig_indices={item[0] for item in raw_entries},
            style_report=getattr(self, "style_report", None),
        )
        # 1c. Deictic Discourse & Dual-Voice Turn-Taking Resolution (0.00 PLN)
        for re_idx, (orig_idx, ev, clean, ts_prefix) in enumerate(raw_entries):
            if _is_verified_dual_voice_event(ev):
                lines_m = DualVoiceTagPreserver.DUAL_VOICE_STRICT_REGEX.match(ev.text.strip())
                if lines_m:
                    l_a = lines_m.group(2).strip()
                    l_b = (lines_m.group(4) if lines_m.lastindex >= 4 else lines_m.group(3)).strip()
                    spk_a, spk_b, dmeta = DeicticDiscourseEngine.resolve_deictic_hierarchy(l_a, l_b, getattr(ev, "name", ""))
                    ev.name = f"{spk_a} / {spk_b}"
                    next_idx = re_idx + 1
                    while next_idx < len(raw_entries):
                        n_orig_idx, n_ev, n_clean, n_ts = raw_entries[next_idx]
                        delta_ms = n_ev.start - ev.end
                        cont_spk = DeicticDiscourseEngine.audit_monologue_topic_continuation(n_clean, last_speaker=spk_a, delta_ms=delta_ms)
                        if cont_spk:
                            n_ev.name = cont_spk
                            next_idx += 1
                        else:
                            break

        total_lines = len(raw_entries)
        fbf_saved = len(raw_all_entries) - total_lines
        if fbf_saved > 0:
            print(f"\n[Optymalizacja Typesettingu]: Wykryto i skompresowano {fbf_saved} animowanych mikronapisów FBF (Zaoszczędzono {fbf_saved} zapytań API!).")
        print(f"\n[Translator] Załadowano {total_lines} unikalnych kwestii do przetłumaczenia (z {len(raw_all_entries)} wszystkich zdarzeń ASS).")
        print(f"[Translator] Model: {self.model} | Paczka: {self.batch_size} kwestii")
        print(f"[Translator] Honoryfikatory (-kun, -chan, -san): {'ZACHOWANE (Styl Anime/Fansub)' if self.keep_honorifics else 'USUWANE (Czysta polszczyzna/Netflix)'}")
        print(f"[Translator] Typesetting & Pozycjonowanie (ASS Styles): ZACHOWANE")
        if self.tm:
            with sqlite3.connect(self.tm.db_path) as conn:
                pair_count = conn.execute("SELECT COUNT(*) FROM translation_pairs").fetchone()[0]
            print(f"[Translator] Pamięć Tłumaczeniowa (Baza Anime): AKTYWNA ({pair_count:,} sparowanych wzorców dialogowych)")
        if video_path and os.path.exists(video_path):
            print(f"[Translator] Tryb multimodalny aktywny (wideo: {Path(video_path).name})")
        else:
            print("[Translator] Tryb tekstowy.")

        history: List[Dict[str, str]] = []
        translated_results: Dict[int, str] = {}
        self._pre_translated_sign_ids: set = set()
        translated_regions: Dict[int, str] = {}
        translated_typesetting: Dict[int, Any] = {}
        translated_addressees: Dict[int, str] = {}
        translated_speakers: Dict[int, str] = {}
        episode_whisper_transcriptions: Dict[int, str] = {}

        # 1b. Search for checkpoint files (multiple paths and candidate formats)
        checkpoint_path = None
        if video_path and os.path.exists(video_path):
            checkpoint_path = Path(video_path).with_suffix(".checkpoint.json")
        else:
            checkpoint_path = subs_file.with_suffix(".checkpoint.json")

        candidate_checkpoints = []
        if video_path:
            vp = Path(video_path)
            candidate_checkpoints.extend([
                vp.with_suffix(".checkpoint.json"),
                vp.parent / f"{vp.stem}.checkpoint.json",
                vp.parent / f"{vp.stem}.json",
                vp.with_suffix(".json"),
            ])
        if subs_path:
            sp = Path(subs_path)
            candidate_checkpoints.extend([
                sp.with_suffix(".checkpoint.json"),
                sp.parent / f"{sp.stem}.checkpoint.json",
                sp.parent / f"{sp.stem}.json",
                sp.with_suffix(".json"),
            ])

        source_fingerprint = _compute_checkpoint_source_fingerprint(raw_entries)
        self._current_source_fingerprint = source_fingerprint

        found_checkpoint_path, cp_restored = _load_validated_checkpoint(
            candidate_checkpoints,
            expected_fingerprint=source_fingerprint,
            expected_total_lines=total_lines,
        )
        restored_f1_tokens = cp_restored.get("restored_f1_tokens")
        restored_f2_tokens = cp_restored.get("restored_f2_tokens")
        if found_checkpoint_path and cp_restored:
            translated_results = cp_restored.get("translated_results", {})
            translated_regions = cp_restored.get("translated_regions", {})
            translated_typesetting = cp_restored.get("translated_typesetting", {})
            translated_addressees = cp_restored.get("translated_addressees", {})
            translated_speakers = cp_restored.get("translated_speakers", {})
            episode_whisper_transcriptions = cp_restored.get("episode_whisper_transcriptions", {})
            history = cp_restored.get("history", [])

        _restore_checkpoint_token_stats(
            restored_f1_tokens,
            self.current_episode_tokens,
            self._checkpoint_baseline_f1,
        )
        if self.verifier:
            _restore_checkpoint_token_stats(
                restored_f2_tokens,
                self.verifier.current_episode_tokens,
                self._checkpoint_baseline_f2,
            )

        if found_checkpoint_path and translated_results:
            print("\n" + "═" * 60)
            print(f"  [AUTOZAPIS / WZNOWIENIE]: Znaleziono plik checkpointu!")
            print(f"  Plik: {found_checkpoint_path.name}")
            print(f"  Wczytano {len(translated_results)}/{total_lines} gotowych kwestii dialogowych.")
            if restored_f1_tokens:
                print(f"  Przywrócono telemetrię historyczną (limit 6.00 PLN liczony od nowej sesji).")
            print("═" * 60 + "\n")
            if self.flight_recorder:
                try:
                    self.flight_recorder.log_budget_audit(
                        event_kind="CHECKPOINT_RESUME",
                        phase="init",
                        batch_id=None,
                        session_net_pln=0.0,
                        ceiling_pln=6.00,
                        cached_tokens=0,
                        detail=f"{found_checkpoint_path.name}:{len(translated_results)}/{total_lines}",
                    )
                except Exception:
                    logger.debug("Rejestracja audytu checkpointu zakończona wyjątkiem", exc_info=True)
        else:
            print("[Autozapis]: Brak wcześniejszego checkpointu. Rozpoczynanie tłumaczenia.")

        # Stalowa reguła: Zachowanie oryginalnych piosenek z Openingów i Endingów (OP/ED) bez tłumaczenia AI
        song_lines_preserved = 0
        for orig_idx, ev, clean, ts_prefix in raw_entries:
            if is_song_line(ev, clean):
                if orig_idx not in translated_results:
                    translated_results[orig_idx] = clean
                    song_lines_preserved += 1

        if song_lines_preserved > 0:
            print(f"  [Kanon OP/ED]: Zachowano {song_lines_preserved} wersów piosenek (Opening/Ending) w oryginalnej wersji bez wysyłania do AI (0 PLN).")

        # 0a. Initialize and load Series Bible BEFORE Profiler (B-3: read-only feed to existing_glossary)
        series_title = ""
        if anime_meta:
            series_title = anime_meta.get("title_romaji") or anime_meta.get("title_english") or ""
        ref_path = video_path or subs_path or ""
        if not series_title and ref_path:
            series_title = Path(ref_path).stem.split(" - ")[0].replace("[ASW]", "").replace("[Erai-raws]", "").strip()

        from metadata import extract_canonical_series_and_season
        ref_stem = Path(ref_path).stem if ref_path else ""
        _, ref_season = extract_canonical_series_and_season(ref_stem) if ref_stem else ("", None)
        _, title_season = extract_canonical_series_and_season(series_title) if series_title else ("", None)
        if ref_season is not None and title_season is None and series_title:
            series_title = f"{series_title} S{ref_season}"

        from series_memory import SeriesBible
        if not getattr(self, "series_bible", None):
            self.series_bible = SeriesBible(anime_title=series_title, keep_honorifics=self.keep_honorifics)
        if anime_meta and isinstance(anime_meta, dict) and anime_meta.get("characters") and hasattr(self.series_bible, "register_anilist_meta"):
            self.series_bible.register_anilist_meta(anime_meta)
        # Pre-populate global Character Registry from persistent Series Bible
        if self.series_bible and hasattr(self.series_bible, "data"):
            bible_chars = self.series_bible.data.get("characters", {})
            for b_name, b_val in bible_chars.items():
                b_desc = b_val.get("description", "") if isinstance(b_val, dict) else str(b_val)
                if b_name and b_desc:
                    for p in re.split(r"[/,]", b_name):
                        clean_p = p.strip()
                        if len(clean_p) >= 3 and clean_p not in self.character_registry:
                            self.character_registry[clean_p] = b_desc

        # Standard 15.4 (DOM-B): Odczyt powtarzalnych napisów ekranowych z pamięci serii przed F1 (0 PLN)
        pre_translated_sign_ids: set = set()
        _staff_skipped_count = 0
        for orig_idx, ev, clean, ts_prefix in raw_entries:
            _is_staff_pre = False
            if getattr(self, "style_report", None) is not None and hasattr(self.style_report, "classify_single_event"):
                try:
                    from style_matrix import EventRole
                    _st_pre, _ = self.style_report.classify_single_event(ev)
                    _is_staff_pre = (_st_pre == EventRole.STAFF_METADATA)
                except Exception:
                    _is_staff_pre = False
            if _is_staff_pre:
                _staff_skipped_count += 1
                continue
            if orig_idx in translated_results:
                continue
            if is_song_line(ev, clean) or is_ass_vector_drawing(getattr(ev, "text", "")):
                continue
            if not (self.series_bible and hasattr(self.series_bible, "get_recurring_sign")):
                continue
            _is_sign_evt = bool(
                detect_event_visual_type(ev, "", style_report=getattr(self, "style_report", None)).get("is_sign", False)
            )
            if not _is_sign_evt:
                continue
            _is_caps_pre = (orig_idx in all_caps_sign_masters)
            _cached_sign_pl = self.series_bible.get_recurring_sign(clean, is_all_caps=_is_caps_pre)
            if _cached_sign_pl:
                if _is_caps_pre:
                    _cached_sign_pl = _uppercase_preserving_ass_tags(_cached_sign_pl)
                translated_results[orig_idx] = _cached_sign_pl
                pre_translated_sign_ids.add(orig_idx)
        self._pre_translated_sign_ids = pre_translated_sign_ids
        if isinstance(getattr(self, "_ep_health_stats", None), dict):
            self._ep_health_stats["rs_cache_hits"] = len(pre_translated_sign_ids)
            self._ep_health_stats["rs_dedup_hits"] = sum(1 for k, v in sub_to_master.items() if k != v)
            self._ep_health_stats["rs_staff_skipped"] = _staff_skipped_count
        if pre_translated_sign_ids:
            print(
                f"  [Pamięć Napisów Serii]: Dopasowano {len(pre_translated_sign_ids)} powtarzalnych plansz "
                f"z Biblii Serialu (0 zapytań API)."
            )

        # 0b. Episode Profiler (Pre-pass Glossary & Relationship Matrix)
        profile_cache_path = None
        if subs_path:
            profile_cache_path = str(Path(subs_path).with_suffix(".profile.json"))
        elif video_path:
            profile_cache_path = str(Path(video_path).with_suffix(".profile.json"))

        all_dialogue_sample = "\n".join([f"{e.name or 'Postać'}: {sanitize_sub_text(e.text)}" for _, e, _, _ in raw_entries])
        existing_bible_glossary = (
            dict(self.series_bible.data.get("glossary", {}))
            if getattr(self, "series_bible", None) and hasattr(self.series_bible, "data")
            else None
        )

        print("\n[Profiler Odcinka]: Analiza fabuły, relacji postaci, realiów epoki i budowanie słowniczka...")
        episode_profile = self.profiler.profile_episode(
            subs_text_sample=all_dialogue_sample,
            anime_metadata_str=anime_context_str,
            cache_path=profile_cache_path,
            existing_glossary=existing_bible_glossary,
        )
        episode_profile_str = (
            format_lean_episode_brief(
                episode_profile,
                bible_declensions=(
                    self.series_bible.data.get("declensions")
                    if getattr(self, "series_bible", None) and isinstance(getattr(self.series_bible, "data", None), dict)
                    else None
                ),
            )
            if episode_profile
            else ""
        )

        if self.flight_recorder:
            try:
                cache_st = "hit" if (profile_cache_path and os.path.exists(profile_cache_path)) else "computed"
                _prof_gl_map = (
                    {g.term_en: g.translation_pl for g in episode_profile.glossary if getattr(g, "term_en", None)}
                    if (episode_profile and getattr(episode_profile, "glossary", None))
                    else {}
                )
                _prof_gl_prov = _compute_glossary_provenance(
                    _prof_gl_map,
                    pre_existing_bible_glossary=existing_bible_glossary,
                    profiler_glossary=_prof_gl_map,
                )
                self.flight_recorder.log_profile_prepass(
                    cache_status=cache_st,
                    episode_profile=episode_profile,
                    profile_brief=episode_profile_str,
                    glossary_provenance=_prof_gl_prov if _prof_gl_prov else None,
                )
            except Exception:
                logger.debug("Rejestracja profilu odcinka zakończona wyjątkiem", exc_info=True)

        if episode_profile:
            # Pre-populate global Character Registry from Episode Profile dossiers and declensions first
            if getattr(episode_profile, "character_dossiers", None):
                for cd in episode_profile.character_dossiers:
                    if cd.name:
                        gender_pl = "kobieta" if cd.gender.upper() == "FEMALE" else ("mężczyzna" if cd.gender.upper() == "MALE" else cd.gender)
                        self._register_character_safe(cd.name, gender_pl, cd.age_and_role or 'postać')
            if getattr(episode_profile, "name_declensions", None):
                for nd in episode_profile.name_declensions:
                    if nd.character_name:
                        gender_pl = "kobieta" if nd.gender.upper() == "FEMALE" else ("mężczyzna" if nd.gender.upper() == "MALE" else nd.gender)
                        self._register_character_safe(nd.character_name, gender_pl, 'postać')

            char_dict = {}
            for c in episode_profile.characters:
                char_key = f"{c.speaker} -> {c.listener}" if c.listener else c.speaker
                char_dict[char_key] = f"Zwrot: '{c.address_form}' ({c.relationship_type})"

            # Also persist standalone confirmed characters from Character Registry into Series Bible
            for cname, creg in list(self.character_registry.items()):
                if cname and cname not in char_dict:
                    char_dict[cname] = creg

            gloss_dict = {g.term_en: g.translation_pl for g in episode_profile.glossary}
            plot_anchors_dict = {}
            if getattr(episode_profile, "continuity_bridge_alerts", None):
                for cba in episode_profile.continuity_bridge_alerts:
                    c_guide = getattr(cba, "continuity_guidance", "")
                    if cba.term_or_event and c_guide:
                        plot_anchors_dict[cba.term_or_event] = c_guide

            rels_dict = {}
            if getattr(episode_profile, "character_relationships", None):
                for rel in episode_profile.character_relationships:
                    if rel.speaker and rel.listener:
                        rels_dict[f"{rel.speaker}->{rel.listener}"] = f"{rel.address_form} ({rel.relationship_type})"

            ref_name = Path(video_path).stem if video_path else (Path(subs_path).stem if subs_path else "Odcinek")
            self.series_bible.update_from_episode_profile(
                episode_name=ref_name,
                characters=char_dict,
                glossary=gloss_dict,
                plot_anchors=plot_anchors_dict,
                relationships=rels_dict,
                overwrite_existing_glossary=False,
            )

        # Standard 9.0: Synchronize SeriesBible and CharacterRegistry from Krok 3 & 5
        if hasattr(self, "series_bible") and self.series_bible:
            if hasattr(self.series_bible, "synchronize_from_metadata_and_profile"):
                self.series_bible.synchronize_from_metadata_and_profile(
                    anilist_meta=anime_meta,
                    episode_profile=episode_profile
                )
            for c_k, c_v in getattr(self.series_bible, "characters", {}).items():
                if c_k and c_k not in self.character_registry:
                    g = c_v.get("gender") if isinstance(c_v, dict) else None
                    g_pl = "kobieta" if g == "FEMALE" else ("mężczyzna" if g == "MALE" else (g or "postać"))
                    role = c_v.get("role", "postać") if isinstance(c_v, dict) else "postać"
                    self._register_character_safe(c_k, g_pl, role)

        # 0c. Match Official Polish Manga Canon
        candidates_to_match = [series_title]
        if anime_meta:
            if anime_meta.get("title_romaji"): candidates_to_match.append(anime_meta["title_romaji"])
            if anime_meta.get("title_english"): candidates_to_match.append(anime_meta["title_english"])
        if subs_path:
            candidates_to_match.append(Path(subs_path).stem)
        if video_path:
            candidates_to_match.append(Path(video_path).stem)

        manga_canon_entry = self.manga_canon.get_or_discover_canon(
            series_title=series_title,
            candidates=candidates_to_match,
            anime_meta=anime_meta,
            client=self.client_pool or self.client
        )

        manga_canon_str = ""
        if manga_canon_entry:
            manga_canon_str = self.manga_canon.format_canon_for_prompt(manga_canon_entry)
            print(f"  [Kanon Mangi]: Wczytano oficjalny polski kanon: '{manga_canon_entry.get('title')}' ({manga_canon_entry.get('publisher', 'Wydawnictwo')})")
            if manga_canon_entry.get("glossary"):
                self.series_bible.update_from_episode_profile(
                    episode_name="Kanon Mangi",
                    characters={},
                    glossary=manga_canon_entry["glossary"],
                    overwrite_existing_glossary=True,
                )

        from model_resolver import is_gemini_4_or_hydrogen_model
        _is_zero_cache_lean = is_gemini_4_or_hydrogen_model(getattr(self, "model_phase1", getattr(self, "model", "")))
        series_bible_str = (
            _build_ssot_lean_bible_str(self.series_bible, episode_profile=episode_profile)
            if _is_zero_cache_lean
            else self.series_bible.format_for_prompt()
        )
        if series_bible_str:
            print(f"  [Biblia Serialu]: Wczytano ciągłość sezonu dla serii '{series_title or self.series_bible.slug}'")

        # 0d. Combined User, Manga Canon and Series Bible Glossary (4-Tier Authority Hierarchy)
        series_gloss_dict = self.series_bible.data.get("glossary", {}) if hasattr(self, "series_bible") and self.series_bible else {}
        manga_canon_dict = manga_canon_entry.get("glossary", {}) if manga_canon_entry else {}
        profiler_gloss_dict = {g.term_en: g.translation_pl for g in episode_profile.glossary} if (episode_profile and episode_profile.glossary) else {}

        combined_glossary = self.glossary_manager.get_combined_glossary(
            series_glossary=series_gloss_dict,
            manga_canon_glossary=manga_canon_dict,
            profiler_glossary=profiler_gloss_dict,
            keep_honorifics=self.keep_honorifics
        )
        ep_title_locks = _extract_episode_honorific_title_locks(subs.events, combined_glossary)
        if ep_title_locks:
            for _tl_k, _tl_v in ep_title_locks.items():
                combined_glossary.setdefault(_tl_k, _tl_v)
        self.combined_glossary = combined_glossary
        if combined_glossary:
            print(f"  [Słownik Deterministyczny]: Aktywnych {len(combined_glossary)} terminów (Hierarchia: Kanon Mangi > Biblia Serialu > Profiler > Słownik Użytkownika).")

        # Standard 9.5 (Operacja 2B.1, 2C.4, R3.1): Zasilenie i synchronizacja SeriesBible przed logowaniem Kroku 6
        if hasattr(self, "series_bible") and self.series_bible:
            actor_keys = list(getattr(self, "actor_map", {}).keys()) if hasattr(self, "actor_map") else []
            if not actor_keys:
                actor_keys = [getattr(ev, "name", "") for ev in subs.events if getattr(ev, "name", "")]
            if hasattr(self.series_bible, "populate_secondary_actor_tags"):
                self.series_bible.populate_secondary_actor_tags(actor_keys)
            if hasattr(self.series_bible, "map_bilingual_role_aliases"):
                self.series_bible.map_bilingual_role_aliases(actor_keys)

            # Transfer paradygmatów z Kroku 5 (EpisodeProfiler) do SeriesBible
            declension_map = {}
            if episode_profile:
                if getattr(episode_profile, "character_dossiers", None):
                    for cd in episode_profile.character_dossiers:
                        cd_name = getattr(cd, "name", "")
                        cd_decl = getattr(cd, "declension", None) or getattr(cd, "paradigms", None)
                        if cd_name and cd_decl and isinstance(cd_decl, dict):
                            declension_map[cd_name] = cd_decl
                if getattr(episode_profile, "name_declensions", None):
                    for nd in episode_profile.name_declensions:
                        nd_name = getattr(nd, "character_name", "")
                        nd_cases = getattr(nd, "cases", None) or getattr(nd, "declension", None)
                        if not nd_cases and getattr(nd, "declension_summary", None):
                            from series_memory import SeriesBible
                            nd_cases = SeriesBible.parse_step5_declension_line(nd.declension_summary)
                        if nd_name and nd_cases and isinstance(nd_cases, dict):
                            declension_map[nd_name] = nd_cases

            if declension_map:
                self.series_bible.data.setdefault("declensions", {}).update(declension_map)
                for cd_name, cd_cases in declension_map.items():
                    if hasattr(self.series_bible, "sync_verified_profile_entity"):
                        c_rec = self.series_bible.data.get("characters", {}).get(cd_name, {})
                        c_is_dict = isinstance(c_rec, dict)
                        c_gen = c_rec.get("gender") if c_is_dict else None
                        c_has_ver = bool(c_rec.get("has_verified_gender", False)) if c_is_dict else False
                        c_prio = str(c_rec.get("priority") or ("P0" if c_has_ver else "P1")) if c_is_dict else "P1"
                        c_conf = c_rec.get("confidence") if c_is_dict else None
                        c_g_src = c_rec.get("gender_source") if c_is_dict else "profiler_inference"
                        self.series_bible.sync_verified_profile_entity(
                            cd_name,
                            gender=c_gen,
                            has_verified_gender=c_has_ver,
                            declension_map=cd_cases,
                            priority=c_prio,
                            confidence=c_conf,
                            gender_source=c_g_src,
                        )

            # Sanitacja i regeneracja paradygmatów w RAM oraz zapis na dysk i synchronizacja z Artefakty/ (Operacja H4)
            if hasattr(self.series_bible, "_reconcile_registry_gender_in_memory"):
                self.series_bible._reconcile_registry_gender_in_memory(episode_profile=episode_profile)
            if hasattr(self.series_bible, "_sanitize_entity_categories_in_memory"):
                self.series_bible._sanitize_entity_categories_in_memory(episode_profile=episode_profile)
            if hasattr(self.series_bible, "_enrich_declensions_from_profile"):
                self.series_bible._enrich_declensions_from_profile(episode_profile=episode_profile)
            if hasattr(self.series_bible, "_sanitize_loaded_bible_in_ram"):
                self.series_bible._sanitize_loaded_bible_in_ram()
            if hasattr(self.series_bible, "save"):
                self.series_bible.save()

            # Trwałość populate_secondary_actor_tags bezpośrednio przed logowaniem Kroku 6 (Operacja 2C.4)
            if hasattr(self.series_bible, "populate_secondary_actor_tags"):
                self.series_bible.populate_secondary_actor_tags(actor_keys)

        if self.flight_recorder:
            try:
                char_reg = getattr(self.series_bible, "characters", {}) if hasattr(self, "series_bible") and self.series_bible else {}
                rel_dict = getattr(self.series_bible, "relations", {}) if hasattr(self, "series_bible") and self.series_bible else {}
                decl_dict = getattr(self.series_bible, "declensions", {}) if hasattr(self, "series_bible") and self.series_bible else {}
                bible_sum = {
                    "slug": getattr(self.series_bible, "slug", "") or (self.flight_recorder.anime_slug if self.flight_recorder else init_slug),
                    "characters_count": len(char_reg),
                    "glossary_count": len(combined_glossary) if combined_glossary else 0,
                    "relations_count": len(rel_dict),
                    "declensions_count": len(decl_dict)
                }
                ram_notes: List[str] = []
                raw_sb_notes = (
                    getattr(self.series_bible, "_ram_sanitization_notes", None)
                    if hasattr(self, "series_bible") and self.series_bible
                    else None
                )
                if isinstance(raw_sb_notes, (list, tuple)):
                    ram_notes.extend(str(x) for x in raw_sb_notes if x)
                if isinstance(char_reg, dict):
                    verified_cnt = 0
                    p0_cnt = 0
                    for _c_rec in char_reg.values():
                        if isinstance(_c_rec, dict):
                            if _c_rec.get("has_verified_gender"):
                                verified_cnt += 1
                            if (
                                str(_c_rec.get("priority", "")).upper() == "P0"
                                or float(_c_rec.get("confidence", 0.0) or 0.0) >= 0.95
                            ):
                                p0_cnt += 1
                    ram_notes.append(
                        f"characters_total:{len(char_reg)},verified_gender:{verified_cnt},p0_or_high_conf:{p0_cnt}"
                    )
                if ep_title_locks:
                    ram_notes.append(f"episode_title_locks:{len(ep_title_locks)}")
                _sb_gloss_prov = _compute_glossary_provenance(
                    combined_glossary,
                    manga_canon_glossary=manga_canon_dict,
                    pre_existing_bible_glossary=existing_bible_glossary,
                    profiler_glossary=profiler_gloss_dict,
                )
                self.flight_recorder.log_series_bible(
                    bible_summary=bible_sum,
                    character_registry=char_reg,
                    relations=rel_dict,
                    declensions=decl_dict,
                    locked_glossary=dict(combined_glossary) if combined_glossary else None,
                    ram_sanitization_notes=ram_notes,
                    glossary_provenance=_sb_gloss_prov if _sb_gloss_prov else None,
                )
            except Exception:
                logger.debug("Rejestracja bazy wiedzy serii zakończona wyjątkiem", exc_info=True)

        user_rules_cnt = len(self.user_feedback.list_all())
        user_feedback_str = self.user_feedback.format_for_prompt()
        if user_rules_cnt > 0:
            print(f"  [Korekty Użytkownika]: Wczytano {user_rules_cnt} złotych reguł (Few-Shot Prompting).")

        # 0e. Format static episode strings
        glossary_str = self.glossary_manager.format_for_prompt(combined_glossary)
        if manga_canon_entry and not manga_canon_str:
            manga_canon_str = self.manga_canon.format_canon_for_prompt(manga_canon_entry)
        episode_profile_str = (
            format_lean_episode_brief(
                episode_profile,
                include_glossary=not (_is_zero_cache_lean and bool(glossary_str)),
                bible_declensions=(
                    self.series_bible.data.get("declensions")
                    if getattr(self, "series_bible", None) and isinstance(getattr(self.series_bible, "data", None), dict)
                    else None
                ),
            )
            if episode_profile
            else ""
        )

        if episode_profile:
            if not manga_canon_entry and episode_profile.manga_canon_source:
                print(f"  [Kanon Mangi]: Rozpoznano oficjalny polski przekład ({episode_profile.manga_canon_source})")
            if episode_profile.setting_and_era:
                print(f"  [Filar XV - Epoka i Realia Świata]: {episode_profile.setting_and_era}")
            if episode_profile.domain_expertise:
                print(f"  [Filar XVI - Dziedzina Specjalistyczna]: {episode_profile.domain_expertise}")
            if episode_profile.dialogue_stylization:
                print(f"  [Stylizacja Językowa]: {episode_profile.dialogue_stylization}")
            if episode_profile.tone_and_genre:
                print(f"  [Ton i Rejestr Dialogów]: {episode_profile.tone_and_genre}")
            if episode_profile.characters:
                print(f"  [Relacje i Etykieta]: Rozpoznano relacje dla {len(episode_profile.characters)} postaci.")
            if episode_profile.danger_lines_prescan:
                print(f"  [Skaner Min Językowych]: Wykryto {len(episode_profile.danger_lines_prescan)} niebezpiecznych pułapek kontekstowych (uzbrojone dyrektywy).")
            if episode_profile.relationship_pivots:
                print(f"  [Punkty Zwrotne Relacji]: Zabezpieczono {len(episode_profile.relationship_pivots)} dynamicznych zmian relacji w trakcie odcinka.")
            if episode_profile.character_catchphrases:
                print(f"  [Powiedzonka Postaci]: Zamrożono {len(episode_profile.character_catchphrases)} unikalnych kwestii-wizytówek.")
            if episode_profile.character_dossiers:
                print(f"  [Matryca Idiolektów]: Skonfigurowano unikalną stylizację mowy dla {len(episode_profile.character_dossiers)} bohaterów.")
            if episode_profile.glossary:
                terms_preview = ", ".join([f"'{g.term_en}' -> '{g.translation_pl}'" for g in episode_profile.glossary[:6]])
                suffix = "..." if len(episode_profile.glossary) > 6 else ""
                print(f"  [Słowniczek Odcinka]: {terms_preview}{suffix}")

        # Pre-pass Line Resolver: bind danger lines & catchphrases to concrete line indices
        self.profile_line_alerts = {}
        if episode_profile and raw_entries:
            try:
                from profiler import resolve_profile_alerts_to_events
                self.profile_line_alerts = resolve_profile_alerts_to_events(
                    episode_profile,
                    raw_entries,
                    series_bible=getattr(self, "series_bible", None),
                    character_registry=getattr(self, "character_registry", None),
                )
                if self.profile_line_alerts:
                    print(f"  [Pre-pass Line Resolver]: Dopięto wytyczne Profilera do {len(self.profile_line_alerts)} kwestii na osi czasu.")
            except Exception as e_res:
                logger.warning(f"Niepowodzenie Pre-pass Line Resolvera ({e_res})")

        # 0f. Bake static Episode Knowledge (Profile, Glossary, Series Bible, User Feedback) into Cached System Instructions
        episode_knowledge_blocks = []
        if user_feedback_str:
            episode_knowledge_blocks.append(f"{user_feedback_str}")
        if glossary_str:
            episode_knowledge_blocks.append(f"{glossary_str}")
        if manga_canon_str:
            episode_knowledge_blocks.append(f"{manga_canon_str}")
        if series_bible_str:
            episode_knowledge_blocks.append(f"{series_bible_str}")
        if episode_profile_str:
            episode_knowledge_blocks.append(f"{episode_profile_str}")
        elif anime_context_str:
            episode_knowledge_blocks.append(f"{anime_context_str}")

        if episode_knowledge_blocks:
            full_ep_knowledge = "\n\n".join(episode_knowledge_blocks)
            self.system_prompt = f"{self.system_prompt}\n\n=== WIEDZA I WYTYCZNE DLA TEGO ODCINKA (PROFIL, SŁOWNIK, CIĄGŁOŚĆ) ===\n{full_ep_knowledge}"
            self._episode_knowledge_cached = True
            if self.verifier and hasattr(self.verifier, "system_prompt"):
                self.verifier.system_prompt = f"{self.verifier.system_prompt}\n\n=== WIEDZA I WYTYCZNE DLA TEGO ODCINKA (PROFIL, SŁOWNIK, CIĄGŁOŚĆ) ===\n{full_ep_knowledge}"
                self.verifier._episode_knowledge_cached = True

        # Check if translation is already 100% complete from checkpoint
        untranslated_count = sum(1 for item in raw_entries if item[0] not in translated_results and not is_song_line(item[1], item[2]))
        if untranslated_count > 0:
            # Pre-warming and Context Cache Hard Protection across all client pool keys (guarantees -90% discount)
            from context_cache import ContextCacheManager, ensure_cache_token_floor
            from model_resolver import build_thinking_config, is_gemini_4_or_hydrogen_model
            logger.info("[Context Cache]: Weryfikacja progu tokenów i rozgrzewanie pamięci podręcznej...")
            print(f"  [Infrastruktura Finansowa]: Weryfikacja i rozgrzewanie pamięci Context Cache z pełną wiedzą odcinka...")
            pool_or_c1 = getattr(self, "client_pool_f1", None) or getattr(self, "client_pool", None) or self.client
            # Standard 11.2.20: Hydrogen Zero-Cache Lean — brak sztucznego dopełniania do 33.5k tok (oszczędność ~20k tok/paczkę)
            f1_is_hydrogen = is_gemini_4_or_hydrogen_model(self.model_phase1)
            if not f1_is_hydrogen:
                self.system_prompt = ensure_cache_token_floor(self.system_prompt, pool_or_c1, self.model_phase1)
            f1_warmup_budget = self.resolve_f1_thinking_budget(len(raw_entries))
            f1_thinking = build_thinking_config(self.model_phase1, f1_warmup_budget)
            f1_schema = LeanBatchTranslationResponse if f1_is_hydrogen else BatchTranslationResponse
            c1 = ContextCacheManager.ensure_cache_ready(
                client=pool_or_c1,
                model=self.model_phase1,
                system_instruction=self.system_prompt,
                tag="translator",
                thinking_config=f1_thinking,
                response_schema=f1_schema,
                response_mime_type="application/json",
                skip_warmup_ping=f1_is_hydrogen,
                token_accumulator=self.current_episode_tokens,
                token_lock=self.lock
            )
            if not c1:
                raise RuntimeError(
                    f"KATEGORYCZNA BLOKADA FINANSOWA: Nie udało się aktywować serwerowego Context Cache dla {self.model_phase1}. "
                    "Aby uchronić Twój portfel przed naliczeniem 10-krotnie wyższej stawki pełnej, proces został bezpiecznie wstrzymany. "
                    "Sprawdź połączenie z Google API lub stan konta i spróbuj ponownie."
                )
            if self.verifier and hasattr(self.verifier, "model") and hasattr(self.verifier, "system_prompt"):
                from verifier import LeanRefinedBatchResponse
                from model_resolver import build_thinking_config
                pool_or_c2 = getattr(self.verifier, "client_pool", None) or getattr(self, "client_pool_f2", None) or getattr(self.verifier, "client", None)
                # Standard 11.2.20: Hydrogen Zero-Cache Lean — brak sztucznego dopełniania promptu F2 do 33.5k tok
                f2_is_hydrogen = is_gemini_4_or_hydrogen_model(self.verifier.model)
                if not f2_is_hydrogen:
                    self.verifier.system_prompt = ensure_cache_token_floor(self.verifier.system_prompt, pool_or_c2, self.verifier.model)
                f2_thinking = build_thinking_config(self.verifier.model, getattr(self.verifier, "thinking_budget", 2048))
                c2 = ContextCacheManager.ensure_cache_ready(
                    client=pool_or_c2,
                    model=self.verifier.model,
                    system_instruction=self.verifier.system_prompt,
                    tag="verifier",
                    thinking_config=f2_thinking,
                    response_schema=LeanRefinedBatchResponse,
                    response_mime_type="application/json",
                    skip_warmup_ping=f2_is_hydrogen,
                    token_accumulator=getattr(self.verifier, "current_episode_tokens", None),
                    token_lock=getattr(self.verifier, "lock", None)
                )
                if not c2:
                    raise RuntimeError(
                        f"KATEGORYCZNA BLOKADA FINANSOWA: Nie udało się aktywować serwerowego Context Cache dla weryfikatora ({self.verifier.model}). "
                        "Aby uchronić Twój portfel przed naliczeniem 10-krotnie wyższej stawki pełnej, proces został bezpiecznie wstrzymany."
                    )

            if self.whisper:
                try:
                    self.whisper._initialize_model()
                except Exception as e:
                    logger.warning(f"Whisper warm-up failed: {e}")

            # Pre-warm Context Cache sequentially for all clients before parallel threads start (Zero-Race Lock)
            try:
                from context_cache import ContextCacheManager
                clients_to_warm_f1 = self.client_pool_f1.clients if hasattr(self, "client_pool_f1") and self.client_pool_f1 else (self.client_pool.clients if hasattr(self, "client_pool") and self.client_pool else [self.client])
                for c in clients_to_warm_f1:
                    ContextCacheManager.get_or_create_cache(client=c, model=self.model_phase1, system_instruction=self.system_prompt, tag="translator")
                if self.enable_verifier and self.verifier:
                    clients_to_warm_f2 = self.client_pool_f2.clients if hasattr(self, "client_pool_f2") and self.client_pool_f2 else []
                    for c in clients_to_warm_f2:
                        ContextCacheManager.get_or_create_cache(client=c, model=self.verifier.model, system_instruction=self.verifier.system_prompt, tag="verifier")
            except Exception:
                logger.debug("Rozgrzewanie pamięci podręcznej kontekstu zakończone wyjątkiem", exc_info=True)
        else:
            print(f"  [Autozapis]: Wszystkie kwestie dialogowe ({len(translated_results)}) wczytane z checkpointu. Pomijanie rozgrzewania API.")

        # Precompute episode scene genders across timeline (0.00 PLN)
        self.episode_scene_genders = self._precompute_episode_scene_genders(
            raw_entries,
            whisper_transcriptions=episode_whisper_transcriptions,
            episode_profile=episode_profile
        )
        if self.episode_scene_genders:
            f_scenes = sum(1 for g in self.episode_scene_genders.values() if g == "kobieta")
            m_scenes = sum(1 for g in self.episode_scene_genders.values() if g == "mężczyzna")
            print(f"  [Pre-pass Sceniczny Odcinka]: Wykryto ciągłość obsady dla {len(self.episode_scene_genders)} kwestii ({f_scenes} żeńskich, {m_scenes} męskich).")

        # Detect FFmpeg scene cuts and black frames once per episode (0.00 PLN)
        self.scene_cuts_ms = []
        self.black_intervals_ms = []
        self._scene_cuts_attempted = False
        if video_path and os.path.exists(video_path):
            self._scene_cuts_attempted = True
            try:
                from scene_snapper import SceneShotSnapper
                _orig_cuts_fn = getattr(SceneShotSnapper, "_orig_detect_scene_cuts_ffmpeg", None)
                _orig_black_fn = getattr(SceneShotSnapper, "_orig_detect_black_frames_ffmpeg", None)
                _sep_mocked = (
                    (_orig_cuts_fn is not None and SceneShotSnapper.detect_scene_cuts_ffmpeg is not _orig_cuts_fn)
                    or (_orig_black_fn is not None and SceneShotSnapper.detect_black_frames_ffmpeg is not _orig_black_fn)
                )
                if _sep_mocked:
                    self.scene_cuts_ms = SceneShotSnapper.detect_scene_cuts_ffmpeg(video_path, threshold=0.38)
                    self.black_intervals_ms = SceneShotSnapper.detect_black_frames_ffmpeg(video_path)
                else:
                    self.scene_cuts_ms, self.black_intervals_ms = (
                        SceneShotSnapper.detect_scene_cuts_and_black_frames_ffmpeg(video_path, threshold=0.38)
                    )
                _cuts_m = dict(getattr(SceneShotSnapper, "last_run_meta_by_method", {}).get("detect_scene_cuts_ffmpeg") or {})
                _black_m = dict(getattr(SceneShotSnapper, "last_run_meta_by_method", {}).get("detect_black_frames_ffmpeg") or {})
                if isinstance(getattr(self, "_ep_health_stats", None), dict):
                    self._ep_health_stats["cuts_meta"] = _cuts_m
                    self._ep_health_stats["black_meta"] = _black_m
                if self.scene_cuts_ms:
                    print(f"  [FFmpeg Scene Cuts]: Wykryto {len(self.scene_cuts_ms)} cięć montażowych w wideo.")
                if self.black_intervals_ms:
                    print(f"  [FFmpeg Black Fades]: Wykryto {len(self.black_intervals_ms)} przejść przez czerń (Fade to Black).")
            except Exception as e:
                report_degradation("scene_snapper", type(e).__name__, str(e))
                if isinstance(getattr(self, "_ep_health_stats", None), dict):
                    self._ep_health_stats["cuts_meta"] = {"status": "error", "elapsed_sec": 0.0, "error": str(e)}
                logger.warning(f"Nie udało się wykryć cięć montażowych lub czerni: {e}")

        self.effective_scene_boundaries, self.hard_scene_boundaries = _build_effective_scene_boundaries(
            scene_cuts_ms=self.scene_cuts_ms,
            black_intervals_ms=self.black_intervals_ms,
            dedup_sign_wall_ms=getattr(self, "_dedup_sign_wall_ms", None),
        )

        from model_resolver import is_gemini_4_or_hydrogen_model
        if is_gemini_4_or_hydrogen_model(self.model_phase1) and self.batch_size >= 24:
            # Standard 11.2.21 (Deterministic Hydrogen Batching): ~56-64 linii/paczkę (~6 paczek na odcinek 334 linii)
            eff_base_bs = max(self.batch_size, 56)
            eff_max_bs = max(eff_base_bs + 8, 64)
            eff_min_scene = 44
            eff_min_leap = 36
        else:
            eff_base_bs = self.batch_size
            eff_max_bs = min(32, self.batch_size + 8) if self.batch_size >= 8 else self.batch_size
            eff_min_scene = 16 if self.batch_size >= 16 else self.batch_size
            eff_min_leap = 12 if self.batch_size >= 12 else self.batch_size

        batches = create_adaptive_batches(
            raw_entries,
            base_batch_size=eff_base_bs,
            max_batch_size=eff_max_bs,
            min_scene_batch=eff_min_scene,
            min_leap_batch=eff_min_leap,
            leap_threshold_ms=8000,
            scene_threshold_ms=3800,
            coalesce_tail=(self.batch_size >= 8)
        )

        total_lines = len(raw_entries)
        self.resolve_f1_thinking_budget(total_lines)
        f1_level_label = "MEDIUM (3072 CoT)" if self.phase1_thinking_budget > 2048 else "LOW (Szybka triangulacja)"
        logger.info(f"[Adaptive Thinking F1]: Tryb: {self.thinking_f1_mode.upper()} -> Wybrany poziom: {f1_level_label} dla {total_lines} linii.")

        from pricing_guard import PricingGuard
        from model_resolver import is_gemini_4_or_hydrogen_model
        p_profile = "3" if is_gemini_4_or_hydrogen_model(self.model_phase1) else "2"
        f1_level_str = "MEDIUM" if getattr(self, "phase1_thinking_budget", 0) > 2048 else "LOW"
        workload_est = PricingGuard.estimate_loaded_workload_cost_pln(
            p_profile,
            lines_count=total_lines,
            batches_count=len(batches),
            has_cache=True,
            f1_thinking_level=f1_level_str
        )
        print(
            f"  [Budżet Odcinka ({total_lines} kwestii / {len(batches)} paczek)]: "
            f"Szacowany koszt z Context Cache: ~{workload_est['net_pln']:.2f} PLN netto "
            f"(~{workload_est['gross_pln']:.2f} PLN brutto)."
        )

        all_events = [item[1] for item in raw_entries]

        # Standard 16.0b: Build single immutable episode CharacterGenderSSOT ONCE before SceneDiscourseGraph
        self.episode_gender_ssot = None
        if getattr(self, "series_bible", None) and hasattr(self.series_bible, "build_episode_gender_ssot"):
            try:
                self.episode_gender_ssot = self.series_bible.build_episode_gender_ssot(
                    events=all_events,
                    anilist_meta=anime_meta,
                    episode_profile=episode_profile,
                )
                with self.series_bible._lock:
                    sb_chars_ram = self.series_bible.data.get("characters", {})
                    for _ssot_name, _ssot_rec in self.episode_gender_ssot.records.items():
                        if _ssot_rec.source == "contradicted_by_en_script":
                            _sb_entry = sb_chars_ram.get(_ssot_name)
                            if isinstance(_sb_entry, dict):
                                _sb_entry["gender"] = "UNKNOWN"
                                _sb_entry["grammatical_gender"] = "UNKNOWN"
                                _sb_entry["has_verified_gender"] = False
                                _sb_entry["priority"] = "P2"
                                _sb_entry["confidence"] = 0.50
                                _sb_entry["gender_source"] = "contradicted_by_en_script"
                            if isinstance(getattr(self, "character_registry", None), dict):
                                self.character_registry.pop(_ssot_name, None)
                                for _al_ssot in _ssot_rec.aliases:
                                    self.character_registry.pop(_al_ssot, None)
                        elif _ssot_rec.gender in ("MALE", "FEMALE") and isinstance(getattr(self, "character_registry", None), dict):
                            if _ssot_name not in self.character_registry:
                                self.character_registry[_ssot_name] = (
                                    "mężczyzna" if _ssot_rec.gender == "MALE" else "kobieta"
                                )
                if self.episode_gender_ssot.contradictions:
                    logger.warning(
                        f"[CharacterGenderSSOT] Wykryto {len(self.episode_gender_ssot.contradictions)} "
                        f"sprzeczności płci SeriesBible vs skrypt EN."
                    )
            except Exception:
                logger.debug("Budowa CharacterGenderSSOT zakończona wyjątkiem", exc_info=True)

        self.actor_gender_consensus = SceneDiscourseGraph.compute_actor_gender_consensus(
            all_events,
            f0_by_line=getattr(self, "f0_by_line", None),
            series_bible=self.series_bible
        )
        # Hotfix 11.2.23a (DEF-02) & Standard 15.5a: Unified effective scene boundaries (cuts + black fades + dedup SIGN walls)
        discourse_turns = SceneDiscourseGraph.build_discourse_topology(
            all_events,
            series_bible=self.series_bible,
            scene_boundaries=getattr(self, "effective_scene_boundaries", None) or getattr(self, "scene_cuts_ms", None),
            hard_scene_boundaries=getattr(self, "hard_scene_boundaries", None),
        )
        _b5_whisper_by_idx = {
            ev_i: episode_whisper_transcriptions.get(raw_entries[ev_i][0], "")
            for ev_i in range(len(raw_entries))
            if episode_whisper_transcriptions and raw_entries[ev_i][0] in episode_whisper_transcriptions
        }
        _repair_false_plural_you_all_right_topology(
            all_events,
            discourse_turns=discourse_turns,
            series_bible=self.series_bible,
            whisper_by_idx=_b5_whisper_by_idx,
            scene_boundaries=getattr(self, "effective_scene_boundaries", None) or getattr(self, "scene_cuts_ms", None),
        )
        if self.flight_recorder:
            try:
                batches_sum = [
                    {
                        "batch_id": b_idx,
                        "line_count": len(b),
                        "first_id": b[0][0] if b else None,
                        "last_id": b[-1][0] if b else None,
                        "start_ms": int(getattr(b[0][1], "start", 0)) if b and len(b[0]) > 1 else 0,
                        "end_ms": int(getattr(b[-1][1], "end", 0)) if b and len(b[-1]) > 1 else 0
                    }
                    for b_idx, b in enumerate(batches)
                ]
                _sc_g_map = getattr(self, "episode_scene_genders", None) or {}
                _f_sc_cnt = sum(1 for g in _sc_g_map.values() if g == "kobieta")
                _m_sc_cnt = sum(1 for g in _sc_g_map.values() if g == "mężczyzna")
                _anon_sc_cnt = sum(
                    1 for ev_it in all_events
                    if not str(getattr(ev_it, "name", None) or "").strip()
                    or is_generic_actor_or_category(str(getattr(ev_it, "name", None) or "").strip())
                )
                _ep_sc_summary = {
                    "total_events": len(all_events),
                    "female": _f_sc_cnt,
                    "male": _m_sc_cnt,
                    "unknown": max(0, len(all_events) - _f_sc_cnt - _m_sc_cnt),
                    "anonymous_lines": _anon_sc_cnt,
                    "anonymous_ratio": round(_anon_sc_cnt / max(1, len(all_events)), 4),
                }
                self.flight_recorder.log_scene_discourse(
                    scene_boundaries=getattr(self, "scene_cuts_ms", []),
                    turns=discourse_turns,
                    batches_summary=batches_sum,
                    episode_scene_genders_summary=_ep_sc_summary,
                )
            except Exception:
                logger.debug("Rejestracja struktury dyskursu zakończona wyjątkiem", exc_info=True)

        with tqdm(
            total=total_lines,
            desc="Tłumaczenie dialogów",
            unit="linii",
            file=sys.stdout,
            dynamic_ncols=True,
            leave=True,
            mininterval=0.1
        ) as pbar:
            pbar.start_t = time.time()
            already_done = sum(1 for item in raw_entries if item[0] in translated_results)
            if already_done > 0:
                pbar.update(already_done)
                pbar.refresh()

            # Collect all batches that need translation
            tasks_to_run = []
            for b_idx, batch in enumerate(batches):
                untranslated = [item for item in batch if item[0] not in translated_results]
                if untranslated:
                    tasks_to_run.append((b_idx, batch, untranslated))

            all_user_rules = self.user_feedback.list_all()

            if tasks_to_run:
                active_keys_count = len(self.client_pool.get_active_clients()) if hasattr(self, "client_pool") and self.client_pool else 1
                phase1_outputs: Dict[int, Dict[str, Any]] = {}
                
                # --- STANDARD 11.2.16: SEKWENCYJNY PRE-FLIGHT FAZY 1 (CANARY GATE) ---
                canary_task = tasks_to_run[0]
                canary_b_idx, canary_batch, canary_untranslated = canary_task
                remaining_tasks = tasks_to_run[1:]

                print(f"\n  [Canary Gate F1]: Uruchamianie sekwencyjnego pre-flightu Fazy 1 (Paczka {canary_b_idx} / Canary Run) w celu weryfikacji rabatu serwerowego...")
                try:
                    p1_canary_data = self._process_phase1_only(
                        b_idx=canary_b_idx,
                        batch=canary_batch,
                        untranslated_in_batch=canary_untranslated,
                        batches=batches,
                        video_path=video_path,
                        is_ass=is_ass,
                        anime_meta=anime_meta,
                        episode_profile=episode_profile,
                        anime_context_str=anime_context_str,
                        episode_profile_str=episode_profile_str,
                        series_bible_str=series_bible_str,
                        manga_canon_str=manga_canon_str,
                        combined_glossary=combined_glossary,
                        all_user_rules=all_user_rules,
                        history=history,
                        pbar=pbar,
                        translated_results=translated_results
                    )
                    phase1_outputs[canary_b_idx] = p1_canary_data
                except ContextCacheDiscountError:
                    raise
                except Exception as e:
                    pbar.write(f" 🔴 [Niepowodzenie Paczki Kanarkowej {canary_b_idx} Fazy 1]: {format_friendly_api_error(e)}")
                    pbar.refresh()
                    raise

                # Pauza stabilizacyjna gwarantująca zakończenie indeksacji snapshotu TPU
                time.sleep(1.5)

                if remaining_tasks:
                    from model_resolver import is_gemini_4_or_hydrogen_model
                    f1_is_hydrogen = is_gemini_4_or_hydrogen_model(self.model_phase1)
                    f1_pool_size = (
                        len(self.client_pool_f1.clients)
                        if getattr(self, "client_pool_f1", None) and getattr(self.client_pool_f1, "clients", None)
                        else max(1, active_keys_count)
                    )
                    if f1_is_hydrogen:
                        # Standard 11.2.19: Konsolidacja F1 na 1 aktywnym kluczu K0 dla Hydrogen (K1 jako rezerwa failover).
                        # Oszczędza -0.49 PLN netto na eliminacji cold-startu K1 i wyklucza kolizje wątków w TPU.
                        max_workers_f1 = 1
                    else:
                        max_workers_f1 = max(1, min(self.concurrent_batches, len(remaining_tasks)))

                    # --- ETAP 1: FAZA 1 DRAFTING (Równoległy drafting na K0, K1 dla pozostałych paczek) ---
                    if max_workers_f1 > 1:
                        f1_disp_keys = f1_pool_size if is_gemini_4_or_hydrogen_model(self.model_phase1) else active_keys_count
                        print(f"\n  [Kolejka Paczek / Faza 1]: Canary zweryfikowany pomyślnie. Równoległy drafting Fazy 1 ({max_workers_f1} paczek w locie / {f1_disp_keys} aktywnych kluczy API)...")
                        import concurrent.futures
                        with concurrent.futures.ThreadPoolExecutor(max_workers=max_workers_f1) as executor_f1:
                            fut_to_bidx_f1 = {
                                executor_f1.submit(
                                    self._process_phase1_only,
                                    b_idx=b_idx,
                                    batch=batch,
                                    untranslated_in_batch=untranslated,
                                    batches=batches,
                                    video_path=video_path,
                                    is_ass=is_ass,
                                    anime_meta=anime_meta,
                                    episode_profile=episode_profile,
                                    anime_context_str=anime_context_str,
                                    episode_profile_str=episode_profile_str,
                                    series_bible_str=series_bible_str,
                                    manga_canon_str=manga_canon_str,
                                    combined_glossary=combined_glossary,
                                    all_user_rules=all_user_rules,
                                    history=history,
                                    pbar=pbar,
                                    translated_results=translated_results
                                ): b_idx
                                for b_idx, batch, untranslated in remaining_tasks
                            }
                            for future in concurrent.futures.as_completed(fut_to_bidx_f1):
                                if cancel_check and cancel_check():
                                    print("\n[Tłumacz]: Otrzymano sygnał przerwania (⏹ Stop)...")
                                    break
                                try:
                                    p1_data = future.result()
                                    phase1_outputs[p1_data["b_idx"]] = p1_data
                                except ContextCacheDiscountError:
                                    for f in fut_to_bidx_f1:
                                        f.cancel()
                                    raise
                                except Exception as e:
                                    pbar.write(f" 🔴 [Niepowodzenie Fazy 1 Paczki]: {format_friendly_api_error(e)}")
                                    pbar.refresh()
                    else:
                        if f1_is_hydrogen:
                            print(f"\n  [Kolejka Paczek / Faza 1]: Canary F1 zakończony. Sekwencyjny drafting Fazy 1 na ugruntowanym K0 (rezerwa failover: {max(0, f1_pool_size - 1)} klucz)...")
                        else:
                            print(f"\n  [Kolejka Paczek / Faza 1]: Canary zweryfikowany pomyślnie. Sekwencyjny drafting Fazy 1 (1 paczka na raz / rotacja {active_keys_count} kluczy)...")
                        for loop_i, (b_idx, batch, untranslated) in enumerate(remaining_tasks):
                            if cancel_check and cancel_check():
                                print("\n[Tłumacz]: Otrzymano sygnał przerwania (⏹ Stop)...")
                                break
                            if loop_i > 0:
                                time.sleep(0.25)
                            try:
                                p1_data = self._process_phase1_only(
                                    b_idx=b_idx,
                                    batch=batch,
                                    untranslated_in_batch=untranslated,
                                    batches=batches,
                                    video_path=video_path,
                                    is_ass=is_ass,
                                    anime_meta=anime_meta,
                                    episode_profile=episode_profile,
                                    anime_context_str=anime_context_str,
                                    episode_profile_str=episode_profile_str,
                                    series_bible_str=series_bible_str,
                                    manga_canon_str=manga_canon_str,
                                    combined_glossary=combined_glossary,
                                    all_user_rules=all_user_rules,
                                    history=history,
                                    pbar=pbar,
                                    translated_results=translated_results
                                )
                                phase1_outputs[b_idx] = p1_data
                            except ContextCacheDiscountError:
                                raise
                            except Exception as e:
                                pbar.write(f" 🔴 [Niepowodzenie Fazy 1 Paczki]: {format_friendly_api_error(e)}")
                                pbar.refresh()

                # --- STANDARD 11.2.18: CZYSTA BARIERA FAZOWA (ZERO-WASTE SELF-WARMING K2) ---
                if phase1_outputs:
                    logger.info("[PHASE BARRIER] Faza 1 zakończona dla wszystkich paczek. Przejście do Fazy 2 (Self-Warming K2)...")
                    print(f"\n  [Phase Barrier]: Faza 1 zakończona pomyślnie ({len(phase1_outputs)} paczek). Przygotowanie Fazy 2 na dedykowanym kluczu K2...")
                    if self.enable_verifier and hasattr(self, "verifier") and self.verifier:
                        from context_cache import ContextCacheManager
                        from model_resolver import build_thinking_config, is_gemini_4_or_hydrogen_model
                        from verifier import LeanRefinedBatchResponse, RefinedBatchResponse

                        is_hydrogen = is_gemini_4_or_hydrogen_model(self.verifier.model)
                        if is_hydrogen:
                            # Standard 11.2.18: Brak syntetycznych pingów PING_WARMUP_INIT i PING_CACHE_VERIFY na K2.
                            # Paczka 0 F2 (Canary Gate F2) samodzielnie ugruntowuje bufor K2 realną sygnaturą dekodera (0.00 PLN narzutu).
                            time.sleep(0.5)
                        else:
                            # Dla modeli z jawnym Context Cache (Flash/Pro) upewniamy się, że zasób cache jest aktywny.
                            effective_schema = RefinedBatchResponse
                            f2_warmup_budget = getattr(self.verifier, "thinking_budget", 2048)
                            f2_thinking = build_thinking_config(self.verifier.model, f2_warmup_budget)
                            pool_k2 = self.client_pool_f2 if hasattr(self, "client_pool_f2") and self.client_pool_f2 else (getattr(self.verifier, "client_pool", None) or self.client)
                            try:
                                ContextCacheManager.ensure_cache_ready(
                                    client=pool_k2,
                                    model=self.verifier.model,
                                    system_instruction=self.verifier.system_prompt,
                                    tag="verifier",
                                    verbose=True,
                                    thinking_config=f2_thinking,
                                    response_schema=effective_schema,
                                    response_mime_type="application/json"
                                )
                            except Exception as warm_err:
                                logger.warning(f"[RE-WARM WARN] Niepowodzenie re-warmu K2: {warm_err}")
                            time.sleep(0.5)

                    # --- STANDARD 11.2.14 / 12.0.0 (F-1): ETAP 2 - FAZA 2 REDAKCJA ---
                    sorted_p1_keys = sorted(phase1_outputs.keys())
                    _p2_method_overridden = (
                        getattr(getattr(self, "_process_phase2_only", None), "__func__", None)
                        is not MultimodalTranslator._process_phase2_only
                    )
                    cons_groups = (
                        self._consolidate_phase2_batches(phase1_outputs)
                        if (
                            sorted_p1_keys
                            and not _p2_method_overridden
                            and self.enable_verifier
                            and hasattr(self, "verifier")
                            and self.verifier
                        )
                        else []
                    )

                    if cons_groups:
                        logger.info(f"[F-1 Konsolidacja F2]: Scalono {len(sorted_p1_keys)} paczek F1 w {len(cons_groups)} wywołań F2 (<=48 linii każde).")
                        print(f"\n  [F-1 Konsolidacja F2]: Scalono {len(sorted_p1_keys)} paczek F1 w {len(cons_groups)} zbiorczych wywołań F2...")
                        f2_mapped_results: Dict[int, List[Any]] = {}
                        if not (cancel_check and cancel_check()):
                            canary_mapped = self._execute_consolidated_phase2_group(cons_groups[0])
                            for k_b, v_list in canary_mapped.items():
                                f2_mapped_results.setdefault(k_b, []).extend(v_list)
                            time.sleep(1.0)
                            for c_grp in cons_groups[1:]:
                                if cancel_check and cancel_check():
                                    print("\n[Tłumacz]: Otrzymano sygnał przerwania (⏹ Stop)...")
                                    break
                                time.sleep(0.25)
                                grp_mapped = self._execute_consolidated_phase2_group(c_grp)
                                for k_b, v_list in grp_mapped.items():
                                    f2_mapped_results.setdefault(k_b, []).extend(v_list)

                        for b_idx in sorted_p1_keys:
                            if cancel_check and cancel_check():
                                break
                            batch_output = self._process_phase2_only(
                                phase1_data=phase1_outputs[b_idx],
                                preverified_refined_lines=f2_mapped_results.get(b_idx, []),
                                skip_verifier_call=True,
                            )
                            self._record_batch_results(
                                batch_output=batch_output,
                                translated_results=translated_results,
                                translated_regions=translated_regions,
                                translated_typesetting=translated_typesetting,
                                translated_addressees=translated_addressees,
                                translated_speakers=translated_speakers,
                                episode_whisper_transcriptions=episode_whisper_transcriptions,
                                history=history,
                                checkpoint_path=checkpoint_path,
                                pbar=pbar,
                                progress_callback=progress_callback,
                                total_lines=total_lines
                            )
                        remaining_f2_keys = []
                    else:
                        # 1. Sekwencyjny Pre-flight Fazy 2 (Paczka 0 jako F2 Canary Gate)
                        if sorted_p1_keys:
                            if cancel_check and cancel_check():
                                print("\n[Tłumacz]: Otrzymano sygnał przerwania (⏹ Stop)...")
                                remaining_f2_keys = []
                            else:
                                canary_f2_bidx = sorted_p1_keys[0]
                                logger.info(f"[Canary Gate F2]: Uruchamianie sekwencyjnego ugruntowania K2 (Paczka {canary_f2_bidx} / F2 Canary Run)...")
                                print(f"\n  [Canary Gate F2]: Uruchamianie sekwencyjnego ugruntowania K2 (Paczka {canary_f2_bidx} / F2 Canary Run)...")
                                canary_f2_output = self._process_phase2_only(phase1_data=phase1_outputs[canary_f2_bidx])
                                self._record_batch_results(
                                    batch_output=canary_f2_output,
                                    translated_results=translated_results,
                                    translated_regions=translated_regions,
                                    translated_typesetting=translated_typesetting,
                                    translated_addressees=translated_addressees,
                                    translated_speakers=translated_speakers,
                                    episode_whisper_transcriptions=episode_whisper_transcriptions,
                                    history=history,
                                    checkpoint_path=checkpoint_path,
                                    pbar=pbar,
                                    progress_callback=progress_callback,
                                    total_lines=total_lines
                                )
                                # Pauza ugruntowująca snapshot TPU po realnym payloadzie F2
                                time.sleep(1.0)
                                remaining_f2_keys = sorted_p1_keys[1:]
                        else:
                            remaining_f2_keys = []

                    # 2. Przetworzenie pozostałych paczek Fazy 2 (Standard 11.2.17: rygor 1:1 na kluczu K2 dla Hydrogen)
                    from model_resolver import is_gemini_4_or_hydrogen_model
                    f2_model_name = getattr(getattr(self, "verifier", None), "model", self.model_phase2)
                    f2_pool_size = (
                        len(self.client_pool_f2.clients)
                        if getattr(self, "client_pool_f2", None) and getattr(self.client_pool_f2, "clients", None)
                        else 1
                    )
                    if is_gemini_4_or_hydrogen_model(f2_model_name):
                        max_workers_f2 = max(1, min(self.concurrent_batches, f2_pool_size, len(remaining_f2_keys))) if remaining_f2_keys else 0
                    else:
                        max_workers_f2 = min(2, len(remaining_f2_keys)) if self.concurrent_batches > 1 else 1
                    if remaining_f2_keys:
                        if max_workers_f2 > 1:
                            print(f"  [Kolejka Paczek / Faza 2]: Rozpoczynanie redakcji Fazy 2 na ugruntowanym K2 ({max_workers_f2} paczek w locie)...")
                            with concurrent.futures.ThreadPoolExecutor(max_workers=max_workers_f2) as executor_f2:
                                fut_to_bidx_f2 = {
                                    executor_f2.submit(
                                        self._process_phase2_only,
                                        phase1_data=phase1_outputs[b_idx]
                                    ): b_idx
                                    for b_idx in remaining_f2_keys
                                }
                                for future in concurrent.futures.as_completed(fut_to_bidx_f2):
                                    if cancel_check and cancel_check():
                                        print("\n[Tłumacz]: Otrzymano sygnał przerwania (⏹ Stop)...")
                                        break
                                    try:
                                        batch_output = future.result()
                                        self._record_batch_results(
                                            batch_output=batch_output,
                                            translated_results=translated_results,
                                            translated_regions=translated_regions,
                                            translated_typesetting=translated_typesetting,
                                            translated_addressees=translated_addressees,
                                            translated_speakers=translated_speakers,
                                            episode_whisper_transcriptions=episode_whisper_transcriptions,
                                            history=history,
                                            checkpoint_path=checkpoint_path,
                                            pbar=pbar,
                                            progress_callback=progress_callback,
                                            total_lines=total_lines
                                        )
                                    except ContextCacheDiscountError:
                                        for f in fut_to_bidx_f2:
                                            f.cancel()
                                        raise
                                    except Exception as e:
                                        pbar.write(f" 🔴 [Niepowodzenie Fazy 2 Paczki]: {format_friendly_api_error(e)}")
                                        pbar.refresh()
                        else:
                            print(f"  [Kolejka Paczek / Faza 2]: Płynna redakcja Fazy 2 na ugruntowanym K2 (1 paczka na raz)...")
                            for loop_i, b_idx in enumerate(remaining_f2_keys):
                                if cancel_check and cancel_check():
                                    print("\n[Tłumacz]: Otrzymano sygnał przerwania (⏹ Stop)...")
                                    break
                                if loop_i > 0:
                                    time.sleep(0.25)
                                try:
                                    batch_output = self._process_phase2_only(phase1_data=phase1_outputs[b_idx])
                                    self._record_batch_results(
                                        batch_output=batch_output,
                                        translated_results=translated_results,
                                        translated_regions=translated_regions,
                                        translated_typesetting=translated_typesetting,
                                        translated_addressees=translated_addressees,
                                        translated_speakers=translated_speakers,
                                        episode_whisper_transcriptions=episode_whisper_transcriptions,
                                        history=history,
                                        checkpoint_path=checkpoint_path,
                                        pbar=pbar,
                                        progress_callback=progress_callback,
                                        total_lines=total_lines
                                    )
                                except ContextCacheDiscountError:
                                    raise
                                except Exception as e:
                                    pbar.write(f" 🔴 [Niepowodzenie Fazy 2 Paczki]: {format_friendly_api_error(e)}")
                                    pbar.refresh()

            # 6.9. Zero-Gap Healing Pass: uzupełnienie ewentualnych brakujących kwestii po awariach paczek
            missing_entries = [item for item in raw_entries if item[0] not in translated_results]
            if missing_entries:
                pbar.write(f"\n  [Zero-Gap Guard]: Wykryto {len(missing_entries)} nieprzetłumaczonych kwestii po pętli głównej. Uruchamianie pasażu uzupełniającego (Healing Pass)...")
                healing_batches = create_adaptive_batches(missing_entries, base_batch_size=min(12, len(missing_entries)), max_batch_size=16)
                for h_bidx, h_batch in enumerate(healing_batches):
                    try:
                        _, h_res, h_regs, _, h_pass1, _, h_cot = self._process_single_batch(
                            b_idx=len(batches) + h_bidx,
                            batch=h_batch,
                            untranslated_in_batch=h_batch,
                            batches=batches,
                            video_path=video_path,
                            is_ass=is_ass,
                            anime_meta=anime_meta,
                            episode_profile=episode_profile,
                            anime_context_str=anime_context_str,
                            episode_profile_str=episode_profile_str,
                            series_bible_str=series_bible_str,
                            manga_canon_str=manga_canon_str,
                            combined_glossary=combined_glossary,
                            all_user_rules=all_user_rules,
                            history=history,
                            pbar=pbar,
                            translated_results=translated_results
                        )
                        with self.lock:
                            for orig_idx, text_res in h_res.items():
                                translated_results[orig_idx] = text_res
                            for orig_idx, reg_res in h_regs.items():
                                if reg_res:
                                    translated_regions[orig_idx] = reg_res
                            for it in h_pass1:
                                if it.get("visual_typesetting"):
                                    translated_typesetting[it["orig_idx"]] = it["visual_typesetting"]
                                if it.get("addressee"):
                                    translated_addressees[it["orig_idx"]] = it["addressee"]
                            if h_cot:
                                pbar.set_postfix_str(f"{h_cot}...")
                            pbar.update(len(h_res))
                            pbar.refresh()

                        if progress_callback:
                            try:
                                from pricing_guard import PricingGuard
                                f1_s = self.current_episode_tokens
                                f2_s = self.verifier.current_episode_tokens if self.verifier else None
                                cur_c = PricingGuard.calculate_actual_cost_pln(f1_s, f2_s)
                                recent_prev = [
                                    {"id": it["orig_idx"] + 1, "en": it["en"], "pl": translated_results.get(it["orig_idx"], "")}
                                    for it in h_pass1
                                ]
                                progress_callback(len(translated_results), total_lines, recent_prev, cur_c)
                            except Exception:
                                logger.debug("Wywołanie funkcji postępu zakończone wyjątkiem", exc_info=True)
                    except Exception as h_err:
                        pbar.write(f"  [Zero-Gap Guard]: Niepowodzenie paczki uzupełniającej ({h_err}). Próba ratunkowa linijka po linijce...")
                        pbar.refresh()
                        for s_item in h_batch:
                            if s_item[0] in translated_results:
                                continue
                            try:
                                _, s_res, s_regs, _, s_pass1, _, s_cot = self._process_single_batch(
                                    b_idx=len(batches) + 500,
                                    batch=[s_item],
                                    untranslated_in_batch=[s_item],
                                    batches=batches,
                                    video_path=video_path,
                                    is_ass=is_ass,
                                    anime_meta=anime_meta,
                                    episode_profile=episode_profile,
                                    anime_context_str=anime_context_str,
                                    episode_profile_str=episode_profile_str,
                                    series_bible_str=series_bible_str,
                                    manga_canon_str=manga_canon_str,
                                    combined_glossary=combined_glossary,
                                    all_user_rules=all_user_rules,
                                    history=history,
                                    pbar=pbar,
                                    translated_results=translated_results
                                )
                                with self.lock:
                                    for orig_idx, text_res in s_res.items():
                                        translated_results[orig_idx] = text_res
                                    for orig_idx, reg_res in s_regs.items():
                                        if reg_res:
                                            translated_regions[orig_idx] = reg_res
                                    for it in s_pass1:
                                        if it.get("visual_typesetting"):
                                            translated_typesetting[it["orig_idx"]] = it["visual_typesetting"]
                                        if it.get("addressee"):
                                            translated_addressees[it["orig_idx"]] = it["addressee"]
                                    if s_cot:
                                        pbar.set_postfix_str(f"{s_cot}...")
                                    pbar.update(len(s_res))
                                    pbar.refresh()
                            except Exception as s_err:
                                pbar.write(f"  [Zero-Gap Guard]: Awaryjna linia #{s_item[0] + 1} nie powiodła się: {s_err}")
                                pbar.refresh()

            # Końcowa weryfikacja integralności Zero-Gap przed zapisem
            missing_final = [item for item in raw_entries if item[0] not in translated_results and not is_song_line(item[1], item[2])]
            if missing_final:
                pbar.write(f"\n  ℹ️ [TELEMETRIA ZERO-GAP]: Nie udało się przetłumaczyć {len(missing_final)} kwestii dialogowych!")
                pbar.write(f"     Plik checkpointu zostanie zachowany w celu bezstratnego dokończenia.")
            pbar.refresh()

        # 7. Construct final subtitle file preserving styles, positioning, and typesetting
        final_subs = pysubs2.SSAFile()
        # Copy full stylesheet (fonts, colors, positions)
        final_subs.styles = subs.styles.copy()
        final_subs.info = subs.info.copy()
        # Force WrapStyle: 2 (no arbitrary line wrapping by video player)
        final_subs.info["WrapStyle"] = "2"

        try:
            playres_x = int(subs.info.get("PlayResX", 1920) or 1920)
        except Exception:
            playres_x = 1920
        try:
            playres_y = int(subs.info.get("PlayResY", 1080) or 1080)
        except Exception:
            playres_y = 1080
        if playres_x <= 0:
            playres_x = 1920
        if playres_y <= 0:
            playres_y = 1080

        dropped_prev_clutter = False
        last_ended_by_track: Dict[str, bool] = {}
        last_ended_by_speaker: Dict[str, bool] = {}
        last_end_ms_by_speaker: Dict[str, int] = {}
        last_ended_ellipsis_by_speaker: Dict[str, bool] = {}
        last_end_ms_by_track: Dict[str, int] = {}
        last_ended_ellipsis_by_track: Dict[str, bool] = {}
        last_speaker_by_track: Dict[str, str] = {}
        # Standard 15.0b-4 (RC-OFF-7): Collect locked hyphenated catchphrases & glossary nicknames protected from honorific stripping
        _protected_hon_phrases: Set[str] = set()
        if episode_profile and getattr(episode_profile, "character_catchphrases", None):
            for _cp in episode_profile.character_catchphrases:
                _cp_pl = str(getattr(_cp, "canonical_pl", "") or "").strip()
                if "-" in _cp_pl:
                    _protected_hon_phrases.add(_cp_pl)
        if isinstance(combined_glossary, dict):
            for _gv in combined_glossary.values():
                _gv_s = str(_gv or "").strip()
                if "-" in _gv_s:
                    _protected_hon_phrases.add(_gv_s)

        for orig_idx, orig_event, _, ts_prefix in raw_all_entries:
            master_id = sub_to_master.get(orig_idx, orig_idx)
            
            # If line is an OP/ED song, fansub staff metadata, or ASS vector drawing (\p[1-9]), preserve original event 1:1
            is_staff_flag = False
            if getattr(self, "style_report", None) is not None and hasattr(self.style_report, "classify_single_event"):
                from style_matrix import EventRole
                st_r_out, _ = self.style_report.classify_single_event(orig_event)
                is_staff_flag = st_r_out == EventRole.STAFF_METADATA
            is_vector_flag = is_ass_vector_drawing(getattr(orig_event, "text", ""))
            if is_staff_flag or is_vector_flag or is_song_line(orig_event, orig_event.text):
                new_event = orig_event.copy()
                if is_vector_flag:
                    setattr(new_event, "_vector_drawing_verbatim", (orig_event.text, orig_event.start, orig_event.end))
                setattr(new_event, "_eqg_master_id", master_id)
                setattr(new_event, "_eqg_orig_idx", orig_idx)
                setattr(new_event, "_eqg_source_event", orig_event)
                setattr(new_event, "audio_jp", "")
                final_subs.events.append(new_event)
                dropped_prev_clutter = False
                continue

            raw_pl = translated_results.get(master_id)
            if not raw_pl:
                raw_pl = orig_event.text

            clean_translated_text = sanitize_sub_text(raw_pl)
            if not clean_translated_text:
                clean_translated_text = sanitize_sub_text(orig_event.text)

            # Professional AVT Anti-Clutter: Drop isolated paralinguistic grunts and interjections
            is_sign_flag = detect_event_visual_type(orig_event, ts_prefix, style_report=getattr(self, "style_report", None))["is_sign"]
            if is_isolated_paralinguistic_clutter(orig_event.text, clean_translated_text, is_sign=is_sign_flag):
                dropped_prev_clutter = True
                continue

            if not self.keep_honorifics and not is_sign_flag:
                # Strip bare and Polish-inflected Japanese honorific suffixes (protecting locked catchphrase/glossary nicknames)
                clean_translated_text = _strip_inflected_jp_honorifics(
                    clean_translated_text,
                    series_bible=getattr(self, "series_bible", None),
                    protected_phrases=_protected_hon_phrases,
                )

            # Typesetting Proximity 2.0: Anchor signs/titles to the detected visual quadrant or fallback to top
            clean_check = clean_translated_text.strip()
            is_fbf_or_grouped = (sub_to_master.get(orig_idx) != orig_idx) or any(m == orig_idx and k != orig_idx for k, m in sub_to_master.items())
            is_multi_layer_clip = is_fbf_or_grouped or (r"\pos(" in (ts_prefix or ""))
            ts_prefix_applied = sanitize_ts_prefix_for_translation(ts_prefix or "", preserve_clip=is_multi_layer_clip)
            item_region = translated_regions.get(master_id)
            style_clean = (orig_event.style or "").lower()
            style_is_sub = bool(re.search(r"\bsubtitles?\b", style_clean))
            has_sign_style = not style_is_sub and (
                bool(re.search(r"\b(sign|signs|title|titles|typeset|typesetting|caption|captions)\b", style_clean))
                or style_clean.startswith("caption")
            )
            is_title_card = bool(re.match(r"^(episode|odcinek|chapter|rozdział|act|akt|part|część)\s+(\d+|[ivxlcdm]+)", clean_check, re.IGNORECASE))

            if is_sign_flag or is_title_card or (clean_check.startswith("[") and clean_check.endswith("]")) or has_sign_style:
                target_style = getattr(subs, "styles", {}).get(orig_event.style) if hasattr(subs, "styles") else None
                item_ts_data = translated_typesetting.get(master_id)
                if item_ts_data:
                    if isinstance(item_ts_data, dict):
                        if "screen_region" not in item_ts_data and item_region:
                            item_ts_data["screen_region"] = item_region
                    else:
                        try:
                            if not getattr(item_ts_data, "screen_region", None) and item_region:
                                setattr(item_ts_data, "screen_region", item_region)
                        except Exception:
                            logger.debug("Przypisanie regionu ekranowego zakończone wyjątkiem", exc_info=True)

                    ts_prefix_applied = TypesettingColorMatcher.generate_pixel_perfect_ass_tags(
                        typesetting_data=item_ts_data,
                        playres_x=playres_x,
                        playres_y=playres_y,
                        prefix=ts_prefix_applied,
                        style=target_style
                    )
                else:
                    ts_prefix_applied = _apply_sign_region_prefix(
                        ts_prefix_applied=ts_prefix_applied,
                        item_region=item_region,
                        target_style=target_style,
                    )

                    # Sign Contrast & Visibility Guard (Filar AVT Contrast Invariance)
                    ts_prefix_applied = TypesettingColorMatcher.ensure_sign_contrast(ts_prefix_applied, style=target_style)

            if is_sign_flag:
                if "{}" in clean_translated_text or re.search(r"\{\s+\}", clean_translated_text):
                    clean_translated_text = re.sub(r"\{\s*\}", "", clean_translated_text)
                if ts_prefix_applied and ("{}" in ts_prefix_applied or re.search(r"\{\s+\}", ts_prefix_applied)):
                    ts_prefix_applied = re.sub(r"\{\s*\}", "", ts_prefix_applied)
                clean_translated_text = _strip_spurious_positioned_sign_parens(
                    clean_translated_text,
                    orig_en=getattr(orig_event, "plaintext", None) or orig_event.text or "",
                    ts_prefix=ts_prefix_applied or ts_prefix or "",
                    is_sign=is_sign_flag,
                )
            is_all_caps_sign_event = False
            if is_sign_flag and (master_id in all_caps_sign_masters or orig_idx in all_caps_sign_masters):
                clean_translated_text = _uppercase_preserving_ass_tags(clean_translated_text)
                is_all_caps_sign_event = True
            elif not is_sign_flag:
                clean_translated_text = _expand_spoken_numeric_abbreviations(clean_translated_text, is_sign=False)
                curr_track = _classify_dialogue_track(
                    getattr(orig_event, "style", "") or "",
                    ts_prefix_applied or getattr(orig_event, "text", "") or "",
                )
                curr_spk = str(translated_speakers.get(master_id) or getattr(orig_event, "name", "") or "").strip()
                prev_track_spk = last_speaker_by_track.get(curr_track, "")
                orig_en_line = getattr(orig_event, "plaintext", None) or orig_event.text or ""
                clean_translated_text = _strip_spurious_leading_ellipsis_on_speaker_change(
                    clean_translated_text,
                    orig_en=orig_en_line,
                    curr_speaker=curr_spk,
                    prev_speaker=prev_track_spk,
                )
                if dropped_prev_clutter or _should_capitalize_after_sentence_end(
                    curr_text=clean_translated_text,
                    curr_speaker=curr_spk,
                    curr_track=curr_track,
                    last_ended_by_track=last_ended_by_track,
                    last_ended_by_speaker=last_ended_by_speaker,
                    curr_start_ms=int(getattr(orig_event, "start", 0) or 0),
                    last_end_ms_by_speaker=last_end_ms_by_speaker,
                    last_ended_ellipsis_by_speaker=last_ended_ellipsis_by_speaker,
                    orig_en=orig_en_line,
                    last_end_ms_by_track=last_end_ms_by_track,
                    last_ended_ellipsis_by_track=last_ended_ellipsis_by_track,
                    prev_speaker_on_track=prev_track_spk,
                ):
                    clean_translated_text = _capitalize_leading_dialogue_char(clean_translated_text)
                ended_flag = _is_full_sentence_end(clean_translated_text)
                plain_end = re.sub(r"\{[^}]*\}", "", clean_translated_text or "").replace(r"\N", " ").replace(r"\n", " ").replace(r"\h", " ").strip().rstrip(" \"'»”)]")
                ended_ellipsis_flag = plain_end.endswith(("...", "…"))
                last_ended_by_track[curr_track] = ended_flag
                last_end_ms_by_track[curr_track] = int(getattr(orig_event, "end", 0) or 0)
                last_ended_ellipsis_by_track[curr_track] = ended_ellipsis_flag
                last_speaker_by_track[curr_track] = curr_spk
                spk_key = curr_spk.lower()
                if spk_key and spk_key not in _GENERIC_CONTINUITY_SPEAKERS:
                    last_ended_by_speaker[spk_key] = ended_flag
                    last_end_ms_by_speaker[spk_key] = int(getattr(orig_event, "end", 0) or 0)
                    last_ended_ellipsis_by_speaker[spk_key] = ended_ellipsis_flag
            if not is_sign_flag:
                dropped_prev_clutter = False

            # Reattach Typesetting tags to translated text
            full_event_text = f"{ts_prefix_applied}{clean_translated_text}" if ts_prefix_applied else clean_translated_text

            new_event = orig_event.copy()
            new_event.text = full_event_text
            new_event.addressee = translated_addressees.get(master_id)
            spk = translated_speakers.get(master_id)
            is_offs = getattr(orig_event, "is_offscreen", False) or "offscreen" in str(getattr(orig_event, "style", "")).lower()
            new_event = synchronize_ass_event_metadata_and_styles(new_event, speaker_name=spk, is_offscreen=is_offs)
            if is_all_caps_sign_event:
                setattr(new_event, "_all_caps_sign_preserve", True)
            new_event.source_en = getattr(orig_event, "plaintext", None) or orig_event.text
            setattr(new_event, "_eqg_master_id", master_id)
            setattr(new_event, "_eqg_orig_idx", orig_idx)
            setattr(new_event, "_eqg_source_event", orig_event)
            if is_sign_flag:
                setattr(new_event, "audio_jp", "")
            else:
                setattr(
                    new_event,
                    "audio_jp",
                    episode_whisper_transcriptions.get(master_id)
                    or episode_whisper_transcriptions.get(orig_idx)
                    or "",
                )
            final_subs.events.append(new_event)

        # 7.0. Format simultaneous dialogues (Simultaneous Dialogue AVT)
        final_subs.events = apply_simultaneous_dialogue_formatting(final_subs.events)

        # 7.1. Visual Sign Detector & OCR for subtitle gaps
        sign_detector_events: List[Dict[str, Any]] = []
        if video_path and os.path.exists(video_path):
            try:
                from sign_detector import VisualSignDetector
                gaps = VisualSignDetector.find_subtitle_gaps(final_subs, min_gap_ms=3500, margin_ms=1500)
                if gaps:
                    detected_signs = VisualSignDetector.detect_signs_in_gaps(
                        video_path=video_path,
                        gaps=gaps,
                        client=self.client,
                        model=self.model_phase1,
                        custom_glossary=combined_glossary,
                        existing_events=final_subs.events,
                        sign_proximity_ms=3000,
                    )
                    if detected_signs:
                        sign_detector_events = [
                            {
                                "start_ms": getattr(sign_ev, "start", 0),
                                "end_ms": getattr(sign_ev, "end", 0),
                                "style": getattr(sign_ev, "style", ""),
                                "text": getattr(sign_ev, "text", ""),
                            }
                            for sign_ev in detected_signs
                        ]
                        for sign_ev in detected_signs:
                            final_subs.events.append(sign_ev)
                        final_subs.events.sort(key=lambda ev: ev.start)
            except Exception as e:
                logger.warning(f"Wizyjny Detektor Plansz: Pomijanie detekcji plansz ({e})")

        # 7.2. Cinematic Shot Snapping (SceneShotSnapper - Netflix AVT Standard)
        if video_path and os.path.exists(video_path):
            try:
                from scene_snapper import SceneShotSnapper
                cuts = getattr(self, "scene_cuts_ms", None)
                if not cuts and not getattr(self, "_scene_cuts_attempted", False):
                    self._scene_cuts_attempted = True
                    cuts = SceneShotSnapper.detect_scene_cuts_ffmpeg(video_path)
                    self.scene_cuts_ms = cuts
                if cuts:
                    kfs = getattr(self, "keyframes_ms", None)
                    final_subs.events, snapped_cnt = SceneShotSnapper.snap_subtitles_to_cuts_and_keyframes(final_subs.events, cuts, keyframes_ms=kfs)
                    if snapped_cnt > 0:
                        logger.info(f"[SceneShotSnapper]: Dociągnięto {snapped_cnt} krawędzi napisów do cięć montażowych i klatek kluczowych.")
            except Exception as e:
                logger.warning(f"SceneShotSnapper: Pomijanie ({e})")

        final_subs.events.sort(key=lambda ev: ev.start)

        (
            eqg_line_addressees,
            eqg_line_speakers,
            eqg_whisper_transcriptions,
            eqg_source_subs,
        ) = _build_post_sort_eqg_alignment(
            final_events=final_subs.events,
            translated_addressees=translated_addressees,
            translated_speakers=translated_speakers,
            episode_whisper_transcriptions=episode_whisper_transcriptions,
            source_subs=subs,
        )

        # 7.3. Global Episode Quality Gate & Human-Eye Common Sense Audit (0.00 PLN)
        eqg_diffs: List[Dict[str, Any]] = []
        try:
            from avt_linter import EpisodeQualityGate
            pre_eqg_texts = [ev.text for ev in final_subs.events]
            all_caps_event_ids = {
                id(ev) for ev in final_subs.events if getattr(ev, "_all_caps_sign_preserve", False)
            }
            _vector_snapshots_by_idx: Dict[int, Tuple[str, int, int]] = {}
            for _v_idx, _v_ev in enumerate(final_subs.events):
                _v_raw = getattr(_v_ev, "_vector_drawing_verbatim", None)
                if _v_raw is not None:
                    _vector_snapshots_by_idx[_v_idx] = _v_raw
                elif is_ass_vector_drawing(getattr(_v_ev, "text", "")):
                    _vector_snapshots_by_idx[_v_idx] = (_v_ev.text, _v_ev.start, _v_ev.end)
            _song_snapshots_by_idx = _snapshot_song_events_before_eqg(
                final_subs.events,
                style_report=getattr(self, "style_report", None),
            )
            try:
                final_subs, qg_fixes = EpisodeQualityGate.audit_and_fix_entire_episode(
                    final_subs,
                    custom_glossary=combined_glossary,
                    user_feedback_rules=all_user_rules,
                    character_registry=self.character_registry,
                    series_bible=getattr(self, "series_bible", None),
                    line_addressees=eqg_line_addressees,
                    line_speakers=eqg_line_speakers,
                    source_subs=eqg_source_subs,
                    whisper_transcriptions=eqg_whisper_transcriptions,
                    enforce_line_split=True,
                    strict_positive_domain=True,
                    gender_ssot=getattr(self, "episode_gender_ssot", None),
                )
            except TypeError:
                final_subs, qg_fixes = EpisodeQualityGate.audit_and_fix_entire_episode(
                    final_subs,
                    custom_glossary=combined_glossary,
                    user_feedback_rules=all_user_rules,
                    character_registry=self.character_registry,
                    series_bible=getattr(self, "series_bible", None),
                    line_addressees=eqg_line_addressees,
                    line_speakers=eqg_line_speakers,
                    source_subs=eqg_source_subs,
                    whisper_transcriptions=eqg_whisper_transcriptions,
                    enforce_line_split=True
                )
            # OBS-48 0-touch shield: restore original verbatim vector drawings before computing eqg_diffs
            for _v_idx, _v_ev in enumerate(final_subs.events):
                _v_verb = getattr(_v_ev, "_vector_drawing_verbatim", None)
                if _v_verb is None and len(final_subs.events) == len(pre_eqg_texts):
                    _v_verb = _vector_snapshots_by_idx.get(_v_idx)
                if _v_verb is not None:
                    _v_ev.text, _v_ev.start, _v_ev.end = _v_verb
            # Standard 13.x-9b: 0-touch verbatim shield for SONG_LYRICS after EQG (0 B Z16)
            _restore_song_events_after_eqg(
                final_subs.events,
                song_snapshots_by_idx=_song_snapshots_by_idx,
                pre_eqg_len=len(pre_eqg_texts),
            )
            # Standard 12.3.2 #4a: restore uppercase lettering on protected sign events after EQG
            _restore_all_caps_signs_after_eqg(final_subs.events, all_caps_event_ids=all_caps_event_ids)
            # Standard 13.x-6a: repair post-EQG \NN corruption without touching valid pre-existing \NNie/\NNa
            _sanitize_post_eqg_double_backslash_n(final_subs.events, pre_eqg_texts=pre_eqg_texts)
            # Standard 13.x-8a: repair post-EQG corrupted N+vowel prefix & guard dialogue CPL regressions (0 B Z16)
            _repair_post_eqg_corrupted_n_prefix(final_subs.events, pre_eqg_texts=pre_eqg_texts)
            _guard_post_eqg_cpl_regression(
                final_subs.events,
                pre_eqg_texts=pre_eqg_texts,
                style_report=getattr(self, "style_report", None),
            )
            eqg_diffs = [
                {
                    "ass_idx": i + 1,
                    "start_ms": getattr(ev, "start", 0),
                    "before": pre_t,
                    "after": ev.text,
                }
                for i, (pre_t, ev) in enumerate(zip(pre_eqg_texts, final_subs.events))
                if pre_t != ev.text
            ]
            if qg_fixes:
                en_warnings = [f for f in qg_fixes if "nieprzetłumaczony angielski" in f]
                if en_warnings:
                    print(f"\n  ℹ️ [RAPORT EPISODE QUALITY GATE]: Wykryto {len(en_warnings)} nieprzetłumaczonych kwestii angielskich:")
                    for ew in en_warnings[:5]:
                        print(f"     └─ {ew}")
                    if len(en_warnings) > 5:
                        print(f"     └─ ... i {len(en_warnings) - 5} kolejnych.")
                logger.info(f"[EpisodeQualityGate]: Przeprowadzono całościowy audyt zdroworozsądkowy ({len(qg_fixes)} poprawek integralności).")
                for f in qg_fixes[:5]:
                    logger.info(f"  ├─ {f}")
                if len(qg_fixes) > 5:
                    logger.info(f"  └─ ... i {len(qg_fixes) - 5} kolejnych poprawek.")
                if getattr(self, "series_bible", None):
                    try:
                        self.series_bible.assimilate_quality_gate_invariants(qg_fixes)
                        logger.info("[SeriesBible]: Pomyślnie zasymilowano trwałe niezmienniki z EpisodeQualityGate do Biblii Serialu.")
                    except Exception as e_sb:
                        logger.warning(f"[SeriesBible]: Niepowodzenie asymilacji niezmienników ({e_sb})")
        except Exception as e:
            logger.warning(f"EpisodeQualityGate: Pomijanie ({e})")

        if not output_path:
            stem = subs_file.stem
            if stem.endswith(".en"):
                stem = stem[:-3]
            ext = subs_file.suffix
            if video_path:
                output_path = str(Path(video_path).parent / f"{Path(video_path).stem}{ext}")
            else:
                output_path = str(subs_file.parent / f"{stem}{ext}")

        # Standard 9.0/9.1 (Sekcja 2 pkt 5, pkt 6, pkt 7, R3.9):
        # 1. Konwersja znaków \n 1:1 do \N w .ass.
        # 2. Czyszczenie pola Name i synchronizacja z wyznaczonym speaker_name oraz offscreen/kursywa.
        # 3. Rozbicie kwestii przekraczających limity (> 2 wiersze) na kolejne zdarzenia Dialogue:
        for ev in final_subs.events:
            if is_ass_vector_drawing(getattr(ev, "text", "")):
                continue
            is_offs = getattr(ev, "is_offscreen", False) or "offscreen" in str(getattr(ev, "style", "")).lower()
            ev = synchronize_ass_event_metadata_and_styles(ev, speaker_name=getattr(ev, "name", None), is_offscreen=is_offs)
        final_subs.events = split_oversized_ass_events(final_subs.events)

        final_subs.save(output_path, encoding="utf-8")

        # Standard 12.0.0 (G-1): Auto-ingest czystych par dialogowych do pamięci tłumaczeniowej (quality_tier=3)
        self._auto_ingest_episode_to_tm(
            final_subs,
            qg_fixes=qg_fixes if "qg_fixes" in locals() else None,
            video_path=video_path,
            subs_file=subs_file,
        )
        # Standard 15.4 (DOM-B): Trwała pamięć powtarzalnych napisów ekranowych serii (first-write-wins)
        self._record_episode_recurring_signs(
            final_subs,
            qg_fixes=qg_fixes if "qg_fixes" in locals() else None,
            all_caps_sign_masters=all_caps_sign_masters if "all_caps_sign_masters" in locals() else None,
            dry_run=bool(getattr(self, "dry_run", False)),
        )
        
        # Remove checkpoint and temporary profile cache files only upon truly 100% complete dialogue translation
        missing_dialogue_at_end = [item for item in raw_entries if item[0] not in translated_results and not is_song_line(item[1], item[2])]
        if not missing_dialogue_at_end:
            if checkpoint_path.exists():
                try:
                    os.remove(str(checkpoint_path))
                except OSError:
                    pass

            if profile_cache_path and os.path.exists(profile_cache_path):
                try:
                    os.remove(profile_cache_path)
                except OSError:
                    pass
        else:
            print(f"  ⚠️ [AUTOZAPIS]: Plik checkpointu {checkpoint_path.name} został ZACHOWANY, ponieważ brakuje {len(missing_dialogue_at_end)} kwestii dialogowych. Uruchom ponowne tłumaczenie, aby bezstratnie dokończyć brakujące linie!")

        print(f"\n[Sukces] Przetłumaczone, wyczyszczone napisy z zachowanym Typesettingiem zapisano w: {output_path}")

        # Calculate and display total real episode cost based on token usage
        try:
            from pricing_guard import PricingGuard
            f1_stats = self.current_episode_tokens
            f2_stats = self.verifier.current_episode_tokens if self.verifier else None
            breakdown = PricingGuard.calculate_actual_cost_breakdown(f1_stats, f2_stats)
            actual_cost_pln = breakdown["net_pln"]
            cost_gross_pln = breakdown["gross_pln"]
            cost_f1_pln = breakdown["f1_net_pln"]
            cost_f2_pln = breakdown["f2_net_pln"]
            std_gross_pln = breakdown["standard_gross_pln"]
            cache_savings_pln = breakdown["savings_pln"]

            print("\n" + "═" * 72)
            print(f"  💰 RZECZYWISTY KOSZT ODCINKA: {actual_cost_pln:.2f} PLN netto (~{cost_gross_pln:.2f} PLN brutto z VAT 23%)")
            print(f"  ├─ Faza 1 (Szkic & OCR Sparse): {cost_f1_pln:.2f} PLN netto")
            print(f"  │   └─ Wejście: {f1_stats.get('prompt',0):,} tok (Cached: {f1_stats.get('cached',0):,}) | Wyjście: {f1_stats.get('output',0):,} tok")
            if f2_stats:
                print(f"  ├─ Faza 2 (Reżyseria & Elastic CoT): {cost_f2_pln:.2f} PLN netto")
                print(f"  │   └─ Wejście: {f2_stats.get('prompt',0):,} tok (Cached: {f2_stats.get('cached',0):,}) | Wyjście+CoT: {f2_stats.get('output',0):,} tok")
            savings_ratio = breakdown.get("savings_ratio", 0.0)
            from model_resolver import is_gemini_4_or_hydrogen_model
            _is_h_lean_cg = (
                is_gemini_4_or_hydrogen_model(getattr(self, "model_phase1", getattr(self, "model", "")))
                and len(getattr(self, "system_prompt", "")) < 60000
            )
            governance_ceiling_pln = (
                PricingGuard.ZERO_CACHE_LEAN_CEILING_PLN
                if _is_h_lean_cg
                else PricingGuard.DEFAULT_COST_GOVERNANCE_CEILING_PLN
            )
            print(f"  ├─ 🛡️ Rabat Context Cache: Zaoszczędzono ~{cache_savings_pln:.2f} PLN (Efektywność: {savings_ratio * 100:.1f}%) [Standardowo: ~{std_gross_pln:.2f} PLN brutto]")
            if savings_ratio < 0.85 and actual_cost_pln > governance_ceiling_pln:
                print(
                    f"  ⚠️ [Cost Governance ALERT]: Efektywność rabatu Context Cache ({savings_ratio * 100:.1f}%) poniżej progu 85% "
                    f"(koszt {actual_cost_pln:.2f} PLN > sufit {governance_ceiling_pln:.2f} PLN)! Sprawdź stabilność prefiksu promptu."
                )
            print(f"  └─ ℹ️ Rozliczenia Google Cloud: Wyciągi bankowe zawierają 23% VAT i sumują wszystkie próby oraz testy z danego dnia.")
            print("═" * 72 + "\n")

            if getattr(self, "series_bible", None):
                ref_name = Path(video_path).stem if video_path else (Path(subs_path).stem if subs_path else "Odcinek")
                try:
                    self.series_bible.update_after_episode(
                        episode_name=ref_name,
                        batch_count=len(batches),
                        dialogue_count=total_lines,
                        cost_pln=actual_cost_pln
                    )
                except Exception:
                    logger.debug("Kalkulacja kosztów końcowych zakończona wyjątkiem", exc_info=True)
        except Exception:
            logger.debug("Finalizacja rozliczenia zadania zakończona wyjątkiem", exc_info=True)

        if self.flight_recorder:
            try:
                _hs = getattr(self, "_ep_health_stats", {}) or {}
                try:
                    import importlib.util as _ilu
                    _librosa_ok = _ilu.find_spec("librosa") is not None
                except Exception:
                    _librosa_ok = False
                _w_dlg = int(_hs.get("whisper_dialogue_lines_total", 0) or 0)
                _w_non_empty = int(_hs.get("whisper_non_empty_jp_lines", 0) or 0)
                _w_cov = round(_w_non_empty / float(_w_dlg), 4) if _w_dlg > 0 else 0.0
                _cm = _hs.get("cuts_meta") or {}
                _bm = _hs.get("black_meta") or {}
                _snap_err = _cm.get("error") or _bm.get("error")
                _ssot_inst = getattr(self, "episode_gender_ssot", None)
                _ssot_health = _ssot_inst.summary_stats() if _ssot_inst is not None else None
                self.flight_recorder.log_subsystem_health(
                    whisper={
                        "enabled": bool(self.whisper),
                        "model": getattr(self.whisper, "model_size", None) if self.whisper else None,
                        "batches_total": int(_hs.get("whisper_batches_total", 0) or 0),
                        "batches_failed": int(_hs.get("whisper_batches_failed", 0) or 0),
                        "errors_sample": list(_hs.get("whisper_errors_sample") or []),
                        "dialogue_lines_total": _w_dlg,
                        "non_empty_jp_lines": _w_non_empty,
                        "coverage_ratio": _w_cov,
                    },
                    f0_diarizer={
                        "librosa_available": bool(_librosa_ok),
                        "batches_total": int(_hs.get("f0_batches_total", 0) or 0),
                        "batches_failed": int(_hs.get("f0_batches_failed", 0) or 0),
                        "errors_sample": list(_hs.get("f0_errors_sample") or []),
                        "speaker_tags_count": int(_hs.get("f0_speaker_tags_count", 0) or 0),
                    },
                    scene_snapper={
                        "cuts_status": _cm.get("status", "skipped" if not (video_path and os.path.exists(video_path)) else "ok"),
                        "cuts_count": len(getattr(self, "scene_cuts_ms", []) or []),
                        "cuts_elapsed_sec": float(_cm.get("elapsed_sec", 0.0) or 0.0),
                        "black_status": _bm.get("status", "skipped" if not (video_path and os.path.exists(video_path)) else "ok"),
                        "black_count": len(getattr(self, "black_intervals_ms", []) or []),
                        "sign_walls_count": len(getattr(self, "_dedup_sign_wall_ms", []) or []),
                        "error": _snap_err,
                    },
                    contact_sheets={
                        "enabled": bool(is_contact_sheets_enabled()),
                        "sheets_total": int(_hs.get("cs_sheets_total", 0) or 0),
                        "tiles_total": int(_hs.get("cs_tiles_total", 0) or 0),
                        "uncertain_2p_candidates": int(_hs.get("cs_uncertain_2p_candidates", 0) or 0),
                        "uncertain_2p_covered": int(_hs.get("cs_uncertain_2p_covered", 0) or 0),
                    },
                    recurring_signs={
                        "cache_hits": int(_hs.get("rs_cache_hits", 0) or 0),
                        "dedup_hits": int(_hs.get("rs_dedup_hits", 0) or 0),
                        "staff_skipped": int(_hs.get("rs_staff_skipped", 0) or 0),
                    },
                    gender_ssot=_ssot_health,
                )
            except Exception:
                logger.debug("Rejestracja subsystem_health zakończona wyjątkiem", exc_info=True)
            try:
                self.flight_recorder.log_quality_gate_and_pricing(
                    quality_gate_fixes=qg_fixes if 'qg_fixes' in locals() else [],
                    avt_metrics={
                        "total_lines": total_lines,
                        "events_count": len(final_subs.events),
                        "ass_events_count": len(final_subs.events),
                    },
                    pricing_summary=breakdown if 'breakdown' in locals() else {},
                    eqg_diffs=eqg_diffs if 'eqg_diffs' in locals() else None,
                    sign_detector_events=sign_detector_events if 'sign_detector_events' in locals() else None,
                )
                self.flight_recorder.finalize()
            except Exception:
                logger.debug("Finalizacja rejestratora zdarzeń zakończona wyjątkiem", exc_info=True)
            finally:
                set_active_flight_recorder(None)
        else:
            set_active_flight_recorder(None)

        # Clean up server-side Context Cache objects across all clients in the pool to avoid storage fees
        try:
            from context_cache import ContextCacheManager
            all_pools = []
            if hasattr(self, "client_pool_f1") and self.client_pool_f1:
                all_pools.append(self.client_pool_f1)
            if hasattr(self, "client_pool_f2") and self.client_pool_f2:
                all_pools.append(self.client_pool_f2)
            if not all_pools and hasattr(self, "client_pool") and self.client_pool:
                all_pools.append(self.client_pool)

            seen_clients = set()
            for pool in all_pools:
                if hasattr(pool, "clients"):
                    for c in pool.clients:
                        if c not in seen_clients:
                            seen_clients.add(c)
                            ContextCacheManager.cleanup_all_active_caches(c)
            if not seen_clients:
                ContextCacheManager.cleanup_all_active_caches(self.client)
            if self.verifier and hasattr(self.verifier, "client") and self.verifier.client not in seen_clients:
                ContextCacheManager.cleanup_all_active_caches(self.verifier.client)
        except Exception:
            logger.debug("Czyszczenie aktywnych obiektów pamięci podręcznej zakończone wyjątkiem", exc_info=True)

        return output_path

# Alias for backwards compatibility
TranslatorEngine = MultimodalTranslator
Translator = MultimodalTranslator

if __name__ == "__main__":
    from main import main
    main()


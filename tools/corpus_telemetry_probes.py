# -*- coding: utf-8 -*-
"""
Offline Corpus & Telemetry Probes (Phase S: S9-S18, 0.00 PLN, Z1-pure, strictly read-only).

Combines three strictly read-only local data sources:
  1. E:\\corpus_analysis\\ (6,115 episodes / 1.98M lines / 150k signs via corpus_index.jsonl),
  2. Artefakty\\Tłumaczenia\\ (all production triples: events.jsonl + .ass + .en.ass),
  3. series_memory\\*_bible.json (all local series bibles) and manga_canon\\*.json,

to audit 10 decision-semantic-telemetry probe domains (S9-S18):
  - S9:  GLOSSARY_INFLECTION (enforce_locked_glossary_terms)
  - S10: F2_SELECTION_GENDER (_score_phase2_editorial_risk_detailed + _select_hydrogen_phase2_candidates)
  - S11: STYLE_SPOKEN_VS_SIGN (style_matrix.analyze_subtitles + classify_single_event)
  - S12: CAPITALIZATION_PAUSE_ELLIPSIS (_is_speaker_change_lowercase + _should_capitalize_after_sentence_end)
  - S13: NUMBER_OMISSION (audit_e1_gate._find_dropped_dialogue_number)
  - S14: TV_HONORIFIC_RELATIONS (_has_formal_tv_drift_in_pl + infer_relation_addressee_gender + a3_tv_hint)
  - S15: 2P_BLIND_POLYLOGUE (2P_blind, UNVERIFIED_2P_GENDER, NUMBER_2P_MISMATCH, K15, _is_verified_plural_2p_line)
  - S16: ALIAS_RELATIONS_BIBLE (substitute_canonical_honorific_alias, is_polish_adjective, audit_series_bibles)
  - S17: SIGN_FORMATTER_VECTORS (split_subtitle_syntactically, is_ass_vector_drawing, _strip_spurious_positioned_sign_parens, EQG layout)
  - S18: TELEMETRY_REPLAY (end-to-end deterministic replay on all production episodes + Phase B3 prioritization)
"""

from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import copy
from dataclasses import dataclass, field
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import sys
import time
from typing import Any, Dict, Iterable, List, Optional, Sequence, Set, Tuple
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
import audit_series_bibles as bible_auditor
import avt_formatter
from avt_formatter import is_ass_vector_drawing, split_subtitle_syntactically
import avt_linter
from corpus_audit_code import _align_en_pl_dialogues, _load_extracted_map
from corpus_index import load_subtitles_with_fallback
from corpus_litmus_audit import (
    _classify_lock_status,
    _md_esc,
    _resolve_episode_sub_paths,
    compute_temporal_iou,
    normalize_actor_name_for_declension,
)
import metadata as md
import scene_discourse
import series_memory as sm
import style_matrix
from style_matrix import EventRole, StyleMatrixReport, analyze_subtitles
import translator as tr
from verify_historical_corpus import _discover_episode_dirs, _find_triple_in_dir


if sys.stdout and hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
if sys.stderr and hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8")


ALL_PHASE_S_PROBES: Tuple[int, ...] = (9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19)

_ASS_TAG_RE = re.compile(r"\{[^}]*\}")
_HTML_TAG_RE = re.compile(r"</?[^>]+>")
_WORD_RE = re.compile(r"[A-Za-zĄĆĘŁŃÓŚŹŻąćęłńóśźż0-9]+(?:[-’'][A-Za-zĄĆĘŁŃÓŚŹŻąćęłńóśźż0-9]+)?")
_PLAIN_EN_YOU_RE = re.compile(r"\b(?:you|your|you're|you've|you'll|you'd)\b", re.IGNORECASE)
_EXPLICIT_EN_PLURAL_YOU_RE = re.compile(
    r"\b(?:you\s+(?:guys|all(?!\s+right\b)|two|three|both|folks|lot|people|kids|children|girls|boys|men|women)|"
    r"all\s+of\s+you|both\s+of\s+you|everyone|everybody|ladies\s+and\s+gentlemen)\b",
    re.IGNORECASE,
)
_PL_SG_2P_MARKER_RE = re.compile(
    r"\b(?:ty|cię|ci|tobą|tobie|twój|twoj[aąeiu]\w*|jesteś|masz|wiesz|możesz|chcesz|musisz|"
    r"[a-ząćęłńóśźż]{2,}(?:łeś|łaś|łbyś|łabyś))\b",
    re.IGNORECASE,
)
_FORMAL_PL_SURFACE_RE = re.compile(
    r"\b(?:proszę\s+pan[ia]|panie\s+[A-ZĄĆĘŁŃÓŚŹŻa-ząćęłńóśźż]{2,}|"
    r"pani\s+[A-ZĄĆĘŁŃÓŚŹŻa-ząćęłńóśźż]{2,}|panienko|mistrzu|"
    r"wasz[aąey]\s+(?:wysokość|wysokości|cesarska\s+mość|królewska\s+mość|ekscelencj\w*|miłość|miłości)|"
    r"czy\s+pan(?:i)?\b|jak\s+pan(?:i)?\b|co\s+pan(?:i)?\b|pan(?:a|u|ią)?\s+(?:sobie|raczy|uważa|myśli|sądzi|widzi|chce|może))\b",
    re.IGNORECASE,
)
_VECTOR_SPACED_P_RE = re.compile(r"\{[^}]*\\\s+p[1-9]\d*(?=[\\}\s])")
_VECTOR_RAW_COORDS_RE = re.compile(r"^\s*m\s+-?\d+(?:\.\d+)?\s+-?\d+(?:\.\d+)?\s+[lbsc]\s+-?\d+")
_EMPTY_BRACE_PREFIX_RE = re.compile(r"\{\}\s*\{")
_HARD_SIGN_GEOM_RE = re.compile(r"\\(?:pos|move|clip|iclip|p[1-9]\d*|frz|org)\b")
_AN_TAG_RE = re.compile(r"\\an[1-9](?![0-9])")
_EP_CARD_HEAD_RE = re.compile(
    r"^(episode|odcinek|chapter|rozdział|act|akt|part|część)\s+(\d+|[ivxlcdm]+)(.*)$",
    re.IGNORECASE | re.DOTALL,
)
_EXPLICIT_EP_SEP_RE = re.compile(r"^\s*(?:\\N|\\n|:|—|–|-)\s*\S")
_SPOKEN_EP_TAIL_RE = re.compile(
    r"^(?:\s+[a-ząćęłńóśźż]{2,}\b|['’]s\s+[a-ząćęłńóśźż]{2,}\b|,\s+[a-ząćęłńóśźż]{2,}\b)"
)
_SIGN_STYLE_EXPLICIT_RE = re.compile(
    r"(?<![a-ząćęłńóśźż])(?:ep\s*title|eptitle|title|titles|sign|signs|caption|captions|typeset|board|plansza|szyld)(?![a-ząćęłńóśźż])",
    re.IGNORECASE,
)
_SIGN_ACTOR_EXPLICIT_RE = re.compile(
    r"^(?:title|titles|eptitle|sign|signs|txt|text|caption|captions|board|screen|plansza|szyld)$",
    re.IGNORECASE,
)
_OBLIQUE_PL_ENDINGS = (
    "ioma", "oma", "ema", "ami", "ach", "om", "imi", "ymi", "im", "ym", "ego", "emu", "iem", "em", "owi", "iu",
)
_NUM_TIME_DATE_PCT_FRAC_RE = re.compile(
    r"(?:\b\d{1,2}:\d{2}\b|\b\d+(?:st|nd|rd|th)\b|\b\d+\s*(?:%|percent|per\s+cent)\b|\b\d+\s*/\s*\d+\b)",
    re.IGNORECASE,
)
_PL_COLLOQUIAL_OR_COLLECTIVE_NUM_RE = re.compile(
    r"\b(?:stów[aęyie]|dych[aęiy]|dwudziestk\w*|trzydziestk\w*|czterdziestk\w*|pięćdziesiątk\w*|"
    r"sześćdziesiątk\w*|siedemdziesiątk\w*|osiemdziesiątk\w*|dziewięćdziesiątk\w*|"
    r"setk\w*|tysią\w*|milion\w*|miliard\w*|kilkanaś\w*|kilkadziesi\w*|kilkaset|kilkuset|"
    r"paręnaś\w*|parędziesi\w*|paręset|tuzin\w*|kopa|kopy|ćwierć|półtorej|półtora|połow\w*|"
    r"dwójk\w*|trójk\w*|czwórk\w*|piątk\w*|szóstk\w*|siódemk\w*|ósemk\w*|dziewiątk\w*|dziesiątk\w*|"
    r"dwunastk\w*|piętnastk\w*|dwudziest\w*|trzydziest\w*|czterdziest\w*|pięćdziesiąt\w*|"
    r"kilkoro|dwoje|troje|czworo|pięcioro|sześcioro|siedmioro|ośmioro|dziewięcioro|dziesięcioro|"
    r"obaj|obie|oboje|obu|obydw\w*|raz|razy|dwukrotn\w*|trzykrotn\w*|stokrotn\w*|wielokrotn\w*)\b",
    re.IGNORECASE,
)
_PL_NUMBER_GLUE_STOPWORDS: frozenset[str] = frozenset({
    "a", "i", "o", "u", "w", "z", "we", "ze", "na", "do", "od", "za", "po",
    "to", "ta", "te", "ten", "tym", "tej", "tych", "tą", "tę",
    "że", "żeby", "by", "bo", "gdy", "czy", "ale", "lecz", "więc", "jak", "co",
    "nie", "tak", "już", "jeszcze", "teraz", "tylko", "może", "chyba",
    "się", "jest", "są", "był", "była", "było", "byli", "były", "będzie", "będą", "być",
    "mam", "masz", "ma", "mamy", "macie", "mają", "miał", "miała", "mi", "ci", "mu",
    "mnie", "cię", "ciebie", "go", "ją", "je", "jej", "jego", "ich", "nas", "was",
    "tu", "tam", "kto", "nic", "wszystko", "bardzo", "dobrze", "proszę", "przepraszam",
})


def parse_probes_arg(raw: str) -> List[int]:
    """Parses --probes argument ('all' or comma-separated integers in 9..18)."""
    s = (raw or "all").strip().lower()
    if not s or s == "all":
        return list(ALL_PHASE_S_PROBES)
    out: List[int] = []
    for tok in re.split(r"[\s,;]+", s):
        if not tok:
            continue
        tok_num = tok.lstrip("s")
        try:
            val = int(tok_num)
        except ValueError as exc:
            raise ValueError(f"Invalid probe identifier: {tok!r}") from exc
        if val not in ALL_PHASE_S_PROBES:
            raise ValueError(f"Unsupported Phase S probe id: {val} (valid: {ALL_PHASE_S_PROBES})")
        if val not in out:
            out.append(val)
    if not out:
        raise ValueError("No valid probes selected")
    return sorted(out)


def _strip_ass_and_html(text: str) -> str:
    t = _ASS_TAG_RE.sub("", str(text or ""))
    t = _HTML_TAG_RE.sub("", t)
    return t.replace(r"\N", " ").replace(r"\n", " ").replace(r"\h", " ").strip()


def _normalize_slug_tokens(text: str) -> Set[str]:
    cleaned = re.sub(r"[^a-z0-9]+", " ", str(text or "").lower()).strip()
    return {t for t in cleaned.split() if len(t) >= 3 and t not in {"the", "and", "bible", "json", "season", "part"}}


def _clean_en_start(en_text: str) -> str:
    vis = _strip_ass_and_html(en_text)
    vis = re.sub(r"^(?:[-–—\"'„”»(\[]\s*)+", "", vis).strip()
    return vis


def _leading_pl_body(pl_text: str) -> str:
    m = re.match(r"^((?:\{[^}]*\}|\s)*(?:[-–—](?:\{[^}]*\}|\s)+)?)", str(pl_text or ""))
    return str(pl_text or "")[len(m.group(1)):] if m else str(pl_text or "")


def _classify_track(style_name: str, text_raw: str) -> str:
    st = (style_name or "").strip().lower()
    if "top" in st or bool(re.search(r"\\an[789](?![0-9])", str(text_raw or ""))):
        return "top"
    return "bottom"


def _rate_100k(cnt: int, denom: int) -> float:
    return round(100000.0 * cnt / denom, 2) if denom > 0 else 0.0


def _pct(num: int, denom: int) -> float:
    return round(100.0 * num / denom, 2) if denom > 0 else 0.0


def _is_balanced_braces(text: str) -> bool:
    depth = 0
    for ch in text:
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth < 0:
                return False
    return depth == 0


def _extract_sign_spatial_tags(text: str) -> Set[str]:
    return set(re.findall(r"\\(?:pos|move)\([^)]*\)|\\an[1-9](?![0-9])", str(text or "")))


# ---------------------------------------------------------------------------
# Shared Data Loaders (strictly read-only, loaded once per run)
# ---------------------------------------------------------------------------


@dataclass
class _LoadedBibleInfo:
    path: Path
    slug_tokens: Set[str]
    raw_data: Dict[str, Any]
    ram_bible: Optional[sm.SeriesBible]
    multiword_glossary: List[Dict[str, str]] = field(default_factory=list)


@dataclass
class _LoadedProductionEpisode:
    series_slug: str
    ep_tag: str
    ep_dir: Path
    events_path: Path
    pl_path: Path
    en_path: Path
    locked_glossary: Dict[str, str] = field(default_factory=dict)
    line_evolutions: List[Dict[str, Any]] = field(default_factory=list)
    series_bible_relations: Dict[str, str] = field(default_factory=dict)
    e1_result: Optional[Dict[str, Any]] = None
    subs_pl: Optional[pysubs2.SSAFile] = None
    subs_en: Optional[pysubs2.SSAFile] = None
    matched_bible: Optional[_LoadedBibleInfo] = None


def _load_all_local_bibles(bibles_dir: Path) -> List[_LoadedBibleInfo]:
    """Loads all local *_bible.json strictly read-only into RAM (zero disk writes, zero HTTP)."""
    loaded: List[_LoadedBibleInfo] = []
    if not bibles_dir.exists() or not bibles_dir.is_dir():
        return loaded
    for bp in sorted(bibles_dir.glob("*_bible.json")):
        try:
            raw_data = json.loads(bp.read_text(encoding="utf-8"))
            if not isinstance(raw_data, dict):
                continue
        except Exception:
            continue
        ram_bible: Optional[sm.SeriesBible] = None
        try:
            ram_bible = bible_auditor._load_bible_readonly_in_ram(bp, raw_data)
        except Exception:
            ram_bible = None

        mw_gloss: List[Dict[str, str]] = []
        for sec in ("terminology", "glossary", "locked_glossary"):
            tbl = raw_data.get(sec)
            if isinstance(tbl, dict):
                for k, v in tbl.items():
                    ks = str(k or "").strip()
                    vs = str(v or "").strip()
                    if ks and vs and not re.search(r"[/;]", vs) and len(vs.split()) in (2, 3):
                        mw_gloss.append({"term_en": ks, "translation_pl": vs, "source": bp.name})

        title = str(raw_data.get("anime_title") or "")
        toks = _normalize_slug_tokens(bp.stem) | _normalize_slug_tokens(title)
        loaded.append(_LoadedBibleInfo(
            path=bp,
            slug_tokens=toks,
            raw_data=raw_data,
            ram_bible=ram_bible,
            multiword_glossary=mw_gloss,
        ))
    return loaded


def _load_manga_canon_multiword_glossary(canon_dir: Path) -> List[Dict[str, str]]:
    """Harvests 2- and 3-word glossary entries from manga_canon/*.json read-only."""
    out: List[Dict[str, str]] = []
    if not canon_dir.exists() or not canon_dir.is_dir():
        return out
    seen: Set[Tuple[str, str]] = set()
    for cp in sorted(canon_dir.glob("*.json")):
        if cp.name.startswith("."):
            continue
        try:
            data = json.loads(cp.read_text(encoding="utf-8"))
        except Exception:
            continue
        if not isinstance(data, dict):
            continue
        for sec in ("glossary", "terminology", "locked_glossary", "terms"):
            tbl = data.get(sec)
            if isinstance(tbl, dict):
                for k, v in tbl.items():
                    ks = str(k or "").strip()
                    vs = str(v.get("pl") if isinstance(v, dict) else v or "").strip()
                    if ks and vs and not re.search(r"[/;]", vs) and len(vs.split()) in (2, 3):
                        key_pair = (ks.lower(), vs.lower())
                        if key_pair not in seen:
                            seen.add(key_pair)
                            out.append({"term_en": ks, "translation_pl": vs, "source": cp.name})
            elif isinstance(tbl, list):
                for entry in tbl:
                    if not isinstance(entry, dict):
                        continue
                    ks = str(entry.get("en") or entry.get("term_en") or entry.get("source") or "").strip()
                    vs = str(entry.get("pl") or entry.get("translation_pl") or entry.get("target") or "").strip()
                    if ks and vs and not re.search(r"[/;]", vs) and len(vs.split()) in (2, 3):
                        key_pair = (ks.lower(), vs.lower())
                        if key_pair not in seen:
                            seen.add(key_pair)
                            out.append({"term_en": ks, "translation_pl": vs, "source": cp.name})
    return out


def _match_bible_for_series(series_slug: str, bibles: List[_LoadedBibleInfo]) -> Optional[_LoadedBibleInfo]:
    s_toks = _normalize_slug_tokens(series_slug)
    if not s_toks:
        return None
    best: Optional[_LoadedBibleInfo] = None
    best_score = 0.0
    for b in bibles:
        if not b.slug_tokens:
            continue
        inter = len(s_toks & b.slug_tokens)
        if inter == 0:
            continue
        score = inter / max(1, min(len(s_toks), len(b.slug_tokens)))
        if score > best_score and score >= 0.5:
            best_score = score
            best = b
    return best


def _load_production_episodes(
    corpus_dir: Path,
    bibles: List[_LoadedBibleInfo],
) -> List[_LoadedProductionEpisode]:
    """Discovers and parses all complete production triples under Artefakty/Tłumaczenia read-only."""
    episodes: List[_LoadedProductionEpisode] = []
    if not corpus_dir.exists() or not corpus_dir.is_dir():
        return episodes

    discovered = _discover_episode_dirs(corpus_dir)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", SubtitleAttributeWarning)
        for series_slug, ep_tag, ep_dir in discovered:
            triple = _find_triple_in_dir(ep_dir)
            if triple is None:
                continue
            ev_path, pl_path, en_path = triple
            locked_gloss: Dict[str, str] = {}
            line_evos: List[Dict[str, Any]] = []
            sb_rels: Dict[str, str] = {}

            try:
                with ev_path.open("r", encoding="utf-8", errors="replace") as fh:
                    for raw_line in fh:
                        s = raw_line.strip()
                        if not s:
                            continue
                        try:
                            rec = json.loads(s)
                        except Exception:
                            continue
                        st = rec.get("stage")
                        pl = rec.get("payload") or {}
                        if st == "series_bible":
                            lg = pl.get("locked_glossary")
                            if isinstance(lg, dict):
                                for k, v in lg.items():
                                    if k and v:
                                        locked_gloss[str(k).strip()] = str(v).strip()
                            rels = pl.get("relations")
                            if isinstance(rels, dict):
                                for rk, rv in rels.items():
                                    if rk and rv:
                                        sb_rels[str(rk).strip()] = str(rv).strip()
                        elif st == "line_evolution" and isinstance(pl, dict):
                            line_evos.append(pl)
            except Exception:
                continue

            subs_pl, _, _ = load_subtitles_with_fallback(pl_path)
            subs_en, _, _ = load_subtitles_with_fallback(en_path)
            ep_obj = _LoadedProductionEpisode(
                series_slug=series_slug,
                ep_tag=ep_tag,
                ep_dir=ep_dir,
                events_path=ev_path,
                pl_path=pl_path,
                en_path=en_path,
                locked_glossary=locked_gloss,
                line_evolutions=line_evos,
                series_bible_relations=sb_rels,
                subs_pl=subs_pl,
                subs_en=subs_en,
                matched_bible=_match_bible_for_series(series_slug, bibles),
            )
            episodes.append(ep_obj)
    return episodes


# ---------------------------------------------------------------------------
# S9: GLOSSARY_INFLECTION
# ---------------------------------------------------------------------------


def _is_inflected_glossary_degradation(before_pl: str, after_pl: str, trans_pl: str) -> bool:
    """
    Returns True when enforce_locked_glossary_terms mutates a line that ALREADY preserved
    all canonical term stems in inflected Polish forms (e.g. oblique instrumental/dative/locative).
    """
    if before_pl == after_pl:
        return False
    term_words = re.findall(r"[a-ząćęłńóśźż0-9]+", str(trans_pl or "").lower())
    if len(term_words) < 2:
        return False
    before_words = re.findall(r"[a-ząćęłńóśźż0-9]+", _strip_ass_and_html(before_pl).lower())
    if len(before_words) < len(term_words):
        return False
    t_stems = [tr._polish_glossary_stem(w) for w in term_words]
    b_stems = [tr._polish_glossary_stem(w) for w in before_words]
    n_t = len(t_stems)
    n_b = len(b_stems)
    max_win = n_t + 2
    for i in range(n_b):
        if b_stems[i] == t_stems[0]:
            matched = 1
            j = i + 1
            while matched < n_t and j < min(n_b, i + max_win):
                if b_stems[j] == t_stems[matched]:
                    matched += 1
                j += 1
            if matched == n_t:
                return True
    return False


class ProbeS9GlossaryInflection:
    """S9: Tests enforce_locked_glossary_terms across synthetic numeral matrix, production logs, and E:\\."""

    def __init__(
        self,
        harvested_entries: List[Dict[str, str]],
        max_examples: int = 20,
    ) -> None:
        self.max_examples = max_examples
        self.synthetic_checked = 0
        self.synthetic_degradations = 0
        self.synthetic_idem_failures = 0
        self.synthetic_examples: List[Dict[str, Any]] = []

        self.prod_checked = 0
        self.prod_mutations = 0
        self.prod_degradations = 0
        self.prod_idem_failures = 0
        self.prod_examples: List[Dict[str, Any]] = []

        self.corpus_checked = 0
        self.corpus_mutations = 0
        self.corpus_degradations = 0
        self.corpus_idem_failures = 0
        self.corpus_series: Set[str] = set()
        self.corpus_examples: List[Dict[str, Any]] = []

        # Build fast first-token lookup for multi-word EN terms (>= 2 words, >= 7 chars)
        self.harvested_by_first_en_tok: Dict[str, List[Dict[str, str]]] = defaultdict(list)
        seen_pairs: Set[Tuple[str, str]] = set()
        for ent in harvested_entries:
            en_s = str(ent.get("term_en") or "").strip()
            pl_s = str(ent.get("translation_pl") or "").strip()
            if not en_s or not pl_s or re.search(r"[/;]", pl_s):
                continue
            if len(pl_s.split()) not in (2, 3):
                continue
            en_toks = re.findall(r"[a-z0-9]+", en_s.lower())
            if len(en_toks) < 2 or len(en_s) < 7:
                continue
            key = (en_s.lower(), pl_s.lower())
            if key in seen_pairs:
                continue
            seen_pairs.add(key)
            # Index by the longest token in EN term to drastically minimize candidate hits
            anchor_tok = max(en_toks, key=len)
            if len(anchor_tok) >= 4:
                self.harvested_by_first_en_tok[anchor_tok].append(
                    {"term_en": en_s, "translation_pl": pl_s, "source": str(ent.get("source") or "")}
                )
        self.harvested_total_entries = len(seen_pairs)

    def run_synthetic_matrix(self) -> None:
        """Evaluates 2- and 3-word Polish numeral phrases across 2-10, 11-19, 20-90, 100 in M/D/C/B/N/Ms."""
        numeral_specs = [
            ("Two Great Knights", "Dwóch Wielkich Rycerzy", [
                "Dwaj Wielcy Rycerze ruszyli naprzód.",
                "Moc Dwóch Wielkich Rycerzy jest znana.",
                "Dwóm Wielkim Rycerzom oddano hołd.",
                "Spotkał Dwóch Wielkich Rycerzy.",
                "Walczył z Dwoma Wielkimi Rycerzami.",
                "Rozmawiali o Dwóch Wielkich Rycerzach.",
            ]),
            ("Three Great Masters", "Trzech Wielkich Mistrzów", [
                "Trzej Wielcy Mistrzowie przybyli.",
                "Rada Trzech Wielkich Mistrzów obradowała.",
                "Trzem Wielkim Mistrzom powierzono klucz.",
                "Wezwano Trzech Wielkich Mistrzów.",
                "Stanął przed Trzema Wielkimi Mistrzami.",
                "Wspominali o Trzech Wielkich Mistrzach.",
            ]),
            ("Four Great Kings", "Czterech Wielkich Królów", [
                "Czterech Wielkich Królów włada ziemią.",
                "Dwór Czterech Wielkich Królów milczał.",
                "Czterem Wielkim Królom złożono przysięgę.",
                "Pokonał Czterech Wielkich Królów.",
                "Pertraktował z Czterema Wielkimi Królami.",
                "Czytali o Czterech Wielkich Królach.",
            ]),
            ("Five Ancient Guardians", "Pięciu Dawnych Strażników", [
                "Pięciu Dawnych Strażników czuwa w bramie.",
                "Pieczęć Pięciu Dawnych Strażników pękła.",
                "Pięciu Dawnym Strażnikom należy się cześć.",
                "Rozmawiał z Pięcioma Dawnymi Strażnikami.",
                "Mówili o Pięciu Dawnych Strażnikach.",
            ]),
            ("Six Sacred Sages", "Sześciu Świętych Mędrców", [
                "Sześciu Świętych Mędrców spisało kronikę.",
                "Sześciu Świętym Mędrcom dano księgę.",
                "Naradzał się z Sześcioma Świętymi Mędrcami.",
                "Pamiętali o Sześciu Świętych Mędrcach.",
            ]),
            ("Seven Great Mages", "Siedmiu Wielkich Magów", [
                "Siedmiu Wielkich Magów strzeże królestwa.",
                "Siedmiu Wielkim Magom wręczono rozkaz.",
                "Stanął obok z Siedmioma Wielkimi Magami.",
                "Legendy krążą o Siedmiu Wielkich Magach.",
            ]),
            ("Eight Silver Blades", "Ośmiu Srebrnych Ostrzy", [
                "Ośmiu Srebrnych Ostrzy użyto w rytuale.",
                "Ośmiu Srebrnym Ostrzom przywrócono blask.",
                "Władał Ośmioma Srebrnymi Ostrzami.",
                "Pisali o Ośmiu Srebrnych Ostrzach.",
            ]),
            ("Nine Royal Guards", "Dziewięciu Królewskich Strażników", [
                "Dziewięciu Królewskich Strażników weszło na salę.",
                "Dziewięciu Królewskim Strażnikom wydano rozkaz.",
                "Wyruszył z Dziewięcioma Królewskimi Strażnikami.",
                "Rozprawiali o Dziewięciu Królewskich Strażnikach.",
            ]),
            ("Ten Elder Scholars", "Dziesięciu Starszych Uczonych", [
                "Dziesięciu Starszych Uczonych podpisało traktat.",
                "Dziesięciu Starszym Uczonym przyznano tytuł.",
                "Dyskutował z Dziesięcioma Starszymi Uczonymi.",
                "Słyszeli o Dziesięciu Starszych Uczonych.",
            ]),
            ("Twelve Golden Shields", "Dwunastu Złotych Tarcz", [
                "Dwunastu Złotych Tarcz brakowało w skarbcu.",
                "Dwunastu Złotym Tarczom nadano runy.",
                "Otoczył się Dwunastoma Złotymi Tarczami.",
                "Wspominał o Dwunastu Złotych Tarczach.",
            ]),
            ("Twenty Iron Golems", "Dwudziestu Żelaznych Golemów", [
                "Dwudziestu Żelaznych Golemów stanęło przed murem.",
                "Dwudziestu Żelaznym Golemom rozkazano marsz.",
                "Zderzył się z Dwudziestoma Żelaznymi Golemami.",
                "Meldowali o Dwudziestu Żelaznych Golemach.",
            ]),
            ("Hundred Imperial Soldiers", "Stu Cesarskich Żołnierzy", [
                "Stu Cesarskich Żołnierzy pilnuje bramy.",
                "Stu Cesarskim Żołnierzom wydano racje.",
                "Pomaszerował ze Stoma Cesarskimi Żołnierzami.",
                "Mówiono o Stu Cesarskich Żołnierzach.",
            ]),
            ("Seven Mages", "Siedmiu Magów", [
                "Siedmiu Magów weszło do komnaty.",
                "Siedmiu Magom przekazano zwój.",
                "Z Siedmioma Magami nikt nie wygrał.",
                "Słyszał o Siedmiu Magach.",
            ]),
            ("Grand Master", "Wielki Mistrz", [
                "Wielki Mistrz przemówił.",
                "Uczył się u Wielkiego Mistrza.",
                "Wielkiemu Mistrzowi złożono raport.",
                "Rozmawiał z Wielkim Mistrzem.",
                "Mówili o Wielkim Mistrzu.",
            ]),
        ]
        for en_term, pl_term, sentences in numeral_specs:
            gloss = [{"term_en": en_term, "translation_pl": pl_term}]
            en_sent = f"They spoke about the {en_term} today."
            for pl_sent in sentences:
                self.synthetic_checked += 1
                out1 = tr.enforce_locked_glossary_terms(en_sent, pl_sent, gloss, phase1_pl=pl_sent)
                out2 = tr.enforce_locked_glossary_terms(en_sent, out1, gloss, phase1_pl=out1)
                if out1 != pl_sent:
                    self.synthetic_degradations += 1
                    if len(self.synthetic_examples) < self.max_examples:
                        self.synthetic_examples.append({
                            "term_en": en_term,
                            "term_pl": pl_term,
                            "before": pl_sent,
                            "after": out1,
                        })
                if out2 != out1:
                    self.synthetic_idem_failures += 1

    def check_production_episode(self, ep: _LoadedProductionEpisode) -> None:
        if not ep.locked_glossary:
            return
        gloss_entries = [
            {"term_en": k, "translation_pl": v}
            for k, v in ep.locked_glossary.items()
            if k and v and not re.search(r"[/;]", v) and len(v.split()) in (2, 3)
        ]
        if not gloss_entries:
            return
        for le in ep.line_evolutions:
            if le.get("is_sign") or le.get("is_song"):
                continue
            en_t = str(le.get("en_text") or "").strip()
            pl_t = str(le.get("linter_pl") or le.get("phase2_pl") or le.get("phase1_pl") or "").strip()
            if not en_t or not pl_t:
                continue
            self.prod_checked += 1
            out1 = tr.enforce_locked_glossary_terms(en_t, pl_t, gloss_entries, phase1_pl=pl_t)
            if out1 != pl_t:
                self.prod_mutations += 1
                out2 = tr.enforce_locked_glossary_terms(en_t, out1, gloss_entries, phase1_pl=out1)
                if out2 != out1:
                    self.prod_idem_failures += 1
                degraded_term = None
                for ge in gloss_entries:
                    if _is_inflected_glossary_degradation(pl_t, out1, ge["translation_pl"]):
                        degraded_term = ge
                        break
                if degraded_term is not None:
                    self.prod_degradations += 1
                    if len(self.prod_examples) < self.max_examples:
                        self.prod_examples.append({
                            "episode": f"{ep.series_slug}/{ep.ep_tag}",
                            "line_id": le.get("line_id"),
                            "term_en": degraded_term["term_en"],
                            "term_pl": degraded_term["translation_pl"],
                            "en": en_t[:160],
                            "before": pl_t[:160],
                            "after": out1[:160],
                        })

    def check_corpus_pair(self, en_pure: str, pl_raw: str, series_folder: str, episode_id: str) -> None:
        if not self.harvested_by_first_en_tok or not en_pure or not pl_raw:
            return
        en_low = en_pure.lower()
        en_toks = set(re.findall(r"[a-z0-9]{4,}", en_low))
        if not en_toks:
            return
        cands: List[Dict[str, str]] = []
        for tok in en_toks:
            hits = self.harvested_by_first_en_tok.get(tok)
            if hits:
                for ent in hits:
                    if ent["term_en"].lower() in en_low:
                        cands.append(ent)
        if not cands:
            return
        self.corpus_checked += 1
        out1 = tr.enforce_locked_glossary_terms(en_pure, pl_raw, cands, phase1_pl=pl_raw)
        if out1 != pl_raw:
            self.corpus_mutations += 1
            self.corpus_series.add(series_folder)
            out2 = tr.enforce_locked_glossary_terms(en_pure, out1, cands, phase1_pl=out1)
            if out2 != out1:
                self.corpus_idem_failures += 1
            degraded_ent = None
            for ent in cands:
                if _is_inflected_glossary_degradation(pl_raw, out1, ent["translation_pl"]):
                    degraded_ent = ent
                    break
            if degraded_ent is not None:
                self.corpus_degradations += 1
                if len(self.corpus_examples) < self.max_examples:
                    self.corpus_examples.append({
                        "series": series_folder,
                        "episode_id": episode_id,
                        "term_en": degraded_ent["term_en"],
                        "term_pl": degraded_ent["translation_pl"],
                        "en": en_pure[:160],
                        "before": pl_raw[:160],
                        "after": out1[:160],
                    })

    def to_dict(self) -> Dict[str, Any]:
        total_deg = self.synthetic_degradations + self.prod_degradations + self.corpus_degradations
        total_idem = self.synthetic_idem_failures + self.prod_idem_failures + self.corpus_idem_failures
        return {
            "status": "PASS" if (total_deg == 0 and total_idem == 0) else "FINDINGS",
            "harvested_multiword_terms": self.harvested_total_entries,
            "synthetic_checked": self.synthetic_checked,
            "synthetic_degradations": self.synthetic_degradations,
            "prod_lines_checked": self.prod_checked,
            "prod_mutations": self.prod_mutations,
            "prod_degradations": self.prod_degradations,
            "corpus_pairs_checked": self.corpus_checked,
            "corpus_mutations": self.corpus_mutations,
            "corpus_degradations": self.corpus_degradations,
            "corpus_mutated_series": len(self.corpus_series),
            "degradations": total_deg,
            "idempotence_failures": total_idem,
            "synthetic_examples": self.synthetic_examples,
            "prod_examples": self.prod_examples,
            "corpus_examples": self.corpus_examples,
        }


# ---------------------------------------------------------------------------
# S10: F2_SELECTION_GENDER
# ---------------------------------------------------------------------------


def _build_f2_item_from_line_evo(le: Dict[str, Any], use_phase1: bool = True) -> Dict[str, Any]:
    pl_txt = str(le.get("phase1_pl") or le.get("linter_pl") or "") if use_phase1 else str(le.get("linter_pl") or le.get("phase2_pl") or le.get("phase1_pl") or "")
    notes_meta = le.get("notes_meta") if isinstance(le.get("notes_meta"), dict) else {}
    tv_hint = str(notes_meta.get("a3_tv_hint") or "")
    return {
        "id": le.get("line_id"),
        "start_ms": le.get("start_ms"),
        "end_ms": le.get("end_ms"),
        "style": str(le.get("style") or "Default"),
        "speaker_name": str(le.get("actor") or ""),
        "raw_actor": str(le.get("raw_actor") or le.get("actor") or ""),
        "speaker_gender_source": str(le.get("speaker_gender_source") or ""),
        "telemetry_tag": str(le.get("telemetry_tag") or ""),
        "en": str(le.get("en_text") or ""),
        "pl": pl_txt,
        "is_sign": bool(le.get("is_sign")),
        "is_song": bool(le.get("is_song")),
        "is_internal_monologue": bool(le.get("is_internal_monologue")),
        "is_uncertain_2p_gender": bool(notes_meta.get("is_uncertain_2p_gender")),
        "tv_directive": f"[Zwrot T-V: {tv_hint}]" if tv_hint else "",
        "notes": "",
    }


def run_probe_s10_f2_selection_gender(
    prod_episodes: List[_LoadedProductionEpisode],
    max_examples: int = 20,
) -> Dict[str, Any]:
    """S10: Audits 1P/2P gender mismatch escalation & batch_cap bypass on synthetic matrix + all production logs."""
    score_fn = tr.MultimodalTranslator._score_phase2_editorial_risk_detailed
    tr_stub = tr.MultimodalTranslator.__new__(tr.MultimodalTranslator)

    # 1. Synthetic positive matrix (4 directions)
    synth_pos = [
        {"id": 1, "en": "We got it!", "pl": "Dostałyśmy to!", "speaker_name": "HeroAlpha", "speaker_gender": "MALE", "speaker_confidence": 0.98, "notes": ""},
        {"id": 2, "en": "I saw it.", "pl": "Widziałam to.", "speaker_name": "HeroAlpha", "speaker_gender": "MALE", "speaker_confidence": 0.98, "notes": ""},
        {"id": 3, "en": "I would go.", "pl": "Poszłabym tam.", "telemetry_tag": "[Mówca: HeroAlpha (MASCULINE)]", "notes": ""},
        {"id": 4, "en": "I did it.", "pl": "Zrobiłem wszystko.", "speaker_name": "HeroineBeta", "speaker_gender": "FEMALE", "speaker_confidence": 0.98, "notes": ""},
        {"id": 5, "en": "I would try.", "pl": "Spróbowałbym jeszcze raz.", "telemetry_tag": "[Mówca: HeroineBeta (FEMININE)]", "notes": ""},
        {"id": 6, "en": "Did you go?", "pl": "Poszedłeś sam?", "target_gender": "FEMALE", "target_confidence": 0.95, "notes": ""},
        {"id": 7, "en": "Are you sure?", "pl": "Jesteś pewien i gotowy?", "telemetry_tag": "[Adresat: HeroineBeta (FEMININE)]", "notes": ""},
        {"id": 8, "en": "Would you help?", "pl": "Pomógłbyś mi?", "target_gender": "FEMALE", "target_confidence": 0.92, "notes": ""},
        {"id": 9, "en": "Did you hear?", "pl": "Słyszałaś to?", "target_gender": "MALE", "target_confidence": 0.95, "notes": ""},
        {"id": 10, "en": "Are you ready?", "pl": "Jesteś pewna i gotowa?", "telemetry_tag": "[Adresat: HeroAlpha (MASCULINE)]", "notes": ""},
        {"id": 11, "en": "Would you stay?", "pl": "Zostałabyś tu?", "target_gender": "MALE", "target_confidence": 0.92, "notes": ""},
    ]
    fillers = [
        {
            "id": 100 + i,
            "en": f"High risk missing singing filler line {i} with many extra tokens.",
            "pl": f"Wypełniacz wysokiego ryzyka numer {i}.",
            "is_missing_translation": True,
            "is_song": True,
            "calque_score": 0.9,
            "cps": 32.0,
            "audio_alert": "alert",
            "notes": "pułapka_profilera zmiana trybu",
            "speaker_name": "NeutralSpk",
            "start_ms": i * 2000,
            "end_ms": i * 2000 + 1500,
        }
        for i in range(16)
    ]
    synth_batch = [dict(x) for x in fillers] + [dict(x) for x in synth_pos]
    sel_synth = tr_stub._select_hydrogen_phase2_candidates(synth_batch, total_batches=10, episode_line_cap=10)
    sel_synth_ids = {it["id"] for it in sel_synth}

    synth_fn = 0
    for it in synth_pos:
        sc, crit, reasons = score_fn(dict(it))
        has_tag = any(r.startswith(("verified_1p_gender_mismatch:", "verified_2p_gender_mismatch:")) for r in reasons)
        if not (has_tag and sc >= 250 and crit and it["id"] in sel_synth_ids):
            synth_fn += 1

    # 2. Synthetic negative controls
    synth_neg = [
        {"en": "I call you.", "pl": "Wołam cię od dawna.", "speaker_gender": "MALE"},
        {"en": "What trash.", "pl": "To zwykły chłam, nie kłam!", "speaker_gender": "MALE"},
        {"en": "I act now.", "pl": "Działam zgodnie z planem.", "speaker_gender": "MALE"},
        {"en": "Whole body.", "pl": "Drżę całym ciałem.", "speaker_gender": "FEMALE"},
        {"en": "With the work.", "pl": "Z dziełem mistrza nie ma żartów.", "speaker_gender": "FEMALE"},
        {"en": "Under table.", "pl": "Klucz jest pod stołem.", "speaker_gender": "FEMALE"},
        {"en": "Collective.", "pl": "Zrobiłyśmy to razem!", "speaker_gender": "MALE", "is_collective": True},
        {"en": "Monologue.", "pl": "Zrobiłeś błąd.", "target_gender": "FEMALE", "is_internal_monologue": True},
        {"en": "Uncertain 2P.", "pl": "Zrobiłeś błąd.", "telemetry_tag": "[Adresat_2os: UNCERTAIN (HeroAlpha:M, HeroineBeta:F)]"},
        {"en": "Plural addr.", "pl": "Zrobiłeś błąd.", "target_gender": "FEMALE", "is_plural_addressee": True},
    ]
    fp_neg = 0
    fp_neg_examples: List[Dict[str, Any]] = []
    for it in synth_neg:
        _, _, reasons = score_fn(dict(it))
        if any(r.startswith(("verified_1p_gender_mismatch:", "verified_2p_gender_mismatch:")) for r in reasons):
            fp_neg += 1
            fp_neg_examples.append({"pl": it["pl"], "reasons": reasons})

    # 3. Real production events.jsonl replay
    real_total_lines = 0
    real_mismatches_total = 0
    real_1p_hits = 0
    real_2p_hits = 0
    historical_missed_in_log = 0
    now_caught_on_head = 0
    real_fn_missed = 0
    real_examples: List[Dict[str, Any]] = []
    episodes_with_mismatches: Set[str] = set()

    for ep in prod_episodes:
        by_batch: Dict[Any, List[Dict[str, Any]]] = defaultdict(list)
        for le in ep.line_evolutions:
            by_batch[le.get("batch_id", 0)].append(le)
        n_batches = max(1, len(by_batch))

        for b_id, b_lines in sorted(by_batch.items(), key=lambda kv: str(kv[0])):
            batch_items = [_build_f2_item_from_line_evo(le, use_phase1=True) for le in b_lines]
            real_total_lines += len(batch_items)
            sel_items = tr_stub._select_hydrogen_phase2_candidates(
                batch_items,
                total_batches=n_batches,
                episode_line_cap=10,
            )
            sel_ids = {it["id"] for it in sel_items}

            for le, it in zip(b_lines, batch_items):
                if it.get("is_sign") or it.get("is_song"):
                    continue
                reasons = it.get("f2_score_reasons") or []
                is_1p = any(str(r).startswith("verified_1p_gender_mismatch:") for r in reasons)
                is_2p = any(str(r).startswith("verified_2p_gender_mismatch:") for r in reasons)
                if not (is_1p or is_2p):
                    continue
                real_mismatches_total += 1
                if is_1p:
                    real_1p_hits += 1
                if is_2p:
                    real_2p_hits += 1
                ep_key = f"{ep.series_slug}/{ep.ep_tag}"
                episodes_with_mismatches.add(ep_key)

                hist_sel = bool(le.get("f2_selected"))
                if not hist_sel:
                    historical_missed_in_log += 1
                now_ok = bool(it.get("f2_selected") and int(it.get("f2_score") or 0) >= 250 and it["id"] in sel_ids)
                if now_ok:
                    now_caught_on_head += 1
                else:
                    real_fn_missed += 1

                if len(real_examples) < max_examples:
                    real_examples.append({
                        "episode": ep_key,
                        "line_id": le.get("line_id"),
                        "kind": "1P+2P" if (is_1p and is_2p) else ("1P" if is_1p else "2P"),
                        "hist_f2_selected": hist_sel,
                        "now_f2_selected": now_ok,
                        "now_f2_score": int(it.get("f2_score") or 0),
                        "telemetry_tag": str(le.get("telemetry_tag") or "")[:120],
                        "en": str(le.get("en_text") or "")[:120],
                        "phase1_pl": str(le.get("phase1_pl") or "")[:140],
                        "linter_pl": str(le.get("linter_pl") or "")[:140],
                    })

    total_fn = synth_fn + real_fn_missed
    return {
        "status": "PASS" if (total_fn == 0 and fp_neg == 0) else "FINDINGS",
        "synthetic_positive_checked": len(synth_pos),
        "synthetic_fn": synth_fn,
        "synthetic_negative_checked": len(synth_neg),
        "fp_on_negative_controls": fp_neg,
        "fp_neg_examples": fp_neg_examples,
        "prod_lines_evaluated": real_total_lines,
        "real_verified_mismatches_total": real_mismatches_total,
        "real_1p_hits": real_1p_hits,
        "real_2p_hits": real_2p_hits,
        "affected_production_episodes": len(episodes_with_mismatches),
        "historical_missed_in_log": historical_missed_in_log,
        "now_caught_on_7f214c8": now_caught_on_head,
        "fn_missed_verified_mismatches": total_fn,
        "examples": real_examples,
    }


# ---------------------------------------------------------------------------
# S11: STYLE_SPOKEN_VS_SIGN
# ---------------------------------------------------------------------------


class ProbeS11StyleSpokenVsSign:
    """S11: Audits style_matrix separation of spoken Main/Default dialogue vs real title cards/signs."""

    def __init__(self, max_examples: int = 20) -> None:
        self.max_examples = max_examples
        self.files_scanned = 0
        self.events_scanned = 0
        self.spoken_allcaps_fp = 0
        self.spoken_episode_sentence_fp = 0
        self.other_spoken_as_sign_count = 0
        self.real_title_card_fn = 0

        self.allcaps_fp_examples: List[Dict[str, Any]] = []
        self.episode_fp_examples: List[Dict[str, Any]] = []
        self.other_spoken_examples: List[Dict[str, Any]] = []
        self.title_card_fn_examples: List[Dict[str, Any]] = []
        self._other_seen: Set[Tuple[str, str]] = set()
        self._other_series: Set[str] = set()
        self._fp_series: Set[str] = set()
        self._fn_series: Set[str] = set()

    def scan_subs(self, subs: pysubs2.SSAFile, source_tag: str, series_tag: str) -> None:
        self.files_scanned += 1
        report = analyze_subtitles(subs)
        for idx, ev in enumerate(subs.events):
            if ev.is_comment:
                continue
            self.events_scanned += 1
            role = report.event_roles[idx]
            detail = report.event_details[idx] if idx < len(report.event_details) else ""
            raw_text = ev.text or ""
            style_name = (ev.style or "").strip()
            style_low = style_name.lower()
            actor_name = (ev.name or "").strip()
            actor_low = actor_name.lower()

            if is_ass_vector_drawing(raw_text):
                continue

            clean_t = _ASS_TAG_RE.sub("", raw_text).strip()
            has_hard_geom = bool(_HARD_SIGN_GEOM_RE.search(raw_text))
            has_an_tag = bool(_AN_TAG_RE.search(raw_text))
            is_pure_dlg = style_low in style_matrix._PURE_DIALOGUE_STYLES
            has_char_actor = bool(actor_low) and not bool(style_matrix._SPOKEN_NON_CHAR_ACTOR_RE.search(actor_low))

            # 1. Spoken dialogue misclassified as SIGN_*
            if (
                is_pure_dlg
                and has_char_actor
                and not has_hard_geom
                and not has_an_tag
                and role in (EventRole.SIGN_OVERLAY, EventRole.SIGN_LOCATIONAL)
            ):
                is_all_caps = style_matrix.is_structural_all_caps_sign(
                    clean_t, style_name=style_name, actor_name=actor_name, has_geom_tag=False
                )
                m_ep = _EP_CARD_HEAD_RE.match(clean_t)
                is_ep_sent = False
                if m_ep:
                    tail = m_ep.group(3) or ""
                    is_sep = (not tail.strip()) or bool(_EXPLICIT_EP_SEP_RE.match(tail))
                    is_ep_sent = (not is_sep) and (
                        bool(_SPOKEN_EP_TAIL_RE.match(tail))
                        or bool(re.search(r"[!?][\"'”»)\]]*$", clean_t))
                    )

                if is_all_caps and (len(clean_t) <= 12 or bool(re.search(r"[!?][\"'”»)\]]*$", clean_t))):
                    self.spoken_allcaps_fp += 1
                    self._fp_series.add(series_tag)
                    if len(self.allcaps_fp_examples) < self.max_examples:
                        self.allcaps_fp_examples.append({
                            "source": source_tag, "style": style_name, "actor": actor_name,
                            "role": role.value, "detail": detail, "text": clean_t[:140],
                        })
                elif is_ep_sent:
                    self.spoken_episode_sentence_fp += 1
                    self._fp_series.add(series_tag)
                    if len(self.episode_fp_examples) < self.max_examples:
                        self.episode_fp_examples.append({
                            "source": source_tag, "style": style_name, "actor": actor_name,
                            "role": role.value, "detail": detail, "text": clean_t[:140],
                        })
                else:
                    # Exclude real explicit Episode cards (e.g. 'Episode 12\NTitle') or song lines
                    is_real_card_in_main = False
                    if m_ep:
                        tail = m_ep.group(3) or ""
                        if (not tail.strip()) or bool(_EXPLICIT_EP_SEP_RE.match(tail)):
                            is_real_card_in_main = True
                    if not is_real_card_in_main:
                        self.other_spoken_as_sign_count += 1
                        self._other_series.add(series_tag)
                        ok_key = (series_tag, clean_t[:80])
                        if len(self.other_spoken_examples) < self.max_examples and ok_key not in self._other_seen:
                            self._other_seen.add(ok_key)
                            self.other_spoken_examples.append({
                                "source": source_tag, "style": style_name, "actor": actor_name,
                                "role": role.value, "detail": detail, "text": clean_t[:140],
                            })

            # 2. Real title cards / signs degraded to DIALOGUE_BOTTOM
            is_explicit_sign_st = bool(_SIGN_STYLE_EXPLICIT_RE.search(style_low)) and not bool(re.search(r"\bsubtitles?\b", style_low))
            is_explicit_sign_act = bool(_SIGN_ACTOR_EXPLICIT_RE.match(actor_low))
            m_ep2 = _EP_CARD_HEAD_RE.match(clean_t)
            is_explicit_ep_card = bool(
                m_ep2
                and (not (m_ep2.group(3) or "").strip() or bool(_EXPLICIT_EP_SEP_RE.match(m_ep2.group(3) or "")))
                and (not actor_low or is_explicit_sign_act or is_explicit_sign_st)
            )
            if (is_explicit_sign_st or is_explicit_ep_card) and role == EventRole.DIALOGUE_BOTTOM:
                self.real_title_card_fn += 1
                self._fn_series.add(series_tag)
                if len(self.title_card_fn_examples) < self.max_examples:
                    self.title_card_fn_examples.append({
                        "source": source_tag, "style": style_name, "actor": actor_name,
                        "role": role.value, "detail": detail, "text": clean_t[:140],
                    })

    def to_dict(self) -> Dict[str, Any]:
        spoken_fp_total = self.spoken_allcaps_fp + self.spoken_episode_sentence_fp
        return {
            "status": "PASS" if (spoken_fp_total == 0 and self.real_title_card_fn == 0) else "FINDINGS",
            "files_scanned": self.files_scanned,
            "events_scanned": self.events_scanned,
            "spoken_allcaps_fp": self.spoken_allcaps_fp,
            "spoken_episode_sentence_fp": self.spoken_episode_sentence_fp,
            "spoken_main_as_sign_fp": spoken_fp_total,
            "other_spoken_as_sign_count": self.other_spoken_as_sign_count,
            "other_spoken_affected_series": len(self._other_series),
            "real_title_card_fn": self.real_title_card_fn,
            "allcaps_fp_examples": self.allcaps_fp_examples,
            "episode_fp_examples": self.episode_fp_examples,
            "other_spoken_examples": self.other_spoken_examples,
            "title_card_fn_examples": self.title_card_fn_examples,
        }


# ---------------------------------------------------------------------------
# S12: CAPITALIZATION_PAUSE_ELLIPSIS
# ---------------------------------------------------------------------------


class ProbeS12CapitalizationPauseEllipsis:
    """S12: Audits _should_capitalize_after_sentence_end & _is_speaker_change_lowercase on prod logs + E:\\."""

    def __init__(self, max_examples: int = 20) -> None:
        self.max_examples = max_examples
        self.checked_lowercase_transitions = 0
        self.positive_long_pause_cases = 0
        self.positive_ellipsis_cases = 0
        self.missed_long_pause_or_ellipsis_cap = 0
        self.f2_speaker_change_trigger_count = 0
        self.checked_negative_continuations = 0
        self.fp_true_continuation_cap = 0

        self.missed_examples: List[Dict[str, Any]] = []
        self.fp_examples: List[Dict[str, Any]] = []
        self.caught_examples: List[Dict[str, Any]] = []
        self._caught_seen: Set[Tuple[str, str]] = set()

    def run_synthetic_controls(self) -> None:
        # Positive controls: >=3500 ms pause and 0 ms post-ellipsis uppercase EN
        pos_cases = [
            ("Dobrze,", "We should leave.", "powinniśmy iść.", 5000, False),
            ("Dobrze,", "We should leave.", "powinniśmy iść.", 3500, False),
            ("Czekaj...", "Oh yes, right now.", "och tak, już teraz.", 0, True),
            ("Czekaj...", "Let's go!", "chodźmy!", 0, True),
            ("Czekaj...", "Coming!", "już idę!", 0, True),
        ]
        for prev_pl, curr_en, curr_pl, gap_ms, prev_ell in pos_cases:
            self.checked_lowercase_transitions += 1
            if gap_ms >= 3500:
                self.positive_long_pause_cases += 1
            else:
                self.positive_ellipsis_cases += 1
            ok_det = tr._should_capitalize_after_sentence_end(
                curr_text=curr_pl,
                curr_speaker="HeroAlpha",
                curr_track="bottom",
                last_ended_by_track={"bottom": False},
                last_ended_by_speaker={"heroalpha": False},
                curr_start_ms=2000 + gap_ms,
                last_end_ms_by_speaker={"heroalpha": 2000},
                last_ended_ellipsis_by_speaker={"heroalpha": prev_ell},
                orig_en=curr_en,
            )
            ok_f2 = tr.MultimodalTranslator._is_speaker_change_lowercase(
                {"style": "Default", "speaker_name": "HeroAlpha", "start_ms": 1000, "end_ms": 2000, "pl": prev_pl, "is_internal_monologue": False},
                {"style": "Default", "speaker_name": "HeroAlpha", "start_ms": 2000 + gap_ms, "end_ms": 3500 + gap_ms, "en": curr_en, "pl": curr_pl, "is_internal_monologue": False},
            )
            if ok_f2:
                self.f2_speaker_change_trigger_count += 1
            if not ok_det:
                self.missed_long_pause_or_ellipsis_cap += 1
                self.missed_examples.append({"source": "synthetic", "gap_ms": gap_ms, "prev_pl": prev_pl, "en": curr_en, "pl": curr_pl})

        # Negative controls: true split-sentence continuations
        neg_cases = [
            ("Jeśli wrócisz,", "we can finish the plan.", "możemy dokończyć plan.", 150, False),
            ("Wiedziałem,", "that she would wait.", "że będzie czekać.", 400, False),
            ("Czekaj...", "and then he vanished.", "a potem zniknął.", 200, True),
            ("W sumie...", "never mind.", "nieważne.", 300, True),
        ]
        for prev_pl, curr_en, curr_pl, gap_ms, prev_ell in neg_cases:
            self.checked_negative_continuations += 1
            fp_det = tr._should_capitalize_after_sentence_end(
                curr_text=curr_pl,
                curr_speaker="HeroAlpha",
                curr_track="bottom",
                last_ended_by_track={"bottom": False},
                last_ended_by_speaker={"heroalpha": False},
                curr_start_ms=2000 + gap_ms,
                last_end_ms_by_speaker={"heroalpha": 2000},
                last_ended_ellipsis_by_speaker={"heroalpha": prev_ell},
                orig_en=curr_en,
            )
            if fp_det:
                self.fp_true_continuation_cap += 1
                self.fp_examples.append({"source": "synthetic", "gap_ms": gap_ms, "prev_pl": prev_pl, "en": curr_en, "pl": curr_pl})

    def evaluate_sequence(
        self,
        items: List[Dict[str, Any]],
        source_tag: str,
    ) -> None:
        """Evaluates ordered dialogue lines [{start_ms, end_ms, style, speaker, en, pl, is_mono}]."""
        last_ended_by_track: Dict[str, bool] = {}
        last_ended_by_speaker: Dict[str, bool] = {}
        last_end_ms_by_speaker: Dict[str, int] = {}
        last_ended_ellipsis_by_speaker: Dict[str, bool] = {}
        last_end_ms_by_track: Dict[str, int] = {}
        last_ended_ellipsis_by_track: Dict[str, bool] = {}
        prev_by_track: Dict[str, Dict[str, Any]] = {}

        for it in items:
            pl_raw = str(it.get("pl") or "")
            en_raw = str(it.get("en") or "")
            spk = str(it.get("speaker") or "").strip()
            spk_low = spk.lower()
            style_s = str(it.get("style") or "Default")
            track = _classify_track(style_s, pl_raw)
            start_ms = int(it.get("start_ms") or 0)
            end_ms = int(it.get("end_ms") or 0)

            rest = _leading_pl_body(pl_raw)
            prev_it = prev_by_track.get(track)

            if prev_it is not None and rest and not rest.startswith(("...", "…")) and rest[0].islower():
                en_clean = _clean_en_start(en_raw)
                en_starts_upper = bool(en_clean and en_clean[0].isupper() and not en_clean.startswith(("...", "…")))
                en_starts_lower = bool(en_clean and en_clean[0].islower())

                is_named_spk = bool(spk_low and spk_low not in tr._GENERIC_CONTINUITY_SPEAKERS)
                if is_named_spk and spk_low in last_end_ms_by_speaker:
                    gap_ms = start_ms - last_end_ms_by_speaker[spk_low]
                    prev_ended_ell = bool(last_ended_ellipsis_by_speaker.get(spk_low))
                    prev_ended_sent = bool(last_ended_by_speaker.get(spk_low))
                elif track in last_end_ms_by_track:
                    gap_ms = start_ms - last_end_ms_by_track[track]
                    prev_ended_ell = bool(last_ended_ellipsis_by_track.get(track))
                    prev_ended_sent = bool(last_ended_by_track.get(track))
                else:
                    gap_ms = -999999
                    prev_ended_ell = False
                    prev_ended_sent = False

                is_pos_long = (gap_ms >= 3500 and en_starts_upper)
                is_pos_ell = (prev_ended_ell and gap_ms >= 0 and en_starts_upper)
                if is_pos_long or is_pos_ell:
                    self.checked_lowercase_transitions += 1
                    if is_pos_long:
                        self.positive_long_pause_cases += 1
                    else:
                        self.positive_ellipsis_cases += 1

                    det_ok = tr._should_capitalize_after_sentence_end(
                        curr_text=pl_raw,
                        curr_speaker=spk,
                        curr_track=track,
                        last_ended_by_track=last_ended_by_track,
                        last_ended_by_speaker=last_ended_by_speaker,
                        curr_start_ms=start_ms,
                        last_end_ms_by_speaker=last_end_ms_by_speaker,
                        last_ended_ellipsis_by_speaker=last_ended_ellipsis_by_speaker,
                        orig_en=en_raw,
                        last_end_ms_by_track=last_end_ms_by_track,
                        last_ended_ellipsis_by_track=last_ended_ellipsis_by_track,
                    )
                    f2_ok = tr.MultimodalTranslator._is_speaker_change_lowercase(prev_it, it)
                    if f2_ok:
                        self.f2_speaker_change_trigger_count += 1
                    if not det_ok:
                        self.missed_long_pause_or_ellipsis_cap += 1
                        if len(self.missed_examples) < self.max_examples:
                            self.missed_examples.append({
                                "source": source_tag,
                                "gap_ms": gap_ms,
                                "prev_ell": prev_ended_ell,
                                "speaker": spk,
                                "en": en_clean[:120],
                                "pl": _strip_ass_and_html(pl_raw)[:120],
                            })
                    else:
                        ck = (source_tag.split(":")[0], _strip_ass_and_html(pl_raw)[:60])
                        if len(self.caught_examples) < self.max_examples and ck not in self._caught_seen:
                            self._caught_seen.add(ck)
                            self.caught_examples.append({
                                "source": source_tag,
                                "gap_ms": gap_ms,
                                "prev_ell": prev_ended_ell,
                                "f2_triggered": f2_ok,
                                "en": en_clean[:100],
                                "pl": _strip_ass_and_html(pl_raw)[:100],
                            })
                elif (
                    not prev_ended_sent
                    and not prev_ended_ell
                    and 0 <= gap_ms < 1000
                    and en_starts_lower
                    and is_named_spk
                    and spk_low == str(prev_it.get("speaker") or "").strip().lower()
                ):
                    self.checked_negative_continuations += 1
                    fp_det = tr._should_capitalize_after_sentence_end(
                        curr_text=pl_raw,
                        curr_speaker=spk,
                        curr_track=track,
                        last_ended_by_track=last_ended_by_track,
                        last_ended_by_speaker=last_ended_by_speaker,
                        curr_start_ms=start_ms,
                        last_end_ms_by_speaker=last_end_ms_by_speaker,
                        last_ended_ellipsis_by_speaker=last_ended_ellipsis_by_speaker,
                        orig_en=en_raw,
                        last_end_ms_by_track=last_end_ms_by_track,
                        last_ended_ellipsis_by_track=last_ended_ellipsis_by_track,
                    )
                    if fp_det:
                        self.fp_true_continuation_cap += 1
                        if len(self.fp_examples) < self.max_examples:
                            self.fp_examples.append({
                                "source": source_tag,
                                "gap_ms": gap_ms,
                                "speaker": spk,
                                "en": en_clean[:120],
                                "pl": _strip_ass_and_html(pl_raw)[:120],
                            })

            # Update continuity trackers
            ended_flag = tr._is_full_sentence_end(pl_raw)
            plain_end = _strip_ass_and_html(pl_raw).rstrip(" \"'»”)]")
            ended_ell = plain_end.endswith(("...", "…"))
            last_ended_by_track[track] = ended_flag
            last_end_ms_by_track[track] = end_ms
            last_ended_ellipsis_by_track[track] = ended_ell
            if spk_low and spk_low not in tr._GENERIC_CONTINUITY_SPEAKERS:
                last_ended_by_speaker[spk_low] = ended_flag
                last_end_ms_by_speaker[spk_low] = end_ms
                last_ended_ellipsis_by_speaker[spk_low] = ended_ell
            prev_by_track[track] = it

    def to_dict(self) -> Dict[str, Any]:
        return {
            "status": "PASS" if (self.missed_long_pause_or_ellipsis_cap == 0 and self.fp_true_continuation_cap == 0) else "FINDINGS",
            "checked_lowercase_transitions": self.checked_lowercase_transitions,
            "positive_long_pause_cases": self.positive_long_pause_cases,
            "positive_ellipsis_cases": self.positive_ellipsis_cases,
            "missed_long_pause_or_ellipsis_cap": self.missed_long_pause_or_ellipsis_cap,
            "f2_speaker_change_trigger_count": self.f2_speaker_change_trigger_count,
            "f2_speaker_change_trigger_pct": _pct(self.f2_speaker_change_trigger_count, self.checked_lowercase_transitions),
            "checked_negative_continuations": self.checked_negative_continuations,
            "fp_true_continuation_cap": self.fp_true_continuation_cap,
            "missed_examples": self.missed_examples,
            "fp_examples": self.fp_examples,
            "caught_examples": self.caught_examples,
        }


# ---------------------------------------------------------------------------
# S13: NUMBER_OMISSION
# ---------------------------------------------------------------------------


class ProbeS13NumberOmission:
    """S13: Audits _find_dropped_dialogue_number across synthetic matrix, 38 prod episodes, and E:\\."""

    def __init__(self, max_examples: int = 30) -> None:
        self.max_examples = max_examples
        self.synth_tp_total = 0
        self.synth_tp_hit = 0
        self.synth_excl_total = 0
        self.synth_excl_fp = 0
        self.synth_pl_word_total = 0
        self.synth_pl_word_fp = 0
        self.synth_fp_details: List[Dict[str, Any]] = []

        self.total_pairs_checked = 0
        self.prod_hits = 0
        self.corpus_hits = 0
        self.buckets: Counter[str] = Counter()
        self.top_en_nums: Counter[str] = Counter()
        self.top_pl_words: Counter[str] = Counter()
        self.affected_series: Set[str] = set()
        self.examples: List[Dict[str, Any]] = []
        self._seen_examples: Set[Tuple[str, str]] = set()

    def run_synthetic_matrix(self) -> None:
        tp_cases = [
            ("700?", "Hę?"),
            ("He paid 250 gold coins.", "Zapłacił złotymi monetami."),
            ("Wait 30 minutes before entering.", "Poczekaj chwilę przed wejściem."),
            ("20,000 soldiers marched ahead.", "Żołnierze ruszyli naprzód."),
            ("It happened 15 years ago.", "To zdarzyło się dawno temu."),
            ("20,000 soldiers marched north.", "Żołnierze ruszyli na północ."),
        ]
        for en_s, pl_s in tp_cases:
            self.synth_tp_total += 1
            if e1_gate._find_dropped_dialogue_number(en_s, pl_s) is not None:
                self.synth_tp_hit += 1
            else:
                self.synth_fp_details.append({"kind": "synth_tp_missed", "num": "missed", "en": en_s, "pl": pl_s})

        excl_cases = [
            ("Meet me at 12:30 sharp.", "Spotkajmy się dokładnie w południe."),
            ("Today is the 15th of May.", "Dziś jest piętnasty maja."),
            ("I am 100% certain.", "Jestem całkowicie pewien."),
            ("That is 100 percent true.", "To absolutna prawda."),
            ("Only 1/100 survived.", "Przetrwał tylko ułamek."),
            ("The temperature is 36.6 degrees.", "Temperatura jest w normie."),
            ("Check EP12 right now.", "Sprawdź ten odcinek od razu."),
            ("Look at #15 on the board.", "Spójrz na numer na tablicy."),
        ]
        for en_s, pl_s in excl_cases:
            self.synth_excl_total += 1
            hit = e1_gate._find_dropped_dialogue_number(en_s, pl_s)
            if hit is not None:
                self.synth_excl_fp += 1
                self.synth_fp_details.append({"kind": "time_date_pct_frac", "num": hit, "en": en_s, "pl": pl_s})

        pl_word_cases = [
            ("There are 100 guards.", "Tam jest sto strażników."),
            ("We waited 20 minutes.", "Czekaliśmy dwadzieścia minut."),
            ("At least 1000 people came.", "Przyszły tysiące ludzi."),
            ("There were 12 knights.", "Było dwunastu rycerzy."),
            ("He bought 12 apples.", "Kupił tuzin jabłek."),
            ("Cost me 100 yen.", "Kosztowało mnie to stówę."),
            ("Around 15 students.", "Przyszło kilkanaścioro uczniów."),
            ("About 50 meters away.", "Jakieś pięćdziesiąt metrów stąd."),
        ]
        for en_s, pl_s in pl_word_cases:
            self.synth_pl_word_total += 1
            hit = e1_gate._find_dropped_dialogue_number(en_s, pl_s)
            if hit is not None:
                self.synth_pl_word_fp += 1
                self.synth_fp_details.append({"kind": "pl_numeral_word", "num": hit, "en": en_s, "pl": pl_s})

    def check_pair(self, en_pure: str, pl_pure: str, source_tag: str, series_tag: str, is_prod: bool = False) -> None:
        if not en_pure or not pl_pure:
            return
        self.total_pairs_checked += 1
        if not any(ch.isdigit() for ch in en_pure):
            return
        dropped = e1_gate._find_dropped_dialogue_number(en_pure, pl_pure)
        if dropped is None:
            return
        if is_prod:
            self.prod_hits += 1
        else:
            self.corpus_hits += 1
        self.affected_series.add(series_tag)
        self.top_en_nums[dropped] += 1

        if _NUM_TIME_DATE_PCT_FRAC_RE.search(en_pure):
            bucket = "time_date_pct_frac_leak"
        elif _PL_COLLOQUIAL_OR_COLLECTIVE_NUM_RE.search(pl_pure):
            bucket = "pl_numeral_or_quantifier_word_fp"
        elif len(pl_pure) < max(6, int(len(en_pure) * 0.25)):
            bucket = "boundary_shift_or_short_reply"
        else:
            bucket = "likely_real_omission"
        self.buckets[bucket] += 1

        for w in _WORD_RE.findall(pl_pure):
            wl = w.lower()
            if len(wl) >= 2 and wl not in _PL_NUMBER_GLUE_STOPWORDS:
                self.top_pl_words[wl] += 1

        ek = (series_tag, en_pure[:70])
        if len(self.examples) < self.max_examples and ek not in self._seen_examples:
            self._seen_examples.add(ek)
            self.examples.append({
                "source": source_tag,
                "is_prod": is_prod,
                "bucket": bucket,
                "number": dropped,
                "en": en_pure[:140],
                "pl": pl_pure[:140],
            })

    def to_dict(self) -> Dict[str, Any]:
        recall_pct = _pct(self.synth_tp_hit, self.synth_tp_total)
        total_hits = self.prod_hits + self.corpus_hits
        return {
            "status": "PASS" if (recall_pct == 100.0 and self.synth_excl_fp == 0 and self.synth_pl_word_fp == 0) else "FINDINGS",
            "synthetic_tp_recall_pct": recall_pct,
            "synthetic_time_date_pct_fp": self.synth_excl_fp,
            "synthetic_pl_word_fp": self.synth_pl_word_fp,
            "synthetic_fp_details": self.synth_fp_details,
            "total_pairs_checked": self.total_pairs_checked,
            "prod_hits": self.prod_hits,
            "corpus_hits": self.corpus_hits,
            "total_hits": total_hits,
            "rate_per_100k": _rate_100k(total_hits, self.total_pairs_checked),
            "affected_series_count": len(self.affected_series),
            "bucket_breakdown": {k: int(v) for k, v in self.buckets.most_common()},
            "top_30_en_numbers": [{"number": k, "count": int(v)} for k, v in self.top_en_nums.most_common(30)],
            "top_30_pl_words": [{"word": k, "count": int(v)} for k, v in self.top_pl_words.most_common(30)],
            "examples": self.examples,
        }


# ---------------------------------------------------------------------------
# S14: TV_HONORIFIC_RELATIONS
# ---------------------------------------------------------------------------


class ProbeS14TvHonorificRelations:
    """S14: Audits TV_hint_cov, _has_formal_tv_drift_in_pl TP/FP, and relation gender consistency across 39 bibles."""

    def __init__(self, max_examples: int = 20) -> None:
        self.max_examples = max_examples
        self.prod_formal_surface_lines = 0
        self.prod_formal_with_a3_hint = 0
        self.prod_a3_formal_lines_total = 0
        self.prod_a3_drift_detected = 0
        self.per_episode_cov: List[Dict[str, Any]] = []

        self.synth_tp_checked = 0
        self.synth_tp_hit = 0
        self.synth_clean_checked = 0
        self.synth_clean_fp = 0
        self.corpus_clean_formal_checked = 0
        self.corpus_clean_formal_fp = 0
        self.corpus_fp_examples: List[Dict[str, Any]] = []
        self.prod_drift_examples: List[Dict[str, Any]] = []

        self.bibles_total_relations = 0
        self.bibles_inferred_relations = 0
        self.bibles_disk_conflicts = 0
        self.bibles_ram_remaining_conflicts = 0
        self.bibles_ram_conflict_examples: List[Dict[str, Any]] = []

    def run_synthetic_and_bibles(self, bibles: List[_LoadedBibleInfo]) -> None:
        tv_ctx = "[Zwrot T-V: pan/pani]"
        for bad_pl in (
            "Wiesz przecież, że to niemożliwe.",
            "Zrobiłeś to bez mojej zgody!",
            "Chcesz mi coś powiedzieć?",
            "Powinnaś teraz wrócić do domu.",
            "Twoja decyzja zaskoczyła wszystkich.",
        ):
            self.synth_tp_checked += 1
            if tr._has_formal_tv_drift_in_pl(bad_pl, tv_ctx):
                self.synth_tp_hit += 1

        for good_pl in (
            "Proszę pana, to bardzo pilna sprawa.",
            "Czy pan wie, kiedy wraca generał?",
            "Mistrzu, czy mógłby pan na to spojrzeć?",
            "Pani doktor, proszę zaczekać chwilę.",
            "Wasza Wysokość, raport jest gotowy.",
            "Czy pani ma jeszcze jakieś pytania?",
        ):
            self.synth_clean_checked += 1
            if tr._has_formal_tv_drift_in_pl(good_pl, tv_ctx):
                self.synth_clean_fp += 1

        # Relations audit across all 39 local bibles (disk vs RAM after F3)
        tag_m_re = re.compile(r"\[MĘŻCZYZNA\s*\(Adresat\)", re.IGNORECASE)
        tag_f_re = re.compile(r"\[KOBIETA\s*\(Adresat\)", re.IGNORECASE)
        for b in bibles:
            raw_rels = b.raw_data.get("relations")
            if not isinstance(raw_rels, dict):
                continue
            ram_rels = (b.ram_bible.data.get("relations") if (b.ram_bible and isinstance(b.ram_bible.data, dict)) else {}) or {}
            for rk, rv in raw_rels.items():
                rv_s = str(rv or "")
                self.bibles_total_relations += 1
                inferred = sm.infer_relation_addressee_gender_from_description(rv_s)
                if not inferred:
                    continue
                self.bibles_inferred_relations += 1
                disk_tag = "MALE" if tag_m_re.search(rv_s) else ("FEMALE" if tag_f_re.search(rv_s) else None)
                if disk_tag and disk_tag != inferred:
                    self.bibles_disk_conflicts += 1
                    ram_v = str(ram_rels.get(rk, rv_s) or "")
                    ram_tag = "MALE" if tag_m_re.search(ram_v) else ("FEMALE" if tag_f_re.search(ram_v) else None)
                    if ram_tag and ram_tag != inferred:
                        self.bibles_ram_remaining_conflicts += 1
                        if len(self.bibles_ram_conflict_examples) < self.max_examples:
                            self.bibles_ram_conflict_examples.append({
                                "bible": b.path.name,
                                "relation": rk,
                                "inferred": inferred,
                                "ram_tag": ram_tag,
                                "raw": rv_s[:140],
                            })

    def evaluate_production_episode(self, ep: _LoadedProductionEpisode) -> None:
        ep_formal_surf = 0
        ep_formal_with_hint = 0
        ep_a3_formal = 0
        ep_drifts = 0
        for le in ep.line_evolutions:
            if le.get("is_sign") or le.get("is_song") or le.get("is_internal_monologue"):
                continue
            pl_t = str(le.get("linter_pl") or le.get("phase2_pl") or le.get("phase1_pl") or "")
            pl_pure = _strip_ass_and_html(pl_t)
            notes_meta = le.get("notes_meta") if isinstance(le.get("notes_meta"), dict) else {}
            a3_hint = str(notes_meta.get("a3_tv_hint") or "").strip()
            has_formal_surf = bool(_FORMAL_PL_SURFACE_RE.search(pl_pure))
            if has_formal_surf:
                ep_formal_surf += 1
                if a3_hint:
                    ep_formal_with_hint += 1
            if a3_hint and "pan/pani" in a3_hint.lower() and "na ty" not in a3_hint.lower():
                ep_a3_formal += 1
                if tr._has_formal_tv_drift_in_pl(pl_t, f"[Zwrot T-V: {a3_hint}]"):
                    ep_drifts += 1
                    if len(self.prod_drift_examples) < self.max_examples:
                        self.prod_drift_examples.append({
                            "episode": f"{ep.series_slug}/{ep.ep_tag}",
                            "line_id": le.get("line_id"),
                            "a3_tv_hint": a3_hint,
                            "pl": pl_pure[:140],
                        })

        self.prod_formal_surface_lines += ep_formal_surf
        self.prod_formal_with_a3_hint += ep_formal_with_hint
        self.prod_a3_formal_lines_total += ep_a3_formal
        self.prod_a3_drift_detected += ep_drifts
        self.per_episode_cov.append({
            "episode": f"{ep.series_slug}/{ep.ep_tag}",
            "formal_surface_lines": ep_formal_surf,
            "formal_with_a3_hint": ep_formal_with_hint,
            "tv_hint_cov_pct": _pct(ep_formal_with_hint, ep_formal_surf),
            "a3_formal_lines": ep_a3_formal,
            "drifts_detected": ep_drifts,
        })

    def check_corpus_pl_line(self, pl_pure: str, series_folder: str, episode_id: str) -> None:
        if not pl_pure or not _FORMAL_PL_SURFACE_RE.search(pl_pure):
            return
        self.corpus_clean_formal_checked += 1
        if tr._has_formal_tv_drift_in_pl(pl_pure, "[Zwrot T-V: pan/pani]"):
            self.corpus_clean_formal_fp += 1
            if len(self.corpus_fp_examples) < self.max_examples:
                self.corpus_fp_examples.append({
                    "series": series_folder,
                    "episode_id": episode_id,
                    "pl": pl_pure[:160],
                })

    def to_dict(self) -> Dict[str, Any]:
        return {
            "status": "PASS" if (
                self.synth_tp_hit == self.synth_tp_checked
                and self.synth_clean_fp == 0
                and self.corpus_clean_formal_fp == 0
                and self.bibles_ram_remaining_conflicts == 0
            ) else "FINDINGS",
            "synthetic_tp_recall_pct": _pct(self.synth_tp_hit, self.synth_tp_checked),
            "synthetic_clean_formal_fp": self.synth_clean_fp,
            "prod_formal_surface_lines": self.prod_formal_surface_lines,
            "prod_formal_with_a3_hint": self.prod_formal_with_a3_hint,
            "prod_tv_hint_cov_pct": _pct(self.prod_formal_with_a3_hint, self.prod_formal_surface_lines),
            "prod_a3_formal_lines_total": self.prod_a3_formal_lines_total,
            "prod_a3_drift_detected": self.prod_a3_drift_detected,
            "corpus_clean_formal_checked": self.corpus_clean_formal_checked,
            "corpus_clean_formal_fp": self.corpus_clean_formal_fp,
            "corpus_clean_formal_fp_rate_pct": _pct(self.corpus_clean_formal_fp, self.corpus_clean_formal_checked),
            "bibles_total_relations": self.bibles_total_relations,
            "bibles_inferred_relations": self.bibles_inferred_relations,
            "bibles_disk_conflicts": self.bibles_disk_conflicts,
            "bibles_ram_remaining_conflicts": self.bibles_ram_remaining_conflicts,
            "bibles_ram_healed_count": max(0, self.bibles_disk_conflicts - self.bibles_ram_remaining_conflicts),
            "corpus_fp_examples": self.corpus_fp_examples,
            "prod_drift_examples": self.prod_drift_examples,
            "bibles_ram_conflict_examples": self.bibles_ram_conflict_examples,
            "per_episode_cov": self.per_episode_cov,
        }


# ---------------------------------------------------------------------------
# S15: 2P_BLIND_POLYLOGUE
# ---------------------------------------------------------------------------


class ProbeS15TwoPBlindPolylogue:
    """S15: Audits 2P_blind/coverage across 38 prod episodes + B2-9 _is_verified_plural_2p_line shield on E:\\."""

    def __init__(self, max_examples: int = 20) -> None:
        self.max_examples = max_examples
        self.prod_episodes_count = 0
        self.tot_1p_lines = 0
        self.tot_1p_cov = 0
        self.tot_2p_lines = 0
        self.tot_2p_cov = 0
        self.tot_2p_blind = 0
        self.flag_counts: Counter[str] = Counter()
        self.blind_cause_counts: Counter[str] = Counter()
        self.k15_mentions = 0
        self.per_episode_2p: List[Dict[str, Any]] = []

        # B2-9 shield effectiveness on E:\ plain-you EN-PL pairs
        self.checked_plain_you_pairs = 0
        self.before_sd_contradictions = 0
        self.after_translator_shield_contradictions = 0
        self.after_shield_series: Set[str] = set()
        self.after_shield_tokens: Counter[str] = Counter()
        self.after_shield_examples: List[Dict[str, Any]] = []
        self._after_seen: Set[Tuple[str, str]] = set()

    def evaluate_production_episode(self, ep: _LoadedProductionEpisode, e1_res: Dict[str, Any]) -> None:
        self.prod_episodes_count += 1
        cs = e1_res.get("coverage_summary") or {}
        c1p = cs.get("1P_gender_cov") or {}
        c2p_sg = cs.get("2P_gender_cov") or {}
        c2p_bl = cs.get("2P_blind_lines") or {}

        n_1p = int(c1p.get("total") or 0)
        c_1p = int(c1p.get("covered") or 0)
        n_2p_sg = int(c2p_sg.get("total") or 0)
        c_2p_sg = int(c2p_sg.get("covered") or 0)
        n_2p_en = int(c2p_bl.get("total") or 0)
        blind_2p = int(c2p_bl.get("blind") or 0)
        conf0_2p = int(c2p_bl.get("conf0") or 0)
        obs13c_2p = int(c2p_bl.get("obs13c_suppressed") or 0)

        self.tot_1p_lines += n_1p
        self.tot_1p_cov += c_1p
        self.tot_2p_lines += n_2p_en
        self.tot_2p_cov += c_2p_sg
        self.tot_2p_sg_lines = getattr(self, "tot_2p_sg_lines", 0) + n_2p_sg
        self.tot_2p_blind += blind_2p
        if conf0_2p:
            self.blind_cause_counts["e1_gate_conf0"] += conf0_2p
        if obs13c_2p:
            self.blind_cause_counts["e1_gate_obs13c_suppressed"] += obs13c_2p

        for flg in (e1_res.get("red_flags") or []) + (e1_res.get("amber_flags") or []) + (e1_res.get("info_flags") or []):
            code = str(flg.get("code") or "")
            if code in ("UNVERIFIED_2P_GENDER", "NUMBER_2P_MISMATCH", "NUMBER_2P_MISMATCH_POLYLOGUE", "PLURAL_VIRILITY_CONFLICT", "GENDER_2P_MISMATCH"):
                self.flag_counts[code] += 1

        # Classify causes of missing Adresat on 2P lines in line_evolution
        ep_has_actors = any(bool(str(le.get("raw_actor") or "").strip()) for le in ep.line_evolutions if not le.get("is_sign"))
        for le in ep.line_evolutions:
            if le.get("is_sign") or le.get("is_song"):
                continue
            fixes_s = " ".join(str(x) for x in (le.get("fixes_applied") or []))
            if "k15" in fixes_s.lower():
                self.k15_mentions += 1
            en_t = str(le.get("en_text") or "")
            if not _PLAIN_EN_YOU_RE.search(en_t):
                continue
            tel = str(le.get("telemetry_tag") or "")
            if "Adresat:" in tel:
                continue
            notes_meta = le.get("notes_meta") if isinstance(le.get("notes_meta"), dict) else {}
            if le.get("is_internal_monologue"):
                self.blind_cause_counts["internal_monologue"] += 1
            elif notes_meta.get("is_uncertain_2p_gender") or "Adresat_2os: UNCERTAIN" in tel:
                self.blind_cause_counts["uncertain_2p_mixed_scene"] += 1
            elif not ep_has_actors:
                self.blind_cause_counts["anonymous_actor_script"] += 1
            elif _EXPLICIT_EN_PLURAL_YOU_RE.search(en_t):
                self.blind_cause_counts["plural_group_addressee"] += 1
            else:
                self.blind_cause_counts["polylogue_or_obs13c_drop"] += 1

        self.per_episode_2p.append({
            "episode": f"{ep.series_slug}/{ep.ep_tag}",
            "en_1p_lines": n_1p,
            "cov_1p_pct": _pct(c_1p, n_1p),
            "en_2p_lines": n_2p_en,
            "cov_2p_pct": _pct(c_2p_sg, n_2p_sg),
            "blind_2p": blind_2p,
            "blind_2p_pct": _pct(blind_2p, n_2p_en),
        })

    def check_corpus_en_pl_pair(self, en_pure: str, pl_no_tags: str, series_folder: str, episode_id: str) -> None:
        if not en_pure or not pl_no_tags:
            return
        if not _PLAIN_EN_YOU_RE.search(en_pure) or _EXPLICIT_EN_PLURAL_YOU_RE.search(en_pure):
            return
        self.checked_plain_you_pairs += 1
        pl_clean = pl_no_tags.replace(r"\N", " ").replace(r"\n", " ").strip()
        if not _PL_SG_2P_MARKER_RE.search(pl_clean):
            return
        sd_plural = bool(scene_discourse.detect_plural_addressee(pl_clean))
        if not sd_plural:
            return
        self.before_sd_contradictions += 1
        shield_plural = bool(tr._is_verified_plural_2p_line(pl_clean, en_pure))
        if shield_plural:
            self.after_translator_shield_contradictions += 1
            self.after_shield_series.add(series_folder)
            for m in re.finditer(r"\b([a-ząćęłńóśźż]{3,}cie|wy|was|wam|wami|wasz\w*)\b", pl_clean, re.IGNORECASE):
                self.after_shield_tokens[m.group(1).lower()] += 1
            ek = (series_folder, pl_clean[:70])
            if len(self.after_shield_examples) < self.max_examples and ek not in self._after_seen:
                self._after_seen.add(ek)
                self.after_shield_examples.append({
                    "series": series_folder,
                    "episode_id": episode_id,
                    "en": en_pure[:140],
                    "pl": pl_clean[:140],
                })

    def to_dict(self) -> Dict[str, Any]:
        elim = max(0, self.before_sd_contradictions - self.after_translator_shield_contradictions)
        top_blind = sorted(self.per_episode_2p, key=lambda r: (-r["blind_2p"], -r["blind_2p_pct"]))[:10]
        return {
            "status": "PASS" if self.after_translator_shield_contradictions == 0 else "FINDINGS",
            "prod_episodes_evaluated": self.prod_episodes_count,
            "agg_1p_gender_cov_pct": _pct(self.tot_1p_cov, self.tot_1p_lines),
            "agg_2p_gender_cov_pct": _pct(self.tot_2p_cov, getattr(self, "tot_2p_sg_lines", self.tot_2p_lines)),
            "agg_2p_blind_lines": self.tot_2p_blind,
            "agg_2p_total_lines": self.tot_2p_lines,
            "agg_2p_blind_pct": _pct(self.tot_2p_blind, self.tot_2p_lines),
            "flag_counts": {k: int(v) for k, v in self.flag_counts.most_common()},
            "blind_cause_breakdown": {k: int(v) for k, v in self.blind_cause_counts.most_common()},
            "k15_mentions_in_logs": self.k15_mentions,
            "top_10_highest_2p_blind_episodes": top_blind,
            "b2_9_shield_eval": {
                "checked_plain_you_pairs": self.checked_plain_you_pairs,
                "before_sd_contradictions": self.before_sd_contradictions,
                "after_translator_shield_contradictions": self.after_translator_shield_contradictions,
                "eliminated_by_shield_count": elim,
                "eliminated_by_shield_pct": _pct(elim, self.before_sd_contradictions),
                "remaining_affected_series": len(self.after_shield_series),
                "top_20_remaining_tokens": [{"token": t, "count": int(c)} for t, c in self.after_shield_tokens.most_common(20)],
                "examples": self.after_shield_examples,
            },
        }


# ---------------------------------------------------------------------------
# S16: ALIAS_RELATIONS_BIBLE
# ---------------------------------------------------------------------------


def run_probe_s16_alias_relations_bible(
    bibles_dir: Path,
    bibles: List[_LoadedBibleInfo],
    prod_episodes: List[_LoadedProductionEpisode],
    corpus_actor_freq: Counter[str],
    min_actor_freq: int = 3,
    max_examples: int = 20,
) -> Dict[str, Any]:
    """S16: Audits substitute_canonical_honorific_alias, is_polish_adjective on all corpus names, and 39 bibles P0-P3."""
    # 1. substitute_canonical_honorific_alias across production episodes + synthetic bare-alias stress cases
    alias_checked = 0
    alias_mutations = 0
    bare_en_alias_overwritten = 0
    alias_idem_failures = 0
    alias_examples: List[Dict[str, Any]] = []

    # Synthetic bare-alias-in-EN & honorific-alias check
    synth_chars = {
        "Alder Valen": {"gender": "MALE", "priority": "P0", "confidence": 1.0, "aliases": ["Cień", "Al"], "description": "Główny bohater"},
        "Mira Solis": {"gender": "FEMALE", "priority": "P0", "confidence": 1.0, "aliases": ["Mimi"], "description": "Bohaterka"},
    }
    synth_decls = {
        "Alder Valen": sm.generate_polish_name_declension("Alder Valen", "MALE"),
        "Mira Solis": sm.generate_polish_name_declension("Mira Solis", "FEMALE"),
    }
    for en_s, pl_s, expect_unchanged in [
        ("Cień, look out!", "Cień, uważaj!", True),
        ("Mimi, come here!", "Mimi, chodź tutaj!", True),
        ("Al, wait for me.", "Al, poczekaj na mnie.", True),
    ]:
        alias_checked += 1
        out1 = sm.SeriesBible.substitute_canonical_honorific_alias(
            pl_s, en_s, declensions=synth_decls, characters=synth_chars, keep_honorifics=False
        )
        out2 = sm.SeriesBible.substitute_canonical_honorific_alias(
            out1, en_s, declensions=synth_decls, characters=synth_chars, keep_honorifics=False
        )
        if out1 != pl_s:
            alias_mutations += 1
            if expect_unchanged:
                bare_en_alias_overwritten += 1
                alias_examples.append({"source": "synthetic", "en": en_s, "before": pl_s, "after": out1})
        if out2 != out1:
            alias_idem_failures += 1

    # Production episodes against their matched RAM SeriesBible
    for ep in prod_episodes:
        if not ep.matched_bible or ep.matched_bible.ram_bible is None:
            continue
        rb = ep.matched_bible.ram_bible
        chars_m = rb.data.get("characters") or {}
        decls_m = rb.data.get("declensions") or {}
        if not decls_m:
            continue
        all_aliases: Set[str] = set()
        for c_rec in chars_m.values():
            if isinstance(c_rec, dict):
                for al in (c_rec.get("aliases") or []):
                    if isinstance(al, str) and len(al.strip()) >= 2:
                        all_aliases.add(al.strip())

        for le in ep.line_evolutions:
            if le.get("is_sign") or le.get("is_song"):
                continue
            en_t = str(le.get("en_text") or "").strip()
            pl_t = str(le.get("linter_pl") or le.get("phase2_pl") or le.get("phase1_pl") or "").strip()
            if not en_t or not pl_t:
                continue
            alias_checked += 1
            out1 = sm.SeriesBible.substitute_canonical_honorific_alias(
                pl_t, en_t, series_bible=rb, keep_honorifics=False
            )
            if out1 != pl_t:
                alias_mutations += 1
                out2 = sm.SeriesBible.substitute_canonical_honorific_alias(
                    out1, en_t, series_bible=rb, keep_honorifics=False
                )
                if out2 != out1:
                    alias_idem_failures += 1
                # Did it overwrite an alias present bare (without -chan/-kun) in EN?
                bare_hit = False
                for al in all_aliases:
                    if (
                        re.search(rf"\b{re.escape(al)}\b(?!\s*[-–]?\s*(?:chan|kun|tan|cchi|pyon|rin)\b)", en_t, re.IGNORECASE)
                        and re.search(rf"\b{re.escape(al)}\b", pl_t, re.IGNORECASE)
                        and not re.search(rf"\b{re.escape(al)}\b", out1, re.IGNORECASE)
                    ):
                        bare_hit = True
                        break
                if bare_hit:
                    bare_en_alias_overwritten += 1
                if len(alias_examples) < max_examples:
                    alias_examples.append({
                        "episode": f"{ep.series_slug}/{ep.ep_tag}",
                        "line_id": le.get("line_id"),
                        "bare_en_alias_overwritten": bare_hit,
                        "en": en_t[:140],
                        "before": pl_t[:140],
                        "after": out1[:140],
                    })

    # 2. is_polish_adjective over all unique filtered corpus actor names (freq >= min_actor_freq)
    eligible_names = [(n, int(f)) for n, f in corpus_actor_freq.items() if f >= min_actor_freq]
    eligible_names.sort(key=lambda kv: (-kv[1], kv[0]))
    adj_hits: List[Dict[str, Any]] = []
    for name, freq in eligible_names:
        toks = [t for t in re.split(r"[\s\-]+", name) if len(t) >= 3]
        matched_toks = [t for t in toks if sm.is_polish_adjective(t)]
        if matched_toks:
            decl_f = sm.generate_polish_name_declension(name, "FEMALE")
            decl_m = sm.generate_polish_name_declension(name, "MALE")
            adj_hits.append({
                "name": name,
                "freq": freq,
                "matched_tokens": matched_toks,
                "decl_female_D": decl_f.get("D", ""),
                "decl_male_D": decl_m.get("D", ""),
            })

    # 3. Aggregate P0/P1/P2/P3 across all local bibles via audit_series_bibles.audit_single_bible (in-memory, 0 writes)
    bible_audit_summary: Dict[str, Any] = {}
    if bibles_dir.exists() and bibles_dir.is_dir():
        bible_files = sorted(bibles_dir.glob("*_bible.json"))
        prio_tot: Counter[str] = Counter()
        healed_tot = 0
        total_f = 0
        bibles_with = 0
        for bp in bible_files:
            res_b = bible_auditor.audit_single_bible(bp)
            c_b = res_b.get("counts") or {}
            if int(c_b.get("total") or 0) > 0:
                bibles_with += 1
            for pr_k in ("P0", "P1", "P2", "P3"):
                prio_tot[pr_k] += int(c_b.get(pr_k) or 0)
            healed_tot += int(c_b.get("auto_healed_in_ram") or 0)
            total_f += int(c_b.get("total") or 0)
        bible_audit_summary = {
            "bibles_scanned": len(bible_files),
            "bibles_with_findings": bibles_with,
            "bibles_clean": len(bible_files) - bibles_with,
            "total_findings": total_f,
            "P0": prio_tot.get("P0", 0),
            "P1": prio_tot.get("P1", 0),
            "P2": prio_tot.get("P2", 0),
            "P3": prio_tot.get("P3", 0),
            "auto_healed_in_ram": healed_tot,
            "not_healed_in_ram": total_f - healed_tot,
        }

    return {
        "status": "PASS" if (bare_en_alias_overwritten == 0 and alias_idem_failures == 0 and len(adj_hits) == 0) else "FINDINGS",
        "alias_lines_checked": alias_checked,
        "alias_mutations": alias_mutations,
        "bare_en_alias_overwritten": bare_en_alias_overwritten,
        "alias_idempotence_failures": alias_idem_failures,
        "alias_examples": alias_examples,
        "corpus_unique_actor_names_checked": len(eligible_names),
        "is_polish_adjective_actor_hits": len(adj_hits),
        "top_30_adjective_actor_hits": adj_hits[:30],
        "local_bibles_audit_summary": bible_audit_summary,
    }


# ---------------------------------------------------------------------------
# S17: SIGN_FORMATTER_VECTORS
# ---------------------------------------------------------------------------


class ProbeS17SignFormatterVectors:
    """S17: Audits vector drawing detection, sign formatter/EQG idempotence, tag integrity, and paren stripping."""

    def __init__(self, max_unique_signs: int = 150000, max_examples: int = 20) -> None:
        self.max_unique_signs = max_unique_signs
        self.max_examples = max_examples

        self.synth_vector_results: List[Dict[str, Any]] = []
        self.synth_vector_missed = 0
        self.synth_paren_failures = 0
        self.synth_paren_details: List[Dict[str, Any]] = []

        self.corpus_vectors_detected = 0
        self.corpus_vectors_escaped_spaced_p = 0
        self.corpus_vectors_escaped_raw_coords = 0
        self.vector_escape_examples: List[Dict[str, Any]] = []

        self.total_sign_occurrences = 0
        self.unique_signs: Dict[str, Tuple[int, str, str, str]] = {}  # raw_pl -> (occ, series, ep, en_hint)

        self.sign_idem_failures = 0
        self.sign_tag_corruptions = 0
        self.sign_vertical_columns = 0
        self.empty_brace_prefix_hits = 0
        self.paren_strip_issues = 0

        self.idem_examples: List[Dict[str, Any]] = []
        self.tag_corr_examples: List[Dict[str, Any]] = []
        self.vertical_examples: List[Dict[str, Any]] = []
        self.empty_brace_examples: List[Dict[str, Any]] = []
        self.paren_examples: List[Dict[str, Any]] = []

    def run_synthetic_checks(self) -> None:
        vec_cases = [
            (r"{\p1}m 0 0 l 100 0 100 100 0 100{\p0}", True, "standard_p1"),
            (r"{\an7\pos(10,10)\p2}m 0 0 l 50 50{\p0}", True, "scale_p2"),
            (r"{\p4\bord0}m 0 0 b 10 10 20 20 30 30{\p0}", True, "scale_p4"),
            (r"{\p9}m 0 0 l 20 20{\p0}", True, "scale_p9"),
            (r"{\ p1}m 0 0 l 100 0 100 100{\p0}", True, "spaced_backslash_p1"),
            (r"{\an7\ p4}m 0 0 l 50 50{\p0}", True, "spaced_backslash_p4"),
            (r"{\pos(960,540)}Normal sign", False, "pos_not_vector"),
            (r"{\p0}Reset only", False, "p0_not_vector"),
        ]
        for txt, expected, label in vec_cases:
            got = is_ass_vector_drawing(txt)
            self.synth_vector_results.append({"case": label, "expected": expected, "got": got, "text": txt})
            if got != expected:
                self.synth_vector_missed += 1

        # Paren stripping checks (spurious vs legal vs empty brace prefix)
        paren_cases = [
            (r"{\pos(200,150)}(Znak)", "Sign", r"{\pos(200,150)}", r"{\pos(200,150)}Znak", "strip_spurious_pos"),
            (r"{\pos(200,150)}(3 lata temu)", "(3 years ago)", r"{\pos(200,150)}", r"{\pos(200,150)}(3 lata temu)", "keep_legal_en_parens"),
            (r"{}{\pos(200,150)}(Znak)", "Sign", r"{}{\pos(200,150)}", r"{}{\pos(200,150)}Znak", "empty_brace_prefix_pos"),
        ]
        for pl_s, en_s, pref, expected_out, label in paren_cases:
            got_out = tr._strip_spurious_positioned_sign_parens(pl_s, orig_en=en_s, ts_prefix=pref)
            if got_out != expected_out:
                self.synth_paren_failures += 1
                self.synth_paren_details.append({"case": label, "expected": expected_out, "got": got_out})

    def inspect_event_vector(self, raw_text: str, series_tag: str, ep_tag: str) -> bool:
        """Checks event for vector drawing or vector-escape patterns. Returns True if vector."""
        if not raw_text:
            return False
        if is_ass_vector_drawing(raw_text):
            self.corpus_vectors_detected += 1
            return True
        if _VECTOR_SPACED_P_RE.search(raw_text):
            self.corpus_vectors_escaped_spaced_p += 1
            if len(self.vector_escape_examples) < self.max_examples:
                self.vector_escape_examples.append({
                    "kind": "spaced_p_tag", "series": series_tag, "episode": ep_tag, "text": raw_text[:140],
                })
            return True
        clean = _ASS_TAG_RE.sub("", raw_text).strip()
        if _VECTOR_RAW_COORDS_RE.match(clean):
            self.corpus_vectors_escaped_raw_coords += 1
            if len(self.vector_escape_examples) < self.max_examples:
                self.vector_escape_examples.append({
                    "kind": "raw_coords_no_p_tag", "series": series_tag, "episode": ep_tag, "text": raw_text[:140],
                })
            return True
        return False

    def add_sign(self, raw_pl: str, series_tag: str, ep_tag: str, en_hint: str = "") -> None:
        if not raw_pl or is_ass_vector_drawing(raw_pl):
            return
        self.total_sign_occurrences += 1
        existing = self.unique_signs.get(raw_pl)
        if existing is not None:
            self.unique_signs[raw_pl] = (existing[0] + 1, existing[1], existing[2], existing[3] or en_hint)
        elif len(self.unique_signs) < self.max_unique_signs:
            self.unique_signs[raw_pl] = (1, series_tag, ep_tag, en_hint)

    def finalize_sign_stress(self) -> None:
        for raw_pl, (occ, series_tag, ep_tag, en_hint) in self.unique_signs.items():
            if _EMPTY_BRACE_PREFIX_RE.search(raw_pl):
                self.empty_brace_prefix_hits += 1
                if len(self.empty_brace_examples) < self.max_examples:
                    self.empty_brace_examples.append({"series": series_tag, "episode": ep_tag, "occ": occ, "text": raw_pl[:140]})

            # 1. EQG normalize_ass_tags_and_sign_layout + avt_formatter.split_subtitle_syntactically stress
            out1 = avt_linter.EpisodeQualityGate.normalize_ass_tags_and_sign_layout(raw_pl, is_sign=True) or ""
            out2 = avt_linter.EpisodeQualityGate.normalize_ass_tags_and_sign_layout(out1, is_sign=True) or ""
            sp1 = split_subtitle_syntactically(raw_pl, max_line_len=34, is_ass=True, is_sign=True) or ""
            sp2 = split_subtitle_syntactically(sp1, max_line_len=34, is_ass=True, is_sign=True) or ""

            if out2 != out1 or sp2 != sp1:
                self.sign_idem_failures += 1
                if len(self.idem_examples) < self.max_examples:
                    self.idem_examples.append({
                        "series": series_tag, "episode": ep_tag, "occ": occ,
                        "stage": "eqg_layout" if out2 != out1 else "split_sign",
                        "step1": (out1 if out2 != out1 else sp1)[:140],
                        "step2": (out2 if out2 != out1 else sp2)[:140],
                    })

            before_spatial = _extract_sign_spatial_tags(raw_pl)
            after_spatial = _extract_sign_spatial_tags(out1)
            after_sp_spatial = _extract_sign_spatial_tags(sp1)
            if (
                (not _is_balanced_braces(out1))
                or (not _is_balanced_braces(sp1))
                or (before_spatial and not before_spatial.issubset(after_spatial))
                or (before_spatial and not before_spatial.issubset(after_sp_spatial))
            ):
                self.sign_tag_corruptions += 1
                if len(self.tag_corr_examples) < self.max_examples:
                    self.tag_corr_examples.append({
                        "series": series_tag, "episode": ep_tag, "occ": occ,
                        "before": raw_pl[:140], "after_eqg": out1[:140], "after_split": sp1[:140],
                    })

            for cand_txt in (out1, sp1):
                segs = [s.strip() for s in re.split(r"\\N", _ASS_TAG_RE.sub("", cand_txt)) if s.strip()]
                if len(segs) >= 4:
                    avg_len = sum(len(s) for s in segs) / len(segs)
                    orig_segs = [s.strip() for s in re.split(r"\\N", _ASS_TAG_RE.sub("", raw_pl)) if s.strip()]
                    if avg_len <= 12.0 and len(segs) > len(orig_segs):
                        self.sign_vertical_columns += 1
                        if len(self.vertical_examples) < self.max_examples:
                            self.vertical_examples.append({
                                "series": series_tag, "episode": ep_tag, "occ": occ,
                                "lines": len(segs), "avg_len": round(avg_len, 1),
                                "before": raw_pl[:140], "after": cand_txt[:140],
                            })
                        break

            # 2. Paren stripping safety when EN hint is known and sign is positioned
            if en_hint and re.search(r"\\(?:pos|move)\(", raw_pl):
                m_p = re.match(r"^((?:\{[^}]*\})+)", raw_pl)
                ts_pref = m_p.group(1) if m_p else ""
                en_plain = _strip_ass_and_html(en_hint)
                en_has_outer = tr._has_full_outer_balanced_parens(en_plain)
                stripped = tr._strip_spurious_positioned_sign_parens(raw_pl, orig_en=en_hint, ts_prefix=ts_pref)
                if en_has_outer and stripped != raw_pl:
                    self.paren_strip_issues += 1
                    if len(self.paren_examples) < self.max_examples:
                        self.paren_examples.append({
                            "kind": "legal_en_parens_stripped", "series": series_tag,
                            "en": en_plain[:100], "before": raw_pl[:120], "after": stripped[:120],
                        })

    def to_dict(self) -> Dict[str, Any]:
        has_findings = any([
            self.synth_vector_missed > 0,
            self.synth_paren_failures > 0,
            self.corpus_vectors_escaped_spaced_p > 0,
            self.corpus_vectors_escaped_raw_coords > 0,
            self.sign_idem_failures > 0,
            self.sign_tag_corruptions > 0,
            self.sign_vertical_columns > 0,
            self.paren_strip_issues > 0,
        ])
        return {
            "status": "FINDINGS" if has_findings else "PASS",
            "synth_vector_missed": self.synth_vector_missed,
            "synth_vector_results": self.synth_vector_results,
            "synth_paren_failures": self.synth_paren_failures,
            "synth_paren_details": self.synth_paren_details,
            "corpus_vectors_detected": self.corpus_vectors_detected,
            "corpus_vectors_escaped_spaced_p": self.corpus_vectors_escaped_spaced_p,
            "corpus_vectors_escaped_raw_coords": self.corpus_vectors_escaped_raw_coords,
            "vector_escape_examples": self.vector_escape_examples,
            "total_sign_occurrences": self.total_sign_occurrences,
            "unique_signs_evaluated": len(self.unique_signs),
            "sign_idempotence_failures": self.sign_idem_failures,
            "sign_tag_corruptions": self.sign_tag_corruptions,
            "sign_vertical_columns": self.sign_vertical_columns,
            "empty_brace_prefix_hits": self.empty_brace_prefix_hits,
            "paren_strip_issues": self.paren_strip_issues,
            "idem_examples": self.idem_examples,
            "tag_corr_examples": self.tag_corr_examples,
            "vertical_examples": self.vertical_examples,
            "empty_brace_examples": self.empty_brace_examples,
            "paren_examples": self.paren_examples,
        }


# ---------------------------------------------------------------------------
# S18: TELEMETRY_REPLAY (Full 38-episode replay)
# ---------------------------------------------------------------------------


def run_probe_s18_telemetry_replay(
    prod_episodes: List[_LoadedProductionEpisode],
    e1_results_by_ep: Dict[str, Dict[str, Any]],
) -> Dict[str, Any]:
    """S18: Full deterministic replay across all production episodes on current HEAD."""
    tr_stub = tr.MultimodalTranslator.__new__(tr.MultimodalTranslator)
    rows: List[Dict[str, Any]] = []
    tot_red = 0
    tot_amber = 0
    tot_gloss_changed = 0
    tot_gloss_deg = 0
    tot_f2_sel = 0
    tot_f2_lines = 0
    tot_hist_g_issues = 0
    tot_now_g_escalated = 0
    tot_style_sign_to_dlg = 0
    tot_style_dlg_to_sign = 0
    tot_cap_caught = 0
    tot_cap_fp = 0

    for ep in prod_episodes:
        ep_key = f"{ep.series_slug}/{ep.ep_tag}"
        e1_res = e1_results_by_ep.get(ep_key)
        if e1_res is None:
            e1_res = e1_gate.evaluate_episode_e1(ep.events_path, ep.pl_path, ep.en_path)
            e1_results_by_ep[ep_key] = e1_res

        red_c = len(e1_res.get("red_flags") or [])
        amb_c = len(e1_res.get("amber_flags") or [])
        inf_c = len(e1_res.get("info_flags") or [])
        cs = e1_res.get("coverage_summary") or {}
        metrics = e1_res.get("metrics") or {}
        tot_red += red_c
        tot_amber += amb_c

        # 1. Glossary replay on phase1_pl
        gloss_entries = [
            {"term_en": k, "translation_pl": v}
            for k, v in ep.locked_glossary.items()
            if k and v
        ]
        ep_gloss_changed = 0
        ep_gloss_deg = 0
        if gloss_entries:
            for le in ep.line_evolutions:
                if le.get("is_sign") or le.get("is_song"):
                    continue
                en_t = str(le.get("en_text") or "").strip()
                p1 = str(le.get("phase1_pl") or "").strip()
                if not en_t or not p1:
                    continue
                out_g = tr.enforce_locked_glossary_terms(en_t, p1, gloss_entries, phase1_pl=p1)
                if out_g != p1:
                    ep_gloss_changed += 1
                    if any(_is_inflected_glossary_degradation(p1, out_g, ge["translation_pl"]) for ge in gloss_entries):
                        ep_gloss_deg += 1
        tot_gloss_changed += ep_gloss_changed
        tot_gloss_deg += ep_gloss_deg

        # 2. F2 selector replay across all batches
        by_batch: Dict[Any, List[Dict[str, Any]]] = defaultdict(list)
        for le in ep.line_evolutions:
            by_batch[le.get("batch_id", 0)].append(le)
        n_batches = max(1, len(by_batch))
        ep_f2_sel = 0
        ep_f2_tot = 0
        ep_hist_g = 0
        ep_now_g = 0
        for _bid, b_lines in sorted(by_batch.items(), key=lambda kv: str(kv[0])):
            b_items = [_build_f2_item_from_line_evo(le, use_phase1=True) for le in b_lines]
            sel = tr_stub._select_hydrogen_phase2_candidates(b_items, total_batches=n_batches, episode_line_cap=115)
            ep_f2_tot += len(b_items)
            ep_f2_sel += len(sel)
            for it in b_items:
                rs = it.get("f2_score_reasons") or []
                if any(str(r).startswith(("verified_1p_gender_mismatch:", "verified_2p_gender_mismatch:")) for r in rs):
                    ep_hist_g += 1
                    if it.get("f2_selected"):
                        ep_now_g += 1
        tot_f2_sel += ep_f2_sel
        tot_f2_lines += ep_f2_tot
        tot_hist_g_issues += ep_hist_g
        tot_now_g_escalated += ep_now_g

        # 3. StyleMatrix replay on .en.ass vs historical is_sign in line_evolution
        ep_sign_to_dlg = 0
        ep_dlg_to_sign = 0
        if ep.subs_en is not None:
            rep_en = analyze_subtitles(ep.subs_en)
            le_by_id = {int(le["line_id"]): le for le in ep.line_evolutions if le.get("line_id") is not None}
            for idx_e, ev_e in enumerate(ep.subs_en.events):
                le_rec = le_by_id.get(idx_e)
                if le_rec is None:
                    continue
                hist_sign = bool(le_rec.get("is_sign"))
                now_sign = bool(rep_en.is_screen_sign(idx_e))
                if hist_sign and not now_sign:
                    ep_sign_to_dlg += 1
                elif (not hist_sign) and now_sign:
                    ep_dlg_to_sign += 1
        tot_style_sign_to_dlg += ep_sign_to_dlg
        tot_style_dlg_to_sign += ep_dlg_to_sign

        # 4. Capitalization replay on .ass
        ep_cap_probe = ProbeS12CapitalizationPauseEllipsis(max_examples=5)
        if ep.subs_pl is not None and ep.subs_en is not None:
            rep_pl_ep = analyze_subtitles(ep.subs_pl)
            rep_en_ep = analyze_subtitles(ep.subs_en)
            pl_dlgs = [ev for i, ev in enumerate(ep.subs_pl.events) if not ev.is_comment and rep_pl_ep.is_dialogue(i)]
            en_dlgs = [ev for i, ev in enumerate(ep.subs_en.events) if not ev.is_comment and rep_en_ep.is_dialogue(i)]
            seq_items: List[Dict[str, Any]] = []
            for pev, eev in _align_en_pl_dialogues(pl_dlgs, en_dlgs, tol_ms=500):
                seq_items.append({
                    "start_ms": pev.start,
                    "end_ms": pev.end,
                    "style": pev.style or "Default",
                    "speaker": (pev.name or eev.name or "").strip(),
                    "en": eev.text or "",
                    "pl": pev.text or "",
                    "is_internal_monologue": "italic" in (pev.style or "").lower(),
                })
            ep_cap_probe.evaluate_sequence(seq_items, ep_key)
        ep_cap_caught = ep_cap_probe.checked_lowercase_transitions - ep_cap_probe.missed_long_pause_or_ellipsis_cap
        ep_cap_fp = ep_cap_probe.fp_true_continuation_cap
        tot_cap_caught += ep_cap_caught
        tot_cap_fp += ep_cap_fp

        c1p_r = cs.get("1P_gender_cov") or {}
        c2p_r = cs.get("2P_gender_cov") or {}
        rows.append({
            "episode": ep_key,
            "e1_status": str(e1_res.get("status") or ""),
            "red": red_c,
            "amber": amb_c,
            "info": inf_c,
            "max_cps": round(float(metrics.get("max_cps") or 0.0), 2),
            "max_cpl": int(metrics.get("max_cpl") or 0),
            "cov_1p_pct": _pct(int(c1p_r.get("covered") or 0), int(c1p_r.get("total") or 0)),
            "cov_2p_pct": _pct(int(c2p_r.get("covered") or 0), int(c2p_r.get("total") or 0)),
            "gloss_changed": ep_gloss_changed,
            "gloss_degradations": ep_gloss_deg,
            "f2_selected_pct": _pct(ep_f2_sel, ep_f2_tot),
            "gender_mismatches_escalated": f"{ep_now_g}/{ep_hist_g}",
            "style_sign_to_dlg": ep_sign_to_dlg,
            "style_dlg_to_sign": ep_dlg_to_sign,
            "cap_caught": ep_cap_caught,
            "cap_fp": ep_cap_fp,
        })

    return {
        "status": "PASS" if (tot_gloss_deg == 0 and tot_cap_fp == 0 and tot_now_g_escalated == tot_hist_g_issues) else "FINDINGS",
        "episodes_replayed": len(rows),
        "totals": {
            "red_flags": tot_red,
            "amber_flags": tot_amber,
            "glossary_changed": tot_gloss_changed,
            "glossary_degradations": tot_gloss_deg,
            "avg_f2_selected_pct": _pct(tot_f2_sel, tot_f2_lines),
            "verified_gender_mismatches_escalated": tot_now_g_escalated,
            "verified_gender_mismatches_total": tot_hist_g_issues,
            "style_flips_sign_to_dlg": tot_style_sign_to_dlg,
            "style_flips_dlg_to_sign": tot_style_dlg_to_sign,
            "cap_caught": tot_cap_caught,
            "cap_fp": tot_cap_fp,
        },
        "episodes": rows,
    }


# ---------------------------------------------------------------------------
# Probe S19: DISCOURSE_TELEMETRY_AUDIT (Standard 15.0 / Phase U)
# ---------------------------------------------------------------------------

_S19_JP_HON_VOC_RE = re.compile(
    r"(?:^|(?:,|–|—|\.\.\.|…|[!?])\s+)([A-Z][a-zA-Z]{2,})(?:-(san|kun|chan|sama|senpai|sensei|dono))\b(?=\s*(?:[,!?.…—–]|$))",
    re.UNICODE,
)
_S19_POLISH_GENDERED_VERB_RE = re.compile(
    r"\b([a-ząćęłńóśźż]{2,}(?:łem|łam|łeś|łaś|łbym|łabym|łbyś|łabyś))\b",
    re.IGNORECASE,
)
_S19_POLISH_PATTERN_HAS_GENDER_RE = re.compile(
    r"(?:łem|łam|łeś|łaś|łbym|łabym|łbyś|łabyś)",
    re.IGNORECASE,
)
_S19_NON_PAST_LAM_VERBS: frozenset[str] = frozenset({
    "wołam", "wywołam", "zwołam", "odwołam", "przywołam", "powołam", "zawołam",
    "działam", "zadziałam", "podziałam", "zdziałam", "oddziałam", "współdziałam",
    "kłam", "skłam", "okłam", "podołam", "włam", "złam", "odłam", "przełam", "ułam",
    "spalam", "ustalam", "uchwalam", "oddalam", "zapalam", "rozpalam", "podpalam",
    "wypalam", "przepalam", "ocalam", "pozwalalam", "pozwalam", "wyzwalam", "rozwalam",
    "zwalam", "nawalam", "powalam", "uwalam", "zawalam", "przewalam", "obwalam",
})
_S19_INSTRUMENTAL_LEM_NOUNS: frozenset[str] = frozenset({
    "generałem", "admirałem", "kaprałem", "kardynałem", "wasalem", "materiałem",
    "potencjałem", "ideałem", "rytuałem", "trybunałem", "kryształem", "kanałem",
    "finałem", "sygnałem", "oryginałem", "kapitałem", "kawałem", "podziałem",
    "udziałem", "oddziałem", "rozdziałem", "przedziałem", "wydziałem", "szałem",
    "strzałem", "wystrzałem", "dziełem", "ciałem", "kołem", "stołem", "czołem",
    "szkłem", "tłem", "złem", "piekłem", "światłem", "źródłem", "skrzydłem",
    "hasłem", "masłem", "mydłem", "siodłem", "godłem",
})
_S19_POUFNY_REGIME_RE = re.compile(
    r"\[reżim:\s*([^\]]*(?:POUFNY|KOLEŻEŃSKI|NIEFORMALNY|RODZINNY|BLISKI)[^\]]*)\]",
    re.IGNORECASE,
)


class ProbeS19DiscourseTelemetryAudit:
    """
    S19 (Standard 15.0 / U-8): Strictly offline, read-only, Z1-pure upstream/downstream
    discourse & telemetry root-cause auditor across all production episodes, all local bibles,
    named-actor E:\\ episodes, and AVTLinter / SeriesBible / metadata invariants.
    """

    def __init__(self, max_examples: int = 20) -> None:
        self.max_examples = max_examples
        self.prod_episodes_audited = 0
        self.prod_events_audited = 0
        self.corpus_named_episodes_audited = 0
        self.corpus_named_events_audited = 0
        self.bibles_audited = 0
        self.linter_rules_audited = 0

        self.self_target_bugs = 0
        self.honorific_vocative_misses = 0
        self.third_person_false_vocatives = 0
        self.unsplit_vocative_pivots = 0
        self.poufny_tv_contradictions = 0
        self.linter_gender_injectors = 0
        self.bible_p0_heuristic_fabrications = 0

        self.verified_real_pivots_count = 0
        self.verified_real_pivots: List[Dict[str, Any]] = []
        self.self_target_examples: List[Dict[str, Any]] = []
        self.honorific_miss_examples: List[Dict[str, Any]] = []
        self.third_person_fp_examples: List[Dict[str, Any]] = []
        self.unsplit_pivot_examples: List[Dict[str, Any]] = []
        self.poufny_tv_examples: List[Dict[str, Any]] = []
        self.linter_injector_examples: List[Dict[str, Any]] = []
        self.bible_p0_examples: List[Dict[str, Any]] = []

    @staticmethod
    def _build_synthetic_bible() -> sm.SeriesBible:
        b = sm.SeriesBible.__new__(sm.SeriesBible)
        b.series_title = "SynthAuditSeries"
        b.bible_path = Path("SynthAuditSeries_inmem_bible.json")
        b._lock = __import__("threading").RLock()
        b.save = lambda *a, **kw: None  # strictly in-memory, 0 B disk I/O
        b.data = {
            "anime_title": "SynthAuditSeries",
            "characters": {
                "HeroAlpha": {
                    "name": "HeroAlpha", "gender": "MALE", "grammatical_gender": "MASCULINE",
                    "priority": "P0", "confidence": 1.0, "has_verified_gender": True,
                    "aliases": ["HeroAlpha", "AliasAlpha"], "description": "Główny bohater",
                    "entity_category": "ANTHROPONYM",
                },
                "HeroineBeta": {
                    "name": "HeroineBeta", "gender": "FEMALE", "grammatical_gender": "FEMININE",
                    "priority": "P0", "confidence": 1.0, "has_verified_gender": True,
                    "aliases": ["HeroineBeta", "Beta"], "description": "Bohaterka",
                    "entity_category": "ANTHROPONYM",
                },
                "LeaderGamma": {
                    "name": "LeaderGamma", "gender": "MALE", "grammatical_gender": "MASCULINE",
                    "priority": "P0", "confidence": 1.0, "has_verified_gender": True,
                    "aliases": ["LeaderGamma"], "description": "Dowódca",
                    "entity_category": "ANTHROPONYM",
                },
                "PartnerDelta": {
                    "name": "PartnerDelta", "gender": "FEMALE", "grammatical_gender": "FEMININE",
                    "priority": "P0", "confidence": 1.0, "has_verified_gender": True,
                    "aliases": ["PartnerDelta", "Delta"], "description": "Towarzyszka",
                    "entity_category": "ANTHROPONYM",
                },
                "GuardEcho": {
                    "name": "GuardEcho", "gender": "MALE", "grammatical_gender": "MASCULINE",
                    "priority": "P0", "confidence": 1.0, "has_verified_gender": True,
                    "aliases": ["GuardEcho"], "description": "Strażnik",
                    "entity_category": "ANTHROPONYM",
                },
                "ElderZeta": {
                    "name": "ElderZeta", "gender": "MALE", "grammatical_gender": "MASCULINE",
                    "priority": "P0", "confidence": 1.0, "has_verified_gender": True,
                    "aliases": ["ElderZeta"], "description": "Mentor",
                    "entity_category": "ANTHROPONYM",
                },
                "LordKappa": {
                    "name": "LordKappa", "gender": "MALE", "grammatical_gender": "MASCULINE",
                    "priority": "P0", "confidence": 1.0, "has_verified_gender": True,
                    "aliases": ["LordKappa"], "description": "Arystokrata",
                    "entity_category": "ANTHROPONYM",
                },
                "HeroAlpha & HeroineBeta": {
                    "name": "HeroAlpha & HeroineBeta", "gender": "UNKNOWN",
                    "priority": "P2", "confidence": 0.5, "has_verified_gender": False,
                    "aliases": ["HeroAlpha & HeroineBeta"], "description": "Rola zbiorowa",
                    "entity_category": "ANTHROPONYM",
                },
            },
            "relations": {},
            "declensions": {},
            "hypocorisms": {},
        }
        b._actor_aliases_index = {
            "heroalpha": "HeroAlpha",
            "aliasalpha": "HeroAlpha",
            "heroinebeta": "HeroineBeta",
            "beta": "HeroineBeta",
            "leadergamma": "LeaderGamma",
            "partnerdelta": "PartnerDelta",
            "delta": "PartnerDelta",
            "guardecho": "GuardEcho",
            "elderzeta": "ElderZeta",
            "lordkappa": "LordKappa",
        }
        return b

    def run_synthetic_and_static_checks(self, local_bibles: List[_LoadedBibleInfo]) -> None:
        synth_bible = self._build_synthetic_bible()

        # 1. Synthetic self-target guard (alias closure + dual entry + self-intro)
        self_cases = [
            ("AliasAlpha", "HeroAlpha, let's check this."),
            ("HeroAlpha", "Yeah! I'm HeroAlpha!"),
            ("HeroAlpha", "AliasAlpha, stay calm."),
        ]
        for spk, txt in self_cases:
            voc_n, _ = scene_discourse._detect_event_vocative(txt, series_bible=synth_bible, current_speaker=spk)
            if voc_n and scene_discourse._is_same_character(spk, voc_n, series_bible=synth_bible):
                self.self_target_bugs += 1
                if len(self.self_target_examples) < self.max_examples:
                    self.self_target_examples.append({"source": "synthetic", "speaker": spk, "target": voc_n, "text": txt})

        # 2. Synthetic JP honorific vocative matrix (-san/-kun/-chan/-sama/-senpai/-sensei/-dono)
        hon_cases = [
            ("Therefore, HeroAlpha-kun, what is your answer?", "HeroAlpha", "MALE"),
            ("HeroineBeta-san, you're right.", "HeroineBeta", "FEMALE"),
            ("Thank you, PartnerDelta-chan.", "PartnerDelta", "FEMALE"),
            ("LeaderGamma-sama, please wait!", "LeaderGamma", "MALE"),
            ("GuardEcho-senpai, listen closely.", "GuardEcho", "MALE"),
            ("ElderZeta-sensei, is that true?", "ElderZeta", "MALE"),
            ("LordKappa-dono, forgive my rudeness.", "LordKappa", "MALE"),
        ]
        for txt, exp_name, exp_g in hon_cases:
            voc_n, voc_g = scene_discourse._detect_event_vocative(txt, series_bible=synth_bible, current_speaker="SpeakerOmega")
            if voc_n != exp_name or voc_g != exp_g:
                self.honorific_vocative_misses += 1
                if len(self.honorific_miss_examples) < self.max_examples:
                    self.honorific_miss_examples.append({
                        "source": "synthetic", "text": txt, "expected": f"{exp_name}({exp_g})", "got": f"{voc_n}({voc_g})",
                    })

        # 3. Synthetic 3rd-person false vocative matrix (all 5 classes + self-intro + coordination)
        tp_cases = [
            "LeaderGamma requested our immediate assistance.",
            "Prepare the documents for HeroAlpha and HeroineBeta.",
            "I'll keep my word, like I promised PartnerDelta.",
            "Wait, HeroineBeta wasn't with you?",
            "Who is that boy GuardEcho?",
            "The one you were wondering about, ElderZeta.",
            "You and HeroAlpha should stay back.",
            "Give GuardEcho the order right now.",
            "Tell PartnerDelta that we have arrived.",
            "Yeah! I'm HeroAlpha!",
        ]
        for txt in tp_cases:
            voc_n, voc_g = scene_discourse._detect_event_vocative(txt, series_bible=synth_bible, current_speaker="SpeakerOmega")
            if voc_n is not None:
                self.third_person_false_vocatives += 1
                if len(self.third_person_fp_examples) < self.max_examples:
                    self.third_person_fp_examples.append({
                        "source": "synthetic", "text": txt, "got": f"{voc_n}({voc_g})",
                    })

        # 4. Synthetic multi-line SubTurn vocative pivot check
        piv_subs = pysubs2.SSAFile()
        piv_subs.events = [
            pysubs2.SSAEvent(start=1000, end=2500, style="Default", name="PartnerDelta", text="Any news from headquarters?"),
            pysubs2.SSAEvent(start=2800, end=4500, style="Default", name="LeaderGamma", text="The council approved the new treaty."),
            pysubs2.SSAEvent(start=4700, end=6200, style="Default", name="LeaderGamma", text="Therefore, HeroAlpha-kun,"),
            pysubs2.SSAEvent(start=6300, end=8000, style="Default", name="LeaderGamma", text="returning to our discussion from last night..."),
            pysubs2.SSAEvent(start=8100, end=9500, style="Default", name="LeaderGamma", text="What's your answer?"),
        ]
        scene_discourse.process_scene_discourse(piv_subs, series_bible=synth_bible)
        for ev_idx in (2, 3, 4):
            ev_p = piv_subs.events[ev_idx]
            if (
                getattr(ev_p, "target_speaker", None) != "HeroAlpha"
                or getattr(ev_p, "target_gender", None) != "MALE"
                or not bool(getattr(ev_p, "vocative_lock", False))
            ):
                self.unsplit_vocative_pivots += 1
                if len(self.unsplit_pivot_examples) < self.max_examples:
                    self.unsplit_pivot_examples.append({
                        "source": "synthetic_pivot", "line_idx": ev_idx, "text": ev_p.text,
                        "got_target": getattr(ev_p, "target_speaker", None),
                        "got_gender": getattr(ev_p, "target_gender", None),
                        "vocative_lock": bool(getattr(ev_p, "vocative_lock", False)),
                    })

        # 5. [reżim: POUFNY/KOLEŻEŃSKI/NIEFORMALNY/RODZINNY/BLISKI] T-V contradictions across all local bibles
        for binfo in local_bibles:
            self.bibles_audited += 1
            seen_rels: Set[Tuple[str, str]] = set()
            sources = [binfo.raw_data.get("relations") or {}]
            if binfo.ram_bible is not None and isinstance(getattr(binfo.ram_bible, "data", None), dict):
                sources.append(binfo.ram_bible.data.get("relations") or {})
            for rel_dict in sources:
                if not isinstance(rel_dict, dict):
                    continue
                for r_key, r_val in rel_dict.items():
                    desc_s = str(r_val or "")
                    pair_k = (str(r_key), desc_s)
                    if pair_k in seen_rels:
                        continue
                    seen_rels.add(pair_k)
                    if _S19_POUFNY_REGIME_RE.search(desc_s):
                        tv_dir = tr._extract_tv_directive_from_desc(desc_s)
                        if tv_dir and tv_dir.startswith("pan/pani"):
                            self.poufny_tv_contradictions += 1
                            if len(self.poufny_tv_examples) < self.max_examples:
                                self.poufny_tv_examples.append({
                                    "bible": binfo.path.name, "relation": str(r_key),
                                    "tv_directive": tv_dir, "desc": desc_s[:140],
                                })

        # 6. Scan AVTLinter.FIXED_REPLACEMENTS for gender-neutral patterns injecting gendered Polish endings
        non_verb_lem = (
            set(getattr(avt_linter, "POLISH_NON_VERB_LEM_SSOT", frozenset()))
            | set(getattr(tr, "POLISH_NON_VERB_LEM_SSOT", frozenset()))
            | set(_S19_INSTRUMENTAL_LEM_NOUNS)
        )
        for r_idx, entry in enumerate(getattr(avt_linter.AVTLinter, "FIXED_REPLACEMENTS", [])):
            self.linter_rules_audited += 1
            pat, repl, desc = entry[0], entry[1], (entry[2] if len(entry) > 2 else "")
            pat_s = str(pat)
            if _S19_POLISH_PATTERN_HAS_GENDER_RE.search(pat_s):
                continue
            cand_repl_strs: List[str] = []
            if isinstance(repl, str):
                cand_repl_strs.append(repl)
            elif callable(repl) and hasattr(repl, "__code__"):
                for const in repl.__code__.co_consts:
                    if isinstance(const, str):
                        cand_repl_strs.append(const)
            for r_txt in cand_repl_strs:
                for m_gv in _S19_POLISH_GENDERED_VERB_RE.finditer(r_txt):
                    tok_low = m_gv.group(1).lower()
                    if tok_low in non_verb_lem or tok_low in _S19_NON_PAST_LAM_VERBS:
                        continue
                    self.linter_gender_injectors += 1
                    if len(self.linter_injector_examples) < self.max_examples:
                        self.linter_injector_examples.append({
                            "rule_idx": r_idx, "pattern": pat_s, "replacement": r_txt,
                            "token": m_gv.group(1), "desc": str(desc),
                        })

        # 7. In-memory SeriesBible + metadata P0 heuristic fabrication guard (0 B disk writes)
        test_b = self._build_synthetic_bible()
        test_b.data["characters"]["HeroineBeta"]["priority"] = "P1"
        test_b.data["characters"]["HeroineBeta"]["confidence"] = 0.75
        test_b.data["characters"]["HeroineBeta"]["has_verified_gender"] = False
        test_b.data["relations"]["HeroAlpha -> MysteryValera"] = "Zwrot: 'MysteryValero' (znajomy)"
        try:
            test_b._sanitize_loaded_bible_in_ram()
        except Exception:
            pass
        mv_rec = test_b.data.get("characters", {}).get("MysteryValera")
        if isinstance(mv_rec, dict):
            if (
                mv_rec.get("priority") == "P0"
                or bool(mv_rec.get("has_verified_gender"))
                or str(mv_rec.get("gender", "")).upper() == "FEMALE"
            ):
                self.bible_p0_heuristic_fabrications += 1
                self.bible_p0_examples.append({"check": "relation_a_ending_p0_guess", "record": dict(mv_rec)})

        try:
            test_b.synchronize_from_metadata_and_profile(
                {
                    "source": "local_series_bible",
                    "characters": [
                        {
                            "name": "HeroineBeta",
                            "gender": "FEMALE",
                            "priority": "P1",
                            "confidence": 0.75,
                            "has_verified_gender": False,
                            "description": "Bohaterka",
                        }
                    ],
                },
                episode_profile=None,
            )
        except Exception:
            pass
        hb_rec = test_b.data.get("characters", {}).get("HeroineBeta", {})
        if isinstance(hb_rec, dict) and (hb_rec.get("priority") == "P0" or bool(hb_rec.get("has_verified_gender"))):
            self.bible_p0_heuristic_fabrications += 1
            self.bible_p0_examples.append({"check": "local_series_bible_p1_promoted_to_p0", "record": dict(hb_rec)})

        # Verify metadata.py word-boundary regex guard does not misfire on substrings ('wishes'/'hero')
        _meta_src_path = _REPO_ROOT / "metadata.py"
        if _meta_src_path.is_file():
            _meta_src = _meta_src_path.read_text(encoding="utf-8")
            if 'any(w in desc_l for w in ("she", "her"' in _meta_src:
                self.bible_p0_heuristic_fabrications += 1
                self.bible_p0_examples.append({"check": "metadata_bare_substring_gender_still_present"})

    def evaluate_production_episode(self, ep: _LoadedProductionEpisode) -> None:
        if ep.subs_en is None:
            return
        self.prod_episodes_audited += 1
        ep_key = f"{ep.series_slug}/{ep.ep_tag}"
        b_ram = ep.matched_bible.ram_bible if ep.matched_bible else None
        cloned = copy.deepcopy(ep.subs_en)
        scene_discourse.process_scene_discourse(cloned, series_bible=b_ram)
        evs = cloned.events
        self.prod_events_audited += len(evs)

        # Build set of registered singular character first-tokens / names in matched bible for honorific audit
        bible_char_lows: Set[str] = set()
        if b_ram is not None and isinstance(getattr(b_ram, "data", None), dict):
            for ck, cv in (b_ram.data.get("characters") or {}).items():
                if not ck or "->" in ck or "&" in ck or "/" in ck:
                    continue
                if isinstance(cv, dict) and str(cv.get("entity_category", "")).upper() in ("TOPONYM", "CHREMATONYM"):
                    continue
                ck_s = str(ck).strip()
                bible_char_lows.add(ck_s.lower())
                parts = ck_s.split()
                if parts and len(parts[0]) >= 3:
                    bible_char_lows.add(parts[0].lower())
                if isinstance(cv, dict):
                    for al in (cv.get("aliases") or []):
                        al_s = str(al or "").strip()
                        if al_s and len(al_s) >= 3 and " " not in al_s:
                            bible_char_lows.add(al_s.lower())

        for i, ev in enumerate(evs):
            if ev.is_comment:
                continue
            spk_raw = (ev.name or "").strip()
            tgt = (getattr(ev, "target_speaker", None) or "").strip()
            clean_txt = _strip_ass_and_html(ev.text or "")

            # A. Self-target bug check (including bible aliases)
            if spk_raw and tgt and scene_discourse._is_same_character(spk_raw, tgt, series_bible=b_ram):
                self.self_target_bugs += 1
                if len(self.self_target_examples) < self.max_examples:
                    self.self_target_examples.append({
                        "source": ep_key, "line_idx": i, "speaker": spk_raw, "target": tgt, "text": clean_txt[:80],
                    })

            # B. Explicit JP honorific vocative detection check against matched bible
            if b_ram is not None and bible_char_lows and clean_txt:
                for m_hon in _S19_JP_HON_VOC_RE.finditer(clean_txt):
                    cand_tok = m_hon.group(1)
                    if cand_tok.lower() not in bible_char_lows:
                        continue
                    if spk_raw and scene_discourse._is_same_character(spk_raw, cand_tok, series_bible=b_ram):
                        continue
                    if scene_discourse._is_prepositional_context(clean_txt, m_hon.start(1)):
                        continue
                    if scene_discourse._is_third_person_syntactic_context(clean_txt, m_hon.start(1), m_hon.end(0)):
                        continue
                    v_det, _ = scene_discourse._detect_event_vocative(clean_txt, series_bible=b_ram, current_speaker=spk_raw)
                    if v_det is None:
                        self.honorific_vocative_misses += 1
                        if len(self.honorific_miss_examples) < self.max_examples:
                            self.honorific_miss_examples.append({
                                "source": ep_key, "line_idx": i, "speaker": spk_raw, "token": m_hon.group(0), "text": clean_txt[:90],
                            })

            # C. Unsplit vocative pivot check on real production scripts
            if i > 0:
                ev_p = evs[i - 1]
                if ev_p.is_comment:
                    continue
                spk_p_norm = scene_discourse._normalize_event_actor(ev_p.name or "")[0]
                spk_c_norm = scene_discourse._normalize_event_actor(spk_raw)[0]
                if (
                    spk_p_norm
                    and spk_p_norm == spk_c_norm
                    and (ev.start - ev_p.end) < 5000
                    and not bool(getattr(ev, "is_internal_monologue", False))
                    and "italic" not in (ev.style or "").lower()
                    and "(m)" not in spk_raw.lower()
                ):
                    vp, _ = scene_discourse._detect_event_vocative(ev_p, series_bible=b_ram, current_speaker=ev_p.name or "")
                    vc, vg = scene_discourse._detect_event_vocative(ev, series_bible=b_ram, current_speaker=spk_raw)
                    if vc and vg in ("MALE", "FEMALE") and not vp:
                        prev_tgt = getattr(ev_p, "target_speaker", None)
                        if prev_tgt and not scene_discourse._is_same_character(vc, prev_tgt, series_bible=b_ram):
                            cur_tgt = getattr(ev, "target_speaker", None)
                            cur_g = getattr(ev, "target_gender", None)
                            cur_lock = bool(getattr(ev, "vocative_lock", False))
                            if cur_tgt and scene_discourse._is_same_character(vc, cur_tgt, series_bible=b_ram) and cur_lock:
                                self.verified_real_pivots_count += 1
                                # Also check continuation lines (up to +2 lines in same turn)
                                cont_summary = []
                                for nxt_i in range(i + 1, min(len(evs), i + 3)):
                                    ev_n = evs[nxt_i]
                                    if scene_discourse._normalize_event_actor(ev_n.name or "")[0] != spk_c_norm:
                                        break
                                    if (ev_n.start - evs[nxt_i - 1].end) >= 3500:
                                        break
                                    cont_summary.append({
                                        "line_idx": nxt_i,
                                        "target": getattr(ev_n, "target_speaker", None),
                                        "gender": getattr(ev_n, "target_gender", None),
                                        "lock": bool(getattr(ev_n, "vocative_lock", False)),
                                        "text": _strip_ass_and_html(ev_n.text or "")[:55],
                                    })
                                if len(self.verified_real_pivots) < 120:
                                    self.verified_real_pivots.append({
                                        "episode": ep_key,
                                        "line_idx": i,
                                        "speaker": spk_raw,
                                        "prev_target": prev_tgt,
                                        "new_target": cur_tgt,
                                        "new_gender": cur_g,
                                        "vocative_lock": cur_lock,
                                        "text": clean_txt[:70],
                                        "continuations": cont_summary,
                                    })
                            else:
                                self.unsplit_vocative_pivots += 1
                                if len(self.unsplit_pivot_examples) < self.max_examples:
                                    self.unsplit_pivot_examples.append({
                                        "source": ep_key, "line_idx": i, "speaker": spk_raw,
                                        "expected_voc": f"{vc}({vg})", "got_target": cur_tgt,
                                        "vocative_lock": cur_lock, "text": clean_txt[:80],
                                    })

    def check_corpus_en_episode(
        self,
        subs_en: pysubs2.SSAFile,
        report_en: StyleMatrixReport,
        series_folder: str,
        episode_id: str,
        matched_bible: Optional[_LoadedBibleInfo] = None,
    ) -> None:
        """Fast event-level audit across all named-actor episodes in E:\\."""
        named_events: List[Tuple[int, str, str]] = []
        distinct_actors: Set[str] = set()
        for idx_e, ev in enumerate(subs_en.events):
            if ev.is_comment or not report_en.is_dialogue(idx_e):
                continue
            raw_act = (ev.name or "").strip()
            if not raw_act or sm.is_generic_actor_or_category(raw_act):
                continue
            clean_txt = _strip_ass_and_html(ev.text or "")
            if not clean_txt:
                continue
            named_events.append((idx_e, raw_act, clean_txt))
            distinct_actors.add(raw_act.lower())

        if len(distinct_actors) < 2 or not named_events:
            return

        self.corpus_named_episodes_audited += 1
        b_ram = matched_bible.ram_bible if matched_bible else None
        for idx_e, raw_act, clean_txt in named_events:
            self.corpus_named_events_audited += 1
            # Fast substring check: only invoke full vocative detector when line has punctuation/honorific cue
            if "," not in clean_txt and "!" not in clean_txt and "?" not in clean_txt and "-" not in clean_txt and "…" not in clean_txt:
                continue
            voc_n, _ = scene_discourse._detect_event_vocative(clean_txt, series_bible=b_ram, current_speaker=raw_act)
            if voc_n and scene_discourse._is_same_character(raw_act, voc_n, series_bible=b_ram):
                self.self_target_bugs += 1
                if len(self.self_target_examples) < self.max_examples:
                    self.self_target_examples.append({
                        "source": f"{series_folder}:{episode_id}", "line_idx": idx_e,
                        "speaker": raw_act, "target": voc_n, "text": clean_txt[:80],
                    })

    def to_dict(self) -> Dict[str, Any]:
        total_defects = (
            self.self_target_bugs
            + self.honorific_vocative_misses
            + self.third_person_false_vocatives
            + self.unsplit_vocative_pivots
            + self.poufny_tv_contradictions
            + self.linter_gender_injectors
            + self.bible_p0_heuristic_fabrications
        )
        return {
            "status": "PASS" if total_defects == 0 else "FINDINGS",
            "prod_episodes_audited": self.prod_episodes_audited,
            "prod_events_audited": self.prod_events_audited,
            "corpus_named_episodes_audited": self.corpus_named_episodes_audited,
            "corpus_named_events_audited": self.corpus_named_events_audited,
            "bibles_audited": self.bibles_audited,
            "linter_rules_audited": self.linter_rules_audited,
            "self_target_bugs": self.self_target_bugs,
            "honorific_vocative_misses": self.honorific_vocative_misses,
            "third_person_false_vocatives": self.third_person_false_vocatives,
            "unsplit_vocative_pivots": self.unsplit_vocative_pivots,
            "poufny_tv_contradictions": self.poufny_tv_contradictions,
            "linter_gender_injectors": self.linter_gender_injectors,
            "bible_p0_heuristic_fabrications": self.bible_p0_heuristic_fabrications,
            "verified_real_pivots_count": self.verified_real_pivots_count,
            "verified_real_pivots": self.verified_real_pivots,
            "self_target_examples": self.self_target_examples,
            "honorific_miss_examples": self.honorific_miss_examples,
            "third_person_fp_examples": self.third_person_fp_examples,
            "unsplit_pivot_examples": self.unsplit_pivot_examples,
            "poufny_tv_examples": self.poufny_tv_examples,
            "linter_injector_examples": self.linter_injector_examples,
            "bible_p0_examples": self.bible_p0_examples,
        }


# ---------------------------------------------------------------------------
# Phase B3 Prioritization & Markdown Renderer
# ---------------------------------------------------------------------------


def build_phase_b3_prioritization(probes: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Aggregates real full-domain findings across S9-S18 into a prioritized Phase B3 backlog."""
    items: List[Dict[str, Any]] = []

    def _add(prio: str, probe_id: str, target_mod: str, rule_cls: str, metric: str, rec: str) -> None:
        items.append({
            "priority": prio,
            "lock_status": _classify_lock_status(target_mod),
            "source_probe": probe_id,
            "target_module": target_mod,
            "rule_class": rule_cls,
            "metric_summary": metric,
            "recommendation": rec,
        })

    s9 = probes.get("S9") or {}
    if not s9.get("skipped") and (int(s9.get("degradations") or 0) > 0 or int(s9.get("idempotence_failures") or 0) > 0):
        _add(
            "P0", "S9", "translator.py:enforce_locked_glossary_terms", "GLOSSARY_INFLECTION_DEGRADATION",
            f"degradations={s9.get('degradations')}, idem_fail={s9.get('idempotence_failures')}",
            "Rozszerzyc ekwiwalencje rdzeni fleksyjnych w _polish_glossary_stem i blokade nadpisywania przypadkow zaleznych.",
        )

    s10 = probes.get("S10") or {}
    if not s10.get("skipped"):
        if int(s10.get("fn_missed_verified_mismatches") or 0) > 0:
            _add(
                "P0", "S10", "translator.py:_select_hydrogen_phase2_candidates", "F2_GENDER_ESCALATION_MISS",
                f"fn={s10.get('fn_missed_verified_mismatches')}, caught={s10.get('now_caught_on_7f214c8')}/{s10.get('real_verified_mismatches_total')}",
                "Zapewnic 100% bezwarunkowy bypass batch_cap dla zweryfikowanych konfliktow 1P/2P.",
            )
        if int(s10.get("fp_on_negative_controls") or 0) > 0:
            _add(
                "P1", "S10", "translator.py:_detect_verified_1p_gender_mismatch_f2", "F2_GENDER_ESCALATION_FP",
                f"fp_neg={s10.get('fp_on_negative_controls')}",
                "Zaostrzyc filtry nieczasownikowe -lam/-lem oraz oslone cytatow i rol zbiorowych.",
            )

    s11 = probes.get("S11") or {}
    if not s11.get("skipped"):
        if int(s11.get("spoken_main_as_sign_fp") or 0) > 0 or int(s11.get("real_title_card_fn") or 0) > 0:
            _add(
                "P1", "S11", "style_matrix.py:classify_single_event", "STYLE_SPOKEN_VS_SIGN_REGRESSION",
                f"spoken_fp={s11.get('spoken_main_as_sign_fp')}, title_card_fn={s11.get('real_title_card_fn')}",
                "Skorygowac predykaty dialogu mowionego i plansz tytulowych w classify_single_event.",
            )
        if int(s11.get("other_spoken_as_sign_count") or 0) > 0:
            _add(
                "P2", "S11", "style_matrix.py:classify_single_event", "OTHER_SPOKEN_ALLCAPS_AS_SIGN",
                f"count={s11.get('other_spoken_as_sign_count')}, series={s11.get('other_spoken_affected_series')}",
                "Przejrzec Top-20 dluzszych okrzykow ALL CAPS w stylach dialogowych z nazwanym aktorem (np. brak '!' lub >12 znakow).",
            )

    s12 = probes.get("S12") or {}
    if not s12.get("skipped") and (int(s12.get("missed_long_pause_or_ellipsis_cap") or 0) > 0 or int(s12.get("fp_true_continuation_cap") or 0) > 0):
        _add(
            "P1", "S12", "translator.py:_should_capitalize_after_sentence_end", "CAPITALIZATION_PAUSE_ELLIPSIS_GAP",
            f"missed={s12.get('missed_long_pause_or_ellipsis_cap')}, fp={s12.get('fp_true_continuation_cap')}",
            "Ujednolicic logike pauzy >=3500 ms i wielokropka z wielka litera w EN.",
        )

    s13 = probes.get("S13") or {}
    if not s13.get("skipped"):
        if float(s13.get("synthetic_tp_recall_pct") or 100.0) < 100.0:
            _add(
                "P1", "S13", "tools/audit_e1_gate.py:_PL_NUMBER_WORD_RE", "NUMBER_OMISSION_PL_PREFIX_FN",
                f"synth_tp_recall={s13.get('synthetic_tp_recall_pct')}%",
                "Uszczelnic granice slowa/wykluczenia dla prefiksu 'pol-' w _PL_NUMBER_WORD_RE (np. 'polnoc' nie jest liczebnikiem).",
            )
        if int(s13.get("synthetic_time_date_pct_fp") or 0) > 0 or int(s13.get("synthetic_pl_word_fp") or 0) > 0:
            _add(
                "P1", "S13", "tools/audit_e1_gate.py:_find_dropped_dialogue_number", "NUMBER_OMISSION_WORD_OR_FMT_FP",
                f"time_date_pct_fp={s13.get('synthetic_time_date_pct_fp')}, pl_word_fp={s13.get('synthetic_pl_word_fp')}, corpus_hits={s13.get('corpus_hits')}",
                "Rozszerzyc _PL_NUMBER_WORD_RE o brakujace polskie liczebniki zbiorowe (-oro), potoczne i przyblizajace.",
            )
        elif int((s13.get("bucket_breakdown") or {}).get("pl_numeral_or_quantifier_word_fp", 0)) > 0:
            cnt_pw = int((s13.get("bucket_breakdown") or {}).get("pl_numeral_or_quantifier_word_fp", 0))
            _add(
                "P2", "S13", "tools/audit_e1_gate.py:_PL_NUMBER_WORD_RE", "NUMBER_OMISSION_CORPUS_PL_NUMERAL_FP",
                f"pl_word_fp_hits={cnt_pw}/{s13.get('total_hits')}, series={s13.get('affected_series_count')}",
                "Rozszerzyc morfologie polskich liczebnikow slownych/zbiorowych w _PL_NUMBER_WORD_RE na podstawie Top-30 wyrazow PL.",
            )

    s14 = probes.get("S14") or {}
    if not s14.get("skipped"):
        if int(s14.get("bibles_ram_remaining_conflicts") or 0) > 0:
            _add(
                "P1", "S14", "series_memory.py:_sanitize_loaded_bible_in_ram", "BIBLE_RELATION_RAM_UNHEALED",
                f"remaining_ram_conflicts={s14.get('bibles_ram_remaining_conflicts')}/{s14.get('bibles_disk_conflicts')}",
                "Rozszerzyc auto-leczenie sprzecznych tagow adresata w relations takze przy niezgodnej fladze P0 z rola tytularna.",
            )
        if int(s14.get("corpus_clean_formal_fp") or 0) > 0:
            _add(
                "P2", "S14", "translator.py:_has_formal_tv_drift_in_pl", "TV_DRIFT_FORMAL_GUARD_FP",
                f"fp={s14.get('corpus_clean_formal_fp')}/{s14.get('corpus_clean_formal_checked')} ({s14.get('corpus_clean_formal_fp_rate_pct')}%)",
                "Rozszerzyc _PL_TV_FORMAL_GUARD_RE o wolacze tytularne/dworskie i zwroty honorowe nieobjęte ochrona.",
            )

    s15 = probes.get("S15") or {}
    if not s15.get("skipped"):
        sh = s15.get("b2_9_shield_eval") or {}
        rem = int(sh.get("after_translator_shield_contradictions") or 0)
        if rem > 0:
            _add(
                "P2", "S15", "translator.py:_is_verified_plural_2p_line", "B2_9_PLURAL_2P_RESIDUAL",
                f"before_sd={sh.get('before_sd_contradictions')} -> after_shield={rem} (eliminated={sh.get('eliminated_by_shield_pct')}%)",
                "Zweryfikowac pozostale tokeny z Top-20 pod katem rzeczownikow na -cie bez przyimka lub zaimkow kontekstowych.",
            )

    s16 = probes.get("S16") or {}
    if not s16.get("skipped"):
        if int(s16.get("bare_en_alias_overwritten") or 0) > 0 or int(s16.get("alias_idempotence_failures") or 0) > 0:
            _add(
                "P0", "S16", "series_memory.py:substitute_canonical_honorific_alias", "ALIAS_OVERWRITE_OR_NON_IDEMPOTENT",
                f"bare_overwritten={s16.get('bare_en_alias_overwritten')}, idem_fail={s16.get('alias_idempotence_failures')}",
                "Uszczelnic blokade podmiany golego aliasu obecnego w EN i zapewnic idempotencje.",
            )
        if int(s16.get("is_polish_adjective_actor_hits") or 0) > 0:
            _add(
                "P1", "S16", "series_memory.py:is_polish_adjective", "ACTOR_NAME_FALSE_POLISH_ADJECTIVE",
                f"hits={s16.get('is_polish_adjective_actor_hits')}/{s16.get('corpus_unique_actor_names_checked')}",
                "Zaostrzyc regule fonotaktyczna is_polish_adjective dla obcych imion wlasnych zakonczonych na -ny/-ne/-na/-ki/-ka.",
            )

    s17 = probes.get("S17") or {}
    if not s17.get("skipped"):
        if int(s17.get("synth_vector_missed") or 0) > 0 or int(s17.get("corpus_vectors_escaped_spaced_p") or 0) > 0:
            _add(
                "P1", "S17", "avt_formatter.py:ASS_VECTOR_DRAWING_RE", "VECTOR_DETECTOR_SPACED_P_ESCAPE",
                f"synth_missed={s17.get('synth_vector_missed')}, spaced_p={s17.get('corpus_vectors_escaped_spaced_p')}, raw_coords={s17.get('corpus_vectors_escaped_raw_coords')}",
                "Dopuscic opcjonalny bialy znak po ukosniku w ASS_VECTOR_DRAWING_RE (\\\\s*p[1-9]\\d*) oraz obsluzyc surowe komendy wektorowe.",
            )
        if int(s17.get("sign_idempotence_failures") or 0) > 0 or int(s17.get("sign_tag_corruptions") or 0) > 0:
            _add(
                "P1", "S17", "avt_linter.py:normalize_ass_tags_and_sign_layout", "SIGN_LAYOUT_IDEMP_OR_TAG_CORRUPT",
                f"idem_fail={s17.get('sign_idempotence_failures')}, tag_corr={s17.get('sign_tag_corruptions')}, vertical={s17.get('sign_vertical_columns')}",
                "Zapewnic niezmiennosc blokow tagow przestrzennych i idempotencje podzialu wierszy szyldow.",
            )
        if int(s17.get("empty_brace_prefix_hits") or 0) > 0 or int(s17.get("synth_paren_failures") or 0) > 0:
            _add(
                "P2", "S17", "translator.py:_strip_spurious_positioned_sign_parens", "SIGN_EMPTY_BRACE_OR_PAREN_ISSUE",
                f"empty_braces={s17.get('empty_brace_prefix_hits')}, synth_paren_fail={s17.get('synth_paren_failures')}, strip_issues={s17.get('paren_strip_issues')}",
                "Usunac puste bloki '{}' w sanitize_sub_text / przed stripowaniem nawiasow pozycjonowanych szyldow.",
            )

    s19 = probes.get("S19") or {}
    if not s19.get("skipped"):
        if int(s19.get("self_target_bugs") or 0) > 0 or int(s19.get("unsplit_vocative_pivots") or 0) > 0:
            _add(
                "P0", "S19", "scene_discourse.py:_detect_event_vocative", "DISCOURSE_SELF_TARGET_OR_UNSPLIT_PIVOT",
                f"self_target={s19.get('self_target_bugs')}, unsplit_pivots={s19.get('unsplit_vocative_pivots')}",
                "Uszczelnic blokade self-targetingu przez aliasy oraz rozcinanie SubTurn przy nowym wolaczu.",
            )
        if int(s19.get("honorific_vocative_misses") or 0) > 0 or int(s19.get("third_person_false_vocatives") or 0) > 0:
            _add(
                "P0", "S19", "scene_discourse.py:_is_third_person_syntactic_context", "VOCATIVE_HONORIFIC_OR_3P_REGRESSION",
                f"hon_misses={s19.get('honorific_vocative_misses')}, tp_fp={s19.get('third_person_false_vocatives')}",
                "Skorygowac dopasowanie sufiksow honoryfikatywnych i filtr skladniowy 3. osoby.",
            )
        if int(s19.get("poufny_tv_contradictions") or 0) > 0:
            _add(
                "P1", "S19", "translator.py:_extract_tv_directive_from_desc", "POUFNY_TV_REGIME_CONTRADICTION",
                f"poufny_tv_contradictions={s19.get('poufny_tv_contradictions')}",
                "Respektowac tag [rezim: POUFNY/KOLEZENSKI/NIEFORMALNY] przed heurystyka pan/pani.",
            )
        if int(s19.get("linter_gender_injectors") or 0) > 0:
            _add(
                "P0", "S19", "avt_linter.py:FIXED_REPLACEMENTS", "LINTER_GENDER_INJECTOR",
                f"linter_gender_injectors={s19.get('linter_gender_injectors')}",
                "Usunac koncowki plciowe z bezplciowych regul FIXED_REPLACEMENTS.",
            )
        if int(s19.get("bible_p0_heuristic_fabrications") or 0) > 0:
            _add(
                "P0", "S19", "series_memory.py+metadata.py", "BIBLE_P0_HEURISTIC_FABRICATION",
                f"bible_p0_fabrications={s19.get('bible_p0_heuristic_fabrications')}",
                "Wykluczyc domysly P0 z koncowki -a oraz promocje P1/P2 na P0 z local_series_bible.",
            )

    prio_rank = {"P0": 0, "P1": 1, "P2": 2, "P3": 3}
    items.sort(key=lambda x: (prio_rank.get(x["priority"], 9), x["source_probe"], x["rule_class"]))
    return items


def render_phase_s_markdown_report(findings: Dict[str, Any]) -> str:
    """Renders Polish Markdown report (`raport_sond_9_18.md`) covering Probes S9-S18."""
    smry = findings["summary"]
    cfg = findings["config"]
    probes = findings["probes"]
    b3_items = findings.get("phase_b3_prioritization") or []

    lines: List[str] = [
        "# Raport Audytu Fazy S — Sondy 9–18 (`tools/corpus_telemetry_probes.py`)",
        "",
        f"- **Data generacji (UTC):** `{findings['generated_at_utc']}`",
        f"- **Aktywne sondy (`--probes`):** `{','.join(f'S{p}' for p in cfg['probes'])}`",
        f"- **Korpus `E:\\`:** `{smry['corpus_episodes_pl']}` odcinków PL (`{smry['corpus_unique_series']}` serii), `{smry['corpus_episodes_en_pl_pairs']}` par EN–PL (`{smry['corpus_aligned_dialogue_pairs']}` dopasowanych par dialogowych `IoU >= {cfg['pair_min_iou']:.2f}`, `{smry['corpus_dialogue_lines_pl']}` linii dialogowych, `{smry['corpus_unique_signs']}` unikalnych szyldów)",
        f"- **Odcinki produkcyjne (`Artefakty\\Tłumaczenia`):** `{smry['production_episodes']}` kompletnych trójek (`events.jsonl` + `.ass` + `.en.ass`)",
        f"- **Lokalne biblie (`series_memory`):** `{smry['local_bibles_loaded']}` plików (tryb read-only, `0 B` zapisu, `0` zapytań HTTP/LLM)",
        f"- **Czas wykonania:** `{smry['elapsed_seconds']} s` (koszt API: **`0,00 PLN`**)",
        "",
        "## 0. Tabela zbiorcza wszystkich 10 sond (`S9`–`S18`)",
        "",
        "| Sonda | Nazwa | Status | Kluczowa metryka | Obszar / Lock |",
        "|---|---|:---:|---|---|",
    ]

    probe_meta = [
        ("S9", "GLOSSARY_INFLECTION", "translator.py"),
        ("S10", "F2_SELECTION_GENDER", "translator.py"),
        ("S11", "STYLE_SPOKEN_VS_SIGN", "style_matrix.py"),
        ("S12", "CAPITALIZATION_PAUSE_ELLIPSIS", "translator.py"),
        ("S13", "NUMBER_OMISSION", "tools/audit_e1_gate.py"),
        ("S14", "TV_HONORIFIC_RELATIONS", "translator.py + series_memory.py"),
        ("S15", "2P_BLIND_POLYLOGUE", "translator.py + scene_discourse.py"),
        ("S16", "ALIAS_RELATIONS_BIBLE", "series_memory.py"),
        ("S17", "SIGN_FORMATTER_VECTORS", "avt_formatter.py + avt_linter.py"),
        ("S18", "TELEMETRY_REPLAY", "full deterministic pipeline"),
        ("S19", "DISCOURSE_TELEMETRY_AUDIT", "scene_discourse.py + series_memory.py + metadata.py + translator.py + avt_linter.py"),
    ]

    def _probe_key_metric(pid: str, d: Dict[str, Any]) -> str:
        if d.get("skipped"):
            return "pominięta"
        if pid == "S9":
            return f"degradations={d['degradations']}, idem_fail={d['idempotence_failures']} (synth={d['synthetic_checked']}, prod={d['prod_lines_checked']}, E:\\={d['corpus_pairs_checked']})"
        if pid == "S10":
            return f"fn={d['fn_missed_verified_mismatches']}, fp_neg={d['fp_on_negative_controls']}, real_caught={d['now_caught_on_7f214c8']}/{d['real_verified_mismatches_total']} (hist_missed={d['historical_missed_in_log']})"
        if pid == "S11":
            return f"spoken_fp={d['spoken_main_as_sign_fp']}, title_card_fn={d['real_title_card_fn']}, other_spoken={d['other_spoken_as_sign_count']} ({d['events_scanned']} ev)"
        if pid == "S12":
            return f"missed={d['missed_long_pause_or_ellipsis_cap']}/{d['checked_lowercase_transitions']}, fp={d['fp_true_continuation_cap']}, f2_trig={d['f2_speaker_change_trigger_pct']}%"
        if pid == "S13":
            return f"synth_recall={d['synthetic_tp_recall_pct']}%, fmt_fp={d['synthetic_time_date_pct_fp']}, pl_word_fp={d['synthetic_pl_word_fp']}, hits={d['total_hits']} (prod={d['prod_hits']}, E:\\={d['corpus_hits']})"
        if pid == "S14":
            return f"TV_hint_cov={d['prod_tv_hint_cov_pct']}%, corpus_fp={d['corpus_clean_formal_fp']}/{d['corpus_clean_formal_checked']}, bible_ram_conflicts={d['bibles_ram_remaining_conflicts']}/{d['bibles_disk_conflicts']}"
        if pid == "S15":
            sh = d["b2_9_shield_eval"]
            return f"2P_blind={d['agg_2p_blind_pct']}% ({d['agg_2p_blind_lines']}/{d['agg_2p_total_lines']}), B2-9 shield: {sh['before_sd_contradictions']} -> {sh['after_translator_shield_contradictions']} (-{sh['eliminated_by_shield_pct']}%)"
        if pid == "S16":
            bs = d.get("local_bibles_audit_summary") or {}
            return f"bare_alias_overwritten={d['bare_en_alias_overwritten']}, idem_fail={d['alias_idempotence_failures']}, adj_actor_hits={d['is_polish_adjective_actor_hits']}/{d['corpus_unique_actor_names_checked']}, bibles_P0={bs.get('P0', 0)}/P1={bs.get('P1', 0)}"
        if pid == "S17":
            return f"vec_escaped={d['corpus_vectors_escaped_spaced_p']}+{d['corpus_vectors_escaped_raw_coords']} (synth_miss={d['synth_vector_missed']}), sign_idem={d['sign_idempotence_failures']}, tag_corr={d['sign_tag_corruptions']}, vert={d['sign_vertical_columns']}"
        if pid == "S18":
            t = d["totals"]
            return f"eps={d['episodes_replayed']}, gloss_deg={t['glossary_degradations']}, gender_esc={t['verified_gender_mismatches_escalated']}/{t['verified_gender_mismatches_total']}, avg_F2={t['avg_f2_selected_pct']}%, cap_fp={t['cap_fp']}"
        if pid == "S19":
            return (
                f"self_tgt={d['self_target_bugs']}, hon_miss={d['honorific_vocative_misses']}, "
                f"3p_fp={d['third_person_false_vocatives']}, unsplit_piv={d['unsplit_vocative_pivots']}, "
                f"poufny_tv={d['poufny_tv_contradictions']}, linter_g={d['linter_gender_injectors']}, "
                f"p0_fab={d['bible_p0_heuristic_fabrications']} (real_pivots_ok={d['verified_real_pivots_count']})"
            )
        return "—"

    for pid, pname, pmod in probe_meta:
        pd = probes.get(pid) or {"skipped": True}
        st = "SKIPPED" if pd.get("skipped") else str(pd.get("status") or "PASS")
        lock = _classify_lock_status(pmod)
        lines.append(f"| `{pid}` | `{pname}` | **{st}** | {_md_esc(_probe_key_metric(pid, pd))} | `{lock}` (`{pmod}`) |")

    # Detailed sections S9-S18
    # S9
    s9 = probes.get("S9") or {}
    lines.extend(["", "## S9 — `GLOSSARY_INFLECTION` (`enforce_locked_glossary_terms`)", ""])
    if s9.get("skipped"):
        lines.append("*(Pominięta)*")
    else:
        lines.extend([
            f"- **Zebrane wielowyrazowe terminy kanoniczne:** `{s9['harvested_multiword_terms']}`",
            f"- **Matryca syntetyczna liczebników (`2–100` × M/D/C/B/N/Ms):** sprawdzone=`{s9['synthetic_checked']}`, degradacje=**`{s9['synthetic_degradations']}`**",
            f"- **Odcinki produkcyjne (`38`):** sprawdzone=`{s9['prod_lines_checked']}`, mutacje=`{s9['prod_mutations']}`, degradacje=**`{s9['prod_degradations']}`**",
            f"- **Korpus `E:\\`:** dopasowane pary=`{s9['corpus_pairs_checked']}`, mutacje=`{s9['corpus_mutations']}`, degradacje=**`{s9['corpus_degradations']}`**, błędy idempotencji=**`{s9['idempotence_failures']}`**",
        ])
        for ex in (s9.get("synthetic_examples") or []) + (s9.get("prod_examples") or []) + (s9.get("corpus_examples") or []):
            lines.append(f"- `[DEGRADATION term={_md_esc(ex.get('term_pl'))}]` `{_md_esc(ex.get('before'))}` -> `{_md_esc(ex.get('after'))}`")

    # S10
    s10 = probes.get("S10") or {}
    lines.extend(["", "## S10 — `F2_SELECTION_GENDER` (eskalacja zweryfikowanych konfliktów 1P/2P + bypass `batch_cap`)", ""])
    if s10.get("skipped"):
        lines.append("*(Pominięta)*")
    else:
        lines.extend([
            f"- **Syntetyczne pozytywne (4 kierunki, `episode_line_cap=10`):** `{s10['synthetic_positive_checked'] - s10['synthetic_fn']}/{s10['synthetic_positive_checked']}` złapane (`FN={s10['synthetic_fn']}`)",
            f"- **Syntetyczne kontrole negatywne:** `FP={s10['fp_on_negative_controls']}/{s10['synthetic_negative_checked']}`",
            f"- **Realne `events.jsonl` (`{s10['prod_lines_evaluated']}` linii):** wykryte konflikty=`{s10['real_verified_mismatches_total']}` (`1P={s10['real_1p_hits']}`, `2P={s10['real_2p_hits']}`, dotknięte odcinki=`{s10['affected_production_episodes']}`)",
            f"- **Historycznie pominięte w logach (`historical_missed_in_log`):** `{s10['historical_missed_in_log']}` → **obecnie eskalowane na `7f214c8`:** **`{s10['now_caught_on_7f214c8']}/{s10['real_verified_mismatches_total']}`** (`FN={s10['fn_missed_verified_mismatches']}`)",
        ])
        if s10.get("examples"):
            lines.extend(["", "### Przykłady realnych konfliktów 1P/2P z `events.jsonl` (Top-20)", ""])
            for ex in s10["examples"][:20]:
                lines.append(
                    f"- `[{_md_esc(ex['episode'])} #{ex['line_id']} | {ex['kind']} | hist_F2={ex['hist_f2_selected']} -> now_F2={ex['now_f2_selected']} (sc={ex['now_f2_score']})]` "
                    f"tel=`{_md_esc(ex['telemetry_tag'])}` | F1=`{_md_esc(ex['phase1_pl'])}`"
                )

    # S11
    s11 = probes.get("S11") or {}
    lines.extend(["", "## S11 — `STYLE_SPOKEN_VS_SIGN` (`style_matrix.py`)", ""])
    if s11.get("skipped"):
        lines.append("*(Pominięta)*")
    else:
        lines.extend([
            f"- **Przeskanowane pliki/zdarzenia:** `{s11['files_scanned']}` plików, `{s11['events_scanned']}` zdarzeń",
            f"- **Podklasa `ALL_CAPS_SPOKEN_CALL` FP:** **`{s11['spoken_allcaps_fp']}`** | **Podklasa `EPISODE_SENTENCE_SPOKEN` FP:** **`{s11['spoken_episode_sentence_fp']}`** | **Plansze tytułowe FN:** **`{s11['real_title_card_fn']}`**",
            f"- **Pozostałe przypadki brzegowe `OTHER_SPOKEN_AS_SIGN`:** `{s11['other_spoken_as_sign_count']}` (w `{s11['other_spoken_affected_series']}` seriach)",
        ])
        for lbl, exs in [
            ("ALL_CAPS_SPOKEN_CALL FP", s11.get("allcaps_fp_examples") or []),
            ("EPISODE_SENTENCE_SPOKEN FP", s11.get("episode_fp_examples") or []),
            ("REAL_TITLE_CARD FN", s11.get("title_card_fn_examples") or []),
            ("Top-20 OTHER_SPOKEN_AS_SIGN", s11.get("other_spoken_examples") or []),
        ]:
            if exs:
                lines.extend(["", f"### {lbl}", ""])
                for ex in exs[:20]:
                    lines.append(
                        f"- `[{_md_esc(ex['source'])} | style={_md_esc(ex['style'])} | actor={_md_esc(ex['actor'])} | {ex['role']}]` "
                        f"`{_md_esc(ex['text'])}` ({_md_esc(ex['detail'])})"
                    )

    # S12
    s12 = probes.get("S12") or {}
    lines.extend(["", "## S12 — `CAPITALIZATION_PAUSE_ELLIPSIS`", ""])
    if s12.get("skipped"):
        lines.append("*(Pominięta)*")
    else:
        lines.extend([
            f"- **Przejścia z małą literą po pauzie `>= 3500 ms` / wielokropku:** `{s12['checked_lowercase_transitions']}` (`long_pause={s12['positive_long_pause_cases']}`, `ellipsis={s12['positive_ellipsis_cases']}`)",
            f"- **Przeoczone przez `_should_capitalize_after_sentence_end`:** **`{s12['missed_long_pause_or_ellipsis_cap']}`** | **Wyzwalające także F2 `_is_speaker_change_lowercase`:** `{s12['f2_speaker_change_trigger_count']}` (`{s12['f2_speaker_change_trigger_pct']}%`)",
            f"- **Kontrole negatywne (prawdziwe kontynuacje):** `{s12['checked_negative_continuations']}` -> **`FP={s12['fp_true_continuation_cap']}`**",
        ])
        for ex in (s12.get("missed_examples") or [])[:15]:
            lines.append(f"- `[MISSED {_md_esc(ex['source'])} gap={ex['gap_ms']}ms]` EN=`{_md_esc(ex['en'])}` | PL=`{_md_esc(ex['pl'])}`")
        for ex in (s12.get("fp_examples") or [])[:15]:
            lines.append(f"- `[FP {_md_esc(ex['source'])} gap={ex['gap_ms']}ms]` EN=`{_md_esc(ex['en'])}` | PL=`{_md_esc(ex['pl'])}`")
        if s12.get("caught_examples"):
            lines.extend(["", "### Top-15 złapanych przejść (realne dane)", ""])
            for ex in s12["caught_examples"][:15]:
                lines.append(
                    f"- `[{_md_esc(ex['source'])} gap={ex['gap_ms']}ms ell={ex['prev_ell']} f2={ex['f2_triggered']}]` "
                    f"EN=`{_md_esc(ex['en'])}` | PL=`{_md_esc(ex['pl'])}`"
                )

    # S13
    s13 = probes.get("S13") or {}
    lines.extend(["", "## S13 — `NUMBER_OMISSION` (`_find_dropped_dialogue_number`)", ""])
    if s13.get("skipped"):
        lines.append("*(Pominięta)*")
    else:
        lines.extend([
            f"- **Matryca syntetyczna:** `TP recall={s13['synthetic_tp_recall_pct']}%` | `time/date/pct/frac FP={s13['synthetic_time_date_pct_fp']}` | `PL numeral word FP={s13['synthetic_pl_word_fp']}`",
            f"- **Korpus + produkcja (`{s13['total_pairs_checked']}` par):** łącznie trafień=`{s13['total_hits']}` (`prod={s13['prod_hits']}`, `E:\\={s13['corpus_hits']}`, rate=`{s13['rate_per_100k']}/100k`, serie=`{s13['affected_series_count']}`)",
            f"- **Rozkład koszyków:** `{json.dumps(s13.get('bucket_breakdown') or {}, ensure_ascii=False)}`",
            "- **Top-30 liczb EN:** " + (", ".join(f"`{x['number']}` ({x['count']})" for x in s13.get("top_30_en_numbers") or []) or "—"),
            "- **Top-30 słów PL:** " + (", ".join(f"`{_md_esc(x['word'])}` ({x['count']})" for x in s13.get("top_30_pl_words") or []) or "—"),
        ])
        if s13.get("synthetic_fp_details"):
            lines.extend(["", "### Syntetyczne FP (do rozszerzenia `_PL_NUMBER_WORD_RE`)", ""])
            for ex in s13["synthetic_fp_details"]:
                lines.append(f"- `[{ex['kind']} num={ex['num']}]` EN=`{_md_esc(ex['en'])}` -> PL=`{_md_esc(ex['pl'])}`")
        if s13.get("examples"):
            lines.extend(["", "### Top-30 przykładów `DIALOGUE_NUMBER_DROPPED`", ""])
            for ex in s13["examples"][:30]:
                lines.append(
                    f"- `[{_md_esc(ex['source'])} | {ex['bucket']} | num={ex['number']}]` "
                    f"EN=`{_md_esc(ex['en'])}` -> PL=`{_md_esc(ex['pl'])}`"
                )

    # S14
    s14 = probes.get("S14") or {}
    lines.extend(["", "## S14 — `TV_HONORIFIC_RELATIONS`", ""])
    if s14.get("skipped"):
        lines.append("*(Pominięta)*")
    else:
        lines.extend([
            f"- **Syntetyczny test `_has_formal_tv_drift_in_pl`:** `TP recall={s14['synthetic_tp_recall_pct']}%` | `clean formal FP={s14['synthetic_clean_formal_fp']}`",
            f"- **Pokrycie `TV_hint_cov` w `38` odcinkach produkcyjnych:** `{s14['prod_formal_with_a3_hint']}/{s14['prod_formal_surface_lines']}` (**`{s14['prod_tv_hint_cov_pct']}%`**) | linie z aktywnym formalnym `a3_tv_hint`: `{s14['prod_a3_formal_lines_total']}`, wykryte dryfy: `{s14['prod_a3_drift_detected']}`",
            f"- **Test FP na czystych liniach formalnych z `E:\\`:** `{s14['corpus_clean_formal_fp']}/{s14['corpus_clean_formal_checked']}` (`{s14['corpus_clean_formal_fp_rate_pct']}%`)",
            f"- **Spójność relacji we wszystkich `39` bibliach:** relacji=`{s14['bibles_total_relations']}`, z wykrytą rolą/zwrotem=`{s14['bibles_inferred_relations']}`, konflikty na dysku=`{s14['bibles_disk_conflicts']}`, **wyleczone w RAM (F3)=`{s14['bibles_ram_healed_count']}`**, pozostałe w RAM=**`{s14['bibles_ram_remaining_conflicts']}`**",
        ])
        for ex in (s14.get("bibles_ram_conflict_examples") or [])[:15]:
            lines.append(f"- `[BIBLE_RAM_CONFLICT {_md_esc(ex['bible'])} | {_md_esc(ex['relation'])}]` inferred=`{ex['inferred']}` vs ram_tag=`{ex['ram_tag']}`")
        if s14.get("corpus_fp_examples"):
            lines.extend(["", "### Top-15 FP `_has_formal_tv_drift_in_pl` na formalnych liniach z `E:\\`", ""])
            for ex in s14["corpus_fp_examples"][:15]:
                lines.append(f"- `[{_md_esc(ex['series'])}:{_md_esc(ex['episode_id'])}]` `{_md_esc(ex['pl'])}`")

    # S15
    s15 = probes.get("S15") or {}
    lines.extend(["", "## S15 — `2P_BLIND_POLYLOGUE` & Skuteczność Tarczy `B2-9` (`_is_verified_plural_2p_line`)", ""])
    if s15.get("skipped"):
        lines.append("*(Pominięta)*")
    else:
        sh = s15["b2_9_shield_eval"]
        lines.extend([
            f"- **Agregat `38` odcinków produkcyjnych:** `1P_gender_cov={s15['agg_1p_gender_cov_pct']}%` | `2P_gender_cov={s15['agg_2p_gender_cov_pct']}%` | `2P_blind={s15['agg_2p_blind_lines']}/{s15['agg_2p_total_lines']}` (`{s15['agg_2p_blind_pct']}%`) | wzmianki `K15` w logach=`{s15['k15_mentions_in_logs']}`",
            f"- **Flagi 2P/virility:** `{json.dumps(s15.get('flag_counts') or {}, ensure_ascii=False)}`",
            f"- **Przyczyny braku `Adresat` na liniach 2P:** `{json.dumps(s15.get('blind_cause_breakdown') or {}, ensure_ascii=False)}`",
            f"- **Tarcza `B2-9` (`translator._is_verified_plural_2p_line`) na `E:\\` (`{sh['checked_plain_you_pairs']}` par plain-you):** `scene_discourse` sprzeczności=`{sh['before_sd_contradictions']}` → po tarczy `translator.py`=**`{sh['after_translator_shield_contradictions']}`** (wyeliminowano **`{sh['eliminated_by_shield_count']}` = `{sh['eliminated_by_shield_pct']}%`**!)",
            "- **Top-20 pozostałych tokenów po tarczy `B2-9`:** " + (", ".join(f"`{_md_esc(x['token'])}` ({x['count']})" for x in sh.get("top_20_remaining_tokens") or []) or "—"),
            "",
            "### Top-10 odcinków z najwyższym `2P_blind`",
            "",
            "| Odcinek | 1P cov | 2P linie | 2P cov | 2P blind |",
            "|---|---:|---:|---:|---:|",
        ])
        for row in s15.get("top_10_highest_2p_blind_episodes") or []:
            lines.append(
                f"| `{_md_esc(row['episode'])}` | {row['cov_1p_pct']:.1f}% | {row['en_2p_lines']} | {row['cov_2p_pct']:.1f}% | {row['blind_2p']} ({row['blind_2p_pct']:.1f}%) |"
            )
        if sh.get("examples"):
            lines.extend(["", "### Top-15 pozostałych sprzeczności po tarczy `B2-9`", ""])
            for ex in sh["examples"][:15]:
                lines.append(f"- `[{_md_esc(ex['series'])}:{_md_esc(ex['episode_id'])}]` EN=`{_md_esc(ex['en'])}` | PL=`{_md_esc(ex['pl'])}`")

    # S16
    s16 = probes.get("S16") or {}
    lines.extend(["", "## S16 — `ALIAS_RELATIONS_BIBLE` (`substitute_canonical_honorific_alias`, `is_polish_adjective`, `39` biblii)", ""])
    if s16.get("skipped"):
        lines.append("*(Pominięta)*")
    else:
        bs = s16.get("local_bibles_audit_summary") or {}
        lines.extend([
            f"- **`substitute_canonical_honorific_alias`:** sprawdzone=`{s16['alias_lines_checked']}`, mutacje=`{s16['alias_mutations']}`, **nadpisania gołego aliasu obecnego w EN=`{s16['bare_en_alias_overwritten']}`**, błędy idempotencji=**`{s16['alias_idempotence_failures']}`**",
            f"- **`is_polish_adjective` na wszystkich unikalnych imionach aktorów z `E:\\`:** trafienia=**`{s16['is_polish_adjective_actor_hits']}/{s16['corpus_unique_actor_names_checked']}`**",
            f"- **Zbiorczy audyt `39` biblii (`audit_series_bibles`):** `{json.dumps(bs, ensure_ascii=False)}`",
        ])
        if s16.get("top_30_adjective_actor_hits"):
            lines.extend(["", "### Top-30 imion aktorów z `E:\\` trafiających `is_polish_adjective == True`", ""])
            for hit in s16["top_30_adjective_actor_hits"][:30]:
                lines.append(
                    f"- **`{_md_esc(hit['name'])}`** (freq={hit['freq']}, tokens=`{hit['matched_tokens']}`): "
                    f"FEMALE D=`{_md_esc(hit['decl_female_D'])}` | MALE D=`{_md_esc(hit['decl_male_D'])}`"
                )
        if s16.get("alias_examples"):
            lines.extend(["", "### Przykłady mutacji `substitute_canonical_honorific_alias`", ""])
            for ex in s16["alias_examples"][:15]:
                lines.append(
                    f"- `[{_md_esc(ex.get('episode') or ex.get('source'))} bare_overwrite={ex.get('bare_en_alias_overwritten')}]` "
                    f"EN=`{_md_esc(ex['en'])}` | `{_md_esc(ex['before'])}` -> `{_md_esc(ex['after'])}`"
                )

    # S17
    s17 = probes.get("S17") or {}
    lines.extend(["", "## S17 — `SIGN_FORMATTER_VECTORS`", ""])
    if s17.get("skipped"):
        lines.append("*(Pominięta)*")
    else:
        lines.extend([
            f"- **Detektor wektorów `is_ass_vector_drawing`:** syntetyczne pominięcia=**`{s17['synth_vector_missed']}`** | korpus wykryte=`{s17['corpus_vectors_detected']}`, uciekające ze spacją `\\ p[1-9]`=**`{s17['corpus_vectors_escaped_spaced_p']}`**, surowe współrzędne bez `\\p`=**`{s17['corpus_vectors_escaped_raw_coords']}`**",
            f"- **Szyldy (`{s17['unique_signs_evaluated']}` unikalnych z `{s17['total_sign_occurrences']}` wystąpień):** `SIGN_IDEMPOTENCE_FAILURE={s17['sign_idempotence_failures']}` | `SIGN_TAG_CORRUPTION={s17['sign_tag_corruptions']}` | `SIGN_VERTICAL_COLUMN={s17['sign_vertical_columns']}` | `EMPTY_BRACE_PREFIX={s17['empty_brace_prefix_hits']}` | `PAREN_STRIP_ISSUES={s17['paren_strip_issues']}` (synth=`{s17['synth_paren_failures']}`)",
        ])
        for lbl, exs in [
            ("Uciekające wektory (`\\ p[1-9]` / raw coords)", s17.get("vector_escape_examples") or []),
            ("SIGN_IDEMPOTENCE_FAILURE", s17.get("idem_examples") or []),
            ("SIGN_TAG_CORRUPTION", s17.get("tag_corr_examples") or []),
            ("SIGN_VERTICAL_COLUMN", s17.get("vertical_examples") or []),
            ("EMPTY_BRACE_PREFIX (`{}{...}`)", s17.get("empty_brace_examples") or []),
            ("PAREN_STRIP_ISSUES", s17.get("paren_examples") or []),
        ]:
            if exs:
                lines.extend(["", f"### {lbl}", ""])
                for ex in exs[:15]:
                    lines.append(f"- `{_md_esc(json.dumps(ex, ensure_ascii=False)[:260])}`")

    # S18
    s18 = probes.get("S18") or {}
    lines.extend(["", "## S18 — `TELEMETRY_REPLAY` (wszystkie odcinki produkcyjne na `7f214c8`)", ""])
    if s18.get("skipped"):
        lines.append("*(Pominięta)*")
    else:
        t = s18["totals"]
        lines.extend([
            f"- **Podsumowanie (`{s18['episodes_replayed']}` odcinków):** `RED={t['red_flags']}`, `AMBER={t['amber_flags']}`, `gloss_changed={t['glossary_changed']}` (**`degradations={t['glossary_degradations']}`**), średnia selekcja F2=`{t['avg_f2_selected_pct']}%`, eskalacja zweryfikowanych konfliktów płci=**`{t['verified_gender_mismatches_escalated']}/{t['verified_gender_mismatches_total']}`**, zmiany `StyleMatrix` (`SIGN->DLG={t['style_flips_sign_to_dlg']}`, `DLG->SIGN={t['style_flips_dlg_to_sign']}`), kapitalizacja (`caught={t['cap_caught']}`, **`FP={t['cap_fp']}`**)",
            "",
            "| Odcinek | E1 | RED | AMB | maxCPS | maxCPL | 1P cov | 2P cov | Gloss (deg) | F2 % | Gender F2 | SIGN->DLG | DLG->SIGN | Cap (FP) |",
            "|---|:---:|---:|---:|---:|---:|---:|---:|---:|---:|:---:|---:|---:|---:|",
        ])
        for row in s18.get("episodes") or []:
            lines.append(
                f"| `{_md_esc(row['episode'])}` | `{row['e1_status']}` | {row['red']} | {row['amber']} | "
                f"{row['max_cps']:.1f} | {row['max_cpl']} | {row['cov_1p_pct']:.1f}% | {row['cov_2p_pct']:.1f}% | "
                f"{row['gloss_changed']} ({row['gloss_degradations']}) | {row['f2_selected_pct']:.1f}% | "
                f"{row['gender_mismatches_escalated']} | {row['style_sign_to_dlg']} | {row['style_dlg_to_sign']} | "
                f"{row['cap_caught']} ({row['cap_fp']}) |"
            )

    # S19
    s19 = probes.get("S19") or {}
    lines.extend(["", "## S19 — `DISCOURSE_TELEMETRY_AUDIT` (Standard 15.0 / Faza U)", ""])
    if s19.get("skipped"):
        lines.append("*(Pominięta)*")
    else:
        lines.extend([
            f"- **Zakres audytu (`0,00 PLN`, read-only):** `{s19['prod_episodes_audited']}` odcinków produkcyjnych (`{s19['prod_events_audited']}` zdarzeń), `{s19['bibles_audited']}` biblii, `{s19['corpus_named_episodes_audited']}` odcinków z nazwanymi aktorami z `E:\\` (`{s19['corpus_named_events_audited']}` zdarzeń), `{s19['linter_rules_audited']}` reguł `FIXED_REPLACEMENTS`",
            f"- **`self_target_bugs`:** **`{s19['self_target_bugs']}`** | **`honorific_vocative_misses`:** **`{s19['honorific_vocative_misses']}`** | **`third_person_false_vocatives`:** **`{s19['third_person_false_vocatives']}`**",
            f"- **`unsplit_vocative_pivots`:** **`{s19['unsplit_vocative_pivots']}`** (zweryfikowane realne rozcięcia `SubTurn`: **`{s19['verified_real_pivots_count']}`**) | **`poufny_tv_contradictions`:** **`{s19['poufny_tv_contradictions']}`**",
            f"- **`linter_gender_injectors`:** **`{s19['linter_gender_injectors']}`** | **`bible_p0_heuristic_fabrications`:** **`{s19['bible_p0_heuristic_fabrications']}`**",
        ])
        if s19.get("verified_real_pivots"):
            lines.extend(["", "### Zweryfikowane realne rozcięcia `SubTurn` po nowym wołaczu", ""])
            for pv in s19["verified_real_pivots"][:80]:
                cont_txt = ""
                if pv.get("continuations"):
                    c_parts = [f"#{c['line_idx']}->{c['target']}({c['gender']},lock={c['lock']})" for c in pv["continuations"]]
                    cont_txt = " | cont: " + ", ".join(c_parts)
                lines.append(
                    f"- `[{_md_esc(pv['episode'])} #{pv['line_idx']}]` `{_md_esc(pv['speaker'])}` "
                    f"(`{_md_esc(pv['prev_target'])}` -> **`{_md_esc(pv['new_target'])}`** `{pv['new_gender']}`, `lock={pv['vocative_lock']}`): "
                    f"`{_md_esc(pv['text'])}`{cont_txt}"
                )
        for lbl, exs in [
            ("self_target_bugs", s19.get("self_target_examples") or []),
            ("honorific_vocative_misses", s19.get("honorific_miss_examples") or []),
            ("third_person_false_vocatives", s19.get("third_person_fp_examples") or []),
            ("unsplit_vocative_pivots", s19.get("unsplit_pivot_examples") or []),
            ("poufny_tv_contradictions", s19.get("poufny_tv_examples") or []),
            ("linter_gender_injectors", s19.get("linter_injector_examples") or []),
            ("bible_p0_heuristic_fabrications", s19.get("bible_p0_examples") or []),
        ]:
            if exs:
                lines.extend(["", f"### Anomalie S19: `{lbl}`", ""])
                for ex in exs[:15]:
                    lines.append(f"- `{_md_esc(json.dumps(ex, ensure_ascii=False)[:260])}`")

    # Final Phase B3 Prioritization Table
    lines.extend([
        "",
        "## Końcowa Tabela Priorytetyzacji na Fazę B3 (wyłącznie realne klasy pełnodziedzinowe)",
        "",
        "| Priorytet | Status | Sonda | Moduł docelowy | Klasa błędu | Metryka | Rekomendacja pełnodziedzinowa |",
        "|:---:|---|---|---|---|---|---|",
    ])
    if b3_items:
        for it in b3_items:
            lines.append(
                f"| **{it['priority']}** | `{it['lock_status']}` | `{it['source_probe']}` | "
                f"`{_md_esc(it['target_module'])}` | `{_md_esc(it['rule_class'])}` | "
                f"{_md_esc(it['metric_summary'])} | {_md_esc(it['recommendation'])} |"
            )
    else:
        lines.append("| — | — | — | — | Brak anomalii | 100% PASS | Brak zaległości na Fazę B3 |")

    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------------------
# Main Orchestrator
# ---------------------------------------------------------------------------


def run_phase_s_probes(
    index_path: Optional[Path] = None,
    extracted_dir: Optional[Path] = None,
    corpus_dir: Optional[Path] = None,
    bibles_dir: Optional[Path] = None,
    canon_dir: Optional[Path] = None,
    out_dir: Optional[Path] = None,
    probes: Optional[Sequence[int]] = None,
    limit_episodes: int = 0,
    min_iou: float = 0.70,
    min_actor_freq: int = 3,
    max_examples: int = 20,
    progress_every: int = 250,
) -> Dict[str, Any]:
    """Executes selected Phase S probes (S9-S18) strictly offline & read-only, writing MD/JSON to out_dir."""
    t0 = time.monotonic()
    active_probes = sorted(set(probes) if probes is not None else set(ALL_PHASE_S_PROBES))
    active_set = set(active_probes)

    prev_cb = md.ExternalGenderResolver._CIRCUIT_OPEN
    md.ExternalGenderResolver._CIRCUIT_OPEN = True
    try:
        bibles_p = Path(bibles_dir) if bibles_dir else (_REPO_ROOT / "series_memory")
        canon_p = Path(canon_dir) if canon_dir else (_REPO_ROOT / "manga_canon")
        corpus_p = Path(corpus_dir) if corpus_dir else (_REPO_ROOT / "Artefakty" / "Tłumaczenia")
        index_p = Path(index_path) if index_path else None
        extracted_p = Path(extracted_dir) if extracted_dir else None

        # 1. Load local bibles & production episodes once
        local_bibles = _load_all_local_bibles(bibles_p) if (active_set & {9, 14, 16, 18, 19}) else []
        prod_episodes = _load_production_episodes(corpus_p, local_bibles) if (active_set & {9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19}) else []

        # 2. Initialize streaming probes
        s9_probe: Optional[ProbeS9GlossaryInflection] = None
        if 9 in active_set:
            harvested: List[Dict[str, str]] = []
            for b in local_bibles:
                harvested.extend(b.multiword_glossary)
            harvested.extend(_load_manga_canon_multiword_glossary(canon_p))
            for ep in prod_episodes:
                for k, v in ep.locked_glossary.items():
                    if k and v and not re.search(r"[/;]", v) and len(v.split()) in (2, 3):
                        harvested.append({"term_en": k, "translation_pl": v, "source": f"{ep.series_slug}/{ep.ep_tag}"})
            s9_probe = ProbeS9GlossaryInflection(harvested, max_examples=max_examples)
            s9_probe.run_synthetic_matrix()

        s11_probe = ProbeS11StyleSpokenVsSign(max_examples=max_examples) if 11 in active_set else None
        s12_probe = ProbeS12CapitalizationPauseEllipsis(max_examples=max_examples) if 12 in active_set else None
        if s12_probe is not None:
            s12_probe.run_synthetic_controls()

        s13_probe = ProbeS13NumberOmission(max_examples=max(30, max_examples)) if 13 in active_set else None
        if s13_probe is not None:
            s13_probe.run_synthetic_matrix()

        s14_probe = ProbeS14TvHonorificRelations(max_examples=max_examples) if 14 in active_set else None
        if s14_probe is not None:
            s14_probe.run_synthetic_and_bibles(local_bibles)

        s15_probe = ProbeS15TwoPBlindPolylogue(max_examples=max_examples) if 15 in active_set else None
        s17_probe = ProbeS17SignFormatterVectors(max_unique_signs=150000, max_examples=max_examples) if 17 in active_set else None
        if s17_probe is not None:
            s17_probe.run_synthetic_checks()
        s19_probe = ProbeS19DiscourseTelemetryAudit(max_examples=max_examples) if 19 in active_set else None
        if s19_probe is not None:
            s19_probe.run_synthetic_and_static_checks(local_bibles)

        # 3. Pass over all local production episodes (Artefakty/Tłumaczenia)
        e1_results_by_ep: Dict[str, Dict[str, Any]] = {}
        for ep in prod_episodes:
            ep_key = f"{ep.series_slug}/{ep.ep_tag}"
            if (15 in active_set) or (18 in active_set):
                e1_results_by_ep[ep_key] = e1_gate.evaluate_episode_e1(ep.events_path, ep.pl_path, ep.en_path)
            if s9_probe is not None:
                s9_probe.check_production_episode(ep)
            if s11_probe is not None:
                if ep.subs_en is not None:
                    s11_probe.scan_subs(ep.subs_en, f"prod:{ep_key}:en", ep.series_slug)
                if ep.subs_pl is not None:
                    s11_probe.scan_subs(ep.subs_pl, f"prod:{ep_key}:pl", ep.series_slug)
            if s14_probe is not None:
                s14_probe.evaluate_production_episode(ep)
            if s15_probe is not None:
                s15_probe.evaluate_production_episode(ep, e1_results_by_ep[ep_key])
            if s19_probe is not None:
                s19_probe.evaluate_production_episode(ep)

            if ep.subs_pl is not None and ep.subs_en is not None and (active_set & {12, 13, 17}):
                rep_pl_e = analyze_subtitles(ep.subs_pl)
                rep_en_e = analyze_subtitles(ep.subs_en)
                pl_dlgs: List[pysubs2.SSAEvent] = []
                en_dlgs: List[pysubs2.SSAEvent] = []
                pl_signs: List[pysubs2.SSAEvent] = []
                en_signs: List[pysubs2.SSAEvent] = []
                for idx_p, ev_p in enumerate(ep.subs_pl.events):
                    if ev_p.is_comment:
                        continue
                    if s17_probe is not None and s17_probe.inspect_event_vector(ev_p.text or "", ep.series_slug, ep.ep_tag):
                        continue
                    if rep_pl_e.is_screen_sign(idx_p):
                        pl_signs.append(ev_p)
                    elif rep_pl_e.is_dialogue(idx_p):
                        pl_dlgs.append(ev_p)
                for idx_e, ev_e in enumerate(ep.subs_en.events):
                    if ev_e.is_comment or is_ass_vector_drawing(ev_e.text or ""):
                        continue
                    if rep_en_e.is_screen_sign(idx_e):
                        en_signs.append(ev_e)
                    elif rep_en_e.is_dialogue(idx_e):
                        en_dlgs.append(ev_e)

                if s12_probe is not None or s13_probe is not None:
                    seq_for_s12: List[Dict[str, Any]] = []
                    for pev, eev in _align_en_pl_dialogues(pl_dlgs, en_dlgs, tol_ms=500):
                        en_p = e1_gate._pure_onscreen_text(_HTML_TAG_RE.sub("", eev.text or ""))
                        pl_p = e1_gate._pure_onscreen_text(_HTML_TAG_RE.sub("", pev.text or ""))
                        if s13_probe is not None:
                            s13_probe.check_pair(en_p, pl_p, f"prod:{ep_key}", ep.series_slug, is_prod=True)
                        if s12_probe is not None:
                            seq_for_s12.append({
                                "start_ms": pev.start,
                                "end_ms": pev.end,
                                "style": pev.style or "Default",
                                "speaker": (pev.name or eev.name or "").strip(),
                                "en": eev.text or "",
                                "pl": pev.text or "",
                                "is_internal_monologue": "italic" in (pev.style or "").lower(),
                            })
                    if s12_probe is not None and seq_for_s12:
                        s12_probe.evaluate_sequence(seq_for_s12, f"prod:{ep_key}")

                if s17_probe is not None and pl_signs:
                    en_by_pl = {id(pev): eev.text or "" for pev, eev in _align_en_pl_dialogues(pl_signs, en_signs, tol_ms=500)}
                    for pev_s in pl_signs:
                        s17_probe.add_sign(pev_s.text or "", ep.series_slug, ep.ep_tag, en_hint=en_by_pl.get(id(pev_s), ""))

        # 4. Single streaming pass over E:\corpus_analysis\
        need_corpus = bool(index_p and index_p.exists() and (active_set & {9, 11, 12, 13, 14, 15, 16, 17, 19}))
        need_en_pairs = bool(active_set & {9, 11, 12, 13, 15, 17, 19})

        corpus_episodes_pl = 0
        corpus_episodes_en_pl = 0
        corpus_aligned_pairs = 0
        corpus_dialogue_lines_pl = 0
        corpus_series_set: Set[str] = set()
        corpus_actor_freq: Counter[str] = Counter()

        if need_corpus and index_p is not None:
            extracted_map = _load_extracted_map(extracted_p) if (extracted_p and extracted_p.exists()) else {}
            total_expected = 0
            try:
                with index_p.open("r", encoding="utf-8", errors="replace") as f_cnt:
                    for raw_l in f_cnt:
                        if raw_l.strip():
                            total_expected += 1
            except Exception:
                total_expected = 0
            if limit_episodes and limit_episodes > 0:
                total_expected = min(total_expected, limit_episodes) if total_expected else limit_episodes

            seen_pl_paths: Set[str] = set()
            with warnings.catch_warnings():
                warnings.simplefilter("ignore", SubtitleAttributeWarning)
                with index_p.open("r", encoding="utf-8", errors="replace") as fh:
                    for raw_line in fh:
                        if limit_episodes and limit_episodes > 0 and corpus_episodes_pl >= limit_episodes:
                            break
                        s = raw_line.strip()
                        if not s:
                            continue
                        try:
                            rec = json.loads(s)
                        except Exception:
                            continue
                        pl_path, en_path = _resolve_episode_sub_paths(rec, extracted_map)
                        if pl_path is None:
                            continue
                        norm_k = os.path.normcase(os.path.normpath(str(pl_path)))
                        if norm_k in seen_pl_paths:
                            continue
                        seen_pl_paths.add(norm_k)

                        subs_pl, _, pl_err = load_subtitles_with_fallback(pl_path)
                        if subs_pl is None or pl_err:
                            continue

                        corpus_episodes_pl += 1
                        series_folder = str(rec.get("series_folder") or pl_path.parent.name or "_unknown")
                        episode_id = str(rec.get("episode_id") or pl_path.stem)
                        corpus_series_set.add(series_folder)

                        report_pl = StyleMatrixReport(subs_pl)
                        if s11_probe is not None:
                            s11_probe.scan_subs(subs_pl, f"{series_folder}:{episode_id}:pl", series_folder)

                        pl_dialogue_events: List[pysubs2.SSAEvent] = []
                        pl_sign_events: List[pysubs2.SSAEvent] = []
                        for idx_p, ev in enumerate(subs_pl.events):
                            if ev.is_comment:
                                continue
                            raw_t = ev.text or ""
                            if s17_probe is not None:
                                if s17_probe.inspect_event_vector(raw_t, series_folder, episode_id):
                                    continue
                            elif is_ass_vector_drawing(raw_t):
                                continue

                            if report_pl.is_screen_sign(idx_p):
                                if s17_probe is not None and not e1_gate._is_song_event(ev, None):
                                    pl_sign_events.append(ev)
                                continue
                            if not report_pl.is_dialogue(idx_p):
                                continue

                            pl_dialogue_events.append(ev)
                            corpus_dialogue_lines_pl += 1

                            if s14_probe is not None:
                                pl_p_fast = _strip_ass_and_html(raw_t)
                                s14_probe.check_corpus_pl_line(pl_p_fast, series_folder, episode_id)

                            if 16 in active_set:
                                raw_act = str(ev.name or "").strip()
                                if raw_act:
                                    norm_a = normalize_actor_name_for_declension(raw_act)
                                    if norm_a:
                                        corpus_actor_freq[norm_a] += 1

                        # EN-PL paired pass
                        en_sign_hint_by_pl: Dict[int, str] = {}
                        if need_en_pairs and en_path is not None and en_path.exists():
                            subs_en, _, en_err = load_subtitles_with_fallback(en_path)
                            if subs_en is not None and not en_err:
                                corpus_episodes_en_pl += 1
                                report_en = StyleMatrixReport(subs_en)
                                if s11_probe is not None:
                                    s11_probe.scan_subs(subs_en, f"{series_folder}:{episode_id}:en", series_folder)
                                if s19_probe is not None:
                                    _ep_b = _match_bible_for_series(series_folder, local_bibles) if local_bibles else None
                                    s19_probe.check_corpus_en_episode(subs_en, report_en, series_folder, episode_id, matched_bible=_ep_b)

                                en_dialogue_events: List[pysubs2.SSAEvent] = []
                                en_sign_events: List[pysubs2.SSAEvent] = []
                                for e_idx, eev in enumerate(subs_en.events):
                                    if eev.is_comment or is_ass_vector_drawing(eev.text or ""):
                                        continue
                                    if report_en.is_screen_sign(e_idx):
                                        if s17_probe is not None:
                                            en_sign_events.append(eev)
                                        continue
                                    if report_en.is_dialogue(e_idx):
                                        en_dialogue_events.append(eev)

                                if s17_probe is not None and pl_sign_events and en_sign_events:
                                    for pev_s, eev_s in _align_en_pl_dialogues(pl_sign_events, en_sign_events, tol_ms=500):
                                        if compute_temporal_iou(pev_s, eev_s) >= min_iou:
                                            en_sign_hint_by_pl[id(pev_s)] = eev_s.text or ""

                                seq_s12_ep: List[Dict[str, Any]] = []
                                for pev, eev in _align_en_pl_dialogues(pl_dialogue_events, en_dialogue_events, tol_ms=500):
                                    iou = compute_temporal_iou(pev, eev)
                                    if iou < min_iou:
                                        continue
                                    corpus_aligned_pairs += 1
                                    pl_raw_t = pev.text or ""
                                    pl_no_tags = _ASS_TAG_RE.sub("", pl_raw_t)
                                    en_pure = e1_gate._pure_onscreen_text(_HTML_TAG_RE.sub("", eev.text or ""))
                                    pl_pure = e1_gate._pure_onscreen_text(_HTML_TAG_RE.sub("", pl_raw_t))

                                    if s9_probe is not None:
                                        s9_probe.check_corpus_pair(en_pure, pl_raw_t, series_folder, episode_id)
                                    if s13_probe is not None:
                                        s13_probe.check_pair(en_pure, pl_pure, f"{series_folder}:{episode_id}", series_folder, is_prod=False)
                                    if s15_probe is not None:
                                        s15_probe.check_corpus_en_pl_pair(en_pure, pl_no_tags, series_folder, episode_id)
                                    if s12_probe is not None:
                                        seq_s12_ep.append({
                                            "start_ms": pev.start,
                                            "end_ms": pev.end,
                                            "style": pev.style or "Default",
                                            "speaker": (pev.name or eev.name or "").strip(),
                                            "en": eev.text or "",
                                            "pl": pl_raw_t,
                                            "is_internal_monologue": "italic" in (pev.style or "").lower(),
                                        })
                                if s12_probe is not None and seq_s12_ep:
                                    s12_probe.evaluate_sequence(seq_s12_ep, f"{series_folder}:{episode_id}")

                        if s17_probe is not None and pl_sign_events:
                            for pev_s in pl_sign_events:
                                s17_probe.add_sign(pev_s.text or "", series_folder, episode_id, en_hint=en_sign_hint_by_pl.get(id(pev_s), ""))

                        if progress_every > 0 and corpus_episodes_pl % progress_every == 0:
                            el_s = time.monotonic() - t0
                            denom = max(corpus_episodes_pl, total_expected)
                            pct_v = (100.0 * corpus_episodes_pl / denom) if denom > 0 else 100.0
                            eta_s = (el_s / corpus_episodes_pl) * max(0, denom - corpus_episodes_pl)
                            u_signs = len(s17_probe.unique_signs) if s17_probe is not None else 0
                            print(
                                f"[PHASE-S PROGRESS] {corpus_episodes_pl}/{denom} ({pct_v:.1f}%) | elapsed={el_s:.0f}s | "
                                f"eta={eta_s:.0f}s | pairs={corpus_aligned_pairs} | uniq_signs={u_signs}",
                                flush=True,
                            )

        # 5. Finalize post-pass probes
        if s17_probe is not None:
            s17_probe.finalize_sign_stress()

        probes_out: Dict[str, Any] = {}
        probes_out["S9"] = s9_probe.to_dict() if s9_probe is not None else {"skipped": True}
        probes_out["S10"] = run_probe_s10_f2_selection_gender(prod_episodes, max_examples=max_examples) if 10 in active_set else {"skipped": True}
        probes_out["S11"] = s11_probe.to_dict() if s11_probe is not None else {"skipped": True}
        probes_out["S12"] = s12_probe.to_dict() if s12_probe is not None else {"skipped": True}
        probes_out["S13"] = s13_probe.to_dict() if s13_probe is not None else {"skipped": True}
        probes_out["S14"] = s14_probe.to_dict() if s14_probe is not None else {"skipped": True}
        probes_out["S15"] = s15_probe.to_dict() if s15_probe is not None else {"skipped": True}
        probes_out["S16"] = (
            run_probe_s16_alias_relations_bible(
                bibles_p, local_bibles, prod_episodes, corpus_actor_freq,
                min_actor_freq=min_actor_freq, max_examples=max_examples,
            )
            if 16 in active_set
            else {"skipped": True}
        )
        probes_out["S17"] = s17_probe.to_dict() if s17_probe is not None else {"skipped": True}
        probes_out["S18"] = run_probe_s18_telemetry_replay(prod_episodes, e1_results_by_ep) if 18 in active_set else {"skipped": True}
        probes_out["S19"] = s19_probe.to_dict() if s19_probe is not None else {"skipped": True}

        b3_priorities = build_phase_b3_prioritization(probes_out)
        elapsed_s = round(time.monotonic() - t0, 2)

        findings: Dict[str, Any] = {
            "generated_at_utc": datetime.now(timezone.utc).isoformat(),
            "config": {
                "index_path": str(index_p) if index_p else "",
                "extracted_dir": str(extracted_p) if extracted_p else "",
                "corpus_dir": str(corpus_p),
                "bibles_dir": str(bibles_p),
                "probes": active_probes,
                "limit_episodes": int(limit_episodes),
                "pair_min_iou": float(min_iou),
                "min_actor_freq": int(min_actor_freq),
            },
            "summary": {
                "corpus_episodes_pl": corpus_episodes_pl,
                "corpus_unique_series": len(corpus_series_set),
                "corpus_episodes_en_pl_pairs": corpus_episodes_en_pl,
                "corpus_aligned_dialogue_pairs": corpus_aligned_pairs,
                "corpus_dialogue_lines_pl": corpus_dialogue_lines_pl,
                "corpus_unique_signs": len(s17_probe.unique_signs) if s17_probe is not None else 0,
                "production_episodes": len(prod_episodes),
                "local_bibles_loaded": len(local_bibles),
                "elapsed_seconds": elapsed_s,
                "api_cost_pln": 0.0,
            },
            "probes": probes_out,
            "phase_b3_prioritization": b3_priorities,
        }

        if out_dir is not None:
            out_p = Path(out_dir)
            out_p.mkdir(parents=True, exist_ok=True)
            json_path = out_p / "sondy_9_18_findings.json"
            md_path = out_p / "raport_sond_9_18.md"
            json_path.write_text(json.dumps(findings, ensure_ascii=False, indent=2), encoding="utf-8")
            md_path.write_text(render_phase_s_markdown_report(findings), encoding="utf-8")
            findings["output_files"] = {"json": str(json_path), "report": str(md_path)}

        return findings
    finally:
        md.ExternalGenderResolver._CIRCUIT_OPEN = prev_cb


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="Phase S (Probes S9-S18): Offline corpus + telemetry + bible auditor (0.00 PLN, read-only)."
    )
    parser.add_argument("--index", type=str, default=r"E:\corpus_analysis\corpus_index.jsonl", help="Path to corpus_index.jsonl")
    parser.add_argument("--extracted-dir", type=str, default=r"E:\corpus_analysis\extracted", help="Path to extracted subtitle directory")
    parser.add_argument("--corpus-dir", type=str, default=r"Artefakty\Tłumaczenia", help="Path to local production episodes directory")
    parser.add_argument("--bibles-dir", type=str, default="series_memory", help="Path to local series_memory directory")
    parser.add_argument("--canon-dir", type=str, default="manga_canon", help="Path to local manga_canon directory")
    parser.add_argument("--out-dir", type=str, default=r"E:\corpus_analysis", help="Output directory for JSON and Markdown reports")
    parser.add_argument("--probes", type=str, default="all", help="Comma-separated probe numbers (9..19) or 'all'")
    parser.add_argument("--limit-episodes", type=int, default=0, help="Optional max episodes from E:\\ index for smoke tests (0=all)")
    parser.add_argument("--min-iou", type=float, default=0.70, help="Minimum temporal IoU for EN-PL pair alignment")
    parser.add_argument("--min-actor-freq", type=int, default=3, help="Minimum frequency for corpus actor names in S16")
    args = parser.parse_args(argv)

    active_probes = parse_probes_arg(args.probes)
    findings = run_phase_s_probes(
        index_path=Path(args.index) if args.index else None,
        extracted_dir=Path(args.extracted_dir) if args.extracted_dir else None,
        corpus_dir=Path(args.corpus_dir) if args.corpus_dir else None,
        bibles_dir=Path(args.bibles_dir) if args.bibles_dir else None,
        canon_dir=Path(args.canon_dir) if args.canon_dir else None,
        out_dir=Path(args.out_dir) if args.out_dir else None,
        probes=active_probes,
        limit_episodes=int(args.limit_episodes or 0),
        min_iou=float(args.min_iou),
        min_actor_freq=int(args.min_actor_freq),
    )

    smry = findings["summary"]
    statuses = " | ".join(
        f"S{p}={findings['probes'][f'S{p}'].get('status', 'SKIP')}"
        for p in active_probes
    )
    print(
        f"[PHASE-S COMPLETE] E_eps={smry['corpus_episodes_pl']} | pairs={smry['corpus_aligned_dialogue_pairs']} | "
        f"prod_eps={smry['production_episodes']} | bibles={smry['local_bibles_loaded']} | "
        f"elapsed={smry['elapsed_seconds']}s | B3_items={len(findings['phase_b3_prioritization'])}",
        flush=True,
    )
    print(f"  statuses: {statuses}", flush=True)
    out_files = findings.get("output_files") or {}
    if out_files:
        print(f"  json:   {out_files.get('json')}", flush=True)
        print(f"  report: {out_files.get('report')}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

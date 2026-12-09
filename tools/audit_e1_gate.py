"""Offline deterministic E1 diagnostic gate for AVT episodes (0.00 PLN, Z1-pure)."""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple, Union

import pysubs2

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

_MASC_NOUN_LEM_EXCEPTIONS = frozenset(
    {
        "ciałem",
        "dziełem",
        "szkłem",
        "masłem",
        "czołem",
        "kołem",
        "złem",
        "tłem",
        "pyłem",
        "tyłem",
        "światłem",
        "piekłem",
        "hasłem",
        "godłem",
        "orłem",
        "posłem",
        "osłem",
        "węzłem",
        "żądłem",
        "siodłem",
        "skrzydłem",
        "krzesłem",
        "gardłem",
        "pędzlem",
        "działem",
        "diabłem",
        "kozłem",
        "węgłem",
        "mydłem",
        "źdźbłem",
        "ciepłem",
        "bydłem",
        "mydełem",
        "nabiałem",
        "udziałem",
        "współudziałem",
        "oddziałem",
        "podziałem",
        "rozdziałem",
        "przedziałem",
        "materiałem",
        "potencjałem",
        "kapitałem",
        "kanałem",
        "kryształem",
        "arsenałem",
        "rytuałem",
        "sygnałem",
        "oryginałem",
        "trybunałem",
        "ideałem",
        "finałem",
        "półfinałem",
        "ćwierćfinałem",
        "generałem",
        "admirałem",
        "kardynałem",
        "kaprałem",
        "strzałem",
        "wystrzałem",
        "postrzałem",
        "przestrzałem",
        "zapałem",
        "upałem",
        "szałem",
        "nawałem",
        "kawałem",
        "wałem",
        "cwałem",
        "banałem",
        "opałem",
        "aniołem",
        "archaniołem",
        "kościołem",
        "stołem",
        "wołem",
        "mozołem",
        "żywiołem",
        "gruczołem",
        "ogółem",
        "szczegółem",
        "dołem",
        "mułem",
        "tytułem",
        "artykułem",
    }
)

_INST_PREP_BEFORE_LEM_NOUN_RE = re.compile(
    r"(?:^|(?<!\w))(?:z|ze|za|nad|nade|pod|pode|przed|przede|między|pomiędzy|poza)\s+$",
    re.IGNORECASE,
)

_FEM_1P_RE = re.compile(
    r"\b([a-ząćęłńóśźż]{2,}(?:łam|łabym|łyśmy))\b",
    re.IGNORECASE,
)
_MASC_1P_RE = re.compile(
    r"\b([a-ząćęłńóśźż]{2,}(?:łem|łbym))\b",
    re.IGNORECASE,
)

# Detector #1 (OBS-34): Title / honorific / oblique adjective directly preceding capitalized title nominative.
_DOUBLE_TITLE_FIRST = (
    r"(?:Małżonk[aąięe]|pani|lady|lord(?:a|owi|em|zie)?|młod[aą]|starsz[aą]|"
    r"księżniczk[aąię]|królow[aąej]|generał[aem]?|cesarzow[aąej]|nałożnic[aąęyi])"
)
_DOUBLE_TITLE_SECOND = (
    r"(?:Małżonka|Księżniczka|Król|Królowa|Cesarz|Cesarzowa|Generał|Lord|"
    r"Mistrz|Mistrzyni|Kapłanka|Bogini|Bóg|Sierżant|Profesor|Doktor)"
)
_DOUBLE_OR_BROKEN_TITLE_RE = re.compile(
    rf"(?i:{_DOUBLE_TITLE_FIRST})\s+{_DOUBLE_TITLE_SECOND}\b"
)

_BAD_ELLIPSIS_RE = re.compile(r"(?<!\.)\.\.(?!\.)|\.\.\.\.+")
_ORPHAN_BREAK_RE = re.compile(r"(?:^|\s)[wziaouWZIAOU]\s*\\N")
_NONHUMAN_1P2P_RE = re.compile(
    r"\b[a-ząćęłńóśźż]{2,}(?:łem|łam|łeś|łaś|łbym|łabym|łyśmy|liśmy)\b",
    re.IGNORECASE,
)
_POLISH_SENTENCE_END_ABBREV_RE = re.compile(
    r"\b(?:np|prof|dr|mgr|inż|itd|itp|tj|tzn|ok|tys|mln|mld|godz|min|sek|ul|al|pl|św|cdn|ws|ds|nr)\.$",
    re.IGNORECASE,
)
_GENERIC_CONTINUITY_ACTORS = frozenset({"", "unknown", "/", "postać", "postac", "narrator", "none", "text"})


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


def _is_sign_or_song_event(ev: pysubs2.SSAEvent, le_entry: Optional[Dict[str, Any]]) -> bool:
    if le_entry is not None:
        if le_entry.get("is_sign") or le_entry.get("is_song"):
            return True
        if "is_sign" in le_entry or "is_song" in le_entry:
            return False
    style_low = (getattr(ev, "style", "") or "").lower()
    if any(k in style_low for k in ("sign", "title", "caption", "op", "ed", "song", "karaoke", "lyric", "screen")):
        return True
    raw = ev.text or ""
    if re.search(r"\\(?:pos|move|clip|iclip|org|fad|t)\(", raw) or "\\p1" in raw:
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

    initialized_hydrogen = False
    flash_batches: List[Tuple[str, Any, str]] = []
    profiler_genders: Dict[str, Tuple[str, str]] = {}
    bible_genders: Dict[str, Tuple[str, str]] = {}
    bible_records: Dict[str, Dict[str, Any]] = {}
    bible_alias_p0_gender: Dict[str, str] = {}
    anonymous_ratio: Optional[float] = None
    cli_init_subs_file: str = ""
    g2_srt_dups_merged: int = 0
    f0_by_batch_local: Dict[Tuple[Any, str], float] = {}
    line_evolutions: Dict[int, Dict[str, Any]] = {}

    for rec in events:
        stage = rec.get("stage", "")
        payload = rec.get("payload") or {}
        if stage == "cli_init":
            paths_p = payload.get("paths") or {}
            cli_args_p = payload.get("cli_args") or {}
            cli_init_subs_file = str(paths_p.get("subs_file") or cli_args_p.get("subs_path") or "")
            models_dict = payload.get("models") or {}
            model_vals = " ".join(str(v).lower() for v in models_dict.values()) if isinstance(models_dict, dict) else str(models_dict).lower()
            if "hydrogen" in model_vals or "gemini-4-hydrogen" in model_vals:
                initialized_hydrogen = True
        elif stage in ("ingestion", "g2_srt"):
            if payload.get("srt_dups_merged"):
                try:
                    g2_srt_dups_merged = max(g2_srt_dups_merged, int(payload.get("srt_dups_merged") or 0))
                except (TypeError, ValueError):
                    pass
        elif stage in ("phase1_batch", "phase2_verifier"):
            tu = payload.get("token_usage") or {}
            model_name = str(tu.get("model") or payload.get("model") or "").strip()
            if model_name:
                if "hydrogen" in model_name.lower():
                    initialized_hydrogen = True
                if "flash" in model_name.lower():
                    flash_batches.append((stage, payload.get("batch_id", rec.get("batch_id")), model_name))
        elif stage == "profile_prepass":
            dossiers = (payload.get("profile") or {}).get("character_dossiers") or []
            for item in dossiers:
                if not isinstance(item, dict):
                    continue
                name = str(item.get("name") or "").strip()
                gen = str(item.get("gender") or "").strip().upper()
                if name and gen in ("MALE", "FEMALE"):
                    profiler_genders[name.lower()] = (name, gen)
        elif stage == "series_bible":
            reg = payload.get("character_registry") or {}
            if isinstance(reg, dict):
                for char_name, char_data in reg.items():
                    if not isinstance(char_data, dict):
                        continue
                    cname = str(char_name).strip()
                    gen = str(char_data.get("gender") or "").strip().upper()
                    bible_records[cname.lower()] = char_data
                    is_p0_rec = (char_data.get("priority") == "P0") or bool(char_data.get("has_verified_gender"))
                    if cname and gen in ("MALE", "FEMALE"):
                        bible_genders[cname.lower()] = (cname, gen)
                        if is_p0_rec:
                            bible_alias_p0_gender[cname.lower()] = gen
                            for al in char_data.get("aliases") or []:
                                al_str = str(al).strip().lower()
                                if al_str:
                                    bible_alias_p0_gender[al_str] = gen
        elif stage == "scene_discourse":
            sd_sum = payload.get("episode_scene_genders_summary") or {}
            if "anonymous_ratio" in sd_sum and sd_sum["anonymous_ratio"] is not None:
                anonymous_ratio = float(sd_sum["anonymous_ratio"])
        elif stage == "acoustics_whisper":
            bid = payload.get("batch_id", rec.get("batch_id"))
            speaker_tags = (payload.get("f0_metrics") or {}).get("speaker_tags") or {}
            if isinstance(speaker_tags, dict):
                for loc_id, tag_val in speaker_tags.items():
                    hz = _extract_f0_hz(str(tag_val))
                    if hz is not None:
                        f0_by_batch_local[(bid, str(loc_id))] = hz
        elif stage == "line_evolution":
            lid = payload.get("line_id", rec.get("line_id"))
            if lid is not None:
                try:
                    line_evolutions[int(lid)] = payload
                except (TypeError, ValueError):
                    pass

    dropped_clutter_count = 0
    for le in line_evolutions.values():
        if not bool(le.get("is_sign")) and not bool(le.get("is_song")):
            orig_en_txt = str(le.get("en_text") or "")
            tr_pl_txt = str(le.get("linter_pl") or le.get("phase2_pl") or le.get("phase1_pl") or "")
            if _is_isolated_paralinguistic_clutter(orig_en_txt, tr_pl_txt, is_sign=False):
                dropped_clutter_count += 1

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
    is_count_ok = len(pl_dialogues) in valid_expected_counts
    if not is_count_ok:
        red_flags.append(
            {
                "code": "LINE_COUNT_MISMATCH",
                "line_id": None,
                "ass_idx": None,
                "snippet": f"PL={len(pl_dialogues)} vs EN={len(en_dialogues)} (clutter_dropped={dropped_clutter_count}, srt_split={srt_split_extra})",
                "detail": (
                    f"Dialogue event count mismatch between PL ({len(pl_dialogues)}) and "
                    f"EN ({len(en_dialogues)}, expected={expected_pl_count} after clutter_dropped={dropped_clutter_count}, srt_split={srt_split_extra})."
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

    # RED 4 / AMBER: ANONYMOUS RATIO
    if anonymous_ratio is not None:
        if anonymous_ratio >= 0.50:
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
    if cli_init_subs_file:
        subs_parent_name = Path(cli_init_subs_file).parent.name
        if subs_parent_name:
            slug_p = re.sub(r"[^A-Za-z0-9]+", "_", subs_parent_name).strip("_")
            if slug_p:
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
            for _p in sorted(_ov_dir.glob("*.json")):
                _stem_n = re.sub(r"[^a-z0-9]", "", _p.stem.lower())
                if any(_nc and (_stem_n == _nc or _stem_n == f"{_nc}tv" or f"{_stem_n}tv" == _nc) for _nc in _norm_cands):
                    _hit_ov = _p
                    break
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
                            bible_genders[_ov_low] = (_ov_name, _ov_gen)
                            bible_alias_p0_gender[_ov_low] = _ov_gen
                            for _al in _ov_val.get("aliases") or []:
                                if str(_al).strip():
                                    bible_alias_p0_gender[str(_al).strip().lower()] = _ov_gen
                            _ex_rec = bible_records.get(_ov_low)
                            if isinstance(_ex_rec, dict):
                                for _al in _ex_rec.get("aliases") or []:
                                    if str(_al).strip():
                                        bible_alias_p0_gender[str(_al).strip().lower()] = _ov_gen
                    applied_override_path = str(_hit_ov)
                break
            except Exception:
                pass

    # RED 9: PROFILER_BIBLE_GENDER_CONTRADICTION
    for key_low in sorted(set(profiler_genders) & set(bible_genders)):
        p_name, p_gen = profiler_genders[key_low]
        b_name, b_gen = bible_genders[key_low]
        if p_gen != b_gen:
            red_flags.append(
                {
                    "code": "PROFILER_BIBLE_GENDER_CONTRADICTION",
                    "line_id": None,
                    "ass_idx": None,
                    "snippet": f"{p_name}: profiler={p_gen} vs bible={b_gen}",
                    "detail": f"Gender contradiction for '{b_name}': profile_prepass={p_gen} != series_bible={b_gen}.",
                }
            )

    # RED 5 & RED 6 & AMBER NONHUMAN checks over line_evolution
    for lid in sorted(line_evolutions):
        le = line_evolutions[lid]
        ass_idx = lid + 1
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
        if not pl_raw and 0 <= lid < len(pl_dialogues):
            pl_raw = pl_dialogues[lid].text
        pl_clean = _pure_onscreen_text(_QUOTE_MASK_RE.sub(" ", _strip_ass_blocks(pl_raw)))

        # NONHUMAN_PERSONAL_FORM (AMBER)
        actor_rec = bible_records.get(actor_low, {})
        ent_cat = str(actor_rec.get("entity_category") or actor_rec.get("entity_type") or "").upper()
        is_nonhuman = bool(actor_rec.get("is_non_human")) or ent_cat in ("CHREMATONYM", "TOPONYM")
        if is_nonhuman and _NONHUMAN_1P2P_RE.search(pl_clean):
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
        verified_gen = None
        if actor_low in bible_genders:
            b_rec = bible_records.get(actor_low, {})
            if b_rec.get("priority") == "P0" or b_rec.get("has_verified_gender") is True or not b_rec:
                verified_gen = bible_genders[actor_low][1]
        if verified_gen == "MALE":
            for m in _FEM_1P_RE.finditer(pl_clean):
                word = m.group(1).lower()
                if word not in _PRESENT_LAM_EXCEPTIONS:
                    red_flags.append(
                        {
                            "code": "GENDER_1P_MISMATCH",
                            "line_id": lid,
                            "ass_idx": ass_idx,
                            "snippet": f"actor={actor}(MALE) word={m.group(1)!r} in {_snippet(pl_clean, 70)}",
                            "detail": f"Verified P0 MALE speaker '{actor}' used feminine 1P form '{m.group(1)}'.",
                        }
                    )
                    break
        elif verified_gen == "FEMALE":
            for m in _MASC_1P_RE.finditer(pl_clean):
                word = m.group(1).lower()
                if word in _MASC_NOUN_LEM_EXCEPTIONS:
                    continue
                if _INST_PREP_BEFORE_LEM_NOUN_RE.search(pl_clean[: m.start()]):
                    continue
                red_flags.append(
                    {
                        "code": "GENDER_1P_MISMATCH",
                        "line_id": lid,
                        "ass_idx": ass_idx,
                        "snippet": f"actor={actor}(FEMALE) word={m.group(1)!r} in {_snippet(pl_clean, 70)}",
                        "detail": f"Verified P0 FEMALE speaker '{actor}' used masculine 1P form '{m.group(1)}'.",
                    }
                )
                break

    max_cps = 0.0
    max_cpl = 0
    last_ended_by_track: Dict[str, bool] = {}
    last_ended_by_speaker: Dict[str, bool] = {}
    last_state_by_track: Dict[str, Dict[str, Any]] = {}
    last_mono_by_speaker: Dict[str, bool] = {}

    # Subtitle-level checks over PL Dialogue events
    for lid, ev in enumerate(pl_dialogues):
        ass_idx = lid + 1
        raw_text = ev.text or ""
        le_entry = line_evolutions.get(lid)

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

        if _is_sign_or_song_event(ev, le_entry):
            continue

        # RED (OBS-46): STRAY_BACKSLASH outside ASS override blocks and not part of \N / \n / \h (or broken leading \Nie/\Na/\No)
        if re.search(r"\\(?![Nnh])", no_tags) or re.match(r"^(?:\s)*(?:\\N[ao]\b|\\N[aeiouyóąę][a-ząćęłńóśźż]+\b)", no_tags):
            red_flags.append(
                {
                    "code": "STRAY_BACKSLASH",
                    "line_id": lid,
                    "ass_idx": ass_idx,
                    "snippet": _snippet(no_tags),
                    "detail": f"Stray backslash or broken escaped tag in dialogue ASS#{ass_idx}.",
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
        en_raw_curr = str((le_entry.get("en_text") if le_entry else None) or "")
        if not en_raw_curr and len(pl_dialogues) == len(en_dialogues) and lid < len(en_dialogues):
            en_raw_curr = en_dialogues[lid].text or ""
        elif not en_raw_curr and en_dialogues:
            best_ov_en = ""
            best_ov_ms = 0
            for en_ev in en_dialogues:
                ov_ms = min(int(ev.end), int(en_ev.end)) - max(int(ev.start), int(en_ev.start))
                if ov_ms > best_ov_ms:
                    best_ov_ms = ov_ms
                    best_ov_en = en_ev.text or ""
            en_raw_curr = best_ov_en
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
            and (int(ev.start) - int(prev_tr_state.get("end_ms", ev.start)) > 1000)
            and en_starts_new
            and ((not has_known_pair) or (prev_actor_low != actor_low))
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

    if red_flags or len(amber_flags) >= 4:
        status = "RED"
        exit_code = 1
    elif amber_flags:
        status = "AMBER-SPOT"
        exit_code = 2
    else:
        status = "GREEN"
        exit_code = 0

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
    }
    summary = (
        f"E1 GATE: {status} (exit_code={exit_code}) | "
        f"RED={len(red_flags)} | AMBER-SPOT={len(amber_flags)} | "
        f"Dialogues PL={len(pl_dialogues)}/EN={len(en_dialogues)} | "
        f"max_CPS={metrics['max_cps']} | max_CPL={max_cpl}"
    )
    return {
        "status": status,
        "exit_code": exit_code,
        "red_flags": red_flags,
        "amber_flags": amber_flags,
        "metrics": metrics,
        "summary": summary,
    }


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Offline E1 Quality Gate for AVT pipeline artifacts (0.00 PLN).")
    parser.add_argument("--events", required=True, help="Path to episode *_events.jsonl")
    parser.add_argument("--pl", required=True, help="Path to final Polish *.ass / *.srt subtitles")
    parser.add_argument("--en", required=True, help="Path to source English *.en.ass / *.srt subtitles")
    parser.add_argument("--json", action="store_true", dest="as_json", help="Emit structured JSON report to stdout")
    args = parser.parse_args(argv)

    result = evaluate_episode_e1(args.events, args.pl, args.en)
    if args.as_json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print(result["summary"])
        for flag in result["red_flags"]:
            print(f"[RED] {flag['code']} (line_id={flag['line_id']}, ass_idx={flag['ass_idx']}): {flag['snippet']}")
        for flag in result["amber_flags"]:
            print(f"[AMBER-SPOT] {flag['code']} (line_id={flag['line_id']}, ass_idx={flag['ass_idx']}): {flag['snippet']}")
    return int(result["exit_code"])


if __name__ == "__main__":
    raise SystemExit(main())

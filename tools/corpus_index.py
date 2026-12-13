# -*- coding: utf-8 -*-
"""
Offline Corpus Indexer & MKV Subtitle Prober (Phase A / A2, 0.00 PLN, Z1-pure).

Read-only scanner for large local anime subtitle corpora:
- Discovers .mkv/.mp4 videos and adjacent external .ass/.srt subtitle files.
- Classifies external subtitle language deterministically (PL / EN / OTHER / BROKEN).
- Optionally probes MKV subtitle stream headers via ffprobe in parallel without decoding video.
- Selects canonical full-dialogue EN/PL tracks while rejecting forced/signs/songs/SDH/bitmap streams.
- Supports incremental checkpointing and --resume keyed by (size, mtime_ns).
"""

from __future__ import annotations

import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import time
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple

import pysubs2

if sys.stdout and hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
if sys.stderr and hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8")

_SKIP_DIR_NAMES = frozenset({
    "$recycle.bin",
    "system volume information",
    "$winreagent",
    "recovery",
})
_VIDEO_EXTS = frozenset({".mkv", ".mp4"})
_SUB_EXTS = frozenset({".ass", ".srt"})
_FALLBACK_ENCODINGS = ("utf-8-sig", "utf-8", "cp1250", "latin-1")

_ASS_TAG_RE = re.compile(r"\{[^}]*\}")
_VECTOR_DRAW_RE = re.compile(r"\{[^}]*\\p[1-9]\d*(?=[\\}])")
_PL_DIACRITIC_RE = re.compile(r"[ąćęłńóśźżĄĆĘŁŃÓŚŹŻ]")
_WORD_TOKEN_RE = re.compile(r"[A-Za-zĄĆĘŁŃÓŚŹŻąćęłńóśźż']+")

_PL_STOPWORDS = frozenset({
    "nie", "się", "sie", "to", "że", "ze", "jest", "na", "do", "co", "jak",
    "ale", "czy", "tak", "już", "juz", "tylko", "mnie", "cię", "cie", "będzie",
    "bedzie", "był", "była", "byl", "byla", "tutaj", "teraz", "wszystko",
    "przepraszam", "dziękuję", "dziekuje", "dlaczego", "gdzie", "kiedy",
    "wiem", "mam", "jesteś", "jestes", "możesz", "mozesz", "musisz", "chcesz",
    "tego", "tym", "dla", "przez", "jeszcze", "bardzo", "dobrze", "nic", "kto",
})
_EN_STOPWORDS = frozenset({
    "the", "and", "you", "that", "this", "for", "with", "not", "are", "was",
    "have", "from", "but", "what", "just", "your", "they", "will", "can",
    "all", "about", "there", "here", "know", "don't", "it's", "i'm", "you're",
    "that's", "didn't", "can't", "won't", "would", "could", "should", "been",
    "were", "when", "where", "why", "who", "how", "because", "really", "going",
})

_BITMAP_SUB_CODECS = frozenset({
    "hdmv_pgs_subtitle",
    "dvd_subtitle",
    "dvb_subtitle",
    "xsub",
    "pgssub",
    "vobsub",
    "s_hdmv/pgs",
    "s_vobsub",
})
_ASS_CODECS = frozenset({"ass", "ssa", "s_text/ass", "s_text/ssa"})
_TEXT_SUB_CODECS = _ASS_CODECS | frozenset({"subrip", "srt", "webvtt", "mov_text", "text", "s_text/utf8"})

_NON_FULL_TRACK_TITLE_RE = re.compile(
    r"\b(?:forced|signs?|songs?|sdh|commentary|cc|captions?|karaoke|op/ed)\b",
    re.IGNORECASE,
)
_ENG_TITLE_HINT_RE = re.compile(r"\b(?:english|eng)\b", re.IGNORECASE)
_POL_TITLE_HINT_RE = re.compile(r"\b(?:polish|polski|pol)\b", re.IGNORECASE)


def _norm_path_key(path: Path) -> str:
    return os.path.normcase(os.path.normpath(str(path)))


def _is_subpath(child: Path, parent: Path) -> bool:
    try:
        child.resolve().relative_to(parent.resolve())
        return True
    except ValueError:
        return False


def _match_ext_sub_to_video_stem(video_stem_lower: str, sub_stem_lower: str) -> bool:
    if sub_stem_lower == video_stem_lower:
        return True
    for sep in (".", "_", " ", "-"):
        if sub_stem_lower.startswith(video_stem_lower + sep):
            tail = sub_stem_lower[len(video_stem_lower) + 1:].strip()
            if not tail:
                return True
            # Accept explicit language / track suffixes without falsely matching episode 1 to episode 10
            if re.match(
                r"^(?:pl|pol|polish|en|eng|english|jp|jpn|und|forced|full|sdh|signs?|default|"
                r"track\d+|sub\d+|\[(?:pl|pol|en|eng)\]|\((?:pl|pol|en|eng)\))(?:[._\-\s].*)?$",
                tail,
                re.IGNORECASE,
            ):
                return True
    return False


def load_subtitles_with_fallback(sub_path: Path) -> Tuple[Optional[pysubs2.SSAFile], Optional[str], Optional[str]]:
    """
    Loads an .ass/.srt subtitle file using a deterministic encoding fallback chain.
    Returns (subs_or_None, used_encoding, error_message).
    """
    last_err: Optional[str] = None
    for enc in _FALLBACK_ENCODINGS:
        try:
            subs = pysubs2.load(str(sub_path), encoding=enc)
            return subs, enc, None
        except UnicodeDecodeError as exc:
            last_err = f"UnicodeDecodeError({enc}): {exc}"
        except Exception as exc:
            last_err = f"{type(exc).__name__}({enc}): {exc}"
            if enc in ("cp1250", "latin-1"):
                break
    return None, None, last_err or "Unknown parse error"


def classify_external_subtitle(sub_path: Path) -> Dict[str, Any]:
    """
    Deterministically parses and classifies an external .ass/.srt file as PL / EN / OTHER / BROKEN.
    Read-only; never modifies sub_path.
    """
    stat = sub_path.stat()
    subs, enc, parse_err = load_subtitles_with_fallback(sub_path)
    if subs is None:
        return {
            "path": str(sub_path),
            "ext": sub_path.suffix.lower(),
            "size": stat.st_size,
            "mtime_ns": stat.st_mtime_ns,
            "language": "BROKEN",
            "events_count": 0,
            "encoding": enc,
            "parse_error": parse_err,
        }

    events_count = 0
    alpha_chars = 0
    diacritic_chars = 0
    pl_stop_hits = 0
    en_stop_hits = 0

    for ev in subs.events:
        if ev.is_comment:
            continue
        events_count += 1
        raw_t = ev.text or ""
        if _VECTOR_DRAW_RE.search(raw_t):
            continue
        plain = _ASS_TAG_RE.sub(" ", raw_t).replace(r"\N", " ").replace(r"\n", " ").replace(r"\h", " ")
        diacritic_chars += len(_PL_DIACRITIC_RE.findall(plain))
        tokens = _WORD_TOKEN_RE.findall(plain)
        for tok in tokens:
            alpha_chars += len(tok)
            tl = tok.lower()
            if tl in _PL_STOPWORDS:
                pl_stop_hits += 1
            if tl in _EN_STOPWORDS:
                en_stop_hits += 1

    if alpha_chars < 10:
        lang = "OTHER"
    else:
        diacritic_ratio = diacritic_chars / max(1, alpha_chars)
        pl_score = diacritic_chars * 3 + pl_stop_hits * 2
        en_score = en_stop_hits * 2
        if (diacritic_ratio >= 0.015 or pl_stop_hits >= 3) and pl_score > en_score * 1.3:
            lang = "PL"
        elif en_stop_hits >= 3 and en_score > pl_score * 1.3 and diacritic_ratio < 0.01:
            lang = "EN"
        elif pl_score > en_score and pl_score >= 4:
            lang = "PL"
        elif en_score > pl_score and en_score >= 4:
            lang = "EN"
        else:
            lang = "OTHER"

    return {
        "path": str(sub_path),
        "ext": sub_path.suffix.lower(),
        "size": stat.st_size,
        "mtime_ns": stat.st_mtime_ns,
        "language": lang,
        "events_count": events_count,
        "encoding": enc,
        "parse_error": None,
    }


def probe_mkv_subtitle_tracks(mkv_path: Path, ffprobe_bin: Optional[str] = None, timeout_s: int = 20) -> Tuple[List[Dict[str, Any]], Optional[str]]:
    """
    Runs a fast header-only ffprobe subtitle stream scan on an MKV/MP4 container.
    Returns (tracks, probe_error).
    """
    bin_path = ffprobe_bin or shutil.which("ffprobe")
    if not bin_path:
        return [], "ffprobe not found in PATH"
    cmd = [
        bin_path,
        "-v",
        "quiet",
        "-print_format",
        "json",
        "-show_streams",
        "-select_streams",
        "s",
        str(mkv_path),
    ]
    try:
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout_s,
        )
    except Exception as exc:
        return [], f"{type(exc).__name__}: {exc}"

    if proc.returncode != 0:
        return [], f"ffprobe exit_code={proc.returncode}: {(proc.stderr or '').strip()[:200]}"

    try:
        payload = json.loads(proc.stdout or "{}")
    except json.JSONDecodeError as exc:
        return [], f"JSONDecodeError: {exc}"

    tracks: List[Dict[str, Any]] = []
    for sub_order, st in enumerate(payload.get("streams") or []):
        tags = st.get("tags") or {}
        disp = st.get("disposition") or {}
        lang_raw = tags.get("language") or tags.get("LANGUAGE") or ""
        title_raw = tags.get("title") or tags.get("TITLE") or ""
        try:
            forced_flag = int(disp.get("forced", 0) or 0)
        except (TypeError, ValueError):
            forced_flag = 0
        tracks.append({
            "index": st.get("index"),
            "sub_order": sub_order,
            "codec_name": str(st.get("codec_name") or "").strip().lower(),
            "language": str(lang_raw).strip().lower(),
            "title": str(title_raw).strip(),
            "forced": forced_flag,
        })
    return tracks, None


def _track_matches_lang(track: Dict[str, Any], target_lang: str) -> bool:
    lang = str(track.get("language") or "").strip().lower()
    title = str(track.get("title") or "").strip()
    if target_lang == "eng":
        if lang in ("eng", "en"):
            return True
        if lang in ("", "und") and _ENG_TITLE_HINT_RE.search(title) and not _POL_TITLE_HINT_RE.search(title):
            return True
        return False
    if target_lang == "pol":
        if lang in ("pol", "pl"):
            return True
        if lang in ("", "und") and _POL_TITLE_HINT_RE.search(title) and not _ENG_TITLE_HINT_RE.search(title):
            return True
        return False
    return False


def _is_forced_or_non_dialogue_track(track: Dict[str, Any]) -> bool:
    if int(track.get("forced") or 0) == 1:
        return True
    title = str(track.get("title") or "")
    return bool(_NON_FULL_TRACK_TITLE_RE.search(title))


def select_best_subtitle_track(
    tracks: Sequence[Dict[str, Any]],
    target_lang: str,
) -> Tuple[Optional[Dict[str, Any]], bool]:
    """
    Deterministically ranks subtitle tracks for target_lang ('eng' or 'pol').
    Skips bitmap codecs; rejects forced/signs/songs/SDH/commentary/cc tracks from full-dialogue selection.
    Returns (best_full_track_or_None, is_forced_only).
    """
    full_candidates: List[Tuple[int, int, Dict[str, Any]]] = []
    forced_only_candidates: List[Dict[str, Any]] = []

    for tr in tracks:
        codec = str(tr.get("codec_name") or "").strip().lower()
        if codec in _BITMAP_SUB_CODECS:
            continue
        if codec and codec not in _TEXT_SUB_CODECS:
            continue
        if not _track_matches_lang(tr, target_lang):
            continue
        if _is_forced_or_non_dialogue_track(tr):
            forced_only_candidates.append(tr)
            continue
        codec_rank = 2 if codec in _ASS_CODECS else 1
        sub_order = int(tr.get("sub_order") if tr.get("sub_order") is not None else 999)
        full_candidates.append((codec_rank, -sub_order, tr))

    if full_candidates:
        full_candidates.sort(key=lambda item: (item[0], item[1]), reverse=True)
        return full_candidates[0][2], False
    if forced_only_candidates:
        return None, True
    return None, False


def classify_corpus_pattern(
    has_ext_pl: bool,
    has_ext_en: bool,
    has_mkv_eng: bool,
    has_mkv_pol: bool,
) -> str:
    if has_ext_pl and has_mkv_eng:
        return "EXT_PL_PLUS_MKV_ENG"
    if has_mkv_eng and has_mkv_pol:
        return "MKV_DUAL_ENG_POL"
    if has_ext_pl and has_ext_en:
        return "EXT_DUAL_ENG_POL"
    if has_ext_pl:
        return "EXT_PL_ONLY"
    if has_mkv_pol:
        return "MKV_POL_ONLY"
    if has_mkv_eng:
        return "MKV_ENG_ONLY"
    return "OTHER"


def _make_stable_id(text: str) -> str:
    return hashlib.sha1(text.encode("utf-8", errors="ignore")).hexdigest()[:12]


def _load_existing_index(index_path: Path) -> Dict[str, Dict[str, Any]]:
    existing: Dict[str, Dict[str, Any]] = {}
    if not index_path.exists():
        return existing
    with index_path.open("r", encoding="utf-8", errors="replace") as fh:
        for line in fh:
            line_s = line.strip()
            if not line_s:
                continue
            try:
                rec = json.loads(line_s)
            except json.JSONDecodeError:
                continue
            key = rec.get("record_key")
            if key:
                existing[str(key)] = rec
    return existing


def _write_index_atomic(index_path: Path, records: Sequence[Dict[str, Any]]) -> None:
    index_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = index_path.with_suffix(".jsonl.tmp")
    with tmp_path.open("w", encoding="utf-8", newline="\n") as fh:
        for rec in records:
            fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
    os.replace(str(tmp_path), str(index_path))


def _signature_matches(
    prev_rec: Dict[str, Any],
    video_sig: Optional[Tuple[int, int]],
    ext_sigs: List[Tuple[str, int, int]],
    probe_mkv: bool,
) -> bool:
    if prev_rec.get("probed_mkv") != bool(probe_mkv):
        return False
    prev_v_sig = prev_rec.get("video_sig")
    cur_v_sig = list(video_sig) if video_sig is not None else None
    if prev_v_sig != cur_v_sig:
        return False
    prev_ext_sigs = prev_rec.get("ext_sub_sigs") or []
    cur_ext_sigs = [list(x) for x in ext_sigs]
    return prev_ext_sigs == cur_ext_sigs


def build_corpus_index(
    root_dir: Path,
    out_dir: Path,
    probe_mkv: bool = False,
    workers: int = 4,
    limit: int = 0,
    resume: bool = False,
    ffprobe_bin: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Scans root_dir read-only, indexes video/subtitle pairs, classifies external subs,
    optionally probes MKV streams via ffprobe, and writes corpus_index.jsonl + index_summary.json.
    """
    t0 = time.monotonic()
    root_resolved = root_dir.resolve()
    out_resolved = out_dir.resolve()
    out_resolved.mkdir(parents=True, exist_ok=True)

    index_path = out_resolved / "corpus_index.jsonl"
    summary_path = out_resolved / "index_summary.json"
    existing_map = _load_existing_index(index_path) if resume else {}

    # Phase 1: Fast filesystem walk (read-only)
    work_items: List[Dict[str, Any]] = []
    for dirpath, dirnames, filenames in os.walk(root_resolved):
        cur_dir = Path(dirpath)
        if _is_subpath(cur_dir, out_resolved):
            dirnames[:] = []
            continue
        kept_dirs: List[str] = []
        for d in dirnames:
            if d.lower() in _SKIP_DIR_NAMES:
                continue
            cand_dir = cur_dir / d
            if _is_subpath(cand_dir, out_resolved):
                continue
            kept_dirs.append(d)
        dirnames[:] = kept_dirs

        rel_parts = cur_dir.relative_to(root_resolved).parts
        series_folder = rel_parts[0] if rel_parts else "_root"

        videos: List[Path] = []
        subs: List[Path] = []
        for fn in sorted(filenames):
            fp = cur_dir / fn
            ext = fp.suffix.lower()
            if ext in _VIDEO_EXTS:
                videos.append(fp)
            elif ext in _SUB_EXTS:
                subs.append(fp)

        matched_sub_keys: Set[str] = set()
        for vp in videos:
            v_stem_l = vp.stem.lower()
            adj_subs: List[Path] = []
            for sp in subs:
                if _match_ext_sub_to_video_stem(v_stem_l, sp.stem.lower()):
                    adj_subs.append(sp)
                    matched_sub_keys.add(_norm_path_key(sp))
            work_items.append({
                "record_key": _norm_path_key(vp),
                "series_folder": series_folder,
                "video_path": vp,
                "ext_sub_paths": adj_subs,
            })

        # Also index standalone external subtitles without a matching video file
        for sp in subs:
            sk = _norm_path_key(sp)
            if sk not in matched_sub_keys:
                work_items.append({
                    "record_key": sk,
                    "series_folder": series_folder,
                    "video_path": None,
                    "ext_sub_paths": [sp],
                })

    if limit and limit > 0:
        work_items = work_items[:limit]

    eff_ffprobe = ffprobe_bin or shutil.which("ffprobe")

    def _process_one(item: Dict[str, Any]) -> Tuple[Dict[str, Any], bool]:
        rec_key = item["record_key"]
        vp: Optional[Path] = item["video_path"]
        ext_paths: List[Path] = item["ext_sub_paths"]

        v_sig: Optional[Tuple[int, int]] = None
        if vp is not None:
            vst = vp.stat()
            v_sig = (vst.st_size, vst.st_mtime_ns)

        ext_sigs: List[Tuple[str, int, int]] = []
        for sp in ext_paths:
            sst = sp.stat()
            ext_sigs.append((_norm_path_key(sp), sst.st_size, sst.st_mtime_ns))

        need_mkv_probe = bool(probe_mkv and vp is not None and vp.suffix.lower() == ".mkv")
        prev = existing_map.get(rec_key)
        if resume and prev is not None and _signature_matches(prev, v_sig, ext_sigs, need_mkv_probe):
            return prev, True

        ext_infos = [classify_external_subtitle(sp) for sp in ext_paths]
        ext_pl = next((e for e in ext_infos if e["language"] == "PL"), None)
        ext_en = next((e for e in ext_infos if e["language"] == "EN"), None)

        mkv_tracks: List[Dict[str, Any]] = []
        probe_error: Optional[str] = None
        if need_mkv_probe and vp is not None:
            mkv_tracks, probe_error = probe_mkv_subtitle_tracks(vp, ffprobe_bin=eff_ffprobe)

        mkv_eng_track, eng_forced_only = select_best_subtitle_track(mkv_tracks, "eng")
        mkv_pol_track, pol_forced_only = select_best_subtitle_track(mkv_tracks, "pol")

        pattern = classify_corpus_pattern(
            has_ext_pl=ext_pl is not None,
            has_ext_en=ext_en is not None,
            has_mkv_eng=mkv_eng_track is not None,
            has_mkv_pol=mkv_pol_track is not None,
        )

        rec_id_src = str(vp) if vp is not None else (str(ext_paths[0]) if ext_paths else rec_key)
        record = {
            "record_key": rec_key,
            "episode_id": _make_stable_id(rec_id_src),
            "series_id": _make_stable_id(item["series_folder"]),
            "series_folder": item["series_folder"],
            "video_path": str(vp) if vp is not None else None,
            "video_ext": vp.suffix.lower() if vp is not None else None,
            "video_sig": list(v_sig) if v_sig is not None else None,
            "ext_sub_sigs": [list(x) for x in ext_sigs],
            "ext_subs": ext_infos,
            "ext_pl_path": ext_pl["path"] if ext_pl else None,
            "ext_en_path": ext_en["path"] if ext_en else None,
            "probed_mkv": need_mkv_probe,
            "probe_error": probe_error,
            "mkv_tracks": mkv_tracks,
            "mkv_eng_track": mkv_eng_track,
            "mkv_pol_track": mkv_pol_track,
            "is_forced_only_eng": eng_forced_only,
            "is_forced_only_pol": pol_forced_only,
            "is_forced_only": bool((eng_forced_only and mkv_eng_track is None) or (pol_forced_only and mkv_pol_track is None)),
            "pattern": pattern,
        }
        return record, False

    results_by_key: Dict[str, Dict[str, Any]] = {}
    ordered_keys = [it["record_key"] for it in work_items]
    skipped_resume = 0
    processed_new = 0
    checkpoint_every = 100

    max_workers = max(1, int(workers or 1))
    if max_workers == 1:
        for idx, it in enumerate(work_items, 1):
            rec, was_cached = _process_one(it)
            results_by_key[rec["record_key"]] = rec
            if was_cached:
                skipped_resume += 1
            else:
                processed_new += 1
            if idx % checkpoint_every == 0:
                partial = [results_by_key[k] for k in ordered_keys if k in results_by_key]
                _write_index_atomic(index_path, partial)
    else:
        with ThreadPoolExecutor(max_workers=max_workers) as pool:
            fut_map = {pool.submit(_process_one, it): it["record_key"] for it in work_items}
            done_count = 0
            for fut in as_completed(fut_map):
                rec, was_cached = fut.result()
                results_by_key[rec["record_key"]] = rec
                if was_cached:
                    skipped_resume += 1
                else:
                    processed_new += 1
                done_count += 1
                if done_count % checkpoint_every == 0:
                    partial = [results_by_key[k] for k in ordered_keys if k in results_by_key]
                    _write_index_atomic(index_path, partial)

    final_records = [results_by_key[k] for k in ordered_keys if k in results_by_key]
    _write_index_atomic(index_path, final_records)

    pattern_counts = Counter(r["pattern"] for r in final_records)
    ext_lang_counts = Counter()
    probe_errors = 0
    series_set: Set[str] = set()
    for r in final_records:
        series_set.add(r["series_folder"])
        if r.get("probe_error"):
            probe_errors += 1
        for es in r.get("ext_subs") or []:
            ext_lang_counts[es.get("language", "OTHER")] += 1

    elapsed_s = round(time.monotonic() - t0, 2)
    summary = {
        "root": str(root_resolved),
        "out_dir": str(out_resolved),
        "index_path": str(index_path),
        "probe_mkv": bool(probe_mkv),
        "total_records": len(final_records),
        "unique_series_folders": len(series_set),
        "processed_new": processed_new,
        "skipped_resume": skipped_resume,
        "probe_errors": probe_errors,
        "pattern_counts": dict(pattern_counts),
        "ext_sub_language_counts": dict(ext_lang_counts),
        "elapsed_seconds": elapsed_s,
    }
    summary_path.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    return summary


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Offline corpus indexer & MKV subtitle prober (0.00 PLN).")
    parser.add_argument("--root", required=True, help="Source corpus root directory (read-only)")
    parser.add_argument("--out-dir", default=r"E:\corpus_analysis", help="Output directory outside repo")
    parser.add_argument("--probe-mkv", action="store_true", help="Probe MKV subtitle streams via ffprobe")
    parser.add_argument("--workers", type=int, default=4, help="Parallel worker count (default: 4)")
    parser.add_argument("--limit", type=int, default=0, help="Optional max records to process (0 = all)")
    parser.add_argument("--resume", action="store_true", help="Skip unchanged records present in corpus_index.jsonl")
    args = parser.parse_args(argv)

    summary = build_corpus_index(
        root_dir=Path(args.root),
        out_dir=Path(args.out_dir),
        probe_mkv=args.probe_mkv,
        workers=args.workers,
        limit=args.limit,
        resume=args.resume,
    )
    print(
        f"CORPUS INDEX DONE: records={summary['total_records']} | series={summary['unique_series_folders']} | "
        f"new={summary['processed_new']} | resumed={summary['skipped_resume']} | "
        f"probe_errors={summary['probe_errors']} | elapsed={summary['elapsed_seconds']}s"
    )
    print(f"  patterns: {json.dumps(summary['pattern_counts'], ensure_ascii=False)}")
    print(f"  ext_subs: {json.dumps(summary['ext_sub_language_counts'], ensure_ascii=False)}")
    print(f"  summary:  {summary['out_dir']}\\index_summary.json")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

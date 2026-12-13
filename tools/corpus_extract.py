# -*- coding: utf-8 -*-
"""
Offline Resumable MKV Text Subtitle Extractor (Phase A / A1, 0.00 PLN, Z1-pure).

Reads corpus_index.jsonl produced by tools/corpus_index.py and extracts text subtitle
tracks (.ass/.srt) into --out-dir without ever modifying source MKV files on disk.
Prefers MKVToolNix (mkvmerge -J + single-pass mkvextract tracks) with clean ffmpeg fallback.
"""

from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import threading
import time
from typing import Any, Dict, List, Optional, Sequence, Tuple

_TOOLS_DIR = str(Path(__file__).resolve().parent)
if _TOOLS_DIR not in sys.path:
    sys.path.insert(0, _TOOLS_DIR)
from corpus_index import (
    _BITMAP_SUB_CODECS,
    _TEXT_SUB_CODECS,
    _is_forced_or_non_dialogue_track,
    select_best_subtitle_track,
)

if sys.stdout and hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
if sys.stderr and hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8")

_ASS_LIKE_CODECS = frozenset({"ass", "ssa", "s_text/ass", "s_text/ssa"})
_SAFE_SLUG_RE = re.compile(r"[^A-Za-z0-9]+")


def resolve_cli_tool(name: str) -> Optional[str]:
    """Resolves mkvextract / mkvmerge / ffmpeg from PATH or standard Windows MKVToolNix directories."""
    direct = shutil.which(name)
    if direct:
        return direct
    if name in ("mkvextract", "mkvmerge"):
        for base in (Path(r"C:\Program Files\MKVToolNix"), Path(r"C:\Program Files (x86)\MKVToolNix")):
            cand = base / f"{name}.exe"
            if cand.exists():
                return str(cand)
    return None


def _codec_to_ext(codec_name: str) -> str:
    c = str(codec_name or "").strip().lower()
    if c in _ASS_LIKE_CODECS or "ass" in c or "ssa" in c:
        return ".ass"
    return ".srt"


def _make_series_dir_name(series_folder: str, series_id: str) -> str:
    slug = _SAFE_SLUG_RE.sub("_", str(series_folder or "series")).strip("_")[:32] or "series"
    sid = str(series_id or hashlib.sha1(slug.encode("utf-8")).hexdigest()[:12])[:12]
    return f"{slug}_{sid}"


def build_extraction_plan(
    record: Dict[str, Any],
    out_dir: Path,
    mode: str = "pairs",
) -> Optional[Dict[str, Any]]:
    """
    Determines which subtitle tracks (if any) need to be extracted from record['video_path'].
    Returns None if no MKV extraction is required for this record under the chosen mode.
    """
    video_path = record.get("video_path")
    if not video_path or str(record.get("video_ext") or "").lower() != ".mkv":
        return None

    pattern = str(record.get("pattern") or "OTHER")
    mkv_eng = record.get("mkv_eng_track")
    mkv_pol = record.get("mkv_pol_track")
    ext_pl = record.get("ext_pl_path")
    ext_en = record.get("ext_en_path")

    wanted: List[Tuple[str, Dict[str, Any]]] = []
    if mode == "pairs":
        if pattern == "EXT_PL_PLUS_MKV_ENG" and isinstance(mkv_eng, dict):
            wanted.append(("en", mkv_eng))
        elif pattern == "MKV_DUAL_ENG_POL" and isinstance(mkv_eng, dict) and isinstance(mkv_pol, dict):
            wanted.append(("en", mkv_eng))
            wanted.append(("pl", mkv_pol))
    elif mode == "all-pol":
        if isinstance(mkv_pol, dict) and not ext_pl:
            wanted.append(("pl", mkv_pol))
    elif mode == "all-eng":
        if isinstance(mkv_eng, dict) and not ext_en:
            wanted.append(("en", mkv_eng))
    else:
        raise ValueError(f"Unsupported extract mode: {mode}")

    if not wanted:
        return None

    series_dir_name = _make_series_dir_name(
        str(record.get("series_folder") or "series"),
        str(record.get("series_id") or ""),
    )
    ep_id = str(record.get("episode_id") or hashlib.sha1(str(video_path).encode("utf-8")).hexdigest()[:12])
    target_dir = out_dir / series_dir_name

    tracks_to_extract: List[Dict[str, Any]] = []
    for lang_key, tr in wanted:
        ext = _codec_to_ext(str(tr.get("codec_name") or ""))
        out_file = target_dir / f"{ep_id}.{lang_key}{ext}"
        tracks_to_extract.append({
            "lang_key": lang_key,
            "target_lang_iso": "eng" if lang_key == "en" else "pol",
            "ffprobe_index": tr.get("index"),
            "sub_order": tr.get("sub_order"),
            "codec_name": str(tr.get("codec_name") or "").lower(),
            "language": str(tr.get("language") or "").lower(),
            "title": str(tr.get("title") or ""),
            "out_path": str(out_file),
        })

    return {
        "record_key": record.get("record_key"),
        "episode_id": ep_id,
        "series_id": record.get("series_id"),
        "series_folder": record.get("series_folder"),
        "pattern": pattern,
        "video_path": str(video_path),
        "ext_pl_path": ext_pl,
        "ext_en_path": ext_en,
        "tracks": tracks_to_extract,
    }


def _probe_mkvmerge_sub_tracks(
    mkv_path: Path,
    mkvmerge_bin: str,
    timeout_s: int = 60,
) -> Tuple[List[Dict[str, Any]], Optional[str], bool]:
    try:
        proc = subprocess.run(
            [mkvmerge_bin, "-J", str(mkv_path)],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout_s,
        )
    except subprocess.TimeoutExpired as exc:
        return [], f"TimeoutExpired(mkvmerge>{timeout_s}s): {exc}", True
    except Exception as exc:
        return [], f"{type(exc).__name__}: {exc}", False

    if proc.returncode != 0:
        return [], f"mkvmerge exit_code={proc.returncode}: {(proc.stderr or proc.stdout or '').strip()[:200]}", False

    try:
        payload = json.loads(proc.stdout or "{}")
    except json.JSONDecodeError as exc:
        return [], f"JSONDecodeError: {exc}", False

    sub_tracks: List[Dict[str, Any]] = []
    for sub_order, tr in enumerate(t for t in (payload.get("tracks") or []) if t.get("type") == "subtitles"):
        props = tr.get("properties") or {}
        codec_id = str(props.get("codec_id") or tr.get("codec") or "").strip().lower()
        codec_norm = "ass" if ("ass" in codec_id or "ssa" in codec_id) else (
            "subrip" if ("utf8" in codec_id or "srt" in codec_id or "subrip" in codec_id) else codec_id
        )
        raw_lang_iso = str(props.get("language") or "").strip().lower()
        raw_lang_ietf = str(props.get("language_ietf") or "").strip().lower()
        lang_val = (
            raw_lang_iso
            if (raw_lang_iso and raw_lang_iso != "und")
            else (raw_lang_ietf if (raw_lang_ietf and raw_lang_ietf != "und") else (raw_lang_iso or raw_lang_ietf))
        )
        if lang_val.startswith("en"):
            lang_norm = "eng"
        elif lang_val.startswith("pl"):
            lang_norm = "pol"
        else:
            lang_norm = lang_val
        sub_tracks.append({
            "mkv_track_id": tr.get("id"),
            "sub_order": sub_order,
            "codec_name": codec_norm,
            "language": lang_norm,
            "title": str(props.get("track_name") or "").strip(),
            "forced": 1 if props.get("forced_track") else 0,
        })
    return sub_tracks, None, False


def _match_mkvmerge_track_id(
    planned_track: Dict[str, Any],
    mkvmerge_subs: List[Dict[str, Any]],
) -> Optional[int]:
    sub_order = planned_track.get("sub_order")
    target_iso = planned_track.get("target_lang_iso", "eng")
    if isinstance(sub_order, int) and 0 <= sub_order < len(mkvmerge_subs):
        cand = mkvmerge_subs[sub_order]
        cand_codec = str(cand.get("codec_name") or "").strip().lower()
        if (
            cand.get("mkv_track_id") is not None
            and cand_codec not in _BITMAP_SUB_CODECS
            and (not cand_codec or cand_codec in _TEXT_SUB_CODECS)
            and not _is_forced_or_non_dialogue_track(cand)
        ):
            cand_lang = str(cand.get("language") or "")
            if cand_lang == target_iso or (cand_lang and cand_lang == planned_track.get("language")) or not cand_lang:
                return int(cand["mkv_track_id"])
    best, _ = select_best_subtitle_track(mkvmerge_subs, target_iso)
    if best is not None and best.get("mkv_track_id") is not None:
        return int(best["mkv_track_id"])
    return None


def _cleanup_partial_outputs(plan: Dict[str, Any], only_zero_bytes: bool = False) -> None:
    """Removes empty or partial output files produced by a failed or timed-out extraction."""
    for tr in plan.get("tracks") or []:
        op = Path(tr["out_path"])
        try:
            if op.exists():
                if not only_zero_bytes or op.stat().st_size <= 0:
                    op.unlink()
        except OSError:
            pass


def _verify_nonempty_outputs(plan: Dict[str, Any]) -> Tuple[bool, Optional[str]]:
    for tr in plan.get("tracks") or []:
        op = Path(tr["out_path"])
        if not op.exists():
            return False, f"Missing extracted output file: {op.name}"
        if op.stat().st_size <= 0:
            _cleanup_partial_outputs(plan, only_zero_bytes=True)
            return False, f"Empty (0 B) extracted output file cleaned: {op.name}"
    return True, None


def _extract_plan_with_mkvextract(
    plan: Dict[str, Any],
    mkvmerge_bin: str,
    mkvextract_bin: str,
    timeout_s: int = 300,
    probe_timeout_s: int = 60,
) -> Tuple[bool, Optional[str], bool]:
    mkv_path = Path(plan["video_path"])
    mkvmerge_subs, err, timed_out = _probe_mkvmerge_sub_tracks(mkv_path, mkvmerge_bin, timeout_s=probe_timeout_s)
    if err or not mkvmerge_subs:
        return False, err or "No subtitle tracks reported by mkvmerge", timed_out

    track_args: List[str] = []
    for tr in plan["tracks"]:
        tid = _match_mkvmerge_track_id(tr, mkvmerge_subs)
        if tid is None:
            return False, f"Could not resolve mkvmerge track_id for {tr['lang_key']}", False
        out_p = Path(tr["out_path"])
        out_p.parent.mkdir(parents=True, exist_ok=True)
        track_args.append(f"{tid}:{out_p}")

    cmd = [mkvextract_bin, "tracks", str(mkv_path), *track_args]
    try:
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout_s,
        )
    except subprocess.TimeoutExpired as exc:
        _cleanup_partial_outputs(plan, only_zero_bytes=False)
        return False, f"TimeoutExpired(mkvextract>{timeout_s}s): {exc}", True
    except Exception as exc:
        _cleanup_partial_outputs(plan, only_zero_bytes=False)
        return False, f"{type(exc).__name__}: {exc}", False

    if proc.returncode != 0:
        _cleanup_partial_outputs(plan, only_zero_bytes=False)
        return False, f"mkvextract exit_code={proc.returncode}: {(proc.stderr or proc.stdout or '').strip()[:240]}", False

    ok_files, file_err = _verify_nonempty_outputs(plan)
    if not ok_files:
        return False, file_err, False
    return True, None, False


def _extract_plan_with_ffmpeg(
    plan: Dict[str, Any],
    ffmpeg_bin: str,
    timeout_s: int = 300,
) -> Tuple[bool, Optional[str], bool]:
    mkv_path = Path(plan["video_path"])
    for tr in plan["tracks"]:
        stream_idx = tr.get("ffprobe_index")
        if stream_idx is None:
            _cleanup_partial_outputs(plan, only_zero_bytes=False)
            return False, f"Missing ffprobe stream index for {tr['lang_key']}", False
        out_p = Path(tr["out_path"])
        out_p.parent.mkdir(parents=True, exist_ok=True)
        cmd = [
            ffmpeg_bin,
            "-nostdin",
            "-v",
            "error",
            "-y",
            "-i",
            str(mkv_path),
            "-map",
            f"0:{stream_idx}",
            "-c",
            "copy",
            str(out_p),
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
        except subprocess.TimeoutExpired as exc:
            _cleanup_partial_outputs(plan, only_zero_bytes=False)
            return False, f"TimeoutExpired(ffmpeg>{timeout_s}s): {exc}", True
        except Exception as exc:
            _cleanup_partial_outputs(plan, only_zero_bytes=False)
            return False, f"{type(exc).__name__}: {exc}", False
        if proc.returncode != 0:
            _cleanup_partial_outputs(plan, only_zero_bytes=False)
            return False, f"ffmpeg exit_code={proc.returncode}: {(proc.stderr or '').strip()[:240]}", False

    ok_files, file_err = _verify_nonempty_outputs(plan)
    if not ok_files:
        return False, file_err, False
    return True, None, False


def _load_extract_state(state_path: Path) -> Dict[str, Dict[str, Any]]:
    state: Dict[str, Dict[str, Any]] = {}
    if not state_path.exists():
        return state
    with state_path.open("r", encoding="utf-8", errors="replace") as fh:
        for line in fh:
            s = line.strip()
            if not s:
                continue
            try:
                rec = json.loads(s)
            except json.JSONDecodeError:
                continue
            rk = rec.get("record_key")
            if rk:
                state[str(rk)] = rec
    return state


def run_corpus_extraction(
    index_path: Path,
    out_dir: Path,
    mode: str = "pairs",
    workers: int = 2,
    limit: int = 0,
    resume: bool = False,
    mkvmerge_bin: Optional[str] = None,
    mkvextract_bin: Optional[str] = None,
    ffmpeg_bin: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Executes resumable text subtitle extraction for indexed MKV records.
    Never modifies or removes source MKV files.
    """
    t0 = time.monotonic()
    out_resolved = out_dir.resolve()
    out_resolved.mkdir(parents=True, exist_ok=True)
    state_path = out_resolved / "extract_state.jsonl"
    prev_state = _load_extract_state(state_path) if resume else {}

    eff_mkvmerge = mkvmerge_bin if mkvmerge_bin is not None else resolve_cli_tool("mkvmerge")
    eff_mkvextract = mkvextract_bin if mkvextract_bin is not None else resolve_cli_tool("mkvextract")
    eff_ffmpeg = ffmpeg_bin if ffmpeg_bin is not None else resolve_cli_tool("ffmpeg")

    plans: List[Dict[str, Any]] = []
    with index_path.open("r", encoding="utf-8", errors="replace") as fh:
        for line in fh:
            s = line.strip()
            if not s:
                continue
            try:
                rec = json.loads(s)
            except json.JSONDecodeError:
                continue
            plan = build_extraction_plan(rec, out_resolved, mode=mode)
            if plan is not None:
                plans.append(plan)

    if limit and limit > 0:
        plans = plans[:limit]

    state_lock = threading.Lock()
    state_writes = 0
    stats = {
        "mode": mode,
        "planned": len(plans),
        "extracted_ok": 0,
        "skipped_resume": 0,
        "errors": 0,
        "timeouts": 0,
        "state_path": str(state_path),
        "out_dir": str(out_resolved),
    }

    def _is_already_extracted(plan: Dict[str, Any]) -> bool:
        prev = prev_state.get(str(plan["record_key"]))
        if not prev or prev.get("status") != "ok":
            return False
        for tr in plan["tracks"]:
            op = Path(tr["out_path"])
            if not op.exists() or op.stat().st_size <= 0:
                return False
        return True

    def _run_one(plan: Dict[str, Any]) -> Dict[str, Any]:
        nonlocal state_writes
        st_time = time.monotonic()
        if resume and _is_already_extracted(plan):
            out_by_lang = {tr["lang_key"]: tr["out_path"] for tr in plan["tracks"]}
            return {
                "record_key": plan["record_key"],
                "episode_id": plan["episode_id"],
                "series_id": plan["series_id"],
                "series_folder": plan["series_folder"],
                "pattern": plan["pattern"],
                "status": "skipped",
                "engine": "resume",
                "en_path": out_by_lang.get("en") or plan.get("ext_en_path"),
                "pl_path": out_by_lang.get("pl") or plan.get("ext_pl_path"),
                "elapsed_s": 0.0,
                "error": None,
            }

        ok = False
        err: Optional[str] = None
        timed_out = False
        engine_used = "none"

        if eff_mkvmerge and eff_mkvextract:
            engine_used = "mkvextract"
            ok, err, timed_out = _extract_plan_with_mkvextract(plan, eff_mkvmerge, eff_mkvextract)
            if not ok and not timed_out and eff_ffmpeg:
                engine_used = "ffmpeg_fallback"
                ok, err, timed_out = _extract_plan_with_ffmpeg(plan, eff_ffmpeg)
        elif eff_ffmpeg:
            engine_used = "ffmpeg"
            ok, err, timed_out = _extract_plan_with_ffmpeg(plan, eff_ffmpeg)
        else:
            err = "Neither mkvextract/mkvmerge nor ffmpeg is available."

        if not ok:
            _cleanup_partial_outputs(plan, only_zero_bytes=False)

        status_str = "ok" if ok else ("timeout" if timed_out else "error")
        out_by_lang = {tr["lang_key"]: tr["out_path"] for tr in plan["tracks"]}
        result_rec = {
            "record_key": plan["record_key"],
            "episode_id": plan["episode_id"],
            "series_id": plan["series_id"],
            "series_folder": plan["series_folder"],
            "pattern": plan["pattern"],
            "status": status_str,
            "engine": engine_used,
            "en_path": out_by_lang.get("en") or plan.get("ext_en_path"),
            "pl_path": out_by_lang.get("pl") or plan.get("ext_pl_path"),
            "elapsed_s": round(time.monotonic() - st_time, 3),
            "error": err,
        }
        with state_lock:
            with state_path.open("a", encoding="utf-8", newline="\n") as sfh:
                sfh.write(json.dumps(result_rec, ensure_ascii=False) + "\n")
                sfh.flush()
                state_writes += 1
                if state_writes % 10 == 0:
                    os.fsync(sfh.fileno())
        return result_rec

    done_counter = 0
    total_plans = len(plans)
    max_workers = max(1, int(workers or 1))

    def _record_result(res: Dict[str, Any]) -> None:
        nonlocal done_counter
        done_counter += 1
        st = res.get("status")
        if st == "ok":
            stats["extracted_ok"] += 1
        elif st == "skipped":
            stats["skipped_resume"] += 1
        elif st == "timeout":
            stats["timeouts"] += 1
            stats["errors"] += 1
        else:
            stats["errors"] += 1
        if done_counter % 10 == 0 or done_counter == total_plans:
            elapsed = time.monotonic() - t0
            worked = stats["extracted_ok"] + stats["errors"]
            avg = elapsed / worked if worked > 0 else (elapsed / max(1, done_counter))
            remaining = max(0, total_plans - done_counter)
            eta_s = int(remaining * avg) if worked > 0 else 0
            eta_h = eta_s // 3600
            eta_m = (eta_s % 3600) // 60
            print(
                f"[EXTRACT] {done_counter}/{total_plans} "
                f"(ok={stats['extracted_ok']}, err={stats['errors']}, skipped={stats['skipped_resume']}, "
                f"avg={avg:.1f}s/file, ETA={eta_h}h {eta_m}m)",
                flush=True,
            )

    if max_workers == 1:
        for pl in plans:
            _record_result(_run_one(pl))
    else:
        with ThreadPoolExecutor(max_workers=max_workers) as pool:
            futs = [pool.submit(_run_one, pl) for pl in plans]
            for fut in as_completed(futs):
                _record_result(fut.result())

    stats["elapsed_seconds"] = round(time.monotonic() - t0, 2)
    return stats


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Resumable MKV subtitle track extractor (0.00 PLN).")
    parser.add_argument("--index", required=True, help="Path to corpus_index.jsonl")
    parser.add_argument("--out-dir", default=r"E:\corpus_analysis\extracted", help="Target directory outside repo")
    parser.add_argument("--mode", choices=("pairs", "all-pol", "all-eng"), default="pairs", help="Extraction mode")
    parser.add_argument("--workers", type=int, default=2, help="Parallel worker count (default: 2 for HDD safety)")
    parser.add_argument("--limit", type=int, default=0, help="Optional max MKVs to extract (0 = all)")
    parser.add_argument("--resume", action="store_true", help="Skip already extracted files from extract_state.jsonl")
    args = parser.parse_args(argv)

    stats = run_corpus_extraction(
        index_path=Path(args.index),
        out_dir=Path(args.out_dir),
        mode=args.mode,
        workers=args.workers,
        limit=args.limit,
        resume=args.resume,
    )
    print(
        f"CORPUS EXTRACT DONE: mode={stats['mode']} | planned={stats['planned']} | "
        f"ok={stats['extracted_ok']} | resumed={stats['skipped_resume']} | "
        f"errors={stats['errors']} (timeouts={stats['timeouts']}) | elapsed={stats['elapsed_seconds']}s",
        flush=True,
    )
    return 0 if stats["errors"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())

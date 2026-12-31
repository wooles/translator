# -*- coding: utf-8 -*-
"""
Shot-Cut Subtitle Snapping Module (Shot-Cut Snapper / Netflix AVT Standard).
Detects camera shot transitions using fast native FFmpeg scene filtering
and aligns subtitle timing boundaries (start/end) to shot cuts, eliminating
visual subtitle shot-bleed flicker across scene transitions.
"""

import os
import re
import subprocess
import time
from typing import Dict, List, Tuple, Optional, Any
import logging

from avt_formatter import is_ass_vector_drawing
from pipeline_logger import report_degradation

logger = logging.getLogger("scene_snapper")


class SceneShotSnapper:
    last_run_meta: Dict[str, Any] = {}
    last_run_meta_by_method: Dict[str, Dict[str, Any]] = {}

    @staticmethod
    def _record_run_meta(method: str, status: str, elapsed_sec: float, error: Optional[str] = None) -> None:
        meta = {
            "method": method,
            "status": status,
            "elapsed_sec": round(max(0.0, float(elapsed_sec)), 3),
            "error": error,
        }
        SceneShotSnapper.last_run_meta = meta
        SceneShotSnapper.last_run_meta_by_method[method] = dict(meta)

    @staticmethod
    def detect_scene_cuts_ffmpeg(
        video_path: str,
        threshold: float = 0.38,
        max_duration_sec: Optional[float] = None
    ) -> List[int]:
        """
        Detects timestamps of shot transitions in video (in milliseconds)
        using native FFmpeg filter 'scale=160:-2:flags=fast_bilinear,select=gt(scene,0.38)'
        with '-skip_frame noref' and '-map 0:v:0'.
        Executes at several hundred fps without full video rendering.
        """
        if not video_path or not os.path.exists(video_path):
            SceneShotSnapper._record_run_meta("detect_scene_cuts_ffmpeg", "error", 0.0, "video_path_not_found")
            return []

        cuts_ms: List[int] = []
        t0 = time.perf_counter()

        cmd = [
            "ffmpeg",
            "-hide_banner",
            "-nostats",
            "-skip_frame", "noref",
            "-i", video_path,
        ]
        if max_duration_sec:
            cmd.extend(["-t", str(max_duration_sec)])
        cmd.extend([
            "-map", "0:v:0",
            "-an",
            "-sn",
            "-dn",
            "-filter:v", f"scale=160:-2:flags=fast_bilinear,select='gt(scene,{threshold})',showinfo",
            "-f", "null",
            "-",
        ])

        try:
            # Execute process and capture stderr containing showinfo timestamps
            result = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="ignore",
                timeout=180
            )
            
            # FFmpeg showinfo pattern: pts_time:12.345
            for line in (result.stderr or "").splitlines():
                if "pts_time:" in line:
                    match = re.search(r"pts_time:([0-9\.]+)", line)
                    if match:
                        sec = float(match.group(1))
                        cuts_ms.append(int(sec * 1000))

            rc = getattr(result, "returncode", 0)
            if isinstance(rc, int) and rc != 0:
                SceneShotSnapper._record_run_meta("detect_scene_cuts_ffmpeg", "error", time.perf_counter() - t0, f"returncode={rc}")
            else:
                SceneShotSnapper._record_run_meta("detect_scene_cuts_ffmpeg", "ok", time.perf_counter() - t0, None)

        except subprocess.TimeoutExpired as e:
            SceneShotSnapper._record_run_meta("detect_scene_cuts_ffmpeg", "timeout", time.perf_counter() - t0, str(e))
            report_degradation("scene_snapper", "TimeoutExpired", f"detect_scene_cuts_ffmpeg: {e}")
            logger.warning(f"Could not extract scene cuts via FFmpeg (timeout): {e}")
        except Exception as e:
            SceneShotSnapper._record_run_meta("detect_scene_cuts_ffmpeg", "error", time.perf_counter() - t0, str(e))
            report_degradation("scene_snapper", type(e).__name__, f"detect_scene_cuts_ffmpeg: {e}")
            logger.warning(f"Could not extract scene cuts via FFmpeg: {e}")

        return sorted(list(set(cuts_ms)))

    @staticmethod
    def _is_top_or_sign_event(ev: Any) -> bool:
        """Returns True for signs/top-aligned overlays isolated from bottom dialogue layer."""
        raw_text = str(getattr(ev, "text", "") or "")
        if is_ass_vector_drawing(raw_text):
            return True
        style = str(getattr(ev, "style", "") or "").strip().lower()
        name = str(getattr(ev, "name", "") or getattr(ev, "actor", "") or "").strip().lower()
        text = raw_text.lower()
        if any(tok in style for tok in ("sign", "top", "title", "napis", "tytu", "karaoke", "song")):
            return True
        if style and re.search(r"\b(?:op|ed)\b", style):
            return True
        if name.startswith("sign") or name == "eptitle":
            return True
        return bool(re.search(r"\\(?:an[789]|pos\(|move\()", text))

    @classmethod
    def snap_subtitles_to_cuts(
        cls,
        events: List[Any],
        scene_cuts_ms: List[int],
        snap_window_ms: int = 250,
        min_duration_ms: int = 700
    ) -> Tuple[List[Any], int]:
        """
        Snaps start and end times of each subtitle event to the nearest shot transition
        if distance is within snap_window_ms (default ~250ms / 6 frames).
        
        Returns: (modified_events, snapped_count)
        """
        if not events or not scene_cuts_ms:
            return events, 0

        snapped_count = 0
        orig_timings = [
            (
                idx,
                getattr(e, "start", None),
                getattr(e, "end", None),
                cls._is_top_or_sign_event(e),
            )
            for idx, e in enumerate(events)
        ]

        for idx, ev in enumerate(events):
            if not hasattr(ev, "start") or not hasattr(ev, "end"):
                continue
            if is_ass_vector_drawing(getattr(ev, "text", "")):
                continue

            orig_start = ev.start
            orig_end = ev.end
            is_sign = orig_timings[idx][3]

            # Find earliest non-overlapping subsequent event & latest non-overlapping preceding event on the same layer (<= 20 ms tolerance)
            prev_same_layer_end: Optional[int] = None
            next_same_layer_start: Optional[int] = None
            for other_i, other_start, other_end, other_is_sign in orig_timings:
                if other_i == idx or other_start is None or other_end is None:
                    continue
                if other_is_sign != is_sign:
                    continue
                if other_start > orig_start and other_start >= orig_end - 20:
                    if next_same_layer_start is None or other_start < next_same_layer_start:
                        next_same_layer_start = other_start
                if other_end <= orig_start + 20 and other_start < orig_start:
                    eff_other_end = (
                        max(other_end, int(getattr(events[other_i], "end", other_end) or other_end))
                        if other_i < idx
                        else other_end
                    )
                    if prev_same_layer_end is None or eff_other_end > prev_same_layer_end:
                        prev_same_layer_end = eff_other_end

            # 1. Snap start timestamp (Standard 16.1: never snap backward across prev_same_layer_end)
            for cut in scene_cuts_ms:
                if abs(ev.start - cut) <= snap_window_ms:
                    if prev_same_layer_end is not None and cut < prev_same_layer_end:
                        continue
                    # Ensure subtitle duration does not drop below minimum
                    if (ev.end - cut) >= min_duration_ms:
                        ev.start = cut
                        snapped_count += 1
                        break

            # 2. Snap end timestamp (Netflix AVT Standard: 2 frames before cut to prevent ghost flashes)
            for cut in scene_cuts_ms:
                if abs(ev.end - cut) <= snap_window_ms:
                    target_end = max(ev.start + min_duration_ms, cut - 80)
                    if next_same_layer_start is not None:
                        target_end = min(target_end, max(ev.start + 1, next_same_layer_start))
                    if target_end > ev.start:
                        # CPS-Aware Safety Guard: ensure snapping does not spike CPS above readable limits (> 17.0 cps)
                        txt = getattr(ev, "plaintext", None) or getattr(ev, "text", "") or ""
                        clean_txt = re.sub(r"\{[^\}]*\}", "", txt).strip()
                        dur_s = max(0.05, (target_end - ev.start) / 1000.0)
                        post_cps = len(clean_txt) / dur_s if clean_txt else 0.0
                        if len(clean_txt) > 20 and post_cps > 17.0:
                            # Do not snap if it hurts human eye readability
                            continue
                        if target_end != orig_end:
                            ev.end = target_end
                            snapped_count += 1
                        break

            # Safeguard integrity
            if ev.end <= ev.start:
                ev.start = orig_start
                fallback_end = max(ev.start + min_duration_ms, orig_end)
                if next_same_layer_start is not None:
                    fallback_end = min(fallback_end, max(ev.start + 1, next_same_layer_start))
                ev.end = fallback_end

        return events, snapped_count

    @staticmethod
    def is_shot_boundary(
        event_start_ms: int,
        prev_event_end_ms: Optional[int],
        scene_cuts_ms: List[int],
        tolerance_ms: int = 400
    ) -> bool:
        """
        Determines whether a shot/camera transition occurred between the previous subtitle event
        and the current subtitle event, based on FFmpeg scene cut timestamps (0.00 PLN).
        """
        if not scene_cuts_ms or prev_event_end_ms is None:
            return False

        min_boundary = max(0, prev_event_end_ms - tolerance_ms)
        max_boundary = event_start_ms + tolerance_ms
        for cut in scene_cuts_ms:
            if min_boundary <= cut <= max_boundary:
                return True
        return False

    @staticmethod
    def detect_black_frames_ffmpeg(
        video_path: str,
        min_duration_sec: float = 0.15,
        pix_th: float = 0.10,
        max_duration_sec: Optional[float] = None
    ) -> List[Tuple[int, int]]:
        """
        Detects Fade to Black (eyecatch, commercial break, temporal transition) intervals
        in milliseconds using native FFmpeg filter 'blackdetect'. Executes at 0.00 PLN.
        Returns: List of (start_ms, end_ms).
        """
        if not video_path or not os.path.exists(video_path):
            SceneShotSnapper._record_run_meta("detect_black_frames_ffmpeg", "error", 0.0, "video_path_not_found")
            return []

        intervals: List[Tuple[int, int]] = []
        t0 = time.perf_counter()
        cmd = [
            "ffmpeg",
            "-hide_banner",
            "-nostats",
            "-skip_frame", "noref",
            "-i", video_path,
        ]
        if max_duration_sec:
            cmd.extend(["-t", str(max_duration_sec)])
        cmd.extend([
            "-map", "0:v:0",
            "-an",
            "-sn",
            "-dn",
            "-filter:v", f"scale=160:-2:flags=fast_bilinear,blackdetect=d={min_duration_sec}:pix_th={pix_th}",
            "-f", "null",
            "-",
        ])

        try:
            result = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="ignore",
                timeout=180
            )
            pattern = re.compile(r"black_start:([0-9\.]+)\s+black_end:([0-9\.]+)")
            for match in pattern.finditer(result.stderr or ""):
                b_start = int(float(match.group(1)) * 1000)
                b_end = int(float(match.group(2)) * 1000)
                intervals.append((b_start, b_end))
            rc = getattr(result, "returncode", 0)
            if isinstance(rc, int) and rc != 0:
                SceneShotSnapper._record_run_meta("detect_black_frames_ffmpeg", "error", time.perf_counter() - t0, f"returncode={rc}")
            else:
                SceneShotSnapper._record_run_meta("detect_black_frames_ffmpeg", "ok", time.perf_counter() - t0, None)
        except subprocess.TimeoutExpired as e:
            SceneShotSnapper._record_run_meta("detect_black_frames_ffmpeg", "timeout", time.perf_counter() - t0, str(e))
            report_degradation("scene_snapper", "TimeoutExpired", f"detect_black_frames_ffmpeg: {e}")
            logger.warning(f"Could not extract black frames via FFmpeg (timeout): {e}")
        except Exception as e:
            SceneShotSnapper._record_run_meta("detect_black_frames_ffmpeg", "error", time.perf_counter() - t0, str(e))
            report_degradation("scene_snapper", type(e).__name__, f"detect_black_frames_ffmpeg: {e}")
            logger.warning(f"Could not extract black frames via FFmpeg: {e}")

        return sorted(intervals, key=lambda x: x[0])

    @staticmethod
    def detect_scene_cuts_and_black_frames_ffmpeg(
        video_path: str,
        threshold: float = 0.38,
        min_duration_sec: float = 0.15,
        pix_th: float = 0.10,
        max_duration_sec: Optional[float] = None,
    ) -> Tuple[List[int], List[Tuple[int, int]]]:
        """
        Standard 15.5d: Single-pass fast FFmpeg detector extracting BOTH scene cuts (pts_time)
        and black fade intervals (black_start/black_end) in one invocation using
        `-skip_frame noref` + `-map 0:v:0` + `scale=160:-2:flags=fast_bilinear`.
        Populates `last_run_meta_by_method` for both `detect_scene_cuts_ffmpeg` and
        `detect_black_frames_ffmpeg`.
        """
        if not video_path or not os.path.exists(video_path):
            SceneShotSnapper._record_run_meta("detect_scene_cuts_ffmpeg", "error", 0.0, "video_path_not_found")
            SceneShotSnapper._record_run_meta("detect_black_frames_ffmpeg", "error", 0.0, "video_path_not_found")
            return [], []

        cuts_ms: List[int] = []
        intervals: List[Tuple[int, int]] = []
        t0 = time.perf_counter()

        cmd = [
            "ffmpeg",
            "-hide_banner",
            "-nostats",
            "-skip_frame", "noref",
            "-i", video_path,
        ]
        if max_duration_sec:
            cmd.extend(["-t", str(max_duration_sec)])
        cmd.extend([
            "-map", "0:v:0",
            "-an",
            "-sn",
            "-dn",
            "-filter:v",
            f"scale=160:-2:flags=fast_bilinear,blackdetect=d={min_duration_sec}:pix_th={pix_th},select='gt(scene,{threshold})',showinfo",
            "-f", "null",
            "-",
        ])

        try:
            result = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="ignore",
                timeout=180,
            )
            stderr_txt = result.stderr or ""
            for line in stderr_txt.splitlines():
                if "pts_time:" in line:
                    match = re.search(r"pts_time:([0-9\.]+)", line)
                    if match:
                        cuts_ms.append(int(float(match.group(1)) * 1000))
            black_pat = re.compile(r"black_start:([0-9\.]+)\s+black_end:([0-9\.]+)")
            for match in black_pat.finditer(stderr_txt):
                b_start = int(float(match.group(1)) * 1000)
                b_end = int(float(match.group(2)) * 1000)
                intervals.append((b_start, b_end))

            elapsed = time.perf_counter() - t0
            rc = getattr(result, "returncode", 0)
            if isinstance(rc, int) and rc != 0:
                err_s = f"returncode={rc}"
                SceneShotSnapper._record_run_meta("detect_scene_cuts_ffmpeg", "error", elapsed, err_s)
                SceneShotSnapper._record_run_meta("detect_black_frames_ffmpeg", "error", elapsed, err_s)
            else:
                SceneShotSnapper._record_run_meta("detect_scene_cuts_ffmpeg", "ok", elapsed, None)
                SceneShotSnapper._record_run_meta("detect_black_frames_ffmpeg", "ok", elapsed, None)
        except subprocess.TimeoutExpired as e:
            elapsed = time.perf_counter() - t0
            SceneShotSnapper._record_run_meta("detect_scene_cuts_ffmpeg", "timeout", elapsed, str(e))
            SceneShotSnapper._record_run_meta("detect_black_frames_ffmpeg", "timeout", elapsed, str(e))
            report_degradation("scene_snapper", "TimeoutExpired", f"detect_scene_cuts_and_black_frames_ffmpeg: {e}")
            logger.warning(f"Could not extract scene cuts/black frames via FFmpeg (timeout): {e}")
        except Exception as e:
            elapsed = time.perf_counter() - t0
            SceneShotSnapper._record_run_meta("detect_scene_cuts_ffmpeg", "error", elapsed, str(e))
            SceneShotSnapper._record_run_meta("detect_black_frames_ffmpeg", "error", elapsed, str(e))
            report_degradation("scene_snapper", type(e).__name__, f"detect_scene_cuts_and_black_frames_ffmpeg: {e}")
            logger.warning(f"Could not extract scene cuts/black frames via FFmpeg: {e}")

        return sorted(list(set(cuts_ms))), sorted(intervals, key=lambda x: x[0])

    @staticmethod
    def is_black_fade_boundary(
        event_start_ms: int,
        prev_event_end_ms: Optional[int],
        black_intervals_ms: List[Tuple[int, int]],
        tolerance_ms: int = 400
    ) -> bool:
        """
        Determines whether a Fade to Black occurred between the previous subtitle event
        and the current subtitle event (0.00 PLN).
        """
        if not black_intervals_ms or prev_event_end_ms is None:
            return False

        min_boundary = max(0, prev_event_end_ms - tolerance_ms)
        max_boundary = event_start_ms + tolerance_ms

        for b_start, b_end in black_intervals_ms:
            # Check if black interval falls between or overlaps the boundary
            if (min_boundary <= b_start <= max_boundary) or (min_boundary <= b_end <= max_boundary) or (b_start <= min_boundary and b_end >= max_boundary):
                return True
        return False

    @staticmethod
    def detect_silence_ffmpeg(
        audio_or_video_path: str,
        noise_db: float = -35.0,
        min_duration_sec: float = 0.3,
        max_duration_sec: Optional[float] = None
    ) -> List[Tuple[int, int]]:
        """
        Detects silent intervals in audio using native FFmpeg filter 'silencedetect' (0.00 PLN).
        Returns: List of (start_ms, end_ms).
        """
        if not audio_or_video_path or not os.path.exists(audio_or_video_path):
            return []

        silence_intervals: List[Tuple[int, int]] = []
        cmd = [
            "ffmpeg",
            "-hide_banner",
            "-nostats",
            "-i", audio_or_video_path,
            "-filter:a", f"silencedetect=noise={noise_db}dB:d={min_duration_sec}",
            "-f", "null",
            "-"
        ]
        if max_duration_sec:
            cmd.insert(4, "-t")
            cmd.insert(5, str(max_duration_sec))

        try:
            result = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="ignore",
                timeout=120
            )
            
            current_start: Optional[int] = None
            start_pat = re.compile(r"silence_start:\s*([0-9\.]+)")
            end_pat = re.compile(r"silence_end:\s*([0-9\.]+)")

            for line in result.stderr.splitlines():
                sm = start_pat.search(line)
                if sm:
                    current_start = int(float(sm.group(1)) * 1000)
                em = end_pat.search(line)
                if em and current_start is not None:
                    end_ms = int(float(em.group(1)) * 1000)
                    silence_intervals.append((current_start, end_ms))
                    current_start = None

        except Exception as e:
            logger.warning(f"Could not extract silence via FFmpeg: {e}")

        return sorted(silence_intervals, key=lambda x: x[0])

    @staticmethod
    def detect_keyframes_ffmpeg(
        video_path: str,
        max_duration_sec: Optional[float] = None
    ) -> List[int]:
        """
        Detects keyframe (I-frame) timestamps in milliseconds using native FFmpeg filter (0.00 PLN).
        """
        if not video_path or not os.path.exists(video_path):
            SceneShotSnapper._record_run_meta("detect_keyframes_ffmpeg", "error", 0.0, "video_path_not_found")
            return []

        keyframes_ms: List[int] = []
        t0 = time.perf_counter()
        cmd = [
            "ffmpeg",
            "-hide_banner",
            "-nostats",
            "-i", video_path,
            "-an",
            "-sn",
            "-dn",
            "-filter:v", "select='eq(pict_type\\,I)',showinfo",
            "-f", "null",
            "-"
        ]
        if max_duration_sec:
            cmd.insert(5, "-t")
            cmd.insert(6, str(max_duration_sec))

        try:
            result = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="ignore",
                timeout=120
            )
            for line in (result.stderr or "").splitlines():
                if "pts_time:" in line:
                    match = re.search(r"pts_time:([0-9\.]+)", line)
                    if match:
                        sec = float(match.group(1))
                        keyframes_ms.append(int(sec * 1000))
            rc = getattr(result, "returncode", 0)
            if isinstance(rc, int) and rc != 0:
                SceneShotSnapper._record_run_meta("detect_keyframes_ffmpeg", "error", time.perf_counter() - t0, f"returncode={rc}")
            else:
                SceneShotSnapper._record_run_meta("detect_keyframes_ffmpeg", "ok", time.perf_counter() - t0, None)
        except subprocess.TimeoutExpired as e:
            SceneShotSnapper._record_run_meta("detect_keyframes_ffmpeg", "timeout", time.perf_counter() - t0, str(e))
            report_degradation("scene_snapper", "TimeoutExpired", f"detect_keyframes_ffmpeg: {e}")
            logger.warning(f"Could not extract keyframes via FFmpeg (timeout): {e}")
        except Exception as e:
            SceneShotSnapper._record_run_meta("detect_keyframes_ffmpeg", "error", time.perf_counter() - t0, str(e))
            report_degradation("scene_snapper", type(e).__name__, f"detect_keyframes_ffmpeg: {e}")
            logger.warning(f"Could not extract keyframes via FFmpeg: {e}")

        return sorted(list(set(keyframes_ms)))

    @classmethod
    def snap_subtitles_to_cuts_and_keyframes(
        cls,
        events: List[Any],
        scene_cuts_ms: List[int],
        keyframes_ms: Optional[List[int]] = None,
        snap_window_ms: int = 250,
        keyframe_window_ms: int = 120,
        min_duration_ms: int = 700
    ) -> Tuple[List[Any], int]:
        """
        Snaps start/end to shot cuts first. If no shot cut is within snap_window_ms,
        snaps start timestamp to nearest preceding I-frame within keyframe_window_ms.
        """
        events, snapped_cuts = cls.snap_subtitles_to_cuts(
            events=events,
            scene_cuts_ms=scene_cuts_ms,
            snap_window_ms=snap_window_ms,
            min_duration_ms=min_duration_ms
        )
        if not keyframes_ms:
            return events, snapped_cuts

        snapped_keyframes = 0
        for ev in events:
            if not hasattr(ev, "start") or not hasattr(ev, "end"):
                continue
            if is_ass_vector_drawing(getattr(ev, "text", "")):
                continue

            # If start was not already snapped to a cut
            if not any(abs(ev.start - cut) <= 5 for cut in scene_cuts_ms):
                for kf in keyframes_ms:
                    if 0 <= (ev.start - kf) <= keyframe_window_ms:
                        if (ev.end - kf) >= min_duration_ms:
                            ev.start = kf
                            snapped_keyframes += 1
                            break

        return events, snapped_cuts + snapped_keyframes


SceneShotSnapper._orig_detect_scene_cuts_ffmpeg = SceneShotSnapper.detect_scene_cuts_ffmpeg
SceneShotSnapper._orig_detect_black_frames_ffmpeg = SceneShotSnapper.detect_black_frames_ffmpeg

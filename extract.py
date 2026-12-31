"""
Subtitle and video frame extraction module using ffmpeg and Pillow.
"""

import os
import re
import json
import logging
import subprocess
import tempfile
from pathlib import Path
from typing import List, Dict, Optional, Any, Tuple
from PIL import Image

logger = logging.getLogger(__name__)

def get_video_streams_info(video_path: str) -> Dict[str, Any]:
    """
    Retrieves audio and subtitle stream information from a video file using ffprobe/ffmpeg.
    """
    cmd = [
        "ffprobe",
        "-v", "quiet",
        "-print_format", "json",
        "-show_streams",
        "-show_format",
        video_path
    ]
    try:
        result = subprocess.run(cmd, capture_output=True, text=True, check=True, timeout=30)
        return json.loads(result.stdout)
    except Exception as e:
        logger.debug(f"ffprobe stream probe failed for {video_path}: {e}")
        # Standard 11.1 (LUKA-E1-03): Fallback parsing ffmpeg -i output
        try:
            ff_res = subprocess.run(["ffmpeg", "-i", video_path], capture_output=True, text=True, timeout=30)
            streams = []
            for line in (ff_res.stderr or "").splitlines():
                if "Stream #0:" in line and "Audio:" in line:
                    lang = "und"
                    if "(" in line and ")" in line:
                        lang_cand = line.split("(")[1].split(")")[0].strip().lower()
                        if len(lang_cand) in (2, 3):
                            lang = lang_cand
                    stream_idx = 0
                    m_idx = re.search(r"Stream #0:(\d+)", line)
                    if m_idx:
                        stream_idx = int(m_idx.group(1))
                    streams.append({
                        "index": stream_idx,
                        "codec_type": "audio",
                        "tags": {"language": lang}
                    })
            if streams:
                return {"streams": streams}
        except Exception as e2:
            logger.debug(f"ffmpeg stream fallback failed for {video_path}: {e2}")
        return {}

def list_subtitle_tracks(video_path: str) -> List[Dict[str, Any]]:
    """
    Returns a list of available subtitle tracks in a video file.
    """
    info = get_video_streams_info(video_path)
    sub_tracks = []
    if "streams" in info:
        sub_idx = 0
        for s in info["streams"]:
            if s.get("codec_type") == "subtitle":
                tags = s.get("tags", {})
                lang = tags.get("language", "und")
                title = tags.get("title", f"Track {sub_idx + 1}")
                codec = s.get("codec_name", "unknown")
                sub_tracks.append({
                    "sub_index": sub_idx,
                    "stream_index": s.get("index"),
                    "language": lang,
                    "title": title,
                    "codec": codec
                })
                sub_idx += 1
    return sub_tracks

def extract_embedded_subtitles(video_path: str, sub_index: int = 0, output_path: Optional[str] = None) -> str:
    """
    Extracts embedded subtitle track from video file into a deterministic .extracted.ass file or specified target path.
    Deterministic naming ensures 100% checkpoint consistency and prevents duplicate Profiler charges.
    """
    if not output_path:
        from pathlib import Path
        vp = Path(video_path)
        deterministic_path = vp.parent / f"{vp.stem}.extracted.ass"
        try:
            deterministic_path.touch(exist_ok=True)
            output_path = str(deterministic_path)
        except Exception:
            safe_stem = "".join(c for c in vp.stem if c.isalnum() or c in ("-", "_", " ", "."))
            temp_dir = Path(tempfile.gettempdir()) / "anime_translator_subs"
            temp_dir.mkdir(parents=True, exist_ok=True)
            output_path = str(temp_dir / f"{safe_stem}_track{sub_index}.extracted.ass")

    cmd = [
        "ffmpeg",
        "-y",
        "-i", video_path,
        "-map", f"0:s:{sub_index}",
        output_path
    ]
    subprocess.run(cmd, capture_output=True, text=True, check=True, timeout=120)
    return output_path

def extract_frame_at_timestamp(
    video_path: str,
    timestamp_ms: int,
    output_path: Optional[str] = None,
    max_width: int = 800
) -> str:
    """
    Extracts a video frame at a given timestamp (in milliseconds),
    optimizes its resolution and saves as JPEG.
    """
    if not output_path:
        tmp = tempfile.NamedTemporaryFile(suffix=".jpg", delete=False)
        tmp.close()
        output_path = tmp.name

    sec = max(0.0, timestamp_ms / 1000.0)
    # Extract and scale frame directly with ffmpeg for zero-overhead performance
    cmd = [
        "ffmpeg",
        "-y",
        "-ss", f"{sec:.3f}",
        "-i", video_path,
        "-vframes", "1",
        "-vf", f"scale='min({max_width},iw)':-2",
        "-q:v", "3",
        output_path
    ]
    try:
        subprocess.run(cmd, capture_output=True, text=True, check=True, timeout=30)
    except Exception:
        # Fallback if scale filter has syntax variance
        fallback_cmd = [
            "ffmpeg",
            "-y",
            "-ss", f"{sec:.3f}",
            "-i", video_path,
            "-vframes", "1",
            "-q:v", "3",
            output_path
        ]
        subprocess.run(fallback_cmd, capture_output=True, text=True, check=True, timeout=30)

    # Frame optimization with Pillow (progressive slim JPEG for sub-20ms upload)
    try:
        with Image.open(output_path) as img:
            img = img.convert("RGB")
            width, height = img.size
            if width > max_width:
                new_height = int((max_width / width) * height)
                img = img.resize((max_width, new_height), Image.Resampling.BILINEAR)
            img.save(output_path, "JPEG", quality=78, optimize=True, progressive=True, subsampling=2)
    except Exception:
        pass

    return output_path

def extract_audio_slice(
    video_path: str,
    start_ms: int,
    end_ms: int,
    output_path: Optional[str] = None,
    filter_profile: str = "speech",
) -> str:
    """
    Extracts a short audio slice (16kHz mono WAV) for a given scene/dialogue batch.
    Allows the Gemini multimodal model to directly hear original Japanese voice acting.
    """
    if not output_path:
        tmp = tempfile.NamedTemporaryFile(suffix=".wav", delete=False)
        tmp.close()
        output_path = tmp.name

    start_sec = max(0.0, (start_ms - 200) / 1000.0)  # 200ms voice onset buffer
    duration_sec = max(0.8, (end_ms - start_ms + 400) / 1000.0)  # release decay buffer

    # Standard 11.1 (LUKA-E1-02): prefer Japanese audio stream if available
    map_args = []
    try:
        streams_info = get_video_streams_info(video_path)
        for s in streams_info.get("streams", []):
            if s.get("codec_type") == "audio":
                lang = s.get("tags", {}).get("language", "").lower()
                if lang in ("jpn", "ja", "jp"):
                    map_args = ["-map", f"0:{s.get('index', 0)}"]
                    break
    except Exception:
        map_args = []

    # Fast seek with -ss before -i, 16kHz mono WAV
    cmd = [
        "ffmpeg",
        "-y",
        "-ss", f"{start_sec:.3f}",
        "-t", f"{duration_sec:.3f}",
        "-i", video_path,
        "-vn",
    ]
    if map_args:
        cmd.extend(map_args)
    if filter_profile == "wide":
        af_filter = "highpass=f=75,lowpass=f=3800"
    else:
        af_filter = "highpass=f=160,lowpass=f=3800"
    cmd.extend([
        "-af", af_filter,
        "-ac", "1",
        "-ar", "16000",
        output_path
    ])
    try:
        subprocess.run(cmd, capture_output=True, text=True, check=True, timeout=120)
        return output_path
    except Exception as e:
        if os.path.exists(output_path):
            try:
                os.remove(output_path)
            except OSError:
                pass
        raise e


_SRT_NON_DIALOGUE_TOKEN_RE = re.compile(
    r"(?:^|[\s_\-\(\)\[\]])(?:sign|signs|title|titles|caption|captions|song|songs|op\d*|ed\d*|lyrics?|screen|szyld|napis)(?:$|[\s_\-\(\)\[\]])",
    re.IGNORECASE,
)


def _is_srt_non_dialogue_event(ev: Any) -> bool:
    """Determines whether a segmented subtitle event is an on-screen sign or song."""
    if getattr(ev, "is_sign", False) or getattr(ev, "is_song", False):
        return True
    style_low = str(getattr(ev, "style", "") or "").lower()
    name_low = str(getattr(ev, "name", "") or "").lower()
    if _SRT_NON_DIALOGUE_TOKEN_RE.search(style_low) or _SRT_NON_DIALOGUE_TOKEN_RE.search(name_low):
        return True
    raw = str(getattr(ev, "text", "") or "")
    if re.search(r"\\(?:pos|move|clip|iclip|org|fad|t)\(", raw) or r"\p1" in raw:
        return True
    clean = re.sub(r"\{[^}]*\}|</?[^>]+>", "", raw).replace(r"\N", " ").replace("\n", " ").strip()
    if not clean:
        return True
    if any(sym in clean for sym in ("♪", "♫", "♬")):
        return True
    letters = re.findall(r"[A-Za-zĄĆĘŁŃÓŚŹŻąćęłńóśźż]", clean)
    has_lower = any(c.islower() for c in clean)
    if len(letters) >= 4 and not has_lower:
        return True
    if clean.startswith("[") and clean.endswith("]") and not has_lower:
        return True
    return False


def _normalize_srt_dialogue_text(text: str) -> str:
    """Normalizes EN dialogue text for duplicate adjacency comparison."""
    clean = re.sub(r"\{[^}]*\}|</?[^>]+>", "", text or "")
    clean = clean.replace(r"\N", " ").replace(r"\n", " ").replace(r"\h", " ").replace("\n", " ")
    return re.sub(r"\s+", " ", clean).strip().lower()


def merge_adjacent_duplicate_srt_dialogues(
    events: List[Any],
    max_gap_ms: int = 150,
) -> Tuple[List[Any], int]:
    """
    Standard 12.3.0 (G2): Post-segmentation deduplication for .srt sources.
    Merges consecutive dialogue events (excluding signs/songs) with identical normalized
    EN text and gap <= max_gap_ms (e.g. split around transient on-screen sign changes).
    """
    if not events:
        return [], 0
    merged: List[Any] = []
    merged_count = 0
    last_dlg_idx: Optional[int] = None

    for ev in events:
        if _is_srt_non_dialogue_event(ev):
            merged.append(ev)
            continue

        norm_curr = _normalize_srt_dialogue_text(str(getattr(ev, "text", "") or ""))
        if last_dlg_idx is not None and norm_curr:
            prev_ev = merged[last_dlg_idx]
            norm_prev = _normalize_srt_dialogue_text(str(getattr(prev_ev, "text", "") or ""))
            prev_start = int(getattr(prev_ev, "start", 0) or 0)
            prev_end = int(getattr(prev_ev, "end", 0) or 0)
            curr_start = int(getattr(ev, "start", 0) or 0)
            curr_end = int(getattr(ev, "end", 0) or 0)
            gap_ms = curr_start - prev_end
            if norm_curr == norm_prev and curr_start >= prev_start and gap_ms <= max_gap_ms:
                prev_ev.end = max(prev_end, curr_end)
                merged_count += 1
                continue

        merged.append(ev)
        last_dlg_idx = len(merged) - 1

    return merged, merged_count


def scan_en_quality_warnings(
    events: List[Any],
    allowed_catchphrases: Optional[Any] = None,
) -> List[Dict[str, Any]]:
    """
    Standard 12.3.0 (G2): Scans source EN events for technical OCR/fansub defects:
    double commas, unpaired straight quotes, broken control/replacement chars,
    and ungrounded trailing catchphrase markers outside known speaker/series scope.
    """
    if not events:
        return []
    allowed_low = {str(x).strip().lower() for x in (allowed_catchphrases or ()) if str(x).strip()}
    warnings: List[Dict[str, Any]] = []
    n = len(events)

    def _clean(ev_obj: Any) -> str:
        raw = str(getattr(ev_obj, "text", "") or "")
        c = re.sub(r"\{[^}]*\}|</?[^>]+>", "", raw)
        return re.sub(r"\s+", " ", c.replace(r"\N", " ").replace("\n", " ")).strip()

    cleaned_all = [_clean(ev) for ev in events]

    for idx, ev in enumerate(events):
        raw_t = str(getattr(ev, "text", "") or "")
        clean_t = cleaned_all[idx]
        if not clean_t:
            continue

        if ",," in clean_t:
            warnings.append(
                {
                    "code": "EN_QUALITY_WARNING",
                    "kind": "double_comma",
                    "line_id": idx,
                    "ass_idx": idx + 1,
                    "snippet": clean_t[:120],
                    "detail": f"Double comma artifact ',,' in EN event #{idx + 1}.",
                }
            )

        if clean_t.count('"') % 2 == 1:
            ev_start = int(getattr(ev, "start", 0) or 0)
            ev_end = int(getattr(ev, "end", 0) or 0)
            prev_closes = (
                idx > 0
                and cleaned_all[idx - 1].count('"') % 2 == 1
                and abs(ev_start - int(getattr(events[idx - 1], "end", 0) or 0)) <= 2500
            )
            next_closes = (
                idx + 1 < n
                and cleaned_all[idx + 1].count('"') % 2 == 1
                and abs(int(getattr(events[idx + 1], "start", 0) or 0) - ev_end) <= 2500
            )
            if not (prev_closes or next_closes):
                warnings.append(
                    {
                        "code": "EN_QUALITY_WARNING",
                        "kind": "unpaired_quote",
                        "line_id": idx,
                        "ass_idx": idx + 1,
                        "snippet": clean_t[:120],
                        "detail": f"Unpaired double quote in EN event #{idx + 1}.",
                    }
                )

        if "\ufffd" in clean_t or re.search(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", raw_t) or re.search(r"(?:^|\s)[|¦](?:\s|$)", clean_t):
            warnings.append(
                {
                    "code": "EN_QUALITY_WARNING",
                    "kind": "ocr_artifact",
                    "line_id": idx,
                    "ass_idx": idx + 1,
                    "snippet": clean_t[:120],
                    "detail": f"Truncated or invalid OCR character in EN event #{idx + 1}.",
                }
            )

        m_catch = re.search(r",\s*([a-z]{2,8})(?:\.|[!?,]+|$)", clean_t, re.IGNORECASE)
        if m_catch:
            cand_sfx = m_catch.group(1).lower()
            if cand_sfx in {"pon"} and cand_sfx not in allowed_low:
                spk_raw = str(getattr(ev, "name", "") or "").strip()
                if not spk_raw:
                    warnings.append(
                        {
                            "code": "EN_QUALITY_WARNING",
                            "kind": "stray_catchphrase_marker",
                            "line_id": idx,
                            "ass_idx": idx + 1,
                            "snippet": clean_t[:120],
                            "detail": f"Stray catchphrase suffix ', {cand_sfx}.' in anonymous EN event #{idx + 1}.",
                        }
                    )

    return warnings

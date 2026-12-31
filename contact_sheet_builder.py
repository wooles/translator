# -*- coding: utf-8 -*-
"""
Standard 13.x-2 (B6/G3 — Aggressive C+):
Builds 2x2 JPEG contact sheets (960x540) with high-contrast L#<id> badges
for 2nd-person dialogue lines in mixed-gender scenes, preserving the F1 Stable
Prefix Contract by formatting the visual index strictly as a prompt suffix.
"""

from __future__ import annotations

import logging
import os
import re
import tempfile
import unicodedata
from dataclasses import dataclass
from typing import Any, Callable, Dict, List, Optional, Tuple

from PIL import Image, ImageDraw, ImageFont
from pipeline_logger import report_degradation

logger = logging.getLogger("contact_sheet_builder")


@dataclass
class ContactSheetTarget:
    """Single 2P dialogue target scheduled for a 2x2 contact sheet tile."""

    local_id: int
    orig_idx: int
    timestamp_ms: int
    speaker: str
    reason: str


def is_contact_sheets_enabled() -> bool:
    """Returns True unless ENABLE_CONTACT_SHEET_2P explicitly disables 2x2 contact sheets."""
    raw = str(os.getenv("ENABLE_CONTACT_SHEET_2P", "true") or "").strip().lower()
    return raw not in ("false", "0", "off", "no")


def get_max_contact_sheets_per_batch() -> int:
    """Reads CONTACT_SHEET_2P_MAX_SHEETS (default 4 => up to 16 frames), clamped to [1, 8]."""
    raw = os.getenv("CONTACT_SHEET_2P_MAX_SHEETS", "4")
    try:
        val = int(str(raw).strip())
    except (TypeError, ValueError):
        val = 4
    return max(1, min(8, val))


def _sample_evenly(items: List[ContactSheetTarget], count: int) -> List[ContactSheetTarget]:
    """Selects `count` items distributed evenly across `items` while preserving order."""
    n = len(items)
    if count <= 0 or n == 0:
        return []
    if count >= n:
        return list(items)
    if count == 1:
        return [items[0]]
    chosen_indices: List[int] = []
    seen = set()
    for k in range(count):
        idx = int(round(k * (n - 1) / float(count - 1)))
        idx = max(0, min(n - 1, idx))
        if idx not in seen:
            seen.add(idx)
            chosen_indices.append(idx)
    if len(chosen_indices) < count:
        for idx in range(n):
            if idx not in seen:
                seen.add(idx)
                chosen_indices.append(idx)
                if len(chosen_indices) >= count:
                    break
    chosen_indices.sort()
    return [items[i] for i in chosen_indices]


def select_2p_contact_sheet_targets(
    batch_events: List[Tuple[int, Any, str, str]],
    *,
    line_metadata: List[Dict[str, Any]],
    max_targets: int = 16,
) -> List[ContactSheetTarget]:
    """
    Aggressive C+ selector for mixed-scene 2P lines:
    - Qualifies every non-sign, non-song, non-monologue, non-generic 2P line in a mixed-gender scene
      regardless of target_confidence.
    - Guarantees priority 0 to `uncertain_2p_mixed` lines before filling remaining slots evenly
      from `all_2p_mixed_c_plus`, returning targets sorted chronologically by `local_id`.
    """
    if not batch_events or not line_metadata or max_targets <= 0:
        return []

    uncertain_targets: List[ContactSheetTarget] = []
    certain_targets: List[ContactSheetTarget] = []

    for pos, entry in enumerate(batch_events):
        if pos >= len(line_metadata):
            break
        meta = line_metadata[pos] or {}
        if (
            meta.get("is_sign")
            or meta.get("is_song")
            or meta.get("is_internal_monologue")
        ):
            continue
        is_mixed = bool(meta.get("is_mixed_scene"))
        is_uncertain_num = bool(meta.get("is_uncertain_2p_number"))
        is_unverified_gender = bool(meta.get("is_unverified_gender_line"))
        is_2p_eligible = (
            (is_mixed or is_uncertain_num)
            and bool(meta.get("is_2p_line"))
            and not bool(meta.get("is_generic_2p"))
        )
        if not is_2p_eligible and not is_unverified_gender:
            continue

        orig_idx = int(entry[0])
        ev = entry[1]
        start_ms = int(getattr(ev, "start", 0) or 0)
        end_ms = int(getattr(ev, "end", start_ms) or start_ms)
        ts_ms = (start_ms + end_ms) // 2
        speaker = str(meta.get("speaker") or getattr(ev, "name", "") or "").strip()
        is_uncertain_mixed = is_2p_eligible and is_mixed and bool(meta.get("is_uncertain_2p"))
        is_uncertain_num_eff = is_2p_eligible and is_uncertain_num
        is_priority_uncertain = is_uncertain_mixed or is_uncertain_num_eff or is_unverified_gender
        if is_uncertain_mixed:
            reason = "uncertain_2p_mixed"
        elif is_uncertain_num_eff:
            reason = "uncertain_2p_number"
        elif is_unverified_gender:
            reason = "unverified_gender_visual"
        else:
            reason = "all_2p_mixed_c_plus"
        target = ContactSheetTarget(
            local_id=pos + 1,
            orig_idx=orig_idx,
            timestamp_ms=ts_ms,
            speaker=speaker,
            reason=reason,
        )
        if is_priority_uncertain:
            uncertain_targets.append(target)
        else:
            certain_targets.append(target)

    if len(uncertain_targets) >= max_targets:
        selected = _sample_evenly(uncertain_targets, max_targets)
    else:
        remaining = max_targets - len(uncertain_targets)
        selected = list(uncertain_targets) + _sample_evenly(certain_targets, remaining)

    selected.sort(key=lambda t: t.local_id)
    return selected


def _load_badge_font(font_size: int = 18) -> Any:
    """Loads a clean sans-serif TrueType font with deterministic fallback to Pillow default."""
    for font_cand in ("arialbd.ttf", "arial.ttf", "DejaVuSans-Bold.ttf", "DejaVuSans.ttf"):
        try:
            return ImageFont.truetype(font_cand, font_size)
        except Exception:
            continue
    try:
        return ImageFont.load_default(size=font_size)
    except TypeError:
        return ImageFont.load_default()


def _sanitize_badge_speaker(speaker: str, max_len: int = 14) -> str:
    if not speaker:
        return ""
    folded = unicodedata.normalize("NFKD", str(speaker)).encode("ascii", "ignore").decode("ascii")
    cleaned = re.sub(r"[^A-Za-z0-9_.\- ]+", "", folded).strip()
    return cleaned[:max_len].strip()


def build_2x2_contact_sheets(
    video_path: str,
    targets: List[ContactSheetTarget],
    *,
    frame_extractor: Optional[Callable[[str, int, int], str]] = None,
    tile_width: int = 480,
    tile_height: int = 270,
    jpeg_quality: int = 80,
) -> Tuple[List[str], List[Dict[str, Any]]]:
    """
    Extracts frames for `targets`, packs them into 2x2 JPEG contact sheets (default 960x540)
    with high-contrast `L#<id>` badges, and deletes intermediate single-frame temp files immediately.
    """
    if not targets:
        return [], []
    if frame_extractor is None:
        if not video_path or not os.path.exists(video_path):
            return [], []
        from extract import extract_frame_at_timestamp

        def _default_extractor(vp: str, ts: int, mw: int) -> str:
            return extract_frame_at_timestamp(video_path=vp, timestamp_ms=ts, max_width=mw)

        frame_extractor = _default_extractor

    sheet_paths: List[str] = []
    sheet_manifests: List[Dict[str, Any]] = []
    font = _load_badge_font(18)

    sheet_counter = 0
    for chunk_start in range(0, len(targets), 4):
        chunk = targets[chunk_start : chunk_start + 4]
        loaded_tiles: List[Tuple[ContactSheetTarget, Image.Image]] = []

        for t in chunk:
            extracted_path: Optional[str] = None
            try:
                extracted_path = frame_extractor(video_path, int(t.timestamp_ms), int(tile_width))
                if extracted_path and os.path.exists(extracted_path):
                    with Image.open(extracted_path) as raw_im:
                        tile_im = raw_im.convert("RGB")
                    loaded_tiles.append((t, tile_im))
            except Exception as exc:
                report_degradation(
                    "contact_sheet_builder",
                    type(exc).__name__,
                    f"tile L#{t.local_id} ts={t.timestamp_ms}ms: {exc}",
                )
                logger.debug(
                    "Pominięto klatkę kontaktówki 2x2 dla L#%s (ts=%sms)",
                    t.local_id,
                    t.timestamp_ms,
                    exc_info=True,
                )
            finally:
                if extracted_path and os.path.exists(extracted_path):
                    try:
                        os.remove(extracted_path)
                    except OSError:
                        pass

        if not loaded_tiles:
            continue

        canvas_w = 2 * int(tile_width)
        canvas_h = 2 * int(tile_height)
        canvas = Image.new("RGB", (canvas_w, canvas_h), (12, 12, 16))
        draw = ImageDraw.Draw(canvas)

        # Subtle grid dividers to delineate the 4 quadrants clearly
        draw.line([(tile_width, 0), (tile_width, canvas_h)], fill=(45, 45, 55), width=2)
        draw.line([(0, tile_height), (canvas_w, tile_height)], fill=(45, 45, 55), width=2)

        tiles_manifest: List[Dict[str, Any]] = []
        for slot_idx, (t, tile_im) in enumerate(loaded_tiles):
            row, col = divmod(slot_idx, 2)
            ox = col * tile_width
            oy = row * tile_height

            src_w, src_h = tile_im.size
            if src_w > 0 and src_h > 0:
                scale = min(tile_width / float(src_w), tile_height / float(src_h))
                new_w = max(1, int(round(src_w * scale)))
                new_h = max(1, int(round(src_h * scale)))
                resized = tile_im.resize((new_w, new_h), Image.Resampling.BILINEAR)
                px = ox + (tile_width - new_w) // 2
                py = oy + (tile_height - new_h) // 2
                canvas.paste(resized, (px, py))

            safe_spk = _sanitize_badge_speaker(t.speaker)
            badge_text = f"L#{t.local_id} [{safe_spk}]" if safe_spk else f"L#{t.local_id}"
            try:
                bbox = draw.textbbox((0, 0), badge_text, font=font)
                tw = max(1, bbox[2] - bbox[0])
                th = max(1, bbox[3] - bbox[1])
            except Exception:
                tw = max(40, len(badge_text) * 9)
                th = 18

            bx0 = ox + 6
            by0 = oy + 6
            bx1 = min(ox + tile_width - 4, bx0 + tw + 14)
            by1 = min(oy + tile_height - 4, by0 + th + 10)
            draw.rectangle([bx0, by0, bx1, by1], fill=(10, 10, 14), outline=(255, 224, 64), width=2)
            draw.text((bx0 + 7, by0 + 4), badge_text, fill=(255, 240, 120), font=font)

            tiles_manifest.append(
                {
                    "local_id": t.local_id,
                    "orig_idx": t.orig_idx,
                    "speaker": t.speaker,
                    "timestamp_ms": t.timestamp_ms,
                    "reason": t.reason,
                }
            )

        tmp_sheet = tempfile.NamedTemporaryFile(prefix="avt_cs2x2_", suffix=".jpg", delete=False)
        out_path = tmp_sheet.name
        tmp_sheet.close()
        try:
            canvas.save(out_path, format="JPEG", quality=int(jpeg_quality), optimize=True, progressive=True)
        except Exception as exc:
            try:
                os.remove(out_path)
            except OSError:
                pass
            report_degradation("contact_sheet_builder", type(exc).__name__, f"save sheet: {exc}")
            logger.debug("Zapis arkusza kontaktowego 2x2 nie powiódł się", exc_info=True)
            continue

        sheet_counter += 1
        sheet_paths.append(out_path)
        sheet_manifests.append(
            {
                "sheet_idx": sheet_counter,
                "path": out_path,
                "tiles": tiles_manifest,
            }
        )

    return sheet_paths, sheet_manifests


def format_contact_sheet_prompt_index(sheet_manifests: List[Dict[str, Any]]) -> str:
    """
    Formats a concise, positive visual index mapping L#<id> badges on attached 2x2 sheets
    to corresponding batch dialogue items. Appended at the end of F1 prompt_text so the
    static prefix remains byte-identical for Prompt Cache.
    """
    if not sheet_manifests:
        return ""
    lines: List[str] = [
        "--- Indeks wizyjny kontaktówek 2x2 (weryfikacja adresata w scenach mieszanych) ---",
        "Załączone arkusze kontaktowe 2x2 przedstawiają kadry przypisane etykietami L#<id> do odpowiadających im kwestii [ID: <id>]:",
    ]
    for sh in sheet_manifests:
        s_idx = sh.get("sheet_idx", 1)
        tiles = sh.get("tiles") or []
        tile_strs: List[str] = []
        for tl in tiles:
            lid = tl.get("local_id")
            spk = str(tl.get("speaker") or "").strip()
            tile_strs.append(f"L#{lid} ({spk})" if spk else f"L#{lid}")
        if tile_strs:
            lines.append(f"- Arkusz #{s_idx}: {', '.join(tile_strs)}")
    lines.append(
        "Wykorzystaj kadry L#<id> do bezpośredniego sprawdzenia z obrazu dwóch kwestii: "
        "(1) płeć adresata (dla wszystkich form rodzajowych kierowanych do rozmówcy — czasowników, "
        "orzeczników oraz rzeczownikowych wołaczy i epitetów) oraz "
        "(2) liczba odbiorców stojących przed mówcą (1 osoba -> l. poj., >= 2 osoby stojące razem jako grupa -> l. mn., "
        "nawet jeśli odezwała się tylko jedna z nich)."
    )
    return "\n".join(lines)

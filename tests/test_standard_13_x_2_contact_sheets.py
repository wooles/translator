"""Standard 13.x-2 (B6/G3 — Aggressive C+): 2x2 contact sheet tests (Z1-pure, 0.00 PLN)."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Dict, List, Optional

import pysubs2
import pytest
from PIL import Image

from contact_sheet_builder import (
    ContactSheetTarget,
    build_2x2_contact_sheets,
    format_contact_sheet_prompt_index,
    get_max_contact_sheets_per_batch,
    is_contact_sheets_enabled,
    select_2p_contact_sheet_targets,
)
from profiler import DramaticSequence, EpisodeProfile
from translator import MultimodalTranslator


class _MiniBible:
    def __init__(self, characters: Dict[str, Dict[str, Any]]):
        self.anime_title = "TestSeriesAlpha"
        self.slug = "test_series_alpha"
        self.characters = characters
        self.relations: Dict[str, str] = {}
        self.data = {"characters": characters, "relations": {}, "places": {}, "glossary": {}}

    def resolve_character_record(self, name: str) -> Optional[Dict[str, Any]]:
        low = str(name or "").strip().lower()
        for k, rec in self.characters.items():
            if k.lower() == low:
                return rec
        return None

    def get_character_gender(self, name: str, allow_generic_nouns: bool = False) -> Optional[str]:
        rec = self.resolve_character_record(name)
        return rec.get("gender") if isinstance(rec, dict) else None

    def get_declension_paradigm(self, name: str) -> None:
        return None


def _make_ev(
    start_ms: int,
    end_ms: int,
    actor: str,
    text: str,
    style: str = "Default",
    target_speaker: Optional[str] = None,
    target_confidence: Optional[float] = None,
    is_internal_monologue: bool = False,
) -> pysubs2.SSAEvent:
    ev = pysubs2.SSAEvent(start=start_ms, end=end_ms, style=style, name=actor, text=text)
    if target_speaker is not None:
        ev.target_speaker = target_speaker
        ev.target_actor = target_speaker
    if target_confidence is not None:
        ev.target_confidence = target_confidence
    if is_internal_monologue:
        ev.is_internal_monologue = True
    return ev


@pytest.mark.unit
def test_13x2_c_plus_selects_all_2p_lines_in_mixed_scene_regardless_of_confidence():
    batch_events = [
        (10, _make_ev(1000, 3000, "SpeakerA", "Did you really do that?"), "Did you really do that?", ""),
        (11, _make_ev(4000, 6000, "LordC", "You must leave right now.", target_speaker="LadyB", target_confidence=0.95), "You must leave right now.", ""),
        (12, _make_ev(7000, 9000, "GuardD", "Once you get used to it, it is easy."), "Once you get used to it, it is easy.", ""),
        (13, _make_ev(10000, 12000, "LadyB", "What are you thinking?", style="Italics", is_internal_monologue=True), "What are you thinking?", ""),
        (14, _make_ev(13000, 15000, "LadyB", "Did you bring the key?"), "Did you bring the key?", ""),
    ]
    line_metadata = [
        {"is_sign": False, "is_song": False, "is_internal_monologue": False, "is_mixed_scene": True, "is_2p_line": True, "is_generic_2p": False, "is_uncertain_2p": True, "speaker": "SpeakerA"},
        {"is_sign": False, "is_song": False, "is_internal_monologue": False, "is_mixed_scene": True, "is_2p_line": True, "is_generic_2p": False, "is_uncertain_2p": False, "speaker": "LordC"},
        {"is_sign": False, "is_song": False, "is_internal_monologue": False, "is_mixed_scene": True, "is_2p_line": True, "is_generic_2p": True, "is_uncertain_2p": True, "speaker": "GuardD"},
        {"is_sign": False, "is_song": False, "is_internal_monologue": True, "is_mixed_scene": True, "is_2p_line": True, "is_generic_2p": False, "is_uncertain_2p": True, "speaker": "LadyB"},
        {"is_sign": False, "is_song": False, "is_internal_monologue": False, "is_mixed_scene": False, "is_2p_line": True, "is_generic_2p": False, "is_uncertain_2p": True, "speaker": "LadyB"},
    ]

    targets = select_2p_contact_sheet_targets(batch_events, line_metadata=line_metadata, max_targets=16)
    assert [(t.local_id, t.orig_idx, t.timestamp_ms, t.speaker, t.reason) for t in targets] == [
        (1, 10, 2000, "SpeakerA", "uncertain_2p_mixed"),
        (2, 11, 5000, "LordC", "all_2p_mixed_c_plus"),
    ]

    # Priority cap test: 3 uncertain + 5 certain with max_targets=4 -> all 3 uncertain guaranteed!
    cap_events = [
        (i, _make_ev(i * 2000, i * 2000 + 1500, "SpeakerA", f"You heard {i}?"), f"You heard {i}?", "")
        for i in range(8)
    ]
    uncertain_positions = {1, 4, 7}
    cap_meta = [
        {
            "is_sign": False,
            "is_song": False,
            "is_internal_monologue": False,
            "is_mixed_scene": True,
            "is_2p_line": True,
            "is_generic_2p": False,
            "is_uncertain_2p": (i in uncertain_positions),
            "speaker": "SpeakerA",
        }
        for i in range(8)
    ]
    capped = select_2p_contact_sheet_targets(cap_events, line_metadata=cap_meta, max_targets=4)
    assert len(capped) == 4
    # Chronological order by local_id
    assert [t.local_id for t in capped] == sorted(t.local_id for t in capped)
    # All 3 uncertain targets (local_ids 2, 5, 8) MUST be present
    uncertain_ids_selected = {t.local_id for t in capped if t.reason == "uncertain_2p_mixed"}
    assert uncertain_ids_selected == {2, 5, 8}

    # Verify MultimodalTranslator._build_2p_contact_sheet_metadata end-to-end with enriched sequence
    bible = _MiniBible(
        {
            "SpeakerA": {"gender": "FEMALE"},
            "LadyB": {"gender": "FEMALE"},
            "LordC": {"gender": "MALE"},
            "GuardD": {"gender": "MALE"},
        }
    )
    seq_mixed = DramaticSequence(
        sequence_name="MixedHall",
        time_range="00:00:00 - 00:00:12",
        dramatic_summary="Mixed clash",
        dominant_tone="tense",
        characters_present=["SpeakerA", "LadyB", "LordC", "GuardD"],
        female_only_scene=False,
        male_only_scene=False,
        topology_type="POLYLOGUE",
    )
    seq_fem = DramaticSequence(
        sequence_name="TeaRoom",
        time_range="00:00:12 - 00:00:20",
        dramatic_summary="Female only",
        dominant_tone="calm",
        characters_present=["SpeakerA", "LadyB"],
        female_only_scene=True,
        male_only_scene=False,
        topology_type="DYAD",
    )
    profile = EpisodeProfile(dramatic_sequences=[seq_mixed, seq_fem])
    tr = MultimodalTranslator.__new__(MultimodalTranslator)
    tr.series_bible = bible
    tr.character_registry = {"SpeakerA": "kobieta", "LadyB": "kobieta", "LordC": "mężczyzna", "GuardD": "mężczyzna"}
    tr.style_report = None
    tr._active_episode_profile = profile

    built_meta = tr._build_2p_contact_sheet_metadata(batch_events, episode_profile=profile)
    built_targets = select_2p_contact_sheet_targets(batch_events, line_metadata=built_meta, max_targets=16)
    assert [(t.local_id, t.reason) for t in built_targets] == [
        (1, "uncertain_2p_mixed"),
        (2, "all_2p_mixed_c_plus"),
    ]


@pytest.mark.unit
def test_13x2_build_2x2_contact_sheets_creates_valid_960x540_jpegs_and_cleans_temp_frames(tmp_path: Path):
    created_temp_frames: List[Path] = []
    colors = [
        (180, 40, 40),
        (40, 180, 40),
        (40, 40, 180),
        (180, 180, 40),
        (180, 40, 180),
        (40, 180, 180),
    ]

    def _mock_extractor(video_path: str, ts_ms: int, max_width: int) -> str:
        idx = len(created_temp_frames)
        out_f = tmp_path / f"tmp_frame_{idx}.jpg"
        im = Image.new("RGB", (640, 360), colors[idx % len(colors)])
        im.save(out_f, format="JPEG", quality=85)
        created_temp_frames.append(out_f)
        return str(out_f)

    targets = [
        ContactSheetTarget(
            local_id=i + 1,
            orig_idx=100 + i,
            timestamp_ms=(i + 1) * 2000,
            speaker=("SpeakerA" if i % 2 == 0 else "LordC"),
            reason=("uncertain_2p_mixed" if i < 2 else "all_2p_mixed_c_plus"),
        )
        for i in range(6)
    ]

    sheet_paths, manifests = build_2x2_contact_sheets(
        video_path="synthetic_dummy.mkv",
        targets=targets,
        frame_extractor=_mock_extractor,
    )
    try:
        # Exactly 2 sheets: 4 tiles (L#1..L#4) + 2 tiles (L#5..L#6)
        assert len(sheet_paths) == 2
        assert len(manifests) == 2
        assert [t["local_id"] for t in manifests[0]["tiles"]] == [1, 2, 3, 4]
        assert [t["local_id"] for t in manifests[1]["tiles"]] == [5, 6]

        # All 6 intermediate temp frame files must have been removed
        assert len(created_temp_frames) == 6
        for tf in created_temp_frames:
            assert not tf.exists(), f"Temp frame not cleaned up: {tf}"

        # Both contact sheets must be valid 960x540 JPEGs with high-contrast badge in top-left corner of tile 0
        for sp in sheet_paths:
            assert os.path.exists(sp)
            with Image.open(sp) as im:
                assert im.format == "JPEG"
                assert im.size == (960, 540)
                # Verify bright yellow badge border pixel near (7, 7) differs clearly from raw frame background
                crop_badge = im.crop((6, 6, 90, 34))
                extrema = crop_badge.getextrema()
                # Yellow border/text gives strong R and G peaks (> 200) inside dark badge box
                assert extrema[0][1] > 200 and extrema[1][1] > 200
    finally:
        for sp in sheet_paths:
            if os.path.exists(sp):
                try:
                    os.remove(sp)
                except OSError:
                    pass


@pytest.mark.unit
def test_13x2_graceful_degradation_on_extractor_error_and_env_optout(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    call_counter = {"n": 0}
    created_files: List[Path] = []

    def _flaky_extractor(video_path: str, ts_ms: int, max_width: int) -> str:
        n = call_counter["n"]
        call_counter["n"] += 1
        if n == 1:
            raise RuntimeError("simulated ffmpeg decode error on frame 2")
        f = tmp_path / f"ok_{n}.jpg"
        Image.new("RGB", (480, 270), (60, 90, 120)).save(f, format="JPEG")
        created_files.append(f)
        return str(f)

    targets = [
        ContactSheetTarget(local_id=1, orig_idx=0, timestamp_ms=1000, speaker="SpeakerA", reason="uncertain_2p_mixed"),
        ContactSheetTarget(local_id=2, orig_idx=1, timestamp_ms=2000, speaker="LordC", reason="uncertain_2p_mixed"),
        ContactSheetTarget(local_id=3, orig_idx=2, timestamp_ms=3000, speaker="LadyB", reason="all_2p_mixed_c_plus"),
    ]
    sheet_paths, manifests = build_2x2_contact_sheets(
        video_path="synthetic.mkv",
        targets=targets,
        frame_extractor=_flaky_extractor,
    )
    try:
        assert len(sheet_paths) == 1
        assert len(manifests) == 1
        assert [t["local_id"] for t in manifests[0]["tiles"]] == [1, 3]
        for cf in created_files:
            assert not cf.exists()
    finally:
        for sp in sheet_paths:
            if os.path.exists(sp):
                os.remove(sp)

    # Environment switch tests
    monkeypatch.delenv("ENABLE_CONTACT_SHEET_2P", raising=False)
    assert is_contact_sheets_enabled() is True
    for off_val in ("false", "0", "off", "no", "FALSE"):
        monkeypatch.setenv("ENABLE_CONTACT_SHEET_2P", off_val)
        assert is_contact_sheets_enabled() is False
    monkeypatch.setenv("ENABLE_CONTACT_SHEET_2P", "true")
    assert is_contact_sheets_enabled() is True

    monkeypatch.delenv("CONTACT_SHEET_2P_MAX_SHEETS", raising=False)
    assert get_max_contact_sheets_per_batch() == 4
    monkeypatch.setenv("CONTACT_SHEET_2P_MAX_SHEETS", "0")
    assert get_max_contact_sheets_per_batch() == 1
    monkeypatch.setenv("CONTACT_SHEET_2P_MAX_SHEETS", "99")
    assert get_max_contact_sheets_per_batch() == 8
    monkeypatch.setenv("CONTACT_SHEET_2P_MAX_SHEETS", "invalid")
    assert get_max_contact_sheets_per_batch() == 4


@pytest.mark.unit
def test_13x2_prompt_index_appended_after_batch_preserving_stable_prefix():
    assert format_contact_sheet_prompt_index([]) == ""

    manifests = [
        {
            "sheet_idx": 1,
            "path": "sheet1.jpg",
            "tiles": [
                {"local_id": 20, "orig_idx": 171, "speaker": "SpeakerA", "timestamp_ms": 10000, "reason": "uncertain_2p_mixed"},
                {"local_id": 23, "orig_idx": 174, "speaker": "SpeakerA", "timestamp_ms": 14000, "reason": "uncertain_2p_mixed"},
                {"local_id": 25, "orig_idx": 176, "speaker": "LordC", "timestamp_ms": 18000, "reason": "all_2p_mixed_c_plus"},
            ],
        }
    ]
    index_block = format_contact_sheet_prompt_index(manifests)
    assert "Indeks wizyjny kontaktówek 2x2" in index_block
    assert "Arkusz #1: L#20 (SpeakerA), L#23 (SpeakerA), L#25 (LordC)" in index_block

    # Verify Stable Prefix Contract: appending suffix after _prepare_batch_prompt never mutates prefix
    bible = _MiniBible({"SpeakerA": {"gender": "FEMALE"}, "LordC": {"gender": "MALE"}})
    tr = MultimodalTranslator.__new__(MultimodalTranslator)
    tr.series_bible = bible
    tr.character_registry = {"SpeakerA": "kobieta", "LordC": "mężczyzna"}
    tr.combined_glossary = {}
    tr.tm = None
    tr.profiler = None
    tr.style_report = None
    tr.keep_honorifics = False
    tr.scene_is_female_only = False
    tr.scene_has_male = True
    tr.scene_cuts_ms = []
    tr.episode_scene_genders = {}
    tr.episode_scene_polylogues = {}
    tr.actor_gender_consensus = {}
    tr._episode_knowledge_cached = False
    tr._active_episode_profile = None
    tr._sticky_tv_by_sequence = {}
    tr._sticky_tv_last_ms = {}
    tr.series_title = "TestSeriesAlpha"

    ev0 = _make_ev(1000, 3000, "SpeakerA", "Did you see that?")
    base_prompt = tr._prepare_batch_prompt(
        batch_events=[(0, ev0, ev0.text, "")],
        history_context=[],
        series_bible_str="=== STATIC BIBLE PREFIX ===",
    )
    prompt_with_sheets = f"{base_prompt}\n\n{index_block}"
    marker = "Kwestia [ID: 1]"
    assert marker in base_prompt
    prefix_before = base_prompt.split(marker, 1)[0]
    prefix_after = prompt_with_sheets.split(marker, 1)[0]
    assert prefix_after == prefix_before
    assert prompt_with_sheets.index(marker) < prompt_with_sheets.index("Indeks wizyjny kontaktówek 2x2")

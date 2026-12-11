# -*- coding: utf-8 -*-
"""Standard 12.3.2 #6: Calibration tests for K15 (D9) female-subgroup 1st-person plural (Z1-pure, 0.00 PLN)."""

from __future__ import annotations

from pathlib import Path

import pysubs2
import pytest

from profiler import DramaticSequence, EpisodeProfile
from series_memory import SeriesBible
from translator import (
    MultimodalTranslator,
    _apply_k15_dramatic_sequence_telemetry_guard,
    _build_k15_recent_spoken_context,
)


def _make_synth_bible(tmp_path: Path, name: str = "SynthSeries1232K15") -> SeriesBible:
    sb = SeriesBible(name, storage_dir=tmp_path)
    for cname, gen, gram in (
        ("HeroMale", "MALE", "MASCULINE"),
        ("OtherMale", "MALE", "MASCULINE"),
        ("HeroineA", "FEMALE", "FEMININE"),
        ("HeroineB", "FEMALE", "FEMININE"),
        ("HeroineC", "FEMALE", "FEMININE"),
        ("HeroineD", "FEMALE", "FEMININE"),
    ):
        sb.data["characters"][cname] = {
            "name": cname,
            "gender": gen,
            "grammatical_gender": gram,
            "priority": "P0",
            "has_verified_gender": True,
            "aliases": [cname],
        }
    return sb


def _make_translator_stub(tmp_path: Path, sb: SeriesBible) -> MultimodalTranslator:
    tr = MultimodalTranslator(api_key="mock_key_z1_test", model="gemini-4-hydrogen", enable_verifier=False)
    tr.series_bible = sb
    tr.character_registry = {
        cname: ("mężczyzna" if str(cdata.get("gender", "")).upper() == "MALE" else "kobieta")
        for cname, cdata in sb.data.get("characters", {}).items()
    }
    tr.combined_glossary = {}
    tr.scene_cuts_ms = []
    tr.episode_scene_genders = {}
    tr.episode_scene_polylogues = {}
    tr.scene_is_female_only = False
    tr.scene_has_male = True
    tr.actor_gender_consensus = {}
    tr.profiler = None
    tr.tm = None
    tr._batch0_cache_telemetry_reported = True
    tr.trace_dir = str(tmp_path)
    return tr


@pytest.mark.unit
def test_6a_exclusive_female_we_after_male_2p_you_preserves_non_virile(tmp_path: Path):
    sb = _make_synth_bible(tmp_path)
    seq_large = DramaticSequence(
        sequence_name="Mixed Plaza",
        time_range="00:00:00 - 00:01:00",
        dramatic_summary="Mixed group exchange after magic revelation.",
        dominant_tone="Surprised",
        characters_present=["OtherMale", "HeroMale", "HeroineA", "HeroineB", "HeroineC", "HeroineD"],
        female_only_scene=False,
        male_only_scene=False,
        topology_type="POLYLOGUE",
    )
    recent_ctx_large = [
        {
            "speaker": "HeroMale",
            "speaker_gender": "MASCULINE",
            "en_text": "You mean you've really been using magic all this time?!",
            "start_ms": 10000,
            "end_ms": 12600,
        },
        {
            "speaker": "HeroineA",
            "speaker_gender": "FEMININE",
            "en_text": "Well, yeah.",
            "start_ms": 12600,
            "end_ms": 13600,
        },
    ]
    for init_pl_grp in ("NON_VIRILE", "VIRILE", None):
        res = _apply_k15_dramatic_sequence_telemetry_guard(
            active_seq=seq_large,
            en_text="We used a ton against the monster.",
            speaker_name="HeroineB",
            speaker_gender_gram="FEMININE",
            target_name="HeroMale",
            target_gender_gram="MASCULINE",
            target_conf=1.0,
            addressee_cat="mężczyzna",
            pl_grp=init_pl_grp,
            you_grp=None,
            polylogue="POLYLOGUE (n=6)",
            series_bible=sb,
            recent_spoken_context=recent_ctx_large,
            curr_start_ms=13600,
        )
        assert res["pl_grp"] == "NON_VIRILE", f"Failed for init_pl_grp={init_pl_grp}"
        assert res["female_subgroup_we_protected"] is True

    # Also works with just 2 females + 1 male when Signal A3 triggers
    seq_small = DramaticSequence(
        sequence_name="Small Mixed Group",
        time_range="00:00:00 - 00:01:00",
        dramatic_summary="Trio conversation.",
        dominant_tone="Casual",
        characters_present=["HeroMale", "HeroineA", "HeroineB"],
        female_only_scene=False,
        male_only_scene=False,
        topology_type="POLYLOGUE",
    )
    recent_ctx_small = [
        {
            "speaker": "HeroMale",
            "speaker_gender": "MASCULINE",
            "en_text": "Did you two use magic?",
            "start_ms": 20000,
            "end_ms": 21500,
        }
    ]
    res_small = _apply_k15_dramatic_sequence_telemetry_guard(
        active_seq=seq_small,
        en_text="We used a ton.",
        speaker_name="HeroineA",
        speaker_gender_gram="FEMININE",
        target_name="HeroMale",
        target_gender_gram="MASCULINE",
        target_conf=1.0,
        addressee_cat="mężczyzna",
        pl_grp="NON_VIRILE",
        you_grp=None,
        polylogue="POLYLOGUE (n=3)",
        series_bible=sb,
        recent_spoken_context=recent_ctx_small,
        curr_start_ms=22000,
    )
    assert res_small["pl_grp"] == "NON_VIRILE"
    assert res_small["female_subgroup_we_protected"] is True


@pytest.mark.unit
def test_6b_explicit_female_subgroup_marker_and_contrast_with_sole_male(tmp_path: Path):
    sb = _make_synth_bible(tmp_path)
    seq_mixed = DramaticSequence(
        sequence_name="Mixed Briefing",
        time_range="00:00:00 - 00:01:00",
        dramatic_summary="Mixed participants.",
        dominant_tone="Determined",
        characters_present=["HeroMale", "OtherMale", "HeroineA", "HeroineB"],
        female_only_scene=False,
        male_only_scene=False,
        topology_type="POLYLOGUE",
    )
    # Signal A1: explicit female subgroup marker ("We girls ...")
    res_a1 = _apply_k15_dramatic_sequence_telemetry_guard(
        active_seq=seq_mixed,
        en_text="We girls can handle this.",
        speaker_name="HeroineA",
        speaker_gender_gram="FEMININE",
        target_name="HeroMale",
        target_gender_gram="MASCULINE",
        target_conf=1.0,
        addressee_cat="mężczyzna",
        pl_grp="VIRILE",
        you_grp=None,
        polylogue="POLYLOGUE (n=4)",
        series_bible=sb,
    )
    assert res_a1["pl_grp"] == "NON_VIRILE"
    assert res_a1["female_subgroup_we_protected"] is True

    # Signal A2: contrast 'we' vs 'you' addressed to the sole male in the sequence
    seq_sole_male = DramaticSequence(
        sequence_name="Three Way Debate",
        time_range="00:00:00 - 00:01:00",
        dramatic_summary="One male and two females.",
        dominant_tone="Tense",
        characters_present=["HeroMale", "HeroineA", "HeroineB"],
        female_only_scene=False,
        male_only_scene=False,
        topology_type="POLYLOGUE",
    )
    res_a2 = _apply_k15_dramatic_sequence_telemetry_guard(
        active_seq=seq_sole_male,
        en_text="We never asked you for help.",
        speaker_name="HeroineA",
        speaker_gender_gram="FEMININE",
        target_name="HeroMale",
        target_gender_gram="MASCULINE",
        target_conf=1.0,
        addressee_cat="mężczyzna",
        pl_grp="NON_VIRILE",
        you_grp=None,
        polylogue="POLYLOGUE (n=3)",
        series_bible=sb,
    )
    assert res_a2["pl_grp"] == "NON_VIRILE"
    assert res_a2["female_subgroup_we_protected"] is True


@pytest.mark.unit
def test_6c_large_female_subgroup_3plus_without_exclusive_cue_neutralizes_forced_virile(tmp_path: Path):
    sb = _make_synth_bible(tmp_path)
    seq_3f = DramaticSequence(
        sequence_name="Large Mixed Room",
        time_range="00:00:00 - 00:01:00",
        dramatic_summary="Three females and one male.",
        dominant_tone="Focused",
        characters_present=["HeroMale", "HeroineA", "HeroineB", "HeroineC"],
        female_only_scene=False,
        male_only_scene=False,
        topology_type="POLYLOGUE",
    )
    res = _apply_k15_dramatic_sequence_telemetry_guard(
        active_seq=seq_3f,
        en_text="We can't detect his aura.",
        speaker_name="HeroineB",
        speaker_gender_gram="FEMININE",
        target_name="HeroineA",
        target_gender_gram="FEMININE",
        target_conf=1.0,
        addressee_cat="kobieta",
        pl_grp="NON_VIRILE",
        you_grp=None,
        polylogue="POLYLOGUE (n=4)",
        series_bible=sb,
    )
    assert res["pl_grp"] is None
    assert res["female_subgroup_we_protected"] is True


@pytest.mark.unit
def test_6d_d9_regression_guard_2_females_1_male_still_forces_virile(tmp_path: Path):
    sb = _make_synth_bible(tmp_path)
    seq_2f_1m = DramaticSequence(
        sequence_name="Small Squad",
        time_range="00:00:00 - 00:01:00",
        dramatic_summary="Two females and one male.",
        dominant_tone="Serious",
        characters_present=["HeroineA", "HeroineB", "HeroMale"],
        female_only_scene=False,
        male_only_scene=False,
        topology_type="POLYLOGUE",
    )
    res = _apply_k15_dramatic_sequence_telemetry_guard(
        active_seq=seq_2f_1m,
        en_text="We'd track them down.",
        speaker_name="HeroineA",
        speaker_gender_gram="FEMININE",
        target_name="HeroineB",
        target_gender_gram="FEMININE",
        target_conf=1.0,
        addressee_cat="kobieta",
        pl_grp="NON_VIRILE",
        you_grp=None,
        polylogue="POLYLOGUE (n=3)",
        series_bible=sb,
    )
    assert res["pl_grp"] == "VIRILE"
    assert res["female_subgroup_we_protected"] is False


@pytest.mark.unit
def test_6e_e2e_prepare_batch_prompt_protects_exclusive_female_we_in_mixed_polylogue(tmp_path: Path):
    sb = _make_synth_bible(tmp_path)
    tr = _make_translator_stub(tmp_path, sb)

    ep_profile = EpisodeProfile(
        setting_and_era="Fantasy town square",
        relationship_notes="HeroMale travels with HeroineA, HeroineB, HeroineC.",
        dramatic_sequences=[
            DramaticSequence(
                sequence_name="Mixed Confrontation",
                time_range="00:00:00 - 00:01:00",
                dramatic_summary="Mixed polylogue with magic discussion.",
                dominant_tone="Energetic",
                characters_present=["OtherMale", "HeroMale", "HeroineA", "HeroineB", "HeroineC", "HeroineD"],
                female_only_scene=False,
                male_only_scene=False,
                topology_type="POLYLOGUE",
            )
        ],
    )
    tr._active_episode_profile = ep_profile

    ev1 = pysubs2.SSAEvent(
        start=10000,
        end=12600,
        style="Default",
        name="HeroMale",
        text="You mean you've really been using magic all this time?!",
    )
    ev2 = pysubs2.SSAEvent(
        start=12600,
        end=13600,
        style="Default",
        name="HeroineA",
        text="Well, yeah.",
    )
    ev3 = pysubs2.SSAEvent(
        start=13600,
        end=15700,
        style="Default",
        name="HeroineB",
        text="We used a ton against the monster.",
    )
    tr.episode_scene_genders = {0: "mężczyzna", 1: "kobieta", 2: "kobieta"}
    tr.episode_scene_polylogues = {
        0: "POLYLOGUE (n=6)",
        1: "POLYLOGUE (n=6)",
        2: "POLYLOGUE (n=6)",
    }

    batch = [
        (0, ev1, ev1.text, ""),
        (1, ev2, ev2.text, ""),
        (2, ev3, ev3.text, ""),
    ]

    # Verify helper directly first
    ctx = _build_k15_recent_spoken_context(batch, 2, ev3.start, series_bible=sb, episode_profile=ep_profile)
    assert len(ctx) == 2
    assert ctx[0]["speaker"] == "HeroMale" and ctx[0]["speaker_gender"] == "MASCULINE"
    assert ctx[1]["speaker"] == "HeroineA" and ctx[1]["speaker_gender"] == "FEMININE"

    prompt_txt = tr._prepare_batch_prompt(
        batch_events=batch,
        history_context=[],
        episode_profile=ep_profile,
    )
    # Isolate HeroineB's block (ID: 3)
    marker = "Kwestia [ID: 3]"
    assert marker in prompt_txt
    block_3 = prompt_txt.split(marker, 1)[1]
    assert "Grupa_1os_lm: NON_VIRILE" in block_3
    assert "Grupa_1os_lm: VIRILE" not in block_3

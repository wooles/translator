# -*- coding: utf-8 -*-
"""
Non-tautological Z1-pure tests for Standard 12.3.2 #1 (B5):
Guard against false plural splits on the English singular idiom 'you all right'
implemented purely in translator.py (0 B diff in scene_discourse.py, 0.00 PLN).
"""

from __future__ import annotations

from types import SimpleNamespace

import pysubs2
import pytest

from scene_discourse import SceneDiscourseGraph
from series_memory import SeriesBible
from translator import (
    MultimodalTranslator,
    _is_spurious_plural_you_all_right,
    _repair_false_plural_you_all_right_topology,
)


def _make_synthetic_bible() -> SeriesBible:
    sb = SeriesBible(slug="test_b5_synthetic", db_path=":memory:")
    sb.data["characters"] = {
        "SpeakerA": {
            "gender": "MALE",
            "grammatical_gender": "MASCULINE",
            "priority": "P0",
            "has_verified_gender": True,
            "confidence": 0.99,
            "aliases": ["SpeakerA"],
            "description": "MĘŻCZYZNA",
        },
        "HeroineB": {
            "gender": "FEMALE",
            "grammatical_gender": "FEMININE",
            "priority": "P0",
            "has_verified_gender": True,
            "confidence": 0.99,
            "aliases": ["HeroineB"],
            "description": "KOBIETA",
        },
        "CompanionC": {
            "gender": "MALE",
            "grammatical_gender": "MASCULINE",
            "priority": "P0",
            "has_verified_gender": True,
            "confidence": 0.99,
            "aliases": ["CompanionC"],
            "description": "MĘŻCZYZNA",
        },
        "GuardD": {
            "gender": "MALE",
            "grammatical_gender": "MASCULINE",
            "priority": "P0",
            "has_verified_gender": True,
            "confidence": 0.99,
            "aliases": ["GuardD"],
            "description": "MĘŻCZYZNA",
        },
    }
    sb._rebuild_actor_aliases_index()
    return sb


@pytest.mark.unit
def test_1a_spurious_you_all_right_detector_precision():
    # Singular idiom cases -> True
    for line in (
        "Are you all right?",
        "You all right?",
        "Hey, are you all right?",
        r"{\i1}Are you\Nall right?{\i0}",
    ):
        assert _is_spurious_plural_you_all_right(line) is True, f"Expected spurious plural on {line!r}"

    # Real EN plural / dual cues -> False
    for line in (
        "Are you all right, everyone?",
        "Are you guys all right?",
        "Are you two all right?",
        "Are you all right, folks?",
        "Are you all right? Tell all of you to stay back.",
    ):
        assert _is_spurious_plural_you_all_right(line) is False, f"True plural/dual stripped on {line!r}"

    # JP audio plural/dual ground truth overrides EN idiom -> False
    assert _is_spurious_plural_you_all_right("Are you all right?", jp_audio="みんな大丈夫か") is False
    assert _is_spurious_plural_you_all_right("Are you all right?", jp_audio="君たち大丈夫か") is False
    assert _is_spurious_plural_you_all_right("Are you all right?", jp_audio="お二人とも大丈夫？") is False

    # Singular JP audio keeps spurious detection -> True
    assert _is_spurious_plural_you_all_right("Are you all right?", jp_audio="大丈夫か？") is True


@pytest.mark.unit
def test_1b_real_scene_discourse_plus_b5_repair_preserves_vocative_addressee():
    sb = _make_synthetic_bible()
    evs = [
        pysubs2.SSAEvent(start=1000, end=2500, style="Default", name="HeroineB", text="My older sister?!"),
        pysubs2.SSAEvent(start=4050, end=5480, style="Default", name="SpeakerA", text="HeroineB!"),
        pysubs2.SSAEvent(start=6040, end=7530, style="Default", name="SpeakerA", text="Are you all right?"),
        pysubs2.SSAEvent(start=7530, end=8900, style="Default", name="HeroineB", text="Th-Thank you."),
        pysubs2.SSAEvent(start=9200, end=10600, style="Default", name="CompanionC", text="Watch the door!"),
    ]

    turns = SceneDiscourseGraph.build_discourse_topology(evs, series_bible=sb)

    # Non-tautological proof: untouched scene_discourse.py produces false PLURAL on ev2
    assert getattr(evs[1], "target_speaker", None) == "HeroineB"
    assert getattr(evs[1], "vocative_lock", False) is True
    assert getattr(evs[2], "addressee_number", None) == "PLURAL"
    assert getattr(evs[2], "is_plural", False) is True

    repaired = _repair_false_plural_you_all_right_topology(evs, discourse_turns=turns, series_bible=sb)
    assert repaired == 1

    # Event 2 repaired to singular with restored vocative addressee
    assert getattr(evs[2], "addressee_number", None) == "SINGULAR"
    assert getattr(evs[2], "is_plural", True) is False
    assert getattr(evs[2], "target_speaker", None) == "HeroineB"
    assert getattr(evs[2], "target_actor", None) == "HeroineB"
    assert getattr(evs[2], "target_gender", None) == "FEMALE"
    assert float(getattr(evs[2], "target_confidence", 0.0) or 0.0) >= 0.95
    assert getattr(evs[2], "vocative_lock", False) is True

    # Matching turn in discourse_turns synchronized for flight_recorder.log_scene_discourse
    ev2_turns = [t for t in turns if evs[2] in getattr(t, "events", [])]
    assert len(ev2_turns) == 1
    t2 = ev2_turns[0]
    assert t2.addressee_number == "SINGULAR"
    assert t2.is_plural is False
    assert t2.target_speaker == "HeroineB"
    assert t2.target_gender == "FEMALE"
    assert t2.vocative_lock is True


@pytest.mark.unit
def test_1c_true_plural_you_all_right_everyone_not_stripped():
    sb = _make_synthetic_bible()

    # Case 1: EN explicit plural cue ("everyone")
    evs_en = [
        pysubs2.SSAEvent(start=1000, end=2500, style="Default", name="HeroineB", text="Watch out!"),
        pysubs2.SSAEvent(start=4050, end=5480, style="Default", name="SpeakerA", text="HeroineB!"),
        pysubs2.SSAEvent(start=6040, end=7530, style="Default", name="SpeakerA", text="Are you all right, everyone?"),
    ]
    turns_en = SceneDiscourseGraph.build_discourse_topology(evs_en, series_bible=sb)
    assert getattr(evs_en[2], "addressee_number", None) == "PLURAL"
    repaired_en = _repair_false_plural_you_all_right_topology(evs_en, discourse_turns=turns_en, series_bible=sb)
    assert repaired_en == 0
    assert getattr(evs_en[2], "addressee_number", None) == "PLURAL"
    assert getattr(evs_en[2], "is_plural", False) is True

    # Case 2: JP audio ground truth ("みんな大丈夫？")
    evs_jp = [
        pysubs2.SSAEvent(start=1000, end=2500, style="Default", name="HeroineB", text="Watch out!"),
        pysubs2.SSAEvent(start=4050, end=5480, style="Default", name="SpeakerA", text="HeroineB!"),
        pysubs2.SSAEvent(start=6040, end=7530, style="Default", name="SpeakerA", text="Are you all right?"),
    ]
    turns_jp = SceneDiscourseGraph.build_discourse_topology(evs_jp, series_bible=sb)
    assert getattr(evs_jp[2], "addressee_number", None) == "PLURAL"
    repaired_jp = _repair_false_plural_you_all_right_topology(
        evs_jp,
        discourse_turns=turns_jp,
        series_bible=sb,
        whisper_by_idx={2: "みんな大丈夫？"},
    )
    assert repaired_jp == 0
    assert getattr(evs_jp[2], "addressee_number", None) == "PLURAL"
    assert getattr(evs_jp[2], "is_plural", False) is True


@pytest.mark.unit
def test_1d_dyadic_fallback_when_no_prior_vocative():
    sb = _make_synthetic_bible()
    evs = [
        pysubs2.SSAEvent(start=1000, end=2200, style="Default", name="HeroineB", text="Ouch!"),
        pysubs2.SSAEvent(start=2600, end=4100, style="Default", name="SpeakerA", text="Are you all right?"),
    ]
    turns = SceneDiscourseGraph.build_discourse_topology(evs, series_bible=sb)
    assert getattr(evs[1], "addressee_number", None) == "PLURAL"

    repaired = _repair_false_plural_you_all_right_topology(evs, discourse_turns=turns, series_bible=sb)
    assert repaired == 1
    assert getattr(evs[1], "addressee_number", None) == "SINGULAR"
    assert getattr(evs[1], "is_plural", True) is False
    assert getattr(evs[1], "target_speaker", None) == "HeroineB"
    assert getattr(evs[1], "target_gender", None) == "FEMALE"
    assert float(getattr(evs[1], "target_confidence", 0.0) or 0.0) >= 0.90

    ev1_turns = [t for t in turns if evs[1] in getattr(t, "events", [])]
    assert len(ev1_turns) == 1
    assert ev1_turns[0].addressee_number == "SINGULAR"
    assert ev1_turns[0].target_speaker == "HeroineB"
    assert ev1_turns[0].target_gender == "FEMALE"


@pytest.mark.unit
def test_1e_prepare_batch_prompt_emits_singular_feminine_addressee_not_virile_group():
    sb = _make_synthetic_bible()
    evs = [
        pysubs2.SSAEvent(start=1000, end=2500, style="Default", name="HeroineB", text="My older sister?!"),
        pysubs2.SSAEvent(start=4050, end=5480, style="Default", name="SpeakerA", text="HeroineB!"),
        pysubs2.SSAEvent(start=6040, end=7530, style="Default", name="SpeakerA", text="Are you all right?"),
        pysubs2.SSAEvent(start=7530, end=8900, style="Default", name="HeroineB", text="Th-Thank you."),
        pysubs2.SSAEvent(start=9200, end=10600, style="Default", name="CompanionC", text="GuardD, cover the exit!"),
    ]
    turns = SceneDiscourseGraph.build_discourse_topology(evs, series_bible=sb)
    repaired = _repair_false_plural_you_all_right_topology(evs, discourse_turns=turns, series_bible=sb)
    assert repaired == 1

    tr = MultimodalTranslator.__new__(MultimodalTranslator)
    tr.series_bible = sb
    tr.character_registry = {
        "SpeakerA": "mężczyzna",
        "HeroineB": "kobieta",
        "CompanionC": "mężczyzna",
        "GuardD": "mężczyzna",
    }
    tr.scene_cuts_ms = []
    tr.black_intervals_ms = []
    tr.episode_scene_genders = {}
    tr.episode_scene_polylogues = {0: "POLYLOGUE (n=4)", 1: "POLYLOGUE (n=4)", 2: "POLYLOGUE (n=4)", 3: "POLYLOGUE (n=4)", 4: "POLYLOGUE (n=4)"}
    tr.scene_is_female_only = False
    tr.scene_has_male = True
    tr.combined_glossary = {}
    tr.actor_gender_consensus = {}
    tr.tm = None
    tr._episode_knowledge_cached = True
    tr.profiler = None

    ep_profile = SimpleNamespace(
        dramatic_sequences=[
            SimpleNamespace(
                time_range="00:00:00 - 00:01:00",
                female_only_scene=False,
                topology_type="POLYLOGUE",
                characters_present=["SpeakerA", "HeroineB", "CompanionC", "GuardD"],
            )
        ],
        character_dossiers=[],
        setting_and_era="Contemporary",
        relationships={},
    )
    tr._active_episode_profile = ep_profile

    batch_events = [(i, ev, ev.text, "") for i, ev in enumerate(evs)]
    prompt = tr._prepare_batch_prompt(
        batch_events=batch_events,
        history_context=[],
        episode_profile=ep_profile,
        whisper_transcriptions={},
    )

    # Isolate the prompt section for Kwestia [ID: 3] ("Are you all right?")
    assert "Kwestia [ID: 3]" in prompt
    block_start = prompt.index("Kwestia [ID: 3]")
    block_end = prompt.index("Kwestia [ID: 4]", block_start)
    ev2_block = prompt[block_start:block_end]

    assert "Are you all right?" in ev2_block
    assert "Adresat: HeroineB (FEMININE)" in ev2_block
    assert "2. os. lp. 'ty' do kobiety" in ev2_block
    assert "Grupa_2os_lm: VIRILE" not in ev2_block
    assert "L. mnoga męskoosobowa" not in ev2_block

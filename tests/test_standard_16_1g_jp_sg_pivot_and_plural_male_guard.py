# -*- coding: utf-8 -*-
"""
Standard 16.1g: Regression tests covering:
1. _propagate_turn_addressee_number protection of explicit Japanese 2P singular pronouns
   (has_sg_hard / has_2p_sg_jp) against backward PLURAL propagation while preserving
   normal PLURAL propagation without JP 2P singular markers.
2. _detect_intra_turn_2p_number_drift exemption for intentional JP 2P singular -> EN explicit
   2P plural pivots (supporting both 'jp_audio' and 'audio_jp') while keeping unmotivated
   2P number drift detection intact.
3. audit_e1_gate.evaluate_episode_e1 passing 'jp_audio' into _detect_intra_turn_2p_number_drift
   so documented JP 2P singular -> EN explicit 2P plural pivots do not emit AMBER-SPOT.
4. _resolve_batch_telemetry_ssot 3-state PLURAL gender classification (grupa_kobiet /
   grupa_mężczyzn / grupa_mieszana) preventing false 'Adresat: Grupa Mężczyzn' when no
   verified male context exists and preserving female_only_scene -> grupa_kobiet.
"""
import json
from pathlib import Path
from types import SimpleNamespace

import pysubs2
import pytest


def _write_ass(path: Path, rows):
    subs = pysubs2.SSAFile()
    for start_ms, end_ms, style, name, text in rows:
        subs.events.append(pysubs2.SSAEvent(start=start_ms, end=end_ms, style=style, name=name, text=text))
    subs.save(str(path))
    return path


def _write_events(path: Path, records):
    with path.open("w", encoding="utf-8") as fh:
        for r in records:
            fh.write(json.dumps(r, ensure_ascii=False) + "\n")
    return path


# =============================================================================
# TEST 1: _propagate_turn_addressee_number preserves SINGULAR on JP 2P sg (あんた)
# =============================================================================


@pytest.mark.unit
def test_16_1g_propagate_turn_number_protects_jp_2p_singular_from_plural_bleed():
    from translator import _propagate_turn_addressee_number

    ev0 = pysubs2.SSAEvent(
        start=1000,
        end=3500,
        name="Claire",
        text="Hey, you've literally got the biggest talent there is.",
    )
    ev1 = pysubs2.SSAEvent(
        start=3700,
        end=6200,
        name="Claire",
        text="Can you guys make up for the 20 cm?",
    )
    batch = [
        (0, ev0, ev0.text, ""),
        (1, ev1, ev1.text, ""),
    ]
    batch_whisper = {
        0: "あんたは持ってるじゃん、一番大きな才能を",
        1: "みんなが埋めてくんないかな",
    }

    overrides = _propagate_turn_addressee_number(
        batch_events=batch,
        batch_whisper=batch_whisper,
    )

    assert overrides.get(0) == "SINGULAR", (
        f"Expected line 0 with explicit JP 2P singular (あんた) to stay SINGULAR, got: {overrides}"
    )
    assert overrides.get(1) == "PLURAL", (
        f"Expected line 1 with 'you guys' to stay PLURAL, got: {overrides}"
    )


# =============================================================================
# TEST 2: _propagate_turn_addressee_number still propagates PLURAL without JP 2P sg
# =============================================================================


@pytest.mark.unit
def test_16_1g_propagate_turn_number_still_propagates_plural_without_jp_2p_sg():
    from translator import _propagate_turn_addressee_number

    ev0 = pysubs2.SSAEvent(start=1000, end=2500, name="Alex", text="You need to run!")
    ev1 = pysubs2.SSAEvent(start=2700, end=4300, name="Alex", text="Can you guys hurry up?")
    batch = [
        (0, ev0, ev0.text, ""),
        (1, ev1, ev1.text, ""),
    ]
    batch_whisper = {
        0: "早く走れ",
        1: "みんな急いでくれ",
    }

    overrides = _propagate_turn_addressee_number(
        batch_events=batch,
        batch_whisper=batch_whisper,
    )

    assert overrides.get(0) == "PLURAL", f"Expected PLURAL propagation onto line 0, got: {overrides}"
    assert overrides.get(1) == "PLURAL", f"Expected PLURAL on line 1, got: {overrides}"


# =============================================================================
# TEST 3: _detect_intra_turn_2p_number_drift exempts JP 2P sg -> EN explicit 2P pl
# =============================================================================


@pytest.mark.unit
def test_16_1g_intra_turn_2p_number_drift_exempts_explicit_jp_sg_to_en_pl_pivot():
    from translator import _detect_intra_turn_2p_number_drift

    for jp_key in ("jp_audio", "audio_jp"):
        items = [
            {
                "id": 1,
                "start_ms": 1000,
                "end_ms": 3500,
                "speaker_name": "Claire",
                "en": "Hey, you've literally got the biggest talent there is.",
                "pl": "Przecież masz największy talent ze wszystkich.",
                jp_key: "あんたは持ってるじゃん、一番大きな才能を",
                "is_sign": False,
                "is_song": False,
                "is_internal_monologue": False,
            },
            {
                "id": 2,
                "start_ms": 3700,
                "end_ms": 6000,
                "speaker_name": "Claire",
                "en": "Can you guys help me?",
                "pl": "Pomożecie mi?",
                jp_key: "みんな手伝ってくれないかな",
                "is_sign": False,
                "is_song": False,
                "is_internal_monologue": False,
            },
        ]
        drift = _detect_intra_turn_2p_number_drift(items)
        assert drift == {}, (
            f"Expected no INTRA_TURN_2P_NUMBER_DRIFT for JP 2P sg -> EN explicit pl ({jp_key}), got: {drift}"
        )


# =============================================================================
# TEST 4: _detect_intra_turn_2p_number_drift still detects genuine mixing
# =============================================================================


@pytest.mark.unit
def test_16_1g_intra_turn_2p_number_drift_still_detects_unmotivated_mixing():
    from translator import _detect_intra_turn_2p_number_drift

    items = [
        {
            "id": 1,
            "start_ms": 1000,
            "end_ms": 2500,
            "speaker_name": "Alex",
            "en": "Hey guys, listen!",
            "pl": "Słuchajcie!",
            "jp_audio": "おいみんな聞いてくれ",
            "is_sign": False,
            "is_song": False,
            "is_internal_monologue": False,
        },
        {
            "id": 2,
            "start_ms": 2700,
            "end_ms": 4200,
            "speaker_name": "Alex",
            "en": "You can win!",
            "pl": "Możesz wygrać!",
            "jp_audio": "勝てるはずだ",
            "is_sign": False,
            "is_song": False,
            "is_internal_monologue": False,
        },
    ]

    drift = _detect_intra_turn_2p_number_drift(items)
    assert 0 in drift and 1 in drift, (
        f"Expected unmotivated 2P number mixing without JP 2P sg to still trigger drift: {drift}"
    )


# =============================================================================
# TEST 5: audit_e1_gate integration passes jp_audio and suppresses false AMBER-SPOT
# =============================================================================


@pytest.mark.unit
def test_16_1g_audit_e1_gate_suppresses_drift_with_jp_2p_singular_audio(tmp_path: Path):
    from tools.audit_e1_gate import evaluate_episode_e1

    rows_en = [
        (1000, 3500, "Default", "Claire", "Hey, you've literally got the biggest talent there is."),
        (3700, 6000, "Default", "Claire", "Can you guys help me?"),
    ]
    rows_pl = [
        (1000, 3500, "Default", "Claire", "Przecież masz największy talent."),
        (3700, 6000, "Default", "Claire", "Pomożecie mi?"),
    ]
    en_p = _write_ass(tmp_path / "en.ass", rows_en)
    pl_p = _write_ass(tmp_path / "pl.ass", rows_pl)

    # Case A: events.jsonl contains jp_audio with あんたは on line 0 -> NO INTRA_TURN_2P_NUMBER_DRIFT
    ev_with_jp = _write_events(
        tmp_path / "ev_jp.jsonl",
        [
            {"stage": "cli_init", "payload": {"cli_args": {"use_whisper": True}}},
            {
                "stage": "line_evolution",
                "payload": {
                    "line_id": 0,
                    "start_ms": 1000,
                    "end_ms": 3500,
                    "actor": "Claire",
                    "en_text": rows_en[0][4],
                    "jp_audio": "あんたは持ってるじゃん、一番大きな才能を",
                    "linter_pl": rows_pl[0][4],
                },
            },
            {
                "stage": "line_evolution",
                "payload": {
                    "line_id": 1,
                    "start_ms": 3700,
                    "end_ms": 6000,
                    "actor": "Claire",
                    "en_text": rows_en[1][4],
                    "jp_audio": "みんな手伝ってくれないかな",
                    "linter_pl": rows_pl[1][4],
                },
            },
            {
                "stage": "quality_gate_pricing",
                "payload": {"pricing_summary": {"net_pln": 0.5, "savings_ratio": 0.4}},
            },
        ],
    )
    res_with_jp = evaluate_episode_e1(ev_with_jp, pl_p, en_p)
    assert not any(f["code"] == "INTRA_TURN_2P_NUMBER_DRIFT" for f in res_with_jp["amber_flags"]), (
        f"False AMBER-SPOT INTRA_TURN_2P_NUMBER_DRIFT despite JP 2P sg audio: {res_with_jp['amber_flags']}"
    )

    # Case B (negative control): same lines WITHOUT jp_audio -> drift IS detected
    ev_no_jp = _write_events(
        tmp_path / "ev_no_jp.jsonl",
        [
            {"stage": "cli_init", "payload": {"cli_args": {"use_whisper": False}}},
            {
                "stage": "line_evolution",
                "payload": {
                    "line_id": 0,
                    "start_ms": 1000,
                    "end_ms": 3500,
                    "actor": "Claire",
                    "en_text": rows_en[0][4],
                    "jp_audio": "",
                    "linter_pl": rows_pl[0][4],
                },
            },
            {
                "stage": "line_evolution",
                "payload": {
                    "line_id": 1,
                    "start_ms": 3700,
                    "end_ms": 6000,
                    "actor": "Claire",
                    "en_text": rows_en[1][4],
                    "jp_audio": "",
                    "linter_pl": rows_pl[1][4],
                },
            },
            {
                "stage": "quality_gate_pricing",
                "payload": {"pricing_summary": {"net_pln": 0.5, "savings_ratio": 0.4}},
            },
        ],
    )
    res_no_jp = evaluate_episode_e1(ev_no_jp, pl_p, en_p)
    assert any(f["code"] == "INTRA_TURN_2P_NUMBER_DRIFT" for f in res_no_jp["amber_flags"]), (
        "Expected negative control without jp_audio to still report INTRA_TURN_2P_NUMBER_DRIFT"
    )


# =============================================================================
# TEST 6: _resolve_batch_telemetry_ssot 3-state PLURAL guard (no false Grupa Mężczyzn)
# =============================================================================


@pytest.mark.unit
def test_16_1g_resolve_batch_telemetry_ssot_plural_three_state_and_female_only():
    from translator import MultimodalTranslator

    def _make_translator():
        tr = MultimodalTranslator.__new__(MultimodalTranslator)
        tr.character_registry = {}
        tr.series_bible = None
        tr.profiler = None
        tr.episode_gender_ssot = None
        tr.actor_gender_consensus = {}
        tr.episode_scene_genders = {}
        tr.episode_scene_polylogues = {}
        tr.episode_female_only_scenes = {}
        tr.scene_has_male = False
        tr.scene_is_female_only = False
        tr.scene_cuts_ms = []
        tr._active_episode_profile = None
        tr.style_report = None
        return tr

    # Subcase A: turn_num_hint == "PLURAL", has_male_ctx == False, is_fem_ctx == False (unknown cast)
    # -> MUST yield grupa_mieszana and NEVER Grupa Mężczyzn
    tr_mixed = _make_translator()
    ev_a0 = pysubs2.SSAEvent(start=1000, end=2500, name="Kiri", text="Can you guys hurry up?")
    ev_a1 = pysubs2.SSAEvent(start=2700, end=4200, name="Kiri", text="You need to move!")
    batch_a = [
        (0, ev_a0, ev_a0.text, ""),
        (1, ev_a1, ev_a1.text, ""),
    ]
    res_a = tr_mixed._resolve_batch_telemetry_ssot(
        batch_events=batch_a,
        whisper_transcriptions={},
        speaker_tags={},
        prosody_tags={},
        episode_profile=None,
    )
    dec_a1 = res_a[1]
    assert dec_a1.turn_num_hint == "PLURAL", f"Precondition failed: expected turn_num_hint=='PLURAL', got {dec_a1.turn_num_hint!r}"
    assert dec_a1.addressee_cat == "grupa_mieszana", (
        f"Expected grupa_mieszana for unknown plural context, got: {dec_a1.addressee_cat!r}"
    )
    assert "Grupa Mężczyzn" not in (dec_a1.telemetry_tag or ""), (
        f"False 'Grupa Mężczyzn' leaked into telemetry_tag: {dec_a1.telemetry_tag!r}"
    )
    assert "Grupa Mężczyzn" not in (dec_a1.addressee_label or ""), (
        f"False 'Grupa Mężczyzn' leaked into addressee_label: {dec_a1.addressee_label!r}"
    )

    # Subcase B: active_seq has female_only_scene=True (no verified P0 males)
    # -> MUST yield grupa_kobiet even if speaker is unverified/unknown and stale scene_has_male=True
    tr_fem = _make_translator()
    tr_fem.scene_has_male = True
    tr_fem.episode_scene_genders = {0: "mężczyzna", 1: "mężczyzna"}
    fem_seq = SimpleNamespace(
        time_range="00:00 - 01:00",
        female_only_scene=True,
        male_only_scene=False,
        topology_type="POLYLOGUE",
        characters_present=["Mina", "Claire", "Kiri"],
    )
    fem_profile = SimpleNamespace(
        dramatic_sequences=[fem_seq],
        character_dossiers=[],
        setting_and_era="",
    )
    ev_b0 = pysubs2.SSAEvent(start=1000, end=2500, name="Kiri", text="Can you guys hurry up?")
    ev_b1 = pysubs2.SSAEvent(start=2700, end=4200, name="Kiri", text="You need to move!")
    batch_b = [
        (0, ev_b0, ev_b0.text, ""),
        (1, ev_b1, ev_b1.text, ""),
    ]
    res_b = tr_fem._resolve_batch_telemetry_ssot(
        batch_events=batch_b,
        whisper_transcriptions={},
        speaker_tags={},
        prosody_tags={},
        episode_profile=fem_profile,
    )
    dec_b1 = res_b[1]
    assert dec_b1.turn_num_hint == "PLURAL", f"Precondition failed: expected turn_num_hint=='PLURAL', got {dec_b1.turn_num_hint!r}"
    assert dec_b1.addressee_cat == "grupa_kobiet", (
        f"Expected grupa_kobiet for active_seq.female_only_scene=True without verified males, got: {dec_b1.addressee_cat!r}"
    )
    assert "Grupa Mężczyzn" not in (dec_b1.telemetry_tag or ""), (
        f"False 'Grupa Mężczyzn' leaked in female_only_scene: {dec_b1.telemetry_tag!r}"
    )

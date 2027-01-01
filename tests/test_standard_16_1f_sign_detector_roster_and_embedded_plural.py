# -*- coding: utf-8 -*-
"""
Standard 16.1f: Regression tests covering:
1. audit_e1_gate LINE_COUNT_MISMATCH accounting for quality_gate_pricing.sign_detector_events.
2. _is_untranslated_sign_candidate exclusion of pure ALL-CAPS / Title-Case proper-name rosters
   while preserving genuine English signs as RED.
3. _propagate_turn_addressee_number protection of singular-vocative turns against bleeding an
   embedded past 'what you guys said' reference across subsequent lines.
4. Extended gnomic/impersonal 'you' detection (EN constructions + JP '自分が' without 2P pronoun).
5. _detect_intra_turn_2p_number_drift exemption for embedded past plural refs in singular-vocative
   turns while preserving true unmotivated 2P number drift detection.
"""
import json
from pathlib import Path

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
# TEST 1: audit_e1_gate accounts for quality_gate_pricing.sign_detector_events
# =============================================================================


@pytest.mark.unit
def test_16_1f_audit_e1_gate_line_count_accounts_for_sign_detector_events(tmp_path: Path):
    from tools.audit_e1_gate import evaluate_episode_e1

    rows_en = [
        (i * 3000 + 1000, i * 3000 + 2500, "Default", "Alex", f"Line number {i + 1}.")
        for i in range(10)
    ]
    rows_pl = [
        (i * 3000 + 1000, i * 3000 + 2500, "Default", "Alex", f"Kwestia numer {i + 1}.")
        for i in range(10)
    ] + [
        (35000, 38000, "Sign", "SIGN", r"{\an8}TABLICA OGŁOSZEŃ"),
    ]
    en_p = _write_ass(tmp_path / "en.ass", rows_en)
    pl_p = _write_ass(tmp_path / "pl.ass", rows_pl)

    # Case A: 1 sign_detector_event logged -> PL=11 matches EN=10 + 1 -> NO LINE_COUNT_MISMATCH
    ev_with_sd = _write_events(
        tmp_path / "ev_sd.jsonl",
        [
            {"stage": "cli_init", "payload": {"cli_args": {"use_whisper": False}}},
            {
                "stage": "quality_gate_pricing",
                "payload": {
                    "pricing_summary": {"net_pln": 1.2, "savings_ratio": 0.5},
                    "sign_detector_events": [
                        {"start_ms": 35000, "end_ms": 38000, "style": "Sign", "text": "TABLICA OGŁOSZEŃ"}
                    ],
                },
            },
        ],
    )
    res_ok = evaluate_episode_e1(ev_with_sd, pl_p, en_p)
    assert not any(f["code"] == "LINE_COUNT_MISMATCH" for f in res_ok["red_flags"]), (
        f"False LINE_COUNT_MISMATCH despite sign_detector_events: {res_ok['red_flags']}"
    )

    # Case B: sign_detector_events=[] -> PL=11 vs EN=10 MUST still raise RED LINE_COUNT_MISMATCH
    ev_no_sd = _write_events(
        tmp_path / "ev_no_sd.jsonl",
        [
            {"stage": "cli_init", "payload": {"cli_args": {"use_whisper": False}}},
            {
                "stage": "quality_gate_pricing",
                "payload": {
                    "pricing_summary": {"net_pln": 1.2, "savings_ratio": 0.5},
                    "sign_detector_events": [],
                },
            },
        ],
    )
    res_fail = evaluate_episode_e1(ev_no_sd, pl_p, en_p)
    assert any(f["code"] == "LINE_COUNT_MISMATCH" for f in res_fail["red_flags"]), (
        "Expected RED LINE_COUNT_MISMATCH when sign_detector_events is empty"
    )


# =============================================================================
# TEST 2 & 3: _is_untranslated_sign_candidate roster exclusion vs real EN signs
# =============================================================================


@pytest.mark.unit
def test_16_1f_untranslated_sign_excludes_pure_proper_name_rosters():
    from tools.audit_e1_gate import _is_untranslated_sign_candidate

    rosters = [
        "ALPHA - BETA - GAMMA DELTA - EPSILON - ZETA",
        r"ALPHA - BETA - GAMMA\NDELTA - EPSILON - ZETA",
        "SATO - TANAKA - SUZUKI TAKAHASHI - WATANABE - ITO",
        r"YAMADA - NAKAMURA - KOBAYASHI\NKATO - YOSHIDA - SASAKI",
        "Sato Tanaka Suzuki Watanabe",
    ]
    for r in rosters:
        assert _is_untranslated_sign_candidate(r, r) is False, (
            f"Pure proper-name roster falsely flagged as UNTRANSLATED_SIGN: {r!r}"
        )


@pytest.mark.unit
def test_16_1f_untranslated_sign_still_flags_real_english_signs():
    from tools.audit_e1_gate import _is_untranslated_sign_candidate

    real_en_signs = [
        "SCHOOL FESTIVAL COMMITTEE ROOM",
        "DO NOT ENTER THIS AREA",
        "HIGH SCHOOL BASEBALL TOURNAMENT",
        "WELCOME TO THE STUDENT COUNCIL",
        "NEXT EPISODE COMING SOON",
    ]
    for s in real_en_signs:
        assert _is_untranslated_sign_candidate(s, s) is True, (
            f"Genuine English sign missed by _is_untranslated_sign_candidate: {s!r}"
        )


# =============================================================================
# TEST 4 & 5: _propagate_turn_addressee_number embedded past plural vs real group
# =============================================================================


@pytest.mark.unit
def test_16_1f_propagate_turn_number_isolates_embedded_you_guys_in_singular_vocative_turn():
    from translator import _propagate_turn_addressee_number

    ev0 = pysubs2.SSAEvent(start=1000, end=2400, name="Alex", text="Listen, Mark.")
    ev1 = pysubs2.SSAEvent(start=2600, end=4800, name="Alex", text="I thought about what you guys said.")
    ev2 = pysubs2.SSAEvent(start=5000, end=7000, name="Alex", text="You envy them, resent them.")
    ev3 = pysubs2.SSAEvent(
        start=7200,
        end=9800,
        name="Alex",
        text="It's gotta hurt to see someone else easily pull off what you could never do.",
    )

    batch = [
        (0, ev0, ev0.text, ""),
        (1, ev1, ev1.text, ""),
        (2, ev2, ev2.text, ""),
        (3, ev3, ev3.text, ""),
    ]
    overrides = _propagate_turn_addressee_number(batch_events=batch)

    assert overrides.get(1) == "PLURAL", f"Embedded 'what you guys said' should keep PLURAL on its own line: {overrides}"
    assert overrides.get(2) == "SINGULAR", f"Singular-vocative turn leaked PLURAL to 'You envy them': {overrides}"
    assert overrides.get(3) != "PLURAL", f"Impersonal generic line leaked PLURAL: {overrides}"


@pytest.mark.unit
def test_16_1f_propagate_turn_number_still_propagates_genuine_group_address():
    from translator import _propagate_turn_addressee_number

    ev0 = pysubs2.SSAEvent(start=1000, end=2500, name="Alex", text="Hey guys, listen up.")
    ev1 = pysubs2.SSAEvent(start=2700, end=4300, name="Alex", text="You need to hurry.")

    batch = [
        (0, ev0, ev0.text, ""),
        (1, ev1, ev1.text, ""),
    ]
    overrides = _propagate_turn_addressee_number(batch_events=batch)
    assert overrides.get(0) == "PLURAL"
    assert overrides.get(1) == "PLURAL"


# =============================================================================
# TEST 6: Extended gnomic/impersonal 'you' detection (EN + JP 自分が)
# =============================================================================


@pytest.mark.unit
def test_16_1f_is_generic_impersonal_you_extended_gnomic_and_jp_jibun():
    from translator import is_generic_impersonal_you

    assert is_generic_impersonal_you(
        "It's gotta hurt to see someone else easily pull off what you could never do."
    ) is True
    assert is_generic_impersonal_you(
        "Whether you're gifted or not, if you truly love what you do,"
    ) is True
    assert is_generic_impersonal_you(
        "You can't help feeling frustrated.",
        jp_audio="自分ができないことを簡単そうにやられたら",
    ) is True
    # Safety: direct JP 2P pronoun present -> NOT impersonal
    assert is_generic_impersonal_you(
        "You can't do it.",
        jp_audio="お前が自分ができないと言ったんだろう",
    ) is False


# =============================================================================
# TEST 7: _detect_intra_turn_2p_number_drift embedded plural vs real drift
# =============================================================================


@pytest.mark.unit
def test_16_1f_intra_turn_2p_number_drift_exempts_embedded_past_plural_but_catches_real_drift():
    from translator import _detect_intra_turn_2p_number_drift

    # Case A: Singular vocative turn with embedded "what you guys said" -> NO drift
    items_embedded = [
        {
            "id": 1,
            "start_ms": 1000,
            "end_ms": 2200,
            "speaker_name": "Alex",
            "en": "Listen, Mark.",
            "pl": "Posłuchaj, Marku.",
            "is_sign": False,
            "is_song": False,
            "is_internal_monologue": False,
        },
        {
            "id": 2,
            "start_ms": 2400,
            "end_ms": 4600,
            "speaker_name": "Alex",
            "en": "I thought about what you guys said.",
            "pl": "Myślałem o tym, co mówiliście.",
            "is_sign": False,
            "is_song": False,
            "is_internal_monologue": False,
        },
        {
            "id": 3,
            "start_ms": 4800,
            "end_ms": 6400,
            "speaker_name": "Alex",
            "en": "You envy them.",
            "pl": "Zazdrościsz im.",
            "is_sign": False,
            "is_song": False,
            "is_internal_monologue": False,
        },
    ]
    assert _detect_intra_turn_2p_number_drift(items_embedded) == {}

    # Case B: Genuine unmotivated 2P number drift without singular vocative -> MUST still detect!
    items_real_drift = [
        {
            "id": 1,
            "start_ms": 1000,
            "end_ms": 2500,
            "speaker_name": "Alex",
            "en": "Hey guys, listen!",
            "pl": "Słuchajcie!",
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
            "is_sign": False,
            "is_song": False,
            "is_internal_monologue": False,
        },
    ]
    drift_real = _detect_intra_turn_2p_number_drift(items_real_drift)
    assert 0 in drift_real and 1 in drift_real, f"Expected real 2P number drift to be detected: {drift_real}"

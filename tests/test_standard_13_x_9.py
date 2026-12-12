# -*- coding: utf-8 -*-
"""
Regression tests for Standard 13.x-9 (9a -> 9b).
100% Z1-pure (zero anime/character proper names, zero network calls).
"""

import json
from pathlib import Path
import sys

import pysubs2

_TOOLS_DIR = str(Path(__file__).resolve().parent.parent / "tools")
if _TOOLS_DIR not in sys.path:
    sys.path.insert(0, _TOOLS_DIR)

from audit_e1_gate import evaluate_episode_e1
from translator import (
    _restore_song_events_after_eqg,
    _snapshot_song_events_before_eqg,
)


def _write_synthetic_episode(tmp_path: Path, pl_lines, en_lines, records):
    pl_subs = pysubs2.SSAFile()
    en_subs = pysubs2.SSAFile()
    for start, end, style, name, text in pl_lines:
        pl_subs.events.append(pysubs2.SSAEvent(start=start, end=end, style=style, name=name, text=text))
    for start, end, style, name, text in en_lines:
        en_subs.events.append(pysubs2.SSAEvent(start=start, end=end, style=style, name=name, text=text))
    pl_path = tmp_path / "ep.pl.ass"
    en_path = tmp_path / "ep.en.ass"
    ev_path = tmp_path / "ep_events.jsonl"
    pl_subs.save(str(pl_path))
    en_subs.save(str(en_path))
    ev_path.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in records) + "\n", encoding="utf-8")
    return ev_path, pl_path, en_path


def test_13x9a_gate_skips_en_leak_on_op_ed_lyrics_actor_names(tmp_path):
    pl_lines = [
        (1000, 4000, "Italics", "OP Lyrics", "The saddest role where one kills the most"),
        (5000, 8000, "Default - Top", "ED Lyrics", "The quiet wind carries the fallen petals away"),
        (9000, 12000, "Italics", "Edward", "You forgot that you are playing a role in this world"),
    ]
    en_lines = [
        (1000, 4000, "Italics", "OP Lyrics", "The saddest role where one kills the most"),
        (5000, 8000, "Default - Top", "ED Lyrics", "The quiet wind carries the fallen petals away"),
        (9000, 12000, "Italics", "Edward", "You forgot that you are playing a role in this world"),
    ]
    # OP/ED skipped before F1/F2 (as in 13.x-7a) so no line_evolution entries for lines 0 & 1
    records = [
        {
            "stage": "series_bible",
            "payload": {
                "bible_summary": {"slug": "synth_song_actor"},
                "character_registry": {
                    "Edward": {"gender": "MALE", "confidence": 0.99, "has_verified_gender": True},
                },
                "relations": {},
            },
        },
        {
            "stage": "line_evolution",
            "payload": {
                "line_id": 2,
                "start_ms": 9000,
                "actor": "Edward",
                "en_text": "You forgot that you are playing a role in this world",
                "linter_pl": "You forgot that you are playing a role in this world",
                "telemetry_tag": "[Mówca: Edward (MASCULINE)]",
                "is_sign": False,
                "is_song": False,
                "is_internal_monologue": False,
            },
        },
    ]
    ev_path, pl_path, en_path = _write_synthetic_episode(tmp_path, pl_lines, en_lines, records)
    res = evaluate_episode_e1(ev_path, pl_path, en_path)

    en_leaks = [f for f in res["red_flags"] if f["code"] == "EN_LEAK"]
    assert len(en_leaks) == 1
    assert en_leaks[0]["ass_idx"] == 3


def test_13x9a_gate_detects_informal_present_verb_tv_register_drift(tmp_path):
    pl_lines = [
        (1000, 3500, "Default", "NobleLadyA", "Potrafisz to zrobić?"),
        (4500, 7000, "Default", "NobleLadyA", "Potrafi pani to zrobić?"),
    ]
    en_lines = [
        (1000, 3500, "Default", "NobleLadyA", "Can you do that?"),
        (4500, 7000, "Default", "NobleLadyA", "Can you do that?"),
    ]
    records = [
        {
            "stage": "series_bible",
            "payload": {
                "bible_summary": {"slug": "synth_tv_present"},
                "character_registry": {
                    "NobleLadyA": {"gender": "FEMALE", "confidence": 0.99, "has_verified_gender": True},
                    "ConsortB": {"gender": "FEMALE", "confidence": 0.99, "has_verified_gender": True},
                },
                "relations": {
                    "NobleLadyA -> ConsortB": "Zwrot: 'pan/pani' (ConsortB / pani)",
                },
            },
        },
        {
            "stage": "line_evolution",
            "payload": {
                "line_id": 0,
                "start_ms": 1000,
                "actor": "NobleLadyA",
                "en_text": "Can you do that?",
                "linter_pl": "Potrafisz to zrobić?",
                "telemetry_tag": "[Mówca: NobleLadyA (FEMININE) | Adresat: ConsortB (FEMININE)]",
                "notes_meta": {"a3_tv_hint": "pan/pani (ConsortB / pani)"},
                "is_sign": False,
                "is_song": False,
                "is_internal_monologue": False,
            },
        },
        {
            "stage": "line_evolution",
            "payload": {
                "line_id": 1,
                "start_ms": 4500,
                "actor": "NobleLadyA",
                "en_text": "Can you do that?",
                "linter_pl": "Potrafi pani to zrobić?",
                "telemetry_tag": "[Mówca: NobleLadyA (FEMININE) | Adresat: ConsortB (FEMININE)]",
                "notes_meta": {"a3_tv_hint": "pan/pani (ConsortB / pani)"},
                "is_sign": False,
                "is_song": False,
                "is_internal_monologue": False,
            },
        },
    ]
    ev_path, pl_path, en_path = _write_synthetic_episode(tmp_path, pl_lines, en_lines, records)
    res = evaluate_episode_e1(ev_path, pl_path, en_path)

    tv_flags = [f for f in res["amber_flags"] if f["code"] == "TV_REGISTER_DRIFT"]
    assert len(tv_flags) == 1
    assert tv_flags[0]["ass_idx"] == 1
    assert "Potrafisz" in tv_flags[0]["snippet"]


def test_13x9b_song_lyrics_zero_touch_shield_restores_verbatim_text_and_timing_after_eqg():
    orig_song_text = "The saddest role where one kills the most"
    ev_op = pysubs2.SSAEvent(
        start=1000,
        end=5000,
        style="Italics",
        name="OP Lyrics",
        text=orig_song_text,
    )
    ev_dlg = pysubs2.SSAEvent(
        start=6000,
        end=8500,
        style="Default",
        name="NobleLadyA",
        text="Zwykły dialog.",
    )
    events = [ev_op, ev_dlg]

    snapshots = _snapshot_song_events_before_eqg(events)
    assert 0 in snapshots
    assert 1 not in snapshots

    # Simulate EpisodeQualityGate wrapping song line and editing dialogue
    ev_op.text = r"The saddest role\Nwhere one kills the most"
    ev_op.end = 5250
    ev_dlg.text = "Zwykły, poprawiony dialog."

    restored = _restore_song_events_after_eqg(
        events,
        song_snapshots_by_idx=snapshots,
        pre_eqg_len=len(events),
    )

    assert restored == 1
    assert ev_op.text == orig_song_text
    assert r"\N" not in ev_op.text
    assert (ev_op.start, ev_op.end) == (1000, 5000)
    assert ev_dlg.text == "Zwykły, poprawiony dialog."

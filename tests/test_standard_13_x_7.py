"""Standard 13.x-7 (7a-7c): OP/ED actor song preservation, *screener DIALOGUE_TOP classification, vector \\p1 guard, shifted PL/EN alignment safety & royal-title 1P gender guard (Z1-pure, 0.00 PLN)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, List

import pysubs2
import pytest

from style_matrix import EventRole, StyleMatrixReport
from tools.audit_e1_gate import evaluate_episode_e1
from translator import detect_event_visual_type, is_song_line


def _make_event(
    start_ms: int,
    end_ms: int,
    actor: str,
    text: str,
    style: str = "Default",
) -> pysubs2.SSAEvent:
    return pysubs2.SSAEvent(start=start_ms, end=end_ms, style=style, name=actor, text=text)


@pytest.mark.unit
def test_13x7a_is_song_line_matches_asw_op_ed_actor_names():
    cases = [
        ("Italics", "OP Lyrics", "I shall play the best role"),
        ("Default - Top", "ED Lyrics", r"{\an8}{\i1}My fate"),
        ("Italics", "Insert Song", "La la la"),
        ("Default", "OP", "Some lyric"),
        ("Default", "ED", "Some lyric"),
        ("Default", "Opening", "Into the light"),
        ("Default", "Ending", "Until tomorrow"),
    ]
    for style, actor, text in cases:
        ev = _make_event(1000, 4000, actor, text, style=style)
        assert is_song_line(ev, text) is True, f"Expected song=True for style={style!r}, actor={actor!r}"


@pytest.mark.unit
def test_13x7a_is_song_line_does_not_false_positive_on_character_names_or_signs():
    cases = [
        ("Default", "Edgar", "Hello there."),
        ("Default", "Ophelia", "Watch out!"),
        ("Default", "Edna", "Wait for me."),
        ("Default", "Top", "Over here."),
        ("Default", "ActorD", "Ordinary dialogue."),
        ("Sign", "OP", "[Episode 1]"),
        ("Sign", "OP", "Episode 1"),
        ("Title", "ED Lyrics", "Chapter One"),
    ]
    for style, actor, text in cases:
        ev = _make_event(1000, 4000, actor, text, style=style)
        assert is_song_line(ev, text) is False, f"Expected song=False for style={style!r}, actor={actor!r}"


@pytest.mark.unit
def test_13x7b_style_matrix_classifies_screener_top_styles_as_dialogue_top():
    subs = pysubs2.SSAFile()
    subs.styles["main screener"] = pysubs2.SSAStyle(alignment=pysubs2.Alignment.BOTTOM_CENTER)
    subs.styles["italics screener"] = pysubs2.SSAStyle(alignment=pysubs2.Alignment.BOTTOM_CENTER, italic=True)
    subs.styles["top screener"] = pysubs2.SSAStyle(alignment=pysubs2.Alignment.TOP_CENTER)
    subs.styles["italicstop screener"] = pysubs2.SSAStyle(alignment=pysubs2.Alignment.TOP_CENTER, italic=True)
    subs.styles["flashbacktop screener"] = pysubs2.SSAStyle(alignment=pysubs2.Alignment.TOP_CENTER)
    subs.styles["flashbackitalicstop screener"] = pysubs2.SSAStyle(alignment=pysubs2.Alignment.TOP_CENTER, italic=True)
    subs.styles["sign_4169_38_Name"] = pysubs2.SSAStyle(alignment=pysubs2.Alignment.TOP_CENTER)
    subs.styles["top_sign"] = pysubs2.SSAStyle(alignment=pysubs2.Alignment.TOP_CENTER)
    subs.styles["SignTop"] = pysubs2.SSAStyle(alignment=pysubs2.Alignment.TOP_CENTER)

    ev_top = _make_event(1000, 3000, "HeroineB", "Right. If you please!", style="top screener")
    ev_itop = _make_event(3500, 6000, "HeroA", "In time, I'll become strong!", style="italicstop screener")
    ev_ftop = _make_event(6500, 8500, "GuardC", "Remember that oath.", style="flashbacktop screener")
    ev_fitop = _make_event(9000, 11000, "HeroA", "I promised back then.", style="flashbackitalicstop screener")
    ev_main = _make_event(11500, 13500, "HeroA", "Let's move forward.", style="main screener")
    ev_pos_sign = _make_event(14000, 16000, "Sign", r"{\pos(320,310)}Royal Academy", style="sign_4169_38_Name")
    ev_top_sign = _make_event(16500, 18500, "Sign", "Chapter One", style="top_sign")
    ev_signtop = _make_event(19000, 21000, "", "Northern Gate", style="SignTop")

    subs.events = [ev_top, ev_itop, ev_ftop, ev_fitop, ev_main, ev_pos_sign, ev_top_sign, ev_signtop]
    report = StyleMatrixReport(subs)

    # All four top screener styles -> DIALOGUE_TOP (is_sign=False, is_top=True)
    for idx, ev_d in enumerate((ev_top, ev_itop, ev_ftop, ev_fitop)):
        assert report.style_profiles[ev_d.style].default_role == EventRole.DIALOGUE_TOP
        assert report.event_roles[idx] == EventRole.DIALOGUE_TOP
        vt = detect_event_visual_type(ev_d, style_report=report)
        assert vt["is_sign"] is False
        assert vt["is_top"] is True

    # Bottom screener style -> DIALOGUE_BOTTOM
    assert report.style_profiles["main screener"].default_role == EventRole.DIALOGUE_BOTTOM
    assert report.event_roles[4] == EventRole.DIALOGUE_BOTTOM

    # Real signs stay signs
    assert report.event_roles[5] == EventRole.SIGN_LOCATIONAL
    assert detect_event_visual_type(ev_pos_sign, style_report=report)["is_sign"] is True
    assert report.event_roles[6] == EventRole.SIGN_OVERLAY
    assert detect_event_visual_type(ev_top_sign, style_report=report)["is_sign"] is True
    assert report.event_roles[7] == EventRole.SIGN_OVERLAY
    assert detect_event_visual_type(ev_signtop, style_report=report)["is_sign"] is True


def _run_synthetic_e1(
    tmp_path: Path,
    pl_events: List[pysubs2.SSAEvent],
    en_events: List[pysubs2.SSAEvent],
    jsonl_records: List[Dict[str, Any]],
) -> Dict[str, Any]:
    pl_file = tmp_path / "ep_pl.ass"
    en_file = tmp_path / "ep_en.ass"
    ev_file = tmp_path / "ep_events.jsonl"

    pl_subs = pysubs2.SSAFile()
    pl_subs.styles["Default"] = pysubs2.SSAStyle()
    pl_subs.styles["main screener"] = pysubs2.SSAStyle()
    pl_subs.styles["sign_box"] = pysubs2.SSAStyle(alignment=pysubs2.Alignment.TOP_LEFT)
    pl_subs.events = pl_events
    pl_subs.save(str(pl_file), encoding="utf-8")

    en_subs = pysubs2.SSAFile()
    en_subs.styles["Default"] = pysubs2.SSAStyle()
    en_subs.styles["main screener"] = pysubs2.SSAStyle()
    en_subs.styles["sign_box"] = pysubs2.SSAStyle(alignment=pysubs2.Alignment.TOP_LEFT)
    en_subs.events = en_events
    en_subs.save(str(en_file), encoding="utf-8")

    with ev_file.open("w", encoding="utf-8") as fh:
        for rec in jsonl_records:
            fh.write(json.dumps(rec, ensure_ascii=False) + "\n")

    return evaluate_episode_e1(ev_file, pl_file, en_file)


@pytest.mark.unit
def test_13x7c_gate_skips_vector_drawing_on_shifted_pl_indices_without_lowercase_fp(tmp_path: Path):
    # Simulates PL=3 / EN=4 after 1 clutter drop ("Oof...") + a \p1 vector drawing sharing start_ms with a neighbor sign
    pl_events = [
        _make_event(1000, 3000, "HeroA", "To było naprawdę blisko.", style="main screener"),
        _make_event(10000, 14000, "SignBox", r"{\an7\pos(0,0)\p1}m 522 13 l 613 13 611 178 566 190 524 168{\p0}", style="sign_box"),
        _make_event(10000, 14000, "Comic by", "Komiks: Wydawnictwo Alfa", style="sign_box"),
    ]
    en_events = [
        _make_event(500, 900, "GuardC", "Oof...", style="main screener"),
        _make_event(1000, 3000, "HeroA", "That was really close.", style="main screener"),
        _make_event(10000, 14000, "SignBox", r"{\an7\pos(0,0)\p1}m 522 13 l 613 13 611 178 566 190 524 168{\p0}", style="sign_box"),
        _make_event(10000, 14000, "Comic by", "Comic by Alpha Press", style="sign_box"),
    ]
    jsonl_records = [
        {
            "stage": "line_evolution",
            "line_id": 1,
            "payload": {
                "line_id": 1,
                "start_ms": 1000,
                "actor": "HeroA",
                "style": "main screener",
                "is_sign": False,
                "en_text": "That was really close.",
                "linter_pl": "To było naprawdę blisko.",
                "telemetry_tag": "[Mówca: HeroA (MASCULINE)]",
                "notes_meta": {},
            },
        },
        {
            "stage": "line_evolution",
            "line_id": 3,
            "payload": {
                "line_id": 3,
                "start_ms": 10000,
                "actor": "Comic by",
                "style": "sign_box",
                "is_sign": False,  # even if mislogged as non-sign, vector \p1 MUST NOT steal this record!
                "en_text": "Comic by Alpha Press",
                "linter_pl": "Komiks: Wydawnictwo Alfa",
                "telemetry_tag": "",
                "notes_meta": {},
            },
        },
    ]

    res = _run_synthetic_e1(tmp_path, pl_events, en_events, jsonl_records)
    lc_flags = [f for f in res["amber_flags"] if f["code"] == "LOWERCASE_AFTER_SENTENCE_END"]
    assert lc_flags == []
    vec_flags = [f for f in res["red_flags"] if f["code"] == "VECTOR_DRAWING_CORRUPTED"]
    assert vec_flags == []


@pytest.mark.unit
def test_13x7c_gate_respects_explicit_king_actor_title_against_female_alias_collision(tmp_path: Path):
    pl_events = [
        _make_event(1000, 4000, "King HeroA", "Poświęciłem całe życie królestwu.", style="main screener"),
        _make_event(4500, 7500, "HeroA", "Poświęciłem całe życie.", style="main screener"),
        _make_event(8000, 11000, "Queen HeroineB", "Poświęciłam całe życie królestwu.", style="main screener"),
    ]
    en_events = [
        _make_event(1000, 4000, "King HeroA", "I dedicated my whole life to the kingdom.", style="main screener"),
        _make_event(4500, 7500, "HeroA", "I dedicated my whole life.", style="main screener"),
        _make_event(8000, 11000, "Queen HeroineB", "I dedicated my whole life to the kingdom.", style="main screener"),
    ]
    jsonl_records = [
        {
            "stage": "series_bible",
            "payload": {
                "bible_summary": {"slug": "test_reincarnation_series"},
                "character_registry": {
                    "HeroA": {"gender": "FEMALE", "priority": "P0", "has_verified_gender": True, "aliases": ["HeroA"]},
                    "King HeroA": {"gender": "FEMALE", "priority": "P0", "has_verified_gender": True, "aliases": ["HeroA"]},
                    "Queen HeroineB": {"gender": "MALE", "priority": "P0", "has_verified_gender": True, "aliases": ["HeroineB"]},
                },
                "relations": {},
            },
        },
        {
            "stage": "line_evolution",
            "line_id": 0,
            "payload": {
                "line_id": 0,
                "start_ms": 1000,
                "actor": "King HeroA",
                "style": "main screener",
                "is_sign": False,
                "en_text": en_events[0].text,
                "linter_pl": pl_events[0].text,
                "telemetry_tag": "[Mówca: King HeroA (MASCULINE)]",
                "notes_meta": {},
            },
        },
        {
            "stage": "line_evolution",
            "line_id": 1,
            "payload": {
                "line_id": 1,
                "start_ms": 4500,
                "actor": "HeroA",
                "style": "main screener",
                "is_sign": False,
                "en_text": en_events[1].text,
                "linter_pl": pl_events[1].text,
                "telemetry_tag": "[Mówca: HeroA (FEMININE)]",
                "notes_meta": {},
            },
        },
        {
            "stage": "line_evolution",
            "line_id": 2,
            "payload": {
                "line_id": 2,
                "start_ms": 8000,
                "actor": "Queen HeroineB",
                "style": "main screener",
                "is_sign": False,
                "en_text": en_events[2].text,
                "linter_pl": pl_events[2].text,
                "telemetry_tag": "[Mówca: Queen HeroineB (FEMININE)]",
                "notes_meta": {},
            },
        },
    ]

    res = _run_synthetic_e1(tmp_path, pl_events, en_events, jsonl_records)
    g1p_flags = [f for f in res["red_flags"] if f["code"] == "GENDER_1P_MISMATCH"]
    # King HeroA -> 0 FP, Queen HeroineB -> 0 FP, untitled HeroA (FEMALE) with masc verb -> caught!
    assert len(g1p_flags) == 1
    assert g1p_flags[0]["ass_idx"] == 2
    assert "HeroA(FEMALE)" in g1p_flags[0]["snippet"]

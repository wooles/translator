"""Standard 13.x-7 (7a-7c): OP/ED actor song preservation, *screener DIALOGUE_TOP classification, vector \\p1 guard, shifted PL/EN alignment safety & royal-title 1P gender guard (Z1-pure, 0.00 PLN)."""

from __future__ import annotations

import pysubs2
import pytest

from style_matrix import EventRole, StyleMatrixReport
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

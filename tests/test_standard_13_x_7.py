"""Standard 13.x-7 (7a-7c): OP/ED actor song preservation, *screener DIALOGUE_TOP classification, vector \\p1 guard, shifted PL/EN alignment safety & royal-title 1P gender guard (Z1-pure, 0.00 PLN)."""

from __future__ import annotations

import pysubs2
import pytest

from translator import is_song_line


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

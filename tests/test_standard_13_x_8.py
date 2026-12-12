# -*- coding: utf-8 -*-
"""
Regression tests for Standard 13.x-8 (8a -> 8b -> 8c).
100% Z1-pure (zero anime/character proper names, zero network calls).
"""

import pysubs2

from translator import (
    _guard_post_eqg_cpl_regression,
    _repair_post_eqg_corrupted_n_prefix,
)


def test_13x8a_repair_post_eqg_corrupted_n_prefix_fixes_nobchodza_and_preserves_valid_words():
    ev_with_nl = pysubs2.SSAEvent(
        start=1000,
        end=3500,
        style="Default",
        name="HeroA",
        text=r"W klasie wszyscy Nobchodzą\Nsię ze mną jak z jajkiem.",
    )
    ev_lost_nl = pysubs2.SSAEvent(
        start=4000,
        end=6500,
        style="Default",
        name="HeroA",
        text="Oni Nodwrócili się natychmiast.",
    )
    ev_valid_n = pysubs2.SSAEvent(
        start=7000,
        end=9500,
        style="Default",
        name="HeroineB",
        text="Nikt nie przyszedł na spotkanie.",
    )
    pre_texts = [
        r"W klasie wszyscy obchodzą\Nsię ze mną jak z jajkiem.",
        r"Oni odwrócili\Nsię natychmiast.",
        "Nikt nie przyszedł na spotkanie.",
    ]

    fixed = _repair_post_eqg_corrupted_n_prefix(
        [ev_with_nl, ev_lost_nl, ev_valid_n],
        pre_eqg_texts=pre_texts,
    )

    assert fixed == 2
    assert ev_with_nl.text == r"W klasie wszyscy obchodzą\Nsię ze mną jak z jajkiem."
    assert ev_lost_nl.text == r"Oni \Nodwrócili się natychmiast."
    assert "  " not in ev_lost_nl.text
    assert ev_valid_n.text == "Nikt nie przyszedł na spotkanie."


def test_13x8a_guard_post_eqg_cpl_regression_reverts_worse_line_wrap_and_keeps_an8():
    pre_wrap = r"Wydają się dość blisko, ale czy\Nnie poznali się przypadkiem niedawno?"
    post_worse = r"Wydają się dość blisko,\Nale czy nie poznali się przypadkiem niedawno?"

    ev_plain = pysubs2.SSAEvent(
        start=1000,
        end=4000,
        style="Default",
        name="HeroA",
        text=post_worse,
    )
    ev_with_an8 = pysubs2.SSAEvent(
        start=5000,
        end=8000,
        style="Default",
        name="HeroineB",
        text=r"{\an8}" + post_worse,
    )
    ev_lex_fix = pysubs2.SSAEvent(
        start=9000,
        end=12000,
        style="Default",
        name="HeroA",
        text=r"Wydają się dość blisko,\Nale czy nie poznali się przypadkiem wczoraj?",
    )
    ev_pos_sign = pysubs2.SSAEvent(
        start=13000,
        end=16000,
        style="Sign",
        name="",
        text=r"{\pos(320,80)}" + post_worse,
    )

    reverted = _guard_post_eqg_cpl_regression(
        [ev_plain, ev_with_an8, ev_lex_fix, ev_pos_sign],
        pre_eqg_texts=[
            pre_wrap,
            pre_wrap,
            pre_wrap,
            r"{\pos(320,80)}" + pre_wrap,
        ],
    )

    assert reverted == 2
    assert ev_plain.text == pre_wrap
    assert ev_with_an8.text == r"{\an8}" + pre_wrap
    assert ev_lex_fix.text == r"Wydają się dość blisko,\Nale czy nie poznali się przypadkiem wczoraj?"
    assert ev_pos_sign.text == r"{\pos(320,80)}" + post_worse

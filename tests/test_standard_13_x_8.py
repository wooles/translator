# -*- coding: utf-8 -*-
"""
Regression tests for Standard 13.x-8 (8a -> 8b -> 8c).
100% Z1-pure (zero anime/character proper names, zero network calls).
"""

import pysubs2

from style_matrix import EventRole, StyleMatrixReport
from translator import (
    _guard_post_eqg_cpl_regression,
    _repair_post_eqg_corrupted_n_prefix,
    detect_event_visual_type,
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


def test_13x8b_style_matrix_classifies_bare_top_style_with_real_speaker_as_dialogue_top():
    subs = pysubs2.SSAFile()
    subs.styles["Top"] = pysubs2.SSAStyle(alignment=pysubs2.Alignment.TOP_CENTER)

    ev_heroine = pysubs2.SSAEvent(
        start=1000,
        end=3500,
        style="Top",
        name="HeroineB",
        text="Okay, then the three of us should eat lunch together!",
    )
    ev_teacher = pysubs2.SSAEvent(
        start=4000,
        end=6000,
        style="Top",
        name="TeacherD",
        text="Hey! HeroineB!",
    )
    ev_empty_actor = pysubs2.SSAEvent(
        start=7000,
        end=9000,
        style="Top",
        name="",
        text="Notice board",
    )
    ev_text_actor = pysubs2.SSAEvent(
        start=10000,
        end=12000,
        style="Top",
        name="text",
        text="Balance",
    )
    ev_pos_sign = pysubs2.SSAEvent(
        start=13000,
        end=15000,
        style="Top",
        name="HeroineB",
        text=r"{\pos(320,80)}Pinned sign",
    )
    subs.events.extend([ev_heroine, ev_teacher, ev_empty_actor, ev_text_actor, ev_pos_sign])
    report = StyleMatrixReport(subs)

    assert report.classify_single_event(ev_heroine)[0] == EventRole.DIALOGUE_TOP
    v_heroine = detect_event_visual_type(ev_heroine, "", style_report=report)
    assert v_heroine["is_sign"] is False
    assert v_heroine["is_top"] is True

    assert report.classify_single_event(ev_teacher)[0] == EventRole.DIALOGUE_TOP
    assert report.classify_single_event(ev_empty_actor)[0] == EventRole.SIGN_OVERLAY
    assert report.classify_single_event(ev_text_actor)[0] == EventRole.SIGN_OVERLAY
    assert report.classify_single_event(ev_pos_sign)[0] == EventRole.SIGN_LOCATIONAL

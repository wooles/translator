"""Standard 13.x-4c: Structural ALL CAPS invariant tests (Z1-pure, 0.00 PLN)."""

from __future__ import annotations

import pysubs2
import pytest

from style_matrix import EventRole, StyleMatrixReport, is_structural_all_caps_sign
from translator import _deduplicate_episode_signs, detect_event_visual_type


def _build_subs_with_styles() -> pysubs2.SSAFile:
    subs = pysubs2.SSAFile()
    subs.styles["Default"] = pysubs2.SSAStyle(alignment=2)
    subs.styles["italics"] = pysubs2.SSAStyle(alignment=2, italic=True)
    subs.styles["flashback"] = pysubs2.SSAStyle(alignment=2)
    subs.styles["Sign"] = pysubs2.SSAStyle(alignment=8)
    subs.styles["top"] = pysubs2.SSAStyle(alignment=8)
    return subs


@pytest.mark.unit
def test_13x4c_single_letter_pronoun_i_is_dialogue_not_all_caps_sign():
    samples = ["I—", "I...", "I?!", "I.", '"I—"']
    styles_actors = [
        ("Default", "LadyB"),
        ("Default", ""),
        ("italics", "LadyB"),
        ("flashback", "SpeakerA"),
    ]

    subs = _build_subs_with_styles()
    idx = 0
    for st, act in styles_actors:
        for txt in samples:
            subs.events.append(
                pysubs2.SSAEvent(
                    start=idx * 5000 + 1000,
                    end=idx * 5000 + 4500,  # 3500 ms > 2500 ms (cannot rely on is_short_spoken_call)
                    style=st,
                    name=act,
                    text=txt,
                )
            )
            idx += 1

    report = StyleMatrixReport(subs)
    for i, ev in enumerate(subs.events):
        assert is_structural_all_caps_sign(ev.text, style_name=ev.style, actor_name=ev.name) is False
        role, _ = report.classify_single_event(ev)
        assert role == EventRole.DIALOGUE_BOTTOM, f"Unexpected role {role} for ({ev.style}, {ev.name}, {ev.text!r})"

        v_with_rep = detect_event_visual_type(ev, "", style_report=report)
        v_no_rep = detect_event_visual_type(ev, "", style_report=None)
        assert v_with_rep["is_sign"] is False
        assert v_no_rep["is_sign"] is False

    raw_entries = [(i, ev, ev.plaintext or ev.text, "") for i, ev in enumerate(subs.events)]
    _, _, all_caps_indices = _deduplicate_episode_signs(raw_entries, style_report=report)
    assert all_caps_indices == set()


@pytest.mark.unit
def test_13x4c_single_uppercase_letter_dialogue_requires_min_2_letters():
    subs = _build_subs_with_styles()
    # 1-letter dialogue lines with named actor and long duration (3500 ms) -> NOT signs
    for i, txt in enumerate(["A—", "O!", "W..."]):
        subs.events.append(
            pysubs2.SSAEvent(
                start=i * 5000 + 1000,
                end=i * 5000 + 4500,
                style="Default",
                name="SpeakerA",
                text=txt,
            )
        )

    # Genuine 1-letter on-screen signs (Sign style, SIGN actor, or explicit \pos) -> STILL signs
    sign_events_start = len(subs.events)
    subs.events.append(
        pysubs2.SSAEvent(start=20000, end=23500, style="Sign", name="Sign", text="A")
    )
    subs.events.append(
        pysubs2.SSAEvent(start=25000, end=28500, style="Default", name="SIGN", text="A")
    )
    subs.events.append(
        pysubs2.SSAEvent(start=30000, end=33500, style="Default", name="", text=r"{\pos(120,80)}A")
    )

    report = StyleMatrixReport(subs)

    for i in range(sign_events_start):
        ev = subs.events[i]
        role, _ = report.classify_single_event(ev)
        assert role == EventRole.DIALOGUE_BOTTOM
        assert detect_event_visual_type(ev, "", style_report=report)["is_sign"] is False
        assert detect_event_visual_type(ev, "", style_report=None)["is_sign"] is False

    for i in range(sign_events_start, len(subs.events)):
        ev = subs.events[i]
        role, _ = report.classify_single_event(ev)
        assert role in (EventRole.SIGN_OVERLAY, EventRole.SIGN_LOCATIONAL)
        assert detect_event_visual_type(ev, "", style_report=report)["is_sign"] is True
        assert detect_event_visual_type(ev, "", style_report=None)["is_sign"] is True


@pytest.mark.unit
def test_13x4c_legitimate_multi_letter_all_caps_signs_preserved():
    subs = _build_subs_with_styles()
    ev_chap = pysubs2.SSAEvent(
        start=1000,
        end=4000,
        style="Default",
        name="",
        text="CHAPTER ONE: THE SACRED CITADEL",
    )
    ev_shop = pysubs2.SSAEvent(
        start=6000,
        end=9000,
        style="Sign",
        name="Sign",
        text="SKLEP",
    )
    ev_ep = pysubs2.SSAEvent(
        start=11000,
        end=14500,
        style="top",
        name="EPTITLE",
        text="MY SWORD BURNS! BLADE SLASH!",
    )
    subs.events.extend([ev_chap, ev_shop, ev_ep])

    report = StyleMatrixReport(subs)

    for ev in (ev_chap, ev_shop, ev_ep):
        role, _ = report.classify_single_event(ev)
        assert role == EventRole.SIGN_OVERLAY
        assert detect_event_visual_type(ev, "", style_report=report)["is_sign"] is True
        assert detect_event_visual_type(ev, "", style_report=None)["is_sign"] is True

    raw_entries = [(i, ev, ev.plaintext or ev.text, "") for i, ev in enumerate(subs.events)]
    _, _, all_caps_indices = _deduplicate_episode_signs(raw_entries, style_report=report)
    assert {0, 1, 2}.issubset(all_caps_indices)

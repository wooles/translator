"""Standard 12.3.2 #4: Post-EQG uppercase sign shield (#4a) & italics \\an8 dialogue guard (#4b) (Z1-pure, 0.00 PLN)."""

from __future__ import annotations

import re

import pysubs2
import pytest

from avt_linter import EpisodeQualityGate
from style_matrix import EventRole, StyleMatrixReport
from translator import (
    _restore_all_caps_signs_after_eqg,
    detect_event_visual_type,
)


@pytest.mark.unit
def test_4a_all_caps_sign_preserved_after_eqg_glossary_substitution():
    subs = pysubs2.SSAFile()
    subs.styles["top"] = pysubs2.SSAStyle(alignment=8)
    subs.styles["Default"] = pysubs2.SSAStyle(alignment=2)

    ev_title = pysubs2.SSAEvent(
        start=1000,
        end=4500,
        style="top",
        name="EPTITLE",
        text=r"{\an8}MÓJ MIECZ PŁONIE! BŁYSK\NOSTRZA!",
    )
    setattr(ev_title, "_all_caps_sign_preserve", True)
    setattr(ev_title, "source_en", "MY SWORD BURNS! BLADE SLASH!")

    ev_title_mutated = pysubs2.SSAEvent(
        start=5000,
        end=8500,
        style="top",
        name="EPTITLE",
        text=r"{\an8\bord2}MÓJ MIECZ PŁONIE! Błysk\NOstrza!",
    )
    setattr(ev_title_mutated, "_all_caps_sign_preserve", True)
    setattr(ev_title_mutated, "source_en", "MY SWORD BURNS! BLADE SLASH!")

    ev_dialogue = pysubs2.SSAEvent(
        start=9000,
        end=12000,
        style="Default",
        name="SpeakerA",
        text="Mój miecz to Błysk Ostrza.",
    )
    setattr(ev_dialogue, "source_en", "My sword is Blade Slash.")

    subs.events.extend([ev_title, ev_title_mutated, ev_dialogue])

    all_caps_ids = {id(ev) for ev in subs.events if getattr(ev, "_all_caps_sign_preserve", False)}

    # Pass 1: run real EpisodeQualityGate with Title Case glossary entry
    subs_after_eqg, _qg_fixes = EpisodeQualityGate.audit_and_fix_entire_episode(
        subs,
        custom_glossary={"Blade Slash": "Błysk Ostrza"},
        enforce_line_split=True,
        strict_positive_domain=True,
    )
    # Also simulate Title Case glossary rewrite on ev_title directly (non-tautological check)
    subs_after_eqg.events[0].text = r"{\an8}MÓJ MIECZ PŁONIE! Błysk\NOstrza!"

    restored_cnt = _restore_all_caps_signs_after_eqg(
        subs_after_eqg.events,
        all_caps_event_ids=all_caps_ids,
    )
    assert restored_cnt >= 2

    out_title_0 = subs_after_eqg.events[0].text
    out_title_1 = subs_after_eqg.events[1].text
    out_dialogue = subs_after_eqg.events[2].text

    assert out_title_0 == r"{\an8}MÓJ MIECZ PŁONIE! BŁYSK\NOSTRZA!"
    assert r"{\an8}" in out_title_0 and r"\AN8" not in out_title_0
    assert r"\N" in out_title_0 and r"\n" not in out_title_0

    assert r"{\an8\bord2}" in out_title_1 and r"\AN8" not in out_title_1
    assert "BŁYSK" in out_title_1 and "OSTRZA" in out_title_1
    visible_1 = re.sub(r"\{[^}]*\}|\\[Nnh]", "", out_title_1)
    assert not any(ch.islower() for ch in visible_1)

    # Normal spoken dialogue without _all_caps_sign_preserve stays mixed-case
    assert out_dialogue == "Mój miecz to Błysk Ostrza."

    # Check id-only protection when attribute is absent
    ev_id_only = pysubs2.SSAEvent(
        start=13000,
        end=15000,
        style="top",
        name="EPTITLE",
        text=r"{\an8}Tytuł\NOdcinka",
    )
    assert _restore_all_caps_signs_after_eqg([ev_id_only], all_caps_event_ids={id(ev_id_only)}) == 1
    assert ev_id_only.text == r"{\an8}TYTUŁ\NODCINKA"


@pytest.mark.unit
def test_4a_all_caps_shield_skips_vector_drawings():
    raw_vec = r"{\p1\pos(0,0)\bord0}m 0 0 l 100 0 100 50 0 50{\p0}"
    ev_vec = pysubs2.SSAEvent(start=1000, end=3000, style="Sign", name="Sign", text=raw_vec)
    setattr(ev_vec, "_all_caps_sign_preserve", True)

    restored = _restore_all_caps_signs_after_eqg([ev_vec], all_caps_event_ids={id(ev_vec)})
    assert restored == 0
    assert ev_vec.text == raw_vec
    assert "m 0 0 l 100 0" in ev_vec.text
    assert "M 0 0 L 100 0" not in ev_vec.text


@pytest.mark.unit
def test_4b_italics_with_an8_classified_as_dialogue_top_not_sign():
    subs = pysubs2.SSAFile()
    subs.styles["italics"] = pysubs2.SSAStyle(italic=True, alignment=2)
    subs.styles["Flashback Italics"] = pysubs2.SSAStyle(italic=True, alignment=2)
    subs.styles["Top Italics"] = pysubs2.SSAStyle(italic=True, alignment=8)
    subs.styles["Sign Italics"] = pysubs2.SSAStyle(italic=True, alignment=8)
    subs.styles["top"] = pysubs2.SSAStyle(alignment=8)
    subs.styles["OP_Romaji"] = pysubs2.SSAStyle(alignment=8)

    ev1 = pysubs2.SSAEvent(
        start=1000,
        end=4000,
        style="italics",
        name="EchoVoice",
        text=r"{\an8}People won't respect you \Nif you're not A-rank.",
    )
    ev2 = pysubs2.SSAEvent(
        start=5000,
        end=8000,
        style="Flashback Italics",
        name="SpeakerA",
        text=r"{\an8}Remember what I told you.",
    )
    ev3 = pysubs2.SSAEvent(
        start=9000,
        end=11500,
        style="Top Italics",
        name="SpeakerA",
        text="Just a quiet thought.",
    )
    ev4 = pysubs2.SSAEvent(
        start=12000,
        end=14500,
        style="Sign Italics",
        name="Sign",
        text=r"{\an8}Storefront Notice",
    )
    ev5 = pysubs2.SSAEvent(
        start=15000,
        end=18000,
        style="top",
        name="EPTITLE",
        text="CHAPTER TITLE IN CAPS",
    )
    ev6 = pysubs2.SSAEvent(
        start=19000,
        end=22000,
        style="italics",
        name="Sign",
        text=r"{\pos(120,80)}Wall Poster",
    )
    ev_song = pysubs2.SSAEvent(
        start=23000,
        end=26000,
        style="OP_Romaji",
        name="",
        text="Opening lyric line",
    )
    subs.events.extend([ev1, ev2, ev3, ev4, ev5, ev6, ev_song])

    report = StyleMatrixReport(subs)

    assert report.event_roles[0] == EventRole.DIALOGUE_TOP
    assert report.event_roles[1] == EventRole.DIALOGUE_TOP
    assert report.event_roles[2] == EventRole.DIALOGUE_TOP
    assert report.event_roles[3] == EventRole.SIGN_OVERLAY
    assert report.event_roles[4] == EventRole.SIGN_OVERLAY
    assert report.event_roles[5] == EventRole.SIGN_LOCATIONAL
    assert report.event_roles[6] == EventRole.SONG_LYRICS

    # Verify detect_event_visual_type both with style_report and in fallback mode
    for ev_dlg in (ev1, ev2, ev3):
        vt_rep = detect_event_visual_type(ev_dlg, style_report=report)
        assert vt_rep["is_sign"] is False
        assert vt_rep["is_top"] is True
        vt_fb = detect_event_visual_type(ev_dlg)
        assert vt_fb["is_sign"] is False
        assert vt_fb["is_top"] is True

    for ev_sgn in (ev4, ev5, ev6):
        vt_rep = detect_event_visual_type(ev_sgn, style_report=report)
        assert vt_rep["is_sign"] is True
        vt_fb = detect_event_visual_type(ev_sgn)
        assert vt_fb["is_sign"] is True

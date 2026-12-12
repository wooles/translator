# -*- coding: utf-8 -*-
"""
Regression tests for Standard 13.x-8 (8a -> 8b -> 8c).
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


def test_13x8c_gate_flags_corrupted_n_prefix_as_red_without_fp_on_valid_words(tmp_path):
    pl_lines = [
        (1000, 4000, "Default", "HeroineB", r"W klasie wszyscy Nobchodzą\Nsię ze mną jak z jajkiem."),
        (5000, 8000, "Default", "HeroA", "Nigdy nie widziałem czegoś takiego."),
    ]
    en_lines = [
        (1000, 4000, "Default", "HeroineB", "Everyone in class walks on eggshells around me."),
        (5000, 8000, "Default", "HeroA", "I have never seen anything like that."),
    ]
    records = [
        {
            "stage": "series_bible",
            "payload": {
                "bible_summary": {"slug": "synth_test"},
                "character_registry": {
                    "HeroA": {"gender": "MALE", "confidence": 0.99},
                    "HeroineB": {"gender": "FEMALE", "confidence": 0.99},
                },
                "relations": {},
            },
        },
        {
            "stage": "line_evolution",
            "payload": {
                "line_id": 0,
                "actor": "HeroineB",
                "en_text": "Everyone in class walks on eggshells around me.",
                "linter_pl": "W klasie wszyscy obchodzą się ze mną jak z jajkiem.",
                "telemetry_tag": "[Mówca: HeroineB (FEMININE)]",
                "is_sign": False,
                "is_song": False,
                "is_internal_monologue": False,
            },
        },
        {
            "stage": "line_evolution",
            "payload": {
                "line_id": 1,
                "actor": "HeroA",
                "en_text": "I have never seen anything like that.",
                "linter_pl": "Nigdy nie widziałem czegoś takiego.",
                "telemetry_tag": "[Mówca: HeroA (MASCULINE)]",
                "is_sign": False,
                "is_song": False,
                "is_internal_monologue": False,
            },
        },
    ]
    ev_path, pl_path, en_path = _write_synthetic_episode(tmp_path, pl_lines, en_lines, records)
    res = evaluate_episode_e1(ev_path, pl_path, en_path)

    corrupted_flags = [f for f in res["red_flags"] if f["code"] == "CORRUPTED_N_PREFIX"]
    assert len(corrupted_flags) == 1
    assert corrupted_flags[0]["ass_idx"] == 1
    assert "Nobchodzą" in corrupted_flags[0]["snippet"]
    assert res["status"] == "RED"


def test_13x8c_gate_ignores_self_target_in_gender_2p_mismatch(tmp_path):
    pl_lines = [
        (1000, 4000, "Default", "ClubVP", "Dobrze, że wróciłeś."),
        (5000, 8000, "Default", "HeroA", "Dobrze, że wróciłeś."),
    ]
    en_lines = [
        (1000, 4000, "Default", "ClubVP", "Good thing you came back."),
        (5000, 8000, "Default", "HeroA", "Good thing you came back."),
    ]
    records = [
        {
            "stage": "series_bible",
            "payload": {
                "bible_summary": {"slug": "synth_self_target"},
                "character_registry": {
                    "ClubVP Surname": {"gender": "FEMALE", "confidence": 0.99, "aliases": ["ClubVP"]},
                    "HeroA": {"gender": "MALE", "confidence": 0.99},
                    "HeroineB": {"gender": "FEMALE", "confidence": 0.99},
                },
                "relations": {},
            },
        },
        {
            "stage": "line_evolution",
            "payload": {
                "line_id": 0,
                "actor": "ClubVP",
                "en_text": "Good thing you came back.",
                "linter_pl": "Dobrze, że wróciłeś.",
                "telemetry_tag": "[Mówca: ClubVP (FEMININE) | Adresat: ClubVP Surname (FEMININE)]",
                "is_sign": False,
                "is_song": False,
                "is_internal_monologue": False,
            },
        },
        {
            "stage": "line_evolution",
            "payload": {
                "line_id": 1,
                "actor": "HeroA",
                "en_text": "Good thing you came back.",
                "linter_pl": "Dobrze, że wróciłeś.",
                "telemetry_tag": "[Mówca: HeroA (MASCULINE) | Adresat: HeroineB (FEMININE)]",
                "is_sign": False,
                "is_song": False,
                "is_internal_monologue": False,
            },
        },
    ]
    ev_path, pl_path, en_path = _write_synthetic_episode(tmp_path, pl_lines, en_lines, records)
    res = evaluate_episode_e1(ev_path, pl_path, en_path)

    g2p_flags = [f for f in res["amber_flags"] if f["code"] == "GENDER_2P_MISMATCH"]
    assert len(g2p_flags) == 1
    assert g2p_flags[0]["ass_idx"] == 2


def test_13x8c_gate_suppresses_unverified_2p_gender_on_matching_explicit_vocative(tmp_path):
    pl_lines = [
        (1000, 4000, "Default", "SisterC", "Dałeś z siebie wszystko, braciszku!"),
        (5000, 8000, "Default", "SisterC", "Zraniłaś ojca!"),
        (9000, 11000, "Default", "HeroA", "Wszystko w porządku."),
        (12000, 14000, "Default", "HeroineB", "Na pewno."),
    ]
    en_lines = [
        (1000, 4000, "Default", "SisterC", "You gave it your all, big brother!"),
        (5000, 8000, "Default", "SisterC", "You hurt father!"),
        (9000, 11000, "Default", "HeroA", "Everything is fine."),
        (12000, 14000, "Default", "HeroineB", "Definitely."),
    ]
    records = [
        {
            "stage": "series_bible",
            "payload": {
                "bible_summary": {"slug": "synth_vocative"},
                "character_registry": {
                    "SisterC": {"gender": "FEMALE", "confidence": 0.99, "has_verified_gender": True},
                    "HeroA": {"gender": "MALE", "confidence": 0.99, "has_verified_gender": True},
                    "HeroineB": {"gender": "FEMALE", "confidence": 0.99, "has_verified_gender": True},
                },
                "relations": {},
            },
        },
        {
            "stage": "profile_prepass",
            "payload": {
                "profile": {
                    "character_dossiers": [
                        {"name": "SisterC", "gender": "FEMALE"},
                        {"name": "HeroA", "gender": "MALE"},
                        {"name": "HeroineB", "gender": "FEMALE"},
                    ],
                    "dramatic_sequences": [
                        {
                            "sequence_name": "LivingRoom",
                            "time_range": "00:00:00 - 00:01:00",
                            "topology_type": "POLYLOGUE",
                            "female_only_scene": False,
                            "male_only_scene": False,
                            "characters_present": ["SisterC", "HeroA", "HeroineB"],
                        }
                    ],
                }
            },
        },
        {
            "stage": "line_evolution",
            "payload": {
                "line_id": 0,
                "actor": "SisterC",
                "en_text": "You gave it your all, big brother!",
                "linter_pl": "Dałeś z siebie wszystko, braciszku!",
                "telemetry_tag": "[Mówca: SisterC (FEMININE) | Scena: POLYLOGUE (n=3)]",
                "is_sign": False,
                "is_song": False,
                "is_internal_monologue": False,
            },
        },
        {
            "stage": "line_evolution",
            "payload": {
                "line_id": 1,
                "actor": "SisterC",
                "en_text": "You hurt father!",
                "linter_pl": "Zraniłaś ojca!",
                "telemetry_tag": "[Mówca: SisterC (FEMININE) | Scena: POLYLOGUE (n=3)]",
                "is_sign": False,
                "is_song": False,
                "is_internal_monologue": False,
            },
        },
        {
            "stage": "line_evolution",
            "payload": {
                "line_id": 2,
                "actor": "HeroA",
                "en_text": "Everything is fine.",
                "linter_pl": "Wszystko w porządku.",
                "telemetry_tag": "[Mówca: HeroA (MASCULINE) | Scena: POLYLOGUE (n=3)]",
                "is_sign": False,
                "is_song": False,
                "is_internal_monologue": False,
            },
        },
        {
            "stage": "line_evolution",
            "payload": {
                "line_id": 3,
                "actor": "HeroineB",
                "en_text": "Definitely.",
                "linter_pl": "Na pewno.",
                "telemetry_tag": "[Mówca: HeroineB (FEMININE) | Scena: POLYLOGUE (n=3)]",
                "is_sign": False,
                "is_song": False,
                "is_internal_monologue": False,
            },
        },
    ]
    ev_path, pl_path, en_path = _write_synthetic_episode(tmp_path, pl_lines, en_lines, records)
    res = evaluate_episode_e1(ev_path, pl_path, en_path)

    unv_flags = [f for f in res["amber_flags"] if f["code"] == "UNVERIFIED_2P_GENDER"]
    assert len(unv_flags) == 1
    assert unv_flags[0]["ass_idx"] == 2
    assert "Zraniłaś" in unv_flags[0]["snippet"]

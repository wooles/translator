"""Non-tautological Z1-pure regression tests for Standard 12.2.7 (OBS-34..37 + E1 gate)."""

import json
import re
from pathlib import Path
from types import SimpleNamespace

import pysubs2
import pytest

from avt_linter import EpisodeQualityGate
from glossary_manager import GlossaryManager
from series_memory import SeriesBible
from tools.audit_e1_gate import evaluate_episode_e1
from translator import _apply_sign_region_prefix


def _write_ass(path: Path, lines: list[tuple[int, int, str, str]]) -> Path:
    subs = pysubs2.SSAFile()
    for start_ms, end_ms, style, text in lines:
        ev = pysubs2.SSAEvent(start=start_ms, end=end_ms, text=text)
        ev.style = style
        subs.events.append(ev)
    subs.save(str(path), encoding="utf-8")
    return path


def _write_events(path: Path, events: list[dict]) -> Path:
    with path.open("w", encoding="utf-8") as fh:
        for item in events:
            fh.write(json.dumps(item, ensure_ascii=False) + "\n")
    return path


@pytest.mark.unit
def test_obs34_glossary_override_blocks_pleonasm_and_oblique_case_corruption():
    gm = GlossaryManager()
    glossary = {
        "Aurelia": "Małżonka Aurelia",
        "Imperial Court": "Dwór Cesarski",
    }

    r1, _ = gm.apply_deterministic_overrides("ojciec Małżonki Aurelia.", glossary)
    assert "Małżonka Aurelia" not in r1

    r2, _ = gm.apply_deterministic_overrides(r"uczynił Małżonkę\NAurelia swoją...", glossary)
    assert "Małżonka Aurelia" not in r2

    r3, _ = gm.apply_deterministic_overrides("pani Aurelia, mogę?", glossary)
    assert "pani Małżonka Aurelia" not in r3

    r4, _ = gm.apply_deterministic_overrides(r"lady\NAurelia ma dość", glossary)
    assert "lady Małżonka Aurelia" not in r4

    r5, _ = gm.apply_deterministic_overrides("ochronić młodą Aurelia przed...", glossary)
    assert "młodą Małżonka Aurelia" not in r5

    r6, _ = gm.apply_deterministic_overrides("przyjaciółki z dzieciństwa, Aurelia...", glossary)
    assert "Małżonka Aurelia" not in r6

    # DEF-12.2.7-1: \N or {...} directly preceding title word must not glue onto first letter
    r7, _ = gm.apply_deterministic_overrides(r"bo nie ma tu pani tej posiadłości,\NMałżonki Aurelia.", glossary)
    assert r7 == r"bo nie ma tu pani tej posiadłości,\NMałżonki Aurelia."

    r8, _ = gm.apply_deterministic_overrides(r"To rozkaz,\NGenerała Aurelia!", {"Aurelia": "Generał Aurelia"})
    assert r8 == r"To rozkaz,\NGenerała Aurelia!"

    r9, _ = gm.apply_deterministic_overrides(r"Chrońcie,\NKsiężniczkę Aurelia!", {"Aurelia": "Księżniczka Aurelia"})
    assert r9 == r"Chrońcie,\NKsiężniczkę Aurelia!"

    r10, _ = gm.apply_deterministic_overrides(r"{\i1}Małżonki Aurelia.", glossary)
    assert r10 == r"{\i1}Małżonki Aurelia."

    # Positive control: standard non-pleonastic term substitution remains intact
    pos, notes = gm.apply_deterministic_overrides("W Imperial Court trwa narada.", glossary)
    assert pos == "W Dwór Cesarski trwa narada."
    assert notes


@pytest.mark.unit
def test_obs35_young_prefix_does_not_force_male_or_overwrite_female_p0_record(tmp_path):
    bible_path = tmp_path / "synthetic_ep01_bible.json"
    bible_path.write_text(
        json.dumps(
            {
                "series_title": "Synthetic Fantasy",
                "characters": {
                    "Elena": {
                        "gender": "FEMALE",
                        "grammatical_gender": "FEMININE",
                        "priority": "P0",
                        "has_verified_gender": True,
                        "description": "Była nałożnica, powiernica Cesarza",
                        "aliases": ["Elena"],
                    },
                    "Young Elena": {
                        "gender": "UNKNOWN",
                        "description": "Postać epizodyczna / tło",
                        "aliases": ["Elena", "Young Elena"],
                    },
                    "Mila": {
                        "gender": "FEMALE",
                        "grammatical_gender": "FEMININE",
                        "priority": "P0",
                        "has_verified_gender": True,
                        "description": "Rozmówczyni",
                        "aliases": ["Mila"],
                    },
                    "Marcus": {
                        "gender": "MALE",
                        "grammatical_gender": "MASCULINE",
                        "priority": "P0",
                        "has_verified_gender": True,
                        "description": "Dowódca straży",
                        "aliases": ["Marcus"],
                    },
                    "Young Marcus": {
                        "gender": "UNKNOWN",
                        "description": "Retrospekcja młodszego wcielenia",
                        "aliases": ["Marcus", "Young Marcus"],
                    },
                },
                "relations": {
                    "Mila -> Elena": "Zwrot: 'pani Elena' (młodsza nałożnica - starsza powiernica) [KOBIETA (Adresat): forma grzecznościowa]"
                },
                "glossary": {},
                "declensions": {},
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    sb = SeriesBible(bible_path=bible_path, storage_dir=tmp_path)
    sb._sanitize_loaded_bible_in_ram()

    chars = sb.data["characters"]
    assert chars["Elena"]["gender"] == "FEMALE"
    assert "MĘŻCZYZNA" not in chars["Elena"].get("description", "")
    assert chars["Young Elena"]["gender"] == "FEMALE"
    assert "[KOBIETA (Adresat)" in sb.data["relations"]["Mila -> Elena"]
    assert "[MĘŻCZYZNA" not in sb.data["relations"]["Mila -> Elena"]
    assert chars["Young Marcus"]["gender"] == "MALE"


@pytest.mark.unit
def test_obs36a_nested_ass_transform_clip_preserves_balanced_parentheses():
    raw_sign = (
        r"{\3c&H000000&\bord3}{\an8}"
        r"{\fad(439,436)\clip(210,14.714,357.572,44)\t(773,4485,\clip(210,15,430,44))}Tytuł"
    )
    out = EpisodeQualityGate.normalize_ass_tags_and_sign_layout(raw_sign, is_sign=True)

    blocks = re.findall(r"\{[^}]*\}", out)
    assert blocks
    for blk in blocks:
        assert blk.count("(") == blk.count(")")
    assert r"\t(773,4485,\clip(210,15,430,44))" in out


@pytest.mark.unit
def test_obs36b_sign_export_preserves_move_and_explicit_alignment_without_forcing_an8():
    prefix = r"{\an2\fs22\bord2\3c&HFFFFFF&\move(212,214,260,358)}"
    top_style = SimpleNamespace(alignment=8)

    out = _apply_sign_region_prefix(prefix, item_region="bottom_left", target_style=top_style)
    assert r"{\an8}" not in out
    assert r"\an2" in out
    assert r"\move(212,214,260,358)" in out

    # Positive control: unpositioned sign still receives regional positioning tag
    plain_style = SimpleNamespace(alignment=2)
    pos_out = _apply_sign_region_prefix(r"{\fs24}", item_region="top_center", target_style=plain_style)
    assert r"{\an8}" in pos_out


@pytest.mark.unit
def test_obs37_glossary_title_propagation_skips_institutional_nouns_and_toponyms(tmp_path):
    bible_path = tmp_path / "synthetic_inst_bible.json"
    bible_path.write_text(
        json.dumps(
            {
                "series_title": "Synthetic Court",
                "characters": {},
                "relations": {},
                "glossary": {
                    "Matron": "Pani Domu Bursztynu",
                    "Amber House": "Dom Bursztynu",
                    "Empress Selene": "Cesarzowa Selene",
                },
                "declensions": {},
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    sb = SeriesBible(bible_path=bible_path, storage_dir=tmp_path)
    sb._sanitize_loaded_bible_in_ram()

    chars = sb.data["characters"]
    assert "Domu" not in chars
    assert "Bursztynu" not in chars
    assert "Selene" in chars
    assert chars["Selene"]["gender"] == "FEMALE"


@pytest.mark.unit
def test_audit_e1_gate_detects_double_titles_unbalanced_ass_and_gender_contradiction(tmp_path):
    # Set A: CLEAN -> GREEN (exit_code == 0)
    a_dir = tmp_path / "set_a"
    a_dir.mkdir()
    a_en = _write_ass(a_dir / "ep.en.ass", [(0, 3000, "Default", "Hello Aurelia.")])
    a_pl = _write_ass(a_dir / "ep.pl.ass", [(0, 3000, "Default", "Witaj, Aurelio.")])
    a_ev = _write_events(
        a_dir / "ep_events.jsonl",
        [
            {"stage": "cli_init", "payload": {"models": {"f1": "gemini-4-hydrogen"}}},
            {"stage": "profile_prepass", "payload": {"profile": {"character_dossiers": [{"name": "Elena", "gender": "FEMALE"}]}}},
            {"stage": "series_bible", "payload": {"character_registry": {"Elena": {"gender": "FEMALE", "priority": "P0"}}}},
            {"stage": "scene_discourse", "payload": {"episode_scene_genders_summary": {"anonymous_ratio": 0.05}}},
            {"stage": "phase1_batch", "payload": {"batch_id": 0, "token_usage": {"model": "gemini-4-hydrogen"}}},
        ],
    )
    res_a = evaluate_episode_e1(a_ev, a_pl, a_en)
    assert res_a["status"] == "GREEN"
    assert res_a["exit_code"] == 0

    # Set B: DOUBLE_OR_BROKEN_TITLE + UNBALANCED_ASS_PARENS + PROFILER_BIBLE_GENDER_CONTRADICTION -> RED (exit_code == 1)
    b_dir = tmp_path / "set_b"
    b_dir.mkdir()
    b_en = _write_ass(
        b_dir / "ep.en.ass",
        [
            (0, 2000, "Signs", "Sign title"),
            (2000, 5000, "Default", "Lady Aurelia is here."),
        ],
    )
    b_pl = _write_ass(
        b_dir / "ep.pl.ass",
        [
            (0, 2000, "Signs", r"{\t(0,500,\clip(1,2,3,4)}Szyld"),
            (2000, 5000, "Default", "Weszła pani Małżonka Aurelia."),
        ],
    )
    b_ev = _write_events(
        b_dir / "ep_events.jsonl",
        [
            {"stage": "profile_prepass", "payload": {"profile": {"character_dossiers": [{"name": "Elena", "gender": "FEMALE"}]}}},
            {"stage": "series_bible", "payload": {"character_registry": {"Elena": {"gender": "MALE", "priority": "P0"}}}},
            {"stage": "scene_discourse", "payload": {"episode_scene_genders_summary": {"anonymous_ratio": 0.05}}},
        ],
    )
    res_b = evaluate_episode_e1(b_ev, b_pl, b_en)
    assert res_b["status"] == "RED"
    assert res_b["exit_code"] == 1
    red_codes = {item["code"] for item in res_b["red_flags"]}
    assert {
        "DOUBLE_OR_BROKEN_TITLE",
        "UNBALANCED_ASS_PARENS",
        "PROFILER_BIBLE_GENDER_CONTRADICTION",
    } <= red_codes

    # Set C: 1 dialogue line at 23.5 CPS (47 chars / 2.0s), wrapped so max CPL <= 42 -> AMBER-SPOT (exit_code == 2)
    c_dir = tmp_path / "set_c"
    c_dir.mkdir()
    text_47_chars = r"To jest zupełnie czyste\Ni długie zdanie na test"  # pure text = 47 chars, each line 23 chars
    c_en = _write_ass(c_dir / "ep.en.ass", [(0, 2000, "Default", "A fast dialogue sentence.")])
    c_pl = _write_ass(c_dir / "ep.pl.ass", [(0, 2000, "Default", text_47_chars)])
    c_ev = _write_events(
        c_dir / "ep_events.jsonl",
        [
            {"stage": "profile_prepass", "payload": {"profile": {"character_dossiers": [{"name": "Elena", "gender": "FEMALE"}]}}},
            {"stage": "series_bible", "payload": {"character_registry": {"Elena": {"gender": "FEMALE", "priority": "P0"}}}},
            {"stage": "scene_discourse", "payload": {"episode_scene_genders_summary": {"anonymous_ratio": 0.05}}},
        ],
    )
    res_c = evaluate_episode_e1(c_ev, c_pl, c_en)
    assert res_c["status"] == "AMBER-SPOT"
    assert res_c["exit_code"] == 2
    assert len(res_c["amber_flags"]) == 1
    assert res_c["amber_flags"][0]["code"] == "CPS_OVER_22"


@pytest.mark.unit
def test_audit_e1_gate_f0_conflict_checks_only_speaker_segment(tmp_path):
    # Negative control (DEF-12.2.7-2): MASCULINE speaker addressing FEMININE addressee at F0=111Hz must NOT trigger RED
    neg_dir = tmp_path / "neg_f0"
    neg_dir.mkdir()
    neg_en = _write_ass(neg_dir / "ep.en.ass", [(0, 2500, "Default", "How are you feeling, Elena?")])
    neg_pl = _write_ass(neg_dir / "ep.pl.ass", [(0, 2500, "Default", "Jak się dzisiaj czujesz, Eleno?")])
    neg_ev = _write_events(
        neg_dir / "ep_events.jsonl",
        [
            {"stage": "cli_init", "payload": {"models": {"f1": "gemini-4-hydrogen"}}},
            {"stage": "scene_discourse", "payload": {"episode_scene_genders_summary": {"anonymous_ratio": 0.05}}},
            {
                "stage": "line_evolution",
                "payload": {
                    "line_id": 0,
                    "batch_id": 0,
                    "local_id": 0,
                    "actor": "Marcus",
                    "f0_hz": 111.0,
                    "telemetry_tag": "[Mówca: Marcus (MASCULINE) | Adresat: Elena (FEMININE) | Scena: DYAD]",
                    "speaker_gender_source": "f0_audio",
                    "is_sign": False,
                    "is_song": False,
                    "linter_pl": "Jak się dzisiaj czujesz, Eleno?",
                },
            },
        ],
    )
    res_neg = evaluate_episode_e1(neg_ev, neg_pl, neg_en)
    assert res_neg["status"] == "GREEN"
    assert not any(f["code"] == "F0_FEMININE_CONFLICT" for f in res_neg["red_flags"])

    # Positive control: FEMININE speaker telemetry at F0=111Hz without p0_bible MUST trigger RED F0_FEMININE_CONFLICT
    pos_dir = tmp_path / "pos_f0"
    pos_dir.mkdir()
    pos_en = _write_ass(pos_dir / "ep.en.ass", [(0, 2500, "Default", "Watch out, Marcus.")])
    pos_pl = _write_ass(pos_dir / "ep.pl.ass", [(0, 2500, "Default", "Uważaj na siebie, Marcusie.")])
    pos_ev = _write_events(
        pos_dir / "ep_events.jsonl",
        [
            {"stage": "cli_init", "payload": {"models": {"f1": "gemini-4-hydrogen"}}},
            {"stage": "scene_discourse", "payload": {"episode_scene_genders_summary": {"anonymous_ratio": 0.05}}},
            {
                "stage": "line_evolution",
                "payload": {
                    "line_id": 0,
                    "batch_id": 0,
                    "local_id": 0,
                    "actor": "UnknownSpeaker",
                    "f0_hz": 111.0,
                    "telemetry_tag": "[Mówca: Elena (FEMININE) | Adresat: Marcus (MASCULINE)]",
                    "speaker_gender_source": "f1_draft",
                    "is_sign": False,
                    "is_song": False,
                    "linter_pl": "Uważaj na siebie, Marcusie.",
                },
            },
        ],
    )
    res_pos = evaluate_episode_e1(pos_ev, pos_pl, pos_en)
    assert res_pos["status"] == "RED"
    assert res_pos["exit_code"] == 1
    assert any(f["code"] == "F0_FEMININE_CONFLICT" for f in res_pos["red_flags"])

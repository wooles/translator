# -*- coding: utf-8 -*-
"""
Regression tests for Standard 13.x-11 (11a -> 11b).
100% Z1-pure (zero anime/character proper names, zero network calls).
"""

import json
from pathlib import Path
import sys
from types import SimpleNamespace

import pysubs2

_TOOLS_DIR = str(Path(__file__).resolve().parent.parent / "tools")
if _TOOLS_DIR not in sys.path:
    sys.path.insert(0, _TOOLS_DIR)

from audit_e1_gate import evaluate_episode_e1
from series_memory import (
    SeriesBible,
    generate_polish_name_declension,
    is_identity_english_title_glossary_leak,
    is_polish_adjective,
)
from translator import (
    _build_authoritative_glossary_entries,
    _guard_f2_silent_lexical_drift,
    sanitize_sub_text,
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


def test_13x11a_sanitize_sub_text_repairs_transposed_ass_italic_and_bold_tags():
    assert sanitize_sub_text(r"Ruszajmy, {\}i1tik{\}i0!") == r"Ruszajmy, {\i1}tik{\i0}!"
    assert sanitize_sub_text(r"{\}b1Uwaga{\}b0") == r"{\b1}Uwaga{\b0}"


def test_13x11a_gate_flags_broken_ass_tag_and_ignores_en_literal_code(tmp_path):
    pl_lines = [
        (1000, 3500, "Default", "GirlA", "Ruszajmy, i1tiki0!"),
        (4500, 7500, "Default", "GirlA", "Sektor B10 jest czysty."),
    ]
    en_lines = [
        (1000, 3500, "Default", "GirlA", r"Let's go {\i1}tik{\i0}!"),
        (4500, 7500, "Default", "GirlA", "Sector B10 is clear."),
    ]
    records = [
        {
            "stage": "series_bible",
            "payload": {
                "bible_summary": {"slug": "synth_broken_ass"},
                "character_registry": {
                    "GirlA": {"gender": "FEMALE", "confidence": 0.99, "has_verified_gender": True},
                },
                "relations": {},
            },
        },
        {
            "stage": "line_evolution",
            "payload": {
                "line_id": 0,
                "start_ms": 1000,
                "actor": "GirlA",
                "en_text": r"Let's go {\i1}tik{\i0}!",
                "linter_pl": "Ruszajmy, i1tiki0!",
                "telemetry_tag": "[Mówca: GirlA (FEMININE)]",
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
                "actor": "GirlA",
                "en_text": "Sector B10 is clear.",
                "linter_pl": "Sektor B10 jest czysty.",
                "telemetry_tag": "[Mówca: GirlA (FEMININE)]",
                "is_sign": False,
                "is_song": False,
                "is_internal_monologue": False,
            },
        },
    ]
    ev_path, pl_path, en_path = _write_synthetic_episode(tmp_path, pl_lines, en_lines, records)
    res = evaluate_episode_e1(ev_path, pl_path, en_path)

    broken_flags = [f for f in res["red_flags"] if f["code"] == "BROKEN_ASS_TAG"]
    assert len(broken_flags) == 1
    assert broken_flags[0]["ass_idx"] == 1
    assert "i1tiki0" in broken_flags[0]["snippet"]
    assert res["status"] == "RED"


def test_13x11a_silent_f2_drift_guard_reverts_unexplained_word_rewrite_and_keeps_formatting():
    # Unexplained lexical rewrite with changes_made=None -> revert to phase1_pl
    p1 = "Nie zdarzyło ci się znienawidzić wilków?"
    drift_cand = "Nie zdarzyło ci się zniweczyć ich nienawiścią?"
    out_rev, tag_rev = _guard_f2_silent_lexical_drift(p1, drift_cand, changes_made=None)
    assert out_rev == p1
    assert tag_rev == "post_f2:silent_drift_revert"

    # Formatting-only edit (\N addition) with changes_made=None -> preserve candidate_pl
    p1_fmt = "To jest testowy napis."
    cand_fmt = r"To jest\Ntestowy napis."
    out_fmt, tag_fmt = _guard_f2_silent_lexical_drift(p1_fmt, cand_fmt, changes_made=None)
    assert out_fmt == cand_fmt
    assert tag_fmt is None

    # Explained lexical change with non-empty changes_made -> preserve candidate_pl
    out_exp, tag_exp = _guard_f2_silent_lexical_drift(p1, drift_cand, changes_made="Kondensacja AVT")
    assert out_exp == drift_cand
    assert tag_exp is None


def test_13x11b_is_polish_adjective_excludes_foreign_ny_names_and_keeps_polish_adjectives():
    # Foreign -nny / -ny given names must NOT be declined as Polish adjectives
    for foreign_name in ("Bonny", "Kenny", "Danny", "Benny", "Boyny"):
        assert is_polish_adjective(foreign_name) is False
        decl = generate_polish_name_declension(foreign_name, "MALE")
        assert not any(v.endswith(("nyej", "nyą")) for v in decl.values())

    # True Polish adjectives must remain recognized
    for pl_adj in ("cenny", "jesienny", "mroczny", "senny", "winny", "czerwony"):
        assert is_polish_adjective(pl_adj) is True


def test_13x11b_profile_kinship_phrase_never_overrides_male_dossier_gender(tmp_path):
    bible_path = tmp_path / "synth_kinship_bible.json"
    bible = SeriesBible(series_name="SynthKinshipSeries", db_path=str(bible_path))
    bible.data["characters"]["Boyny"] = {
        "name": "Boyny",
        "gender": "MALE",
        "grammatical_gender": "MASCULINE",
        "confidence": 0.95,
        "priority": "P0",
        "has_verified_gender": True,
        "aliases": [],
    }
    profile = SimpleNamespace(
        character_dossiers=[SimpleNamespace(name="Boyny", gender="MALE", description="Chłopiec z wioski.")],
        name_declensions=[],
        dramatic_sequences=[
            SimpleNamespace(
                dramatic_summary="Matka Boyny'ego i siostra szukają zaginionego chłopca.",
                female_only_scene=False,
                male_only_scene=False,
                characters_present=["Boyny"],
            )
        ],
        episode_summary="Matka Boyny'ego prosi o pomoc.",
        dialogue_stylization="",
        danger_lines_prescan=[],
        danger_lines=[],
        character_relationships=[],
        glossary=[],
        setting_and_era="",
    )

    bible.synchronize_from_metadata_and_profile(anilist_meta=None, episode_profile=profile)

    rec = bible.data["characters"]["Boyny"]
    assert rec["gender"] == "MALE"
    assert rec["grammatical_gender"] == "MASCULINE"
    decl = bible.data.get("declensions", {}).get("Boyny") or generate_polish_name_declension("Boyny", "MALE")
    assert not any(str(v).endswith(("nyej", "nyą")) for v in decl.values())


def test_13x11b_identity_english_title_glossary_leak_filtered_without_touching_toponyms(tmp_path):
    assert is_identity_english_title_glossary_leak("Lady Regent", "lady Regent") is True
    assert is_identity_english_title_glossary_leak("Westland", "Westland") is False
    assert is_identity_english_title_glossary_leak("High Citadel", "Wysoka Cytadela") is False

    entries = _build_authoritative_glossary_entries(
        combined_glossary={
            "Lady Regent": "lady Regent",
            "Westland": "Westland",
            "High Citadel": "Wysoka Cytadela",
        }
    )
    keys = [e["term_en"] for e in entries]
    assert "Lady Regent" not in keys
    assert "Westland" in keys
    assert "High Citadel" in keys

    bible = SeriesBible(series_name="SynthGlossSeries", db_path=str(tmp_path / "synth_gloss_bible.json"))
    bible.data["glossary"] = {
        "Lady Regent": "lady Regent",
        "Westland": "Westland",
        "High Citadel": "Wysoka Cytadela",
    }
    snap = bible.get_glossary_snapshot()
    assert "Lady Regent" not in snap
    assert snap["Westland"] == "Westland"
    assert snap["High Citadel"] == "Wysoka Cytadela"

# -*- coding: utf-8 -*-
"""
Standard 16.0e regression suite:
1. Truncated recurring_signs blocking on write/read + healing overwrite in SeriesBible
2. Verified non-heuristic P0 protection against Profiler-only conflict + P0 provenance/desc consistency
3. Audit detection (P1_TRUNCATED_RECURRING_SIGN) & --fix-truncated-signs CLI (--dry-run / --apply)
"""

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from series_memory import SeriesBible
from tools import audit_series_bibles as asb


def _write_json(path: Path, payload: dict) -> bytes:
    raw = (json.dumps(payload, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    path.write_bytes(raw)
    return raw


# ==============================================================================
# SECTION 1: Truncated recurring_signs guard (write, read, heal-on-record)
# ==============================================================================
@pytest.mark.unit
def test_16_0e_recurring_signs_blocks_truncated_on_write_and_read_and_heals_on_record(tmp_path: Path):
    bible_path = tmp_path / "SyntheticSignGuard_bible.json"
    en_long = r"The Northern Kingdom Academy\NGrand Examination Hall"
    pl_trunc = "Akademia Północy"  # 15 alnum vs 46 alnum EN (< 50%)
    pl_full = r"Akademia Królestwa Północy\NWielka Sala Egzaminacyjna"

    # 1. Static detector edge cases
    assert SeriesBible._is_truncated_recurring_sign(en_long, pl_trunc) is True
    assert SeriesBible._is_truncated_recurring_sign(en_long, pl_full) is False
    # 2-line EN (>= 25 alnum) collapsed to 1-line PL at ~52% (< 55%) -> truncated
    en_two_line = r"Northern Fortress Gate\NWestern Watchtower"  # 37 alnum
    pl_one_line_52 = "Brama Północnej Twierd"  # 20 alnum (~54%, 1 line)
    assert SeriesBible._is_truncated_recurring_sign(en_two_line, pl_one_line_52) is True
    # Short signs (< 25 alnum) are never flagged as truncated
    assert SeriesBible._is_truncated_recurring_sign("RUSH", "SZTURM") is False
    assert SeriesBible._is_truncated_recurring_sign("HEY!", "HEJ!") is False
    # Normalized |CAPS keys handled cleanly without inflating EN alnum by 4
    assert SeriesBible._is_truncated_recurring_sign(
        "the northern kingdom academy grand examination hall|CAPS",
        pl_trunc,
    ) is True

    # 2. is_persistable_recurring_sign rejects truncated, accepts full
    sb = SeriesBible(slug="SyntheticSignGuard", db_path=str(bible_path))
    sb.file_path = bible_path
    assert sb.is_persistable_recurring_sign(en_long, pl_trunc, actor_name="SIGN", style_name="top") is False
    assert sb.is_persistable_recurring_sign(en_long, pl_full, actor_name="SIGN", style_name="top") is True

    # 3. get_recurring_sign returns None for poisoned truncated entry loaded from disk,
    #    while serving valid short and full entries normally
    key_long = SeriesBible.normalize_recurring_sign_key(en_long, is_all_caps=False)
    key_rush = SeriesBible.normalize_recurring_sign_key("RUSH", is_all_caps=True)
    _write_json(
        bible_path,
        {
            "anime_title": "SyntheticSignGuard",
            "characters": {},
            "relations": {},
            "declensions": {},
            "recurring_signs": {
                key_long: pl_trunc,
                key_rush: "SZTURM",
            },
        },
    )

    sb_loaded = SeriesBible(slug="SyntheticSignGuard", db_path=str(bible_path))
    sb_loaded.file_path = bible_path
    sb_loaded.load()

    assert sb_loaded.get_recurring_sign(en_long, is_all_caps=False) is None
    assert sb_loaded.get_recurring_sign("RUSH", is_all_caps=True) == "SZTURM"

    # 4. record_episode_signs overwrites poisoned truncated entry with full translation,
    #    while preserving first-write-wins for valid non-truncated entries
    added = sb_loaded.record_episode_signs([
        {"en": en_long, "pl": pl_full, "actor": "SIGN", "style": "top", "is_all_caps": False},
        {"en": "RUSH", "pl": "BIEG", "actor": "SIGN", "style": "top", "is_all_caps": True},
    ])
    assert added == 1
    assert sb_loaded.get_recurring_sign(en_long, is_all_caps=False) == pl_full
    assert sb_loaded.get_recurring_sign("RUSH", is_all_caps=True) == "SZTURM"

    # Subsequent attempt to overwrite the now-full sign respects first-write-wins
    added_again = sb_loaded.record_episode_signs([
        {"en": en_long, "pl": r"Inna Nazwa Akademii Północy\NInna Sala Egzaminacyjna", "actor": "SIGN", "style": "top", "is_all_caps": False},
    ])
    assert added_again == 0
    assert sb_loaded.get_recurring_sign(en_long, is_all_caps=False) == pl_full


# ==============================================================================
# SECTION 2: Verified P0 protection on Profiler conflict & description/source sync
# ==============================================================================
@pytest.mark.unit
def test_16_0e_verified_p0_protected_from_profiler_conflict_while_unknown_p2_updates(tmp_path: Path):
    bible_path = tmp_path / "SyntheticP0Conflict_bible.json"
    _write_json(
        bible_path,
        {
            "anime_title": "SyntheticP0Conflict",
            "characters": {
                # Verified non-AniList P0 FEMALE record
                "Selena": {
                    "gender": "FEMALE",
                    "grammatical_gender": "FEMININE",
                    "priority": "P0",
                    "has_verified_gender": True,
                    "confidence": 0.98,
                    "description": "Postać (kobieta)",
                    "aliases": ["Selena"],
                },
                # Unresolved P2 UNKNOWN record that SHOULD accept Profiler P1 inference
                "Alden": {
                    "gender": "UNKNOWN",
                    "grammatical_gender": "UNKNOWN",
                    "priority": "P2",
                    "has_verified_gender": False,
                    "confidence": 0.50,
                    "description": "Nowy wędrowiec z północy",
                    "aliases": ["Alden"],
                },
            },
            "relations": {},
            "declensions": {
                "Selena": {
                    "M": "Selena",
                    "D": "Seleny",
                    "C": "Selenie",
                    "B": "Selenę",
                    "N": "Seleną",
                    "Ms": "Selenie",
                    "W": "Seleno",
                    "gender": "FEMALE",
                }
            },
        },
    )

    sb = SeriesBible(slug="SyntheticP0Conflict", db_path=str(bible_path))
    sb.file_path = bible_path
    sb.load()

    # Conflicting EpisodeProfile: Profiler guesses MALE for Selena and MALE for Alden
    conflicting_profile = SimpleNamespace(
        character_dossiers=[
            SimpleNamespace(name="Selena", gender="MALE"),
            SimpleNamespace(name="Alden", gender="MALE"),
        ],
        name_declensions=[],
        dramatic_sequences=[],
        episode_summary="",
        dialogue_stylization="",
        danger_lines_prescan=[],
    )

    sb._reconcile_registry_gender_in_memory(episode_profile=conflicting_profile)
    sb._sanitize_loaded_bible_in_ram()

    selena = sb.data["characters"]["Selena"]
    assert selena["gender"] == "FEMALE"
    assert selena["grammatical_gender"] == "FEMININE"
    assert selena["priority"] == "P0"
    assert selena["has_verified_gender"] is True
    assert "MĘŻCZYZNA" not in str(selena.get("description") or "").upper()
    assert str(selena.get("gender_source") or "").lower() != "profiler_inference"
    assert sb.data["declensions"]["Selena"]["B"] == "Selenę"

    # UNKNOWN/P2 character still gets Profiler inference as P1 (has_verified_gender=False)
    alden = sb.data["characters"]["Alden"]
    assert alden["gender"] == "MALE"
    assert alden["grammatical_gender"] == "MASCULINE"
    assert alden["priority"] == "P1"
    assert alden["has_verified_gender"] is False
    assert float(alden["confidence"]) <= 0.80
    assert alden["gender_source"] == "profiler_inference"


@pytest.mark.unit
def test_16_0e_sanitize_ram_repairs_contradictory_desc_and_stale_profiler_source_on_p0_merge(tmp_path: Path):
    bible_path = tmp_path / "SyntheticP0Sanitize_bible.json"
    _write_json(
        bible_path,
        {
            "anime_title": "SyntheticP0Sanitize",
            "characters": {
                # Full name had stale profiler_inference + MALE desc; short alias is verified P0 FEMALE
                "Klara Vance": {
                    "gender": "MALE",
                    "priority": "P1",
                    "has_verified_gender": False,
                    "confidence": 0.80,
                    "gender_source": "profiler_inference",
                    "description": "Postać (MĘŻCZYZNA)",
                },
                "Klara": {
                    "gender": "FEMALE",
                    "grammatical_gender": "FEMININE",
                    "priority": "P0",
                    "has_verified_gender": True,
                    "confidence": 0.99,
                    "description": "Główna bohaterka (kobieta)",
                },
            },
            "relations": {},
            "declensions": {},
        },
    )

    sb = SeriesBible(slug="SyntheticP0Sanitize", db_path=str(bible_path))
    sb.file_path = bible_path
    sb.load()

    merged = sb.data["characters"]["Klara Vance"]
    assert merged["gender"] == "FEMALE"
    assert merged["priority"] == "P0"
    assert merged["has_verified_gender"] is True
    assert "MĘŻCZYZNA" not in str(merged.get("description") or "").upper()
    assert str(merged.get("gender_source") or "").lower() != "profiler_inference"


# ==============================================================================
# SECTION 3: audit_series_bibles P1_TRUNCATED_RECURRING_SIGN & --fix-truncated-signs
# ==============================================================================
@pytest.mark.unit
def test_16_0e_audit_series_bibles_detects_and_fixes_truncated_recurring_signs(tmp_path: Path, capsys):
    bibles_dir = tmp_path / "bibles"
    out_dir = tmp_path / "out"
    bibles_dir.mkdir()

    trunc_key = "the northern kingdom academy grand hall|CAPS"
    valid_long_key = "grand royal library of the capital"
    valid_short_key = "rush|CAPS"

    # Bible A has 1 truncated + 2 valid recurring signs
    path_a = bibles_dir / "SeriesA_bible.json"
    raw_a = _write_json(
        path_a,
        {
            "anime_title": "SeriesA",
            "characters": {},
            "relations": {},
            "declensions": {},
            "recurring_signs": {
                trunc_key: "AKADEMIA",
                valid_long_key: "Wielka Królewska Biblioteka Stolicy",
                valid_short_key: "SZTURM",
            },
        },
    )

    # Bible B has ONLY 1 truncated recurring sign -> --apply must remove empty recurring_signs key
    path_b = bibles_dir / "SeriesB_bible.json"
    raw_b = _write_json(
        path_b,
        {
            "anime_title": "SeriesB",
            "characters": {},
            "relations": {},
            "declensions": {},
            "recurring_signs": {
                "episode chronicle of the northern empire": "Kronika",
            },
        },
    )

    # 1. audit_single_bible detects P1_TRUNCATED_RECURRING_SIGN and marks RAM blocked
    res_a = asb.audit_single_bible(path_a)
    trunc_findings = [f for f in res_a["findings"] if f["code"] == "P1_TRUNCATED_RECURRING_SIGN"]
    assert len(trunc_findings) == 1
    assert trunc_findings[0]["key"] == trunc_key
    assert trunc_findings[0]["priority"] == "P1"
    assert trunc_findings[0]["auto_healed_in_ram"] is True

    # Full run_bible_audit includes P1_TRUNCATED_RECURRING_SIGN in class_summary
    audit_res = asb.run_bible_audit(bibles_dir, out_dir)
    assert audit_res["class_summary"]["P1_TRUNCATED_RECURRING_SIGN"]["count"] == 2
    assert audit_res["class_summary"]["P1_TRUNCATED_RECURRING_SIGN"]["bibles"] == 2

    # 2. CLI --fix-truncated-signs --dry-run reports both entries and makes 0 bytes changes
    rc_dry = asb.main(["--bibles-dir", str(bibles_dir), "--fix-truncated-signs", "--dry-run"])
    assert rc_dry == 0
    dry_out = capsys.readouterr().out
    assert "TRUNCATED-SIGNS REMEDIATION | mode=dry-run" in dry_out
    assert "SeriesA_bible.json" in dry_out
    assert "SeriesB_bible.json" in dry_out
    assert path_a.read_bytes() == raw_a
    assert path_b.read_bytes() == raw_b

    # 3. CLI --fix-truncated-signs --apply removes ONLY truncated entries atomically
    rc_apply = asb.main(["--bibles-dir", str(bibles_dir), "--fix-truncated-signs", "--apply"])
    assert rc_apply == 0
    apply_out = capsys.readouterr().out
    assert "TRUNCATED-SIGNS REMEDIATION | mode=apply" in apply_out
    assert "files_written=2" in apply_out

    after_a = json.loads(path_a.read_text(encoding="utf-8"))
    assert trunc_key not in after_a["recurring_signs"]
    assert after_a["recurring_signs"][valid_long_key] == "Wielka Królewska Biblioteka Stolicy"
    assert after_a["recurring_signs"][valid_short_key] == "SZTURM"

    after_b = json.loads(path_b.read_text(encoding="utf-8"))
    assert "recurring_signs" not in after_b

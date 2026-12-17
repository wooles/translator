# -*- coding: utf-8 -*-
"""
Unit tests for tools/audit_series_bibles.py (Standard 14.x-0m F4).
100% offline, deterministic, and Z1-pure (synthetic fixtures in tmp_path only).
"""

import json
from pathlib import Path

from tools import audit_series_bibles as asb


def _write_bible(path: Path, payload: dict) -> bytes:
    raw = (json.dumps(payload, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    path.write_bytes(raw)
    return raw


def test_audit_series_bibles_detects_all_8_classes_and_is_strictly_readonly(tmp_path: Path):
    """Verifies all 8 audit classes (P0..P3) fire accurately while source JSON remains byte-identical."""
    bibles_dir = tmp_path / "bibles"
    out_dir = tmp_path / "out"
    bibles_dir.mkdir()

    payload = {
        "anime_title": "SyntheticAuditSeries",
        "characters": {
            # P0_CHAR_DESC_GENDER_CONFLICT (male role noun + male description marked FEMALE)
            "Doradca": {
                "gender": "FEMALE",
                "has_verified_gender": True,
                "confidence": 0.95,
                "description": "Starszy doradca cesarza",
            },
            # P0_WHISPER_SUSPICIOUS_GENDER (Whisper FEMALE on Japanese male suffix)
            "Haruyuki": {
                "gender": "FEMALE",
                "has_verified_gender": True,
                "confidence": 0.90,
                "description": "Uczeń (zweryfikowano z audio seiyū Whisper)",
            },
            # P0_REL_ADDRESSEE_GENDER_CONFLICT target (auto-extracted from relation -> healed by F3)
            "DamaBeta": {
                "gender": "MALE",
                "has_verified_gender": False,
                "confidence": 0.55,
                "description": "Postać (wyodrębniono z relacji serii)",
            },
            # P2_NON_CHAR_OR_NOISE_IN_CHARACTERS (toponym + technical noise)
            "ZiemiaPolnocna": {
                "gender": "UNKNOWN",
                "entity_category": "TOPONYM",
                "description": "NIE-POSTAĆ toponim północny",
            },
            "New Recruit A": {
                "gender": "MALE",
                "description": "Anonimowy rekrut w tle",
            },
            # P3_UNKNOWN_GENDER_CHARACTERS (legitimate character missing gender)
            "Alder": {
                "gender": "UNKNOWN",
                "description": "Tajemniczy podróżnik",
            },
            # Clean verified characters for declension probes
            "Jan White": {
                "gender": "MALE",
                "has_verified_gender": True,
                "confidence": 0.99,
                "description": "Główny bohater",
            },
            "Wicehrabia X": {
                "gender": "MALE",
                "has_verified_gender": True,
                "confidence": 0.99,
                "description": "Arystokrata",
            },
            "Nori": {
                "gender": "FEMALE",
                "has_verified_gender": True,
                "confidence": 0.99,
                "description": "Uczennica",
            },
        },
        "relations": {
            "Sługa -> DamaBeta": (
                "Zwrot: 'Moja Pani' (sługa -> szlachcianka) "
                "[MĘŻCZYZNA (Adresat) - W 2. os. lp. 'ty' wymóg form męskich: byłeś / zrobiłeś / jesteś pewien]"
            ),
        },
        "declensions": {
            # P1_DECL_PALATAL_APOSTROPHE
            "Jan White": {
                "M": "Jan White",
                "D": "Jana White'a",
                "C": "Janowi White'owi",
                "B": "Jana White'a",
                "N": "Janem White'em",
                "Ms": "Jan White'cie",
                "W": "Jan White",
                "gender": "MALE",
            },
            # P1_DECL_PAREN_SUFFIX
            "Mira (Alias)": {
                "M": "Mira (Alias)",
                "D": "Mira (Alias)a",
                "C": "Mira (Alias)owi",
                "B": "Mira (Alias)a",
                "N": "Mira (Alias)em",
                "Ms": "Mira (Alias)ie",
                "W": "Mira (Alias)",
                "gender": "FEMALE",
            },
            # P1_DECL_CORRUPT_MORPH (-hrabii + female non-a declined)
            "Wicehrabia X": {
                "M": "Wicehrabia X",
                "D": "Wicehrabii X",
                "C": "Wicehrabii X",
                "B": "Wicehrabię X",
                "N": "Wicehrabią X",
                "Ms": "Wicehrabii X",
                "W": "Wicehrabio X",
                "gender": "MALE",
            },
            "Nori": {
                "M": "Nori",
                "D": "Norię",
                "C": "Nori",
                "B": "Norię",
                "N": "Norią",
                "Ms": "Nori",
                "W": "Nori",
                "gender": "FEMALE",
            },
        },
    }
    bible_path = bibles_dir / "SyntheticAuditSeries_bible.json"
    raw_before = _write_bible(bible_path, payload)

    res = asb.run_bible_audit(bibles_dir, out_dir)
    codes_found = {f["code"] for f in res["findings"]}
    expected_all_8 = {c for c, _ in asb.AUDIT_CLASSES}
    assert codes_found == expected_all_8

    # Strictly read-only: 0 bytes changed on disk
    assert bible_path.read_bytes() == raw_before


def test_audit_series_bibles_tracks_auto_healed_in_ram_truthfully(tmp_path: Path):
    """Verifies auto_healed_in_ram=True for F3-healed items and False for unhealed P0/P3 items."""
    bibles_dir = tmp_path / "bibles"
    out_dir = tmp_path / "out"
    bibles_dir.mkdir()

    payload = {
        "anime_title": "SyntheticHealCheck",
        "characters": {
            "DamaGamma": {
                "gender": "MALE",
                "has_verified_gender": False,
                "confidence": 0.50,
                "description": "Postać (wyodrębniono z relacji serii)",
            },
            "Jan White": {
                "gender": "MALE",
                "has_verified_gender": True,
                "confidence": 0.99,
                "description": "Główny bohater",
            },
            "Wicehrabia Północy": {
                "gender": "MALE",
                "has_verified_gender": True,
                "confidence": 0.99,
                "description": "Arystokrata",
            },
            "NieznanyPodroznik": {
                "gender": "UNKNOWN",
                "description": "Wędrowiec z południa",
            },
        },
        "relations": {
            "Rycerz -> DamaGamma": (
                "Zwrot: 'Księżniczko' (rycerz -> księżniczka) "
                "[MĘŻCZYZNA (Adresat) - W 2. os. lp. 'ty' wymóg form męskich: byłeś / zrobiłeś / jesteś pewien]"
            ),
        },
        "declensions": {
            "Jan White": {
                "M": "Jan White",
                "D": "Jana White'a",
                "C": "Janowi White'owi",
                "B": "Jana White'a",
                "N": "Janem White'em",
                "Ms": "Jan White'cie",
                "W": "Jan White",
                "gender": "MALE",
            },
            "Wicehrabia Północy": {
                "M": "Wicehrabia Północy",
                "D": "Wicehrabii Północy",
                "C": "Wicehrabii Północy",
                "B": "Wicehrabię Północy",
                "N": "Wicehrabią Północy",
                "Ms": "Wicehrabii Północy",
                "W": "Wicehrabio Północy",
                "gender": "MALE",
            },
        },
    }
    _write_bible(bibles_dir / "SyntheticHealCheck_bible.json", payload)

    res = asb.run_bible_audit(bibles_dir, out_dir)
    by_code = {f["code"]: f for f in res["findings"]}

    assert by_code["P0_REL_ADDRESSEE_GENDER_CONFLICT"]["auto_healed_in_ram"] is True
    assert by_code["P1_DECL_PALATAL_APOSTROPHE"]["auto_healed_in_ram"] is True
    assert by_code["P1_DECL_CORRUPT_MORPH"]["auto_healed_in_ram"] is True
    assert by_code["P3_UNKNOWN_GENDER_CHARACTERS"]["auto_healed_in_ram"] is False


def test_audit_series_bibles_no_false_positives_on_clean_bible(tmp_path: Path):
    """Verifies a clean bible with valid Western silent-e apostrophe and genitive relation desc gets 0 findings."""
    bibles_dir = tmp_path / "bibles"
    out_dir = tmp_path / "out"
    bibles_dir.mkdir()

    clean_payload = {
        "anime_title": "SyntheticCleanBible",
        "characters": {
            "Jan White": {
                "gender": "MALE",
                "has_verified_gender": True,
                "confidence": 0.99,
                "priority": "P0",
                "description": "Główny bohater, syn królowej",
            },
            "Klara": {
                "gender": "FEMALE",
                "has_verified_gender": True,
                "confidence": 0.99,
                "priority": "P0",
                "description": "Córka króla i wojowniczka",
            },
        },
        "relations": {
            "Jan White -> Klara": (
                "Zwrot: 'Klara / ty' (przyjaciel -> przyjaciółka) "
                "[KOBIETA (Adresat) - W 2. os. lp. 'ty' wymóg form żeńskich: byłaś / zrobiłaś / jesteś pewna]"
            ),
            "Klara -> Jan White": (
                "Zwrot: 'pan/pani' (towarzyszka -> towarzysz) "
                "[MĘŻCZYZNA (Adresat) - W 2. os. lp. 'ty' wymóg form męskich: byłeś / zrobiłeś / jesteś pewien]"
            ),
        },
        "declensions": {
            "Jan White": {
                "M": "Jan White",
                "D": "Jana White'a",
                "C": "Janowi White'owi",
                "B": "Jana White'a",
                "N": "Janem White'em",
                "Ms": "Janie Whicie",
                "W": "Janie White",
                "gender": "MALE",
            },
            "Klara": {
                "M": "Klara",
                "D": "Klary",
                "C": "Klarze",
                "B": "Klarę",
                "N": "Klarą",
                "Ms": "Klarze",
                "W": "Klaro",
                "gender": "FEMALE",
            },
        },
    }
    _write_bible(bibles_dir / "SyntheticCleanBible_bible.json", clean_payload)

    res = asb.run_bible_audit(bibles_dir, out_dir)
    assert res["summary"]["total_findings"] == 0
    assert res["summary"]["bibles_clean"] == 1


def test_audit_series_bibles_cli_generates_json_and_markdown_reports(tmp_path: Path):
    """Verifies CLI entry point creates valid JSON and Markdown reports with summary tables."""
    bibles_dir = tmp_path / "bibles"
    out_dir = tmp_path / "reports"
    bibles_dir.mkdir()

    _write_bible(
        bibles_dir / "SyntheticCliSeries_bible.json",
        {
            "anime_title": "SyntheticCliSeries",
            "characters": {
                "SFX": {
                    "gender": "FEMALE",
                    "description": "Dźwięk tła (zweryfikowano z audio seiyū Whisper)",
                },
            },
            "relations": {},
            "declensions": {},
        },
    )

    rc = asb.main(["--bibles-dir", str(bibles_dir), "--out-dir", str(out_dir)])
    assert rc == 0

    json_file = out_dir / "bible_audit_findings.json"
    md_file = out_dir / "raport_biblii_zatruc.md"
    assert json_file.exists() and md_file.exists()

    parsed = json.loads(json_file.read_text(encoding="utf-8"))
    assert parsed["summary"]["bibles_scanned"] == 1
    assert parsed["summary"]["P0"] >= 1
    assert parsed["summary"]["P2"] >= 1

    md_text = md_file.read_text(encoding="utf-8")
    assert "Auto-leczone F3 w RAM" in md_text
    assert "SyntheticCliSeries_bible.json" in md_text
    assert "P0_WHISPER_SUSPICIOUS_GENDER" in md_text
    assert "P2_NON_CHAR_OR_NOISE_IN_CHARACTERS" in md_text

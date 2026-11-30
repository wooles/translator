"""Non-tautological Z1-pure regression tests for Standard 12.2.8 (GAP-1..5 + OBS-40)."""

import json
from pathlib import Path

import pysubs2
import pytest

from glossary_manager import GlossaryManager
from series_memory import SeriesBible
from tools.audit_e1_gate import evaluate_episode_e1
from translator import MultimodalTranslator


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
def test_gap1_obs34_vocative_panie_blocks_male_title_duplication():
    gm = GlossaryManager()
    glossary = {
        "Orion": "Lord Orion",
        "Caelum": "Mistrz Caelum",
        "Valerius": "Król Valerius",
        "Aurelia": "Małżonka Aurelia",
        "Imperial Court": "Dwór Cesarski",
    }

    r1, _ = gm.apply_deterministic_overrides("Panie Orion, proszę!", glossary)
    assert r1 == "Panie Orion, proszę!"

    r2, _ = gm.apply_deterministic_overrides("Panie Caelum, co teraz?", glossary)
    assert r2 == "Panie Caelum, co teraz?"

    r3, _ = gm.apply_deterministic_overrides(r"Słucham,\NPanie Valerius!", glossary)
    assert r3 == r"Słucham,\NPanie Valerius!"

    r4, _ = gm.apply_deterministic_overrides(r"Pani\hAurelia wzywa.", glossary)
    assert r4 == r"Pani\hAurelia wzywa."

    pos, notes = gm.apply_deterministic_overrides("W Imperial Court trwa narada.", glossary)
    assert pos == "W Dwór Cesarski trwa narada."
    assert notes


@pytest.mark.unit
def test_gap2_obs35_future_and_kid_prefixes_inherit_female_gender_without_breaking_possessive(tmp_path):
    bible_path = tmp_path / "synthetic_gap2_bible.json"
    bible_path.write_text(
        json.dumps(
            {
                "series_title": "Synthetic Chronology",
                "characters": {
                    "Vex": {
                        "gender": "FEMALE",
                        "grammatical_gender": "FEMININE",
                        "priority": "P0",
                        "has_verified_gender": True,
                        "description": "wojowniczka",
                        "aliases": ["Vex"],
                    },
                    "Future Vex": {
                        "gender": "MALE",
                        "grammatical_gender": "MASCULINE",
                        "priority": "P0",
                        "has_verified_gender": True,
                        "description": "mężczyzna",
                        "aliases": ["Vex", "Future Vex"],
                    },
                    "Kid Vex": {
                        "gender": "UNKNOWN",
                        "description": "Postać w retrospekcji",
                        "aliases": ["Kid Vex"],
                    },
                    "Kid Lone": {
                        "gender": "UNKNOWN",
                        "description": "Epizodyczne dziecko bez bazowej postaci",
                        "aliases": ["Kid Lone"],
                    },
                    "Guardian's Kid": {
                        "gender": "UNKNOWN",
                        "description": "Postać epizodyczna",
                        "aliases": ["Guardian's Kid"],
                    },
                },
                "relations": {},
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

    assert chars["Vex"]["gender"] == "FEMALE"
    assert chars["Future Vex"]["gender"] == "FEMALE"
    assert chars["Kid Vex"]["gender"] == "FEMALE"
    assert chars["Kid Lone"]["gender"] == "UNKNOWN"
    assert chars["Guardian's Kid"]["gender"] == "MALE"


@pytest.mark.unit
def test_gap3_obs37_institutional_stems_cover_mecha_scifi_and_all_seven_polish_cases(tmp_path):
    bible_path = tmp_path / "synthetic_gap3_bible.json"
    bible_path.write_text(
        json.dumps(
            {
                "series_title": "Synthetic Multigenre",
                "characters": {},
                "relations": {},
                "glossary": {
                    "MatronOrion": "Pani Korporacji Orion",
                    "FleetCapt": "Pan Floty Północnej",
                    "StormKeeper": "Pani nad Zamkiem Burz",
                    "SnowLord": "Pan na Dworze Śniegu",
                    "OrbitalMatron": "Pani Bazą Orbitalną",
                    "AlchemyMatron": "Pani Instytutu Alchemii",
                    "LadyR": "Pani Radosława",
                    "EmpD": "Cesarzowa Dominika",
                    "LadyS": "Pani Selene",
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

    for forbidden in (
        "Korporacji",
        "Orion",
        "Floty",
        "Północnej",
        "Zamkiem",
        "Burz",
        "Dworze",
        "Śniegu",
        "Bazą",
        "Orbitalną",
        "Instytutu",
        "Alchemii",
    ):
        assert forbidden not in chars, f"Phantom institutional token leaked into characters: {forbidden}"

    for expected_female in ("Radosława", "Dominika", "Selene"):
        assert expected_female in chars
        assert chars[expected_female]["gender"] == "FEMALE"


@pytest.mark.unit
def test_gap4_obs39_audit_gate_f0_check_finds_speaker_segment_in_any_position(tmp_path):
    # Case 1: Reversed segment order with FEMININE unverified speaker & F0=115 Hz -> RED
    d1 = tmp_path / "case1"
    d1.mkdir()
    en1 = _write_ass(d1 / "ep.en.ass", [(0, 2000, "Default", "Stop right there.")])
    pl1 = _write_ass(d1 / "ep.pl.ass", [(0, 2000, "Default", "Zatrzymaj się.")])
    ev1 = _write_events(
        d1 / "ep_events.jsonl",
        [
            {"stage": "cli_init", "payload": {"models": {"f1": "gemini-4-hydrogen"}}},
            {"stage": "scene_discourse", "payload": {"episode_scene_genders_summary": {"anonymous_ratio": 0.05}}},
            {
                "stage": "line_evolution",
                "payload": {
                    "line_id": 0,
                    "batch_id": 0,
                    "local_id": 0,
                    "actor": "Unknown",
                    "f0_hz": 115.0,
                    "telemetry_tag": "[Adresat: Marcus (MASCULINE) | Mówca: Unknown (FEMININE)]",
                    "speaker_gender_source": "f1_draft",
                    "is_sign": False,
                    "is_song": False,
                    "linter_pl": "Zatrzymaj się.",
                },
            },
        ],
    )
    r1 = evaluate_episode_e1(ev1, pl1, en1)
    assert r1["status"] == "RED"
    assert any(f["code"] == "F0_FEMININE_CONFLICT" for f in r1["red_flags"])

    # Case 2: Reversed segment order with MASCULINE speaker addressing FEMININE -> GREEN
    d2 = tmp_path / "case2"
    d2.mkdir()
    en2 = _write_ass(d2 / "ep.en.ass", [(0, 2000, "Default", "Hello Elena.")])
    pl2 = _write_ass(d2 / "ep.pl.ass", [(0, 2000, "Default", "Witaj, Eleno.")])
    ev2 = _write_events(
        d2 / "ep_events.jsonl",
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
                    "f0_hz": 115.0,
                    "telemetry_tag": "[Adresat: Elena (FEMININE) | Mówca: Marcus (MASCULINE)]",
                    "speaker_gender_source": "f0_audio",
                    "is_sign": False,
                    "is_song": False,
                    "linter_pl": "Witaj, Eleno.",
                },
            },
        ],
    )
    r2 = evaluate_episode_e1(ev2, pl2, en2)
    assert r2["status"] == "GREEN"
    assert not any(f["code"] == "F0_FEMININE_CONFLICT" for f in r2["red_flags"])

    # Case 3: Legacy log without speaker_gender_source using P0 alias fallback (P2) -> GREEN
    d3 = tmp_path / "case3"
    d3.mkdir()
    en3 = _write_ass(d3 / "ep.en.ass", [(0, 2000, "Default", "Good morning.")])
    pl3 = _write_ass(d3 / "ep.pl.ass", [(0, 2000, "Default", "Dzień dobry.")])
    ev3 = _write_events(
        d3 / "ep_events.jsonl",
        [
            {"stage": "cli_init", "payload": {"models": {"f1": "gemini-4-hydrogen"}}},
            {
                "stage": "series_bible",
                "payload": {
                    "character_registry": {
                        "Elena Valen": {
                            "gender": "FEMALE",
                            "priority": "P0",
                            "has_verified_gender": True,
                            "aliases": ["ELENA", "Elena Valen"],
                        }
                    }
                },
            },
            {"stage": "scene_discourse", "payload": {"episode_scene_genders_summary": {"anonymous_ratio": 0.05}}},
            {
                "stage": "line_evolution",
                "payload": {
                    "line_id": 0,
                    "batch_id": 0,
                    "local_id": 0,
                    "actor": "ELENA",
                    "f0_hz": 110.0,
                    "telemetry_tag": "[Mówca: ELENA (FEMININE)]",
                    "speaker_gender_source": None,
                    "is_sign": False,
                    "is_song": False,
                    "linter_pl": "Dzień dobry.",
                },
            },
        ],
    )
    r3 = evaluate_episode_e1(ev3, pl3, en3)
    assert r3["status"] == "GREEN"
    assert not any(f["code"] == "F0_FEMININE_CONFLICT" for f in r3["red_flags"])


@pytest.mark.unit
def test_gap5_obs38_audit_gate_allows_intentional_clutter_drop_but_flags_real_missing_line(tmp_path):
    # Set A: Intentional paralinguistic clutter drop -> GREEN, dropped_clutter_count == 1
    da = tmp_path / "set_clutter_ok"
    da.mkdir()
    ena = _write_ass(
        da / "ep.en.ass",
        [
            (0, 1500, "Default", "Let's go."),
            (1500, 2200, "Default", "Man…"),
            (2200, 4000, "Default", "We are late."),
        ],
    )
    pla = _write_ass(
        da / "ep.pl.ass",
        [
            (0, 1500, "Default", "Chodźmy."),
            (2200, 4000, "Default", "Spóźnimy się."),
        ],
    )
    eva = _write_events(
        da / "ep_events.jsonl",
        [
            {"stage": "cli_init", "payload": {"models": {"f1": "gemini-4-hydrogen"}}},
            {"stage": "scene_discourse", "payload": {"episode_scene_genders_summary": {"anonymous_ratio": 0.05}}},
            {"stage": "line_evolution", "payload": {"line_id": 0, "en_text": "Let's go.", "linter_pl": "Chodźmy.", "is_sign": False, "is_song": False}},
            {"stage": "line_evolution", "payload": {"line_id": 1, "en_text": "Man…", "linter_pl": "Ech…", "is_sign": False, "is_song": False}},
            {"stage": "line_evolution", "payload": {"line_id": 2, "en_text": "We are late.", "linter_pl": "Spóźnimy się.", "is_sign": False, "is_song": False}},
        ],
    )
    ra = evaluate_episode_e1(eva, pla, ena)
    assert ra["status"] == "GREEN"
    assert ra["exit_code"] == 0
    assert ra["metrics"]["dropped_clutter_count"] == 1
    assert not any(f["code"] == "LINE_COUNT_MISMATCH" for f in ra["red_flags"])

    # Set B: Genuine missing dialogue line -> RED LINE_COUNT_MISMATCH
    db = tmp_path / "set_missing_bad"
    db.mkdir()
    enb = _write_ass(
        db / "ep.en.ass",
        [
            (0, 1500, "Default", "Let's go."),
            (1500, 3000, "Default", "We should leave now."),
            (3000, 4500, "Default", "We are late."),
        ],
    )
    plb = _write_ass(
        db / "ep.pl.ass",
        [
            (0, 1500, "Default", "Chodźmy."),
            (3000, 4500, "Default", "Spóźnimy się."),
        ],
    )
    evb = _write_events(
        db / "ep_events.jsonl",
        [
            {"stage": "cli_init", "payload": {"models": {"f1": "gemini-4-hydrogen"}}},
            {"stage": "scene_discourse", "payload": {"episode_scene_genders_summary": {"anonymous_ratio": 0.05}}},
            {"stage": "line_evolution", "payload": {"line_id": 0, "en_text": "Let's go.", "linter_pl": "Chodźmy.", "is_sign": False, "is_song": False}},
            {"stage": "line_evolution", "payload": {"line_id": 1, "en_text": "We should leave now.", "linter_pl": "Powinniśmy już wyjść.", "is_sign": False, "is_song": False}},
            {"stage": "line_evolution", "payload": {"line_id": 2, "en_text": "We are late.", "linter_pl": "Spóźnimy się.", "is_sign": False, "is_song": False}},
        ],
    )
    rb = evaluate_episode_e1(evb, plb, enb)
    assert rb["status"] == "RED"
    assert rb["exit_code"] == 1
    assert any(f["code"] == "LINE_COUNT_MISMATCH" for f in rb["red_flags"])


@pytest.mark.unit
def test_obs40_cps_over_22_dialogue_guaranteed_f2_entry_above_batch_cap():
    tr = MultimodalTranslator(api_key="mock_key_z1_test", model="gemini-4-hydrogen", enable_verifier=True)

    # Build 43 dialogue items (total_batches=8, episode_line_cap=115 -> batch_cap=14).
    # First 20 items are blind drafts (score ~150, normal ~14 CPS).
    items = []
    for i in range(43):
        if i < 20:
            items.append(
                {
                    "id": i + 1,
                    "orig_idx": i + 1,
                    "start_ms": i * 2000,
                    "end_ms": i * 2000 + 1800,
                    "speaker": f"Spk_{i}",
                    "en": "We need to talk carefully about the plan.",
                    "pl": "Musimy porozmawiać.",  # 19 chars / 1.8s = 10.6 CPS
                    "is_blind_draft": True,
                }
            )
        elif i == 39:
            # Line #40 (0-based 39): NOT blind draft, base score ~65, 43 chars / 1.80s = 23.9 CPS
            text_43 = "Wszystko to pokazuje, jak mocno się przyda."
            assert len(text_43) == 43
            items.append(
                {
                    "id": 40,
                    "orig_idx": 40,
                    "start_ms": 0,
                    "end_ms": 1800,
                    "speaker": "Marcus",
                    "en": "All of this proves just how useful that skill really is.",
                    "pl": text_43,
                    "is_blind_draft": False,
                    "speaker_confidence": 0.80,
                    "ambiguity_note": "zweryfikuj rejestr",
                }
            )
        else:
            items.append(
                {
                    "id": i + 1,
                    "orig_idx": i + 1,
                    "start_ms": i * 2000,
                    "end_ms": i * 2000 + 2000,
                    "speaker": "Elena",
                    "en": "Agreed.",
                    "pl": "Zgoda.",
                    "is_blind_draft": False,
                }
            )

    selected = tr._select_hydrogen_phase2_candidates(items, total_batches=8, episode_line_cap=115)
    sel_ids = {it["id"] for it in selected}
    assert 40 in sel_ids
    item_40 = next(it for it in selected if it["id"] == 40)
    assert any(r.startswith("cps_over_22") for r in item_40.get("f2_score_reasons", []))
    assert "[Kondensacja AVT: przekroczono 22 CPS]" in str(item_40.get("notes") or "")

    # Negative control #1: is_sign=True at 30 CPS does NOT get cps_over_22
    sign_item = {
        "id": 99,
        "orig_idx": 99,
        "start_ms": 0,
        "end_ms": 1500,
        "is_sign": True,
        "en": "Royal Palace Archive Entry",
        "pl": "Archiwum Pałacu Cesarskiego wejście główne!!",  # 44 chars / 1.5s ~ 29.3 CPS
    }
    tr._select_hydrogen_phase2_candidates([sign_item], total_batches=8, episode_line_cap=115)
    assert not any(r.startswith("cps_over_22") for r in sign_item.get("f2_score_reasons", []))

    # Negative control #2: 400 dialogue lines at 23.3 CPS with total_batches=1, episode_line_cap=115 -> exact 115 + LOW (2048) budget
    fast_400 = [
        {
            "id": j + 1,
            "orig_idx": j + 1,
            "start_ms": 0,
            "end_ms": 1500,
            "speaker": "Elena",
            "en": "We must act quickly before dusk falls.",
            "pl": "Działajmy szybko zanim zapadnie zmrok.",  # 37 chars / 1.5s = 24.7 CPS (> 22)
        }
        for j in range(400)
    ]
    sel_115 = tr._select_hydrogen_phase2_candidates(fast_400, total_batches=1, episode_line_cap=115)
    assert len(sel_115) == 115
    assert tr.verifier.calculate_effective_budget(selected) == 2048
    assert tr.verifier.calculate_effective_budget(sel_115) == 2048

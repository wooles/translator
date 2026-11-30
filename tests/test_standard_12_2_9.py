"""Non-tautological Z1-pure regression tests for Standard 12.2.9 (OBS-41..44, Z3 restoration)."""

import json
import types
from pathlib import Path

import pysubs2
import pytest

from series_memory import SeriesBible
from tools.audit_e1_gate import evaluate_episode_e1
from translator import (
    _build_authoritative_glossary_entries,
    _capitalize_leading_dialogue_char,
    _classify_dialogue_track,
    _is_full_sentence_end,
    _should_capitalize_after_sentence_end,
    enforce_locked_glossary_terms,
)
from typesetting_matcher import TypesettingColorMatcher


def _write_ass(path: Path, lines: list[tuple[int, int, str, str, str]]) -> Path:
    subs = pysubs2.SSAFile()
    for start_ms, end_ms, style, actor, text in lines:
        ev = pysubs2.SSAEvent(start=start_ms, end=end_ms, text=text)
        ev.style = style
        ev.name = actor
        subs.events.append(ev)
    subs.save(str(path), encoding="utf-8")
    return path


def _write_events(path: Path, events: list[dict]) -> Path:
    with path.open("w", encoding="utf-8") as fh:
        for item in events:
            fh.write(json.dumps(item, ensure_ascii=False) + "\n")
    return path


@pytest.mark.unit
def test_obs41_glossary_hierarchy_and_enforce_blocks_regressive_f2_rollback_t13():
    # 1. Authoritative hierarchy: combined_glossary precedes episode_profile and filters conflicting bare profiler title
    ep_prof = types.SimpleNamespace(
        glossary=[
            types.SimpleNamespace(term_en="Aurelia", translation_pl="Małżonka Aurelia"),
            types.SimpleNamespace(term_en="Northern Pass", translation_pl="Przełęcz Północna"),
        ]
    )
    entries = _build_authoritative_glossary_entries(
        combined_glossary={"Lady Aurelia": "pani Aurelia", "Royal Archive": "Archiwum Królewskie"},
        episode_profile=ep_prof,
    )
    terms_in_order = [e["term_en"] for e in entries]
    assert terms_in_order[:2] == ["Lady Aurelia", "Royal Archive"]
    assert "Aurelia" not in terms_in_order
    assert "Northern Pass" in terms_in_order

    # 2. T13 integrity check: even with both entries supplied, F2 satisfying longer authoritative key is NOT rolled back to broken F1
    mixed_entries = [
        {"term_en": "Aurelia", "translation_pl": "Małżonka Aurelia"},
        {"term_en": "Lady Aurelia", "translation_pl": "pani Aurelia"},
    ]
    res_t13 = enforce_locked_glossary_terms(
        en_text="Why is Lady Aurelia here, too?",
        candidate_pl="Dlaczego pani Aurelia też tu jest?",
        glossary_entries=mixed_entries,
        phase1_pl=r"Dlaczego lady\NMałżonka Aurelia też tu jest?",
    )
    assert res_t13 == "Dlaczego pani Aurelia też tu jest?"

    # 3. Negative controls (P2): clean F1 restoration when F2 substitutes an alien term or drifts title
    res_alien = enforce_locked_glossary_terms(
        en_text="Not even rivaling the Seven Grand Sorcerers,",
        candidate_pl="Nie dorównując Potężnym Magom,",
        glossary_entries=[{"term_en": "Seven Grand Sorcerers", "translation_pl": "Siedmiu Wielkich Czarodziejów"}],
        phase1_pl="Nie dorównując Siedmiu Wielkich Czarodziejów,",
    )
    assert res_alien == "Nie dorównując Siedmiu Wielkich Czarodziejów,"

    res_drift = enforce_locked_glossary_terms(
        en_text="Please look after Lady Aurelia tonight.",
        candidate_pl="Zaopiekuj się dzisiejszej nocy panną Aurelią.",
        glossary_entries=[{"term_en": "Lady Aurelia", "translation_pl": "lady Aurelia"}],
        phase1_pl="Zaopiekuj się dzisiejszej nocy lady Aurelią.",
    )
    assert "lady Aurelią" in res_drift
    assert "panną Aurelią" not in res_drift


@pytest.mark.unit
def test_obs42_export_capitalizes_lowercase_title_after_sentence_end_without_breaking_continuations():
    # Case 1: Question mark ends previous main-track sentence -> capitalize lowercase title
    trk = {"bottom": _is_full_sentence_end("Co robiła na naradzie?")}
    spks = {"agent_a": trk["bottom"]}
    assert _should_capitalize_after_sentence_end("lady Selene pochodzi z zachodu,", "Agent_A", "bottom", trk, spks)
    assert _capitalize_leading_dialogue_char("lady Selene pochodzi z zachodu,") == "Lady Selene pochodzi z zachodu,"

    # Case 2: Comma -> stay lowercase
    trk2 = {"bottom": _is_full_sentence_end("...z zachodu,")}
    assert not _should_capitalize_after_sentence_end("a lady Valeria jeszcze nie wróciła.", "Agent_A", "bottom", trk2, {"agent_a": False})

    # Case 3: Ellipsis -> stay lowercase
    trk3 = {"bottom": _is_full_sentence_end("Problem w tym...")}
    assert not _should_capitalize_after_sentence_end("co zrobią dalej.", "Agent_A", "bottom", trk3, {"agent_a": False})

    # Case 4: Polish abbreviation np. -> stay lowercase
    trk4 = {"bottom": _is_full_sentence_end("Zostały np.")}
    assert not _should_capitalize_after_sentence_end("trzy skrzynie.", "Agent_A", "bottom", trk4, {"agent_a": False})

    # Case 5 (P1): Overlapping 'top' exclamation must NOT force capitalization on Speaker_A's split main sentence
    trk5: dict[str, bool] = {}
    spks5: dict[str, bool] = {}
    t1 = _classify_dialogue_track("main", "...jemy zupę,")
    ended1 = _is_full_sentence_end("Ostatnio jemy zupę,")
    trk5[t1] = ended1
    spks5["speaker_a"] = ended1

    t2 = _classify_dialogue_track("top", "Zupę!")
    ended2 = _is_full_sentence_end("Zupę!")
    trk5[t2] = ended2
    spks5["speaker_b"] = ended2

    t3 = _classify_dialogue_track("main", "żebyśmy byli gotowi.")
    assert not _should_capitalize_after_sentence_end("żebyśmy byli gotowi.", "Speaker_A", t3, trk5, spks5)


@pytest.mark.unit
def test_obs42_audit_e1_gate_detects_lowercase_after_sentence_end_with_track_isolation(tmp_path):
    # Set A: Lowercase start right after '?' -> AMBER-SPOT LOWERCASE_AFTER_SENTENCE_END
    da = tmp_path / "set_a"
    da.mkdir()
    ena = _write_ass(
        da / "ep.en.ass",
        [
            (0, 1500, "Default", "Agent_A", "What was she doing there?"),
            (1600, 3400, "Default", "Agent_A", "Lady Selene, from the west,"),
        ],
    )
    pla = _write_ass(
        da / "ep.pl.ass",
        [
            (0, 1500, "Default", "Agent_A", "Co robiła na naradzie?"),
            (1600, 3400, "Default", "Agent_A", "lady Selene pochodzi z zachodu,"),
        ],
    )
    eva = _write_events(
        da / "ep.jsonl",
        [
            {"stage": "cli_init", "payload": {"models": {"f1": "gemini-4-hydrogen"}}},
            {"stage": "scene_discourse", "payload": {"episode_scene_genders_summary": {"anonymous_ratio": 0.05}}},
            {"stage": "line_evolution", "payload": {"line_id": 0, "actor": "Agent_A", "is_sign": False, "is_song": False}},
            {"stage": "line_evolution", "payload": {"line_id": 1, "actor": "Agent_A", "is_sign": False, "is_song": False}},
        ],
    )
    ra = evaluate_episode_e1(eva, pla, ena)
    assert ra["status"] == "AMBER-SPOT"
    assert ra["exit_code"] == 2
    assert any(f["code"] == "LOWERCASE_AFTER_SENTENCE_END" and f["ass_idx"] == 2 for f in ra["amber_flags"])

    # Set B: Split main sentence across 'top' exclamation + ellipsis continuation -> GREEN (0 false flags)
    db = tmp_path / "set_b"
    db.mkdir()
    enb = _write_ass(
        db / "ep.en.ass",
        [
            (0, 2000, "main", "Speaker_A", "Lately we eat soup,"),
            (500, 1500, "top", "Speaker_B", "Soup!"),
            (2000, 4000, "main", "Speaker_A", "so we stay ready."),
            (4100, 5600, "main", "Speaker_A", "That means..."),
            (5700, 7200, "main", "Speaker_A", "nobody knows."),
        ],
    )
    plb = _write_ass(
        db / "ep.pl.ass",
        [
            (0, 2000, "main", "Speaker_A", "Ostatnio jemy zupę,"),
            (500, 1500, "top", "Speaker_B", "Zupę!"),
            (2000, 4000, "main", "Speaker_A", "żebyśmy byli gotowi."),
            (4100, 5600, "main", "Speaker_A", "To oznacza..."),
            (5700, 7200, "main", "Speaker_A", "nikt nie wie."),
        ],
    )
    evb = _write_events(
        db / "ep.jsonl",
        [
            {"stage": "cli_init", "payload": {"models": {"f1": "gemini-4-hydrogen"}}},
            {"stage": "scene_discourse", "payload": {"episode_scene_genders_summary": {"anonymous_ratio": 0.05}}},
            {"stage": "line_evolution", "payload": {"line_id": 0, "actor": "Speaker_A", "is_sign": False, "is_song": False}},
            {"stage": "line_evolution", "payload": {"line_id": 1, "actor": "Speaker_B", "is_sign": False, "is_song": False}},
            {"stage": "line_evolution", "payload": {"line_id": 2, "actor": "Speaker_A", "is_sign": False, "is_song": False}},
            {"stage": "line_evolution", "payload": {"line_id": 3, "actor": "Speaker_A", "is_sign": False, "is_song": False}},
            {"stage": "line_evolution", "payload": {"line_id": 4, "actor": "Speaker_A", "is_sign": False, "is_song": False}},
        ],
    )
    rb = evaluate_episode_e1(evb, plb, enb)
    assert rb["status"] == "GREEN"
    assert rb["exit_code"] == 0
    assert not any(f["code"] == "LOWERCASE_AFTER_SENTENCE_END" for f in rb["amber_flags"])


@pytest.mark.unit
def test_obs43_ram_purge_removes_preexisting_institutional_and_locational_phantoms(tmp_path):
    bible_file = tmp_path / "synthetic_obs43_bible.json"
    bible_data = {
        "series_title": "Synthetic Purge Series",
        "characters": {
            "Domu": {"gender": "FEMALE", "priority": "P0", "has_verified_gender": True, "description": "fantom"},
            "Bursztynu": {"gender": "FEMALE", "priority": "P0", "has_verified_gender": True, "description": "fantom"},
            "Korporacji": {"gender": "FEMALE", "priority": "P0", "has_verified_gender": True, "description": "fantom"},
            "Orion": {"gender": "MALE", "priority": "P0", "has_verified_gender": True, "description": "fantom"},
            "Zamkiem": {"gender": "MALE", "priority": "P1", "description": "fantom"},
            "Selene": {"gender": "FEMALE", "priority": "P0", "has_verified_gender": True, "source": "anilist", "description": "bohaterka"},
            "Dominika": {"gender": "FEMALE", "priority": "P0", "has_verified_gender": True, "description": "siostra"},
        },
        "relationships": {"Mila -> Dominika": "siostra"},
        "glossary": {
            "Matron": "Pani Domu Bursztynu",
            "Amber House": "Dom Bursztynu",
            "Corp": "Korporacja Orion",
            "Castle": "Zamek Burz",
        },
        "declensions": {
            "Domu": {"M": "Domu"},
            "Bursztynu": {"M": "Bursztynu"},
            "Korporacji": {"M": "Korporacji"},
            "Orion": {"M": "Orion"},
            "Zamkiem": {"M": "Zamkiem"},
            "Selene": {"M": "Selene"},
        },
        "entity_categories": {
            "Domu": "ANTHROPONYM",
            "Bursztynu": "ANTHROPONYM",
            "Korporacji": "ANTHROPONYM",
            "Orion": "ANTHROPONYM",
            "Zamkiem": "ANTHROPONYM",
            "Selene": "ANTHROPONYM",
        },
    }
    bible_file.write_text(json.dumps(bible_data, ensure_ascii=False, indent=2), encoding="utf-8")
    bytes_before = bible_file.read_bytes()

    sb = SeriesBible(bible_path=bible_file, storage_dir=tmp_path)
    sb._sanitize_loaded_bible_in_ram()

    for phantom in ("Domu", "Bursztynu", "Korporacji", "Orion", "Zamkiem"):
        assert phantom not in sb.data["characters"]
        assert phantom not in sb.data["declensions"]
        assert phantom not in sb.data["entity_categories"]

    assert "Selene" in sb.data["characters"]
    assert "Dominika" in sb.data["characters"]
    assert bible_file.read_bytes() == bytes_before


@pytest.mark.unit
def test_obs44_typesetting_matcher_normalizes_polish_diacritics_and_verbose_regions():
    cases = [
        ("dolny prawy róg", r"{\an3}"),
        ("dolny lewy róg", r"{\an1}"),
        ("górny prawy róg", r"{\an9}"),
        ("górny lewy róg", r"{\an7}"),
        ("środek", r"{\an5}"),
        ("środek ekranu", r"{\an5}"),
        ("góra", r"{\an8}"),
        ("dół", r"{\an2}"),
        ("prawy dolny róg ekranu", r"{\an3}"),
        ("lewa część ekranu", r"{\an4}"),
        ("prawa część ekranu", r"{\an6}"),
        ("bottom_right", r"{\an3}"),
        ("top_left", r"{\an7}"),
        ("center", r"{\an5}"),
    ]
    for region_label, expected_tag in cases:
        assert TypesettingColorMatcher.calculate_optimal_sign_position(region=region_label) == expected_tag


@pytest.mark.unit
def test_obs41_to_obs44_domain_neutrality_multi_genre_regression(tmp_path):
    genres = [
        ("Fantasy", "Lord Orion", "lord Orion", "Orion", "Klan", "Klanu", "dolny prawy róg", r"{\an3}"),
        ("Historical", "Generał Valkyrie", "generał Valkyrie", "Valkyrie", "Gildia", "Gildii", "górny lewy róg", r"{\an7}"),
        ("Contemporary", "Księżniczka Aria", "księżniczka Aria", "Aria", "Korporacja", "Korporacji", "środek ekranu", r"{\an5}"),
        ("Isekai", "Mistrz Caelum", "mistrz Caelum", "Caelum", "Zakon", "Zakonu", "góra", r"{\an8}"),
        ("Mecha", "Pani Aurelia", "pani Aurelia", "Aurelia", "Akademia", "Akademii", "dół", r"{\an2}"),
    ]
    for g_idx, (genre, title_en, title_pl, bare_en, inst_nom, inst_gen, reg_pl, exp_tag) in enumerate(genres):
        # OBS-41 across genre
        res_keep = enforce_locked_glossary_terms(
            en_text=f"Why is {title_en} here?",
            candidate_pl=f"Dlaczego {title_pl} tu jest?",
            glossary_entries=[
                {"term_en": bare_en, "translation_pl": f"Małżonka {bare_en}"},
                {"term_en": title_en, "translation_pl": title_pl},
            ],
            phase1_pl=f"Dlaczego lady Małżonka {bare_en} tu jest?",
        )
        assert res_keep == f"Dlaczego {title_pl} tu jest?", f"{genre} rollback leaked"

        # OBS-42 across genre (? / . / !)
        for mark in ("?", ".", "!"):
            trk = {"bottom": _is_full_sentence_end(f"Naprawdę{mark}")}
            spks = {"hero": True}
            assert _should_capitalize_after_sentence_end(f"{title_pl} idzie.", "Hero", "bottom", trk, spks)

        # OBS-43 across genre without disk mutation
        bf = tmp_path / f"{g_idx}_bible.json"
        bf.write_text(
            json.dumps(
                {
                    "series_title": f"Seria {genre}",
                    "characters": {
                        inst_gen: {"gender": "FEMALE", "priority": "P0", "has_verified_gender": True},
                        bare_en: {"gender": "FEMALE", "priority": "P0", "has_verified_gender": True, "source": "anilist"},
                    },
                    "glossary": {"Faction": f"Pani {inst_gen} Północy"},
                    "declensions": {inst_gen: {"M": inst_gen}},
                    "entity_categories": {inst_gen: "ANTHROPONYM"},
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        b_bytes = bf.read_bytes()
        sb = SeriesBible(bible_path=bf, storage_dir=tmp_path)
        sb._sanitize_loaded_bible_in_ram()
        assert inst_gen not in sb.data["characters"]
        assert bare_en in sb.data["characters"]
        assert bf.read_bytes() == b_bytes

        # OBS-44 across genre
        assert TypesettingColorMatcher.calculate_optimal_sign_position(region=reg_pl) == exp_tag

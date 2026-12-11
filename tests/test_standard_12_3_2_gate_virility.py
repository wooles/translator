"""Standard 12.3.2 #3: Calibration tests for 2nd-person plural PLURAL_VIRILITY_CONFLICT (Z1-pure, 0.00 PLN)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, List, Tuple

import pysubs2
import pytest

from tools.audit_e1_gate import _is_same_participant, evaluate_episode_e1


def _write_ass(path: Path, lines: List[Tuple[int, int, str, str, str]]) -> Path:
    subs = pysubs2.SSAFile()
    for start_ms, end_ms, style, actor, text in lines:
        subs.events.append(
            pysubs2.SSAEvent(
                start=start_ms,
                end=end_ms,
                style=style,
                name=actor,
                text=text,
            )
        )
    subs.save(str(path))
    return path


def _write_events(path: Path, records: List[Dict[str, Any]]) -> Path:
    with path.open("w", encoding="utf-8") as fh:
        for rec in records:
            fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
    return path


@pytest.mark.unit
def test_3a_male_speaker_only_male_in_scene_2p_nonvirile_no_fp(tmp_path: Path):
    en_p = _write_ass(
        tmp_path / "t3a.en.ass",
        [(1000, 4200, "Default", "HeroMale", "I cannot fight, but you all helped me find the way out.")],
    )
    pl_p = _write_ass(
        tmp_path / "t3a.pl.ass",
        [(1000, 4200, "Default", "HeroMale", r"Nie umiem walczyć,\Nale pomogłyście mi znaleźć wyjście.")],
    )
    dossiers = [
        {"name": "HeroMale", "gender": "MALE"},
        {"name": "HeroineA", "gender": "FEMALE"},
        {"name": "HeroineB", "gender": "FEMALE"},
        {"name": "HeroineC", "gender": "FEMALE"},
    ]
    seqs = [
        {
            "sequence_name": "Escape",
            "time_range": "00:00:00 - 00:00:20",
            "characters_present": ["HeroMale", "HeroineA", "HeroineB", "HeroineC"],
            "female_only_scene": False,
            "topology_type": "POLYLOGUE",
        }
    ]
    ev_p = _write_events(
        tmp_path / "t3a_events.jsonl",
        [
            {"stage": "cli_init", "payload": {"paths": {"subs_file": "t3a.en.ass"}, "models": {"f1": "gemini-4-hydrogen"}}},
            {"stage": "profile_prepass", "payload": {"profile": {"character_dossiers": dossiers, "dramatic_sequences": seqs}}},
            {
                "stage": "line_evolution",
                "payload": {
                    "line_id": 0,
                    "start_ms": 1000,
                    "actor": "HeroMale",
                    "style": "Default",
                    "telemetry_tag": (
                        "[Mówca: HeroMale (MASCULINE) | Adresat: Grupa Mężczyzn (MASCULINE) "
                        "| Grupa_1os_lm: VIRILE | Grupa_2os_lm: VIRILE | Scena: POLYLOGUE (n=4)]"
                    ),
                    "en_text": "I cannot fight, but you all helped me find the way out.",
                    "linter_pl": r"Nie umiem walczyć,\Nale pomogłyście mi znaleźć wyjście.",
                },
            },
        ],
    )
    res = evaluate_episode_e1(ev_p, pl_p, en_p)
    pv = [f for f in res["amber_flags"] if f["code"] == "PLURAL_VIRILITY_CONFLICT"]
    assert pv == []
    assert res["red_flags"] == []
    assert res["status"] == "GREEN" and res["exit_code"] == 0


@pytest.mark.unit
def test_3b_male_speaker_addresses_3plus_females_in_mixed_scene_without_poisoned_tag_no_fp(tmp_path: Path):
    en_p = _write_ass(
        tmp_path / "t3b.en.ass",
        [(1000, 4200, "Default", "HeroMale", "Wait, were you really using magic the whole time?!")],
    )
    pl_p = _write_ass(
        tmp_path / "t3b.pl.ass",
        [(1000, 4200, "Default", "HeroMale", r"To wy naprawdę cały czas\Nużywałyście magii?!")],
    )
    dossiers = [
        {"name": "OtherMale", "gender": "MALE"},
        {"name": "HeroMale", "gender": "MALE"},
        {"name": "HeroineA", "gender": "FEMALE"},
        {"name": "HeroineB", "gender": "FEMALE"},
        {"name": "HeroineC", "gender": "FEMALE"},
        {"name": "VillagerD", "gender": "UNKNOWN"},
    ]
    seqs = [
        {
            "sequence_name": "TownSquare",
            "time_range": "00:00:00 - 00:00:20",
            "characters_present": ["OtherMale", "HeroMale", "HeroineA", "HeroineB", "HeroineC", "VillagerD"],
            "female_only_scene": False,
            "topology_type": "POLYLOGUE",
        }
    ]
    ev_p = _write_events(
        tmp_path / "t3b_events.jsonl",
        [
            {"stage": "cli_init", "payload": {"paths": {"subs_file": "t3b.en.ass"}, "models": {"f1": "gemini-4-hydrogen"}}},
            {"stage": "profile_prepass", "payload": {"profile": {"character_dossiers": dossiers, "dramatic_sequences": seqs}}},
            {
                "stage": "line_evolution",
                "payload": {
                    "line_id": 0,
                    "start_ms": 1000,
                    "actor": "HeroMale",
                    "style": "Default",
                    "telemetry_tag": "[Mówca: HeroMale (MASCULINE) | Grupa_1os_lm: VIRILE | Scena: POLYLOGUE (n=6)]",
                    "en_text": "Wait, were you really using magic the whole time?!",
                    "linter_pl": r"To wy naprawdę cały czas\Nużywałyście magii?!",
                },
            },
        ],
    )
    res = evaluate_episode_e1(ev_p, pl_p, en_p)
    pv = [f for f in res["amber_flags"] if f["code"] == "PLURAL_VIRILITY_CONFLICT"]
    assert pv == []
    assert res["red_flags"] == []
    assert res["status"] == "GREEN" and res["exit_code"] == 0


@pytest.mark.unit
def test_3c_male_speaker_with_only_1_or_2_females_and_other_male_still_triggers(tmp_path: Path):
    en_p = _write_ass(
        tmp_path / "t3c.en.ass",
        [(1000, 3800, "Default", "HeroMale", "Could you all help me out?")],
    )
    pl_p = _write_ass(
        tmp_path / "t3c.pl.ass",
        [(1000, 3800, "Default", "HeroMale", "Czy mogłybyście mi pomóc?")],
    )
    dossiers = [
        {"name": "HeroMale", "gender": "MALE"},
        {"name": "OtherMale", "gender": "MALE"},
        {"name": "HeroineA", "gender": "FEMALE"},
        {"name": "HeroineB", "gender": "FEMALE"},
    ]
    seqs = [
        {
            "sequence_name": "SmallGroup",
            "time_range": "00:00:00 - 00:00:20",
            "characters_present": ["HeroMale", "OtherMale", "HeroineA", "HeroineB"],
            "female_only_scene": False,
            "topology_type": "POLYLOGUE",
        }
    ]
    ev_p = _write_events(
        tmp_path / "t3c_events.jsonl",
        [
            {"stage": "cli_init", "payload": {"paths": {"subs_file": "t3c.en.ass"}, "models": {"f1": "gemini-4-hydrogen"}}},
            {"stage": "profile_prepass", "payload": {"profile": {"character_dossiers": dossiers, "dramatic_sequences": seqs}}},
            {
                "stage": "line_evolution",
                "payload": {
                    "line_id": 0,
                    "start_ms": 1000,
                    "actor": "HeroMale",
                    "style": "Default",
                    "telemetry_tag": "[Mówca: HeroMale (MASCULINE) | Grupa_1os_lm: VIRILE | Scena: POLYLOGUE (n=4)]",
                    "en_text": "Could you all help me out?",
                    "linter_pl": "Czy mogłybyście mi pomóc?",
                },
            },
        ],
    )
    res = evaluate_episode_e1(ev_p, pl_p, en_p)
    pv = [f for f in res["amber_flags"] if f["code"] == "PLURAL_VIRILITY_CONFLICT"]
    assert len(pv) == 1
    assert res["status"] == "AMBER-SPOT" and res["exit_code"] == 2


@pytest.mark.unit
def test_3d_d6_poisoned_grupa_kobiet_still_triggers_even_with_3plus_females(tmp_path: Path):
    dossiers = [
        {"name": "HeroMale", "gender": "MALE"},
        {"name": "OtherMale", "gender": "MALE"},
        {"name": "HeroineA", "gender": "FEMALE"},
        {"name": "HeroineB", "gender": "FEMALE"},
        {"name": "HeroineC", "gender": "FEMALE"},
    ]
    seqs = [
        {
            "sequence_name": "PoisonedGroup",
            "time_range": "00:00:00 - 00:00:20",
            "characters_present": ["HeroMale", "OtherMale", "HeroineA", "HeroineB", "HeroineC"],
            "female_only_scene": False,
            "topology_type": "POLYLOGUE",
        }
    ]

    # Case 1: Male speaker with poisoned "Adresat: Grupa Kobiet (FEMININE)"
    en_1 = _write_ass(tmp_path / "t3d1.en.ass", [(1000, 3800, "Default", "HeroMale", "Could you all check this?")])
    pl_1 = _write_ass(tmp_path / "t3d1.pl.ass", [(1000, 3800, "Default", "HeroMale", "Czy mogłybyście to sprawdzić?")])
    ev_1 = _write_events(
        tmp_path / "t3d1_events.jsonl",
        [
            {"stage": "cli_init", "payload": {"paths": {"subs_file": "t3d1.en.ass"}, "models": {"f1": "gemini-4-hydrogen"}}},
            {"stage": "profile_prepass", "payload": {"profile": {"character_dossiers": dossiers, "dramatic_sequences": seqs}}},
            {
                "stage": "line_evolution",
                "payload": {
                    "line_id": 0,
                    "start_ms": 1000,
                    "actor": "HeroMale",
                    "style": "Default",
                    "telemetry_tag": "[Mówca: HeroMale (MASCULINE) | Adresat: Grupa Kobiet (FEMININE)]",
                    "en_text": "Could you all check this?",
                    "linter_pl": "Czy mogłybyście to sprawdzić?",
                },
            },
        ],
    )
    res_1 = evaluate_episode_e1(ev_1, pl_1, en_1)
    assert len([f for f in res_1["amber_flags"] if f["code"] == "PLURAL_VIRILITY_CONFLICT"]) == 1
    assert res_1["status"] == "AMBER-SPOT" and res_1["exit_code"] == 2

    # Case 2: Male speaker with poisoned "Grupa_2os_lm: NON_VIRILE"
    ev_2 = _write_events(
        tmp_path / "t3d2_events.jsonl",
        [
            {"stage": "cli_init", "payload": {"paths": {"subs_file": "t3d1.en.ass"}, "models": {"f1": "gemini-4-hydrogen"}}},
            {"stage": "profile_prepass", "payload": {"profile": {"character_dossiers": dossiers, "dramatic_sequences": seqs}}},
            {
                "stage": "line_evolution",
                "payload": {
                    "line_id": 0,
                    "start_ms": 1000,
                    "actor": "HeroMale",
                    "style": "Default",
                    "telemetry_tag": "[Mówca: HeroMale (MASCULINE) | Grupa_2os_lm: NON_VIRILE]",
                    "en_text": "Could you all check this?",
                    "linter_pl": "Czy mogłybyście to sprawdzić?",
                },
            },
        ],
    )
    res_2 = evaluate_episode_e1(ev_2, pl_1, en_1)
    assert len([f for f in res_2["amber_flags"] if f["code"] == "PLURAL_VIRILITY_CONFLICT"]) == 1
    assert res_2["status"] == "AMBER-SPOT" and res_2["exit_code"] == 2

    # Case 3: Female speaker in mixed scene with poisoned tag (classic D6)
    en_3 = _write_ass(tmp_path / "t3d3.en.ass", [(1000, 3800, "Default", "HeroineA", "Could you all check this?")])
    pl_3 = _write_ass(tmp_path / "t3d3.pl.ass", [(1000, 3800, "Default", "HeroineA", "Czy mogłybyście to sprawdzić?")])
    ev_3 = _write_events(
        tmp_path / "t3d3_events.jsonl",
        [
            {"stage": "cli_init", "payload": {"paths": {"subs_file": "t3d3.en.ass"}, "models": {"f1": "gemini-4-hydrogen"}}},
            {"stage": "profile_prepass", "payload": {"profile": {"character_dossiers": dossiers, "dramatic_sequences": seqs}}},
            {
                "stage": "line_evolution",
                "payload": {
                    "line_id": 0,
                    "start_ms": 1000,
                    "actor": "HeroineA",
                    "style": "Default",
                    "telemetry_tag": "[Mówca: HeroineA (FEMININE) | Adresat: Grupa Kobiet (FEMININE)]",
                    "en_text": "Could you all check this?",
                    "linter_pl": "Czy mogłybyście to sprawdzić?",
                },
            },
        ],
    )
    res_3 = evaluate_episode_e1(ev_3, pl_3, en_3)
    assert len([f for f in res_3["amber_flags"] if f["code"] == "PLURAL_VIRILITY_CONFLICT"]) == 1
    assert res_3["status"] == "AMBER-SPOT" and res_3["exit_code"] == 2


@pytest.mark.unit
def test_3e_speaker_alias_matching_excludes_male_speaker_from_count(tmp_path: Path):
    bible_records = {
        "heromale surnamex": {
            "gender": "MALE",
            "has_verified_gender": True,
            "aliases": ["HeroMale", "HeroMale SurnameX", "no", "right"],
        },
        "othermale": {
            "gender": "MALE",
            "has_verified_gender": True,
            "aliases": ["OtherMale", "no"],
        },
        "heroinea": {"gender": "FEMALE", "has_verified_gender": True, "aliases": ["HeroineA"]},
        "heroineb": {"gender": "FEMALE", "has_verified_gender": True, "aliases": ["HeroineB"]},
    }
    assert _is_same_participant("HeroMale", "HeroMale SurnameX", bible_records) is True
    assert _is_same_participant("HeroMale/I", "HeroMale SurnameX", bible_records) is True
    assert _is_same_participant("HeroMale SurnameX", "HeroMale", bible_records) is True
    assert _is_same_participant("HeroMale", "OtherMale", bible_records) is False
    assert _is_same_participant("no", "HeroMale SurnameX", bible_records) is False
    assert _is_same_participant("right", "HeroMale SurnameX", bible_records) is False

    en_p = _write_ass(
        tmp_path / "t3e.en.ass",
        [(1000, 3800, "Default", "HeroMale", "You two did well today.")],
    )
    pl_p = _write_ass(
        tmp_path / "t3e.pl.ass",
        [(1000, 3800, "Default", "HeroMale", "Dobrze się spisałyście dzisiaj.")],
    )
    seqs = [
        {
            "sequence_name": "Debrief",
            "time_range": "00:00:00 - 00:00:20",
            "characters_present": ["HeroMale SurnameX", "HeroineA", "HeroineB"],
            "female_only_scene": False,
            "topology_type": "POLYLOGUE",
        }
    ]
    ev_p = _write_events(
        tmp_path / "t3e_events.jsonl",
        [
            {"stage": "cli_init", "payload": {"paths": {"subs_file": "t3e.en.ass"}, "models": {"f1": "gemini-4-hydrogen"}}},
            {
                "stage": "series_bible",
                "payload": {
                    "character_registry": {
                        "HeroMale SurnameX": {
                            "gender": "MALE",
                            "has_verified_gender": True,
                            "aliases": ["HeroMale", "HeroMale SurnameX"],
                        },
                        "HeroineA": {"gender": "FEMALE", "has_verified_gender": True, "aliases": ["HeroineA"]},
                        "HeroineB": {"gender": "FEMALE", "has_verified_gender": True, "aliases": ["HeroineB"]},
                    }
                },
            },
            {"stage": "profile_prepass", "payload": {"profile": {"character_dossiers": [], "dramatic_sequences": seqs}}},
            {
                "stage": "line_evolution",
                "payload": {
                    "line_id": 0,
                    "start_ms": 1000,
                    "actor": "HeroMale",
                    "style": "Default",
                    "telemetry_tag": "[Mówca: HeroMale (MASCULINE) | Scena: POLYLOGUE (n=3)]",
                    "en_text": "You two did well today.",
                    "linter_pl": "Dobrze się spisałyście dzisiaj.",
                },
            },
        ],
    )
    res = evaluate_episode_e1(ev_p, pl_p, en_p)
    pv = [f for f in res["amber_flags"] if f["code"] == "PLURAL_VIRILITY_CONFLICT"]
    assert pv == []
    assert res["red_flags"] == []
    assert res["status"] == "GREEN" and res["exit_code"] == 0

"""Non-tautological Z1-pure tests for Standard 12.3.1a (tools/audit_e1_gate.py)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, List, Tuple

import pysubs2
import pytest

from tools.audit_e1_gate import evaluate_episode_e1, main as audit_e1_main


def _write_ass(
    path: Path,
    rows: List[Tuple[int, int, str, str, str]],
) -> Path:
    subs = pysubs2.SSAFile()
    for style_name in ("Default", "Italics", "Signs", "Credits", "Flashback", "FlashbackItalics"):
        if style_name not in subs.styles:
            subs.styles[style_name] = subs.styles["Default"].copy()
            if style_name in ("Italics", "FlashbackItalics"):
                subs.styles[style_name].italic = True
    for start_ms, end_ms, style, name, text in rows:
        subs.events.append(
            pysubs2.SSAEvent(
                start=start_ms,
                end=end_ms,
                style=style,
                name=name,
                text=text,
            )
        )
    subs.save(str(path), encoding="utf-8")
    return path


def _write_events(path: Path, records: List[Dict[str, Any]]) -> Path:
    lines = [json.dumps(r, ensure_ascii=False) for r in records]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


@pytest.mark.unit
def test_12_3_1a_gender_2p_mismatch_catches_dyad_and_addressee_conflict_no_fp(tmp_path: Path):
    en_ass = _write_ass(
        tmp_path / "r1.en.ass",
        [
            (1000, 3500, "Default", "Marcus", "You finally passed the test."),
            (4000, 6500, "Default", "Marcus", "Yeah, you guys are strong."),
            (7000, 9500, "Default", "Elena", "Did you want to talk?"),
        ],
    )
    pl_bad = _write_ass(
        tmp_path / "r1_bad.pl.ass",
        [
            (1000, 3500, "Default", "Marcus", "Wreszcie zaliczyłeś zadanie."),
            (4000, 6500, "Default", "Marcus", "Fakt, jesteście silni."),
            (7000, 9500, "Default", "Elena", "Chciałaś porozmawiać?"),
        ],
    )
    dseqs = [
        {
            "sequence_name": "Seq 1: Training Dyad",
            "time_range": "00:00:00 - 00:00:20",
            "characters_present": ["Marcus", "Elena"],
            "female_only_scene": False,
            "topology_type": "DYAD",
        }
    ]
    ev_bad = _write_events(
        tmp_path / "r1_bad_events.jsonl",
        [
            {"stage": "cli_init", "payload": {"paths": {"subs_file": "r1.en.ass"}, "models": {"f1": "gemini-4-hydrogen"}}},
            {"stage": "profile_prepass", "payload": {"profile": {"character_dossiers": [{"name": "Marcus", "gender": "MALE"}, {"name": "Elena", "gender": "FEMALE"}], "dramatic_sequences": dseqs}}},
            {"stage": "line_evolution", "payload": {"line_id": 0, "start_ms": 1000, "actor": "Marcus", "telemetry_tag": "[Mówca: Marcus (MASCULINE) | Adresat: Elena (FEMININE)]", "en_text": "You finally passed the test.", "linter_pl": "Wreszcie zaliczyłeś zadanie."}},
            {"stage": "line_evolution", "payload": {"line_id": 1, "start_ms": 4000, "actor": "Marcus", "telemetry_tag": "[Mówca: Marcus (MASCULINE) | Scena: POLYLOGUE]", "en_text": "Yeah, you guys are strong.", "linter_pl": "Fakt, jesteście silni."}},
            {"stage": "line_evolution", "payload": {"line_id": 2, "start_ms": 7000, "actor": "Elena", "telemetry_tag": "[Mówca: Elena (FEMININE) | Adresat: Marcus (MASCULINE)]", "en_text": "Did you want to talk?", "linter_pl": "Chciałaś porozmawiać?"}},
        ],
    )

    res_bad = evaluate_episode_e1(ev_bad, pl_bad, en_ass)
    g2_flags = [f for f in res_bad["amber_flags"] if f["code"] == "GENDER_2P_MISMATCH"]
    assert res_bad["status"] == "AMBER-SPOT" and res_bad["exit_code"] == 2
    assert [f["ass_idx"] for f in g2_flags] == [1, 2, 3]
    assert "DYAD vs 2. os. lm." in g2_flags[1]["detail"]

    # Negative controls: correct gender inflection, speaker (FEMININE) must not mask Adresat (MASCULINE),
    # collective addressee, internal monologue/Italics, quotes, and dual-gender disguise alias in series_bible.
    en_ok = _write_ass(
        tmp_path / "r1_ok.en.ass",
        [
            (1000, 3500, "Default", "Marcus", "Did you make up with the team?"),
            (4000, 6500, "Default", "Elena", "Did you want to talk?"),
            (7000, 9500, "Default", "Elena", "Did you all understand?"),
            (10000, 12500, "Italics", "Marcus", "Wait, did you really do it?"),
            (13000, 15500, "Default", "Marcus", "She yelled 'you failed!' loudly."),
            (16000, 18500, "Default", "Marcus", "Did you betray the guild?"),
        ],
    )
    pl_ok = _write_ass(
        tmp_path / "r1_ok.pl.ass",
        [
            (1000, 3500, "Default", "Marcus", "Pogodziłaś się z drużyną?"),
            (4000, 6500, "Default", "Elena", "Chciałeś porozmawiać?"),
            (7000, 9500, "Default", "Elena", "Zrozumieliście wszystko?"),
            (10000, 12500, "Italics", "Marcus", "Zaraz, naprawdę to zrobiłeś?"),
            (13000, 15500, "Default", "Marcus", "Krzyknęła głośno: „Zaliczyłeś to!”."),
            (16000, 18500, "Default", "Marcus", "Zdradziłeś naszą gildię?"),
        ],
    )
    ev_ok = _write_events(
        tmp_path / "r1_ok_events.jsonl",
        [
            {"stage": "cli_init", "payload": {"paths": {"subs_file": "r1_ok.en.ass"}, "models": {"f1": "gemini-4-hydrogen"}}},
            {
                "stage": "series_bible",
                "payload": {
                    "character_registry": {
                        "Marcus": {"gender": "MALE", "priority": "P0", "has_verified_gender": True, "aliases": ["Marcus"]},
                        "Elena": {"gender": "FEMALE", "priority": "P0", "has_verified_gender": True, "aliases": ["Elena"]},
                        "LucasReal": {"gender": "MALE", "priority": "P0", "has_verified_gender": True, "aliases": ["Lucas"]},
                        "Lucas / Valeria": {"gender": "FEMALE", "priority": "P0", "has_verified_gender": True, "aliases": ["Lucas", "Lucas / Valeria"]},
                    }
                },
            },
            {
                "stage": "profile_prepass",
                "payload": {
                    "profile": {
                        "character_dossiers": [{"name": "Marcus", "gender": "MALE"}, {"name": "Elena", "gender": "FEMALE"}],
                        "dramatic_sequences": [
                            {"sequence_name": "Seq Ok", "time_range": "00:00:00 - 00:00:30", "characters_present": ["Marcus", "Elena", "Lucas"], "female_only_scene": False, "topology_type": "POLYLOGUE"}
                        ],
                    }
                },
            },
            {"stage": "line_evolution", "payload": {"line_id": 0, "start_ms": 1000, "actor": "Marcus", "telemetry_tag": "[Mówca: Marcus (MASCULINE) | Adresat: Elena (FEMININE)]", "en_text": "Did you make up with the team?", "linter_pl": "Pogodziłaś się z drużyną?"}},
            {"stage": "line_evolution", "payload": {"line_id": 1, "start_ms": 4000, "actor": "Elena", "telemetry_tag": "[Mówca: Elena (FEMININE) | Adresat: Marcus (MASCULINE)]", "en_text": "Did you want to talk?", "linter_pl": "Chciałeś porozmawiać?"}},
            {"stage": "line_evolution", "payload": {"line_id": 2, "start_ms": 7000, "actor": "Elena", "telemetry_tag": "[Mówca: Elena (FEMININE) | Adresat: Grupa Kobiet (FEMININE)]", "en_text": "Did you all understand?", "linter_pl": "Zrozumieliście wszystko?"}},
            {"stage": "line_evolution", "payload": {"line_id": 3, "start_ms": 10000, "actor": "Marcus", "is_internal_monologue": True, "telemetry_tag": "[Mówca: Marcus (MASCULINE) | Adresat: Elena (FEMININE)]", "en_text": "Wait, did you really do it?", "linter_pl": "Zaraz, naprawdę to zrobiłeś?"}},
            {"stage": "line_evolution", "payload": {"line_id": 4, "start_ms": 13000, "actor": "Marcus", "telemetry_tag": "[Mówca: Marcus (MASCULINE) | Adresat: Elena (FEMININE)]", "en_text": "She yelled 'you failed!' loudly.", "linter_pl": "Krzyknęła głośno: „Zaliczyłeś to!”."}},
            {"stage": "line_evolution", "payload": {"line_id": 5, "start_ms": 16000, "actor": "Marcus", "telemetry_tag": "[Mówca: Marcus (MASCULINE) | Adresat: Lucas (FEMININE)]", "en_text": "Did you betray the guild?", "linter_pl": "Zdradziłeś naszą gildię?"}},
        ],
    )
    res_ok = evaluate_episode_e1(ev_ok, pl_ok, en_ok)
    assert not any(f["code"] == "GENDER_2P_MISMATCH" for f in res_ok["amber_flags"])
    assert res_ok["status"] == "GREEN"


@pytest.mark.unit
def test_12_3_1a_plural_virility_conflict_catches_d6_d9_and_protects_anonymous_female_subgroups(tmp_path: Path):
    en_ass = _write_ass(
        tmp_path / "r2.en.ass",
        [
            (1000, 3500, "Default", "Mila", "We would track you down."),
            (4000, 6500, "Default", "Aurelia", "Could you help us out?"),
            (7000, 9500, "Default", "Attendant", "We awaited your arrival."),
            (12000, 14500, "Default", "Mila", "We went straight there."),
            (15000, 17500, "Default", "Mila", "We were completely ready."),
        ],
    )
    pl_ass = _write_ass(
        tmp_path / "r2.pl.ass",
        [
            (1000, 3500, "Default", "Mila", "Namierzyłybyśmy cię."),
            (4000, 6500, "Default", "Aurelia", "Czy mogłybyście pomóc?"),
            (7000, 9500, "Default", "Attendant", "Czekałyśmy na pani przybycie."),
            (12000, 14500, "Default", "Mila", "Poszliśmy tam od razu."),
            (15000, 17500, "Default", "Mila", "Byłyśmy w pełni gotowe."),
        ],
    )
    ev_p = _write_events(
        tmp_path / "r2_events.jsonl",
        [
            {"stage": "cli_init", "payload": {"paths": {"subs_file": "r2.en.ass"}, "models": {"f1": "gemini-4-hydrogen"}}},
            {
                "stage": "series_bible",
                "payload": {
                    "character_registry": {
                        "Marcus": {"gender": "MALE", "priority": "P0", "has_verified_gender": True, "aliases": ["Marcus"]},
                        "Mila": {"gender": "FEMALE", "priority": "P0", "has_verified_gender": True, "aliases": ["Mila"]},
                        "Aurelia": {"gender": "FEMALE", "priority": "P0", "has_verified_gender": True, "aliases": ["Aurelia"]},
                        "Attendant": {"gender": "UNKNOWN", "priority": "P2", "has_verified_gender": False, "aliases": ["Attendant"]},
                    }
                },
            },
            {
                "stage": "profile_prepass",
                "payload": {
                    "profile": {
                        "character_dossiers": [{"name": "Marcus", "gender": "MALE"}, {"name": "Mila", "gender": "FEMALE"}, {"name": "Aurelia", "gender": "FEMALE"}],
                        "dramatic_sequences": [
                            {"sequence_name": "Mixed Seq", "time_range": "00:00:00 - 00:00:10", "characters_present": ["Marcus", "Mila", "Aurelia", "Attendant"], "female_only_scene": False, "topology_type": "POLYLOGUE"},
                            {"sequence_name": "Female Seq", "time_range": "00:00:11 - 00:00:20", "characters_present": ["Mila", "Aurelia"], "female_only_scene": True, "topology_type": "DYAD"},
                        ],
                    }
                },
            },
            {"stage": "line_evolution", "payload": {"line_id": 0, "start_ms": 1000, "actor": "Mila", "telemetry_tag": "[Mówca: Mila (FEMININE) | Grupa_1os_lm: NON_VIRILE]", "en_text": "We would track you down.", "linter_pl": "Namierzyłybyśmy cię."}},
            {"stage": "line_evolution", "payload": {"line_id": 1, "start_ms": 4000, "actor": "Aurelia", "telemetry_tag": "[Mówca: Aurelia (FEMININE) | Adresat: Grupa Kobiet (FEMININE)]", "en_text": "Could you help us out?", "linter_pl": "Czy mogłybyście pomóc?"}},
            # Anonymous female subgroup without Mówca: (matches generic unverified role) -> must NOT trigger
            {"stage": "line_evolution", "payload": {"line_id": 2, "start_ms": 7000, "actor": "Attendant", "telemetry_tag": "[Adresat: Aurelia (FEMININE) | Scena: POLYLOGUE]", "en_text": "We awaited your arrival.", "linter_pl": "Czekałyśmy na pani przybycie."}},
            # Female-only scene with masculine virile verb -> Conflict B
            {"stage": "line_evolution", "payload": {"line_id": 3, "start_ms": 12000, "actor": "Mila", "telemetry_tag": "[Mówca: Mila (FEMININE) | Grupa_1os_lm: NON_VIRILE]", "en_text": "We went straight there.", "linter_pl": "Poszliśmy tam od razu."}},
            # Female-only scene with feminine non-virile verb -> clean
            {"stage": "line_evolution", "payload": {"line_id": 4, "start_ms": 15000, "actor": "Mila", "telemetry_tag": "[Mówca: Mila (FEMININE) | Grupa_1os_lm: NON_VIRILE]", "en_text": "We were completely ready.", "linter_pl": "Byłyśmy w pełni gotowe."}},
        ],
    )

    res = evaluate_episode_e1(ev_p, pl_ass, en_ass)
    pv_flags = [f for f in res["amber_flags"] if f["code"] == "PLURAL_VIRILITY_CONFLICT"]
    assert [f["ass_idx"] for f in pv_flags] == [1, 2, 4]
    assert res["red_flags"] == []


@pytest.mark.unit
def test_12_3_1a_honorific_leak_respects_keep_honorifics_flag(tmp_path: Path):
    en_ass = _write_ass(
        tmp_path / "r3.en.ass",
        [
            (1000, 3000, "Default", "Elena", "Marcus-kun, come here!"),
            (3500, 5500, "Signs", "Text", "Notice: Team-kun Banner"),
            (6000, 8000, "Credits", "Credits", "Editor: Valeria-san"),
        ],
    )
    pl_ass = _write_ass(
        tmp_path / "r3.pl.ass",
        [
            (1000, 3000, "Default", "Elena", "Marcus-kun, chodź tutaj!"),
            (3500, 5500, "Signs", "Text", r"{\an8}Napis: Team-kun"),
            (6000, 8000, "Credits", "Credits", "Tłumaczenie: Valeria-san"),
        ],
    )
    base_le = [
        {"stage": "line_evolution", "payload": {"line_id": 0, "start_ms": 1000, "actor": "Elena", "en_text": "Marcus-kun, come here!", "linter_pl": "Marcus-kun, chodź tutaj!"}},
        {"stage": "line_evolution", "payload": {"line_id": 1, "start_ms": 3500, "is_sign": True, "actor": "", "en_text": "Notice: Team-kun Banner", "linter_pl": r"{\an8}Napis: Team-kun"}},
        {"stage": "line_evolution", "payload": {"line_id": 2, "start_ms": 6000, "actor": "STAFF_METADATA", "speaker_gender_source": "staff_metadata", "en_text": "Editor: Valeria-san", "linter_pl": "Tłumaczenie: Valeria-san"}},
    ]

    ev_strip = _write_events(
        tmp_path / "r3_no_hon.jsonl",
        [{"stage": "cli_init", "payload": {"paths": {"subs_file": "r3.en.ass"}, "cli_args": {"keep_honorifics": False}, "models": {"f1": "gemini-4-hydrogen"}}}] + base_le,
    )
    res_strip = evaluate_episode_e1(ev_strip, pl_ass, en_ass)
    hon_flags = [f for f in res_strip["amber_flags"] if f["code"] == "HONORIFIC_LEAK"]
    assert res_strip["status"] == "AMBER-SPOT" and res_strip["exit_code"] == 2
    assert [f["ass_idx"] for f in hon_flags] == [1]

    ev_keep = _write_events(
        tmp_path / "r3_keep_hon.jsonl",
        [{"stage": "cli_init", "payload": {"paths": {"subs_file": "r3.en.ass"}, "cli_args": {"keep_honorifics": True}, "models": {"f1": "gemini-4-hydrogen"}}}] + base_le,
    )
    res_keep = evaluate_episode_e1(ev_keep, pl_ass, en_ass)
    assert not any(f["code"] == "HONORIFIC_LEAK" for f in res_keep["amber_flags"])
    assert res_keep["status"] == "GREEN"


@pytest.mark.unit
def test_12_3_1a_control_char_empty_and_en_leak_red_with_strict_diacritic_guard(tmp_path: Path):
    en_ass = _write_ass(
        tmp_path / "r4.en.ass",
        [
            (1000, 3000, "Default", "Marcus", "Wait a second."),
            (3500, 5500, "Default", "Marcus", "We are ready to depart."),
            (6000, 8500, "Default", "Elena", "This sentence was never translated."),
            (9000, 11500, "Default", "Elena", "Marcus, Elena, Aurelia!"),
            (12000, 14500, "Default", "Marcus", "Let us finish it quickly."),
            (15000, 17500, "Signs", "Text", "Grand Royal Academy Hall"),
            (18000, 20500, "Credits", "Credits", "Director of Photography"),
        ],
    )
    pl_ass = _write_ass(
        tmp_path / "r4.pl.ass",
        [
            (1000, 3000, "Default", "Marcus", "Zaczekaj\tchwilę."),
            (3500, 5500, "Default", "Marcus", "{\\i1}{\\i0}"),
            (6000, 8500, "Default", "Elena", "This sentence was never translated."),
            (9000, 11500, "Default", "Elena", "Marcus, Elena, Aurelia!"),
            (12000, 14500, "Default", "Marcus", "Załatwmy to szybko."),
            (15000, 17500, "Signs", "Text", r"{\an8}Grand Royal Academy Hall"),
            (18000, 20500, "Credits", "Credits", "Director of Photography"),
        ],
    )
    ev_p = _write_events(
        tmp_path / "r4_events.jsonl",
        [
            {"stage": "cli_init", "payload": {"paths": {"subs_file": "r4.en.ass"}, "models": {"f1": "gemini-4-hydrogen"}}},
            {"stage": "line_evolution", "payload": {"line_id": 0, "start_ms": 1000, "actor": "Marcus", "en_text": "Wait a second.", "linter_pl": "Zaczekaj\tchwilę."}},
            {"stage": "line_evolution", "payload": {"line_id": 1, "start_ms": 3500, "actor": "Marcus", "en_text": "We are ready to depart.", "linter_pl": "{\\i1}{\\i0}"}},
            {"stage": "line_evolution", "payload": {"line_id": 2, "start_ms": 6000, "actor": "Elena", "en_text": "This sentence was never translated.", "linter_pl": "This sentence was never translated."}},
            {"stage": "line_evolution", "payload": {"line_id": 3, "start_ms": 9000, "actor": "Elena", "en_text": "Marcus, Elena, Aurelia!", "linter_pl": "Marcus, Elena, Aurelia!"}},
            {"stage": "line_evolution", "payload": {"line_id": 4, "start_ms": 12000, "actor": "Marcus", "en_text": "Let us finish it quickly.", "linter_pl": "Załatwmy to szybko."}},
            {"stage": "line_evolution", "payload": {"line_id": 5, "start_ms": 15000, "is_sign": True, "actor": "", "en_text": "Grand Royal Academy Hall", "linter_pl": r"{\an8}Grand Royal Academy Hall"}},
            {"stage": "line_evolution", "payload": {"line_id": 6, "start_ms": 18000, "actor": "STAFF_METADATA", "speaker_gender_source": "staff_metadata", "en_text": "Director of Photography", "linter_pl": "Director of Photography"}},
        ],
    )

    res = evaluate_episode_e1(ev_p, pl_ass, en_ass)
    assert res["status"] == "RED" and res["exit_code"] == 1
    codes_by_idx = [(f["ass_idx"], f["code"]) for f in res["red_flags"]]
    assert codes_by_idx == [
        (1, "CONTROL_CHAR_LEAK"),
        (2, "EMPTY_DIALOGUE_LINE"),
        (3, "EN_LEAK"),
    ]


@pytest.mark.unit
def test_12_3_1a_health_summary_info_only_never_alters_verdict(tmp_path: Path, capsys: pytest.CaptureFixture[str]):
    en_ass = _write_ass(
        tmp_path / "r5.en.ass",
        [
            (1000, 4000, "Default", "Elena", "Everything looks good today."),
            (11000, 14000, "Default", "Elena", "We handled the issue together."),
        ],
    )
    pl_ass = _write_ass(
        tmp_path / "r5.pl.ass",
        [
            (1000, 4000, "Default", "Elena", "Wszystko wygląda dobrze."),
            (11000, 14000, "Default", "Elena", "Poradziliśmy sobie z tym razem."),
        ],
    )
    records: List[Dict[str, Any]] = [
        {"stage": "cli_init", "payload": {"paths": {"subs_file": "r5.en.ass"}, "cli_args": {"keep_honorifics": False}, "models": {"f1": "gemini-4-hydrogen"}}},
        {
            "stage": "profile_prepass",
            "payload": {
                "profile": {
                    "character_dossiers": [{"name": "Marcus", "gender": "MALE"}, {"name": "Elena", "gender": "FEMALE"}],
                    "dramatic_sequences": [
                        {"sequence_name": "Dyad Seq", "time_range": "00:00:00 - 00:00:09", "characters_present": ["Marcus", "Elena"], "female_only_scene": False, "topology_type": "DYAD"},
                        {"sequence_name": "Mixed Seq", "time_range": "00:00:10 - 00:00:20", "characters_present": ["Marcus", "Elena"], "female_only_scene": False, "topology_type": "POLYLOGUE"},
                    ],
                }
            },
        },
        {"stage": "line_evolution", "payload": {"line_id": 0, "start_ms": 1000, "actor": "Elena", "telemetry_tag": "[Mówca: Elena (FEMININE) | Adresat: Marcus (MASCULINE) | Scena: DYAD]", "en_text": "Everything looks good today.", "linter_pl": "Wszystko wygląda dobrze."}},
        {"stage": "line_evolution", "payload": {"line_id": 1, "start_ms": 11000, "actor": "Elena", "telemetry_tag": "[Mówca: Elena (FEMININE) | Grupa_1os_lm: VIRILE | Scena: POLYLOGUE]", "en_text": "We handled the issue together.", "linter_pl": "Poradziliśmy sobie z tym razem."}},
        {"stage": "quality_gate_pricing", "payload": {"pricing_summary": {"net_pln": 2.31, "savings_ratio": 0.4702}}},
    ]
    for i in range(7):
        records.append({"stage": "phase1_batch", "payload": {"batch_id": i, "token_usage": {"model": "gemini-4-hydrogen", "response_service_tier_header": "flex"}}})
    for i in range(7):
        tier = "flex" if i < 5 else "standard"
        records.append({"stage": "phase2_verifier", "payload": {"batch_id": i, "token_usage": {"model": "gemini-4-hydrogen", "service_tier": tier}}})
    for i in range(8):
        records.append({"stage": "retry", "payload": {"batch_id": i % 7, "phase": "F1"}})

    ev_p = _write_events(tmp_path / "r5_events.jsonl", records)
    res = evaluate_episode_e1(ev_p, pl_ass, en_ass)
    assert res["status"] == "GREEN"
    assert res["exit_code"] == 0
    assert res["red_flags"] == [] and res["amber_flags"] == []

    hs = res["health_summary"]
    assert res["metrics"]["health_summary"] == hs
    assert hs["level"] == "INFO"
    assert hs["cost_net_pln"] == pytest.approx(2.31)
    assert hs["f1_flex_batches"] == 7 and hs["f1_total_batches"] == 7 and hs["f1_flex_pct"] == pytest.approx(100.0)
    assert hs["f2_flex_batches"] == 5 and hs["f2_total_batches"] == 7 and hs["f2_flex_pct"] == pytest.approx(71.4)
    assert hs["retries"] == 8
    assert hs["k15_guarded"] == 2
    assert hs["line"] == "[INFO] HEALTH_SUMMARY: cost=2.31 PLN (-47.0%) | Flex F1=7/7 (100.0%) F2=5/7 (71.4%) | retries=8 | K15_guarded=2"

    rc = audit_e1_main(["--events", str(ev_p), "--pl", str(pl_ass), "--en", str(en_ass)])
    out_lines = capsys.readouterr().out.strip().splitlines()
    assert rc == 0
    assert out_lines[0].startswith("E1 GATE: GREEN (exit_code=0)")
    assert out_lines[1] == hs["line"]


@pytest.mark.unit
def test_12_3_1a_plural_virility_skips_flashback_and_multi_female_subgroup(tmp_path: Path):
    # Case 1: Flashback / FlashbackItalics with -łyśmy in mixed scene (< 3 FEMALE) -> 0 flags
    en_fb = _write_ass(
        tmp_path / "r6_fb.en.ass",
        [
            (1000, 3500, "Flashback", "Mila", "We practiced every day until evening."),
            (4000, 6500, "FlashbackItalics", "Elena", "We promised to win together."),
        ],
    )
    pl_fb = _write_ass(
        tmp_path / "r6_fb.pl.ass",
        [
            (1000, 3500, "Flashback", "Mila", "Trenowałyśmy codziennie do wieczora."),
            (4000, 6500, "FlashbackItalics", "Elena", "Obiecałyśmy sobie wygrać."),
        ],
    )
    seq_2fem = [{"sequence_name": "Mixed 2F", "time_range": "00:00:00 - 00:00:15", "characters_present": ["Marcus", "Mila", "Elena"], "female_only_scene": False, "topology_type": "POLYLOGUE"}]
    dossiers_2fem = [{"name": "Marcus", "gender": "MALE"}, {"name": "Mila", "gender": "FEMALE"}, {"name": "Elena", "gender": "FEMALE"}]
    ev_fb = _write_events(
        tmp_path / "r6_fb_events.jsonl",
        [
            {"stage": "cli_init", "payload": {"paths": {"subs_file": "r6_fb.en.ass"}, "models": {"f1": "gemini-4-hydrogen"}}},
            {"stage": "profile_prepass", "payload": {"profile": {"character_dossiers": dossiers_2fem, "dramatic_sequences": seq_2fem}}},
            {"stage": "line_evolution", "payload": {"line_id": 0, "start_ms": 1000, "actor": "Mila", "style": "Flashback", "telemetry_tag": "[Mówca: Mila (FEMININE) | Grupa_1os_lm: NON_VIRILE]", "en_text": "We practiced every day until evening.", "linter_pl": "Trenowałyśmy codziennie do wieczora."}},
            {"stage": "line_evolution", "payload": {"line_id": 1, "start_ms": 4000, "actor": "Elena", "style": "FlashbackItalics", "telemetry_tag": "[Mówca: Elena (FEMININE) | Grupa_1os_lm: NON_VIRILE]", "en_text": "We promised to win together.", "linter_pl": "Obiecałyśmy sobie wygrać."}},
        ],
    )
    res_fb = evaluate_episode_e1(ev_fb, pl_fb, en_fb)
    assert res_fb["amber_flags"] == [] and res_fb["red_flags"] == []
    assert res_fb["status"] == "GREEN" and res_fb["exit_code"] == 0

    # Case 2: Default with -łyśmy in mixed scene with >= 3 verified FEMALE -> 0 flags
    en_3fem = _write_ass(
        tmp_path / "r6_3f.en.ass",
        [(1000, 3500, "Default", "Mila", "We practiced every day until evening.")],
    )
    pl_3fem = _write_ass(
        tmp_path / "r6_3f.pl.ass",
        [(1000, 3500, "Default", "Mila", "Trenowałyśmy codziennie do wieczora.")],
    )
    seq_3fem = [{"sequence_name": "Mixed 3F", "time_range": "00:00:00 - 00:00:15", "characters_present": ["Marcus", "Mila", "Elena", "Valeria"], "female_only_scene": False, "topology_type": "POLYLOGUE"}]
    dossiers_3fem = [{"name": "Marcus", "gender": "MALE"}, {"name": "Mila", "gender": "FEMALE"}, {"name": "Elena", "gender": "FEMALE"}, {"name": "Valeria", "gender": "FEMALE"}]
    ev_3fem = _write_events(
        tmp_path / "r6_3f_events.jsonl",
        [
            {"stage": "cli_init", "payload": {"paths": {"subs_file": "r6_3f.en.ass"}, "models": {"f1": "gemini-4-hydrogen"}}},
            {"stage": "profile_prepass", "payload": {"profile": {"character_dossiers": dossiers_3fem, "dramatic_sequences": seq_3fem}}},
            {"stage": "line_evolution", "payload": {"line_id": 0, "start_ms": 1000, "actor": "Mila", "style": "Default", "telemetry_tag": "[Mówca: Mila (FEMININE) | Grupa_1os_lm: NON_VIRILE]", "en_text": "We practiced every day until evening.", "linter_pl": "Trenowałyśmy codziennie do wieczora."}},
        ],
    )
    res_3fem = evaluate_episode_e1(ev_3fem, pl_3fem, en_3fem)
    assert not any(f["code"] == "PLURAL_VIRILITY_CONFLICT" for f in res_3fem["amber_flags"])
    assert res_3fem["status"] == "GREEN" and res_3fem["exit_code"] == 0

    # Case 3: Default with -łyśmy in mixed scene with < 3 verified FEMALE -> 1 PLURAL_VIRILITY_CONFLICT
    ev_lt3 = _write_events(
        tmp_path / "r6_lt3_events.jsonl",
        [
            {"stage": "cli_init", "payload": {"paths": {"subs_file": "r6_3f.en.ass"}, "models": {"f1": "gemini-4-hydrogen"}}},
            {"stage": "profile_prepass", "payload": {"profile": {"character_dossiers": dossiers_2fem, "dramatic_sequences": seq_2fem}}},
            {"stage": "line_evolution", "payload": {"line_id": 0, "start_ms": 1000, "actor": "Mila", "style": "Default", "telemetry_tag": "[Mówca: Mila (FEMININE) | Grupa_1os_lm: NON_VIRILE]", "en_text": "We practiced every day until evening.", "linter_pl": "Trenowałyśmy codziennie do wieczora."}},
        ],
    )
    res_lt3 = evaluate_episode_e1(ev_lt3, pl_3fem, en_3fem)
    pv_lt3 = [f for f in res_lt3["amber_flags"] if f["code"] == "PLURAL_VIRILITY_CONFLICT"]
    assert len(pv_lt3) == 1
    assert res_lt3["status"] == "AMBER-SPOT" and res_lt3["exit_code"] == 2

    # Case 4: Default with -łyście (2P pl) in mixed scene with >= 3 verified FEMALE -> 1 PLURAL_VIRILITY_CONFLICT
    en_2p = _write_ass(
        tmp_path / "r6_2p.en.ass",
        [(1000, 3500, "Default", "Mila", "Could you all help us right now?")],
    )
    pl_2p = _write_ass(
        tmp_path / "r6_2p.pl.ass",
        [(1000, 3500, "Default", "Mila", "Czy mogłybyście nam teraz pomóc?")],
    )
    ev_2p = _write_events(
        tmp_path / "r6_2p_events.jsonl",
        [
            {"stage": "cli_init", "payload": {"paths": {"subs_file": "r6_2p.en.ass"}, "models": {"f1": "gemini-4-hydrogen"}}},
            {"stage": "profile_prepass", "payload": {"profile": {"character_dossiers": dossiers_3fem, "dramatic_sequences": seq_3fem}}},
            {"stage": "line_evolution", "payload": {"line_id": 0, "start_ms": 1000, "actor": "Mila", "style": "Default", "telemetry_tag": "[Mówca: Mila (FEMININE) | Adresat: Grupa Kobiet (FEMININE) | Grupa_2os_lm: NON_VIRILE]", "en_text": "Could you all help us right now?", "linter_pl": "Czy mogłybyście nam teraz pomóc?"}},
        ],
    )
    res_2p = evaluate_episode_e1(ev_2p, pl_2p, en_2p)
    pv_2p = [f for f in res_2p["amber_flags"] if f["code"] == "PLURAL_VIRILITY_CONFLICT"]
    assert len(pv_2p) == 1
    assert res_2p["status"] == "AMBER-SPOT" and res_2p["exit_code"] == 2

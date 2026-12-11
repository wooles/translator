"""Standard 13.x-4a: Tests for [INFO] COVERAGE_SUMMARY, UNVERIFIED_2P_GENDER, and TV_REGISTER_DRIFT (Z1-pure, 0.00 PLN)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, List, Tuple

import pysubs2
import pytest

from tools.audit_e1_gate import _detect_2p_sg_gendered_form, evaluate_episode_e1, main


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
def test_13x4a_coverage_summary_computes_exact_ratios_and_never_alters_verdict(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
):
    en_lines = [
        (1000, 4200, "Default", "LordC", "I checked the gate. You did well."),
        (5000, 8200, "Default", "LordC", "Did you see that sign earlier?"),
        (9000, 12200, "Italics", "SpeakerA", "I promised to stay calm today."),
        (13000, 16200, "Default", "StrangerX", "I waited outside. Thank you."),
    ]
    pl_lines = [
        (1000, 4200, "Default", "LordC", "Sprawdziłem bramę. Dobrze zrobiłaś."),
        (5000, 8200, "Default", "LordC", "Widziałeś wcześniej ten znak?"),
        (9000, 12200, "Italics", "SpeakerA", "Obiecałam zachować dziś spokój."),
        (13000, 16200, "Default", "StrangerX", "Czekałem na zewnątrz. Dziękuję."),
    ]
    en_p = _write_ass(tmp_path / "cov.en.ass", en_lines)
    pl_p = _write_ass(tmp_path / "cov.pl.ass", pl_lines)

    records = [
        {
            "stage": "cli_init",
            "payload": {"paths": {"subs_file": "cov.en.ass"}, "models": {"f1": "gemini-4-hydrogen"}},
        },
        {
            "stage": "series_bible",
            "payload": {
                "character_registry": {
                    "LordC": {"gender": "MALE", "confidence": 1.0, "has_verified_gender": True},
                    "LadyB": {"gender": "FEMALE", "confidence": 1.0, "has_verified_gender": True},
                    "SpeakerA": {"gender": "FEMALE", "confidence": 1.0, "has_verified_gender": True},
                },
                "relations": {
                    "LordC -> LadyB": "Zwrot: 'ty / LadyB' [reżim: POUFNY]",
                },
            },
        },
        {
            "stage": "profile_prepass",
            "payload": {
                "profile": {
                    "character_dossiers": [
                        {"name": "LordC", "gender": "MALE"},
                        {"name": "LadyB", "gender": "FEMALE"},
                        {"name": "SpeakerA", "gender": "FEMALE"},
                    ],
                    "dramatic_sequences": [
                        {
                            "sequence_name": "Courtyard",
                            "time_range": "00:00:00 - 00:00:30",
                            "characters_present": ["LordC", "LadyB"],
                            "female_only_scene": False,
                            "topology_type": "DYAD",
                        }
                    ],
                }
            },
        },
        {
            "stage": "scene_discourse",
            "payload": {
                "turns": [
                    {"line_ids": [0], "target": "LadyB", "gender": "FEMALE", "conf": 0.95},
                    {"line_ids": [1], "target": "UNSPECIFIED", "gender": "UNSPECIFIED", "conf": 0.0},
                    {"line_ids": [3], "target": "LordC", "gender": "MALE", "conf": 0.85},
                ]
            },
        },
        {
            "stage": "line_evolution",
            "payload": {
                "line_id": 0,
                "start_ms": 1000,
                "actor": "LordC",
                "style": "Default",
                "telemetry_tag": "[Mówca: LordC (MASCULINE) | Adresat: LadyB (FEMININE) | Scena: DYAD (n=2)]",
                "en_text": en_lines[0][4],
                "linter_pl": pl_lines[0][4],
                "notes_meta": {"a3_tv_hint": "na ty"},
            },
        },
        {
            "stage": "line_evolution",
            "payload": {
                "line_id": 1,
                "start_ms": 5000,
                "actor": "LordC",
                "style": "Default",
                "telemetry_tag": "[Mówca: LordC (MASCULINE) | Scena: DYAD (n=2)]",
                "en_text": en_lines[1][4],
                "linter_pl": pl_lines[1][4],
                "notes_meta": {},
            },
        },
        {
            "stage": "line_evolution",
            "payload": {
                "line_id": 2,
                "start_ms": 9000,
                "actor": "SpeakerA",
                "style": "Italics",
                "is_internal_monologue": True,
                "telemetry_tag": "[Mówca: SpeakerA | Monolog]",
                "en_text": en_lines[2][4],
                "linter_pl": pl_lines[2][4],
                "notes_meta": {},
            },
        },
        {
            "stage": "line_evolution",
            "payload": {
                "line_id": 3,
                "start_ms": 13000,
                "actor": "StrangerX",
                "style": "Default",
                "telemetry_tag": "[Mówca: StrangerX]",
                "en_text": en_lines[3][4],
                "linter_pl": pl_lines[3][4],
                "notes_meta": {"obs13c_suppressed": True, "obs13c_target_conf": 0.85},
            },
        },
        {
            "stage": "final_summary",
            "payload": {
                "cost_pln": 1.25,
                "flex_savings_pct": 48.0,
                "f1_flex_batches": 4,
                "f1_total_batches": 4,
                "f2_flex_batches": 2,
                "f2_total_batches": 2,
                "total_retries": 0,
            },
        },
    ]
    ev_p = _write_events(tmp_path / "cov_events.jsonl", records)

    res = evaluate_episode_e1(ev_p, pl_p, en_p)
    assert res["status"] == "GREEN"
    assert res["exit_code"] == 0
    assert res["red_flags"] == []
    assert res["amber_flags"] == []

    cs = res["coverage_summary"]
    assert cs == res["metrics"]["coverage_summary"]
    assert cs["level"] == "INFO"
    assert cs["1P_gender_cov"] == {"covered": 2, "total": 3, "pct": 66.7}
    assert cs["2P_gender_cov"] == {"covered": 1, "total": 2, "pct": 50.0}
    assert cs["2P_blind_lines"] == {
        "blind": 2,
        "total": 3,
        "pct": 66.7,
        "conf0": 1,
        "obs13c_suppressed": 1,
    }
    assert cs["TV_hint_cov"] == {"covered": 1, "total": 2, "pct": 50.0}
    expected_cov_line = (
        "[INFO] COVERAGE_SUMMARY: 1P_gender_cov=2/3 (66.7%) | "
        "2P_gender_cov=1/2 (50.0%) | 2P_blind=2/3 (66.7%) | TV_hint_cov=1/2 (50.0%)"
    )
    assert cs["line"] == expected_cov_line

    # Verify CLI output prints COVERAGE_SUMMARY directly beneath HEALTH_SUMMARY without altering exit code
    rc = main(["--events", str(ev_p), "--pl", str(pl_p), "--en", str(en_p)])
    assert rc == 0
    out_lines = capsys.readouterr().out.strip().splitlines()
    assert out_lines[0].startswith("E1 GATE: GREEN (exit_code=0)")
    assert out_lines[1].startswith("[INFO] HEALTH_SUMMARY:")
    assert out_lines[2] == expected_cov_line

    # Zero-denominator safety check (no 1P/2P verbs or EN 'you')
    z_en = _write_ass(tmp_path / "zero.en.ass", [(1000, 3000, "Default", "LordC", "The wind is cold tonight.")])
    z_pl = _write_ass(tmp_path / "zero.pl.ass", [(1000, 3000, "Default", "LordC", "Wiatr jest dziś zimny.")])
    z_ev = _write_events(
        tmp_path / "zero_events.jsonl",
        [{"stage": "cli_init", "payload": {"paths": {"subs_file": "zero.en.ass"}, "models": {"f1": "gemini-4-hydrogen"}}}],
    )
    z_res = evaluate_episode_e1(z_ev, z_pl, z_en)
    assert z_res["status"] == "GREEN" and z_res["exit_code"] == 0
    assert z_res["coverage_summary"]["line"] == (
        "[INFO] COVERAGE_SUMMARY: 1P_gender_cov=0/0 (n/a) | "
        "2P_gender_cov=0/0 (n/a) | 2P_blind=0/0 (n/a) | TV_hint_cov=0/0 (n/a)"
    )


@pytest.mark.unit
def test_13x4a_unverified_2p_gender_catches_past_and_subjunctive_in_mixed_scene(tmp_path: Path):
    assert _detect_2p_sg_gendered_form("Czemu ojciec musi ucierpieć, żebyś powaliła bestię?!") == (
        "żebyś powaliła",
        "FEMININE",
    )
    assert _detect_2p_sg_gendered_form("Gdybyś tu przyszedł, zdążylibyśmy.") == (
        "Gdybyś tu przyszedł",
        "MASCULINE",
    )
    assert _detect_2p_sg_gendered_form("Zraniłaś ojca!") == ("Zraniłaś", "FEMININE")

    en_lines = [
        # Seq 1 (00:00:00 - 00:01:00): mixed-audience polylogue (SpeakerA, LadyB, LordC, GuardD)
        (2000, 4000, "Default", "LadyB", "Please stop arguing right now."),
        (5000, 9500, "Default", "SpeakerA", "Why must father suffer so you can strike down the beast?!"),
        (10000, 12500, "Default", "LordC", "Step back, everyone."),
        (13500, 16500, "Default", "SpeakerA", "You wounded father! Take responsibility!"),
        (18000, 21000, "Default", "SpeakerA", "You saved father from the collapse."),
        (22000, 26000, "Default", "SpeakerA", "I wanted you to strike down the beast."),
        # Seq 2 (00:02:00 - 00:03:00): mixed scene, but only LordC speaks within +-15s (local vocal dyad)
        (122000, 124500, "Default", "LordC", "Did I guess right?"),
        (126000, 129000, "Default", "SpeakerA", "You hit the mark completely."),
        # Seq 3 (00:04:00 - 00:05:00): male-only scene (LordC, GuardD, ButlerE)
        (242000, 245000, "Default", "LordC", "Did you notice the signal?"),
    ]
    pl_lines = [
        (2000, 4000, "Default", "LadyB", "Proszę, przestańcie się kłócić."),
        (5000, 9500, "Default", "SpeakerA", r"Czemu ojciec musi ucierpieć,\Nżebyś powaliła bestię?!"),
        (10000, 12500, "Default", "LordC", "Cofnijcie się wszyscy."),
        (13500, 16500, "Default", "SpeakerA", "Zraniłaś ojca! Weź odpowiedzialność!"),
        (18000, 21000, "Default", "SpeakerA", "Ocaliłeś ojca przed zawaleniem."),
        (22000, 26000, "Default", "SpeakerA", "Chciałam, żebyś powaliła bestię."),
        (122000, 124500, "Default", "LordC", "Dobrze zgadłem?"),
        (126000, 129000, "Default", "SpeakerA", "Trafiłeś w samo sedno."),
        (242000, 245000, "Default", "LordC", "Zauważyłeś ten sygnał?"),
    ]
    en_p = _write_ass(tmp_path / "u2p.en.ass", en_lines)
    pl_p = _write_ass(tmp_path / "u2p.pl.ass", pl_lines)

    records = [
        {
            "stage": "cli_init",
            "payload": {"paths": {"subs_file": "u2p.en.ass"}, "models": {"f1": "gemini-4-hydrogen"}},
        },
        {
            "stage": "series_bible",
            "payload": {
                "character_registry": {
                    "SpeakerA": {"gender": "FEMALE", "confidence": 1.0, "has_verified_gender": True},
                    "LadyB": {"gender": "FEMALE", "confidence": 1.0, "has_verified_gender": True},
                    "LordC": {"gender": "MALE", "confidence": 1.0, "has_verified_gender": True},
                    "GuardD": {"gender": "MALE", "confidence": 1.0, "has_verified_gender": True},
                    "ButlerE": {"gender": "MALE", "confidence": 1.0, "has_verified_gender": True},
                }
            },
        },
        {
            "stage": "profile_prepass",
            "payload": {
                "profile": {
                    "character_dossiers": [
                        {"name": "SpeakerA", "gender": "FEMALE"},
                        {"name": "LadyB", "gender": "FEMALE"},
                        {"name": "LordC", "gender": "MALE"},
                        {"name": "GuardD", "gender": "MALE"},
                        {"name": "ButlerE", "gender": "MALE"},
                    ],
                    "dramatic_sequences": [
                        {
                            "sequence_name": "MixedHall",
                            "time_range": "00:00:00 - 00:01:00",
                            "characters_present": ["SpeakerA", "LadyB", "LordC", "GuardD"],
                            "female_only_scene": False,
                            "male_only_scene": False,
                            "topology_type": "POLYLOGUE",
                        },
                        {
                            "sequence_name": "MixedCorridorLocalDyad",
                            "time_range": "00:02:00 - 00:03:00",
                            "characters_present": ["SpeakerA", "LadyB", "LordC"],
                            "female_only_scene": False,
                            "male_only_scene": False,
                            "topology_type": "POLYLOGUE",
                        },
                        {
                            "sequence_name": "BarracksMaleOnly",
                            "time_range": "00:04:00 - 00:05:00",
                            "characters_present": ["LordC", "GuardD", "ButlerE"],
                            "female_only_scene": False,
                            "male_only_scene": True,
                            "topology_type": "POLYLOGUE",
                        },
                    ],
                }
            },
        },
        {
            "stage": "scene_discourse",
            "payload": {
                "turns": [
                    {"line_ids": [1], "target": "UNSPECIFIED", "gender": "UNSPECIFIED", "conf": 0.0},
                    {"line_ids": [3], "target": "LordC", "gender": "MALE", "conf": 0.85},
                    {"line_ids": [4], "target": "LordC", "gender": "MALE", "conf": 0.85},
                    {"line_ids": [5], "target": "LordC", "gender": "MALE", "conf": 0.95},
                    {"line_ids": [7], "target": "UNSPECIFIED", "gender": "UNSPECIFIED", "conf": 0.0},
                    {"line_ids": [8], "target": "UNSPECIFIED", "gender": "UNSPECIFIED", "conf": 0.0},
                ]
            },
        },
        {
            "stage": "line_evolution",
            "payload": {
                "line_id": 1,
                "start_ms": 5000,
                "actor": "SpeakerA",
                "style": "Default",
                "telemetry_tag": "[Mówca: SpeakerA (FEMININE) | Scena: POLYLOGUE (n=4)]",
                "en_text": en_lines[1][4],
                "linter_pl": pl_lines[1][4],
            },
        },
        {
            "stage": "line_evolution",
            "payload": {
                "line_id": 3,
                "start_ms": 13500,
                "actor": "SpeakerA",
                "style": "Default",
                "telemetry_tag": "[Mówca: SpeakerA (FEMININE) | Scena: POLYLOGUE (n=4)]",
                "en_text": en_lines[3][4],
                "linter_pl": pl_lines[3][4],
            },
        },
        {
            "stage": "line_evolution",
            "payload": {
                "line_id": 4,
                "start_ms": 18000,
                "actor": "SpeakerA",
                "style": "Default",
                "telemetry_tag": "[Mówca: SpeakerA (FEMININE) | Scena: POLYLOGUE (n=4)]",
                "en_text": en_lines[4][4],
                "linter_pl": pl_lines[4][4],
            },
        },
        {
            "stage": "line_evolution",
            "payload": {
                "line_id": 5,
                "start_ms": 22000,
                "actor": "SpeakerA",
                "style": "Default",
                "telemetry_tag": "[Mówca: SpeakerA (FEMININE) | Adresat: LordC (MASCULINE) | Scena: POLYLOGUE (n=4)]",
                "en_text": en_lines[5][4],
                "linter_pl": pl_lines[5][4],
            },
        },
        {
            "stage": "line_evolution",
            "payload": {
                "line_id": 7,
                "start_ms": 126000,
                "actor": "SpeakerA",
                "style": "Default",
                "telemetry_tag": "[Mówca: SpeakerA (FEMININE) | Scena: POLYLOGUE (n=3)]",
                "en_text": en_lines[7][4],
                "linter_pl": pl_lines[7][4],
            },
        },
        {
            "stage": "line_evolution",
            "payload": {
                "line_id": 8,
                "start_ms": 242000,
                "actor": "LordC",
                "style": "Default",
                "telemetry_tag": "[Mówca: LordC (MASCULINE) | Scena: POLYLOGUE (n=3)]",
                "en_text": en_lines[8][4],
                "linter_pl": pl_lines[8][4],
            },
        },
    ]
    ev_p = _write_events(tmp_path / "u2p_events.jsonl", records)

    res = evaluate_episode_e1(ev_p, pl_p, en_p)
    u2p_flags = [f for f in res["amber_flags"] if f["code"] == "UNVERIFIED_2P_GENDER"]
    g2p_flags = [f for f in res["amber_flags"] if f["code"] == "GENDER_2P_MISMATCH"]

    # Line 1 (subjunctive 'żebyś powaliła', conf=0.0) and Line 3 (past 'Zraniłaś', contradicting MALE sd_slot)
    assert [f["ass_idx"] for f in u2p_flags] == [2, 4]
    assert "żebyś powaliła" in u2p_flags[0]["snippet"]
    assert "Zraniłaś" in u2p_flags[1]["snippet"]

    # Line 4 (consistent MALE sd_slot), Line 7 (local vocal dyad), Line 8 (male-only scene) => 0 UNVERIFIED_2P_GENDER
    assert 5 not in [f["ass_idx"] for f in u2p_flags]
    assert 8 not in [f["ass_idx"] for f in u2p_flags]
    assert 9 not in [f["ass_idx"] for f in u2p_flags]

    # Bonus: Line 5 (verified Adresat: LordC (MASCULINE) + subjunctive 'żebyś powaliła') caught by GENDER_2P_MISMATCH only
    assert [f["ass_idx"] for f in g2p_flags] == [6]
    assert 6 not in [f["ass_idx"] for f in u2p_flags]


@pytest.mark.unit
def test_13x4a_tv_register_drift_catches_a3_and_sole_formal_speaker_no_fp_on_mixed_rels(tmp_path: Path):
    en_lines = [
        # 0: ButlerE with explicit a3_tv_hint="pan/pani" -> drift (a3_formal)
        (1000, 4200, "Default", "ButlerE", "You should know your own worth better."),
        # 1: ButlerE without Adresat (batch boundary loss) -> drift (sole_formal_speaker)
        (5000, 8200, "Default", "ButlerE", "Do you know why he brought you here?"),
        # 2: ButlerE using formal 'pani' -> 0 flags
        (9000, 12000, "Default", "ButlerE", "Will you dance with me?"),
        # 3: GuardD with "Zwrot: 'ty / bezosobowo' [reżim: FORMALNY]" -> 0 flags (no FP!)
        (13000, 15500, "Default", "GuardD", "Are you all right?"),
        # 4: LordC (mixed formal+informal relations) without Adresat -> 0 flags (no FP!)
        (16500, 19500, "Default", "LordC", "So... you mean to say it failed?"),
        # 5: LordC with verified formal Adresat: ElderF -> drift (formal_pair)
        (20500, 23500, "Default", "LordC", "You know what must be done."),
        # 6: ButlerE generic-you maxim without Adresat -> 0 flags (generic you guard)
        (24500, 28500, "Default", "ButlerE", "If you're going to survive here, patience helps."),
    ]
    pl_lines = [
        (1000, 4200, "Default", "ButlerE", "Powinnaś lepiej znać swoją wartość."),
        (5000, 8200, "Default", "ButlerE", "Wiesz, dlaczego on cię tu przyprowadził?"),
        (9000, 12000, "Default", "ButlerE", "Zatańczy pani ze mną?"),
        (13000, 15500, "Default", "GuardD", "Nic ci nie jest?"),
        (16500, 19500, "Default", "LordC", "Czyli... chcesz powiedzieć, że zawiodło?"),
        (20500, 23500, "Default", "LordC", "Wiesz, co trzeba zrobić."),
        (24500, 28500, "Default", "ButlerE", "Jeśli masz tu przetrwać, cierpliwość pomaga."),
    ]
    en_p = _write_ass(tmp_path / "tv.en.ass", en_lines)
    pl_p = _write_ass(tmp_path / "tv.pl.ass", pl_lines)

    records = [
        {
            "stage": "cli_init",
            "payload": {"paths": {"subs_file": "tv.en.ass"}, "models": {"f1": "gemini-4-hydrogen"}},
        },
        {
            "stage": "series_bible",
            "payload": {
                "character_registry": {
                    "ButlerE": {"gender": "MALE", "confidence": 1.0, "has_verified_gender": True},
                    "LadyB": {"gender": "FEMALE", "confidence": 1.0, "has_verified_gender": True},
                    "GuardD": {"gender": "MALE", "confidence": 1.0, "has_verified_gender": True},
                    "LordC": {"gender": "MALE", "confidence": 1.0, "has_verified_gender": True},
                    "ElderF": {"gender": "MALE", "confidence": 1.0, "has_verified_gender": True},
                },
                "relations": {
                    "ButlerE -> LadyB": "Zwrot: 'Pani / Panienko' [reżim: FORMALNY]",
                    "GuardD -> LadyB": "Zwrot: 'ty / bezosobowo' [reżim: FORMALNY]",
                    "LordC -> ElderF": "Zwrot: 'Pan / Oficjalnie' [reżim: FORMALNY]",
                    "LordC -> LadyB": "Zwrot: 'ty / LadyB' [reżim: POUFNY]",
                },
            },
        },
        {
            "stage": "line_evolution",
            "payload": {
                "line_id": 0,
                "start_ms": 1000,
                "actor": "ButlerE",
                "style": "Default",
                "telemetry_tag": "[Mówca: ButlerE (MASCULINE) | Adresat: LadyB (FEMININE)]",
                "en_text": en_lines[0][4],
                "linter_pl": pl_lines[0][4],
                "notes_meta": {"a3_tv_hint": "pan/pani"},
            },
        },
        {
            "stage": "line_evolution",
            "payload": {
                "line_id": 1,
                "start_ms": 5000,
                "actor": "ButlerE",
                "style": "Default",
                "telemetry_tag": "[Mówca: ButlerE (MASCULINE)]",
                "en_text": en_lines[1][4],
                "linter_pl": pl_lines[1][4],
                "notes_meta": {},
            },
        },
        {
            "stage": "line_evolution",
            "payload": {
                "line_id": 2,
                "start_ms": 9000,
                "actor": "ButlerE",
                "style": "Default",
                "telemetry_tag": "[Mówca: ButlerE (MASCULINE)]",
                "en_text": en_lines[2][4],
                "linter_pl": pl_lines[2][4],
                "notes_meta": {"a3_tv_hint": "pan/pani"},
            },
        },
        {
            "stage": "line_evolution",
            "payload": {
                "line_id": 3,
                "start_ms": 13000,
                "actor": "GuardD",
                "style": "Default",
                "telemetry_tag": "[Mówca: GuardD (MASCULINE) | Adresat: LadyB (FEMININE)]",
                "en_text": en_lines[3][4],
                "linter_pl": pl_lines[3][4],
                "notes_meta": {},
            },
        },
        {
            "stage": "line_evolution",
            "payload": {
                "line_id": 4,
                "start_ms": 16500,
                "actor": "LordC",
                "style": "Default",
                "telemetry_tag": "[Mówca: LordC (MASCULINE)]",
                "en_text": en_lines[4][4],
                "linter_pl": pl_lines[4][4],
                "notes_meta": {},
            },
        },
        {
            "stage": "line_evolution",
            "payload": {
                "line_id": 5,
                "start_ms": 20500,
                "actor": "LordC",
                "style": "Default",
                "telemetry_tag": "[Mówca: LordC (MASCULINE) | Adresat: ElderF (MASCULINE)]",
                "en_text": en_lines[5][4],
                "linter_pl": pl_lines[5][4],
                "notes_meta": {},
            },
        },
        {
            "stage": "line_evolution",
            "payload": {
                "line_id": 6,
                "start_ms": 24500,
                "actor": "ButlerE",
                "style": "Default",
                "telemetry_tag": "[Mówca: ButlerE (MASCULINE)]",
                "en_text": en_lines[6][4],
                "linter_pl": pl_lines[6][4],
                "notes_meta": {},
            },
        },
    ]
    ev_p = _write_events(tmp_path / "tv_events.jsonl", records)

    res = evaluate_episode_e1(ev_p, pl_p, en_p)
    tv_flags = [f for f in res["amber_flags"] if f["code"] == "TV_REGISTER_DRIFT"]

    assert [f["ass_idx"] for f in tv_flags] == [1, 2, 6]
    assert "a3_formal" in tv_flags[0]["detail"]
    assert "Powinnaś" in tv_flags[0]["snippet"]
    assert "sole_formal_speaker" in tv_flags[1]["detail"]
    assert "Wiesz" in tv_flags[1]["snippet"]
    assert "formal_pair" in tv_flags[2]["detail"]
    assert "Wiesz" in tv_flags[2]["snippet"]

    # Zero FP on formal 'pani' (ASS#3), GuardD 'ty / bezosobowo' (ASS#4),
    # LordC mixed-relations without Adresat (ASS#5), and generic-you (ASS#7).
    flagged_indices = {f["ass_idx"] for f in tv_flags}
    assert {3, 4, 5, 7}.isdisjoint(flagged_indices)

# -*- coding: utf-8 -*-
"""Standard 15.5d: Comprehensive tests for fast single-pass scene_snapper, stuttered I guard,
protected glossary titles, TV/2P calibration, VIRILE_NOUN_NONVIRILE_VERB, INTRA_CLAUSE_TV_HYBRID,
and recurring_signs.dedup_hits accuracy (0.00 PLN, Z1-pure)."""

from __future__ import annotations

import inspect
import json
import subprocess
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Dict, List, Optional, Tuple

import pysubs2
import pytest

import scene_snapper
import style_matrix
import translator
from pipeline_logger import EpisodeFlightRecorder, set_active_flight_recorder
from scene_snapper import SceneShotSnapper
from style_matrix import is_structural_all_caps_sign
from tools.audit_e1_gate import evaluate_episode_e1
from translator import (
    MultimodalTranslator,
    _COPULA_1P_PRED_F2_RE,
    _MASC_PRED_INST_F2,
    _deduplicate_episode_signs,
    _detect_intra_clause_tv_hybrid,
    _detect_intra_turn_2p_number_drift,
    _detect_verified_1p_gender_mismatch_f2,
    _detect_virile_noun_nonvirile_verb,
    _has_formal_tv_drift_in_pl,
    _match_copula_predicate_noun_f2,
)


def _write_ass(path: Path, rows: List[Tuple[int, int, str, str, str]]) -> Path:
    subs = pysubs2.SSAFile()
    for st, en, style, actor, text in rows:
        subs.events.append(
            pysubs2.SSAEvent(start=st, end=en, style=style or "Default", name=actor or "", text=text)
        )
    subs.save(str(path), encoding="utf-8")
    return path


def _write_events(path: Path, records: List[Dict[str, Any]]) -> Path:
    with open(path, "w", encoding="utf-8") as fh:
        for rec in records:
            fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
    return path


def _base_cli_init() -> Dict[str, Any]:
    return {
        "stage": "cli_init",
        "payload": {
            "cli_args": {"use_whisper": False, "video_path": None, "keep_honorifics": False},
            "paths": {"subs_file": "ep01.ass", "video_path": None},
            "models": {"phase1_model": "gemini-4-hydrogen"},
        },
    }


# ===========================================================================
# SECTION 1: Fast single-pass scene_snapper.py + translator.py wiring
# ===========================================================================

@pytest.mark.unit
def test_15_5d_sec1_single_pass_scene_snapper_flags_parsing_and_meta(tmp_path: Path, monkeypatch):
    fake_vid = tmp_path / "ep01.mkv"
    fake_vid.write_bytes(b"fake-video-bytes")

    captured: List[Tuple[List[str], Dict[str, Any]]] = []

    def _fake_run(cmd, **kwargs):
        captured.append((list(cmd), dict(kwargs)))
        stderr = (
            "[blackdetect @ 0x1] black_start:1.25 black_end:1.85 black_duration:0.60\n"
            "[Parsed_showinfo_2 @ 0x2] n:   0 pts: 1200 pts_time:4.500 pos:123\n"
            "[Parsed_showinfo_2 @ 0x2] n:   1 pts: 2400 pts_time:18.250 pos:456\n"
            "[blackdetect @ 0x1] black_start:17.90 black_end:18.30 black_duration:0.40\n"
        )
        return SimpleNamespace(returncode=0, stderr=stderr)

    monkeypatch.setattr(scene_snapper.subprocess, "run", _fake_run)

    # 1. Single-pass method returns BOTH cuts and black intervals in 1 FFmpeg invocation
    cuts, blacks = SceneShotSnapper.detect_scene_cuts_and_black_frames_ffmpeg(
        str(fake_vid), threshold=0.38, min_duration_sec=0.15, pix_th=0.10
    )
    assert len(captured) == 1
    cmd_sp, kw_sp = captured[0]
    assert cuts == [4500, 18250]
    assert blacks == [(1250, 1850), (17900, 18300)]
    assert kw_sp.get("timeout") == 180

    # Verify -skip_frame noref precedes -i, -map 0:v:0, -an -sn -dn, and combined fast_bilinear filter
    assert cmd_sp.index("-skip_frame") < cmd_sp.index("-i")
    assert cmd_sp[cmd_sp.index("-skip_frame") + 1] == "noref"
    assert "-map" in cmd_sp and cmd_sp[cmd_sp.index("-map") + 1] == "0:v:0"
    assert "-an" in cmd_sp and "-sn" in cmd_sp and "-dn" in cmd_sp
    fv_sp = cmd_sp[cmd_sp.index("-filter:v") + 1]
    assert fv_sp == "scale=160:-2:flags=fast_bilinear,blackdetect=d=0.15:pix_th=0.1,select='gt(scene,0.38)',showinfo"

    # Both meta keys populated
    assert SceneShotSnapper.last_run_meta_by_method["detect_scene_cuts_ffmpeg"]["status"] == "ok"
    assert SceneShotSnapper.last_run_meta_by_method["detect_black_frames_ffmpeg"]["status"] == "ok"

    # 2. Separate methods also use -skip_frame noref, -map 0:v:0, scale=160:-2:flags=fast_bilinear, timeout=180
    captured.clear()
    assert SceneShotSnapper.detect_scene_cuts_ffmpeg(str(fake_vid)) == [4500, 18250]
    assert SceneShotSnapper.detect_black_frames_ffmpeg(str(fake_vid)) == [(1250, 1850), (17900, 18300)]
    assert len(captured) == 2
    for cmd_i, kw_i in captured:
        assert cmd_i.index("-skip_frame") < cmd_i.index("-i")
        assert cmd_i[cmd_i.index("-skip_frame") + 1] == "noref"
        assert "-map" in cmd_i and cmd_i[cmd_i.index("-map") + 1] == "0:v:0"
        assert kw_i.get("timeout") == 180
        assert "scale=160:-2:flags=fast_bilinear," in cmd_i[cmd_i.index("-filter:v") + 1]

    # 3. Timeout on single-pass records timeout for both keys and emits degradation_warning
    rec = EpisodeFlightRecorder(anime_slug="snap_to", filename="ep01", trace_dir=tmp_path, enabled=True)
    set_active_flight_recorder(rec)
    try:
        def _timeout_run(cmd, **kwargs):
            raise subprocess.TimeoutExpired(cmd=cmd, timeout=180)

        monkeypatch.setattr(scene_snapper.subprocess, "run", _timeout_run)
        c_to, b_to = SceneShotSnapper.detect_scene_cuts_and_black_frames_ffmpeg(str(fake_vid))
        assert c_to == [] and b_to == []
        assert SceneShotSnapper.last_run_meta_by_method["detect_scene_cuts_ffmpeg"]["status"] == "timeout"
        assert SceneShotSnapper.last_run_meta_by_method["detect_black_frames_ffmpeg"]["status"] == "timeout"
    finally:
        set_active_flight_recorder(None)

    events = [json.loads(line) for line in rec.jsonl_path.read_text(encoding="utf-8").splitlines() if line.strip()]
    assert any(
        e["stage"] == "degradation_warning" and e["payload"]["subsystem"] == "scene_snapper"
        for e in events
    )


# ===========================================================================
# SECTION 2: Repeated / stuttered pronoun 'I' protection in style_matrix.py
# ===========================================================================

@pytest.mark.unit
def test_15_5d_sec2_style_matrix_stuttered_pronoun_i_not_all_caps_sign():
    # Dialogue styles / normal actors with repeated standalone 'I' MUST NOT be classified as SIGN
    for stutter in ("I...", "I... I...", "I-I...", "I, I...", "I... I...!", "«I—I...»", "I...\\NI..."):
        assert is_structural_all_caps_sign(stutter, style_name="Default", actor_name="Alice") is False, stutter
        assert is_structural_all_caps_sign(stutter, style_name="Default", actor_name="") is False, stutter

    # Real ALL-CAPS signs, Roman numerals, and explicit sign styles/actors/geom tags remain True
    assert is_structural_all_caps_sign("EXIT NOW", style_name="Default") is True
    assert is_structural_all_caps_sign("II", style_name="Default") is True
    assert is_structural_all_caps_sign("I... I...", style_name="Sign") is True
    assert is_structural_all_caps_sign("I... I...", style_name="Default", actor_name="SIGN") is True
    assert is_structural_all_caps_sign("I... I...", style_name="Default", has_geom_tag=True) is True


# ===========================================================================
# SECTION 3: Protected multi-word titles & locked_glossary in predicate noun detector
# ===========================================================================

@pytest.mark.unit
def test_15_5d_sec3_protected_titles_and_glossary_in_translator_and_e1_gate(tmp_path: Path):
    # 1. Direct helper checks
    # Capitalized multi-word proper title ('Królem Demonów', 'Księciem Ciemności', 'Wielkim Mistrzem') -> skipped
    assert _match_copula_predicate_noun_f2("Jestem Królem Demonów.", _COPULA_1P_PRED_F2_RE, _MASC_PRED_INST_F2) is None
    assert _match_copula_predicate_noun_f2("Jestem Wielkim Mistrzem.", _COPULA_1P_PRED_F2_RE, _MASC_PRED_INST_F2) is None
    # Lowercase match covered by multi-word protected_terms -> skipped
    assert _match_copula_predicate_noun_f2(
        "Jestem królem demonów.",
        _COPULA_1P_PRED_F2_RE,
        _MASC_PRED_INST_F2,
        protected_terms=["Król Demonów"],
    ) is None
    # Ordinary single-word / non-protected predicate noun STILL detected!
    assert _detect_verified_1p_gender_mismatch_f2(
        "Jestem królem.", "FEMALE", protected_terms=["Król Demonów"]
    ) == "Jestem królem"
    assert _detect_verified_1p_gender_mismatch_f2(
        "Jestem wojownikiem.", "FEMALE", protected_terms=["Król Demonów"]
    ) == "Jestem wojownikiem"

    # 2. End-to-end in evaluate_episode_e1 (including legacy log F2_IGNORED_P0_CONFLICT protection)
    rows_en = [
        (1000, 3000, "Default", "Elena", "I am the Demon King."),
        (4000, 6000, "Default", "Elena", "I am a warrior."),
    ]
    rows_pl = [
        (1000, 3000, "Default", "Elena", "Jestem Królem Demonów."),
        (4000, 6000, "Default", "Elena", "Jestem wojownikiem."),
    ]
    en_p = _write_ass(tmp_path / "en.ass", rows_en)
    pl_p = _write_ass(tmp_path / "pl.ass", rows_pl)
    ev_p = _write_events(
        tmp_path / "ev.jsonl",
        [
            _base_cli_init(),
            {
                "stage": "series_bible",
                "payload": {
                    "character_registry": {
                        "Elena": {"gender": "FEMALE", "priority": "P0", "has_verified_gender": True},
                    },
                    "locked_glossary": {"Demon King": "Król Demonów"},
                },
            },
            {
                "stage": "line_evolution",
                "payload": {
                    "line_id": 0,
                    "start_ms": 1000,
                    "end_ms": 3000,
                    "actor": "Elena",
                    "en_text": rows_en[0][4],
                    "telemetry_tag": "[Mówca: Elena (FEMALE)]",
                    "phase1_pl": rows_pl[0][4],
                    "phase2_pl": rows_pl[0][4],
                    "linter_pl": rows_pl[0][4],
                    "f2_selected": True,
                    "f2_score_reasons": ["verified_1p_gender_mismatch:+250"],
                    "verified_gender_conflict_flag": {
                        "person": "1P",
                        "expected_gender": "FEMALE",
                        "offending_token": "Jestem Królem",
                    },
                },
            },
            {
                "stage": "line_evolution",
                "payload": {
                    "line_id": 1,
                    "start_ms": 4000,
                    "end_ms": 6000,
                    "actor": "Elena",
                    "en_text": rows_en[1][4],
                    "telemetry_tag": "[Mówca: Elena (FEMALE)]",
                    "phase1_pl": rows_pl[1][4],
                    "phase2_pl": rows_pl[1][4],
                    "linter_pl": rows_pl[1][4],
                    "f2_selected": True,
                    "f2_score_reasons": ["verified_1p_gender_mismatch:+250"],
                    "verified_gender_conflict_flag": {
                        "person": "1P",
                        "expected_gender": "FEMALE",
                        "offending_token": "Jestem wojownikiem",
                    },
                },
            },
        ],
    )
    res = evaluate_episode_e1(ev_p, pl_p, en_p)
    g1_idx = [f["ass_idx"] for f in res["red_flags"] if f["code"] == "GENDER_1P_MISMATCH"]
    f2_ign_idx = [f["ass_idx"] for f in res["red_flags"] if f["code"] == "F2_IGNORED_P0_CONFLICT"]
    assert g1_idx == [2]
    assert f2_ign_idx == [2]


# ===========================================================================
# SECTION 4.1 & 4.2: TV Register F2 Sync & Possessive-only 'wasz*' Guard
# ===========================================================================

@pytest.mark.unit
def test_15_5d_sec4_tv_informal_sync_and_possessive_wasz_guard():
    # 4.1: Short informal imperatives ('Daj już spokój.', 'Przestań.', 'Weź to.') trigger TV drift without trivial_short
    for pl_inf in ("Daj już spokój.", "Przestań.", "Czekaj.", "Zostaw to.", "Rozumiesz?", "Uspokój się."):
        assert _has_formal_tv_drift_in_pl(pl_inf, "pan/pani (przełożony)") is True, pl_inf

    item_short_tv = {
        "id": 1,
        "en": "Give it a rest.",
        "pl": "Daj już spokój.",
        "speaker": "Alice",
        "telemetry_tag": "[Mówca: Alice (FEMALE) | Adresat: Boss (MASCULINE)]",
        "notes": "[Rejestr T-V: pan/pani (przełożony)]",
        "is_sign": False,
        "is_song": False,
        "is_internal_monologue": False,
    }
    score, crit, reasons = MultimodalTranslator._score_phase2_editorial_risk_detailed(item_short_tv)
    assert score >= 120 and crit is True
    assert any(r.startswith("tv_register_drift:") for r in reasons)
    assert not any(r.startswith("trivial_short:") for r in reasons)

    # 4.2: Possessive-only 'wasz*' (no personal wy/was/wam/wami and no 2P plural verb) MUST NOT flag intra-turn drift
    poss_wasz_turn = [
        {
            "id": 0,
            "speaker": "Alice",
            "start_ms": 1000,
            "end_ms": 3000,
            "en": "I do not know your angels or demons.",
            "pl": "Nie znam waszych aniołów ani demonów.",
        },
        {
            "id": 1,
            "speaker": "Alice",
            "start_ms": 3500,
            "end_ms": 5500,
            "en": "Don't trouble your head about it.",
            "pl": "Nie zaprzątaj sobie tym głowy.",
        },
    ]
    assert _detect_intra_turn_2p_number_drift(poss_wasz_turn) == {}

    # Contrast: personal 2P plural ('was') + 2P singular imperative STILL triggers drift
    personal_was_turn = [
        {
            "id": 0,
            "speaker": "Alice",
            "start_ms": 1000,
            "end_ms": 3000,
            "en": "Good to see you all.",
            "pl": "Dobrze was widzieć.",
        },
        {
            "id": 1,
            "speaker": "Alice",
            "start_ms": 3500,
            "end_ms": 5500,
            "en": "Help yourself to some tea.",
            "pl": "Poczęstuj się herbatą.",
        },
    ]
    drift_hit = _detect_intra_turn_2p_number_drift(personal_was_turn)
    assert 0 in drift_hit and 1 in drift_hit


# ===========================================================================
# SECTION 4.3: Denoised SCENE_DIAGNOSIS_GROUP_SINGULAR_CONFLICT
# ===========================================================================

@pytest.mark.unit
def test_15_5d_sec4_scene_diagnosis_group_singular_denoised(tmp_path: Path):
    rows_en = [
        # Negative A: ordinary 1-on-1 after 5s gap with global scene_diagnosis mentioning 'grupa' (NO ordinal speaker, NO local_we_reply)
        (1000, 2500, "Default", "Bob", "It is quiet tonight."),
        (8000, 9500, "Default", "Alice", "Look at this letter."),
        (10000, 11500, "Default", "Bob", "I see."),
        # Negative B: ordinary polylogue with 2 named opposite speakers (Bob & Marek), NO ordinal speaker, NO local_we_reply
        (18000, 19500, "Default", "Alice", "Don't move!"),
        (20000, 21500, "Default", "Bob", "Calm down."),
        (22000, 23500, "Default", "Marek", "Relax."),
        # Positive A: cliffhanger right after generic ordinal speaker 'Guard A' + group scene_diagnosis -> DETECTED
        (30000, 31500, "Default", "Guard A", "Hold it right there!"),
        (32000, 33500, "Default", "Alice", "Step aside!"),
        # Positive B: direct local_we_reply after 5s gap -> DETECTED
        (40000, 41500, "Default", "Alice", "Drop your weapons!"),
        (42000, 43500, "Default", "Bob", "We won't surrender!"),
    ]
    rows_pl = [
        (1000, 2500, "Default", "Bob", "Spokojna noc."),
        (8000, 9500, "Default", "Alice", "Spójrz na ten list."),
        (10000, 11500, "Default", "Bob", "Rozumiem."),
        (18000, 19500, "Default", "Alice", "Nie ruszaj się!"),
        (20000, 21500, "Default", "Bob", "Spokojnie."),
        (22000, 23500, "Default", "Marek", "Wyluzuj."),
        (30000, 31500, "Default", "Guard A", "Stój tam!"),
        (32000, 33500, "Default", "Alice", "Odsuń się!"),
        (40000, 41500, "Default", "Alice", "Rzuć broń!"),
        (42000, 43500, "Default", "Bob", "Nie poddamy się!"),
    ]
    en_p = _write_ass(tmp_path / "en.ass", rows_en)
    pl_p = _write_ass(tmp_path / "pl.ass", rows_pl)
    ev_p = _write_events(
        tmp_path / "ev.jsonl",
        [
            _base_cli_init(),
            {
                "stage": "phase1_batch",
                "batch_id": 0,
                "payload": {
                    "batch_id": 0,
                    "raw_response": {
                        "scene_diagnosis": {
                            "dramatic_context": "Grupa bohaterów oraz oddział strażników w budynku."
                        }
                    },
                },
            },
            *[
                {
                    "stage": "line_evolution",
                    "payload": {
                        "line_id": i,
                        "batch_id": 0,
                        "start_ms": rows_en[i][0],
                        "end_ms": rows_en[i][1],
                        "actor": rows_en[i][3],
                        "en_text": rows_en[i][4],
                        "linter_pl": rows_pl[i][4],
                        "telemetry_tag": f"[Mówca: {rows_en[i][3]}]",
                        "notes_meta": {"obs13c_target_conf": 0.0},
                    },
                }
                for i in range(len(rows_en))
            ],
        ],
    )
    res = evaluate_episode_e1(ev_p, pl_p, en_p)
    grp_idx = [f["ass_idx"] for f in res["amber_flags"] if f["code"] == "SCENE_DIAGNOSIS_GROUP_SINGULAR_CONFLICT"]
    assert grp_idx == [8, 9]


# ===========================================================================
# SECTION 4.4 & 4.5: VIRILE_NOUN_NONVIRILE_VERB & INTRA_CLAUSE_TV_HYBRID
# ===========================================================================

@pytest.mark.unit
def test_15_5d_sec4_virile_noun_nonvirile_verb_and_intra_clause_tv_hybrid(tmp_path: Path):
    # 1. Direct tests for _detect_virile_noun_nonvirile_verb
    assert _detect_virile_noun_nonvirile_verb("Tam ginęły ludzie.") == "ginęły ludzie"
    assert _detect_virile_noun_nonvirile_verb("Ludzie były przerażone.") == "Ludzie były"
    assert _detect_virile_noun_nonvirile_verb("Mężczyźni uciekły z pola.") == "Mężczyźni uciekły"
    assert _detect_virile_noun_nonvirile_verb("Żołnierze szybko ruszyły naprzód.") == "Żołnierze szybko ruszyły"

    assert _detect_virile_noun_nonvirile_verb("Kobiety zginęły na miejscu.") is None
    assert _detect_virile_noun_nonvirile_verb("Tam ginęli ludzie.") is None
    assert _detect_virile_noun_nonvirile_verb("Powiedziała: „Ginęły ludzie.”") is None
    assert _detect_virile_noun_nonvirile_verb("Dziewczyny uciekły, gdy ludzie krzyknęli.") is None
    assert _detect_virile_noun_nonvirile_verb("Mały bracia czekają.") is None

    # F2 scoring escalates virile_noun_verb_mismatch:+200 without trivial_short
    sc_v, cr_v, r_v = MultimodalTranslator._score_phase2_editorial_risk_detailed(
        {"id": 1, "en": "People died.", "pl": "Ginęły ludzie.", "notes": "", "is_sign": False, "is_song": False}
    )
    assert sc_v >= 200 and cr_v is True
    assert any(r.startswith("virile_noun_verb_mismatch:") for r in r_v)
    assert not any(r.startswith("trivial_short:") for r in r_v)

    # 2. Direct tests for _detect_intra_clause_tv_hybrid
    assert _detect_intra_clause_tv_hybrid("Panie Kowalski... to ty?") is not None
    assert _detect_intra_clause_tv_hybrid("Panie Nowak, ocaliłeś mnie.") is not None
    assert _detect_intra_clause_tv_hybrid("Proszę pana, czy widziałeś to?") is not None
    assert _detect_intra_clause_tv_hybrid("Pani Anno, ocaliłaś mnie!") is not None

    assert _detect_intra_clause_tv_hybrid("Jesteś córką pani Kowalskiej?") is None
    assert _detect_intra_clause_tv_hybrid("Rozmawiałem z panem Kowalskim.") is None
    assert _detect_intra_clause_tv_hybrid("Byłeś u pana Nowaka?") is None
    assert _detect_intra_clause_tv_hybrid("Panie Kowalski, ocalił mnie pan.") is None
    assert _detect_intra_clause_tv_hybrid("Panie Boże, co ty robisz?!") is None
    assert _detect_intra_clause_tv_hybrid("Powiedział: „Panie Janie, to ty?”") is None

    # F2 scoring escalates intra_clause_tv_hybrid:+160 without trivial_short
    sc_h, cr_h, r_h = MultimodalTranslator._score_phase2_editorial_risk_detailed(
        {
            "id": 2,
            "en": "Mr. Smith... is that you?",
            "pl": "Panie Kowalski... to ty?",
            "notes": "",
            "is_sign": False,
            "is_song": False,
            "is_internal_monologue": False,
        }
    )
    assert sc_h >= 160 and cr_h is True
    assert any(r.startswith("intra_clause_tv_hybrid:") for r in r_h)
    assert not any(r.startswith("trivial_short:") for r in r_h)

    # 3. End-to-end in evaluate_episode_e1 (excludes SIGN/SONG)
    rows_en = [
        (1000, 3000, "Default", "Alice", "People were dying there."),
        (4000, 6000, "Default", "Alice", "Women were dying there."),
        (7000, 9000, "Default", "Alice", "Mr. Smith... is that you?"),
        (10000, 12000, "Default", "Alice", "Are you Mrs. Smith's daughter?"),
        (13000, 15000, "Sign", "SIGN", "People died."),
        (16000, 18000, "OP", "OP", "Mr. Smith... is that you?"),
    ]
    rows_pl = [
        (1000, 3000, "Default", "Alice", "Ginęły ludzie na placu."),
        (4000, 6000, "Default", "Alice", "Kobiety ginęły na placu."),
        (7000, 9000, "Default", "Alice", "Panie Kowalski... to ty?"),
        (10000, 12000, "Default", "Alice", "Jesteś córką pani Kowalskiej?"),
        (13000, 15000, "Sign", "SIGN", "Ginęły ludzie."),
        (16000, 18000, "OP", "OP", "Panie Kowalski... to ty?"),
    ]
    en_p = _write_ass(tmp_path / "en.ass", rows_en)
    pl_p = _write_ass(tmp_path / "pl.ass", rows_pl)
    ev_p = _write_events(tmp_path / "ev.jsonl", [_base_cli_init()])
    res = evaluate_episode_e1(ev_p, pl_p, en_p)

    vir_idx = [f["ass_idx"] for f in res["amber_flags"] if f["code"] == "VIRILE_NOUN_NONVIRILE_VERB"]
    hyb_idx = [f["ass_idx"] for f in res["amber_flags"] if f["code"] == "INTRA_CLAUSE_TV_HYBRID"]
    assert vir_idx == [1]
    assert hyb_idx == [3]


# ===========================================================================
# SECTION 5: Accurate recurring_signs.dedup_hits counter (k != v only)
# ===========================================================================

@pytest.mark.unit
def test_15_5d_sec5_recurring_signs_dedup_hits_counts_only_real_duplicates():
    # Build 5 dialogue lines + 3 identical SIGN lines (1 master + 2 duplicates)
    raw_entries = [
        (0, pysubs2.SSAEvent(start=1000, end=2000, style="Default", name="Alice", text="Hello."), "Hello.", ""),
        (1, pysubs2.SSAEvent(start=2500, end=3500, style="Default", name="Bob", text="Hi there."), "Hi there.", ""),
        (2, pysubs2.SSAEvent(start=4000, end=5000, style="Sign", name="SIGN", text="NORTH GATE"), "NORTH GATE", ""),
        (3, pysubs2.SSAEvent(start=6000, end=7000, style="Sign", name="SIGN", text="NORTH GATE"), "NORTH GATE", ""),
        (4, pysubs2.SSAEvent(start=8000, end=9000, style="Sign", name="SIGN", text="NORTH GATE"), "NORTH GATE", ""),
    ]
    kept, sub_to_master, _ = _deduplicate_episode_signs(raw_entries)
    real_dedup_hits = sum(1 for k, v in sub_to_master.items() if k != v)
    assert len(kept) == 3  # 2 dialogues + 1 master sign
    assert real_dedup_hits == 2
    assert real_dedup_hits < len(sub_to_master)

    # Confirm translator.translate_file uses `sum(1 for k, v in sub_to_master.items() if k != v)`
    tf_src = inspect.getsource(MultimodalTranslator.translate_file)
    assert 'self._ep_health_stats["rs_dedup_hits"] = sum(1 for k, v in sub_to_master.items() if k != v)' in tf_src

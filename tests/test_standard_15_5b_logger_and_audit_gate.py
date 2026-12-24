# -*- coding: utf-8 -*-
"""Standard 15.5b: Comprehensive tests for pipeline_logger telemetry and audit_e1_gate detectors (0.00 PLN, Z1-pure)."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Dict, List, Optional, Tuple

import pysubs2
import pytest

import contact_sheet_builder
import pipeline_logger
import prosody_engine
import scene_snapper
import speaker_diarizer
import translator
import whisper_engine
from pipeline_logger import (
    EpisodeFlightRecorder,
    report_degradation,
    set_active_flight_recorder,
)
from tools.audit_e1_gate import evaluate_episode_e1, main as audit_e1_main


# ---------------------------------------------------------------------------
# Helpers for building synthetic ASS / JSONL fixtures
# ---------------------------------------------------------------------------

def _write_ass(
    path: Path,
    rows: List[Tuple[int, int, str, str, str]],
) -> Path:
    """Writes minimal UTF-8 ASS file from tuples of (start_ms, end_ms, style, actor, text)."""
    subs = pysubs2.SSAFile()
    for st, en, style, actor, text in rows:
        ev = pysubs2.SSAEvent(start=st, end=en, style=style or "Default", name=actor or "", text=text)
        subs.events.append(ev)
    subs.save(str(path), encoding="utf-8")
    return path


def _write_events(path: Path, records: List[Dict[str, Any]]) -> Path:
    with open(path, "w", encoding="utf-8") as fh:
        for rec in records:
            fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
    return path


def _read_jsonl(path: Path) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    with open(path, "r", encoding="utf-8") as fh:
        for line in fh:
            if line.strip():
                out.append(json.loads(line))
    return out


def _base_cli_init(
    use_whisper: bool = False,
    video_path: Optional[str] = None,
) -> Dict[str, Any]:
    return {
        "stage": "cli_init",
        "payload": {
            "cli_args": {
                "use_whisper": use_whisper,
                "video_path": video_path,
                "keep_honorifics": False,
            },
            "paths": {
                "subs_file": "ep01.ass",
                "video_path": video_path,
            },
            "models": {"phase1_model": "gemini-4-hydrogen"},
        },
    }


# ===========================================================================
# PART A: Logger Telemetry & Subsystem Degradation Hooks
# ===========================================================================

def test_15_5b_logger_subsystem_health_and_degradation_dedup(tmp_path: Path, monkeypatch):
    rec = EpisodeFlightRecorder(anime_slug="demo_series", filename="ep01", trace_dir=tmp_path, enabled=True)
    set_active_flight_recorder(rec)
    try:
        # 1. log_degradation deduplicates at max 3 per (subsystem, error_type)
        results = [
            rec.log_degradation("whisper_engine", "TypeError", f"err #{i}", batch_id=i)
            for i in range(5)
        ]
        assert results == [True, True, True, False, False]
        # Different error_type or subsystem still logs
        assert report_degradation("speaker_diarizer", "ImportError", "no librosa", batch_id=0) is True
        assert report_degradation("scene_snapper", "TimeoutExpired", "ffmpeg timeout") is True

        # 2. log_phase1_batch new fields
        rec.log_phase1_batch(
            batch_id=0,
            prompt_dump="prompt",
            raw_response={"translations": []},
            response_time_sec=1.2,
            contact_sheet_manifest=[
                {"local_id": 2, "orig_idx": 1, "speaker": "Alice", "reason": "uncertain_2p_number"}
            ],
            dropped_uncertain_2p_count=3,
            ref_frames_summary={"total": 6, "sign_slots": 2, "scene_slots": 4},
        )

        # 3. log_line_evolution new F1->F2 trace fields
        rec.log_line_evolution(
            line_id=1,
            start_ms=1000,
            end_ms=2500,
            actor="Alice",
            en_text="Watch out, idiot!",
            jp_audio="",
            whisper_tags="",
            telemetry_tag="[Mówca: Alice (FEMALE) | Adresat: Anna (FEMININE)]",
            phase1_pl="Uważaj, idioto!",
            phase2_pl="Uważaj, idiotko!",
            linter_pl="Uważaj, idiotko!",
            f2_selected=True,
            f2_score=250,
            f2_score_reasons=["verified_2p_gender_mismatch:+250"],
            f1_ambiguity_note="niepewna płeć adresata",
            f2_effective_notes="[KONFLIKT 2P]",
            verified_gender_conflict_flag={
                "person": "2P",
                "expected_gender": "FEMALE",
                "offending_token": "idioto",
            },
        )

        # 4. log_profile_prepass & log_series_bible glossary_provenance
        prov = {
            "Iron Fortress": "profiler_new",
            "Royal Guard": "series_bible",
            "Grand Guild": "manga_canon",
            "Master": "global",
        }
        rec.log_profile_prepass(
            cache_status="computed",
            episode_profile={"glossary": [{"term_en": "Iron Fortress", "translation_pl": "żelazna twierdza"}]},
            profile_brief="brief",
            glossary_provenance={"Iron Fortress": "profiler_new"},
        )
        rec.log_series_bible(
            bible_summary={"slug": "demo_series"},
            locked_glossary={
                "Iron Fortress": "żelazna twierdza",
                "Royal Guard": "Gwardia Królewska",
                "Grand Guild": "Wielka Gildia",
                "Master": "Mistrz",
            },
            glossary_provenance=prov,
        )

        # 5. log_subsystem_health
        rec.log_subsystem_health(
            whisper={
                "enabled": True,
                "model": "kotoba",
                "batches_total": 4,
                "batches_failed": 0,
                "errors_sample": [],
                "dialogue_lines_total": 40,
                "non_empty_jp_lines": 38,
                "coverage_ratio": 0.95,
            },
            f0_diarizer={
                "librosa_available": True,
                "batches_total": 4,
                "batches_failed": 0,
                "errors_sample": [],
                "speaker_tags_count": 30,
            },
            scene_snapper={
                "cuts_status": "ok",
                "cuts_count": 42,
                "cuts_elapsed_sec": 3.2,
                "black_status": "ok",
                "black_count": 2,
                "sign_walls_count": 3,
                "error": None,
            },
            contact_sheets={
                "enabled": True,
                "sheets_total": 2,
                "tiles_total": 7,
                "uncertain_2p_candidates": 5,
                "uncertain_2p_covered": 4,
            },
            recurring_signs={"cache_hits": 4, "dedup_hits": 9, "staff_skipped": 2},
        )
        rec.finalize()
    finally:
        set_active_flight_recorder(None)

    events = _read_jsonl(rec.jsonl_path)
    deg_events = [e for e in events if e["stage"] == "degradation_warning"]
    assert len(deg_events) == 5  # 3 whisper + 1 diarizer + 1 scene_snapper
    assert [e["payload"]["occurrence"] for e in deg_events if e["payload"]["subsystem"] == "whisper_engine"] == [1, 2, 3]

    p1_ev = next(e for e in events if e["stage"] == "phase1_batch")["payload"]
    assert p1_ev["contact_sheet_manifest"] == [
        {"local_id": 2, "orig_idx": 1, "speaker": "Alice", "reason": "uncertain_2p_number"}
    ]
    assert p1_ev["dropped_uncertain_2p_count"] == 3
    assert p1_ev["ref_frames_summary"] == {"total": 6, "sign_slots": 2, "scene_slots": 4}

    le_ev = next(e for e in events if e["stage"] == "line_evolution")["payload"]
    assert le_ev["f1_ambiguity_note"] == "niepewna płeć adresata"
    assert le_ev["f2_effective_notes"] == "[KONFLIKT 2P]"
    assert le_ev["verified_gender_conflict_flag"]["offending_token"] == "idioto"

    sb_ev = next(e for e in events if e["stage"] == "series_bible")["payload"]
    assert sb_ev["glossary_provenance"] == prov

    pp_ev = next(e for e in events if e["stage"] == "profile_prepass")["payload"]
    assert pp_ev["glossary_provenance"] == {"Iron Fortress": "profiler_new"}

    sh_ev = next(e for e in events if e["stage"] == "subsystem_health")["payload"]
    assert sh_ev["whisper"]["coverage_ratio"] == 0.95
    assert sh_ev["scene_snapper"]["sign_walls_count"] == 3
    assert sh_ev["contact_sheets"]["uncertain_2p_covered"] == 4
    assert sh_ev["recurring_signs"] == {"cache_hits": 4, "dedup_hits": 9, "staff_skipped": 2}


def test_15_5b_runtime_subsystems_emit_degradation_and_provenance_helpers(tmp_path: Path, monkeypatch):
    rec = EpisodeFlightRecorder(anime_slug="deg_test", filename="ep02", trace_dir=tmp_path, enabled=True)
    set_active_flight_recorder(rec)
    try:
        # 1. scene_snapper timeout reports degradation + updates last_run_meta_by_method
        fake_vid = tmp_path / "ep.mkv"
        fake_vid.write_bytes(b"00")

        def _raise_timeout(*args, **kwargs):
            raise subprocess.TimeoutExpired(cmd="ffmpeg", timeout=120)

        monkeypatch.setattr(scene_snapper.subprocess, "run", _raise_timeout)
        cuts = scene_snapper.SceneShotSnapper.detect_scene_cuts_ffmpeg(str(fake_vid))
        assert cuts == []
        assert scene_snapper.SceneShotSnapper.last_run_meta_by_method["detect_scene_cuts_ffmpeg"]["status"] == "timeout"

        # 2. whisper_engine failure reports degradation
        eng = whisper_engine.JapaneseWhisperEngine.__new__(whisper_engine.JapaneseWhisperEngine)
        eng.model_size = "kotoba"
        eng._is_initialized = True
        eng._infer_lock = pipeline_logger.threading.Lock()
        eng.last_error = None
        eng.failed_batches_count = 0
        eng._error_warning_emitted = False

        class _BrokenModel:
            def transcribe(self, *a, **kw):
                raise RuntimeError("boom-asr")

        eng.model = _BrokenModel()
        fake_wav = tmp_path / "bad.wav"
        fake_wav.write_bytes(b"not-a-wav")
        monkeypatch.setattr(whisper_engine, "FASTER_WHISPER_AVAILABLE", True)
        assert eng.transcribe_audio_slice(str(fake_wav)) == ""

        # 3. prosody_engine bad WAV reports degradation
        assert prosody_engine.AudioProsodyEngine.read_wav_segment(str(fake_wav), 0, 1000) is None

        # 4. speaker_diarizer bad WAV reports degradation
        ev_stub = SimpleNamespace(start=0, end=1000)
        assert speaker_diarizer.SpeakerVoiceClassifier.classify_scene_speakers(str(fake_wav), 0, [(1, ev_stub)]) == {}

        # 5. contact_sheet_builder extractor error reports degradation
        t_obj = contact_sheet_builder.ContactSheetTarget(
            local_id=1, orig_idx=0, timestamp_ms=500, speaker="Alice", reason="uncertain_2p_mixed"
        )

        def _bad_extractor(vp: str, ts: int, mw: int) -> str:
            raise OSError("frame-extract-fail")

        paths, manifests = contact_sheet_builder.build_2x2_contact_sheets(
            str(fake_vid), [t_obj], frame_extractor=_bad_extractor
        )
        assert paths == [] and manifests == []
    finally:
        set_active_flight_recorder(None)

    events = _read_jsonl(rec.jsonl_path)
    subsystems = {e["payload"]["subsystem"] for e in events if e["stage"] == "degradation_warning"}
    assert {"scene_snapper", "whisper_engine", "prosody_engine", "speaker_diarizer", "contact_sheet_builder"} <= subsystems

    # 6. _compute_glossary_provenance priority order
    prov = translator._compute_glossary_provenance(
        {
            "Canon Term": "Kanoniczny",
            "Bible Term": "Biblijny",
            "New Term": "Nowy Profilera",
            "User Term": "Globalny",
        },
        manga_canon_glossary={"Canon Term": "Kanoniczny"},
        pre_existing_bible_glossary={"Bible Term": "Biblijny", "Canon Term": "Stary"},
        profiler_glossary={"New Term": "Nowy Profilera", "Bible Term": "Nowy2"},
    )
    assert prov == {
        "Canon Term": "manga_canon",
        "Bible Term": "series_bible",
        "New Term": "profiler_new",
        "User Term": "global",
    }

    # 7. _select_batch_reference_frame_timestamps populates summary_out cleanly
    sign_flood_batch = [
        (i, SimpleNamespace(start=i * 2500, end=i * 2500 + 1800, style="Sign" if 1 <= i <= 15 else "Default", name="SIGN" if 1 <= i <= 15 else "Alice", text="X", plaintext="X"), "X", "")
        for i in range(60)
    ]
    summary_out: Dict[str, int] = {}
    ts_list = translator._select_batch_reference_frame_timestamps(sign_flood_batch, summary_out=summary_out)
    assert summary_out["total"] == len(ts_list)
    assert summary_out["sign_slots"] + summary_out["scene_slots"] == summary_out["total"]
    assert summary_out["scene_slots"] >= 3

    # 8. _select_hydrogen_phase2_candidates propagates verified_gender_conflict_flag & f2_effective_notes onto pass1_items
    tr_inst = translator.MultimodalTranslator.__new__(translator.MultimodalTranslator)
    tr_inst.scene_cuts_ms = []
    pass1_items = [
        {
            "id": 1,
            "start_ms": 1000,
            "end_ms": 3000,
            "en": "Watch out, idiot!",
            "pl": "Uważaj, idioto!",
            "speaker": "Bob",
            "speaker_name": "Bob",
            "telemetry_tag": "[Mówca: Bob (MALE) | Adresat: Anna (FEMININE)]",
            "notes": "",
            "ambiguity_note": "niepewny rodzaj",
            "obs13c_target_conf": 0.95,
            "is_sign": False,
            "is_song": False,
            "is_internal_monologue": False,
        }
    ]
    selected = tr_inst._select_hydrogen_phase2_candidates(pass1_items)
    assert len(selected) == 1
    assert pass1_items[0].get("verified_gender_conflict_flag", {}).get("person") == "2P"
    assert pass1_items[0].get("verified_gender_conflict_flag", {}).get("offending_token") == "idioto"
    assert "f2_effective_notes" in pass1_items[0]


# ===========================================================================
# PART B #1: WHISPER_DEAD_CHANNEL, F0_DIARIZER_DEAD_CHANNEL, SCENE_SNAPPER_DEGRADED
# ===========================================================================

def test_15_5b_whisper_dead_channel_new_and_legacy_logs_plus_negatives(tmp_path: Path):
    rows_en = [(i * 2000, i * 2000 + 1500, "Default", "Alice", f"Line number {i} here.") for i in range(12)]
    rows_pl = [(i * 2000, i * 2000 + 1500, "Default", "Alice", f"Kwestia numer {i} tutaj.") for i in range(12)]
    en_p = _write_ass(tmp_path / "en.ass", rows_en)
    pl_p = _write_ass(tmp_path / "pl.ass", rows_pl)

    # Case 1: New 15.5b log with subsystem_health reporting 0 JP -> RED WHISPER_DEAD_CHANNEL
    ev_new_dead = _write_events(
        tmp_path / "new_dead.jsonl",
        [
            _base_cli_init(use_whisper=True, video_path="/videos/ep01.mkv"),
            {
                "stage": "subsystem_health",
                "payload": {
                    "whisper": {
                        "enabled": True,
                        "model": "kotoba",
                        "batches_total": 1,
                        "batches_failed": 1,
                        "errors_sample": ["TypeError: av.open"],
                        "dialogue_lines_total": 12,
                        "non_empty_jp_lines": 0,
                        "coverage_ratio": 0.0,
                    },
                    "f0_diarizer": {"librosa_available": False, "batches_total": 1, "batches_failed": 1, "errors_sample": ["ImportError"], "speaker_tags_count": 0},
                    "scene_snapper": {"cuts_status": "timeout", "cuts_count": 0, "cuts_elapsed_sec": 120.0, "black_status": "ok", "black_count": 0, "sign_walls_count": 0, "error": "timeout"},
                },
            },
        ],
    )
    res_dead = evaluate_episode_e1(ev_new_dead, pl_p, en_p)
    assert res_dead["status"] == "RED"
    assert any(f["code"] == "WHISPER_DEAD_CHANNEL" for f in res_dead["red_flags"])
    assert any(f["code"] == "F0_DIARIZER_DEAD_CHANNEL" for f in res_dead["amber_flags"])
    assert any(f["code"] == "SCENE_SNAPPER_DEGRADED" for f in res_dead["info_flags"])

    # Case 2: Legacy pre-15.5b log WITHOUT subsystem_health, empty acoustics_whisper -> RED WHISPER_DEAD_CHANNEL
    ev_old_dead = _write_events(
        tmp_path / "old_dead.jsonl",
        [
            _base_cli_init(use_whisper=True, video_path="/videos/ep01.mkv"),
            {"stage": "acoustics_whisper", "payload": {"batch_id": 0, "f0_metrics": {}, "whisper_results": {"1": "", "2": ""}}},
        ],
    )
    res_old_dead = evaluate_episode_e1(ev_old_dead, pl_p, en_p)
    assert any(f["code"] == "WHISPER_DEAD_CHANNEL" for f in res_old_dead["red_flags"])
    # No false F0_DIARIZER_DEAD_CHANNEL or SCENE_SNAPPER_DEGRADED on legacy logs without health/degradation events
    assert not any(f["code"] == "F0_DIARIZER_DEAD_CHANNEL" for f in res_old_dead["amber_flags"])
    assert not any(f["code"] == "SCENE_SNAPPER_DEGRADED" for f in res_old_dead["info_flags"])

    # Case 3 (Negative): use_whisper=False -> no WHISPER_DEAD_CHANNEL
    ev_off = _write_events(tmp_path / "off.jsonl", [_base_cli_init(use_whisper=False, video_path="/videos/ep01.mkv")])
    res_off = evaluate_episode_e1(ev_off, pl_p, en_p)
    assert not any(f["code"] == "WHISPER_DEAD_CHANNEL" for f in res_off["red_flags"])

    # Case 4 (Negative): Legacy log with non-empty whisper_results -> no WHISPER_DEAD_CHANNEL
    ev_old_ok = _write_events(
        tmp_path / "old_ok.jsonl",
        [
            _base_cli_init(use_whisper=True, video_path="/videos/ep01.mkv"),
            {"stage": "acoustics_whisper", "payload": {"batch_id": 0, "f0_metrics": {}, "whisper_results": {"1": "こんにちは"}}},
        ],
    )
    res_old_ok = evaluate_episode_e1(ev_old_ok, pl_p, en_p)
    assert not any(f["code"] == "WHISPER_DEAD_CHANNEL" for f in res_old_ok["red_flags"])


# ===========================================================================
# PART B #2: F2_IGNORED_P0_CONFLICT (RED)
# ===========================================================================

def test_15_5b_f2_ignored_p0_conflict_red_and_fixed_negative(tmp_path: Path):
    rows_en = [
        (1000, 3000, "Default", "Bob", "Watch out, idiot!"),
        (4000, 6000, "Default", "Bob", "Watch out, idiot!"),
        (7000, 9000, "Default", "Anna", "I am a loyal friend."),
        (10000, 12000, "Default", "Bob", "You did that already."),
    ]
    rows_pl = [
        (1000, 3000, "Default", "Bob", "Uważaj, idioto!"),       # Ignored 2P conflict (new flag) -> RED
        (4000, 6000, "Default", "Bob", "Uważaj, idiotko!"),      # Fixed by F2 -> OK
        (7000, 9000, "Default", "Anna", "Jestem przyjacielem."), # Ignored 1P conflict -> RED
        (10000, 12000, "Default", "Bob", "Zrobiłeś to już."),    # Legacy log (no flag) + f1_ambiguity_note -> RED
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
                        "Bob": {"gender": "MALE", "priority": "P0", "has_verified_gender": True},
                        "Anna": {"gender": "FEMALE", "priority": "P0", "has_verified_gender": True},
                    }
                },
            },
            {
                "stage": "line_evolution",
                "payload": {
                    "line_id": 0,
                    "start_ms": 1000,
                    "end_ms": 3000,
                    "actor": "Bob",
                    "en_text": "Watch out, idiot!",
                    "telemetry_tag": "[Mówca: Bob (MALE) | Adresat: Anna (FEMININE)]",
                    "phase1_pl": "Uważaj, idioto!",
                    "phase2_pl": "Uważaj, idioto!",
                    "linter_pl": "Uważaj, idioto!",
                    "f2_selected": True,
                    "f2_score_reasons": ["verified_2p_gender_mismatch:+250"],
                    "notes_meta": {"obs13c_target_conf": 0.95},
                    "verified_gender_conflict_flag": {"person": "2P", "expected_gender": "FEMALE", "offending_token": "idioto"},
                },
            },
            {
                "stage": "line_evolution",
                "payload": {
                    "line_id": 1,
                    "start_ms": 4000,
                    "end_ms": 6000,
                    "actor": "Bob",
                    "en_text": "Watch out, idiot!",
                    "telemetry_tag": "[Mówca: Bob (MALE) | Adresat: Anna (FEMININE)]",
                    "phase1_pl": "Uważaj, idioto!",
                    "phase2_pl": "Uważaj, idiotko!",
                    "linter_pl": "Uważaj, idiotko!",
                    "f2_selected": True,
                    "f2_score_reasons": ["verified_2p_gender_mismatch:+250"],
                    "notes_meta": {"obs13c_target_conf": 0.95},
                    "verified_gender_conflict_flag": {"person": "2P", "expected_gender": "FEMALE", "offending_token": "idioto"},
                },
            },
            {
                "stage": "line_evolution",
                "payload": {
                    "line_id": 2,
                    "start_ms": 7000,
                    "end_ms": 9000,
                    "actor": "Anna",
                    "en_text": "I am a loyal friend.",
                    "telemetry_tag": "[Mówca: Anna (FEMALE)]",
                    "phase1_pl": "Jestem przyjacielem.",
                    "phase2_pl": "Jestem przyjacielem.",
                    "linter_pl": "Jestem przyjacielem.",
                    "f2_selected": True,
                    "f2_score_reasons": ["verified_1p_gender_mismatch:+250"],
                    "notes_meta": {},
                    "verified_gender_conflict_flag": {"person": "1P", "expected_gender": "FEMALE", "offending_token": "Jestem przyjacielem"},
                },
            },
            {
                "stage": "line_evolution",
                "payload": {
                    "line_id": 3,
                    "start_ms": 10000,
                    "end_ms": 12000,
                    "actor": "Bob",
                    "en_text": "You did that already.",
                    "telemetry_tag": "[Mówca: Bob (MALE) | Adresat: Anna (FEMININE)]",
                    "phase1_pl": "Zrobiłeś to już.",
                    "phase2_pl": "Zrobiłeś to już.",
                    "linter_pl": "Zrobiłeś to już.",
                    "f2_selected": True,
                    "f2_score_reasons": ["verified_2p_gender_mismatch:+250"],
                    "f1_ambiguity_note": "sprawdź rodzaj adresata",
                    "notes_meta": {"obs13c_target_conf": 0.85},
                },
            },
        ],
    )
    res = evaluate_episode_e1(ev_p, pl_p, en_p)
    f2_ign = [f for f in res["red_flags"] if f["code"] == "F2_IGNORED_P0_CONFLICT"]
    assert sorted(f["ass_idx"] for f in f2_ign) == [1, 3, 4]


# ===========================================================================
# PART B #3: SSOT Predicate Nouns & 2P Vocatives in GENDER_1P/2P & UNVERIFIED_2P
# ===========================================================================

def test_15_5b_ssot_gendered_predicate_nouns_and_vocatives_with_epicene_and_quote_guards(tmp_path: Path):
    rows_en = [
        (1000, 3000, "Default", "Anna", "I am a friend."),
        (3500, 5500, "Default", "Bob", "Watch out, idiot!"),
        (6000, 8000, "Default", "Bob", "You are a brave warrior."),
        (8500, 10500, "Default", "Bob", "Watch out, coward!"),           # Epicene guard
        (11000, 13000, "Default", "Bob", "He yelled: 'Watch out, idiot!'"),  # Quote guard
        (13500, 15500, "Default", "Marek", "Listen to me."),
        (16000, 18000, "Default", "Anna", "Stop right there."),
        (18500, 20500, "Default", "Bob", "Don't be silly, idiot!"),       # Unverified 2P in mixed scene
    ]
    rows_pl = [
        (1000, 3000, "Default", "Anna", "Jestem przyjacielem."),
        (3500, 5500, "Default", "Bob", "Uważaj, idioto!"),
        (6000, 8000, "Default", "Bob", "Jesteś odważnym wojownikiem."),
        (8500, 10500, "Default", "Bob", "Uważaj, tchórzu!"),
        (11000, 13000, "Default", "Bob", "Krzyknął: „Uważaj, idioto!”"),
        (13500, 15500, "Default", "Marek", "Posłuchaj mnie."),
        (16000, 18000, "Default", "Anna", "Zatrzymaj się tam."),
        (18500, 20500, "Default", "Bob", "Nie wygłupiaj się, idioto!"),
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
                        "Anna": {"gender": "FEMALE", "priority": "P0", "has_verified_gender": True},
                        "Bob": {"gender": "MALE", "priority": "P0", "has_verified_gender": True},
                        "Marek": {"gender": "MALE", "priority": "P0", "has_verified_gender": True},
                    }
                },
            },
            {
                "stage": "profile_prepass",
                "payload": {
                    "profile": {
                        "dramatic_sequences": [
                            {
                                "time_range": "00:00:00-00:00:30",
                                "topology_type": "POLYLOGUE",
                                "female_only_scene": False,
                                "male_only_scene": False,
                                "characters_present": ["Anna", "Bob", "Marek"],
                            }
                        ]
                    }
                },
            },
            {
                "stage": "line_evolution",
                "payload": {"line_id": 0, "start_ms": 1000, "end_ms": 3000, "actor": "Anna", "en_text": rows_en[0][4], "linter_pl": rows_pl[0][4], "telemetry_tag": "[Mówca: Anna (FEMALE)]"},
            },
            {
                "stage": "line_evolution",
                "payload": {"line_id": 1, "start_ms": 3500, "end_ms": 5500, "actor": "Bob", "en_text": rows_en[1][4], "linter_pl": rows_pl[1][4], "telemetry_tag": "[Mówca: Bob (MALE) | Adresat: Anna (FEMININE)]"},
            },
            {
                "stage": "line_evolution",
                "payload": {"line_id": 2, "start_ms": 6000, "end_ms": 8000, "actor": "Bob", "en_text": rows_en[2][4], "linter_pl": rows_pl[2][4], "telemetry_tag": "[Mówca: Bob (MALE) | Adresat: Anna (FEMININE)]"},
            },
            {
                "stage": "line_evolution",
                "payload": {"line_id": 3, "start_ms": 8500, "end_ms": 10500, "actor": "Bob", "en_text": rows_en[3][4], "linter_pl": rows_pl[3][4], "telemetry_tag": "[Mówca: Bob (MALE) | Adresat: Anna (FEMININE)]"},
            },
            {
                "stage": "line_evolution",
                "payload": {"line_id": 4, "start_ms": 11000, "end_ms": 13000, "actor": "Bob", "en_text": rows_en[4][4], "linter_pl": rows_pl[4][4], "telemetry_tag": "[Mówca: Bob (MALE) | Adresat: Anna (FEMININE)]"},
            },
            {
                "stage": "line_evolution",
                "payload": {"line_id": 5, "start_ms": 13500, "end_ms": 15500, "actor": "Marek", "en_text": rows_en[5][4], "linter_pl": rows_pl[5][4], "telemetry_tag": "[Mówca: Marek (MALE)]"},
            },
            {
                "stage": "line_evolution",
                "payload": {"line_id": 6, "start_ms": 16000, "end_ms": 18000, "actor": "Anna", "en_text": rows_en[6][4], "linter_pl": rows_pl[6][4], "telemetry_tag": "[Mówca: Anna (FEMALE)]"},
            },
            {
                "stage": "line_evolution",
                "payload": {"line_id": 7, "start_ms": 18500, "end_ms": 20500, "actor": "Bob", "en_text": rows_en[7][4], "linter_pl": rows_pl[7][4], "telemetry_tag": "[Mówca: Bob (MALE)]", "notes_meta": {"obs13c_target_conf": 0.0}},
            },
        ],
    )
    res = evaluate_episode_e1(ev_p, pl_p, en_p)
    g1_idx = [f["ass_idx"] for f in res["red_flags"] if f["code"] == "GENDER_1P_MISMATCH"]
    g2_idx = [f["ass_idx"] for f in res["amber_flags"] if f["code"] == "GENDER_2P_MISMATCH"]
    u2_idx = [f["ass_idx"] for f in res["amber_flags"] if f["code"] == "UNVERIFIED_2P_GENDER"]

    assert g1_idx == [1]
    assert g2_idx == [2, 3]       # Excludes line 4 (epicene tchórzu) & line 5 (quoted idioto)
    assert u2_idx == [8]          # Catches unverified gendered vocative in mixed scene


# ===========================================================================
# PART B #4: INTRA_TURN_2P_NUMBER_DRIFT (AMBER-SPOT)
# ===========================================================================

def test_15_5b_intra_turn_2p_number_drift_positive_and_boundary_negatives(tmp_path: Path):
    rows_en = [
        # Positive turn (ass 1-2): gap 500ms, plural -> singular
        (1000, 2500, "Default", "Alice", "Leave him alone!"),
        (3000, 4500, "Default", "Alice", "Don't take another step!"),
        # Negative A (ass 3-4): vocative switches addressee to Marek
        (12000, 13500, "Default", "Bob", "Listen up, everyone!"),
        (14000, 15500, "Default", "Bob", "Marek, come here!"),
        # Negative B (ass 5-6): gap 6000ms > 4500ms
        (22000, 23500, "Default", "Anna", "Stop right now!"),
        (29500, 31000, "Default", "Anna", "Tell me the truth."),
        # Negative C (ass 7-8): quoted 2P singular
        (40000, 41500, "Default", "Marek", "Stay behind me!"),
        (42000, 43500, "Default", "Marek", "He shouted: 'Run away!'"),
        # Negative D (ass 9-10): prepositional -cie ('w mieście') + 2P singular
        (52000, 53500, "Default", "Elena", "We lived in the city."),
        (54000, 55500, "Default", "Elena", "Do you remember that day?"),
    ]
    rows_pl = [
        (1000, 2500, "Default", "Alice", "Zostawcie go w spokoju!"),
        (3000, 4500, "Default", "Alice", "Nie ruszaj się stąd!"),
        (12000, 13500, "Default", "Bob", "Słuchajcie uważnie!"),
        (14000, 15500, "Default", "Bob", "Marku, chodź tutaj!"),
        (22000, 23500, "Default", "Anna", "Zatrzymajcie się natychmiast!"),
        (29500, 31000, "Default", "Anna", "Powiedz mi prawdę."),
        (40000, 41500, "Default", "Marek", "Stójcie za mną!"),
        (42000, 43500, "Default", "Marek", "Krzyknął: „Uciekaj stąd!”"),
        (52000, 53500, "Default", "Elena", "Mieszkaliśmy razem w mieście."),
        (54000, 55500, "Default", "Elena", "Pamiętasz tamten dzień?"),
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
                        "Marek": {"gender": "MALE", "priority": "P0", "has_verified_gender": True},
                    }
                },
            },
        ],
    )
    res = evaluate_episode_e1(ev_p, pl_p, en_p)
    drift_flags = [f for f in res["amber_flags"] if f["code"] == "INTRA_TURN_2P_NUMBER_DRIFT"]
    assert len(drift_flags) == 1
    assert drift_flags[0]["ass_idx"] == 2


# ===========================================================================
# PART B #5: SCENE_DIAGNOSIS_GROUP_SINGULAR_CONFLICT (AMBER-SPOT)
# ===========================================================================

def test_15_5b_scene_diagnosis_group_singular_conflict_pos_and_neg(tmp_path: Path):
    rows_en = [
        (1000, 2500, "Default", "Guard A", "All clear here."),
        # Positive A: after generic ordinal speaker Guard A + >=4000ms gap, scene_diagnosis mentions gang/group, PL uses 2P singular
        (8000, 9500, "Default", "Alice", "Don't move!"),
        # Positive B: after generic ordinal speaker "Guard A", next line replies with "we", PL uses 2P singular
        (15000, 16500, "Default", "Guard A", "Hey, stop right there!"),
        (17000, 18500, "Default", "Alice", "Drop your weapon!"),
        (19000, 20500, "Default", "Guard B", "We will never surrender!"),
        # Negative A: after >=4000ms gap, PL uses proper 2P plural
        (26000, 27500, "Default", "Alice", "Back off!"),
        # Negative B: after >=4000ms gap, explicit singular vocative to Anna
        (34000, 35500, "Default", "Alice", "Anna, don't move!"),
    ]
    rows_pl = [
        (1000, 2500, "Default", "Guard A", "Tutaj wszystko czysto."),
        (8000, 9500, "Default", "Alice", "Nie ruszaj się!"),
        (15000, 16500, "Default", "Guard A", "Hej, stój tam!"),
        (17000, 18500, "Default", "Alice", "Rzuć broń!"),
        (19000, 20500, "Default", "Guard B", "Nigdy się nie poddamy!"),
        (26000, 27500, "Default", "Alice", "Cofnijcie się!"),
        (34000, 35500, "Default", "Alice", "Anno, nie ruszaj się!"),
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
                        "Anna": {"gender": "FEMALE", "priority": "P0", "has_verified_gender": True},
                    }
                },
            },
            {
                "stage": "phase1_batch",
                "batch_id": 0,
                "payload": {
                    "batch_id": 0,
                    "raw_response": {
                        "scene_diagnosis": {
                            "dramatic_context": "Konfrontacja z uzbrojonym oddziałem strażników na dziedzińcu."
                        }
                    },
                },
            },
            {
                "stage": "phase1_batch",
                "batch_id": 1,
                "payload": {
                    "batch_id": 1,
                    "raw_response": {
                        "scene_diagnosis": {"dramatic_context": "Rozmowa na korytarzu."}
                    },
                },
            },
            {
                "stage": "line_evolution",
                "payload": {"line_id": 1, "batch_id": 0, "start_ms": 8000, "end_ms": 9500, "actor": "Alice", "en_text": rows_en[1][4], "linter_pl": rows_pl[1][4], "telemetry_tag": "[Mówca: Alice (FEMALE)]", "notes_meta": {"obs13c_target_conf": 0.0}},
            },
            {
                "stage": "line_evolution",
                "payload": {"line_id": 3, "batch_id": 1, "start_ms": 17000, "end_ms": 18500, "actor": "Alice", "en_text": rows_en[3][4], "linter_pl": rows_pl[3][4], "telemetry_tag": "[Mówca: Alice (FEMALE)]", "notes_meta": {"obs13c_target_conf": 0.0}},
            },
            {
                "stage": "line_evolution",
                "payload": {"line_id": 5, "batch_id": 0, "start_ms": 26000, "end_ms": 27500, "actor": "Alice", "en_text": rows_en[5][4], "linter_pl": rows_pl[5][4], "telemetry_tag": "[Mówca: Alice (FEMALE)]", "notes_meta": {"obs13c_target_conf": 0.0}},
            },
            {
                "stage": "line_evolution",
                "payload": {"line_id": 6, "batch_id": 0, "start_ms": 34000, "end_ms": 35500, "actor": "Alice", "en_text": rows_en[6][4], "linter_pl": rows_pl[6][4], "telemetry_tag": "[Mówca: Alice (FEMALE)]", "notes_meta": {"obs13c_target_conf": 0.0}},
            },
        ],
    )
    res = evaluate_episode_e1(ev_p, pl_p, en_p)
    grp_idx = [f["ass_idx"] for f in res["amber_flags"] if f["code"] == "SCENE_DIAGNOSIS_GROUP_SINGULAR_CONFLICT"]
    assert grp_idx == [2, 4]


# ===========================================================================
# PART B #6 & #7: PROFILER_GLOSSARY_SELF_CONFLICT, GLOSSARY_TRUNCATION_PRESSURE, MIRROR_SIGN_TYPO_DRIFT
# ===========================================================================

def test_15_5b_profiler_glossary_conflicts_and_truncation_pressure(tmp_path: Path):
    rows_en = [
        (1000, 3000, "Default", "Alice", "We reached the iron fortress."),
        (3500, 5500, "Default", "Alice", "The iron fortress is huge."),
        (6000, 8000, "Default", "Bob", "Guard the iron fortress!"),
        (8500, 10500, "Default", "Bob", "Leave the iron fortress now."),
        (11000, 13000, "Default", "Alice", "Take the royal seal."),
        (13500, 15500, "Default", "Bob", "Hide the royal seal."),
    ]
    rows_pl = [
        (1000, 3000, "Default", "Alice", "Dotarliśmy do żelaznej twierdzy."),  # full (1/4)
        (3500, 5500, "Default", "Alice", "Ta twierdza jest ogromna."),         # truncated
        (6000, 8000, "Default", "Bob", "Pilnujcie tej twierdzy!"),             # truncated
        (8500, 10500, "Default", "Bob", "Opuszczamy żelazną twierdzę."),       # full (2/4 = 50% < 75%)
        (11000, 13000, "Default", "Alice", "Weź królewską pieczęć."),          # full (1/2)
        (13500, 15500, "Default", "Bob", "Ukryj królewską pieczęć."),          # full (2/2 = 100% >= 75%)
    ]
    en_p = _write_ass(tmp_path / "en.ass", rows_en)
    pl_p = _write_ass(tmp_path / "pl.ass", rows_pl)

    ev_p = _write_events(
        tmp_path / "ev.jsonl",
        [
            _base_cli_init(),
            {
                "stage": "profile_prepass",
                "payload": {
                    "profile": {
                        "glossary": [
                            {"term_en": "wooden sandals", "translation_pl": "drewniane sandały"},
                            {"term_en": "iron fortress", "translation_pl": "żelazna twierdza"},
                            {"term_en": "royal seal", "translation_pl": "królewska pieczęć"},
                            {"term_en": "blade", "translation_pl": "ostrze"},
                        ],
                        "domain_expertise": "Kultura tradycyjna: w opisach ubioru stosujemy zwięzłe nazwy jak geta (wooden sandals).",
                        "danger_lines_prescan": ["Linia 1: 'iron fortress' -> 'żelazna twierdza'"],
                    },
                    "glossary_provenance": {
                        "wooden sandals": "profiler_new",
                        "iron fortress": "profiler_new",
                        "royal seal": "profiler_new",
                        "blade": "profiler_new",
                    },
                },
            },
            {
                "stage": "series_bible",
                "payload": {
                    "locked_glossary": {
                        "wooden sandals": "drewniane sandały",
                        "iron fortress": "żelazna twierdza",
                        "royal seal": "królewska pieczęć",
                        "blade": "ostrze",
                    },
                    "glossary_provenance": {
                        "wooden sandals": "profiler_new",
                        "iron fortress": "profiler_new",
                        "royal seal": "profiler_new",
                        "blade": "profiler_new",
                    },
                },
            },
        ],
    )
    res = evaluate_episode_e1(ev_p, pl_p, en_p)
    self_conf = [f for f in res["amber_flags"] if f["code"] == "PROFILER_GLOSSARY_SELF_CONFLICT"]
    assert len(self_conf) == 1
    assert "wooden sandals" in self_conf[0]["snippet"]
    assert "geta" in self_conf[0]["snippet"]

    trunc_flags = [f for f in res["info_flags"] if f["code"] == "GLOSSARY_TRUNCATION_PRESSURE"]
    assert len(trunc_flags) == 1
    assert "iron fortress" in trunc_flags[0]["snippet"]


def test_15_5b_mirror_sign_typo_drift_catches_typo_and_allows_inflection(tmp_path: Path):
    rows_en = [
        # Positive: overlapping mirror SIGN with 1-char typo ("Bibloteka" vs "Biblioteka")
        (1000, 4000, "Sign", "SIGN", "Central Library"),
        (1500, 3500, "Default", "Alice", "Central Library"),
        # Negative A: overlapping mirror SIGN with regular Polish inflection ("Stacja Centralna" vs "Na stacji centralnej")
        (10000, 13000, "Sign", "SIGN", "Central Station"),
        (10500, 12500, "Default", "Alice", "We meet at the Central Station."),
        # Negative B: non-overlapping (> 2500ms apart)
        (20000, 22000, "Sign", "SIGN", "Northern Harbor"),
        (26000, 28000, "Default", "Bob", "Northern Harbor"),
    ]
    rows_pl = [
        (1000, 4000, "Sign", "SIGN", "Bibloteka Centralna"),
        (1500, 3500, "Default", "Alice", "Biblioteka Centralna"),
        (10000, 13000, "Sign", "SIGN", "Stacja Centralna"),
        (10500, 12500, "Default", "Alice", "Spotkamy się na stacji centralnej."),
        (20000, 22000, "Sign", "SIGN", "Północny Poret"),
        (26000, 28000, "Default", "Bob", "Północny Port"),
    ]
    en_p = _write_ass(tmp_path / "en.ass", rows_en)
    pl_p = _write_ass(tmp_path / "pl.ass", rows_pl)
    ev_p = _write_events(tmp_path / "ev.jsonl", [_base_cli_init()])

    res = evaluate_episode_e1(ev_p, pl_p, en_p)
    typo_flags = [f for f in res["amber_flags"] if f["code"] == "MIRROR_SIGN_TYPO_DRIFT"]
    assert len(typo_flags) == 1
    assert typo_flags[0]["ass_idx"] == 1
    assert "bibloteka" in typo_flags[0]["snippet"].lower()


# ===========================================================================
# PART B #8: CROSS_EPISODE_RECAP_DRIFT (--prev-en / --prev-pl)
# ===========================================================================

def test_15_5b_cross_episode_recap_drift_api_and_cli(tmp_path: Path, capsys):
    # Previous episode ending (max_end = 1_400_000 ms; last 120s = 1_280_000..1_400_000 ms)
    prev_en = _write_ass(
        tmp_path / "prev.en.ass",
        [
            (100000, 102000, "Default", "Alice", "What are you doing out in the corridor?"),  # outside last 120s
            (1350000, 1353000, "Default", "Alice", "What are you doing right here?"),         # 2P number drift
            (1360000, 1363000, "Default", "Anna", "I already told you the whole truth."),     # 1P gender drift
            (1370000, 1373000, "Default", "Bob", "We must protect this quiet village."),      # consistent recap
            (1380000, 1383000, "Default", "Bob", "Stop right now!"),                          # < 4 words EN
            (1395000, 1400000, "Default", "Bob", "See you tomorrow."),
        ],
    )
    prev_pl = _write_ass(
        tmp_path / "prev.pl.ass",
        [
            (100000, 102000, "Default", "Alice", "Co wy robicie na korytarzu?"),
            (1350000, 1353000, "Default", "Alice", "Co wy tutaj robicie?"),
            (1360000, 1363000, "Default", "Anna", "Powiedziałam ci już całą prawdę."),
            (1370000, 1373000, "Default", "Bob", "Musimy chronić tę spokojną wioskę."),
            (1380000, 1383000, "Default", "Bob", "Stójcie teraz!"),
            (1395000, 1400000, "Default", "Bob", "Do zobaczenia jutro."),
        ],
    )

    # Current episode cold open (first 120s = 0..120_000 ms)
    curr_en = _write_ass(
        tmp_path / "curr.en.ass",
        [
            (5000, 8000, "Default", "Alice", "What are you doing out in the corridor?"),   # prev line outside last 120s -> OK
            (10000, 13000, "Default", "Alice", "What are you doing right here?"),          # PLURAL -> SINGULAR -> DRIFT
            (20000, 23000, "Default", "Anna", "I already told you the whole truth."),      # FEM -> MASC -> DRIFT
            (30000, 33000, "Default", "Bob", "We must protect this quiet village."),       # consistent -> OK
            (40000, 43000, "Default", "Bob", "Stop right now!"),                           # < 4 words -> OK
            (150000, 153000, "Default", "Alice", "What are you doing right here?"),        # outside first 120s -> OK
        ],
    )
    curr_pl = _write_ass(
        tmp_path / "curr.pl.ass",
        [
            (5000, 8000, "Default", "Alice", "Co ty robisz na korytarzu?"),
            (10000, 13000, "Default", "Alice", "Co ty tutaj robisz?"),
            (20000, 23000, "Default", "Anna", "Powiedziałem ci już całą prawdę."),
            (30000, 33000, "Default", "Bob", "Musimy chronić tę spokojną wioskę."),
            (40000, 43000, "Default", "Bob", "Stój teraz!"),
            (150000, 153000, "Default", "Alice", "Co ty tutaj robisz?"),
        ],
    )
    ev_p = _write_events(tmp_path / "curr_ev.jsonl", [_base_cli_init()])

    # Without --prev-en/--prev-pl -> backwards-compatible, 0 recap flags
    res_no_prev = evaluate_episode_e1(ev_p, curr_pl, curr_en)
    assert not any(f["code"] == "CROSS_EPISODE_RECAP_DRIFT" for f in res_no_prev["amber_flags"])

    # Via CLI --prev-en / --prev-pl --json
    rc = audit_e1_main([
        "--events", str(ev_p),
        "--pl", str(curr_pl),
        "--en", str(curr_en),
        "--prev-en", str(prev_en),
        "--prev-pl", str(prev_pl),
        "--json",
    ])
    assert rc == 2  # AMBER-SPOT (2 flags)
    out = json.loads(capsys.readouterr().out)
    recap_flags = [f for f in out["amber_flags"] if f["code"] == "CROSS_EPISODE_RECAP_DRIFT"]
    assert sorted(f["ass_idx"] for f in recap_flags) == [2, 3]


# ===========================================================================
# PART B #9: Denoising TV_REGISTER_DRIFT
# ===========================================================================

def test_15_5b_tv_register_drift_denoising_ironic_bare_name_and_vocative_switch(tmp_path: Path):
    rows_en = [
        # Line 1: Alice -> Kenji has bare informal name before '/' ("Kenji / Pan Kenji") -> NOT formal_tv_pairs
        (1000, 3000, "Default", "Alice", "Give me that notebook."),
        # Line 2: Alice -> Elena has irony marker ("Pani Dyrektor (ironicznie)") -> NOT formal_tv_pairs
        (4000, 6000, "Default", "Alice", "You are late again."),
        # Line 3: Alice -> Boss IS strict formal, but PL has explicit vocative to informal Marek -> suppressed
        (7000, 9000, "Default", "Alice", "Marek, pass me the file."),
        # Line 4: Alice -> Boss IS strict formal, NO vocative switch -> REAL TV_REGISTER_DRIFT
        (10000, 12000, "Default", "Alice", "Give me the report now."),
    ]
    rows_pl = [
        (1000, 3000, "Default", "Alice", "Podaj mi ten zeszyt."),
        (4000, 6000, "Default", "Alice", "Znowu się spóźniłaś."),
        (7000, 9000, "Default", "Alice", "Marku, podaj mi tę teczkę."),
        (10000, 12000, "Default", "Alice", "Daj mi ten raport teraz."),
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
                        "Alice": {"gender": "FEMALE", "priority": "P0", "has_verified_gender": True},
                        "Kenji": {"gender": "MALE", "priority": "P0", "has_verified_gender": True},
                        "Elena": {"gender": "FEMALE", "priority": "P0", "has_verified_gender": True},
                        "Boss": {"gender": "MALE", "priority": "P0", "has_verified_gender": True},
                        "Marek": {"gender": "MALE", "priority": "P0", "has_verified_gender": True},
                    },
                    "relations": {
                        "Alice->Kenji": "Zwrot: 'Kenji / Pan Kenji' (znajomi z klasy)",
                        "Alice->Elena": "Zwrot: 'Pani Dyrektor' (ironicznie, przyjaciółki)",
                        "Alice->Boss": "Zwrot: 'Pan Dyrektor' (przełożony)",
                        "Alice->Marek": "Zwrot: 'na ty' (brat)",
                    },
                },
            },
            {
                "stage": "line_evolution",
                "payload": {"line_id": 0, "start_ms": 1000, "end_ms": 3000, "actor": "Alice", "en_text": rows_en[0][4], "linter_pl": rows_pl[0][4], "telemetry_tag": "[Mówca: Alice (FEMALE) | Adresat: Kenji (MASCULINE)]"},
            },
            {
                "stage": "line_evolution",
                "payload": {"line_id": 1, "start_ms": 4000, "end_ms": 6000, "actor": "Alice", "en_text": rows_en[1][4], "linter_pl": rows_pl[1][4], "telemetry_tag": "[Mówca: Alice (FEMALE) | Adresat: Elena (FEMININE)]"},
            },
            {
                "stage": "line_evolution",
                "payload": {"line_id": 2, "start_ms": 7000, "end_ms": 9000, "actor": "Alice", "en_text": rows_en[2][4], "linter_pl": rows_pl[2][4], "telemetry_tag": "[Mówca: Alice (FEMALE) | Adresat: Boss (MASCULINE)]"},
            },
            {
                "stage": "line_evolution",
                "payload": {"line_id": 3, "start_ms": 10000, "end_ms": 12000, "actor": "Alice", "en_text": rows_en[3][4], "linter_pl": rows_pl[3][4], "telemetry_tag": "[Mówca: Alice (FEMALE) | Adresat: Boss (MASCULINE)]"},
            },
        ],
    )
    res = evaluate_episode_e1(ev_p, pl_p, en_p)
    tv_flags = [f for f in res["amber_flags"] if f["code"] == "TV_REGISTER_DRIFT"]
    assert [f["ass_idx"] for f in tv_flags] == [4]


# ===========================================================================
# STANDARD 15.5c: 6 Dry-Run Micro-Calibration Regression Tests
# ===========================================================================

def test_15_5c_mirror_sign_top_style_not_skipped_as_op_song(tmp_path: Path):
    rows_en = [
        # style="top" MUST NOT be skipped by substring "op" -> typo caught!
        (1000, 4000, "top", "SIGN", "Central Library"),
        (1500, 3500, "Default", "Alice", "Central Library"),
        # True OP song style MUST still be skipped!
        (10000, 13000, "OP", "OP", "Golden Horizon"),
        (10500, 12500, "Default", "Alice", "Golden Horizon"),
    ]
    rows_pl = [
        (1000, 4000, "top", "SIGN", "Bibloteka Centralna"),
        (1500, 3500, "Default", "Alice", "Biblioteka Centralna"),
        (10000, 13000, "OP", "OP", "Zloty Horyzont"),
        (10500, 12500, "Default", "Alice", "Złoty Horyzont"),
    ]
    en_p = _write_ass(tmp_path / "en.ass", rows_en)
    pl_p = _write_ass(tmp_path / "pl.ass", rows_pl)
    ev_p = _write_events(tmp_path / "ev.jsonl", [_base_cli_init()])

    res = evaluate_episode_e1(ev_p, pl_p, en_p)
    typo_flags = [f for f in res["amber_flags"] if f["code"] == "MIRROR_SIGN_TYPO_DRIFT"]
    assert [f["ass_idx"] for f in typo_flags] == [1]


def test_15_5c_polish_non_vocative_starters_have_imperative_and_possessive_only_drift():
    # 1. Polish interjections/discourse starters are NOT singular personal name vocatives
    for pl_non_voc in (
        "Hej, zatrzymaj się!",
        "Cześć, jak leci?",
        "Słuchaj, idziemy dalej.",
        "Dobra, zaczynamy teraz.",
        "Naprawdę, nie wiem.",
        "Przepraszam, spóźniłem się.",
        "Spójrz, tam coś jest.",
        "Chwila, zaczekaj!",
    ):
        assert translator._has_singular_name_vocative(pl_non_voc) is False, f"False vocative on {pl_non_voc!r}"
    assert translator._has_singular_name_vocative("Marku, chodź tutaj!") is True

    # 2. Expanded EN imperative starters ('have') & object/particle followers ('some', 'any', 'more', 'another', 'your', 'here', 'there')
    assert translator._has_en_2p_or_imperative("Have some tea.") is True
    assert translator._has_en_2p_or_imperative("Have another seat.") is True
    assert translator._has_en_2p_or_imperative("Grab some more.") is True
    assert translator._has_en_2p_or_imperative("Stand here.") is True
    assert translator._has_en_2p_or_imperative("Wait there.") is True
    assert translator._has_en_2p_or_imperative("Have I lost my mind?") is False

    # 3. Possessive-only PL singular ('twój/twoja') next to explicit EN 2P plural marker does NOT trigger drift
    no_drift_items = [
        {"id": 0, "speaker": "Alice", "start_ms": 1000, "end_ms": 2500, "en": "The lot of you, stay back!", "pl": "Wszyscy się cofnijcie!"},
        {"id": 1, "speaker": "Alice", "start_ms": 3000, "end_ms": 4500, "en": "Your leader already left.", "pl": "Twój przywódca już odszedł."},
    ]
    assert translator._detect_intra_turn_2p_number_drift(no_drift_items) == {}

    # Contrast: personal 2P singular verb/pronoun next to explicit EN 2P plural marker STILL triggers drift
    real_drift_items = [
        {"id": 0, "speaker": "Alice", "start_ms": 1000, "end_ms": 2500, "en": "The lot of you, stay back!", "pl": "Wszyscy się cofnijcie!"},
        {"id": 1, "speaker": "Alice", "start_ms": 3000, "end_ms": 4500, "en": "Don't take another step!", "pl": "Nie rób kolejnego kroku!"},
    ]
    drift_res = translator._detect_intra_turn_2p_number_drift(real_drift_items)
    assert 0 in drift_res and 1 in drift_res


def test_15_5c_scene_diagnosis_group_1p_plural_self_and_same_role_prefix_guards(tmp_path: Path):
    rows_en = [
        (1000, 2500, "Default", "Alice", "Calm down."),
        # Negative A (1P plural self in EN 'we' / PL 'pomożemy' talking TO 1 person after 5s gap) -> NO flag
        (8000, 9500, "Default", "Alice", "We will help you right now!"),
        # Negative B (same generic role prefix Bandit 3 & Bandit 4; Bandit 3's earlier 'we' is NOT opposite reply) -> NO flag
        (16000, 17500, "Default", "Bandit 3", "We came here for the cargo."),
        (18000, 19500, "Default", "Bandit 4", "Hand over the key!"),
        (20000, 21500, "Default", "Bob", "Never!"),
        # Positive control (Guard 1 -> Alice 'Drop your weapon!' -> Guard 2 'We won't yield!') -> STILL flagged
        (28000, 29500, "Default", "Guard 1", "Halt right there!"),
        (30000, 31500, "Default", "Alice", "Drop your weapon!"),
        (32000, 33500, "Default", "Guard 2", "We will not yield!"),
    ]
    rows_pl = [
        (1000, 2500, "Default", "Alice", "Spokojnie."),
        (8000, 9500, "Default", "Alice", "Zaraz ci pomożemy!"),
        (16000, 17500, "Default", "Bandit 3", "Przyszliśmy po ten ładunek."),
        (18000, 19500, "Default", "Bandit 4", "Oddaj ten klucz!"),
        (20000, 21500, "Default", "Bob", "Nigdy!"),
        (28000, 29500, "Default", "Guard 1", "Stój tam!"),
        (30000, 31500, "Default", "Alice", "Rzuć broń!"),
        (32000, 33500, "Default", "Guard 2", "Nie ustąpimy!"),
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
                "payload": {"batch_id": 0, "raw_response": {"scene_diagnosis": {"dramatic_context": "Grupa ratowników na placu."}}},
            },
            {
                "stage": "phase1_batch",
                "batch_id": 1,
                "payload": {"batch_id": 1, "raw_response": {"scene_diagnosis": {"dramatic_context": "Krótka wymiana na drodze."}}},
            },
            {
                "stage": "line_evolution",
                "payload": {"line_id": 1, "batch_id": 0, "start_ms": 8000, "end_ms": 9500, "actor": "Alice", "en_text": rows_en[1][4], "linter_pl": rows_pl[1][4], "telemetry_tag": "[Mówca: Alice (FEMALE)]", "notes_meta": {"obs13c_target_conf": 0.0}},
            },
            {
                "stage": "line_evolution",
                "payload": {"line_id": 3, "batch_id": 1, "start_ms": 18000, "end_ms": 19500, "actor": "Bandit 4", "en_text": rows_en[3][4], "linter_pl": rows_pl[3][4], "telemetry_tag": "[Mówca: Bandit 4]", "notes_meta": {"obs13c_target_conf": 0.0}},
            },
            {
                "stage": "line_evolution",
                "payload": {"line_id": 6, "batch_id": 1, "start_ms": 30000, "end_ms": 31500, "actor": "Alice", "en_text": rows_en[6][4], "linter_pl": rows_pl[6][4], "telemetry_tag": "[Mówca: Alice (FEMALE)]", "notes_meta": {"obs13c_target_conf": 0.0}},
            },
        ],
    )
    res = evaluate_episode_e1(ev_p, pl_p, en_p)
    grp_idx = [f["ass_idx"] for f in res["amber_flags"] if f["code"] == "SCENE_DIAGNOSIS_GROUP_SINGULAR_CONFLICT"]
    assert grp_idx == [7]


def test_15_5c_cross_episode_recap_300s_tail_window_pre_ending_cliffhanger(tmp_path: Path):
    # Previous episode ends at 24:00 (1_440_000 ms). Tail 300s = 1_140_000..1_440_000 ms.
    prev_en = _write_ass(
        tmp_path / "prev.en.ass",
        [
            (900000, 903000, "Default", "Alice", "Why did you leave the archive?"),          # 540s before end -> outside 300s
            (1220000, 1223000, "Default", "Alice", "What are you planning right now?"),      # 220s before end (pre-ED cliffhanger) -> inside 300s!
            (1435000, 1440000, "Default", "Bob", "Next time on the show."),
        ],
    )
    prev_pl = _write_ass(
        tmp_path / "prev.pl.ass",
        [
            (900000, 903000, "Default", "Alice", "Czemu opuściliście archiwum?"),
            (1220000, 1223000, "Default", "Alice", "Co wy teraz planujecie?"),
            (1435000, 1440000, "Default", "Bob", "W następnym odcinku."),
        ],
    )
    curr_en = _write_ass(
        tmp_path / "curr.en.ass",
        [
            (5000, 8000, "Default", "Alice", "Why did you leave the archive?"),
            (15000, 18000, "Default", "Alice", "What are you planning right now?"),
        ],
    )
    curr_pl = _write_ass(
        tmp_path / "curr.pl.ass",
        [
            (5000, 8000, "Default", "Alice", "Czemu opuściłeś archiwum?"),
            (15000, 18000, "Default", "Alice", "Co ty teraz planujesz?"),
        ],
    )
    ev_p = _write_events(tmp_path / "ev.jsonl", [_base_cli_init()])
    res = evaluate_episode_e1(ev_p, curr_pl, curr_en, prev_en_path=prev_en, prev_pl_path=prev_pl)
    recap_idx = [f["ass_idx"] for f in res["amber_flags"] if f["code"] == "CROSS_EPISODE_RECAP_DRIFT"]
    assert recap_idx == [2]


def test_15_5c_p0_pl_vocative_suppresses_false_gender_2p_and_f2_ignored_p0(tmp_path: Path):
    rows_en = [
        # Line 1: Upstream mistakenly tagged Adresat=Anna (FEMININE) from 'about Anna',
        # but PL has explicit P0 MALE vocative 'Marku,' matching masculine 'zrobiłeś' -> suppress both!
        (1000, 3000, "Default", "Alice", "Marek, you did well about Anna."),
        # Line 2: Real conflict — PL vocative 'Anno,' is P0 FEMALE, yet PL uses masculine 'zrobiłeś' -> BOTH fire!
        (4000, 6000, "Default", "Alice", "Anna, you did well."),
    ]
    rows_pl = [
        (1000, 3000, "Default", "Alice", "Marku, zrobiłeś to świetnie."),
        (4000, 6000, "Default", "Alice", "Anno, zrobiłeś to świetnie."),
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
                        "Alice": {"gender": "FEMALE", "priority": "P0", "has_verified_gender": True},
                        "Marek": {"gender": "MALE", "priority": "P0", "has_verified_gender": True},
                        "Anna": {"gender": "FEMALE", "priority": "P0", "has_verified_gender": True},
                    }
                },
            },
            {
                "stage": "line_evolution",
                "payload": {
                    "line_id": 0,
                    "start_ms": 1000,
                    "end_ms": 3000,
                    "actor": "Alice",
                    "en_text": rows_en[0][4],
                    "telemetry_tag": "[Mówca: Alice (FEMALE) | Adresat: Anna (FEMININE)]",
                    "phase1_pl": rows_pl[0][4],
                    "phase2_pl": rows_pl[0][4],
                    "linter_pl": rows_pl[0][4],
                    "f2_selected": True,
                    "f2_score_reasons": ["verified_2p_gender_mismatch:+250"],
                    "notes_meta": {"obs13c_target_conf": 0.95},
                    "verified_gender_conflict_flag": {"person": "2P", "expected_gender": "FEMALE", "offending_token": "zrobiłeś"},
                },
            },
            {
                "stage": "line_evolution",
                "payload": {
                    "line_id": 1,
                    "start_ms": 4000,
                    "end_ms": 6000,
                    "actor": "Alice",
                    "en_text": rows_en[1][4],
                    "telemetry_tag": "[Mówca: Alice (FEMALE) | Adresat: Anna (FEMININE)]",
                    "phase1_pl": rows_pl[1][4],
                    "phase2_pl": rows_pl[1][4],
                    "linter_pl": rows_pl[1][4],
                    "f2_selected": True,
                    "f2_score_reasons": ["verified_2p_gender_mismatch:+250"],
                    "notes_meta": {"obs13c_target_conf": 0.95},
                    "verified_gender_conflict_flag": {"person": "2P", "expected_gender": "FEMALE", "offending_token": "zrobiłeś"},
                },
            },
        ],
    )
    res = evaluate_episode_e1(ev_p, pl_p, en_p)
    g2_idx = [f["ass_idx"] for f in res["amber_flags"] if f["code"] == "GENDER_2P_MISMATCH"]
    f2_ign_idx = [f["ass_idx"] for f in res["red_flags"] if f["code"] == "F2_IGNORED_P0_CONFLICT"]
    assert g2_idx == [2]
    assert f2_ign_idx == [2]


def test_15_5c_tv_register_drift_unmatched_unregistered_vocative_suppression(tmp_path: Path):
    rows_en = [
        # Line 1: Final vocative to unregistered character 'Tomku' (!= Boss) -> suppressed
        (1000, 3000, "Default", "Alice", "Pass me that, Tomek!"),
        # Line 2: Initial vocative to unregistered character 'Kasiu' (!= Boss) -> suppressed
        (4000, 6000, "Default", "Alice", "Kasia, look at this!"),
        # Line 3: Initial interjection 'Hej,' (in _NON_VOCATIVE_STARTERS) -> REAL TV_REGISTER_DRIFT
        (7000, 9000, "Default", "Alice", "Hey, give me that report!"),
        # Line 4: Initial formal title 'Prezesie,' -> REAL TV_REGISTER_DRIFT
        (10000, 12000, "Default", "Alice", "Chairman, give me that report!"),
        # Line 5: Initial imperative verb 'Zobacz,' (NOT a vocative name) -> REAL TV_REGISTER_DRIFT
        (13000, 15000, "Default", "Alice", "Look what you did!"),
        # Line 6: Vocative matching adr_name_verified ('Bossie,') -> REAL TV_REGISTER_DRIFT
        (16000, 18000, "Default", "Alice", "Boss, give me that report!"),
    ]
    rows_pl = [
        (1000, 3000, "Default", "Alice", "Podaj mi to, Tomku!"),
        (4000, 6000, "Default", "Alice", "Kasiu, spójrz na to!"),
        (7000, 9000, "Default", "Alice", "Hej, daj mi ten raport!"),
        (10000, 12000, "Default", "Alice", "Prezesie, daj mi ten raport!"),
        (13000, 15000, "Default", "Alice", "Zobacz, co zrobiłeś!"),
        (16000, 18000, "Default", "Alice", "Bossie, daj mi ten raport!"),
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
                        "Alice": {"gender": "FEMALE", "priority": "P0", "has_verified_gender": True},
                        "Boss": {"gender": "MALE", "priority": "P0", "has_verified_gender": True},
                    },
                    "relations": {
                        "Alice->Boss": "Zwrot: 'Pan Dyrektor' (przełożony)",
                    },
                },
            },
            *[
                {
                    "stage": "line_evolution",
                    "payload": {
                        "line_id": i,
                        "start_ms": rows_en[i][0],
                        "end_ms": rows_en[i][1],
                        "actor": "Alice",
                        "en_text": rows_en[i][4],
                        "linter_pl": rows_pl[i][4],
                        "telemetry_tag": "[Mówca: Alice (FEMALE) | Adresat: Boss (MASCULINE)]",
                    },
                }
                for i in range(len(rows_en))
            ],
        ],
    )
    res = evaluate_episode_e1(ev_p, pl_p, en_p)
    tv_idx = [f["ass_idx"] for f in res["amber_flags"] if f["code"] == "TV_REGISTER_DRIFT"]
    assert tv_idx == [3, 4, 5, 6]

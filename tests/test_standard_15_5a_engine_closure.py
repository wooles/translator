# -*- coding: utf-8 -*-
"""
Standard 15.5a Regression & Closure Suite (Domains 1–5, Z1-pure, 0.00 PLN).
Covers:
- Domain 1: PyAV-free WAV loading in whisper_engine, error telemetry in diarizer/prosody,
            FFmpeg -an -sn -dn / scale=320:-2 optimization & no double-timeout in translator Step 7.2.
- Domain 2: Unified effective_scene_boundaries (cuts + black fades + deduplicated locational SIGN walls)
            and batch reference-frame anti-starvation with >= 4000 ms gap priority.
- Domain 3: Generalized 2P/imperative/epithet detection, is_uncertain_2p_number contact sheets,
            plural_group_lookahead_hint, and deterministic intra_turn_2p_number_drift escalation.
- Domain 4: SSOT predicate nouns & 2P vocatives, P0 conflict escalation in verifier without
            contradictory blind-draft/hypothesis dilution, and _guard_phase2_regressions preservation.
- Domain 5: Abstract cultural material realia rule in profiler.py and active lean prompts.
"""

from __future__ import annotations

import io
import inspect
import struct
import subprocess
import wave
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Dict, List, Optional

import numpy as np
import pysubs2
import pytest

import avt_linter
import profiler as profiler_mod
import series_memory
from contact_sheet_builder import (
    format_contact_sheet_prompt_index,
    select_2p_contact_sheet_targets,
)
from profiler import DramaticSequence, EpisodeProfile
from prosody_engine import AudioProsodyEngine
from rules import get_translation_system_prompt, get_verifier_system_prompt
from scene_discourse import SceneDiscourseGraph, _is_scene_cut_or_long_gap
from scene_snapper import SceneShotSnapper
from series_memory import SeriesBible
from speaker_diarizer import SpeakerVoiceClassifier
from translator import (
    BatchTranslationResponse,
    LineTranslation,
    MultimodalTranslator,
    SceneDiagnosis,
    _build_effective_scene_boundaries,
    _collect_deduplicated_locational_sign_walls,
    _deduplicate_episode_signs,
    _detect_intra_turn_2p_number_drift,
    _detect_verified_1p_gender_mismatch_f2,
    _detect_verified_2p_gender_mismatch_f2,
    _has_en_2p_or_imperative,
    _has_polish_2p_sg_gendered_form,
    _select_batch_reference_frame_timestamps,
)
from verifier import DialogueVerifier, _guard_phase2_regressions
from whisper_engine import JapaneseWhisperEngine, _load_pcm16_wav_as_float32


def _write_pcm_wav(
    path: Path,
    *,
    sample_rate: int = 16000,
    channels: int = 1,
    sampwidth: int = 2,
    samples_i16: Optional[List[int]] = None,
) -> Path:
    data = samples_i16 if samples_i16 is not None else [0, 16384, -16384, 32767, -32768] * 64
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(channels)
        wf.setsampwidth(sampwidth)
        wf.setframerate(sample_rate)
        if sampwidth == 2:
            wf.writeframes(struct.pack("<" + "h" * len(data), *data))
        else:
            wf.writeframes(bytes([128] * len(data)))
    return path


class _MiniBible155a:
    def __init__(self, characters: Dict[str, Dict[str, Any]]):
        self.anime_title = "SyntheticSeries155a"
        self.slug = "synthetic_series_155a"
        self.characters = characters
        self.relations: Dict[str, str] = {}
        self.data = {"characters": characters, "relations": {}, "places": {}, "glossary": {}}

    def resolve_character_record(self, name: str) -> Optional[Dict[str, Any]]:
        low = str(name or "").strip().lower()
        for k, rec in self.characters.items():
            if k.lower() == low:
                return rec
        return None

    def get_character_gender(self, name: str, allow_generic_nouns: bool = False) -> Optional[str]:
        rec = self.resolve_character_record(name)
        return rec.get("gender") if isinstance(rec, dict) else None

    def get_declension_paradigm(self, name: str) -> None:
        return None


def _make_ev(
    start_ms: int,
    end_ms: int,
    actor: str,
    text: str,
    style: str = "Default",
    target_speaker: Optional[str] = None,
    target_confidence: Optional[float] = None,
    is_internal_monologue: bool = False,
) -> pysubs2.SSAEvent:
    ev = pysubs2.SSAEvent(start=start_ms, end=end_ms, style=style, name=actor, text=text)
    if target_speaker is not None:
        ev.target_speaker = target_speaker
        ev.target_actor = target_speaker
    if target_confidence is not None:
        ev.target_confidence = target_confidence
    if is_internal_monologue:
        ev.is_internal_monologue = True
    return ev


# ==============================================================================
# DOMAIN 1: Audio Reliability (PyAV bypass, Diarizer/Prosody, SceneSnapper)
# ==============================================================================


@pytest.mark.unit
def test_15_5a_dom1_requirements_and_whisper_pcm16_bypass_and_error_telemetry(tmp_path: Path, monkeypatch):
    req_txt = (Path(__file__).resolve().parent.parent / "requirements.txt").read_text(encoding="utf-8")
    assert "librosa>=0.10.0" in req_txt
    assert "av>=11,<15" in req_txt

    # 1. Standard 16kHz mono 16-bit PCM WAV loads directly into normalized float32 ndarray
    wav_ok = _write_pcm_wav(tmp_path / "ok_16k.wav", sample_rate=16000, channels=1, sampwidth=2, samples_i16=[0, 16384, -16384])
    arr = _load_pcm16_wav_as_float32(str(wav_ok))
    assert isinstance(arr, np.ndarray)
    assert arr.dtype == np.float32
    assert np.allclose(arr, np.array([0.0, 0.5, -0.5], dtype=np.float32), atol=1e-5)

    # 2. Non-standard WAV (stereo 44.1kHz) returns None -> safe fallback to path string
    wav_stereo = _write_pcm_wav(tmp_path / "stereo_44k.wav", sample_rate=44100, channels=2, sampwidth=2, samples_i16=[0, 0, 100, 100])
    assert _load_pcm16_wav_as_float32(str(wav_stereo)) is None

    # 3. Corrupt file returns None safely
    bad_wav = tmp_path / "corrupt.wav"
    bad_wav.write_bytes(b"NOT_A_WAV_FILE")
    assert _load_pcm16_wav_as_float32(str(bad_wav)) is None

    # 4. transcribe_audio_slice and transcribe_batch_scene pass ndarray directly (never calling av.open)
    received_inputs: List[Any] = []

    class _FakeModel:
        def transcribe(self, audio_in, **kwargs):
            received_inputs.append(audio_in)
            seg = SimpleNamespace(start=0.1, end=0.9, text="テスト発話", words=[], no_speech_prob=0.05, avg_logprob=-0.2)
            return [seg], SimpleNamespace(language="ja")

    import whisper_engine as we_mod
    monkeypatch.setattr(we_mod, "FASTER_WHISPER_AVAILABLE", True)

    eng = JapaneseWhisperEngine(device="cpu", compute_type="int8")
    eng.model = _FakeModel()
    eng._is_initialized = True

    out_slice = eng.transcribe_audio_slice(str(wav_ok))
    assert out_slice == "テスト発話"
    assert isinstance(received_inputs[-1], np.ndarray)
    assert received_inputs[-1].dtype == np.float32

    ev1 = _make_ev(1000, 2200, "SpeakerA", "Test line.")
    out_batch = eng.transcribe_batch_scene(str(wav_ok), batch_start_ms=1000, events=[(1, ev1)])
    assert out_batch == {1: "テスト発話"}
    assert isinstance(received_inputs[-1], np.ndarray)

    # Non-standard WAV falls back to path string
    eng.transcribe_audio_slice(str(wav_stereo))
    assert received_inputs[-1] == str(wav_stereo)

    # 5. Exception diagnostics: last_error & failed_batches_count recorded + safe empty return
    class _FailingModel:
        def transcribe(self, audio_in, **kwargs):
            raise TypeError("simulated PyAV metadata_errors incompatibility")

    eng_err = JapaneseWhisperEngine(device="cpu", compute_type="int8")
    eng_err.model = _FailingModel()
    eng_err._is_initialized = True
    assert eng_err.transcribe_audio_slice(str(wav_ok)) == ""
    assert eng_err.failed_batches_count == 1
    assert "TypeError" in (eng_err.last_error or "")
    assert eng_err.transcribe_batch_scene(str(wav_ok), batch_start_ms=1000, events=[(1, ev1)]) == {}
    assert eng_err.failed_batches_count == 2

    # 6. SpeakerVoiceClassifier & AudioProsodyEngine record error diagnostics instead of silent pass
    prev_sd_cnt = SpeakerVoiceClassifier.error_count
    assert SpeakerVoiceClassifier.classify_scene_speakers(str(bad_wav), 0, [(1, ev1)]) == {}
    assert SpeakerVoiceClassifier.error_count == prev_sd_cnt + 1
    assert SpeakerVoiceClassifier.last_error is not None

    prev_pr_cnt = AudioProsodyEngine.error_count
    assert AudioProsodyEngine.read_wav_segment(str(bad_wav), 0, 500) is None
    assert AudioProsodyEngine.error_count == prev_pr_cnt + 1
    assert AudioProsodyEngine.last_error is not None


@pytest.mark.unit
def test_15_5a_dom1_scene_snapper_flags_meta_and_no_double_timeout(tmp_path: Path, monkeypatch):
    fake_vid = tmp_path / "ep01.mkv"
    fake_vid.write_bytes(b"video")
    recorded_cmds: List[List[str]] = []

    def _fake_run(cmd, **kwargs):
        recorded_cmds.append(list(cmd))
        stderr_txt = ""
        if "blackdetect" in " ".join(cmd):
            stderr_txt = "[blackdetect] black_start:5.0 black_end:5.4\n"
        else:
            stderr_txt = "[Parsed_showinfo] pts_time:12.500\n"
        return SimpleNamespace(returncode=0, stderr=stderr_txt)

    monkeypatch.setattr(subprocess, "run", _fake_run)

    cuts = SceneShotSnapper.detect_scene_cuts_ffmpeg(str(fake_vid))
    assert cuts == [12500]
    assert SceneShotSnapper.last_run_meta["status"] == "ok"
    assert SceneShotSnapper.last_run_meta["method"] == "detect_scene_cuts_ffmpeg"

    blacks = SceneShotSnapper.detect_black_frames_ffmpeg(str(fake_vid))
    assert blacks == [(5000, 5400)]
    assert SceneShotSnapper.last_run_meta["status"] == "ok"

    kfs = SceneShotSnapper.detect_keyframes_ffmpeg(str(fake_vid))
    assert kfs == [12500]
    assert SceneShotSnapper.last_run_meta["status"] == "ok"

    assert len(recorded_cmds) == 3
    for cmd in recorded_cmds:
        assert "-an" in cmd and "-sn" in cmd and "-dn" in cmd
    # scale=160:-2:flags=fast_bilinear in scene cuts and black frames filters (Standard 15.5d)
    fv_scene = recorded_cmds[0][recorded_cmds[0].index("-filter:v") + 1]
    fv_black = recorded_cmds[1][recorded_cmds[1].index("-filter:v") + 1]
    assert fv_scene.startswith("scale=160:-2:flags=fast_bilinear,select=")
    assert fv_black.startswith("scale=160:-2:flags=fast_bilinear,blackdetect=")

    # Timeout metadata recording
    def _timeout_run(cmd, **kwargs):
        raise subprocess.TimeoutExpired(cmd=cmd, timeout=120)

    monkeypatch.setattr(subprocess, "run", _timeout_run)
    assert SceneShotSnapper.detect_scene_cuts_ffmpeg(str(fake_vid)) == []
    assert SceneShotSnapper.last_run_meta["status"] == "timeout"

    # End-to-end Step 7.2 double-call guard: first attempt returns [] -> Step 7.2 MUST NOT invoke FFmpeg again
    ass_in = tmp_path / "ep01.ass"
    subs = pysubs2.SSAFile()
    subs.events.append(_make_ev(500, 2000, "SpeakerA", "Hello there."))
    subs.save(str(ass_in))
    out_ass = tmp_path / "ep01_pl.ass"

    resp_obj = BatchTranslationResponse(
        scene_diagnosis=SceneDiagnosis(
            dramatic_context="Krótka scena powitalna",
            dialogue_flow="Pojedyncza kwestia",
            audio_intent_check="Spójne",
        ),
        translations=[LineTranslation(id=1, polish_text="Cześć.", speaker_gender="FEMALE", speaker_name="SpeakerA")],
    )
    payload_text = resp_obj.model_dump_json()

    class _FakeGenAIClient:
        def __init__(self):
            self.models = SimpleNamespace(
                generate_content=lambda **kw: SimpleNamespace(
                    text=payload_text,
                    parsed=resp_obj,
                    usage_metadata=SimpleNamespace(
                        prompt_token_count=200,
                        cached_content_token_count=0,
                        candidates_token_count=20,
                        thoughts_token_count=0,
                    ),
                )
            )
            self.caches = SimpleNamespace(list=lambda: [], delete=lambda **kw: None)

    mock_c = _FakeGenAIClient()

    tr = MultimodalTranslator(api_key="mock_k0", model="gemini-4-hydrogen", enable_verifier=False, use_whisper=False)
    tr.verifier = None
    tr._audit_batch0_context_cache = lambda *a, **kw: None
    tr.client_pool_f1.clients = [mock_c]
    tr.client_pool.clients = [mock_c]
    tr.client = mock_c
    tr.trace_dir = str(tmp_path)
    tr.series_bible = SeriesBible("Synthetic155a", storage_dir=tmp_path)

    cut_calls = {"n": 0}

    def _counting_cuts(*a, **kw):
        cut_calls["n"] += 1
        return []

    monkeypatch.setattr(SceneShotSnapper, "detect_scene_cuts_ffmpeg", staticmethod(_counting_cuts))
    monkeypatch.setattr(SceneShotSnapper, "detect_black_frames_ffmpeg", staticmethod(lambda *a, **kw: []))
    monkeypatch.setattr("translator.get_anime_context", lambda *a, **kw: {})
    monkeypatch.setattr(tr.manga_canon, "get_or_discover_canon", lambda *a, **kw: None)
    monkeypatch.setattr(tr.profiler, "profile_episode", lambda *a, **kw: None)
    monkeypatch.setattr(series_memory, "SeriesBible", lambda *a, **kw: SeriesBible(*a, storage_dir=tmp_path, **kw))
    from sign_detector import VisualSignDetector
    monkeypatch.setattr(VisualSignDetector, "find_subtitle_gaps", staticmethod(lambda *a, **kw: []))

    tr.translate_file(str(ass_in), video_path=str(fake_vid), output_path=str(out_ass))
    assert tr._scene_cuts_attempted is True
    assert cut_calls["n"] == 1


# ==============================================================================
# DOMAIN 2: Scene Walls (Dedup SIGN + Black Fades) & Reference Frame Protection
# ==============================================================================


@pytest.mark.unit
def test_15_5a_dom2_dedup_sign_wall_and_black_fade_reset_vs_short_shot_cut():
    bible = _MiniBible155a(
        {
            "SpeakerA": {"gender": "FEMALE", "has_verified_gender": True, "priority": "P0"},
            "SpeakerB": {"gender": "MALE", "has_verified_gender": True, "priority": "P0"},
            "SpeakerC": {"gender": "FEMALE", "has_verified_gender": True, "priority": "P0"},
        }
    )

    # Full raw_all_entries with a recurring locational SIGN (2000ms) and a short 1-word SFX (600ms)
    ev_sign1 = _make_ev(1000, 3000, "SIGN", "ROYAL HALL", style="top")
    ev_d1 = _make_ev(4000, 6000, "SpeakerB", "We finished the briefing.")
    ev_sign2_dup = _make_ev(6200, 8200, "SIGN", "ROYAL HALL", style="top")  # duplicate removed by dedup!
    ev_sfx_short = _make_ev(9000, 9600, "SFX", "BAM", style="top")
    ev_sfx_dup = _make_ev(11000, 11600, "SFX", "BAM", style="top")  # short 1-word SFX < 1500ms -> NOT a wall
    ev_d2 = _make_ev(7600, 9200, "SpeakerA", "Did you hear that?")  # gap=1600ms from ev_d1, crossed by ev_sign2_dup

    raw_all = [
        (0, ev_sign1, "ROYAL HALL", ""),
        (1, ev_d1, "We finished the briefing.", ""),
        (2, ev_sign2_dup, "ROYAL HALL", ""),
        (3, ev_d2, "Did you hear that?", ""),
        (4, ev_sfx_short, "BAM", ""),
        (5, ev_sfx_dup, "BAM", ""),
    ]
    raw_entries, _, _ = _deduplicate_episode_signs(raw_all)
    kept_ids = {x[0] for x in raw_entries}
    assert 2 not in kept_ids  # duplicate locational sign was removed
    assert 5 not in kept_ids  # duplicate SFX was removed

    dedup_walls = _collect_deduplicated_locational_sign_walls(raw_all, kept_orig_indices=kept_ids)
    assert 6200 in dedup_walls
    assert 11000 not in dedup_walls  # short 1-word SFX < 1500ms excluded!

    # Build unified boundaries combining cuts + black fade + dedup sign wall
    eff_bounds, hard_bounds = _build_effective_scene_boundaries(
        scene_cuts_ms=[25000],
        black_intervals_ms=[(16400, 16900)],
        dedup_sign_wall_ms=dedup_walls,
    )
    assert 6200 in hard_bounds and 6200 in eff_bounds
    assert 16650 in hard_bounds and 16650 in eff_bounds
    assert 25000 in eff_bounds and 25000 not in hard_bounds

    # Scene 1 -> Dedup SIGN wall (gap 1600 ms >= 1200 ms) -> Scene 2 resets addressee!
    e_s1 = _make_ev(4000, 6000, "SpeakerB", "Everything is ready.")
    e_s2 = _make_ev(7600, 9200, "SpeakerA", "Are you coming?")
    # Scene 2 -> Black Fade wall (gap 1500 ms >= 1200 ms) -> Scene 3 resets addressee!
    e_s2b = _make_ev(14000, 16000, "SpeakerB", "Wait right here.")
    e_s3 = _make_ev(17500, 19000, "SpeakerA", "Did you check the gate?")
    # Scene 3 -> Short camera cut only (25000, gap 1600 ms < 2500 ms, NO black fade/sign) -> keeps addressee!
    e_s3b = _make_ev(22000, 24200, "SpeakerB", "It is locked tight.")
    e_s3c = _make_ev(25800, 27200, "SpeakerA", "Are you completely sure?")

    events = [e_s1, e_s2, e_s2b, e_s3, e_s3b, e_s3c]
    SceneDiscourseGraph.build_discourse_topology(
        events,
        series_bible=bible,
        scene_boundaries=eff_bounds,
        hard_scene_boundaries=hard_bounds,
    )
    assert getattr(e_s2, "target_speaker", None) == "UNSPECIFIED"
    assert getattr(e_s2, "target_confidence", 1.0) == 0.0
    assert getattr(e_s3, "target_speaker", None) == "UNSPECIFIED"
    assert getattr(e_s3, "target_confidence", 1.0) == 0.0
    # Short shot cut without black fade or SIGN MUST preserve dyadic addressee inheritance!
    assert getattr(e_s3c, "target_speaker", None) == "SpeakerB"
    assert getattr(e_s3c, "target_confidence", 0.0) >= 0.85

    # Direct unit assertion on _is_scene_cut_or_long_gap
    assert _is_scene_cut_or_long_gap(6000, 7400, scene_boundaries=[6500], hard_scene_boundaries=[]) is False
    assert _is_scene_cut_or_long_gap(6000, 7400, scene_boundaries=[6500], hard_scene_boundaries=[6500]) is True


@pytest.mark.unit
def test_15_5a_dom2_reference_frames_protected_from_sign_starvation():
    # 64-line batch (max_frames_for_batch = 6): first 15 lines are SIGN, followed by scenes with 7000ms and 5000ms gaps
    batch_items = []
    t = 1000
    for i in range(15):
        ev = _make_ev(t, t + 1200, "SIGN", f"BANNER {i}", style="Sign")
        batch_items.append((i, ev, f"BANNER {i}", ""))
        t += 2200
    # Dialogue block 1 (lines 15..34)
    for i in range(15, 35):
        ev = _make_ev(t, t + 1200, "SpeakerA", f"Line {i}")
        batch_items.append((i, ev, f"Line {i}", ""))
        t += 1500
    # Inter-scene gap #1: 7000 ms (largest!)
    t += 7000
    gap1_mid = t + 600
    for i in range(35, 50):
        ev = _make_ev(t, t + 1200, "SpeakerB", f"Line {i}")
        batch_items.append((i, ev, f"Line {i}", ""))
        t += 1500
    # Inter-scene gap #2: 5000 ms
    t += 5000
    for i in range(50, 64):
        ev = _make_ev(t, t + 1200, "SpeakerC", f"Line {i}")
        batch_items.append((i, ev, f"Line {i}", ""))
        t += 1500

    first_mid = (batch_items[0][1].start + batch_items[0][1].end) // 2
    last_mid = (batch_items[-1][1].start + batch_items[-1][1].end) // 2
    sign_end_cutoff = batch_items[14][1].end

    chosen_ts = _select_batch_reference_frame_timestamps(batch_items)
    assert len(chosen_ts) == 6
    assert first_mid in chosen_ts
    assert last_mid in chosen_ts
    assert gap1_mid in chosen_ts  # largest >= 4000ms scene transition prioritized!
    # At least 2 non-start frames lie strictly AFTER all early SIGN lines (gap + end, plus start = >= 3 scenic slots)
    non_sign_region = [ts for ts in chosen_ts if ts > sign_end_cutoff]
    assert len(non_sign_region) >= 2


# ==============================================================================
# DOMAIN 3: Generalized 2P Detection, Contact Sheets, Lookahead & Intra-Turn Drift
# ==============================================================================


@pytest.mark.unit
def test_15_5a_dom3_generalized_en_2p_imperative_and_epithet_detection():
    # Positive: imperatives outside old static list
    for line in [
        "Push it harder!",
        "Destroy the gate!",
        "Shatter that barrier!",
        "Speak up!",
        "Back off!",
        "HeroA, pull back!",
        "Hey, drop the weapon!",
        "Toss it over!",
        "Lean closer!",
        "Freeze still!",
        "Clear out!",
        "Please, pass the map.",
    ]:
        assert _has_en_2p_or_imperative(line) is True, f"Expected True for imperative: {line}"

    # Positive: trailing epithetic / personal vocatives
    for line in [
        "Too slow, idiot!",
        "Nice try, fool.",
        "Not bad, rookie!",
        "Over here, pal!",
        "Watch it, brat!",
        "Right away, captain.",
        "Too late, bastard!",
        "Calm down, old man!",
    ]:
        assert _has_en_2p_or_imperative(line) is True, f"Expected True for epithet vocative: {line}"

    # Negative: 1P/3P declaratives, inflected verbs (-s/-ed/-ing), questions, non-vocative fragments
    for line in [
        "I pushed it.",
        "He broke the door.",
        "She ran away.",
        "They took the key.",
        "We finished it.",
        "Running away solves nothing.",
        "Pushed it too far.",
        "Takes it every day.",
        "In the shadows.",
        "Not this time.",
        "Break it?",
        "Did he drop it?",
        "HeroA broke the door.",
        "He is a good man.",
        "I saw a boy, a girl, and a dog.",
        "Only the brave survive.",
        "Still the same story.",
    ]:
        assert _has_en_2p_or_imperative(line) is False, f"Expected False for non-2P line: {line}"


@pytest.mark.unit
def test_15_5a_dom3_contact_sheet_uncertain_2p_number_and_prompt_index():
    bible = _MiniBible155a(
        {
            "HeroA": {"gender": "MALE"},
            "GuardA": {"gender": "MALE"},
            "GuardB": {"gender": "MALE"},
        }
    )
    tr = MultimodalTranslator.__new__(MultimodalTranslator)
    tr.series_bible = bible
    tr.character_registry = {"HeroA": "mężczyzna", "GuardA": "mężczyzna", "GuardB": "mężczyzna"}
    tr.style_report = None
    tr._active_episode_profile = None
    tr.effective_scene_boundaries = []
    tr.scene_cuts_ms = []

    # Non-mixed male-only group scene (is_mixed_scene=False):
    # - line 1: Guard A (ordinal crowd role) speaks
    # - line 2: HeroA responds after 5000ms gap with 2P line (no confident target) -> is_uncertain_2p_number=True!
    # - line 3: Guard B responds using "We ..."
    batch_events = [
        (10, _make_ev(1000, 2500, "Guard A", "Halt right there!"), "Halt right there!", ""),
        (11, _make_ev(7500, 9000, "HeroA", "Step aside, fools!"), "Step aside, fools!", ""),
        (12, _make_ev(9500, 11000, "Guard B", "We will not let anyone pass."), "We will not let anyone pass.", ""),
    ]
    meta = tr._build_2p_contact_sheet_metadata(batch_events, episode_profile=None)
    assert meta[1]["is_mixed_scene"] is False
    assert meta[1]["is_2p_line"] is True
    assert meta[1]["is_uncertain_2p_number"] is True

    targets = select_2p_contact_sheet_targets(batch_events, line_metadata=meta, max_targets=4)
    assert any(t.local_id == 2 and t.reason == "uncertain_2p_number" for t in targets)

    # Prompt index explicitly instructs both checks: gender (incl. vocatives/epithets) & recipient count
    idx_txt = format_contact_sheet_prompt_index(
        [{"sheet_idx": 1, "tiles": [{"local_id": 2, "speaker": "HeroA"}]}]
    )
    assert "płeć adresata" in idx_txt
    assert "wołaczy i epitetów" in idx_txt
    assert "liczba odbiorców" in idx_txt
    assert ">= 2 osoby" in idx_txt


@pytest.mark.unit
def test_15_5a_dom3_plural_group_lookahead_hint_and_intra_turn_2p_drift():
    bible = _MiniBible155a(
        {
            "HeroA": {"gender": "MALE", "has_verified_gender": True, "priority": "P0"},
            "ThugA": {"gender": "MALE", "has_verified_gender": True, "priority": "P0"},
            "ThugB": {"gender": "MALE", "has_verified_gender": True, "priority": "P0"},
        }
    )

    # 1. >= 2 opposite speakers respond within <= 15s -> plural_group_lookahead_hint=True
    e1 = _make_ev(1000, 2500, "HeroA", "Back off right now!")
    e2 = _make_ev(3200, 4500, "ThugA", "Who do you think you are?")
    e3 = _make_ev(5000, 6200, "ThugB", "Get him!")
    SceneDiscourseGraph.build_discourse_topology([e1, e2, e3], series_bible=bible)
    assert getattr(e1, "plural_group_lookahead_hint", False) is True

    # 2. Immediate opposite response uses collective "We ..." -> plural_group_lookahead_hint=True
    e4 = _make_ev(1000, 2500, "HeroA", "Did you hear my warning?")
    e5 = _make_ev(3000, 4200, "ThugA", "We don't care about warnings.")
    SceneDiscourseGraph.build_discourse_topology([e4, e5], series_bible=bible)
    assert getattr(e4, "plural_group_lookahead_hint", False) is True

    # 3. Negative: hard singular vocative_lock -> False
    e6 = _make_ev(1000, 2500, "HeroA", "ThugA, did you hear me?")
    e7 = _make_ev(3000, 4200, "ThugA", "We heard.")
    e8 = _make_ev(4600, 5800, "ThugB", "Yeah!")
    SceneDiscourseGraph.build_discourse_topology([e6, e7, e8], series_bible=bible)
    assert getattr(e6, "vocative_lock", False) is True
    assert getattr(e6, "plural_group_lookahead_hint", False) is False

    # 4. Negative: hard JP singular pronoun -> False
    e9 = _make_ev(1000, 2500, "HeroA", "Did you hear me?")
    e9.whisper_text = "お前、聞こえたか"
    e10 = _make_ev(3000, 4200, "ThugA", "We heard.")
    SceneDiscourseGraph.build_discourse_topology([e9, e10], series_bible=bible)
    assert getattr(e9, "plural_group_lookahead_hint", False) is False

    # 5. _detect_intra_turn_2p_number_drift positive + negative cases
    drift_items = [
        {"id": 1, "orig_idx": 1, "speaker_name": "HeroA", "start_ms": 1000, "end_ms": 2200, "en": "Get out of here!", "pl": "Wynoście się stąd!"},
        {"id": 2, "orig_idx": 2, "speaker_name": "HeroA", "start_ms": 2600, "end_ms": 3800, "en": "Don't look back!", "pl": "Nie oglądaj się za siebie!"},
    ]
    dmap = _detect_intra_turn_2p_number_drift(drift_items)
    assert dmap == {0: [1], 1: [0]}

    # Negative: gap > 4500ms -> no drift
    gap_items = [
        {"id": 1, "orig_idx": 1, "speaker_name": "HeroA", "start_ms": 1000, "end_ms": 2000, "en": "Leave!", "pl": "Odejdźcie!"},
        {"id": 2, "orig_idx": 2, "speaker_name": "HeroA", "start_ms": 7500, "end_ms": 8500, "en": "Stay!", "pl": "Zostań!"},
    ]
    assert _detect_intra_turn_2p_number_drift(gap_items) == {}

    # Negative: singular personal vocative splits turn -> no drift
    voc_items = [
        {"id": 1, "orig_idx": 1, "speaker_name": "HeroA", "start_ms": 1000, "end_ms": 2000, "en": "Wait here!", "pl": "Zaczekajcie tu!"},
        {"id": 2, "orig_idx": 2, "speaker_name": "HeroA", "start_ms": 2500, "end_ms": 3500, "en": "ThugA, come with me.", "pl": "ThugA, chodź ze mną."},
    ]
    assert _detect_intra_turn_2p_number_drift(voc_items) == {}

    # Negative: locative noun ending in -cie is NOT plural 2P verb
    loc_items = [
        {"id": 1, "orig_idx": 1, "speaker_name": "HeroA", "start_ms": 1000, "end_ms": 2000, "en": "It is quiet in the city.", "pl": "W mieście panuje cisza."},
        {"id": 2, "orig_idx": 2, "speaker_name": "HeroA", "start_ms": 2400, "end_ms": 3500, "en": "Be careful.", "pl": "Uważaj na siebie."},
    ]
    assert _detect_intra_turn_2p_number_drift(loc_items) == {}

    # F2 candidate selector: drift pair gets +200, A1 pair notes, and BOTH bypass batch_cap together
    tr = MultimodalTranslator.__new__(MultimodalTranslator)
    tr._pre_translated_sign_ids = set()
    tr.scene_cuts_ms = []
    many_items: List[Dict[str, Any]] = []
    for k in range(1, 13):
        many_items.append({
            "id": k, "orig_idx": k, "speaker_name": f"Other{k}",
            "start_ms": k * 5000, "end_ms": k * 5000 + 1000,
            "en": "We need to talk about this situation.", "pl": "Musimy porozmawiać o tej sytuacji.",
            "speaker_confidence": 0.70, "target_confidence": 1.0, "ambiguity_note": "check",
        })
    many_items.append({
        "id": 13, "orig_idx": 13, "speaker_name": "HeroA",
        "start_ms": 80000, "end_ms": 81500,
        "en": "Step back now!", "pl": "Cofnijcie się teraz!",
        "speaker_confidence": 1.0, "target_confidence": 1.0,
    })
    many_items.append({
        "id": 14, "orig_idx": 14, "speaker_name": "HeroA",
        "start_ms": 82000, "end_ms": 83500,
        "en": "Drop your weapon!", "pl": "Rzuć broń!",
        "speaker_confidence": 1.0, "target_confidence": 1.0,
    })
    selected = tr._select_hydrogen_phase2_candidates(many_items, total_batches=6, episode_line_cap=48)
    sel_by_id = {it["id"]: it for it in selected}
    assert 13 in sel_by_id and 14 in sel_by_id
    assert "intra_turn_2p_number_drift:+200" in many_items[12]["f2_score_reasons"]
    assert "intra_turn_2p_number_drift:+200" in many_items[13]["f2_score_reasons"]
    assert "[Para spójności z #14:" in sel_by_id[13]["notes"]
    assert "[Para spójności z #13:" in sel_by_id[14]["notes"]
    assert sel_by_id[13]["has_intra_turn_2p_number_drift"] is True
    assert sel_by_id[14]["has_intra_turn_2p_number_drift"] is True

    # 6. F2 notes hint from scene_diagnosis group cue (tgt_conf == 0.0 after gap >= 4000ms) & plural_group_lookahead_hint
    resp_diag = BatchTranslationResponse(
        scene_diagnosis=SceneDiagnosis(
            dramatic_context="Bohater staje naprzeciw grupy napastników na placu.",
            dialogue_flow="Ostrzeżenie skierowane do całej grupy.",
            audio_intent_check="Stanowczy ton.",
        ),
        translations=[
            LineTranslation(id=1, polish_text="Kto tam jest?", speaker_gender="MALE", speaker_name="HeroA"),
            LineTranslation(id=2, polish_text="Cofnij się natychmiast!", speaker_gender="MALE", speaker_name="HeroA"),
        ],
    )
    payload_diag = resp_diag.model_dump_json()
    fake_client_diag = SimpleNamespace(
        models=SimpleNamespace(
            generate_content=lambda **kw: SimpleNamespace(
                text=payload_diag,
                parsed=resp_diag,
                usage_metadata=SimpleNamespace(
                    prompt_token_count=200, cached_content_token_count=0,
                    candidates_token_count=40, thoughts_token_count=0,
                ),
            )
        ),
        caches=SimpleNamespace(list=lambda: [], delete=lambda **kw: None),
    )
    tr_diag = MultimodalTranslator(api_key="mock_k0", model="gemini-4-hydrogen", enable_verifier=False, use_whisper=False)
    tr_diag.client_pool_f1.clients = [fake_client_diag]
    tr_diag.client_pool.clients = [fake_client_diag]
    tr_diag.client = fake_client_diag
    tr_diag.series_bible = bible
    tr_diag._audit_batch0_context_cache = lambda *a, **kw: None
    ev_a = _make_ev(1000, 2200, "HeroA", "Who is there?", target_speaker="UNSPECIFIED", target_confidence=0.0)
    ev_a.plural_group_lookahead_hint = True
    ev_b = _make_ev(7500, 9000, "HeroA", "Back off right now!", target_speaker="UNSPECIFIED", target_confidence=0.0)
    batch_diag = [(0, ev_a, ev_a.text, ""), (1, ev_b, ev_b.text, "")]
    p1_out = tr_diag._process_phase1_only(
        b_idx=0, batch=batch_diag, untranslated_in_batch=batch_diag, batches=[batch_diag],
        video_path=None, is_ass=True, anime_meta={}, episode_profile=None,
        anime_context_str="", episode_profile_str="", series_bible_str="", manga_canon_str="",
        combined_glossary={}, all_user_rules=[], history=[],
        pbar=SimpleNamespace(write=lambda *a, **kw: None, set_postfix_str=lambda *a, **kw: None, update=lambda *a, **kw: None, refresh=lambda *a, **kw: None),
        translated_results={},
    )
    assert "[Weryfikacja liczby 2P:" in p1_out["pass1_items"][0]["notes"]
    assert "[Weryfikacja liczby 2P:" in p1_out["pass1_items"][1]["notes"]


# ==============================================================================
# DOMAIN 4: SSOT Gendered Nouns/Vocatives & Verifier P0 Conflict Enforcement
# ==============================================================================


@pytest.mark.unit
def test_15_5a_dom4_ssot_predicate_nouns_and_vocatives_detection():
    # Ensure avt_linter SSOT contains extended general pairs
    assert ("idiotą", "idiotką") in avt_linter.PREDICATE_NOUNS_INSTRUMENTAL_PAIRS
    assert ("kretynem", "kretynką") in avt_linter.PREDICATE_NOUNS_INSTRUMENTAL_PAIRS
    assert ("głupkiem", "głuptaską") in avt_linter.PREDICATE_NOUNS_INSTRUMENTAL_PAIRS

    # Positive 2P vocative & predicate mismatches
    assert _detect_verified_2p_gender_mismatch_f2("Ty idioto!", "FEMALE") == "idioto"
    assert _detect_verified_2p_gender_mismatch_f2("Uważaj, kretynie!", "FEMALE") == "kretynie"
    assert _detect_verified_2p_gender_mismatch_f2("Idiotko, nie ruszaj się!", "MALE") == "Idiotko"
    assert _detect_verified_2p_gender_mismatch_f2("Jesteś wojownikiem.", "FEMALE") is not None
    assert _detect_verified_2p_gender_mismatch_f2("Jesteś kompletnym idiotą.", "FEMALE") is not None
    assert _detect_verified_2p_gender_mismatch_f2("Jesteś moją przyjaciółką.", "MALE") is not None

    # Positive 1P predicate mismatches
    assert _detect_verified_1p_gender_mismatch_f2("Jestem przyjacielem.", "FEMALE") is not None
    assert _detect_verified_1p_gender_mismatch_f2("Jestem twoim najlepszym wojownikiem.", "FEMALE") is not None
    assert _detect_verified_1p_gender_mismatch_f2("Jestem wojowniczką.", "MALE") is not None

    # Negative: epicene vocatives, quotes, prepositional accompaniment, 3P non-vocative
    assert _detect_verified_2p_gender_mismatch_f2("Ty tchórzu!", "FEMALE") is None
    assert _detect_verified_2p_gender_mismatch_f2("Powiedział: „Ty idioto!”", "FEMALE") is None
    assert _detect_verified_2p_gender_mismatch_f2('Zacytował: "Jesteś wojownikiem."', "FEMALE") is None
    assert _detect_verified_1p_gender_mismatch_f2("Jestem z przyjacielem.", "FEMALE") is None
    assert _detect_verified_2p_gender_mismatch_f2("Mówiłem o kretynie.", "FEMALE") is None
    assert _detect_verified_2p_gender_mismatch_f2("Ta zdrajczyni uciekła.", "MALE") is None

    # _has_polish_2p_sg_gendered_form triggers unverified_2p_gender:+120 in mixed scenes
    assert _has_polish_2p_sg_gendered_form("Ty idioto!") is True
    assert _has_polish_2p_sg_gendered_form("Jesteś wojownikiem.") is True
    assert _has_polish_2p_sg_gendered_form("Ty tchórzu!") is False
    assert _has_polish_2p_sg_gendered_form("Powiedział: „Ty idioto!”") is False

    reasons_unver: List[str] = []
    MultimodalTranslator._score_phase2_editorial_risk(
        {
            "en": "Shut up, idiot!",
            "pl": "Zamknij się, idioto!",
            "is_uncertain_2p_gender": True,
            "speaker_confidence": 1.0,
            "target_confidence": 0.0,
        },
        reasons_out=reasons_unver,
    )
    assert "unverified_2p_gender:+120" in reasons_unver


@pytest.mark.unit
def test_15_5a_dom4_verifier_p0_conflict_directive_blind_draft_and_regression_guard():
    # 1. Selector attaches verified_gender_conflict_flag on verified 2P/1P mismatch
    tr = MultimodalTranslator.__new__(MultimodalTranslator)
    tr._pre_translated_sign_ids = set()
    tr.scene_cuts_ms = []
    sel = tr._select_hydrogen_phase2_candidates([
        {
            "id": 1,
            "orig_idx": 1,
            "en": "You idiot!",
            "pl": "Ty idioto!",
            "speaker_name": "HeroA",
            "speaker_gender": "MALE",
            "speaker_confidence": 1.0,
            "addressee": "kobieta",
            "target_gender": "kobieta",
            "target_confidence": 0.95,
            "telemetry_tag": "[Mówca: HeroA (MASCULINE) | Adresat: LadyB (FEMININE)]",
        },
        {
            "id": 2,
            "orig_idx": 2,
            "en": "I am a friend.",
            "pl": "Jestem przyjacielem.",
            "speaker_name": "LadyB",
            "speaker_gender": "FEMALE",
            "speaker_confidence": 1.0,
            "target_confidence": 1.0,
            "telemetry_tag": "[Mówca: LadyB (FEMININE)]",
        },
    ])
    assert sel[0]["verified_gender_conflict_flag"] == {
        "person": "2P",
        "expected_gender": "FEMALE",
        "offending_token": "idioto",
    }
    assert sel[1]["verified_gender_conflict_flag"]["person"] == "1P"
    assert sel[1]["verified_gender_conflict_flag"]["expected_gender"] == "FEMALE"

    # 2. Verifier emits KONFLIKT RODZAJU (P0), suppresses hipoteza dyskursywna, and disables passive blind_draft message
    dv = DialogueVerifier(client=None)
    prompt_p0 = dv.verify_batch(
        batch_items=[
            {
                "id": 1,
                "en": "You idiot!",
                "pl": "Ty idioto!",
                "addressee": "kobieta",
                "obs13c_target_conf": 0.95,
                "is_blind_draft": True,
                "calque_score": 0.20,
                "verified_gender_conflict_flag": {
                    "person": "2P",
                    "expected_gender": "FEMALE",
                    "offending_token": "idioto",
                },
            }
        ],
        return_prompt=True,
    )
    assert "KONFLIKT RODZAJU (P0)" in prompt_p0
    assert prompt_p0.index("KONFLIKT RODZAJU (P0)") < prompt_p0.index("Adresat: kobieta")
    assert "hipoteza dyskursywna" not in prompt_p0
    assert "zachowaj go bez siłowego przepisywania" not in prompt_p0
    assert "  Szkic PL: Ty idioto!" in prompt_p0

    # Also verify non-gender P0 conflicts (intra_turn_2p_number_drift / tv_register_drift / en_1p_pl_3p) bypass passive blind_draft
    for flag_key in ("has_intra_turn_2p_number_drift", "has_tv_register_drift", "has_en_1p_pl_3p_person_mismatch"):
        p_other = dv.verify_batch(
            batch_items=[
                {
                    "id": 2,
                    "en": "I promise.",
                    "pl": "Obiecują.",
                    "is_blind_draft": True,
                    "calque_score": 0.15,
                    flag_key: True,
                }
            ],
            return_prompt=True,
        )
        assert "zachowaj go bez siłowego przepisywania" not in p_other
        assert "  Szkic PL: Obiecują." in p_other

    # 3. _guard_phase2_regressions NEVER reverts valid F2 P0 fixes (1P/2P gender or 2P number)
    assert _guard_phase2_regressions(
        f1_pl="Byłem w ogrodzie.",
        refined_pl="Byłam w ogrodzie.",
        source_en="I was in the garden.",
        speaker_p0_gender="FEMALE",
    ) == "Byłam w ogrodzie."

    assert _guard_phase2_regressions(
        f1_pl="Byłam w ogrodzie.",
        refined_pl="Byłem w ogrodzie.",
        source_en="I was in the garden.",
        speaker_p0_gender="MALE",
    ) == "Byłem w ogrodzie."

    assert _guard_phase2_regressions(
        f1_pl="Zrobiłeś to dobrze.",
        refined_pl="Zrobiłaś to dobrze.",
        source_en="You did it well.",
        target_p0_gender="FEMALE",
    ) == "Zrobiłaś to dobrze."

    assert _guard_phase2_regressions(
        f1_pl="Zrobiłaś to dobrze.",
        refined_pl="Zrobiłeś to dobrze.",
        source_en="You did it well.",
        target_p0_gender="MALE",
    ) == "Zrobiłeś to dobrze."

    assert _guard_phase2_regressions(
        f1_pl="Zrobiłeś to dobrze.",
        refined_pl="Zrobiliście to dobrze.",
        source_en="You did it well.",
        target_p0_gender="MALE",
        has_intra_turn_2p_number_drift=True,
    ) == "Zrobiliście to dobrze."

    # Still blocks genuine regression flipping a correct P0 gender to the wrong gender!
    assert _guard_phase2_regressions(
        f1_pl="Byłam w ogrodzie.",
        refined_pl="Byłem w ogrodzie.",
        source_en="I was in the garden.",
        speaker_p0_gender="FEMALE",
    ) == "Byłam w ogrodzie."


# ==============================================================================
# DOMAIN 5: Cultural Material Realia Rule in Profiler & Lean Prompts
# ==============================================================================


@pytest.mark.unit
def test_15_5a_dom5_cultural_material_realia_rule_in_profiler_and_lean_prompts():
    key_phrase = "Dla pojęć kultury materialnej (kulinaria, ubiór, przedmioty codziennego użytku)"

    profiler_src = inspect.getsource(profiler_mod.EpisodeProfiler)
    assert key_phrase in profiler_src

    tr_lean = get_translation_system_prompt(keep_honorifics=False, lean=True)
    ver_lean = get_verifier_system_prompt(keep_honorifics=False, lean=True)
    assert key_phrase in tr_lean
    assert key_phrase in ver_lean

    # Zero-literal check: the added active craft rule block must NOT enumerate specific dish names
    for prompt_txt in (tr_lean, ver_lean):
        idx_rule = prompt_txt.index(key_phrase)
        rule_window = prompt_txt[idx_rule : idx_rule + 360].lower()
        for forbidden_dish in ("ramen", "onigiri", "yakisoba", "takoyaki", "okonomiyaki", "tonkatsu", "taiyaki", "sushi"):
            assert forbidden_dish not in rule_window


@pytest.mark.unit
def test_15_5c_vocative_prepositional_about_and_initial_priority():
    import scene_discourse as sd

    fake_bible = SimpleNamespace(
        data={
            "characters": {
                "Bob": {"gender": "MALE", "priority": "P0", "has_verified_gender": True},
                "Anna": {"gender": "FEMALE", "priority": "P0", "has_verified_gender": True},
            },
            "declensions": {},
        }
    )

    # 3rd-person prepositional mentions MUST NOT be classified as addressee vocatives
    for prep_line in (
        "What about Anna?",
        "I am worried about Anna!",
        "That report is of Anna.",
        "This gift is for Anna!",
        "I heard it from Anna!",
        "He went with Anna!",
        "Run after Anna!",
        "They stood against Anna!",
        "You sound just like Anna!",
        "Give the message to Anna!",
    ):
        name, gen = sd._detect_event_vocative(prep_line, series_bible=fake_bible, current_speaker="Marek")
        assert (name, gen) == (None, None), f"Unexpected vocative for prepositional line {prep_line!r}: {(name, gen)}"

    # Explicit initial vocative `<Name>,` has strict priority over any later mention in the same utterance
    for init_line in (
        "Bob, what about Anna!",
        "Bob, run after Anna!",
        "Bob, you sound just like Anna!",
        "Bob, look out—Anna!",
    ):
        name, gen = sd._detect_event_vocative(init_line, series_bible=fake_bible, current_speaker="Marek")
        assert name == "Bob" and gen == "MALE", f"Expected initial vocative Bob for {init_line!r}, got {(name, gen)}"

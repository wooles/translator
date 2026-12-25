# -*- coding: utf-8 -*-
"""
Standard 16.0d regression suite:
1. Inline ASS tag stripping for on-screen signs sent to LLM + F2 sign_truncation_guard
2. EpisodeQualityGate protection for 3-line episode-title and >38 CPL sign layouts
3. Wide bandpass filter_profile in extract_audio_slice + adaptive SpeakerVoiceClassifier F0
4. Calibration of false panic/tremble alerts in AudioProsodyEngine
"""

import inspect
import wave
from pathlib import Path
from typing import Any, Dict, List
from unittest.mock import MagicMock

import numpy as np
import pysubs2
import pytest


def _write_pcm16_wav(path: Path, samples: np.ndarray, sample_rate: int = 16000) -> str:
    clipped = np.clip(samples, -32767, 32767).astype(np.int16)
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(clipped.tobytes())
    return str(path)


# ==============================================================================
# SECTION 1: Inline ASS sign cleanup + F2 sign_truncation_guard + Verifier guard
# ==============================================================================
@pytest.mark.unit
def test_16_0d_clean_sign_inline_ass_for_llm_strips_gradient_tags_and_preserves_contracts():
    from translator import _clean_sign_inline_ass_for_llm, extract_typesetting_tags

    dense_sign = (
        r"T{\3c&H102030&}h{\3c&H203040&}e  {\1c&HFFFFFF&\b1}Strongest  {\blur2}Mage"
        r"\N{\fnSerifTitle\fs64\shad2\bord3}S{\c&HAA0000&}h{\c&HBB0000&}a{\c&HCC0000&}l{\c&HDD0000&}l   Rule"
    )
    cleaned = _clean_sign_inline_ass_for_llm(dense_sign, is_sign=True)
    assert cleaned == r"The Strongest Mage\NShall Rule"
    assert "{" not in cleaned and "}" not in cleaned

    # Dialogues (is_sign=False) must remain completely untouched
    dialog_with_tags = r"To jest {\i1}ważne{\i0} i {\c&HFFFFFF&}szczególne."
    assert _clean_sign_inline_ass_for_llm(dialog_with_tags, is_sign=False) == dialog_with_tags

    # Vector drawings (\p1 / \p2) must remain completely untouched
    vector_sign = r"{\p1\c&H000000&}m 0 0 l 100 0 100 100 0 100{\p0}"
    assert _clean_sign_inline_ass_for_llm(vector_sign, is_sign=True) == vector_sign

    # Plain curly braces without ASS backslash commands must remain untouched
    plain_braces = r"Banner {Note} \N Second Line"
    assert _clean_sign_inline_ass_for_llm(plain_braces, is_sign=True) == plain_braces

    # Tag-free sign remains untouched
    plain_sign = r"Royal Academy\NGrand Hall"
    assert _clean_sign_inline_ass_for_llm(plain_sign, is_sign=True) == plain_sign

    # Backward-compatibility contract (tests/test_standard_14_x_0.py:2154):
    # extract_typesetting_tags() MUST still keep inline override tags in clean_remaining
    pref, rem = extract_typesetting_tags(r"{\an5\pos(400,160)}Akademia Północy \N{\fs80} Marek Nowak")
    assert pref == r"{\an5\pos(400,160)}"
    assert r"{\fs80}" in rem


@pytest.mark.unit
def test_16_0d_prepare_batch_prompt_cleans_inline_sign_tags_and_pins_glossary():
    from translator import MultimodalTranslator, extract_typesetting_tags

    tr = MultimodalTranslator.__new__(MultimodalTranslator)
    tr.tm = None
    tr.character_registry = {}
    tr.series_bible = None
    tr.style_report = None
    tr.scene_cuts_ms = []
    tr.combined_glossary = {"Grand Citadel": "Wielka Cytadela"}
    tr.keep_honorifics = False

    raw_sign = (
        r"{\an8\pos(640,120)}G{\3c&H111111&}r{\3c&H222222&}a{\3c&H333333&}n{\3c&H444444&}d "
        r"{\1c&HFFFFFF&}Citadel\N{\fnTitleFont\fs54}Northern Gate"
    )
    ev = pysubs2.SSAEvent(start=1000, end=5000, style="Sign_Title", name="SIGN", text=raw_sign)
    ts_prefix, clean_text = extract_typesetting_tags(ev.text)
    assert r"{\3c&H111111&}" in clean_text  # extract_typesetting_tags still keeps inline tags

    prompt = tr._prepare_batch_prompt(
        batch_events=[(0, ev, clean_text, ts_prefix)],
        history_context=[],
    )
    assert r"Grand Citadel\NNorthern Gate" in prompt
    assert r"{\3c&H111111&}" not in prompt
    assert r"{\fnTitleFont" not in prompt
    assert "Wielka Cytadela" in prompt


@pytest.mark.unit
def test_16_0d_sign_truncation_guard_scores_escalates_and_verifier_does_not_revert():
    from translator import MultimodalTranslator
    from verifier import DialogueVerifier

    tr = MultimodalTranslator.__new__(MultimodalTranslator)
    tr.combined_glossary = {}
    tr.scene_cuts_ms = []

    en_two_line = r"Episode 12: The Northern Fortress\NWhere the Ancient Oath Was Forged"
    pl_truncated = "Odcinek 12: Twierdza"
    pl_complete = r"Odcinek 12: Północna Twierdza\NGdzie wykuto starożytną przysięgę"

    truncated_item: Dict[str, Any] = {
        "id": 1,
        "orig_idx": 0,
        "is_sign": True,
        "is_song": False,
        "style": "Sign_Title",
        "en": en_two_line,
        "pl": pl_truncated,
        "notes": "",
    }
    score, is_crit, reasons = tr._score_phase2_editorial_risk_detailed(truncated_item)
    assert score >= 180
    assert is_crit is True
    assert any(r == "sign_truncation:+180" for r in reasons), f"Missing sign_truncation:+180 in {reasons}"
    assert truncated_item.get("has_sign_truncation") is True
    assert "[Korekta uciętej planszy (SIGN_TRUNCATION):" in truncated_item["notes"]
    assert "przywróć pełną treść wszystkich wierszy planszy!" in truncated_item["notes"]

    # Complete 2-line translation must NOT trigger sign_truncation
    complete_item: Dict[str, Any] = {
        "id": 2,
        "orig_idx": 1,
        "is_sign": True,
        "is_song": False,
        "style": "Sign_Title",
        "en": en_two_line,
        "pl": pl_complete,
        "notes": "",
    }
    _, _, complete_reasons = tr._score_phase2_editorial_risk_detailed(complete_item)
    assert not any(r.startswith("sign_truncation:") for r in complete_reasons)
    assert not complete_item.get("has_sign_truncation")

    # Negative/edge cases that must NOT trigger sign_truncation
    for neg_case in (
        # Pure numbers
        {"is_sign": True, "is_song": False, "en": r"10000000000000\N20000000000000", "pl": "100"},
        # Short EN (< 25 alnum chars)
        {"is_sign": True, "is_song": False, "en": r"Act I\NPart Two", "pl": "Akt I"},
        # Vector drawing
        {"is_sign": True, "is_song": False, "en": r"{\p1}m 0 0 l 100 0 100 100\Nm 0 0 l 50 50 100 0", "pl": "x"},
        # Song
        {"is_sign": True, "is_song": True, "en": en_two_line, "pl": pl_truncated},
        # STAFF_METADATA
        {"is_sign": True, "is_song": False, "event_role": "STAFF_METADATA", "en": en_two_line, "pl": pl_truncated},
        {"is_sign": True, "is_song": False, "style": "ED_Credits", "en": en_two_line, "pl": pl_truncated},
        # Regular dialogue (not a sign)
        {"is_sign": False, "is_song": False, "en": en_two_line, "pl": pl_truncated},
    ):
        _, _, neg_reasons = tr._score_phase2_editorial_risk_detailed(dict(neg_case))
        assert not any(r.startswith("sign_truncation:") for r in neg_reasons), f"Unexpected trigger for {neg_case}"

    # Guaranteed F2 selection even in a large batch with high-scoring dialogue filler
    filler_items: List[Dict[str, Any]] = []
    for i in range(1, 16):
        filler_items.append({
            "id": i,
            "orig_idx": i - 1,
            "is_sign": False,
            "is_song": False,
            "is_blind_draft": True,
            "calque_score": 0.70,
            "en": "We need to talk about the mission right now before dawn breaks.",
            "pl": "Musimy porozmawiać o misji teraz, zanim nastanie świt.",
            "notes": "",
        })
    trunc_in_batch = {
        "id": 16,
        "orig_idx": 15,
        "is_sign": True,
        "is_song": False,
        "style": "Sign_Title",
        "en": en_two_line,
        "pl": pl_truncated,
        "notes": "",
    }
    filler_items.append(trunc_in_batch)
    selected = tr._select_hydrogen_phase2_candidates(filler_items, total_batches=8, episode_line_cap=64)
    sel_by_id = {it["id"]: it for it in selected}
    assert 16 in sel_by_id, "Truncated sign must bypass batch_cap and enter F2"
    assert sel_by_id[16].get("has_sign_truncation") is True
    assert any(r.startswith("sign_truncation:") for r in (sel_by_id[16].get("f2_score_reasons") or []))

    # Verifier regression guard must NOT revert restored multi-line sign content
    guarded = DialogueVerifier._guard_phase2_regressions(
        f1_pl="Odcinek 12: Byłem w twierdzy",
        refined_pl=r"Odcinek 12: Północna Twierdza\NGdzie wykuto starożytną przysięgę",
        source_en=en_two_line,
        speaker_p0_gender="MALE",
        has_sign_truncation=True,
    )
    assert guarded == r"Odcinek 12: Północna Twierdza\NGdzie wykuto starożytną przysięgę"


# ==============================================================================
# SECTION 2: EpisodeQualityGate protection for ep title & >38 CPL 3-line signs
# ==============================================================================
@pytest.mark.unit
def test_16_0d_normalize_ass_tags_preserves_ep_title_and_long_3line_signs():
    from avt_linter import EpisodeQualityGate

    # 1. 3-line episode title must remain in 3 readable lines
    ep_title = r"{\an8}Odcinek 12\NChłopiec, najsilniejszy mag świata,\Nsprawia, że świat wstrzymuje oddech"
    out_ep = EpisodeQualityGate.normalize_ass_tags_and_sign_layout(ep_title, is_sign=True)
    assert out_ep == ep_title
    assert len(out_ep.split(r"\N")) == 3

    # 2. Short episode/chapter/part headers must also stay in 3 lines even if p0+p1 <= 38
    for hdr_sign in (
        r"{\an8}Odcinek 5\NKrótki tytuł\NDruga część",
        r"{\an8}Chapter IV\NShort Title\NSecond Line",
        r"{\an8}Rozdział 3\NPoczątek drogi\NDalszy ciąg",
        r"{\an8}Akt II\NWielka próba\NFinał",
        r"{\an8}Część 1\NProlog\NWprowadzenie",
    ):
        assert EpisodeQualityGate.normalize_ass_tags_and_sign_layout(hdr_sign, is_sign=True) == hdr_sign

    # 3. Non-header 3-line sign whose merged p0 + " " + p1 exceeds 38 chars must NOT collapse
    long_sign = r"{\an8}Królestwo Północnych Szczytów\NWielka Rada Starego Przymierza\NProklamacja"
    out_long = EpisodeQualityGate.normalize_ass_tags_and_sign_layout(long_sign, is_sign=True)
    assert out_long == long_sign
    assert len(out_long.split(r"\N")) == 3

    # 4. Backward-compatibility contract (test_system.py:18749): short colon header (28 <= 38 chars) still collapses
    short_colon = r"{\an8}Tytuł części:\NCzęść pierwsza\NCzęść druga"
    assert (
        EpisodeQualityGate.normalize_ass_tags_and_sign_layout(short_colon, is_sign=True)
        == r"{\an8}Tytuł części: Część pierwsza\NCzęść druga"
    )


# ==============================================================================
# SECTION 3: extract_audio_slice filter_profile + adaptive F0 speaker diarizer
# ==============================================================================
@pytest.mark.unit
def test_16_0d_extract_audio_slice_filter_profiles_and_source_contract(monkeypatch, tmp_path: Path):
    import extract as extract_mod

    # Backward-compatibility contract (test_system.py:6273)
    src = inspect.getsource(extract_mod.extract_audio_slice)
    assert "highpass=f=160,lowpass=f=3800" in src

    captured_cmds: List[List[str]] = []

    def _fake_run(cmd, **kwargs):
        captured_cmds.append(list(cmd))
        return MagicMock(returncode=0)

    monkeypatch.setattr(extract_mod, "get_video_streams_info", lambda p: {"streams": []})
    monkeypatch.setattr(extract_mod.subprocess, "run", _fake_run)

    out_speech = tmp_path / "speech.wav"
    extract_mod.extract_audio_slice("dummy.mkv", 1000, 3000, output_path=str(out_speech))
    assert "-af" in captured_cmds[-1]
    af_idx = captured_cmds[-1].index("-af")
    assert captured_cmds[-1][af_idx + 1] == "highpass=f=160,lowpass=f=3800"

    out_speech_explicit = tmp_path / "speech2.wav"
    extract_mod.extract_audio_slice("dummy.mkv", 1000, 3000, output_path=str(out_speech_explicit), filter_profile="speech")
    af_idx2 = captured_cmds[-1].index("-af")
    assert captured_cmds[-1][af_idx2 + 1] == "highpass=f=160,lowpass=f=3800"

    out_wide = tmp_path / "wide.wav"
    extract_mod.extract_audio_slice("dummy.mkv", 1000, 3000, output_path=str(out_wide), filter_profile="wide")
    af_idx3 = captured_cmds[-1].index("-af")
    assert captured_cmds[-1][af_idx3 + 1] == "highpass=f=75,lowpass=f=3800"


@pytest.mark.unit
def test_16_0d_speaker_diarizer_adaptive_min_frames_recovers_short_male_f0_and_keeps_safety():
    from speaker_diarizer import SpeakerVoiceClassifier

    sr = 16000
    # Short 0.8 s clean male voice at 115 Hz (with short leading/trailing silence leaving ~18 voiced frames)
    n_total = int(sr * 0.8)
    t_voice = np.linspace(0, 0.35, int(sr * 0.35), endpoint=False)
    male_115 = np.zeros(n_total, dtype=np.float32)
    start_i = int(sr * 0.2)
    male_115[start_i : start_i + len(t_voice)] = (np.sin(2 * np.pi * 115.0 * t_voice) * 15000.0).astype(np.float32)

    f0_short_male = SpeakerVoiceClassifier.estimate_pitch_f0(male_115, sample_rate=sr)
    assert f0_short_male is not None and 105.0 <= f0_short_male <= 125.0, (
        f"Expected short 0.8s male 115Hz F0 in [105, 125], got {f0_short_male}"
    )

    # White noise at 0.8 s must still be rejected (None)
    rng = np.random.default_rng(1604)
    white_08 = rng.normal(0.0, 5000.0, n_total).astype(np.float32)
    assert SpeakerVoiceClassifier.estimate_pitch_f0(white_08, sample_rate=sr) is None

    # Female 240 Hz voice + strong 85 Hz BGM bass at 1.0 s must still NOT misclassify as male <= 135 Hz
    t1 = np.linspace(0, 1.0, sr, endpoint=False)
    bgm_mix = (
        np.sin(2 * np.pi * 240.0 * t1) * 12000.0
        + np.sin(2 * np.pi * 85.0 * t1) * 6000.0
        + rng.normal(0.0, 1500.0, sr)
    ).astype(np.float32)
    f0_mix = SpeakerVoiceClassifier.estimate_pitch_f0(bgm_mix, sample_rate=sr)
    assert f0_mix is None or f0_mix > 135.0


@pytest.mark.unit
def test_16_0d_speaker_diarizer_adaptive_min_frames_thresholds(monkeypatch):
    from profiler import EpistemicAudioTriangulator
    from speaker_diarizer import SpeakerVoiceClassifier

    seen_calls: List[tuple] = []

    def _spy_pyin(cls, clip, sample_rate=16000, sr=None, min_voiced_frames=25, allow_bgm_fallback=False, **kwargs):
        seen_calls.append((min_voiced_frames, allow_bgm_fallback))
        return 120.0

    monkeypatch.setattr(EpistemicAudioTriangulator, "estimate_f0_pyin", classmethod(_spy_pyin))

    sr = 16000
    for dur_s, expected_min in ((0.8, 12), (1.6, 16), (2.8, 20)):
        t = np.linspace(0, dur_s, int(sr * dur_s), endpoint=False)
        sig = (np.sin(2 * np.pi * 120.0 * t) * 10000.0).astype(np.float32)
        seen_calls.clear()
        assert SpeakerVoiceClassifier.estimate_pitch_f0(sig, sample_rate=sr) == 120.0
        assert seen_calls == [(expected_min, True)], f"dur={dur_s}s expected {(expected_min, True)}, got {seen_calls}"


# ==============================================================================
# SECTION 4: Calibration of false panic alerts in AudioProsodyEngine
# ==============================================================================
@pytest.mark.unit
def test_16_0d_prosody_analyze_scene_calibrates_false_tremble_emission(tmp_path: Path):
    from prosody_engine import AudioProsodyEngine

    sr = 16000
    # 1. Moderate variance ~0.96 (16 active / 15 silent chunks out of 31 -> CV = sqrt(15/16) ≈ 0.968)
    #    Exceeds old 0.90 threshold, stays below new 1.15 threshold -> MUST NOT emit tremble.
    win = 800  # 50 ms
    t_win = np.linspace(0, 0.05, win, endpoint=False)
    tone_8000 = np.sin(2 * np.pi * 300.0 * t_win) * 8000.0
    zero_win = np.zeros(win, dtype=np.float64)

    mod_chunks = [tone_8000 if i % 2 == 0 else zero_win for i in range(31)]  # 1.55s, 16 active / 15 silent
    mod_audio = np.concatenate(mod_chunks).astype(np.float32)
    ce_mod = [float(np.sqrt(np.mean(c ** 2))) for c in mod_chunks]
    estd_mod = float(np.std(ce_mod) / (float(np.mean(ce_mod)) + 1e-5))
    assert 0.90 < estd_mod < 1.15, f"Sanity check failed: energy_std={estd_mod:.3f}"

    wav_mod = _write_pcm16_wav(tmp_path / "mod_var.wav", mod_audio, sr)
    ev_mod = pysubs2.SSAEvent(start=0, end=1550, text="Hold on! I'll help you!")
    tags_mod = AudioProsodyEngine.analyze_scene_prosody(wav_mod, batch_start_ms=0, events=[(1, ev_mod)])
    assert "emocjonalne drżenie głosu / płacz" not in tags_mod.get(1, ""), (
        f"False tremble tag emitted for moderate energy_std={estd_mod:.3f}: {tags_mod}"
    )

    # 2. Short clip (< 1.2 s) even with high variance must NOT emit tremble
    short_chunks = [tone_8000 if i in (2, 10) else zero_win for i in range(16)]  # 0.8 s
    short_audio = np.concatenate(short_chunks).astype(np.float32)
    wav_short = _write_pcm16_wav(tmp_path / "short_var.wav", short_audio, sr)
    ev_short = pysubs2.SSAEvent(start=0, end=800, text="Hey!")
    tags_short = AudioProsodyEngine.analyze_scene_prosody(wav_short, batch_start_ms=0, events=[(1, ev_short)])
    assert "emocjonalne drżenie głosu / płacz" not in tags_short.get(1, "")

    # 3. Genuine high-variance (>= 1.2s, >= 12 chunks, CV > 1.15, dbfs > -32, non-shout) STILL emits tremble
    #    6 active bursts of amp=10000 out of 30 chunks -> CV = sqrt(24/6) = 2.0 > 1.15, dbfs ≈ -20.3 (not shout)
    tone_10000 = np.sin(2 * np.pi * 300.0 * t_win) * 10000.0
    sob_chunks = [tone_10000 if i in (2, 7, 12, 17, 22, 27) else zero_win for i in range(30)]  # 1.5 s
    sob_audio = np.concatenate(sob_chunks).astype(np.float32)
    ce_sob = [float(np.sqrt(np.mean(c ** 2))) for c in sob_chunks]
    estd_sob = float(np.std(ce_sob) / (float(np.mean(ce_sob)) + 1e-5))
    assert estd_sob > 1.15
    wav_sob = _write_pcm16_wav(tmp_path / "sob_var.wav", sob_audio, sr)
    ev_sob = pysubs2.SSAEvent(start=0, end=1500, text="No... please...")
    tags_sob = AudioProsodyEngine.analyze_scene_prosody(wav_sob, batch_start_ms=0, events=[(1, ev_sob)])
    assert "emocjonalne drżenie głosu / płacz" in tags_sob.get(1, ""), (
        f"Expected tremble tag for genuine high-variance sobbing (energy_std={estd_sob:.3f}), got {tags_sob}"
    )


@pytest.mark.unit
def test_16_0d_detect_emotional_breakdown_suppresses_calm_whisper_and_keeps_true_panic():
    from prosody_engine import AudioProsodyEngine

    tremble_tag = "emocjonalne drżenie głosu / płacz"

    # Neutral fillers & calm/combat utterances with tremble-only cue must NOT escalate to hysteria
    for calm_jp in (
        "はい",
        "うん",
        "ああ",
        "はい。",
        "次の作戦に移るぞ",
        "こちらへ向かってくれ",
        "準備は整っています",
        "hai, sou desu",
    ):
        assert (
            AudioProsodyEngine.detect_emotional_breakdown(prosody_tag=tremble_tag, whisper_text=calm_jp) is None
        ), f"Expected None for calm whisper={calm_jp!r} with tremble-only cue"

    # True panic & backward-compatibility contracts MUST still trigger PRYMAT AFEKTU
    alert_cry = AudioProsodyEngine.detect_emotional_breakdown(
        prosody_tag=tremble_tag,
        whisper_text="sonna... tasukete",
    )
    assert alert_cry is not None
    assert "PRYMAT AFEKTU" in alert_cry
    assert "UCHYLA SIĘ statyczny profil chłodu z Series Bible" in alert_cry

    alert_panic = AudioProsodyEngine.detect_emotional_breakdown(
        prosody_tag="cichy szept / monolog wewnętrzny",
        whisper_text="h-hii... kowai...",
    )
    assert alert_panic is not None and "PRYMAT AFEKTU" in alert_panic

    # Empty whisper_text with explicit tremble tag preserves backward compatibility
    alert_empty = AudioProsodyEngine.detect_emotional_breakdown(
        prosody_tag=tremble_tag,
        whisper_text="",
    )
    assert alert_empty is not None and "PRYMAT AFEKTU" in alert_empty

    # Affective cue + broken punctuation with tremble tag still escalates
    alert_affective = AudioProsodyEngine.detect_emotional_breakdown(
        prosody_tag=tremble_tag,
        whisper_text="待って…泣かないで",
    )
    assert alert_affective is not None and "PRYMAT AFEKTU" in alert_affective


@pytest.mark.unit
def test_16_0d_verifier_list_wrapper_and_translator_wide_filter_wiring():
    import translator as tr_mod
    from verifier import _guard_phase2_regressions

    # List-mode wrapper forwards has_sign_truncation and preserves restored multi-line sign
    wrapped = _guard_phase2_regressions([
        {
            "curr_f1": "Odcinek 12: Twierdza",
            "curr_f2": "Odcinek 12: Północna Twierdza\nGdzie wykuto starożytną przysięgę",
            "curr_en": r"Episode 12: The Northern Fortress\NWhere the Ancient Oath Was Forged",
            "has_sign_truncation": True,
        }
    ])
    assert wrapped[0]["refined_pl"] == r"Odcinek 12: Północna Twierdza\NGdzie wykuto starożytną przysięgę"

    # translator.py invokes extract_audio_slice with filter_profile="wide" and TypeError fallback
    src_tr = inspect.getsource(tr_mod.MultimodalTranslator)
    assert 'filter_profile="wide"' in src_tr


# ==============================================================================
# SECTION 5 (Standard 16.0d-1): Single-pass BGM F0 fallback & contour gates
# ==============================================================================
@pytest.mark.unit
def test_16_0d1_bgm_fallback_recovers_male_125hz_over_bgm_and_preserves_safety():
    import librosa
    from profiler import EpistemicAudioTriangulator
    from speaker_diarizer import SpeakerVoiceClassifier

    sr = 16000
    t = np.linspace(0, 1.5, int(sr * 1.5), endpoint=False)
    rng = np.random.default_rng(16041)

    # Synthetic 125 Hz male voice with harmonic + moderate BGM/noise where voiced_prob falls in [0.25, 0.50]
    voice_125_bgm = (
        np.sin(2 * np.pi * 125.0 * t) * 10000.0
        + np.sin(2 * np.pi * 250.0 * t) * 4000.0
        + np.sin(2 * np.pi * 500.0 * t) * 2000.0
        + rng.normal(0.0, 1500.0, len(t))
    ).astype(np.float32)

    # Sanity-check real librosa.pyin falls into the target BGM regime (0 frames >= 0.60, voiced_prob in 0.25-0.55)
    y_norm = voice_125_bgm / float(np.max(np.abs(voice_125_bgm)))
    f0_raw, vf_raw, vp_raw = librosa.pyin(y_norm, fmin=60, fmax=400, sr=sr, frame_length=1024)
    m60 = (vf_raw == True) & ~np.isnan(f0_raw) & (vp_raw >= 0.60)
    m20 = (vf_raw == True) & ~np.isnan(f0_raw) & (vp_raw >= 0.20)
    assert int(m60.sum()) < 16
    assert int(m20.sum()) >= 16
    assert 0.25 <= float(np.median(vp_raw[m20])) <= 0.55

    # Default allow_bgm_fallback=False keeps strict 0.60 gate -> returns None
    assert (
        EpistemicAudioTriangulator.estimate_f0_pyin(
            voice_125_bgm,
            sample_rate=sr,
            min_voiced_frames=16,
            allow_bgm_fallback=False,
        )
        is None
    )

    # SpeakerVoiceClassifier passes allow_bgm_fallback=True -> recovers 115..135 Hz
    f0_bgm_male = SpeakerVoiceClassifier.estimate_pitch_f0(voice_125_bgm, sample_rate=sr)
    assert f0_bgm_male is not None and 115.0 <= f0_bgm_male <= 135.0, (
        f"Expected 125 Hz male voice over BGM in [115, 135], got {f0_bgm_male}"
    )

    # Safety guards: white noise, chirp (80-380 Hz), and 240 Hz + 85 Hz BGM must NEVER yield false male F0 <= 135 Hz
    t1 = np.linspace(0, 1.0, sr, endpoint=False)
    rng_s = np.random.default_rng(1225)

    white_noise = rng_s.normal(0.0, 5000.0, sr).astype(np.float32)
    assert SpeakerVoiceClassifier.estimate_pitch_f0(white_noise, sample_rate=sr) is None

    chirp = (
        np.sin(2 * np.pi * (80.0 + 300.0 * t1) * t1) * 8000.0
        + rng_s.normal(0.0, 3000.0, sr)
    ).astype(np.float32)
    f0_chirp = SpeakerVoiceClassifier.estimate_pitch_f0(chirp, sample_rate=sr)
    assert f0_chirp is None or f0_chirp > 135.0

    bgm_240_85 = (
        np.sin(2 * np.pi * 240.0 * t1) * 12000.0
        + np.sin(2 * np.pi * 85.0 * t1) * 6000.0
        + rng_s.normal(0.0, 1500.0, sr)
    ).astype(np.float32)
    f0_bgm_240_85 = SpeakerVoiceClassifier.estimate_pitch_f0(bgm_240_85, sample_rate=sr)
    assert f0_bgm_240_85 is None or f0_bgm_240_85 > 135.0, (
        f"False low F0 on 240 Hz + 85 Hz BGM: {f0_bgm_240_85}"
    )


@pytest.mark.unit
def test_16_0d1_bgm_fallback_single_pass_and_four_stability_gates(monkeypatch):
    import librosa
    from profiler import EpistemicAudioTriangulator

    sr = 16000
    t = np.linspace(0, 1.0, sr, endpoint=False)
    clip_125 = (np.sin(2 * np.pi * 125.0 * t) * 10000.0).astype(np.float32)
    pyin_calls = [0]

    def _run_with_mock(f0_vals, prob_vals, allow_fallback=True, min_frames=16):
        pyin_calls[0] = 0
        vf = np.ones(len(f0_vals), dtype=bool)
        f0 = np.array(f0_vals, dtype=np.float32)
        vp = np.array(prob_vals, dtype=np.float32)

        def _fake_pyin(*args, **kwargs):
            pyin_calls[0] += 1
            return f0, vf, vp

        monkeypatch.setattr(librosa, "pyin", _fake_pyin)
        res = EpistemicAudioTriangulator.estimate_f0_pyin(
            clip_125,
            sample_rate=sr,
            min_voiced_frames=min_frames,
            allow_bgm_fallback=allow_fallback,
        )
        assert pyin_calls[0] == 1, f"librosa.pyin must run exactly once, ran {pyin_calls[0]} times"
        return res

    # Valid BGM fallback: 20 frames around 125 Hz, prob 0.25..0.40, tight std & IQR -> ACCEPTED (single pass)
    stable_f0 = [122.0 + (i % 6) for i in range(20)]
    stable_vp = [0.25] * 15 + [0.40] * 5
    res_ok = _run_with_mock(stable_f0, stable_vp, allow_fallback=True, min_frames=16)
    assert res_ok is not None and 120.0 <= res_ok <= 130.0

    # Same frames with allow_bgm_fallback=False -> REJECTED (preserves 0.60 threshold)
    assert _run_with_mock(stable_f0, stable_vp, allow_fallback=False, min_frames=16) is None

    # Gate 1 fail: fewer than min_voiced_frames
    assert _run_with_mock(stable_f0[:12], stable_vp[:12], allow_fallback=True, min_frames=16) is None

    # Gate 2 fail: max(voiced_prob) < 0.30
    assert _run_with_mock(stable_f0, [0.25] * 20, allow_fallback=True, min_frames=16) is None

    # Gate 3 fail: iqr / median > 0.25 (e.g. half at 90 Hz, half at 130 Hz -> med=110, iqr=40, iqr/med=0.36 > 0.25)
    wide_iqr_f0 = [90.0] * 10 + [130.0] * 10
    assert _run_with_mock(wide_iqr_f0, stable_vp, allow_fallback=True, min_frames=16) is None

    # Gate 4 fail: std > 28.0 Hz (even if IQR is small: 16 frames at 125 Hz + 4 spikes at 290 Hz -> std ~ 66 Hz > 28)
    high_std_f0 = [125.0] * 16 + [290.0] * 4
    assert _run_with_mock(high_std_f0, stable_vp, allow_fallback=True, min_frames=16) is None


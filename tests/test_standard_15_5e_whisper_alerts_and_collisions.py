# -*- coding: utf-8 -*-
"""
Standard 15.5e regression tests:
1. Elimination of profile_line_alerts cross-batch leak by local idx (translator.py).
2. Kotoba-Whisper coverage & timing alignment:
   - no initial_prompt passed to kotoba/distil models (still passed to large-v3-turbo),
   - <= 28s natural sub-window chunking for long >35s PCM16 arrays on kotoba/distil,
   - single pass on <=35s WAVs and non-kotoba models,
   - actual_wav_start_ms = max(0, batch_start - 200) alignment in translator.py.
3. Stripping spurious outer parens/brackets on aligned on-screen signs (is_sign=True + \\an7/8/9).
4. Preventing double {\\an8} on 3-line cascading temporal collisions in EpisodeQualityGate.
"""

import inspect
import re
import types
import wave
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Dict, List, Tuple

import numpy as np
import pysubs2
import pytest


def _write_pcm16_wav_with_time_encoding(path: Path, duration_sec: float, sample_rate: int = 16000) -> Path:
    """
    Writes a valid 16 kHz mono 16-bit PCM WAV where every sample encodes its
    10ms time bin (t_ms // 10) as int16 so tests can verify exact slice offsets.
    """
    n_samples = int(round(duration_sec * sample_rate))
    sample_idx = np.arange(n_samples, dtype=np.int64)
    # Encode millisecond // 10 (fits int16 safely up to 327 seconds)
    encoded = np.clip((sample_idx * 100) // sample_rate, 0, 32767).astype("<i2")
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(encoded.tobytes())
    return path


def _write_silent_pcm16_wav(path: Path, duration_sec: float = 2.0, sample_rate: int = 16000) -> Path:
    n_samples = int(round(duration_sec * sample_rate))
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(np.zeros(n_samples, dtype="<i2").tobytes())
    return path


class _DummyPbar:
    def write(self, *args, **kwargs):
        pass

    def set_postfix_str(self, *args, **kwargs):
        pass


# =============================================================================
# 1. Eliminacja wycieku profile_line_alerts między paczkami
# =============================================================================

@pytest.mark.unit
def test_15_5e_sec1_profile_line_alerts_no_cross_batch_local_idx_leak(tmp_path: Path, monkeypatch):
    import translator as tr_mod
    from translator import MultimodalTranslator, BatchTranslationResponse, SceneDiagnosis, LineTranslation

    # Source guard: no local `.get(idx)` fallback on profile_line_alerts anywhere in translator.py
    src = Path(tr_mod.__file__).read_text(encoding="utf-8")
    assert ".get(original_idx) or getattr(self, \"profile_line_alerts\", {}).get(idx)" not in src
    assert ".get(orig_idx) or getattr(self, \"profile_line_alerts\", {}).get(idx)" not in src

    tr = MultimodalTranslator(api_key="mock_k0", model="gemini-4-hydrogen", enable_verifier=False)
    tr.enable_vision = False
    tr.enable_semantic_review = False
    tr.keep_honorifics = False
    tr.whisper = None
    tr.series_bible = None
    tr.character_registry = {"PostacAlfa": "kobieta (P0)", "PostacBeta": "mężczyzna (P0)"}
    tr.episode_scene_genders = {}
    tr.episode_scene_polylogues = {}
    tr.episode_scene_sequences = []
    tr.scene_is_female_only = False
    tr.scene_has_male = True
    tr.pipeline_logger = None
    tr.style_report = None
    tr.scene_cuts_ms = []
    tr.black_intervals_ms = []
    tr.effective_scene_boundaries_ms = []

    alert_tag = "[TELEMETRIA: pułapka_profilera: UnikalnaPulapkaLinia3 | wskazówka: Uzyj formy bezosobowej]"
    tr.profile_line_alerts = {3: [alert_tag]}

    captured_prompts: List[str] = []

    def _fake_call_gemini(contents, schema_class=None, batch_idx=0, **kwargs):
        tr._thread_local.last_batch_token_usage = {"cached": 500, "prompt": 600, "output": 80}
        prompt_joined = "\n".join(str(c) for c in (contents if isinstance(contents, list) else [contents]))
        captured_prompts.append(prompt_joined)
        return BatchTranslationResponse(
            scene_diagnosis=SceneDiagnosis(
                dramatic_context="Syntetyczna scena",
                dialogue_flow="Dwóch rozmówców",
                audio_intent_check="OK",
                dominant_tone="Neutralny",
            ),
            translations=[
                LineTranslation(id=1, polish_text="Pierwsza kwestia.", speaker_gender="FEMALE", speaker_name="PostacAlfa"),
                LineTranslation(id=2, polish_text="Druga kwestia.", speaker_gender="MALE", speaker_name="PostacBeta"),
                LineTranslation(id=3, polish_text="Trzecia kwestia.", speaker_gender="FEMALE", speaker_name="PostacAlfa"),
                LineTranslation(id=4, polish_text="Czwarta kwestia.", speaker_gender="MALE", speaker_name="PostacBeta"),
            ],
        )

    tr._call_gemini_with_retry = _fake_call_gemini

    ep_profile = SimpleNamespace(
        characters=[],
        danger_lines_prescan=[],
        character_catchphrases=[],
        puns_and_wordplays=[],
        character_dossiers=[],
        dramatic_sequences=[],
        relationship_pivots=[],
        setting_and_era="Współczesność",
    )

    def _mk_batch(start_orig_idx: int):
        out = []
        for local_i in range(4):
            g_idx = start_orig_idx + local_i
            spk = "PostacAlfa" if local_i % 2 == 0 else "PostacBeta"
            ev = pysubs2.SSAEvent(
                start=(g_idx * 2500) + 1000,
                end=(g_idx * 2500) + 2800,
                name=spk,
                style="Default",
                text=f"Line number {g_idx} spoken clearly.",
            )
            out.append((g_idx, ev, ev.text, ""))
        return out

    batch_0 = _mk_batch(0)     # orig_idx: 0, 1, 2, 3 (idx=3 -> orig_idx=3)
    batch_3 = _mk_batch(189)   # orig_idx: 189, 190, 191, 192 (idx=3 -> orig_idx=192)

    p1_b0 = tr._process_phase1_only(
        b_idx=0,
        batch=batch_0,
        untranslated_in_batch=batch_0,
        batches=[batch_0, batch_3],
        video_path=None,
        is_ass=True,
        anime_meta=None,
        episode_profile=ep_profile,
        anime_context_str="",
        episode_profile_str="",
        series_bible_str="",
        manga_canon_str="",
        combined_glossary={},
        all_user_rules=[],
        translated_results={},
        history=[],
        pbar=_DummyPbar(),
    )
    p1_b3 = tr._process_phase1_only(
        b_idx=3,
        batch=batch_3,
        untranslated_in_batch=batch_3,
        batches=[batch_0, batch_3],
        video_path=None,
        is_ass=True,
        anime_meta=None,
        episode_profile=ep_profile,
        anime_context_str="",
        episode_profile_str="",
        series_bible_str="",
        manga_canon_str="",
        combined_glossary={},
        all_user_rules=[],
        translated_results={},
        history=[],
        pbar=_DummyPbar(),
    )

    # Batch 0: alert MUST appear ONLY on orig_idx=3 (index 3), both in F1 prompt and F2 notes
    assert "UnikalnaPulapkaLinia3" in captured_prompts[0]
    assert "UnikalnaPulapkaLinia3" in p1_b0["pass1_items"][3]["notes"]
    for other_i in (0, 1, 2):
        assert "UnikalnaPulapkaLinia3" not in p1_b0["pass1_items"][other_i]["notes"]

    # Batch 3: orig_idx=192 has local idx=3 — alert from orig_idx=3 MUST NOT leak here!
    assert "UnikalnaPulapkaLinia3" not in captured_prompts[1]
    for item in p1_b3["pass1_items"]:
        assert "UnikalnaPulapkaLinia3" not in item["notes"]


# =============================================================================
# 2. Kotoba-Whisper: initial_prompt, <= 28s sub-chunking & 200ms alignment
# =============================================================================

@pytest.mark.unit
def test_15_5e_sec2_whisper_initial_prompt_suppressed_only_for_kotoba_and_distil(tmp_path: Path, monkeypatch):
    import whisper_engine
    from whisper_engine import JapaneseWhisperEngine

    # Signature compatibility required by test_system.py:592
    sig = inspect.signature(JapaneseWhisperEngine.transcribe_batch_scene)
    assert "initial_prompt" in sig.parameters

    wav_short = _write_silent_pcm16_wav(tmp_path / "short_10s.wav", duration_sec=10.0)
    ev = pysubs2.SSAEvent(start=1000, end=3000, text="Hello")
    monkeypatch.setattr(whisper_engine, "FASTER_WHISPER_AVAILABLE", True)

    # 1. Kotoba & Distil MUST NOT pass initial_prompt to model.transcribe
    for model_name in ("kotoba-tech/kotoba-whisper-v2.0-faster", "distil-large-v3"):
        seen_kwargs: List[Dict[str, Any]] = []

        def _fake_transcribe(audio, **kw):
            seen_kwargs.append(dict(kw))
            return iter([SimpleNamespace(start=0.5, end=2.0, text="テスト発話", words=None)]), None

        eng = JapaneseWhisperEngine(model_size=model_name)
        eng._initialize_model = lambda: None
        eng.model = SimpleNamespace(transcribe=_fake_transcribe)

        res = eng.transcribe_batch_scene(
            str(wav_short),
            batch_start_ms=0,
            events=[(1, ev)],
            initial_prompt="長いタイトル、キャラA、キャラB",
        )
        assert res.get(1) == "テスト発話"
        assert len(seen_kwargs) == 1
        assert "initial_prompt" not in seen_kwargs[0]

    # 2. Full non-distilled models (large-v3-turbo, large-v3) MUST still receive initial_prompt
    for model_name in ("large-v3-turbo", "large-v3"):
        seen_kwargs = []

        def _fake_transcribe_full(audio, **kw):
            seen_kwargs.append(dict(kw))
            return iter([SimpleNamespace(start=0.5, end=2.0, text="フルモデル", words=None)]), None

        eng = JapaneseWhisperEngine(model_size=model_name)
        eng._initialize_model = lambda: None
        eng.model = SimpleNamespace(transcribe=_fake_transcribe_full)

        res = eng.transcribe_batch_scene(
            str(wav_short),
            batch_start_ms=0,
            events=[(1, ev)],
            initial_prompt="用語テスト",
        )
        assert res.get(1) == "フルモデル"
        assert len(seen_kwargs) == 1
        assert seen_kwargs[0].get("initial_prompt") == "用語テスト"


@pytest.mark.unit
def test_15_5e_sec2_whisper_kotoba_subchunking_90s_vs_short_wav(tmp_path: Path, monkeypatch):
    import whisper_engine
    from whisper_engine import JapaneseWhisperEngine

    monkeypatch.setattr(whisper_engine, "FASTER_WHISPER_AVAILABLE", True)

    # 90-second PCM16 WAV starting at batch_start_ms = 9800 (covers 9800..99800 ms)
    batch_start_ms = 9800
    wav_90s = _write_pcm16_wav_with_time_encoding(tmp_path / "long_90s.wav", duration_sec=90.0)

    # Build spoken events:
    # - Continuous dialogue from 10000..44000 ms (34s span, gaps <= 500ms -> forces 28s span split)
    # - A SIGN spanning the silence gap (must be ignored for sub-chunking & get no transcription)
    # - Long silence gap from 44000..88000 ms (44s gap -> must NOT be decoded)
    # - Late dialogue around 88000..94000 ms (~80s into WAV)
    ev_specs = [
        (1, 10000, 14000, "Default", False, "セリフ一"),
        (2, 14500, 20000, "Default", False, "セリフ二"),
        (3, 20400, 32000, "Default", False, "セリフ三"),
        (4, 32400, 44000, "Default", False, "セリフ四"),
        (5, 50000, 75000, "Sign", True, "看板テキスト"),
        (6, 88000, 91000, "Default", False, "セリフ六"),
        (7, 91400, 94500, "Default", False, "セリフ七"),
    ]
    events: List[Tuple[int, Any]] = []
    expected_jp: Dict[int, str] = {}
    for b_id, s_ms, e_ms, style, is_sign, jp_lbl in ev_specs:
        ev = pysubs2.SSAEvent(start=s_ms, end=e_ms, style=style, text=f"EN line {b_id}")
        ev.is_sign = is_sign
        events.append((b_id, ev))
        if not is_sign:
            expected_jp[b_id] = jp_lbl

    calls_meta: List[Dict[str, Any]] = []

    def _fake_kotoba_transcribe(audio, **kw):
        assert isinstance(audio, np.ndarray) and audio.dtype == np.float32
        assert "initial_prompt" not in kw
        dur_s = len(audio) / 16000.0
        # Decode relative start offset encoded in sample 0 (ms = round(val * 32768) * 10)
        rel_start_ms = int(round(float(audio[0]) * 32768.0)) * 10
        abs_chunk_start = batch_start_ms + rel_start_ms
        abs_chunk_end = abs_chunk_start + int(round(dur_s * 1000.0))
        calls_meta.append({
            "dur_s": dur_s,
            "abs_start": abs_chunk_start,
            "abs_end": abs_chunk_end,
        })

        segs = []
        for b_id, s_ms, e_ms, _style, is_sign, jp_lbl in ev_specs:
            if is_sign:
                continue
            if s_ms >= abs_chunk_start - 300 and e_ms <= abs_chunk_end + 300:
                seg_s = max(0.0, (s_ms - abs_chunk_start) / 1000.0)
                seg_e = max(seg_s + 0.2, (e_ms - abs_chunk_start) / 1000.0)
                segs.append(SimpleNamespace(start=seg_s, end=seg_e, text=jp_lbl, words=None))
        return iter(segs), None

    eng = JapaneseWhisperEngine(model_size="kotoba-tech/kotoba-whisper-v2.0-faster")
    eng._initialize_model = lambda: None
    eng.model = SimpleNamespace(transcribe=_fake_kotoba_transcribe)

    res = eng.transcribe_batch_scene(
        str(wav_90s),
        batch_start_ms=batch_start_ms,
        events=events,
        initial_prompt="不要なプロンプト",
    )

    # Must split into >= 3 sub-windows (window 1: 10..32s, window 2: 32.4..44s, window 3: 88..94.5s)
    assert len(calls_meta) == 3
    for cm in calls_meta:
        # Unpadded span <= 28s, padded (+/-250ms) <= 28.5s (strictly inside 30s encoder frame)
        assert cm["dur_s"] <= 28.5
        # Must never decode the 44s inter-scene silence gap (50000..75000)
        assert not (cm["abs_start"] < 65000 and cm["abs_end"] > 55000)

    # Every spoken event (early 10s, mid 32s, AND late 88s) gets exact transcription; SIGN gets none
    for b_id, exp_txt in expected_jp.items():
        assert res.get(b_id) == exp_txt
    assert 5 not in res

    # Short WAV (<= 35s) MUST execute exactly 1 transcribe call even on kotoba
    wav_20s = _write_silent_pcm16_wav(tmp_path / "short_20s.wav", duration_sec=20.0)
    short_calls = []

    def _fake_short_transcribe(audio, **kw):
        short_calls.append(len(audio))
        return iter([SimpleNamespace(start=1.0, end=3.0, text="短い発話", words=None)]), None

    eng.model = SimpleNamespace(transcribe=_fake_short_transcribe)
    short_ev = pysubs2.SSAEvent(start=1000, end=3000, text="Short")
    res_short = eng.transcribe_batch_scene(str(wav_20s), batch_start_ms=0, events=[(1, short_ev)])
    assert len(short_calls) == 1
    assert res_short.get(1) == "短い発話"

    # Non-kotoba model (large-v3-turbo) on 90s WAV keeps single-pass call + passes initial_prompt
    turbo_calls = []

    def _fake_turbo_transcribe(audio, **kw):
        turbo_calls.append((len(audio), kw.get("initial_prompt")))
        return iter([SimpleNamespace(start=0.5, end=4.0, text="ターボ発話", words=None)]), None

    eng_turbo = JapaneseWhisperEngine(model_size="large-v3-turbo")
    eng_turbo._initialize_model = lambda: None
    eng_turbo.model = SimpleNamespace(transcribe=_fake_turbo_transcribe)
    res_turbo = eng_turbo.transcribe_batch_scene(
        str(wav_90s),
        batch_start_ms=batch_start_ms,
        events=events,
        initial_prompt="ターボ用語",
    )
    assert len(turbo_calls) == 1
    assert turbo_calls[0][1] == "ターボ用語"
    assert res_turbo.get(1) == "ターボ発話"


@pytest.mark.unit
def test_15_5e_sec2_translator_passes_actual_wav_start_ms_minus_200(tmp_path: Path, monkeypatch):
    import translator as tr_mod
    from translator import MultimodalTranslator, BatchTranslationResponse, SceneDiagnosis, LineTranslation

    dummy_mkv = tmp_path / "ep.mkv"
    dummy_mkv.write_bytes(b"")
    dummy_wav = _write_silent_pcm16_wav(tmp_path / "slice.wav", duration_sec=5.0)
    monkeypatch.setattr(tr_mod, "extract_audio_slice", lambda **kw: str(dummy_wav))

    recorded_starts: Dict[str, List[int]] = {"whisper": [], "prosody": [], "diarizer": []}

    class _WhisperSpy:
        failed_batches_count = 0
        last_error = None

        def transcribe_batch_scene(self, scene_wav_path: str, batch_start_ms: int, events, initial_prompt=None):
            recorded_starts["whisper"].append(batch_start_ms)
            return {1: "こんにちは"}

    monkeypatch.setattr(
        tr_mod.AudioProsodyEngine,
        "analyze_scene_prosody",
        classmethod(lambda cls, wav_path, batch_start_ms, events: (recorded_starts["prosody"].append(batch_start_ms) or {})),
    )
    monkeypatch.setattr(
        tr_mod.SpeakerVoiceClassifier,
        "classify_scene_speakers",
        classmethod(lambda cls, wav_path, batch_start_ms, events: (recorded_starts["diarizer"].append(batch_start_ms) or {})),
    )

    tr = MultimodalTranslator(api_key="mock_k0", model="gemini-4-hydrogen", enable_verifier=False)
    tr.enable_vision = False
    tr.enable_semantic_review = False
    tr.keep_honorifics = False
    tr.whisper = _WhisperSpy()
    tr.series_bible = None
    tr.character_registry = {}
    tr.episode_scene_genders = {}
    tr.episode_scene_polylogues = {}
    tr.episode_scene_sequences = []
    tr.scene_is_female_only = False
    tr.scene_has_male = False
    tr.pipeline_logger = None
    tr.style_report = None
    tr.profile_line_alerts = {}
    tr.scene_cuts_ms = []
    tr.black_intervals_ms = []
    tr.effective_scene_boundaries_ms = []
    def _fake_call_gemini_audio(*a, **kw):
        tr._thread_local.last_batch_token_usage = {"cached": 500, "prompt": 600, "output": 80}
        return BatchTranslationResponse(
            scene_diagnosis=SceneDiagnosis(
                dramatic_context="Test",
                dialogue_flow="Test",
                audio_intent_check="OK",
                dominant_tone="Neutralny",
            ),
            translations=[LineTranslation(id=1, polish_text="Cześć.", speaker_gender="UNKNOWN", speaker_name="SpeakerA")],
        )

    tr._call_gemini_with_retry = _fake_call_gemini_audio

    # Case 1: batch_start = 5000 -> actual_wav_start_ms = 4800
    ev_mid = pysubs2.SSAEvent(start=5000, end=7500, name="SpeakerA", style="Default", text="Hello there.")
    b_mid = [(0, ev_mid, ev_mid.text, "")]
    tr._process_phase1_only(
        b_idx=0, batch=b_mid, untranslated_in_batch=b_mid, batches=[b_mid],
        video_path=str(dummy_mkv), is_ass=True, anime_meta=None, episode_profile=None,
        anime_context_str="", episode_profile_str="", series_bible_str="", manga_canon_str="",
        combined_glossary={}, all_user_rules=[], translated_results={}, history=[], pbar=_DummyPbar(),
    )

    # Case 2: batch_start = 100 -> clamped to 0 via max(0, 100 - 200)
    dummy_wav2 = _write_silent_pcm16_wav(tmp_path / "slice2.wav", duration_sec=3.0)
    monkeypatch.setattr(tr_mod, "extract_audio_slice", lambda **kw: str(dummy_wav2))
    ev_zero = pysubs2.SSAEvent(start=100, end=2000, name="SpeakerA", style="Default", text="Good morning.")
    b_zero = [(0, ev_zero, ev_zero.text, "")]
    tr._process_phase1_only(
        b_idx=1, batch=b_zero, untranslated_in_batch=b_zero, batches=[b_zero],
        video_path=str(dummy_mkv), is_ass=True, anime_meta=None, episode_profile=None,
        anime_context_str="", episode_profile_str="", series_bible_str="", manga_canon_str="",
        combined_glossary={}, all_user_rules=[], translated_results={}, history=[], pbar=_DummyPbar(),
    )

    assert recorded_starts["whisper"] == [4800, 0]
    assert recorded_starts["prosody"] == [4800, 0]
    assert recorded_starts["diarizer"] == [4800, 0]


# =============================================================================
# 3. Zdejmowanie zbędnych nawiasów z napisów ekranowych {\an7}/{\an8}/{\an9}
# =============================================================================

@pytest.mark.unit
def test_15_5e_sec3_strip_spurious_sign_parens_on_top_aligned_signs():
    from translator import _strip_spurious_positioned_sign_parens

    # Positive 1: is_sign=True + {\an8} in ts_prefix, EN has no outer parens -> strip (...)
    assert (
        _strip_spurious_positioned_sign_parens(
            "(PANI DYREKTOR, DZIĘKUJEMY ZA WSPARCIE)",
            orig_en="DIRECTOR, THANK YOU FOR YOUR SUPPORT",
            ts_prefix=r"{\an8}",
            is_sign=True,
        )
        == "PANI DYREKTOR, DZIĘKUJEMY ZA WSPARCIE"
    )

    # Positive 2: inline {\an8} / {\an7} / {\an9} in pl_text with is_sign=True -> strip (...) and [...]
    assert (
        _strip_spurious_positioned_sign_parens(
            r"{\an8}(SALA KONFERENCYJNA)",
            orig_en="CONFERENCE ROOM",
            ts_prefix="",
            is_sign=True,
        )
        == r"{\an8}SALA KONFERENCYJNA"
    )
    assert (
        _strip_spurious_positioned_sign_parens(
            "[WYJŚCIE EWAKUACYJNE]",
            orig_en="EMERGENCY EXIT",
            ts_prefix=r"{\an7}",
            is_sign=True,
        )
        == "WYJŚCIE EWAKUACYJNE"
    )
    assert (
        _strip_spurious_positioned_sign_parens(
            "(GODZINA 18:00)",
            orig_en="6:00 PM",
            ts_prefix=r"{\an9}",
            is_sign=True,
        )
        == "GODZINA 18:00"
    )

    # Negative 1: EN itself has outer parens/brackets -> MUST preserve
    assert (
        _strip_spurious_positioned_sign_parens(
            "(Wstęp tylko dla personelu)",
            orig_en="(Staff Only)",
            ts_prefix=r"{\an8}",
            is_sign=True,
        )
        == "(Wstęp tylko dla personelu)"
    )
    assert (
        _strip_spurious_positioned_sign_parens(
            "[Informacja urzędowa]",
            orig_en="[Official Notice]",
            ts_prefix=r"{\an8}",
            is_sign=True,
        )
        == "[Informacja urzędowa]"
    )

    # Negative 2: Ordinary dialogue (is_sign=False) without \pos/\move -> MUST NOT strip
    assert (
        _strip_spurious_positioned_sign_parens(
            "(To chyba zły pomysł...)",
            orig_en="That might be a bad idea...",
            ts_prefix=r"{\an8}",
            is_sign=False,
        )
        == "(To chyba zły pomysł...)"
    )
    assert (
        _strip_spurious_positioned_sign_parens(
            "[Szyld bez flagi]",
            orig_en="Unflagged Sign",
            ts_prefix=r"{\an8}",
        )
        == "[Szyld bez flagi]"
    )

    # Negative 3: Bottom alignment {\an2} even with is_sign=True -> MUST NOT match \an[13456789]
    assert (
        _strip_spurious_positioned_sign_parens(
            "(Napis na dole)",
            orig_en="Bottom note",
            ts_prefix=r"{\an2}",
            is_sign=True,
        )
        == "(Napis na dole)"
    )

    # Negative 4: Multiple separate paren groups -> preserved
    assert (
        _strip_spurious_positioned_sign_parens(
            "(A) (B)",
            orig_en="A B",
            ts_prefix=r"{\an8}",
            is_sign=True,
        )
        == "(A) (B)"
    )


# =============================================================================
# 4. Ochrona przed podwójnym {\an8} przy kaskadowej kolizji czasowej
# =============================================================================

def _has_simultaneous_double_top(subs: pysubs2.SSAFile) -> bool:
    top_evs = []
    for ev in subs.events:
        is_top = bool(re.search(r"\\an[789](?![0-9])", ev.text or ""))
        st = subs.styles.get(ev.style) if subs.styles else None
        if st and getattr(st, "alignment", 2) in (7, 8, 9):
            is_top = True
        if is_top:
            top_evs.append(ev)
    for i in range(len(top_evs)):
        for j in range(i + 1, len(top_evs)):
            if top_evs[i].start < top_evs[j].end and top_evs[i].end > top_evs[j].start:
                return True
    return False


@pytest.mark.unit
def test_15_5e_sec4_cascade_collision_prevents_double_an8_and_preserves_2line_lift():
    from avt_linter import EpisodeQualityGate

    eqg = EpisodeQualityGate()

    # Case 1: Dense 3-line cascade (A overlaps B, B overlaps C, and A also overlaps C)
    # Previously A got {\an8} in (A,B), then B ALSO got {\an8} in (B,C) -> double {\an8}!
    subs_dense = pysubs2.SSAFile()
    subs_dense.styles["Default"] = pysubs2.SSAStyle(alignment=2)
    subs_dense.events = [
        pysubs2.SSAEvent(start=1000, end=4000, style="Default", name="MowcaA", text="Krótka A."),
        pysubs2.SSAEvent(start=2000, end=5000, style="Default", name="MowcaB", text="Średnia kwestia B."),
        pysubs2.SSAEvent(start=3000, end=6000, style="Default", name="MowcaC", text="Najdłuższa kwestia trzecia C."),
    ]
    fixed_dense, _ = eqg.audit_and_fix_entire_episode(subs_dense, strict_positive_domain=True)
    assert r"\an8" in fixed_dense.events[0].text
    assert r"\an8" not in fixed_dense.events[1].text
    assert r"\an8" not in fixed_dense.events[2].text
    assert not _has_simultaneous_double_top(fixed_dense)

    # Case 2: Staggered 3-line cascade (A overlaps B, B overlaps C, A ends BEFORE C starts)
    # A gets {\an8}; B MUST NOT get {\an8} (overlaps A); C MAY safely get {\an8} (does not overlap A).
    subs_stagger = pysubs2.SSAFile()
    subs_stagger.styles["Default"] = pysubs2.SSAStyle(alignment=2)
    subs_stagger.events = [
        pysubs2.SSAEvent(start=1000, end=2500, style="Default", name="MowcaA", text="Krótka A."),
        pysubs2.SSAEvent(start=1800, end=4500, style="Default", name="MowcaB", text="Średnia kwestia B."),
        pysubs2.SSAEvent(start=3500, end=6000, style="Default", name="MowcaC", text="Najdłuższa kwestia trzecia C."),
    ]
    fixed_stagger, _ = eqg.audit_and_fix_entire_episode(subs_stagger, strict_positive_domain=True)
    assert r"\an8" in fixed_stagger.events[0].text
    assert r"\an8" not in fixed_stagger.events[1].text
    assert r"\an8" in fixed_stagger.events[2].text
    assert not _has_simultaneous_double_top(fixed_stagger)

    # Case 3: Pre-existing top-aligned dialogue style (alignment=8) active during a 2-line bottom collision
    subs_pretop = pysubs2.SSAFile()
    subs_pretop.styles["Default"] = pysubs2.SSAStyle(alignment=2)
    subs_pretop.styles["TopDlg"] = pysubs2.SSAStyle(alignment=8)
    subs_pretop.events = [
        pysubs2.SSAEvent(start=1000, end=5000, style="TopDlg", name="Narrator", text="Górny komentarz."),
        pysubs2.SSAEvent(start=1500, end=3500, style="Default", name="MowcaA", text="Dolna kwestia A."),
        pysubs2.SSAEvent(start=2000, end=4000, style="Default", name="MowcaB", text="Dolna B."),
    ]
    fixed_pretop, _ = eqg.audit_and_fix_entire_episode(subs_pretop, strict_positive_domain=True)
    assert r"\an8" not in fixed_pretop.events[1].text
    assert r"\an8" not in fixed_pretop.events[2].text
    assert not _has_simultaneous_double_top(fixed_pretop)

    # Case 4 (Regression): Simple 2-line collision with free top band STILL lifts the shorter line
    subs_simple = pysubs2.SSAFile()
    subs_simple.styles["Default"] = pysubs2.SSAStyle(alignment=2)
    subs_simple.events = [
        pysubs2.SSAEvent(start=1000, end=3000, style="Default", name="MowcaA", text="Kwestia pierwsza dłuższa na dole."),
        pysubs2.SSAEvent(start=1500, end=3500, style="Default", name="MowcaB", text="Krótka druga."),
    ]
    fixed_simple, _ = eqg.audit_and_fix_entire_episode(subs_simple, strict_positive_domain=True)
    assert r"\an8" not in fixed_simple.events[0].text
    assert r"\an8" in fixed_simple.events[1].text
    assert not _has_simultaneous_double_top(fixed_simple)

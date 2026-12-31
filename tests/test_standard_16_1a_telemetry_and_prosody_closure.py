# -*- coding: utf-8 -*-
"""
Standard 16.1a: Regression tests covering all 5 deterministic defect classes:
1. _resolve_line_addressee verified P0 protection & neutral timbre / non-male-only scene guards.
2. _is_verified_actor_gender_ssot(allow_inline_gender_tag=False) & Polish suffix rejection -> neutral P1 addressee telemetry.
3. Short internal monologue & /NA /ID actor protection from spurious Adresat in telemetry_tag.
4. AudioProsodyEngine short gasp boundary regex, empty-Whisper heuristic guard & tightened tremble thresholds.
5. DialogueVerifier locked_catchphrase CPS > 22.0 condensation valve & audit_e1_gate SCENE_DIAGNOSIS_GROUP_SINGULAR_CONFLICT
   exemption for collective generic speakers and 2x2 contact-sheet-covered lines.
"""
import json
import math
import struct
import threading
import wave
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import pysubs2
import pytest


def _make_minimal_translator(sb):
    from translator import MultimodalTranslator

    tr = MultimodalTranslator.__new__(MultimodalTranslator)
    tr.lock = threading.Lock()
    tr._thread_local = threading.local()
    tr.concurrent_batches = 1
    tr.model = "gemini-4-hydrogen"
    tr.model_phase1 = "gemini-4-hydrogen"
    tr.series_bible = sb
    tr.episode_gender_ssot = sb.build_episode_gender_ssot(events=[])
    tr.character_registry = {}
    tr.combined_glossary = {}
    tr.style_report = None
    tr._active_episode_profile = None
    tr.episode_scene_genders = {}
    tr.episode_female_only_scenes = {}
    tr.episode_scene_polylogues = {}
    tr.actor_gender_consensus = {}
    tr.profile_line_alerts = {}
    tr.scene_cuts_ms = []
    tr.black_intervals_ms = []
    tr.effective_scene_boundaries = []
    tr.hard_scene_boundaries = []
    tr._sticky_tv_by_sequence = {}
    tr._sticky_tv_last_ms = {}
    tr.tm = None
    tr.whisper = None
    tr.flight_recorder = None
    tr.max_image_width = 540
    tr.keep_honorifics = True
    tr._episode_knowledge_cached = True
    return tr


# =============================================================================
# 1. _resolve_line_addressee: P0 protection & neutral timbre / mixed scene guards
# =============================================================================


@pytest.mark.unit
def test_16_1a_def1_resolve_line_addressee_protects_p0_and_neutral_timbre(tmp_path):
    from series_memory import SeriesBible

    sb = SeriesBible(anime_title="SeriaAddr161a", storage_dir=tmp_path)
    sb.data["characters"] = {
        "Anna": {
            "gender": "FEMALE",
            "grammatical_gender": "FEMININE",
            "priority": "P0",
            "has_verified_gender": True,
            "confidence": 0.98,
            "source": "anilist",
            "description": "bohaterka",
        },
        "Marek": {
            "gender": "MALE",
            "grammatical_gender": "MASCULINE",
            "priority": "P1",
            "has_verified_gender": False,
            "confidence": 0.80,
            "gender_source": "profiler_inference",
            "description": "kolega",
        },
        "Lina": {
            "gender": "FEMALE",
            "grammatical_gender": "FEMININE",
            "priority": "P1",
            "has_verified_gender": False,
            "confidence": 0.80,
            "gender_source": "profiler_inference",
            "description": "koleżanka",
        },
    }
    tr = _make_minimal_translator(sb)
    # Mixed scene (NOT male_only_scene, NOT female_only_scene) with generic episode_scene_genders="mężczyzna"
    tr._active_episode_profile = SimpleNamespace(
        dramatic_sequences=[
            SimpleNamespace(
                time_range="00:00 - 01:00",
                male_only_scene=False,
                female_only_scene=False,
                characters_present=["Anna", "Marek", "Lina"],
            )
        ]
    )
    tr.episode_scene_genders = {0: "mężczyzna", 1: "mężczyzna", 2: "mężczyzna", 3: "mężczyzna"}

    # Spy on audit_speaker_metadata_against_audio to verify verified P0 bypass & passed args
    audit_calls = []
    orig_audit = sb.audit_speaker_metadata_against_audio

    def spy_audit(name, audio_gender=None, scene_gender=None, **kw):
        audit_calls.append((name, audio_gender, scene_gender))
        return orig_audit(name, audio_gender=audio_gender, scene_gender=scene_gender, **kw)

    sb.audit_speaker_metadata_against_audio = spy_audit

    # Case A (Backward): Verified P0 FEMALE Anna must NEVER be audited or flipped even with low-F0 tag & mixed scene_gender
    ev0 = pysubs2.SSAEvent(start=1000, end=2500, name="Anna", text="Are you listening?")
    ev1 = pysubs2.SSAEvent(start=2700, end=4200, name="Marek", text="Yes, I heard you.")
    ev0._orig_idx = 0
    ev1._orig_idx = 1
    batch_a = [(0, ev0, ev0.text, ""), (1, ev1, ev1.text, "")]
    cat_a, lbl_a = tr._resolve_line_addressee(
        event=ev1,
        raw_phase1_addressee=None,
        batch_events=batch_a,
        event_idx=1,
        whisper_text="",
        clean_text=ev1.text,
        orig_idx=1,
        speaker_tags={1: "niski tembr (~115Hz: baryton męski)"},
    )
    assert cat_a == "kobieta"
    assert lbl_a == "Anna (Kobieta)"
    assert not any(c[0] == "Anna" for c in audit_calls), f"Verified P0 Anna should bypass audio audit: {audit_calls}"

    # Case B (Backward): Unverified P1 MALE Marek with neutral "średni tembr (~188Hz: tenor męski / alt żeński)"
    # must NEVER have audio_gender="FEMALE" inferred from "alt" / "żeński"
    ev2 = pysubs2.SSAEvent(start=5000, end=6500, name="Marek", text="Let's move.")
    ev3 = pysubs2.SSAEvent(start=6700, end=8200, name="Anna", text="Right behind you.")
    ev2._orig_idx = 2
    ev3._orig_idx = 3
    batch_b = [(2, ev2, ev2.text, ""), (3, ev3, ev3.text, "")]
    audit_calls.clear()
    cat_b, lbl_b = tr._resolve_line_addressee(
        event=ev3,
        raw_phase1_addressee=None,
        batch_events=batch_b,
        event_idx=1,
        whisper_text="",
        clean_text=ev3.text,
        orig_idx=3,
        speaker_tags={1: "średni tembr (~188Hz: tenor męski / alt żeński)"},
    )
    assert cat_b == "mężczyzna"
    assert lbl_b == "Marek (Mężczyzna)"
    assert audit_calls == [("Marek", None, None)], f"Expected neutral audio_gender=None, scene_gender=None; got {audit_calls}"

    # Case C (Forward lookahead): Unverified P1 FEMALE Lina in mixed scene must NOT get scene_gender="MALE"
    # and unverified P1 MALE Marek in forward lookahead must NOT be flipped by neutral ~188Hz tag
    ev_f0 = pysubs2.SSAEvent(start=10000, end=11200, name="Anna", text="Did you hear that?")
    ev_f1 = pysubs2.SSAEvent(start=11400, end=12600, name="Lina", text="Yes, I did.")
    ev_f0._orig_idx = 0
    ev_f1._orig_idx = 1
    batch_c = [(0, ev_f0, ev_f0.text, ""), (1, ev_f1, ev_f1.text, "")]
    audit_calls.clear()
    cat_c, lbl_c = tr._resolve_line_addressee(
        event=ev_f0,
        raw_phase1_addressee=None,
        batch_events=batch_c,
        event_idx=0,
        whisper_text="",
        clean_text=ev_f0.text,
        orig_idx=0,
        speaker_tags={2: "wysoki tembr (~235Hz: sopran / głos dziecięcy)"},
    )
    assert cat_c == "kobieta"
    assert lbl_c == "Lina (Kobieta)"
    assert audit_calls == [("Lina", None, None)], f"Mixed scene must not inject scene_gender='MALE': {audit_calls}"

    # Case D: Genuine male_only_scene=True + hard F0 <= 135 Hz still passes audio_gender="MALE", scene_gender="MALE"
    tr._active_episode_profile = SimpleNamespace(
        dramatic_sequences=[
            SimpleNamespace(
                time_range="00:00 - 01:00",
                male_only_scene=True,
                female_only_scene=False,
                characters_present=["Anna", "Lina"],
            )
        ]
    )
    audit_calls.clear()
    tr._resolve_line_addressee(
        event=ev_f0,
        raw_phase1_addressee=None,
        batch_events=batch_c,
        event_idx=0,
        whisper_text="",
        clean_text=ev_f0.text,
        orig_idx=0,
        speaker_tags={2: "niski tembr (~122Hz: baryton męski)"},
    )
    assert audit_calls == [("Lina", "MALE", "MALE")], f"Expected hard F0<=135Hz + male_only_scene: {audit_calls}"


# =============================================================================
# 2. _is_verified_actor_gender_ssot & neutral P1 Adresat telemetry
# =============================================================================


@pytest.mark.unit
def test_16_1a_def2_unverified_p1_addressee_gets_neutral_telemetry(tmp_path):
    from series_memory import SeriesBible

    sb = SeriesBible(anime_title="SeriaP1Addr161a", storage_dir=tmp_path)
    sb.data["characters"] = {
        "Marek": {
            "gender": "MALE",
            "grammatical_gender": "MASCULINE",
            "priority": "P0",
            "has_verified_gender": True,
            "confidence": 0.98,
            "source": "anilist",
            "description": "bohater",
        },
        "SampleChar": {
            "gender": "MALE",
            "grammatical_gender": "MASCULINE",
            "priority": "P1",
            "has_verified_gender": False,
            "confidence": 0.80,
            "gender_source": "profiler_inference",
            "description": "niezweryfikowana postać",
        },
    }
    tr = _make_minimal_translator(sb)

    # Internally appended Polish suffixes (Mężczyzna)/(Kobieta) NEVER verify an unverified P1 character
    assert tr._is_verified_actor_gender_ssot("SampleChar (Mężczyzna)") is False
    assert tr._is_verified_actor_gender_ssot("SampleChar (Kobieta)") is False
    assert tr._is_verified_actor_gender_ssot("SampleChar (Mężczyzna)", allow_inline_gender_tag=False) is False
    assert tr._is_verified_actor_gender_ssot("Marek (Mężczyzna)", allow_inline_gender_tag=False) is True

    # Genuine .ass tag (M) is honored only when allow_inline_gender_tag=True
    assert tr._is_verified_actor_gender_ssot("Stranger (M)", allow_inline_gender_tag=True) is True
    assert tr._is_verified_actor_gender_ssot("Stranger (M)", allow_inline_gender_tag=False) is False

    # End-to-end _resolve_batch_telemetry_ssot: Marek (P0) talking to SampleChar (P1)
    ev1 = pysubs2.SSAEvent(start=1000, end=2500, name="SampleChar", text="Where are we going?")
    ev2 = pysubs2.SSAEvent(start=2700, end=4200, name="Marek", text="Did you forget the map?")
    ev1._orig_idx = 0
    ev2._orig_idx = 1
    ev1.target_speaker = "Marek"
    ev1.target_confidence = 0.95
    ev2.target_speaker = "SampleChar"
    ev2.target_confidence = 0.95

    batch = [(0, ev1, ev1.text, ""), (1, ev2, ev2.text, "")]
    telem = tr._resolve_batch_telemetry_ssot(batch_events=batch)

    t0 = telem[0]
    t1 = telem[1]
    # Line 0: SampleChar (P1) -> Marek (P0): Mówca is neutral, Adresat is verified MASCULINE
    assert t0.speaker_gender_verified is False
    assert "Mówca: SampleChar (płeć niezweryfikowana" in t0.telemetry_tag
    assert "Adresat: Marek (MASCULINE)" in t0.telemetry_tag

    # Line 1: Marek (P0) -> SampleChar (P1): Mówca is verified MASCULINE, Adresat is NEUTRAL (symmetric!)
    assert t1.speaker_gender_verified is True
    assert t1.target_gender_verified is False
    assert "Mówca: Marek (MASCULINE)" in t1.telemetry_tag
    assert "Adresat: SampleChar (płeć niezweryfikowana — weryfikuj z audio/kadru)" in t1.telemetry_tag
    assert "Adresat: SampleChar (MASCULINE)" not in t1.telemetry_tag


# =============================================================================
# 3. Short internal monologue & /NA /ID actor protection from spurious Adresat
# =============================================================================


@pytest.mark.unit
def test_16_1a_def3_short_internal_monologue_and_na_id_actor_no_addressee(tmp_path):
    from series_memory import SeriesBible

    sb = SeriesBible(anime_title="SeriaMono161a", storage_dir=tmp_path)
    sb.data["characters"] = {
        "Marek": {"gender": "MALE", "priority": "P0", "has_verified_gender": True, "confidence": 0.98, "source": "anilist"},
        "Anna": {"gender": "FEMALE", "priority": "P0", "has_verified_gender": True, "confidence": 0.98, "source": "anilist"},
    }
    tr = _make_minimal_translator(sb)

    ev0 = pysubs2.SSAEvent(start=1000, end=2500, style="Default", name="Marek", text="Did you check the gate?")
    # Short reply in italics with /NA suffix -> MUST stay internal monologue (no Adresat)
    ev1 = pysubs2.SSAEvent(start=2700, end=3800, style="italics", name="Anna/NA", text="Hell no.")
    # Short reply in italics with /ID suffix -> MUST stay internal monologue (no Adresat)
    ev2 = pysubs2.SSAEvent(start=4000, end=5100, style="italics", name="Anna/ID", text="Wait...")
    # Short reply in italics with SceneDiscourseGraph is_internal_monologue=True (no quotes, no vocative)
    ev3 = pysubs2.SSAEvent(start=5300, end=6300, style="italics", name="Anna", text="No way.")
    ev3.is_internal_monologue = True
    # Spoken dialogue following
    ev4 = pysubs2.SSAEvent(start=6500, end=8000, style="Default", name="Marek", text="Answer me!")

    for i, e in enumerate((ev0, ev1, ev2, ev3, ev4)):
        e._orig_idx = i

    batch = [(i, e, e.text, "") for i, e in enumerate((ev0, ev1, ev2, ev3, ev4))]
    telem = tr._resolve_batch_telemetry_ssot(batch_events=batch)

    for idx in (1, 2, 3):
        assert telem[idx].is_internal_monologue is True, f"Line {idx} lost is_internal_monologue"
        assert "Adresat:" not in telem[idx].telemetry_tag, (
            f"Line {idx} internal monologue leaked Adresat: {telem[idx].telemetry_tag}"
        )


# =============================================================================
# 4. AudioProsodyEngine: short gasp boundaries, empty-Whisper guard & thresholds
# =============================================================================


@pytest.mark.unit
def test_16_1a_def4_prosody_short_gasp_boundaries_and_empty_whisper_guard():
    from prosody_engine import AudioProsodyEngine

    # Mid-word substrings containing 'うっ' or 'ひっ' MUST NOT trigger panic alerts
    for benign_jp in ("どうってことなく", "うってつけだな", "そうってこと", "あひっかき傷"):
        res = AudioProsodyEngine.detect_emotional_breakdown(prosody_tag="", whisper_text=benign_jp)
        assert res is None, f"False panic alert on mid-word JP '{benign_jp}': {res}"

    # Genuine standalone short gasps MUST still trigger panic alerts
    for panic_jp in ("うっ…", "ひっ！", "うっ", "「ひっ」", "…うっ、痛い"):
        res = AudioProsodyEngine.detect_emotional_breakdown(prosody_tag="", whisper_text=panic_jp)
        assert res is not None and "PRYMAT AFEKTU" in res, f"Missed standalone gasp '{panic_jp}'"

    # Empty whisper_text + heuristic "drżenie głosu" alone (no "płacz", no energy_std > 1.15) -> None
    assert AudioProsodyEngine.detect_emotional_breakdown(prosody_tag="drżenie głosu", whisper_text="") is None
    assert AudioProsodyEngine.detect_emotional_breakdown(prosody_tag="drżenie głosu", whisper_text="", energy_std=1.0) is None

    # Backward compatibility: explicit "płacz" or energy_std > 1.15 still triggers
    res_cry = AudioProsodyEngine.detect_emotional_breakdown(prosody_tag="emocjonalne drżenie głosu / płacz", whisper_text="")
    assert res_cry is not None and "PRYMAT AFEKTU" in res_cry
    res_std = AudioProsodyEngine.detect_emotional_breakdown(prosody_tag="", whisper_text="", energy_std=1.30)
    assert res_std is not None and "PRYMAT AFEKTU" in res_std


@pytest.mark.unit
def test_16_1a_def4_analyze_scene_prosody_tightened_tremble_thresholds(tmp_path):
    from prosody_engine import AudioProsodyEngine

    sr = 16000
    chunk_len = 800  # 50ms chunks matching analyze_scene_prosody window_size -> 32 chunks = 1.6s

    def _write_burst_wav(path: Path, n_burst_chunks: int, amp_low: int, amp_high: int):
        samples = []
        for c in range(32):
            amp = amp_high if (c < n_burst_chunks) else amp_low
            for i in range(chunk_len):
                samples.append(int(amp * math.sin(2.0 * math.pi * 220.0 * i / sr)))
        with wave.open(str(path), "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(sr)
            wf.writeframes(struct.pack("<" + "h" * len(samples), *samples))

    # Clip A: quiet audio (dbfs <= -26.0) with high CV -> MUST NOT tag "emocjonalne drżenie głosu / płacz"
    wav_quiet = tmp_path / "quiet.wav"
    _write_burst_wav(wav_quiet, n_burst_chunks=8, amp_low=50, amp_high=2500)
    ev = pysubs2.SSAEvent(start=0, end=1600, name="Marek", text="Just speaking normally.")
    tags_quiet = AudioProsodyEngine.analyze_scene_prosody(str(wav_quiet), batch_start_ms=0, events=[(1, ev)])
    assert "emocjonalne drżenie głosu / płacz" not in tags_quiet.get(1, ""), f"Quiet clip falsely tagged: {tags_quiet}"

    # Clip B: loud enough (-26 < dbfs < -12) with moderate variance (1.15 < energy_std <= 1.45, CV ~1.28)
    wav_mod = tmp_path / "moderate.wav"
    _write_burst_wav(wav_mod, n_burst_chunks=11, amp_low=100, amp_high=9000)
    tags_mod = AudioProsodyEngine.analyze_scene_prosody(str(wav_mod), batch_start_ms=0, events=[(1, ev)])
    assert "emocjonalne drżenie głosu / płacz" not in tags_mod.get(1, ""), f"Moderate std clip falsely tagged: {tags_mod}"

    # Clip C: strong emotional modulation (energy_std > 1.45, CV ~1.63, -26 < dbfs < -12) -> SHOULD tag
    wav_sob = tmp_path / "sobbing.wav"
    _write_burst_wav(wav_sob, n_burst_chunks=8, amp_low=100, amp_high=10000)
    tags_sob = AudioProsodyEngine.analyze_scene_prosody(str(wav_sob), batch_start_ms=0, events=[(1, ev)])
    assert "emocjonalne drżenie głosu / płacz" in tags_sob.get(1, ""), f"Strong sobbing clip missed: {tags_sob}"


# =============================================================================
# 5. Verifier locked_catchphrase CPS > 22.0 valve & audit_e1_gate group filter
# =============================================================================


@pytest.mark.unit
def test_16_1a_def5_verifier_locked_catchphrase_cps_over_22_condensation_valve():
    import context_cache as cc_mod
    from verifier import DialogueVerifier, LeanRefinedBatchResponse, LeanRefinedLine, _guard_phase2_regressions

    cp = "Uczniowie są absolutnie nie do powstrzymania!"  # 45 chars -> 28.1 CPS at 1.60s, 15.0 CPS at 3.00s
    condensed_ok = "Uczniowie są niepowstrzymani!"  # 29 chars -> 18.1 CPS at 1.60s (<= 22.0)
    condensed_still_high = "Uczniowie są naprawdę nie do powstrzymania!"  # 43 chars -> 26.9 CPS at 1.60s (> 22.0)

    # Direct unit checks on _guard_phase2_regressions
    assert _guard_phase2_regressions(
        f1_pl=cp,
        refined_pl=condensed_ok,
        source_en="Students are unstoppable!",
        locked_catchphrase=cp,
        duration_s=1.60,
    ) == condensed_ok

    assert _guard_phase2_regressions(
        f1_pl=cp,
        refined_pl=condensed_ok,
        source_en="Students are unstoppable!",
        locked_catchphrase=cp,
        duration_s=3.00,  # literal is 15.0 CPS <= 22.0 -> MUST preserve literal
    ) == cp

    assert _guard_phase2_regressions(
        f1_pl=cp,
        refined_pl=condensed_still_high,
        source_en="Students are unstoppable!",
        locked_catchphrase=cp,
        duration_s=1.60,  # refined still > 22.0 CPS -> MUST revert to F1
    ) == cp

    # Prompt directive check via verify_batch (no domain patching)
    dv = DialogueVerifier.__new__(DialogueVerifier)
    dv.model = "gemini-4-hydrogen"
    dv.system_prompt = "BASE"
    dv._base_system_prompt = "BASE"
    dv.keep_honorifics = True
    dv.thinking_budget = 1024
    dv.lock = threading.Lock()
    dv._thread_local = threading.local()
    dv.current_episode_tokens = {"prompt": 0, "cached": 0, "output": 0, "model": dv.model}
    dv.client_pool = None

    captured_prompts = []
    f2_resp = LeanRefinedBatchResponse(
        lines=[
            LeanRefinedLine(id=1, refined_pl=condensed_ok, changes_made="Kondensacja CPS"),
            LeanRefinedLine(id=2, refined_pl=condensed_ok, changes_made="Próba skrócenia"),
        ]
    )
    fake_api_resp = SimpleNamespace(parsed=f2_resp, text=f2_resp.model_dump_json(), usage_metadata=None)

    def fake_generate_content(**kw):
        captured_prompts.append(str(kw.get("contents", "")))
        return fake_api_resp

    dv.client = SimpleNamespace(models=SimpleNamespace(generate_content=fake_generate_content))
    orig_cache_fn = cc_mod.ContextCacheManager.get_or_create_cache
    cc_mod.ContextCacheManager.get_or_create_cache = classmethod(lambda cls, *a, **k: "cachedContents/mock_16_1a")
    try:
        out_lines = dv.verify_batch(
            batch_items=[
                {
                    "id": 1,
                    "en": "Students are unstoppable!",
                    "pl": cp,
                    "duration_s": 1.60,
                    "locked_catchphrase": cp,
                    "notes": "",
                },
                {
                    "id": 2,
                    "en": "Students are unstoppable!",
                    "pl": cp,
                    "duration_s": 3.00,
                    "locked_catchphrase": cp,
                    "notes": "",
                },
            ]
        )
    finally:
        cc_mod.ContextCacheManager.get_or_create_cache = orig_cache_fn

    assert len(captured_prompts) == 1
    assert "TRYB KONDENSACJI CPS" in captured_prompts[0]
    assert "<= 22.0 CPS" in captured_prompts[0]
    assert "Zachowaj dosłownie frazę" in captured_prompts[0]
    assert out_lines[0].refined_pl == condensed_ok
    assert out_lines[1].refined_pl == cp


@pytest.mark.unit
def test_16_1a_def5_audit_e1_gate_group_singular_collective_and_contact_sheet_filters(tmp_path: Path):
    from tools.audit_e1_gate import evaluate_episode_e1

    def _write_ass(path: Path, rows):
        subs = pysubs2.SSAFile()
        for start_ms, end_ms, style, name, text in rows:
            subs.events.append(pysubs2.SSAEvent(start=start_ms, end=end_ms, style=style, name=name, text=text))
        subs.save(str(path))
        return path

    def _write_events(path: Path, records):
        with path.open("w", encoding="utf-8") as fh:
            for r in records:
                fh.write(json.dumps(r, ensure_ascii=False) + "\n")
        return path

    rows_en = [
        # Scene 1 (collective generic speaker STUDENTS after ordinal STUDENT 1) -> MUST BE EXEMPT
        (1000, 2200, "Default", "STUDENT 1", "Look at that guy!"),
        (2500, 4200, "Default", "STUDENTS", "You really went too far!"),
        # Scene 2 (named speaker Marek covered by 2x2 contact sheet, no local_we_reply) -> MUST BE EXEMPT
        (12000, 13200, "Default", "STUDENT 2", "What is happening?"),
        (13500, 15200, "Default", "Marek", "Did you bring the key?"),
        # Scene 3 (named speaker Marek NOT covered by contact sheet, ordinal+scene_diagnosis) -> MUST STILL FIRE
        (24000, 25200, "Default", "STUDENT 3", "Hey, stop right there!"),
        (25500, 27200, "Default", "Marek", "Did you see him in the hall?"),
        # Scene 4 (named speaker Marek covered by contact sheet, BUT opposing speaker replies with "We...") -> MUST STILL FIRE
        (36000, 37200, "Default", "STUDENT 4", "Ready?"),
        (37500, 39200, "Default", "Marek", "Did you hear me?"),
        (39500, 41000, "Default", "STUDENT 4", "We heard you loud and clear!"),
    ]
    rows_pl = [
        (1000, 2200, "Default", "STUDENT 1", "Patrzcie na niego!"),
        (2500, 4200, "Default", "STUDENTS", "Naprawdę przesadziłeś!"),
        (12000, 13200, "Default", "STUDENT 2", "Co tu się dzieje?"),
        (13500, 15200, "Default", "Marek", "Przyniosłeś ten klucz?"),
        (24000, 25200, "Default", "STUDENT 3", "Hej, stój!"),
        (25500, 27200, "Default", "Marek", "Widziałeś go na korytarzu?"),
        (36000, 37200, "Default", "STUDENT 4", "Gotowi?"),
        (37500, 39200, "Default", "Marek", "Słyszałeś mnie?"),
        (39500, 41000, "Default", "STUDENT 4", "Słyszeliśmy cię bardzo dobrze!"),
    ]
    en_p = _write_ass(tmp_path / "en.ass", rows_en)
    pl_p = _write_ass(tmp_path / "pl.ass", rows_pl)

    ev_records = [
        {"stage": "cli_init", "payload": {"cli_args": {"use_whisper": False}}},
        {
            "stage": "phase1_batch",
            "payload": {
                "batch_id": 0,
                "raw_response": {
                    "scene_diagnosis": {"dramatic_context": "Uczniowie rozmawiają w grupie na korytarzu."}
                },
                "contact_sheet_manifest": [
                    {"local_id": 4, "orig_idx": 3, "speaker": "Marek", "reason": "uncertain_2p"},
                    {"local_id": 8, "orig_idx": 7, "speaker": "Marek", "reason": "uncertain_2p"},
                ],
            },
        },
    ]
    for idx, (s_ms, e_ms, _st, act, en_t) in enumerate(rows_en):
        ev_records.append(
            {
                "stage": "line_evolution",
                "payload": {
                    "line_id": idx,
                    "local_id": idx + 1,
                    "batch_id": 0,
                    "start_ms": s_ms,
                    "end_ms": e_ms,
                    "actor": act,
                    "en_text": en_t,
                    "linter_pl": rows_pl[idx][4],
                    "telemetry_tag": f"[Mówca: {act}]",
                    "notes_meta": {"obs13c_target_conf": 0.0},
                },
            }
        )

    ev_p = _write_events(tmp_path / "ev.jsonl", ev_records)
    res = evaluate_episode_e1(ev_p, pl_p, en_p)
    grp_flags = [f for f in res["amber_flags"] if f["code"] == "SCENE_DIAGNOSIS_GROUP_SINGULAR_CONFLICT"]
    grp_ass_indices = [f["ass_idx"] for f in grp_flags]

    # ASS#2 (STUDENTS) -> exempt; ASS#4 (Marek + contact sheet) -> exempt;
    # ASS#6 (Marek, no contact sheet) -> fires; ASS#8 (Marek + local_we_reply) -> fires!
    assert grp_ass_indices == [6, 8], f"Unexpected SCENE_DIAGNOSIS_GROUP_SINGULAR_CONFLICT indices: {grp_flags}"

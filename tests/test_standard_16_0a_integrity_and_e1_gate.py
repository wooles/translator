# -*- coding: utf-8 -*-
"""
Standard 16.0a regression test suite:
1. Post-sort 1:1 EpisodeQualityGate alignment & 1-based Whisper indexing (translator.py).
2. Isolation of speaker_tags, min/max audio slice bounds, degradation telemetry & static AST guards.
3. UserFeedback cross-series scope isolation (translator.py + user_feedback.py).
4. Atomic JSON writes, checkpoint source_fingerprint validation & SQLite WAL mode.
5. E1 Gate post-sort Main-Top pairing, INTRA_TURN_2P_GENDER_DRIFT (RED), SIGN_TRUNCATION (AMBER-SPOT),
   and amber_escalation summary header.
"""

import ast
import inspect
import json
import sqlite3
import wave
from pathlib import Path
from typing import Any, Dict, List

import numpy as np
import pysubs2
import pytest

import tools.audit_e1_gate as e1_gate


def _write_silent_wav(path: Path, duration_sec: float = 1.0, sample_rate: int = 16000) -> Path:
    n_samples = int(round(duration_sec * sample_rate))
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(np.zeros(n_samples, dtype="<i2").tobytes())
    return path


def _write_ass(path: Path, rows: List[tuple], styles: Dict[str, pysubs2.SSAStyle] = None) -> Path:
    subs = pysubs2.SSAFile()
    subs.styles["Main"] = pysubs2.SSAStyle(alignment=2)
    subs.styles["Main - Top"] = pysubs2.SSAStyle(alignment=8)
    subs.styles["Sign_Basic"] = pysubs2.SSAStyle(alignment=8)
    if styles:
        for k, v in styles.items():
            subs.styles[k] = v
    for start, end, style, name, text in rows:
        subs.events.append(pysubs2.SSAEvent(start=start, end=end, style=style, name=name, text=text))
    subs.save(str(path), encoding="utf-8")
    return path


def _write_jsonl(path: Path, records: List[Dict[str, Any]]) -> Path:
    with open(path, "w", encoding="utf-8") as f:
        for rec in records:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    return path


class _DummyPbar:
    def write(self, *args, **kwargs):
        pass

    def set_postfix_str(self, *args, **kwargs):
        pass

    def update(self, *args, **kwargs):
        pass

    def refresh(self, *args, **kwargs):
        pass


# =============================================================================
# 1. Post-sort EQG alignment + 1-based Whisper indexing
# =============================================================================

@pytest.mark.unit
def test_16_0a_sec1_post_sort_eqg_alignment_and_one_based_whisper():
    from translator import _build_post_sort_eqg_alignment

    # Source EN events in unsorted original order (index 3 is Main - Top starting earlier than 1 & 2)
    source_subs = pysubs2.SSAFile()
    source_subs.styles["Main"] = pysubs2.SSAStyle(alignment=2)
    source_subs.styles["Main - Top"] = pysubs2.SSAStyle(alignment=8)

    src_ev0 = pysubs2.SSAEvent(start=1000, end=2000, style="Main", name="PostacAlfa", text="Stay calm.")
    src_ev1 = pysubs2.SSAEvent(start=2500, end=3500, style="Main", name="PostacBeta", text="Hey there!")
    src_ev2 = pysubs2.SSAEvent(start=3500, end=5000, style="Main", name="PostacGamma", text="Be quiet.")
    src_ev3 = pysubs2.SSAEvent(start=2100, end=5000, style="Main - Top", name="PostacDelta", text="I want to teach you all.")
    source_subs.events = [src_ev0, src_ev1, src_ev2, src_ev3]

    translated_speakers = {0: "PostacAlfa", 1: "PostacBeta", 2: "PostacGamma", 3: "PostacDelta"}
    translated_addressees = {0: "PostacBeta", 1: "PostacGamma", 2: "PostacBeta", 3: "Grupa"}
    episode_whisper = {0: "落ち着け", 1: "おい", 2: "黙れ", 3: "まだ教えたいことがある"}

    # Build final events with _eqg_* source attachments + 1 synthetic VisualSignDetector event
    final_events = []
    for orig_idx, src_ev, pl_txt in [
        (0, src_ev0, "Spokojnie."),
        (1, src_ev1, "Hej!"),
        (2, src_ev2, "Cisza."),
        (3, src_ev3, "Chcę was jeszcze tyle nauczyć."),
    ]:
        ev = src_ev.copy()
        ev.text = pl_txt
        ev.addressee = translated_addressees[orig_idx]
        setattr(ev, "_eqg_master_id", orig_idx)
        setattr(ev, "_eqg_orig_idx", orig_idx)
        setattr(ev, "_eqg_source_event", src_ev)
        setattr(ev, "audio_jp", episode_whisper[orig_idx])
        final_events.append(ev)

    # Synthetic sign inserted between ev0 (1000) and ev3 (2100)
    synth_sign = pysubs2.SSAEvent(start=1800, end=2050, style="Sign_Basic", name="SIGN", text=r"{\an8}AKADEMIA")
    final_events.append(synth_sign)

    # Chronological sort: order becomes [orig 0 (1000), synth_sign (1800), orig 3 (2100), orig 1 (2500), orig 2 (3500)]
    final_events.sort(key=lambda e: e.start)

    eqg_addr, eqg_spk, eqg_whisp, eqg_src = _build_post_sort_eqg_alignment(
        final_events=final_events,
        translated_addressees=translated_addressees,
        translated_speakers=translated_speakers,
        episode_whisper_transcriptions=episode_whisper,
        source_subs=source_subs,
    )

    assert len(eqg_src.events) == 5
    assert "Main - Top" in eqg_src.styles

    # Position 0 -> orig 0
    assert eqg_spk[0] == "PostacAlfa"
    assert eqg_addr[0] == "PostacBeta"
    assert eqg_whisp[1] == "落ち着け"  # 1-based!
    assert eqg_src.events[0] is src_ev0

    # Position 1 -> synthetic sign placeholder (no addressee, no whisper)
    assert 1 not in eqg_addr
    assert 2 not in eqg_whisp
    assert eqg_src.events[1].text == ""
    assert eqg_src.events[1].start == 1800

    # Position 2 -> shifted Main - Top (orig 3)
    assert eqg_spk[2] == "PostacDelta"
    assert eqg_addr[2] == "Grupa"
    assert eqg_whisp[3] == "まだ教えたいことがある"  # 1-based!
    assert eqg_src.events[2] is src_ev3

    # Position 3 -> orig 1, Position 4 -> orig 2
    assert eqg_spk[3] == "PostacBeta" and eqg_whisp[4] == "おい" and eqg_src.events[3] is src_ev1
    assert eqg_spk[4] == "PostacGamma" and eqg_whisp[5] == "黙れ" and eqg_src.events[4] is src_ev2
    assert 0 not in eqg_whisp


# =============================================================================
# 2. speaker_tags isolation, audio slice min/max & degradation + static AST guard
# =============================================================================

@pytest.mark.unit
def test_16_0a_sec2_speaker_tags_no_prev_theft_and_local_batch_indexing():
    from translator import MultimodalTranslator

    tr = MultimodalTranslator.__new__(MultimodalTranslator)
    tr.character_registry = {}
    tr.series_bible = None
    tr.episode_scene_genders = {}
    tr.scene_is_female_only = False
    tr.scene_has_male = False

    # Line 2 (batch_id=2, event_idx=1) has NO F0 tag; line 1 (batch_id=1) has soprano tag.
    # Line 2 MUST NOT steal line 1's soprano F0 tag via fallback `.get(event_idx)`!
    ev2 = pysubs2.SSAEvent(start=3000, end=5000, name="PostacNieznana", style="Default", text="Let's go.")
    gen_out, _alerts = tr._arbitrate_speaker_gender(
        event=ev2,
        raw_phase1_gender="mężczyzna",
        batch_id=2,
        speaker_tags={1: "Głos: wysoki tembr (~250Hz: sopran żeński)"},
        whisper_transcriptions={},
        pl_candidate="Chodźmy.",
        event_idx=1,
    )
    assert gen_out != "kobieta"

    # _resolve_line_addressee must query speaker_tags by local 1-based index (cand_pos + 1 / event_idx + f_off + 1),
    # NEVER by global orig_idx and NEVER for lookback_history from a previous batch.
    seen_audio_audits: List[tuple] = []

    class _FakeBible:
        def get_character(self, name, **kwargs):
            return None

        def get_character_gender(self, name, **kwargs):
            return None

        def audit_speaker_metadata_against_audio(self, spk, audio_gender=None, scene_gender=None):
            seen_audio_audits.append((spk, audio_gender))
            if audio_gender == "MALE":
                return "MALE", True
            return None, False

    tr.series_bible = _FakeBible()
    ev_prev = pysubs2.SSAEvent(start=10000, end=12000, name="PostacPoprzednia", style="Default", text="Wait.")
    setattr(ev_prev, "_orig_idx", 99)  # Global orig_idx=99, but local batch pos=0 -> key 1
    ev_curr = pysubs2.SSAEvent(start=12200, end=14000, name="PostacBiezaca", style="Default", text="Okay.")
    setattr(ev_curr, "_orig_idx", 100)

    batch_evts = [
        (99, ev_prev, ev_prev.text, ""),
        (100, ev_curr, ev_curr.text, ""),
    ]
    # Put MALE tag ONLY at local 1-based key 1 (not at global 99 or 100), and put FEMALE poison at global 100
    speaker_tags_local = {1: "Głos: niski tembr (~115Hz: bas/baryton)", 100: "Głos: wysoki tembr (sopran)"}
    cat, _lbl = tr._resolve_line_addressee(
        event=ev_curr,
        clean_text=ev_curr.text,
        batch_events=batch_evts,
        event_idx=1,
        raw_phase1_addressee="",
        speaker_tags=speaker_tags_local,
    )
    assert ("PostacPoprzednia", "MALE") in seen_audio_audits
    assert cat == "mężczyzna"

    # Forward lookahead from event_idx=0 should use local key 2 (event_idx + 1 + 1), not global 101
    seen_audio_audits.clear()
    ev_a = pysubs2.SSAEvent(start=20000, end=21000, name="PostacBiezaca", style="Default", text="Hey.")
    setattr(ev_a, "_orig_idx", 200)
    ev_b = pysubs2.SSAEvent(start=21200, end=23000, name="PostacNastepna", style="Default", text="Yes.")
    setattr(ev_b, "_orig_idx", 201)
    cat_fwd, _ = tr._resolve_line_addressee(
        event=ev_a,
        clean_text=ev_a.text,
        batch_events=[(200, ev_a, ev_a.text, ""), (201, ev_b, ev_b.text, "")],
        event_idx=0,
        raw_phase1_addressee="",
        speaker_tags={2: "Głos: niski tembr (~110Hz: bas/baryton)", 202: "Głos: sopran"},
    )
    assert ("PostacNastepna", "MALE") in seen_audio_audits
    assert cat_fwd == "mężczyzna"


@pytest.mark.unit
def test_16_0a_sec2_audio_slice_min_max_bounds_and_span_degradation(tmp_path: Path, monkeypatch):
    import translator as tr_mod
    from translator import MultimodalTranslator, BatchTranslationResponse, SceneDiagnosis, LineTranslation

    dummy_mkv = tmp_path / "ep.mkv"
    dummy_mkv.write_bytes(b"")
    dummy_wav = _write_silent_wav(tmp_path / "slice.wav", duration_sec=2.0)

    extracted_windows: List[tuple] = []
    degradations: List[tuple] = []

    def _spy_extract(video_path, start_ms, end_ms, output_path=None):
        extracted_windows.append((start_ms, end_ms))
        return str(dummy_wav)

    monkeypatch.setattr(tr_mod, "extract_audio_slice", _spy_extract)
    monkeypatch.setattr(
        tr_mod,
        "report_degradation",
        lambda subsys, etype, detail, batch_id=None: degradations.append((subsys, etype, detail, batch_id)),
    )
    monkeypatch.setattr(tr_mod.AudioProsodyEngine, "analyze_scene_prosody", classmethod(lambda cls, **kw: {}))
    monkeypatch.setattr(tr_mod.SpeakerVoiceClassifier, "classify_scene_speakers", classmethod(lambda cls, **kw: {}))

    tr = MultimodalTranslator(api_key="mock_k0", model="gemini-4-hydrogen", enable_verifier=False)
    tr.enable_vision = False
    tr.enable_semantic_review = False
    tr.whisper = None
    tr.series_bible = None
    tr.character_registry = {}
    tr.episode_scene_genders = {}
    tr.episode_scene_polylogues = {}
    tr.episode_scene_sequences = []
    tr.profile_line_alerts = {}
    tr.scene_cuts_ms = []
    tr.black_intervals_ms = []
    tr.effective_scene_boundaries_ms = []

    def _fake_call(*a, **kw):
        tr._thread_local.last_batch_token_usage = {"cached": 500, "prompt": 600, "output": 80}
        return BatchTranslationResponse(
            scene_diagnosis=SceneDiagnosis(
                dramatic_context="Test", dialogue_flow="Test", audio_intent_check="OK", dominant_tone="Neutralny"
            ),
            translations=[
                LineTranslation(id=1, polish_text="Linia jeden.", speaker_gender="UNKNOWN", speaker_name="A"),
                LineTranslation(id=2, polish_text="Linia dwa.", speaker_gender="UNKNOWN", speaker_name="B"),
            ],
        )

    tr._call_gemini_with_retry = _fake_call

    # Case 1: Unsorted overlapping lines + span 420s (>360s old limit, <=600s new limit) -> uses min/max & succeeds
    ev1 = pysubs2.SSAEvent(start=10000, end=430000, style="Main", name="A", text="First long.")
    ev2 = pysubs2.SSAEvent(start=5000, end=20000, style="Main - Top", name="B", text="Earlier top.")
    batch_unsorted = [(0, ev1, ev1.text, ""), (1, ev2, ev2.text, "")]
    tr._process_phase1_only(
        b_idx=0, batch=batch_unsorted, untranslated_in_batch=batch_unsorted, batches=[batch_unsorted],
        video_path=str(dummy_mkv), is_ass=True, anime_meta=None, episode_profile=None,
        anime_context_str="", episode_profile_str="", series_bible_str="", manga_canon_str="",
        combined_glossary={}, all_user_rules=[], translated_results={}, history=[], pbar=_DummyPbar(),
    )
    assert extracted_windows == [(5000, 430000)]
    assert not any(d[0] == "audio_slice" for d in degradations)

    # Case 2: Span 650s (>600s limit) -> skips extraction AND explicitly reports degradation
    extracted_windows.clear()
    ev3 = pysubs2.SSAEvent(start=1000, end=5000, style="Main", name="A", text="Start.")
    ev4 = pysubs2.SSAEvent(start=645000, end=651000, style="Main", name="B", text="Very late.")
    batch_huge = [(0, ev3, ev3.text, ""), (1, ev4, ev4.text, "")]
    tr._process_phase1_only(
        b_idx=1, batch=batch_huge, untranslated_in_batch=batch_huge, batches=[batch_huge],
        video_path=str(dummy_mkv), is_ass=True, anime_meta=None, episode_profile=None,
        anime_context_str="", episode_profile_str="", series_bible_str="", manga_canon_str="",
        combined_glossary={}, all_user_rules=[], translated_results={}, history=[], pbar=_DummyPbar(),
    )
    assert extracted_windows == []
    assert any(d[0] == "audio_slice" and d[1] == "BatchSpanExceeded" and d[3] == 1 for d in degradations)


@pytest.mark.unit
def test_16_0a_sec2_static_ast_invariants_on_translator():
    import translator as tr_mod

    src = Path(tr_mod.__file__).read_text(encoding="utf-8")
    tree = ast.parse(src)

    forbidden_global_keys = {"p_orig_idx", "next_orig_idx", "orig_idx"}
    for node in ast.walk(tree):
        # Verify no bare 0-based speaker_tags.get(event_idx, ...) and no global orig_idx keys on speaker_tags
        if (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr == "get"
            and isinstance(node.func.value, ast.Name)
            and node.func.value.id == "speaker_tags"
            and node.args
        ):
            key_arg = node.args[0]
            assert not (isinstance(key_arg, ast.Name) and key_arg.id == "event_idx"), (
                f"Forbidden bare 0-based speaker_tags.get(event_idx) at line {node.lineno}"
            )
            arg_names = {n.id for n in ast.walk(key_arg) if isinstance(n, ast.Name)}
            assert not (arg_names & forbidden_global_keys), (
                f"Forbidden global speaker_tags.get key {arg_names & forbidden_global_keys} at line {node.lineno}"
            )

        # Verify no standalone anime_meta.get("title", "") (must use title_romaji / title_english)
        if (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr == "get"
            and isinstance(node.func.value, ast.Name)
            and node.func.value.id == "anime_meta"
            and len(node.args) == 2
            and isinstance(node.args[0], ast.Constant)
            and node.args[0].value == "title"
            and isinstance(node.args[1], ast.Constant)
            and node.args[1].value == ""
        ):
            pytest.fail(f"Found forbidden anime_meta.get('title', '') at line {node.lineno}")


# =============================================================================
# 3. UserFeedback cross-series isolation
# =============================================================================

@pytest.mark.unit
def test_16_0a_sec3_user_feedback_scope_isolation(tmp_path: Path):
    from user_feedback import UserFeedbackManager

    # Signature compatibility check
    sig = inspect.signature(UserFeedbackManager.find_relevant_feedback)
    assert list(sig.parameters.keys()) == ["self", "query_texts", "anime_title", "max_examples"]

    fb_path = tmp_path / "uf.json"
    fb_path.write_text(
        json.dumps(
            [
                {
                    "id": "fb_global",
                    "original_en": "Good grief",
                    "bad_pl": "Dobry smutek",
                    "good_pl": "Rety",
                    "rule_reason": "Global idiom",
                    "scope": "global",
                },
                {
                    "id": "fb_other",
                    "original_en": "Master of blades",
                    "bad_pl": "Mistrz ostrzy",
                    "good_pl": "Mistrz Szabli",
                    "rule_reason": "Series-specific",
                    "scope": "SeriaBeta",
                },
                {
                    "id": "fb_alfa",
                    "original_en": "Master of blades",
                    "bad_pl": "Mistrz ostrzy",
                    "good_pl": "Mistrz Mieczy",
                    "rule_reason": "Series-specific",
                    "scope": "SeriaAlfa",
                },
            ],
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    mgr = UserFeedbackManager(storage_path=fb_path)

    # Empty anime_title MUST block non-global rules (zero cross-series leakage)
    res_empty = mgr.find_relevant_feedback(["Master of blades"], anime_title="")
    ids_empty = {r["id"] for r in res_empty}
    assert "fb_other" not in ids_empty
    assert "fb_alfa" not in ids_empty
    assert "fb_global" in ids_empty

    # Matching series title includes ONLY that series + global, excluding other series
    res_alfa = mgr.find_relevant_feedback(["Master of blades"], anime_title="SeriaAlfa Season 2")
    ids_alfa = {r["id"] for r in res_alfa}
    assert "fb_alfa" in ids_alfa
    assert "fb_other" not in ids_alfa


# =============================================================================
# 4. Atomic JSON writes, checkpoint fingerprinting & SQLite WAL
# =============================================================================

@pytest.mark.unit
def test_16_0a_sec4_atomic_json_series_bible_and_managers(tmp_path: Path, monkeypatch):
    import series_memory as sm_mod
    from series_memory import SeriesBible

    bible_path = tmp_path / "SeriaTestowa_bible.json"
    initial_payload = {
        "anime_title": "SeriaTestowa",
        "characters": {"PostacAlfa": {"gender": "FEMALE", "priority": "P0", "has_verified_gender": True}},
        "glossary": {"Sword": "Miecz"},
        "episodes_translated": ["ep01"],
    }
    bible_path.write_text(json.dumps(initial_payload, ensure_ascii=False), encoding="utf-8")

    sb = SeriesBible.__new__(SeriesBible)
    sb.anime_title = "SeriaTestowa"
    sb.file_path = bible_path
    sb.artefakty_path = None
    sb._lock = __import__("threading").RLock()
    sb.data = dict(initial_payload)
    sb.data["glossary"] = {"Sword": "Miecz", "Shield": "Tarcza"}

    # Simulate crash mid-json.dump: original file MUST stay intact (not truncated to 0 B) and no .tmp left behind
    orig_dump = sm_mod.json.dump

    def _failing_dump(obj, fp, *args, **kwargs):
        fp.write('{"partial": ')
        fp.flush()
        raise IOError("Simulated disk full mid-write")

    monkeypatch.setattr(sm_mod.json, "dump", _failing_dump)
    sb.save()

    # Original file is still valid JSON with original content
    preserved = json.loads(bible_path.read_text(encoding="utf-8"))
    assert preserved["glossary"] == {"Sword": "Miecz"}
    assert not list(tmp_path.glob("*.tmp"))

    # Restore dump and verify normal atomic save succeeds
    monkeypatch.setattr(sm_mod.json, "dump", orig_dump)
    sb.save()
    updated = json.loads(bible_path.read_text(encoding="utf-8"))
    assert updated["glossary"]["Shield"] == "Tarcza"
    assert not list(tmp_path.glob("*.tmp"))


@pytest.mark.unit
def test_16_0a_sec4_checkpoint_fingerprint_validation_and_sqlite_wal(tmp_path: Path):
    from translator import _compute_checkpoint_source_fingerprint, _load_validated_checkpoint
    from memory import TranslationMemory

    evs_a = [
        (0, pysubs2.SSAEvent(start=1000, end=2500, text="Hello world."), "Hello world.", ""),
        (1, pysubs2.SSAEvent(start=3000, end=4500, text="Second line."), "Second line.", ""),
    ]
    evs_b = [
        (0, pysubs2.SSAEvent(start=1000, end=2500, text="Different episode!"), "Different episode!", ""),
        (1, pysubs2.SSAEvent(start=3000, end=4500, text="Second line."), "Second line.", ""),
    ]
    fp_a = _compute_checkpoint_source_fingerprint(evs_a)
    fp_b = _compute_checkpoint_source_fingerprint(evs_b)
    assert fp_a != fp_b

    # 1. Generic <stem>.json without 'translated_results' MUST be ignored
    generic_json = tmp_path / "ep01.json"
    generic_json.write_text(json.dumps({"0": "Not a checkpoint", "meta": True}), encoding="utf-8")
    p_none, d_none = _load_validated_checkpoint([generic_json], expected_fingerprint=fp_a, expected_total_lines=2)
    assert p_none is None and d_none == {}

    # 2. Stale checkpoint with mismatched source_fingerprint MUST be ignored
    cp_stale = tmp_path / "ep01.checkpoint.json"
    cp_stale.write_text(
        json.dumps(
            {
                "source_fingerprint": fp_b,
                "total_lines": 2,
                "translated_results": {"0": "Stare tłumaczenie"},
            }
        ),
        encoding="utf-8",
    )
    p_stale, _ = _load_validated_checkpoint([cp_stale], expected_fingerprint=fp_a, expected_total_lines=2)
    assert p_stale is None

    # 3. Valid checkpoint with matching fingerprint restores whisper + history + results
    cp_ok = tmp_path / "ep01_ok.checkpoint.json"
    cp_ok.write_text(
        json.dumps(
            {
                "source_fingerprint": fp_a,
                "total_lines": 2,
                "translated_results": {"0": "Witaj świecie."},
                "episode_whisper_transcriptions": {"0": "こんにちは世界"},
                "history": [{"orig_idx": 0, "en": "Hello world.", "pl": "Witaj świecie.", "speaker": "PostacAlfa"}],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    p_ok, d_ok = _load_validated_checkpoint([cp_ok], expected_fingerprint=fp_a, expected_total_lines=2)
    assert p_ok == cp_ok
    assert d_ok["translated_results"] == {0: "Witaj świecie."}
    assert d_ok["episode_whisper_transcriptions"] == {0: "こんにちは世界"}
    assert len(d_ok["history"]) == 1 and d_ok["history"][0]["pl"] == "Witaj świecie."

    # 4. Legacy .checkpoint.json without source_fingerprint still loads (backward compatibility)
    cp_legacy = tmp_path / "ep01_legacy.checkpoint.json"
    cp_legacy.write_text(json.dumps({"translated_results": {"0": "Starszy plik"}}), encoding="utf-8")
    p_leg, d_leg = _load_validated_checkpoint([cp_legacy], expected_fingerprint=fp_a, expected_total_lines=2)
    assert p_leg == cp_legacy and d_leg["translated_results"] == {0: "Starszy plik"}

    # 5. TranslationMemory uses SQLite WAL mode
    db_path = tmp_path / "tm_wal_test.db"
    tm = TranslationMemory(db_path=db_path)
    with tm._connect() as conn:
        mode = conn.execute("PRAGMA journal_mode;").fetchone()[0]
        busy = conn.execute("PRAGMA busy_timeout;").fetchone()[0]
    conn.close()
    assert str(mode).lower() == "wal"
    assert int(busy) >= 30000


# =============================================================================
# 5. E1 Gate: Main-Top pairing, INTRA_TURN_2P_GENDER_DRIFT, SIGN_TRUNCATION & summary
# =============================================================================

@pytest.mark.unit
def test_16_0a_sec5_e1_gate_main_top_pairing_gender_drift_sign_truncation_and_summary(tmp_path: Path):
    # A. Post-sort Main - Top pairing (3 shifted overlapping lines -> 3/3 exact alignment, zero false NUMBER_2P_MISMATCH)
    en_rows = [
        (1000, 2000, "Main", "PostacAlfa", "Stay calm."),
        (2500, 4000, "Main", "PostacBeta", "Hey, PostacGamma!"),
        (4000, 5800, "Main", "PostacGamma", "Be quiet."),
        (1600, 5800, "Main - Top", "PostacDelta", "I want to teach all of you so much."),
    ]
    # Sorted PL: index 1 is now PostacDelta (Main - Top, 1600-5800), index 2 is PostacBeta, index 3 is PostacGamma
    pl_rows = [
        (1000, 2000, "Main", "PostacAlfa", "Spokojnie."),
        (1600, 5800, "Main - Top", "PostacDelta", "Chcę was jeszcze tyle nauczyć."),
        (2500, 4000, "Main", "PostacBeta", "Hej, PostacGamma!"),
        (4000, 5800, "Main", "PostacGamma", "Zamknij się."),
    ]
    ev_records = [
        {"stage": "cli_init", "payload": {"cli_args": {"use_whisper": False}, "models": {"phase1_model": "gemini-4-hydrogen"}}},
        {
            "stage": "series_bible",
            "payload": {
                "characters": {
                    "PostacAlfa": {"gender": "FEMALE", "priority": "P0", "has_verified_gender": True},
                    "PostacBeta": {"gender": "FEMALE", "priority": "P0", "has_verified_gender": True},
                    "PostacGamma": {"gender": "FEMALE", "priority": "P0", "has_verified_gender": True},
                    "PostacDelta": {"gender": "MALE", "priority": "P0", "has_verified_gender": True},
                }
            },
        },
        # line_evolution logged in original UNSORTED order (line_id 1=Beta, 2=Gamma, 3=Delta Main-Top)
        {
            "stage": "line_evolution",
            "payload": {
                "line_id": 0, "start_ms": 1000, "end_ms": 2000, "style": "Main",
                "actor": "PostacAlfa", "raw_actor": "PostacAlfa", "en_text": "Stay calm.",
                "linter_pl": "Spokojnie.", "telemetry_tag": "[Mówca: PostacAlfa (FEMININE)]",
            },
        },
        {
            "stage": "line_evolution",
            "payload": {
                "line_id": 1, "start_ms": 2500, "end_ms": 4000, "style": "Main",
                "actor": "PostacBeta", "raw_actor": "PostacBeta", "en_text": "Hey, PostacGamma!",
                "linter_pl": "Hej, PostacGamma!",
                "telemetry_tag": "[Mówca: PostacBeta (FEMININE) | Adresat: PostacGamma (FEMININE)]",
            },
        },
        {
            "stage": "line_evolution",
            "payload": {
                "line_id": 2, "start_ms": 4000, "end_ms": 5800, "style": "Main",
                "actor": "PostacGamma", "raw_actor": "PostacGamma", "en_text": "Be quiet.",
                "linter_pl": "Zamknij się.",
                "telemetry_tag": "[Mówca: PostacGamma (FEMININE) | Adresat: PostacBeta (FEMININE)]",
            },
        },
        {
            "stage": "line_evolution",
            "payload": {
                "line_id": 3, "start_ms": 1600, "end_ms": 5800, "style": "Main - Top",
                "actor": "PostacDelta", "raw_actor": "PostacDelta", "en_text": "I want to teach all of you so much.",
                "linter_pl": "Chcę was jeszcze tyle nauczyć.",
                "telemetry_tag": "[Mówca: PostacDelta (MASCULINE) | Adresat_2os: Grupa]",
            },
        },
    ]
    en_p = _write_ass(tmp_path / "pair.en.ass", en_rows)
    pl_p = _write_ass(tmp_path / "pair.pl.ass", pl_rows)
    ev_p = _write_jsonl(tmp_path / "pair_events.jsonl", ev_records)

    # Direct check of _align_line_evolutions: all 3 shifted lines match their exact actor/track
    subs_pl = pysubs2.load(str(pl_p), encoding="utf-8")
    le_map = {r["payload"]["line_id"]: r["payload"] for r in ev_records if r["stage"] == "line_evolution"}
    aligned = e1_gate._align_line_evolutions(subs_pl.events, le_map)
    assert aligned[1]["actor"] == "PostacDelta"
    assert aligned[2]["actor"] == "PostacBeta"
    assert aligned[3]["actor"] == "PostacGamma"

    rep_pair = e1_gate.evaluate_episode_e1(ev_p, pl_p, en_p)
    assert not any(f["code"] == "NUMBER_2P_MISMATCH" for f in rep_pair["amber_flags"])
    assert rep_pair["status"] == "GREEN"

    # B. INTRA_TURN_2P_GENDER_DRIFT (RED) — positive & negative cases
    drift_pos_items = [
        # Pair 1: past -łeś + copula predicate adjective across \N and degree modifier
        {"id": 0, "speaker": "PostacAlfa", "start_ms": 1000, "end_ms": 3000, "pl": r"Widzę, że ciężko się\Nulepszyłeś."},
        {"id": 1, "speaker": "PostacAlfa", "start_ms": 3400, "end_ms": 5400, "pl": r"Nawet wtedy jesteś\Nco najwyżej przeciętna."},
        # Intervening different speaker breaks turn
        {"id": 2, "speaker": "PostacBeta", "start_ms": 6000, "end_ms": 7000, "pl": "Co?"},
        # 3-line turn: feminine 2P on line 3, neutral 3P on line 4, masculine 2P on line 5
        {"id": 3, "speaker": "PostacGamma", "start_ms": 7100, "end_ms": 10000, "pl": "Pierwotnie to ty miałaś być tą barierą."},
        {"id": 4, "speaker": "PostacGamma", "start_ms": 10800, "end_ms": 13000, "pl": "Ale teraz inny wojownik przejął ten los."},
        {"id": 5, "speaker": "PostacGamma", "start_ms": 13000, "end_ms": 15500, "pl": "A raczej ty mu go narzuciłeś."},
    ]
    drift_flags = e1_gate._detect_intra_turn_2p_gender_drift(drift_pos_items)
    assert len(drift_flags) == 2
    assert all(f["code"] == "INTRA_TURN_2P_GENDER_DRIFT" for f in drift_flags)
    assert "ASS#1, ASS#2" in drift_flags[0]["snippet"]
    assert "ASS#4, ASS#6" in drift_flags[1]["snippet"]

    # Negatives: vocative addressee switch, 2P plural (-liście/-łyście), gap > 2500ms, quoted speech
    drift_neg_items = [
        # Explicit vocative switch on second line -> different addressees -> NO drift
        {"id": 0, "speaker": "PostacAlfa", "start_ms": 1000, "end_ms": 2500, "pl": "Marku, świetnie to zrobiłeś."},
        {"id": 1, "speaker": "PostacAlfa", "start_ms": 2800, "end_ms": 4200, "pl": "Anno, jesteś naprawdę dzielna."},
        # 2P plural forms -> excluded -> NO drift
        {"id": 2, "speaker": "PostacBeta", "start_ms": 10000, "end_ms": 12000, "pl": "Zrobiliście to świetnie."},
        {"id": 3, "speaker": "PostacBeta", "start_ms": 12300, "end_ms": 14000, "pl": "Mogłybyście pomóc."},
        # Gap > 2500ms -> separate turns -> NO drift
        {"id": 4, "speaker": "PostacGamma", "start_ms": 20000, "end_ms": 22000, "pl": "Zrobiłeś błąd."},
        {"id": 5, "speaker": "PostacGamma", "start_ms": 26000, "end_ms": 28000, "pl": "Jesteś gotowa."},
        # Quoted speech masked -> NO drift
        {"id": 6, "speaker": "PostacDelta", "start_ms": 30000, "end_ms": 32000, "pl": "Powiedziałeś jej: „jesteś słaba”."},
    ]
    assert e1_gate._detect_intra_turn_2p_gender_drift(drift_neg_items) == []

    # C. SIGN_TRUNCATION (AMBER-SPOT) — positive with inline color tags vs negative full 2-line translation
    en_sign_rows = [
        (
            1000, 4000, "Sign_Basic", "Sign",
            r"{\an8}T{\3c&HB3571A&}h{\3c&HB35621&}e Great Northern Academy\N{\c&H000000&}Shall Stand Forever",
        ),
        (
            5000, 8000, "Sign_Basic", "Sign",
            r"{\an8}The Great Northern Academy\NShall Stand Forever",
        ),
    ]
    pl_sign_rows = [
        (1000, 4000, "Sign_Basic", "Sign", r"{\an8}Wielka Akademia"),  # 1 line, 14 alnum < 50% of 40 alnum -> AMBER
        (5000, 8000, "Sign_Basic", "Sign", r"{\an8}Wielka Akademia Północy\NPrzetrwa Na Wieki"),  # 2 lines -> OK
    ]
    ev_sign = _write_jsonl(
        tmp_path / "sign_events.jsonl",
        [
            {"stage": "cli_init", "payload": {"cli_args": {"use_whisper": False}}},
            {"stage": "line_evolution", "payload": {"line_id": 0, "start_ms": 1000, "end_ms": 4000, "is_sign": True, "en_text": en_sign_rows[0][4], "linter_pl": pl_sign_rows[0][4]}},
            {"stage": "line_evolution", "payload": {"line_id": 1, "start_ms": 5000, "end_ms": 8000, "is_sign": True, "en_text": en_sign_rows[1][4], "linter_pl": pl_sign_rows[1][4]}},
        ],
    )
    rep_sign = e1_gate.evaluate_episode_e1(
        ev_sign,
        _write_ass(tmp_path / "sign.pl.ass", pl_sign_rows),
        _write_ass(tmp_path / "sign.en.ass", en_sign_rows),
    )
    trunc_flags = [f for f in rep_sign["amber_flags"] if f["code"] == "SIGN_TRUNCATION"]
    assert len(trunc_flags) == 1
    assert trunc_flags[0]["ass_idx"] == 1

    # D. Amber escalation summary clarity (0 RED + >=4 AMBER -> RED, exit_code=1, amber_escalation>=4)
    en_esc_rows = [
        (i * 4000, i * 4000 + 3000, "Sign_Basic", "Sign", r"{\an8}The Great Northern Academy\NShall Stand Forever")
        for i in range(4)
    ]
    pl_esc_rows = [
        (i * 4000, i * 4000 + 3000, "Sign_Basic", "Sign", r"{\an8}Wielka Akademia")
        for i in range(4)
    ]
    ev_esc = _write_jsonl(
        tmp_path / "esc_events.jsonl",
        [{"stage": "cli_init", "payload": {"cli_args": {"use_whisper": False}}}]
        + [
            {"stage": "line_evolution", "payload": {"line_id": i, "start_ms": i * 4000, "end_ms": i * 4000 + 3000, "is_sign": True, "en_text": en_esc_rows[i][4], "linter_pl": pl_esc_rows[i][4]}}
            for i in range(4)
        ],
    )
    rep_esc = e1_gate.evaluate_episode_e1(
        ev_esc,
        _write_ass(tmp_path / "esc.pl.ass", pl_esc_rows),
        _write_ass(tmp_path / "esc.en.ass", en_esc_rows),
    )
    assert len(rep_esc["red_flags"]) == 0
    assert len(rep_esc["amber_flags"]) >= 4
    assert rep_esc["status"] == "RED"
    assert rep_esc["exit_code"] == 1
    assert "(exit_code=1, amber_escalation>=4)" in rep_esc["summary"]

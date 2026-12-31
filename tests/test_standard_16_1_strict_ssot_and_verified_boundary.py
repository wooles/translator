# -*- coding: utf-8 -*-
"""
Standard 16.1: Całodomenowa Eliminacja Wszystkich 28 Wykrytych Błędów Deterministycznych,
Jednolity SSOT Wszystkich Węzłów Decyzyjnych oraz Czysta Granica Offline vs LLM.
"""
import ast
import json
import math
import re
import struct
import wave
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import pysubs2
import pytest


REPO_ROOT = Path(__file__).resolve().parent.parent


# =============================================================================
# 1. AST INVARIANT SUITE (statyczna weryfikacja plików produkcyjnych)
# =============================================================================


@pytest.mark.unit
def test_16_1_ast_subprocess_run_always_has_timeout():
    for rel_path in ("extract.py", "profiler.py"):
        src = (REPO_ROOT / rel_path).read_text(encoding="utf-8")
        tree = ast.parse(src, filename=rel_path)
        missing = []
        for node in ast.walk(tree):
            if isinstance(node, ast.Call):
                fn = node.func
                if (
                    isinstance(fn, ast.Attribute)
                    and fn.attr == "run"
                    and isinstance(fn.value, ast.Name)
                    and fn.value.id == "subprocess"
                ):
                    kw_names = {kw.arg for kw in node.keywords if kw.arg}
                    if "timeout" not in kw_names:
                        missing.append(f"{rel_path}:{node.lineno}")
        assert not missing, f"subprocess.run without timeout=: {missing}"


@pytest.mark.unit
def test_16_1_ast_no_regex_word_boundary_or_substring_bypass():
    pat = re.compile(r"re\.search\(.*\\b.*\).*\bor\b.*\bin\b")
    for rel_path in ("whisper_disambiguator.py", "translator.py"):
        lines = (REPO_ROOT / rel_path).read_text(encoding="utf-8").splitlines()
        hits = [f"{rel_path}:{i}" for i, line in enumerate(lines, 1) if pat.search(line)]
        assert not hits, f"Found regex-or-substring bypass: {hits}"


@pytest.mark.unit
def test_16_1_ast_no_wrong_speaker_tags_indexing():
    src = (REPO_ROOT / "translator.py").read_text(encoding="utf-8")
    tree = ast.parse(src, filename="translator.py")
    bad_hits = []
    for node in ast.walk(tree):
        # speaker_tags[event_idx]
        if isinstance(node, ast.Subscript):
            if isinstance(node.value, ast.Name) and node.value.id == "speaker_tags":
                if isinstance(node.slice, ast.Name) and node.slice.id in ("event_idx", "p_orig_idx", "next_orig_idx"):
                    bad_hits.append(f"subscript speaker_tags[{node.slice.id}] at L{node.lineno}")
        # speaker_tags.get(event_idx / p_orig_idx / next_orig_idx)
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
            if (
                node.func.attr == "get"
                and isinstance(node.func.value, ast.Name)
                and node.func.value.id == "speaker_tags"
                and node.args
            ):
                arg0 = node.args[0]
                if isinstance(arg0, ast.Name) and arg0.id in ("event_idx", "p_orig_idx", "next_orig_idx"):
                    bad_hits.append(f"speaker_tags.get({arg0.id}) at L{node.lineno}")
                elif isinstance(arg0, ast.BinOp):
                    names_in_arg = {n.id for n in ast.walk(arg0) if isinstance(n, ast.Name)}
                    if names_in_arg & {"p_orig_idx", "next_orig_idx"}:
                        bad_hits.append(f"speaker_tags.get(orig_idx expr) at L{node.lineno}")
    assert not bad_hits, f"Bad speaker_tags indexing in translator.py: {bad_hits}"


@pytest.mark.unit
def test_16_1_ast_no_garbage_literals_and_no_llm_global_feedback():
    tr_src = (REPO_ROOT / "translator.py").read_text(encoding="utf-8")
    wdd_src = (REPO_ROOT / "whisper_disambiguator.py").read_text(encoding="utf-8")
    assert '" glass"' not in tr_src and "' glass'" not in tr_src
    assert "あtai" not in wdd_src
    assert 'getattr(self, "f0_by_line", None)' not in tr_src

    tree = ast.parse(tr_src, filename="translator.py")
    # 1. No batch_response.characters_identified -> _register_character_safe
    for node in ast.walk(tree):
        if isinstance(node, ast.Attribute) and node.attr == "characters_identified":
            if isinstance(node.value, ast.Name) and node.value.id == "batch_response":
                pytest.fail(f"Found LLM->global feedback batch_response.characters_identified at L{node.lineno}")

    # 2. No post-batch self.episode_scene_genders[...] = ... inside _record_batch_results
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef) and node.name == "_record_batch_results":
            for sub in ast.walk(node):
                if isinstance(sub, ast.Assign):
                    for tgt in sub.targets:
                        if isinstance(tgt, ast.Subscript) and isinstance(tgt.value, ast.Attribute):
                            if tgt.value.attr == "episode_scene_genders":
                                pytest.fail(f"Found post-batch self.episode_scene_genders mutation at L{sub.lineno}")


@pytest.mark.unit
def test_16_1_ast_translate_file_init_order():
    tr_src = (REPO_ROOT / "translator.py").read_text(encoding="utf-8")
    tree = ast.parse(tr_src, filename="translator.py")
    tf_node = None
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef) and node.name == "translate_file":
            tf_node = node
            break
    assert tf_node is not None

    ssot_line = None
    cache_bake_line = None
    precompute_line = None
    brief_call_lines = []
    for sub in ast.walk(tf_node):
        if isinstance(sub, ast.Call):
            if isinstance(sub.func, ast.Attribute) and sub.func.attr == "build_episode_gender_ssot":
                ssot_line = min(ssot_line, sub.lineno) if ssot_line else sub.lineno
            if isinstance(sub.func, ast.Attribute) and sub.func.attr == "ensure_cache_ready":
                cache_bake_line = min(cache_bake_line, sub.lineno) if cache_bake_line else sub.lineno
            if isinstance(sub.func, ast.Attribute) and sub.func.attr == "_precompute_episode_scene_genders":
                precompute_line = min(precompute_line, sub.lineno) if precompute_line else sub.lineno
            if isinstance(sub.func, ast.Name) and sub.func.id == "format_lean_episode_brief":
                brief_call_lines.append(sub.lineno)

    assert ssot_line is not None, "build_episode_gender_ssot call not found in translate_file"
    assert cache_bake_line is not None, "ensure_cache_ready call not found in translate_file"
    assert precompute_line is not None, "_precompute_episode_scene_genders call not found in translate_file"
    assert len(brief_call_lines) == 1, f"Expected exactly 1 format_lean_episode_brief call, got {brief_call_lines}"
    assert ssot_line < brief_call_lines[0] < cache_bake_line < precompute_line, (
        f"Wrong init order: ssot={ssot_line}, brief={brief_call_lines[0]}, "
        f"cache={cache_bake_line}, precompute={precompute_line}"
    )


# =============================================================================
# 2. SEKCJA 1: DETERMINISTYCZNE NARZĘDZIA WEJŚCIOWE
# =============================================================================


@pytest.mark.unit
def test_16_1_sec1_srt_and_whisper_sign_token_boundaries():
    from extract import _is_srt_non_dialogue_event
    from whisper_engine import _is_sign_whisper_event

    for char_name in ("Edward", "Fred", "Ted", "Alfred", "Sophia", "Cooper", "Leopold"):
        ev = pysubs2.SSAEvent(start=1000, end=3000, style="Default", name=char_name, text="Hello there.")
        assert _is_srt_non_dialogue_event(ev) is False, f"{char_name} falsely classified as non-dialogue"
        assert _is_sign_whisper_event(ev) is False, f"{char_name} falsely classified as whisper sign"

    for non_diag_style in ("OP", "ED", "Sign_Basic", "ep title"):
        ev = pysubs2.SSAEvent(start=1000, end=3000, style=non_diag_style, name="", text="Opening")
        assert _is_srt_non_dialogue_event(ev) is True, f"{non_diag_style} not detected as non-dialogue"

    for sign_style in ("Sign_Basic", "ep title", "Title", "Caption", "Credits"):
        ev = pysubs2.SSAEvent(start=1000, end=3000, style=sign_style, name="", text="Chapter 1")
        assert _is_sign_whisper_event(ev) is True, f"{sign_style} not detected as whisper sign"


@pytest.mark.unit
def test_16_1_sec1_whisper_no_word_ts_cross_speaker_isolation(tmp_path):
    from whisper_engine import JapaneseWhisperEngine

    # Create a short valid 16kHz mono PCM16 WAV (6 seconds)
    wav_path = tmp_path / "scene.wav"
    sr = 16000
    n_samples = sr * 6
    with wave.open(str(wav_path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(b"\x00\x00" * n_samples)

    import threading
    eng = JapaneseWhisperEngine.__new__(JapaneseWhisperEngine)
    eng.model_size = "kotoba-tech/kotoba-whisper-v2.0-faster"
    eng.last_error = None
    eng.failed_batches_count = 0
    eng._infer_lock = threading.Lock()

    seg_mock = SimpleNamespace(start=1.0, end=3.1, text="行こうぜ", words=None)
    eng.model = MagicMock()
    eng.model.transcribe.return_value = ([seg_mock], SimpleNamespace())
    eng._initialize_model = lambda: None

    ev_a = pysubs2.SSAEvent(start=1000, end=3000, name="Marek", text="Let's go.")
    ev_b = pysubs2.SSAEvent(start=2700, end=5000, name="Anna", text="Wait for me.")
    res = eng.transcribe_batch_scene(
        scene_wav_path=str(wav_path),
        batch_start_ms=0,
        events=[(1, ev_a), (2, ev_b)],
    )
    assert res[1] == "行こうぜ"
    assert res.get(2, "") == "", f"Segment leaked across different speakers into ev_b: {res}"


@pytest.mark.unit
def test_16_1_sec1_prosody_single_wav_load_and_threshold(tmp_path, monkeypatch):
    from prosody_engine import AudioProsodyEngine

    wav_path = tmp_path / "prosody.wav"
    sr = 16000
    dur_s = 12
    samples = [int(6000 * math.sin(2 * math.pi * 220 * i / sr)) for i in range(sr * dur_s)]
    with wave.open(str(wav_path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(struct.pack("<" + "h" * len(samples), *samples))

    open_calls = []
    real_wave_open = wave.open

    def spy_wave_open(*args, **kwargs):
        open_calls.append(args[0] if args else None)
        return real_wave_open(*args, **kwargs)

    monkeypatch.setattr(wave, "open", spy_wave_open)

    events = [
        (i + 1, pysubs2.SSAEvent(start=i * 1000, end=i * 1000 + 800, name="Marek", text=f"Line {i}"))
        for i in range(10)
    ]
    tags = AudioProsodyEngine.analyze_scene_prosody(str(wav_path), batch_start_ms=0, events=events)
    assert len(open_calls) == 1, f"Expected 1 wave.open call for 10 lines, got {len(open_calls)}"
    assert len(tags) == 10

    # Unified threshold energy_std > 1.15 -> 0.95 must NOT trigger false breakdown
    assert AudioProsodyEngine.detect_emotional_breakdown(prosody_tag="", whisper_text="", energy_std=0.95) is None
    assert AudioProsodyEngine.detect_emotional_breakdown(prosody_tag="", whisper_text="", energy_std=1.30) is not None


@pytest.mark.unit
def test_16_1_sec1_sign_detector_closes_pil_handle_before_unlink(tmp_path, monkeypatch):
    from PIL import Image
    import sign_detector as sd_mod

    frame_file = tmp_path / "temp_gap_frame.png"
    Image.new("RGB", (64, 64), color=(20, 30, 40)).save(frame_file)
    dummy_video = tmp_path / "dummy.mkv"
    dummy_video.write_bytes(b"fake_video")

    monkeypatch.setattr(sd_mod, "extract_frame_at_timestamp", lambda *a, **kw: str(frame_file))

    fake_resp = SimpleNamespace(
        text=json.dumps({
            "is_title_or_banner": False,
            "original_text": "",
            "translation_pl": "",
            "banner_type": "sign",
            "screen_region": "top",
        })
    )
    fake_client = SimpleNamespace(models=SimpleNamespace(generate_content=lambda **kw: fake_resp))

    res = sd_mod.VisualSignDetector.detect_signs_in_gaps(
        video_path=str(dummy_video),
        gaps=[(1000, 6000)],
        client=fake_client,
        model="gemini-4-hydrogen",
    )
    assert res == []
    assert not frame_file.exists(), "Temp frame file was not deleted (file handle leak on Windows)"


@pytest.mark.unit
def test_16_1_sec1_whisper_disambiguator_strict_tokens_and_1p_self_id():
    from whisper_disambiguator import WhisperDisambiguator

    # Negative speaker self-ID cases
    r_bro = WhisperDisambiguator.disambiguate_line(clean_en="My big brother is very strong.", jp_audio="", speaker="Anna")
    assert r_bro.speaker_gender not in ("MALE", "CHILD_MALE")

    r_girl = WhisperDisambiguator.disambiguate_line(clean_en="You too, little girl?", jp_audio="", speaker="Marek")
    assert r_girl.speaker_gender not in ("FEMALE", "CHILD_FEMALE")

    # Negative Japanese substring cases (must NEVER trigger false flags)
    for neg_jp in ("chanto shite", "shunkan ni", "kureru yo", "koitsu da", "omoshiroi ne", "jibun de", "uchi ni kaeru", "koto da", "kuni e"):
        r_neg = WhisperDisambiguator.disambiguate_line(clean_en="Okay.", jp_audio=neg_jp, speaker="PostacX")
        assert r_neg.speaker_gender is None, f"False speaker_gender on '{neg_jp}': {r_neg.speaker_gender}"
        assert r_neg.addressee_gender is None, f"False addressee_gender on '{neg_jp}': {r_neg.addressee_gender}"

    # Positive preserved contracts
    r_boy = WhisperDisambiguator.disambiguate_line(clean_en="I am just a boy!", jp_audio="Boku ga yattanda!", speaker="Chlopiec")
    assert r_boy.speaker_gender == "MALE"
    assert r_boy.speaker_age_class == "CHILD_MALE"

    r_ore = WhisperDisambiguator.disambiguate_line(clean_en="I was there.", jp_audio="ore ga soko ni ita", speaker="Marek")
    assert r_ore.speaker_gender == "MALE"

    r_uchi = WhisperDisambiguator.disambiguate_line(clean_en="I don't know.", jp_audio="uchi wa shiranai yo", speaker="Anna")
    assert r_uchi.speaker_gender == "FEMALE"

    r_chan = WhisperDisambiguator.disambiguate_line(clean_en="Hey Sakura!", jp_audio="Sakura-chan, matte!", speaker="Marek")
    assert r_chan.addressee_gender == "FEMALE"

    r_koi = WhisperDisambiguator.disambiguate_line(clean_en="Come here.", jp_audio="koko e koi", speaker="Marek")
    assert r_koi.speaker_gender == "MALE"


@pytest.mark.unit
def test_16_1_sec1_detect_audio_discrepancy_and_arbitrate_ore_substring():
    from translator import detect_audio_discrepancy, MultimodalTranslator

    assert detect_audio_discrepancy("", "Ma pani rację.", "You're right.") is None
    assert detect_audio_discrepancy("   ", "Ma pan rację.", "You're right.") is None

    tr = MultimodalTranslator.__new__(MultimodalTranslator)
    tr.character_registry = {}
    tr.series_bible = None
    tr.episode_scene_genders = {}
    tr.episode_gender_ssot = None
    tr.scene_is_female_only = False
    tr.scene_has_male = False

    for false_ore in ("soreha uso da", "korega hontou", "soredemo iku"):
        ev = pysubs2.SSAEvent(start=1000, end=2500, name="PostacNieznana", text="Even so.")
        g_res, _ = tr._arbitrate_speaker_gender(
            event=ev,
            raw_phase1_gender="",
            batch_id=1,
            speaker_tags={},
            whisper_transcriptions={1: false_ore},
            pl_candidate="",
        )
        assert g_res == "UNKNOWN", f"False jp_male_marker on '{false_ore}': got {g_res}"


# =============================================================================
# 3. SEKCJA 2: GRANICA ŹRÓDEŁ ZEWNĘTRZNYCH, P0 I AUDIT E1
# =============================================================================


@pytest.mark.unit
def test_16_1_sec2_gemini_parametric_and_series_bible_p0_closure(tmp_path):
    from metadata import fetch_gemini_metadata
    from series_memory import SeriesBible

    fake_resp = SimpleNamespace(
        text=json.dumps({
            "title_romaji": "Testowy Tytul",
            "title_english": "Test Title",
            "genres": ["Action"],
            "characters": [{"name": "Kaito", "gender": "mężczyzna", "gender_raw": "MALE", "role": "Bohater"}],
        })
    )
    fake_client = SimpleNamespace(models=SimpleNamespace(generate_content=lambda **kw: fake_resp))
    meta = fetch_gemini_metadata("Test Title", client=fake_client)
    assert meta is not None
    assert meta["source"] == "gemini_parametric"
    assert meta["is_parametric_fallback"] is True
    assert meta["characters"][0]["has_verified_gender"] is False
    assert meta["characters"][0]["priority"] == "P1"
    assert meta["characters"][0]["gender_source"] == "gemini_parametric"

    sb = SeriesBible(anime_title="SeriaParamTest", storage_dir=tmp_path)
    sb.synchronize_from_metadata_and_profile(anilist_meta=meta, episode_profile=None)
    k_rec = sb.data["characters"]["Kaito"]
    assert k_rec["priority"] == "P1"
    assert k_rec["has_verified_gender"] is False
    assert k_rec["gender_source"] == "gemini_parametric"

    # Reconstructions from declensions/relations and reconciliation must NEVER promote P1 / heuristic to P0
    sb.data["declensions"]["Marek"] = {"M": "Marek", "gender": "MALE"}
    sb.data["relations"]["Marek -> Elena"] = {
        "description": "Zwrot: 'ty' (brat -> siostra) [KOBIETA (Adresat) - wymóg form żeńskich]"
    }
    sb.data["characters"]["Sora"] = {
        "gender": "FEMALE",
        "grammatical_gender": "FEMININE",
        "priority": "P1",
        "has_verified_gender": False,
        "confidence": 0.80,
        "gender_source": "f0_audio",
        "description": "postać (f0_audio)",
    }
    sb.data["relations"]["Marek -> Sora"] = {
        "description": "Zwrot: 'ty' (brat -> siostra) [KOBIETA (Adresat) - wymóg form żeńskich]"
    }
    sb._sanitize_loaded_bible_in_ram()
    sb._reconcile_registry_gender_in_memory(episode_profile=None)

    assert sb.data["characters"]["Marek"]["priority"] == "P1"
    assert sb.data["characters"]["Marek"]["has_verified_gender"] is False
    assert sb.data["characters"]["Elena"]["priority"] == "P1"
    assert sb.data["characters"]["Elena"]["has_verified_gender"] is False
    assert sb.data["characters"]["Sora"]["priority"] == "P1"
    assert sb.data["characters"]["Sora"]["has_verified_gender"] is False


@pytest.mark.unit
def test_16_1_sec2_manga_canon_trusted_domain_validation(tmp_path):
    from manga_canon import MangaCanonRegistry

    reg = MangaCanonRegistry(custom_dir=tmp_path)

    # Untrusted source_url -> MUST be rejected and NOT persisted
    bad_resp = SimpleNamespace(
        text=json.dumps({
            "has_polish_edition": True,
            "title": "Fikcyjna Seria",
            "publisher": "Blog",
            "source_url": "https://untrusted-blog.example.org/post",
            "glossary": {"Sword": "Miecz"},
        }),
        candidates=[],
    )
    bad_client = SimpleNamespace(models=SimpleNamespace(generate_content=lambda **kw: bad_resp))
    res_bad = reg.get_or_discover_canon("Fikcyjna Seria", client=bad_client)
    assert res_bad is None
    assert not list(tmp_path.glob("*.json"))

    # Trusted source_url with valid grounding chunk -> ACCEPTED
    good_chunk = SimpleNamespace(web=SimpleNamespace(uri="https://waneko.pl/seria/test"))
    good_cand = SimpleNamespace(grounding_metadata=SimpleNamespace(grounding_chunks=[good_chunk]))
    good_resp = SimpleNamespace(
        text=json.dumps({
            "has_polish_edition": True,
            "title": "Oficjalna Seria",
            "publisher": "Waneko",
            "source_url": "https://waneko.pl/seria/test",
            "glossary": {"Guild": "Gildia"},
        }),
        candidates=[good_cand],
    )
    good_client = SimpleNamespace(models=SimpleNamespace(generate_content=lambda **kw: good_resp))
    res_good = reg.get_or_discover_canon("Oficjalna Seria", client=good_client)
    assert res_good is not None
    assert res_good["publisher"] == "Waneko"
    assert res_good["source_url"] == "https://waneko.pl/seria/test"


@pytest.mark.unit
def test_16_1_sec2_en_script_1_vote_degrades_p1_and_e1_gate_red9(tmp_path):
    from series_memory import SeriesBible
    from tools.audit_e1_gate import evaluate_episode_e1

    sb = SeriesBible(anime_title="SeriaEnAudit161", storage_dir=tmp_path)
    sb.data["characters"] = {
        "Yumi": {
            "gender": "MALE",
            "grammatical_gender": "MASCULINE",
            "priority": "P1",
            "has_verified_gender": False,
            "confidence": 0.80,
            "gender_source": "whisper_audio",
            "description": "postać (whisper)",
        },
        "VerifiedHero": {
            "gender": "MALE",
            "grammatical_gender": "MASCULINE",
            "priority": "P0",
            "has_verified_gender": True,
            "confidence": 0.95,
            "source": "anilist",
            "description": "bohater",
        },
    }
    ev1 = pysubs2.SSAEvent(start=1000, end=3000, name="Marek", text="Yumi said she was ready.")
    ev2 = pysubs2.SSAEvent(start=4000, end=6000, name="Marek", text="VerifiedHero said she left.")
    ssot = sb.build_episode_gender_ssot(events=[ev1, ev2])

    # 1 unambiguous EN 3P vote degrades unverified P1 (whisper_audio) to UNKNOWN / contradicted_by_en_script
    yumi_rec = ssot.resolve("Yumi")
    assert yumi_rec is not None
    assert yumi_rec.gender == "UNKNOWN"
    assert yumi_rec.source == "contradicted_by_en_script"
    # Verified P0 needs >= 2 votes and stays MALE
    hero_rec = ssot.resolve("VerifiedHero")
    assert hero_rec is not None and hero_rec.gender == "MALE" and ssot.is_verified_p0("VerifiedHero")

    # E1 gate RED 9: P1 whisper contradiction -> NOT RED; verified P0 contradiction -> RED
    en_ass = tmp_path / "ep_en.ass"
    pl_ass = tmp_path / "ep_pl.ass"
    s_en = pysubs2.SSAFile()
    s_en.events.append(pysubs2.SSAEvent(start=1000, end=3000, name="Yumi", text="Hello."))
    s_en.save(str(en_ass))
    s_pl = pysubs2.SSAFile()
    s_pl.events.append(pysubs2.SSAEvent(start=1000, end=3000, name="Yumi", text="Cześć."))
    s_pl.save(str(pl_ass))

    ev_p1 = tmp_path / "p1_events.jsonl"
    ev_p1.write_text(
        "\n".join([
            json.dumps({"stage": "cli_init", "payload": {"models": {"phase1_model": "gemini-4-hydrogen"}}}),
            json.dumps({"stage": "profile_prepass", "payload": {"profile": {"character_dossiers": [{"name": "Yumi", "gender": "FEMALE"}]}}}),
            json.dumps({"stage": "series_bible", "payload": {"character_registry": {"Yumi": {"gender": "MALE", "priority": "P1", "has_verified_gender": False, "gender_source": "whisper_audio"}}}}),
        ]),
        encoding="utf-8",
    )
    res_p1 = evaluate_episode_e1(ev_p1, pl_ass, en_ass)
    assert not any(f["code"] == "PROFILER_BIBLE_GENDER_CONTRADICTION" for f in res_p1["red_flags"])

    ev_p0 = tmp_path / "p0_events.jsonl"
    ev_p0.write_text(
        "\n".join([
            json.dumps({"stage": "cli_init", "payload": {"models": {"phase1_model": "gemini-4-hydrogen"}}}),
            json.dumps({"stage": "profile_prepass", "payload": {"profile": {"character_dossiers": [{"name": "Yumi", "gender": "FEMALE"}]}}}),
            json.dumps({"stage": "series_bible", "payload": {"character_registry": {"Yumi": {"gender": "MALE", "priority": "P0", "has_verified_gender": True, "source": "anilist"}}}}),
        ]),
        encoding="utf-8",
    )
    res_p0 = evaluate_episode_e1(ev_p0, pl_ass, en_ass)
    assert any(f["code"] == "PROFILER_BIBLE_GENDER_CONTRADICTION" for f in res_p0["red_flags"])


# =============================================================================
# 4. SEKCJE 3 i 4: IZOLACJA KOLEJKI, F0 ASYMETRIA, LineTelemetrySSOT, 2x2,
#    SCENE_DISCOURSE, VERIFIER, SCENE_SNAPPER I EKSPORT ASS
# =============================================================================


@pytest.mark.unit
def test_16_1_sec3_queue_reset_restores_base_prompts_and_clears_state(tmp_path):
    from translator import MultimodalTranslator
    from verifier import DialogueVerifier

    tr = MultimodalTranslator.__new__(MultimodalTranslator)
    tr._base_system_prompt = "BASE_F1_PROMPT"
    tr.system_prompt = "BASE_F1_PROMPT"
    tr._episode_knowledge_cached = False
    tr.verifier = DialogueVerifier.__new__(DialogueVerifier)
    tr.verifier._base_system_prompt = "BASE_F2_PROMPT"
    tr.verifier.system_prompt = "BASE_F2_PROMPT"
    tr.verifier._episode_knowledge_cached = False
    tr.series_bible = None

    for ep in ("ep01.ass", "ep02.ass"):
        tr.system_prompt += f"\nEPISODE_DATA_{ep}"
        tr.verifier.system_prompt += f"\nEPISODE_DATA_{ep}"
        tr._episode_knowledge_cached = True
        tr.verifier._episode_knowledge_cached = True
        tr.character_registry = {"StaraPostac": "kobieta"}
        tr.episode_scene_genders = {0: "kobieta"}
        tr.scene_cuts_ms = [1000, 2000]
        tr.series_title = "StaraSeria"
        tr.episode_anonymous_ratio = 0.75

        tr._reset_episode_state_for_file(tmp_path / ep)
        assert tr.system_prompt == "BASE_F1_PROMPT"
        assert tr.verifier.system_prompt == "BASE_F2_PROMPT"
        assert tr._episode_knowledge_cached is False
        assert tr.verifier._episode_knowledge_cached is False
        assert tr.character_registry == {}
        assert tr.episode_scene_genders == {}
        assert tr.scene_cuts_ms == []
        assert tr.series_title == ""
        assert tr.episode_anonymous_ratio == 0.0


@pytest.mark.unit
def test_16_1_sec3_physical_f0_asymmetry(tmp_path):
    from translator import MultimodalTranslator
    from series_memory import SeriesBible

    sb = SeriesBible(anime_title="SeriaF0Asym", storage_dir=tmp_path)
    tr = MultimodalTranslator.__new__(MultimodalTranslator)
    tr.series_bible = sb
    tr.character_registry = {}
    tr.episode_scene_genders = {}
    tr.episode_gender_ssot = None
    tr.scene_is_female_only = False
    tr.scene_has_male = False

    # High F0 (~290 Hz) MUST NOT force acoustic_gender="kobieta" or persist FEMALE to SeriesBible
    ev_hi = pysubs2.SSAEvent(start=1000, end=2500, name="PostacWysoka", text="I'm ready.")
    g_hi, _ = tr._arbitrate_speaker_gender(
        event=ev_hi,
        raw_phase1_gender="",
        batch_id=1,
        speaker_tags={1: "Głos: wysoki tembr (~290Hz: sopran żeński / głos dziecięcy)"},
        whisper_transcriptions={},
    )
    assert g_hi == "UNKNOWN"
    assert "PostacWysoka" not in sb.data.get("characters", {})

    # Low physical F0 (<= 135 Hz, ~120 Hz) STILL yields "mężczyzna"
    ev_lo = pysubs2.SSAEvent(start=3000, end=4500, name="PostacNiska", text="I'm ready.")
    g_lo, _ = tr._arbitrate_speaker_gender(
        event=ev_lo,
        raw_phase1_gender="",
        batch_id=2,
        speaker_tags={2: "Głos: niski tembr (~120Hz: baryton/bas)"},
        whisper_transcriptions={},
    )
    assert g_lo == "mężczyzna"


@pytest.mark.unit
def test_16_1_sec4_line_telemetry_ssot_single_call_and_unverified_boundary(tmp_path, monkeypatch):
    import threading
    from translator import (
        MultimodalTranslator,
        BatchTranslationResponse,
        LineTranslation,
    )
    from series_memory import SeriesBible

    sb = SeriesBible(anime_title="SeriaSSOT161", storage_dir=tmp_path)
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
        "Kaito": {
            "gender": "MALE",
            "grammatical_gender": "MASCULINE",
            "priority": "P1",
            "has_verified_gender": False,
            "confidence": 0.80,
            "gender_source": "profiler_inference",
            "description": "niezweryfikowany",
        },
    }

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
    tr.user_feedback = MagicMock()
    tr.user_feedback.find_relevant_feedback.return_value = []
    tr.user_feedback.format_for_prompt.return_value = ""
    tr.glossary_manager = MagicMock()
    tr.glossary_manager.format_for_prompt.return_value = ""

    # Spy counters on arbitration methods
    counts = {"arb_spk": 0, "addr": 0, "tv": 0}
    orig_arb = tr._arbitrate_speaker_gender
    orig_addr = tr._resolve_line_addressee
    orig_tv = tr._resolve_sticky_tv_directive

    def spy_arb(*args, **kwargs):
        counts["arb_spk"] += 1
        return orig_arb(*args, **kwargs)

    def spy_addr(*args, **kwargs):
        counts["addr"] += 1
        return orig_addr(*args, **kwargs)

    def spy_tv(*args, **kwargs):
        counts["tv"] += 1
        return orig_tv(*args, **kwargs)

    tr._arbitrate_speaker_gender = spy_arb
    tr._resolve_line_addressee = spy_addr
    tr._resolve_sticky_tv_directive = spy_tv

    captured_prompts = []

    def fake_call_gemini(contents, schema_class, batch_idx):
        captured_prompts.append(contents[0])
        return BatchTranslationResponse(
            translations=[
                LineTranslation(id=1, polish_text="Idę tam.", speaker_gender="mężczyzna", speaker_name="Marek"),
                LineTranslation(id=2, polish_text="Zrobiłem to.", speaker_gender="mężczyzna", speaker_name="Kaito"),
            ]
        )

    tr._call_gemini_with_retry = fake_call_gemini
    tr._audit_batch0_context_cache = lambda *a, **k: None
    tr._audit_batch_context_cache = lambda *a, **k: None

    ev1 = pysubs2.SSAEvent(start=1000, end=2500, name="Marek", text="I am going there.")
    ev2 = pysubs2.SSAEvent(start=2700, end=4200, name="Kaito", text="I did it.")
    batch = [
        (0, ev1, ev1.text, ""),
        (1, ev2, ev2.text, ""),
    ]
    pbar = MagicMock()
    p1_data = tr._process_phase1_only(
        b_idx=0,
        batch=batch,
        untranslated_in_batch=batch,
        batches=[batch],
        video_path=None,
        is_ass=True,
        anime_meta=None,
        episode_profile=None,
        anime_context_str="",
        episode_profile_str="",
        series_bible_str="",
        manga_canon_str="",
        combined_glossary={},
        all_user_rules=[],
        history=[],
        pbar=pbar,
    )

    # Exactly 1 call per line across F1 + F2 preparation!
    assert counts["addr"] == 2, f"Expected 1 _resolve_line_addressee call per line (2), got {counts['addr']}"
    assert counts["tv"] == 2, f"Expected 1 _resolve_sticky_tv_directive call per line (2), got {counts['tv']}"
    assert counts["arb_spk"] <= 2

    p1_items = p1_data["pass1_items"]
    assert len(p1_items) == 2
    f1_prompt = captured_prompts[0]

    # Line 1 (verified P0 Marek): MASCULINE emitted & identical in F1 and F2
    assert p1_items[0]["speaker_gender_verified"] is True
    assert "Mówca: Marek (MASCULINE)" in p1_items[0]["telemetry_tag"]
    assert p1_items[0]["telemetry_tag"] in f1_prompt

    # Line 2 (unverified P1 Kaito): NO categorical (MASCULINE)/(FEMININE), neutral verification note, identical in F1 and F2
    assert p1_items[1]["speaker_gender_verified"] is False
    assert p1_items[1]["speaker_gender"] is None
    assert "Mówca: Kaito (MASCULINE)" not in p1_items[1]["telemetry_tag"]
    assert "Mówca: Kaito (FEMININE)" not in p1_items[1]["telemetry_tag"]
    assert "płeć niezweryfikowana" in p1_items[1]["telemetry_tag"]
    assert p1_items[1]["telemetry_tag"] in f1_prompt


@pytest.mark.unit
def test_16_1_sec4_contact_sheet_unverified_gender_and_lean_brief_ssot(tmp_path):
    from contact_sheet_builder import select_2p_contact_sheet_targets
    from profiler import format_lean_episode_brief
    from series_memory import SeriesBible

    ev = pysubs2.SSAEvent(start=1000, end=3000, name="Kaito", text="I found the key.")
    targets = select_2p_contact_sheet_targets(
        batch_events=[(0, ev, ev.text, "")],
        line_metadata=[{
            "orig_idx": 0,
            "is_sign": False,
            "is_song": False,
            "is_internal_monologue": False,
            "is_mixed_scene": False,
            "is_2p_line": False,
            "is_generic_2p": False,
            "is_uncertain_2p": False,
            "is_uncertain_2p_number": False,
            "is_unverified_gender_line": True,
            "speaker": "Kaito",
        }],
        max_targets=4,
    )
    assert len(targets) == 1
    assert targets[0].reason == "unverified_gender_visual"

    # format_lean_episode_brief with gender_ssot enforces P0 & hides unverified Profiler guess
    sb = SeriesBible(anime_title="BriefSSOT161", storage_dir=tmp_path)
    sb.data["characters"] = {
        "Marek": {"gender": "MALE", "priority": "P0", "has_verified_gender": True, "confidence": 0.98, "source": "anilist"},
        "Kaito": {"gender": "MALE", "priority": "P1", "has_verified_gender": False, "confidence": 0.80, "gender_source": "profiler_inference"},
    }
    ssot = sb.build_episode_gender_ssot(events=[])
    fake_profile = {
        "show_name": "SeriaTest",
        "character_dossiers": [
            {"name": "Marek", "gender": "FEMALE", "age_and_role": "rycerz", "speech_style_pl": "szorstki"},
            {"name": "Kaito", "gender": "FEMALE", "age_and_role": "zwiadowca", "speech_style_pl": "swobodny"},
        ],
    }
    brief = format_lean_episode_brief(fake_profile, gender_ssot=ssot)
    assert "  - Marek: MALE (rycerz)" in brief
    assert "  - Kaito: (płeć niezweryfikowana — weryfikuj z audio/kadru) (zwiadowca)" in brief
    assert "OCHRONA PŁCI (Kaito)" not in brief
    assert "Styl i idiolekt: swobodny" in brief


@pytest.mark.unit
def test_16_1_sec4_scene_discourse_and_verifier_p0_boundary(tmp_path):
    from scene_discourse import (
        is_sign_or_title_item,
        classify_we_group_gender,
        classify_you_group_gender,
        SceneDiscourseGraph,
    )
    from series_memory import SeriesBible
    from verifier import DialogueVerifier, LeanRefinedBatchResponse, LeanRefinedLine

    # 1. Actor names containing 'card' are NOT signs
    for actor_name in ("Ricard", "Picard", "Ricardo"):
        ev = pysubs2.SSAEvent(start=1000, end=2500, style="Default", name=actor_name, text="Ready!")
        assert is_sign_or_title_item(ev) is False, f"{actor_name} falsely matched as sign/card"
    ev_card = pysubs2.SSAEvent(start=1000, end=2500, style="Title Card", name="", text="Act I")
    assert is_sign_or_title_item(ev_card) is True

    # 2. Unverified P1 MALE (conf=0.80) MUST NOT flip We/You group to VIRILE
    sb = SeriesBible(anime_title="Discourse161", storage_dir=tmp_path)
    sb.data["characters"] = {
        "Anna": {"gender": "FEMALE", "priority": "P0", "has_verified_gender": True, "confidence": 0.98, "source": "anilist"},
        "Kaito": {"gender": "MALE", "priority": "P1", "has_verified_gender": False, "confidence": 0.80, "gender_source": "profiler_inference"},
    }
    we_g, we_has_m = classify_we_group_gender({"Anna", "Kaito"}, series_bible=sb)
    assert we_g != "VIRILE" and we_has_m is False
    you_g = classify_you_group_gender({"Anna", "Kaito"}, series_bible=sb)
    assert you_g != "VIRILE"

    # 3. arbitrate_event_telemetry MUST NOT mark P1 or Profiler dossiers as speaker_p0_verified=True
    ev_k = pysubs2.SSAEvent(start=1000, end=2500, style="Default", name="Kaito", text="I came here.")
    telem_p1 = SceneDiscourseGraph.arbitrate_event_telemetry(event=ev_k, series_bible=sb, raw_actor="Kaito")
    assert telem_p1.get("speaker_p0_verified") is False

    ev_prof = pysubs2.SSAEvent(start=3000, end=4500, style="Default", name="Taro", text="I came here.")
    fake_prof = SimpleNamespace(character_dossiers=[SimpleNamespace(name="Taro", gender="MALE")])
    telem_prof = SceneDiscourseGraph.arbitrate_event_telemetry(event=ev_prof, series_bible=sb, episode_profiler=fake_prof, raw_actor="Taro")
    assert telem_prof.get("speaker_p0_verified") is False

    # 4. verifier.py: unverified speaker/target gender must NOT revert F2 gender fix
    import verifier as ver_mod
    import context_cache as cc_mod

    dv = DialogueVerifier.__new__(DialogueVerifier)
    dv.model = "gemini-4-hydrogen"
    dv.system_prompt = "BASE"
    dv._base_system_prompt = "BASE"
    dv.keep_honorifics = True
    dv.thinking_budget = 1024
    dv.lock = __import__("threading").Lock()
    dv._thread_local = __import__("threading").local()
    dv.current_episode_tokens = {"prompt": 0, "cached": 0, "output": 0, "model": dv.model}
    dv.client_pool = None

    f2_resp = LeanRefinedBatchResponse(
        lines=[LeanRefinedLine(id=1, refined_pl="Zrobiłam to.", changes_made="Korekta płci z kadru")]
    )
    fake_api_resp = SimpleNamespace(parsed=f2_resp, text=f2_resp.model_dump_json(), usage_metadata=None)
    dv.client = SimpleNamespace(models=SimpleNamespace(generate_content=lambda **kw: fake_api_resp))

    seen_guard_kwargs = []
    orig_guard = ver_mod._guard_phase2_regressions

    def spy_guard(*args, **kwargs):
        seen_guard_kwargs.append(dict(kwargs))
        return orig_guard(*args, **kwargs)

    orig_cache_fn = cc_mod.ContextCacheManager.get_or_create_cache
    ver_mod._guard_phase2_regressions = spy_guard
    cc_mod.ContextCacheManager.get_or_create_cache = classmethod(lambda cls, *a, **k: "cachedContents/mock_16_1")
    try:
        batch_items = [{
            "id": 1,
            "en": "I did it.",
            "pl": "Zrobiłem to.",
            "speaker_name": "Kaito",
            "speaker_gender": "mężczyzna",
            "speaker_gender_verified": False,
            "target_gender": "mężczyzna",
            "target_gender_verified": False,
            "duration_s": 2.0,
            "notes": "",
        }]
        out_lines = dv.verify_batch(batch_items=batch_items)
    finally:
        ver_mod._guard_phase2_regressions = orig_guard
        cc_mod.ContextCacheManager.get_or_create_cache = orig_cache_fn

    assert len(seen_guard_kwargs) == 1
    assert seen_guard_kwargs[0]["speaker_p0_gender"] is None
    assert seen_guard_kwargs[0]["target_p0_gender"] is None
    assert out_lines[0].refined_pl == "Zrobiłam to.", f"Unverified P1 reverted valid F2 gender correction: {out_lines}"


@pytest.mark.unit
def test_16_1_sec4_scene_snapper_and_ass_export_hygiene():
    from scene_snapper import SceneShotSnapper
    from translator import split_oversized_ass_events, _ensure_required_ass_styles

    # 1. SceneShotSnapper must NOT snap ev2.start backward across ev1.end
    ev1 = pysubs2.SSAEvent(start=1000, end=2000, style="Default", text="Pierwsza linia.")
    ev2 = pysubs2.SSAEvent(start=2050, end=4000, style="Default", text="Druga linia.")
    snapped_evs, _ = SceneShotSnapper.snap_subtitles_to_cuts([ev1, ev2], scene_cuts_ms=[1950], snap_window_ms=200)
    assert snapped_evs[1].start >= snapped_evs[0].end, (
        f"ev2.start ({snapped_evs[1].start}) snapped across ev1.end ({snapped_evs[0].end})"
    )

    # 2. split_oversized_ass_events balances {\i1}...{\i0} across split chunks
    ev_ital = pysubs2.SSAEvent(start=0, end=4000, style="Default", text=r"{\i1}Wiersz 1\NWiersz 2\NWiersz 3{\i0}")
    chunks = split_oversized_ass_events([ev_ital])
    assert len(chunks) == 2
    for ch in chunks:
        assert ch.text.startswith(r"{\i1}"), f"Missing opening italic in chunk: {ch.text}"
        assert ch.text.endswith(r"{\i0}"), f"Missing closing italic in chunk: {ch.text}"

    # 3. _ensure_required_ass_styles registers missing '- Offscreen' (italic=True) and 'Sign'
    subs = pysubs2.SSAFile()
    subs.styles["Main"] = pysubs2.SSAStyle(fontname="Arial", fontsize=20, italic=False)
    subs.events.append(pysubs2.SSAEvent(start=0, end=2000, style="Main - Offscreen", text="Głos zza kadru"))
    subs.events.append(pysubs2.SSAEvent(start=3000, end=5000, style="Sign", text="TABLICA"))
    added = _ensure_required_ass_styles(subs)
    assert "Main - Offscreen" in subs.styles
    assert subs.styles["Main - Offscreen"].italic is True
    assert "Sign" in subs.styles
    assert "Main - Offscreen" in added and "Sign" in added

# -*- coding: utf-8 -*-
"""
Standard 12.2.6 Regression Suite (OBS-26, OBS-27, OBS-29, OBS-31, OBS-33 — 0.00 PLN, 0 B diff Z16).
100% Z1-pure synthetic test suite operating on real production classes & methods.
"""

import wave
from pathlib import Path
from typing import Dict

import httpx
import pysubs2
import pytest
from google import genai
from google.genai import types as genai_types

from profiler import DramaticSequence, EpisodeProfile
from series_memory import SeriesBible
from translator import (
    BatchTranslationResponse,
    LineTranslation,
    MultimodalTranslator,
    SceneDiagnosis,
    _capitalize_leading_dialogue_char,
    is_isolated_paralinguistic_clutter,
    is_song_line,
)
from whisper_disambiguator import WhisperDisambiguator


def _make_mock_genai_client(handler) -> genai.Client:
    http_client = httpx.Client(transport=httpx.MockTransport(handler))
    client = genai.Client(
        api_key="mock_k0",
        http_options=genai_types.HttpOptions(httpx_client=http_client),
    )
    if getattr(client._api_client, "_httpx_client", None) is not http_client:
        client._api_client._httpx_client = http_client
    return client


class _DummyPbar:
    def write(self, msg: str) -> None:
        pass

    def set_postfix_str(self, s: str) -> None:
        pass

    def update(self, n: int = 1) -> None:
        pass

    def refresh(self) -> None:
        pass


def _write_silent_wav(path: Path, duration_ms: int = 1000, sr: int = 16000) -> str:
    n_frames = int(sr * (duration_ms / 1000.0))
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(b"\x00\x00" * n_frames)
    return str(path)


# ------------------------------------------------------------------------------
# Test 1 (OBS-26): Mixed dash-dialogue with song + spoken line is NOT skipped
# ------------------------------------------------------------------------------
@pytest.mark.unit
def test_obs26_mixed_song_and_dialogue_line_is_not_skipped_while_pure_songs_stay_preserved():
    ev_mixed_1 = pysubs2.SSAEvent(
        start=1000,
        end=4500,
        style="Default",
        text="- ♪ Stricken by the loss of love ♪\\N- We were having fun at karaoke,",
    )
    ev_mixed_2 = pysubs2.SSAEvent(
        start=4500,
        end=7000,
        style="Default",
        text="- ♪ Verse one ♪\\N- and suddenly it ended.",
    )
    ev_both_song = pysubs2.SSAEvent(
        start=7000,
        end=10000,
        style="Default",
        text="- ♪ Verse one ♪\\N- ♪ Refrain! ♪",
    )
    ev_pure_single = pysubs2.SSAEvent(
        start=10000,
        end=13000,
        style="Default",
        text="♪ Pure single line ♪",
    )
    ev_pure_multi_no_dash = pysubs2.SSAEvent(
        start=13000,
        end=16500,
        style="Default",
        text="♪ Multi-line chorus\\Nwithout dialogue dashes ♪",
    )
    ev_op_style = pysubs2.SSAEvent(
        start=16500,
        end=19000,
        style="OP_Romaji",
        text="Kaze no naka de kimi o yobu",
    )

    assert is_song_line(ev_mixed_1, ev_mixed_1.text) is False
    assert is_song_line(ev_mixed_2, ev_mixed_2.text) is False

    assert is_song_line(ev_both_song, ev_both_song.text) is True
    assert is_song_line(ev_pure_single, ev_pure_single.text) is True
    assert is_song_line(ev_pure_multi_no_dash, ev_pure_multi_no_dash.text) is True
    assert is_song_line(ev_op_style, ev_op_style.text) is True


# ------------------------------------------------------------------------------
# Test 2 (OBS-27): AniList overrides stale quality_gate records in RAM only
# ------------------------------------------------------------------------------
@pytest.mark.unit
def test_obs27_anilist_verified_gender_overrides_stale_quality_gate_in_ram_without_overriding_anilist(tmp_path: Path):
    bible_file = tmp_path / "synthetic_1226_bible.json"
    sb = SeriesBible(bible_path=bible_file, storage_dir=tmp_path)
    sb.data["characters"] = {
        "Guardian Alpha": {
            "name": "Guardian Alpha",
            "gender": "MALE",
            "grammatical_gender": "MASCULINE",
            "confidence": 1.0,
            "priority": "P0",
            "has_verified_gender": True,
            "source": "quality_gate",
            "description": "MĘŻCZYZNA (zweryfikowano przez EpisodeQualityGate)",
            "aliases": ["Guardian Alpha"],
        },
        "Mage Gamma": {
            "name": "Mage Gamma",
            "gender": "MALE",
            "grammatical_gender": "MASCULINE",
            "confidence": 0.95,
            "priority": "P0",
            "has_verified_gender": True,
            "description": "MĘŻCZYZNA (zweryfikowano przez EpisodeQualityGate)",
            "aliases": ["Mage Gamma"],
        },
        "Hero Beta": {
            "name": "Hero Beta",
            "gender": "MALE",
            "grammatical_gender": "MASCULINE",
            "confidence": 1.0,
            "priority": "P0",
            "has_verified_gender": True,
            "source": "anilist",
            "description": "mężczyzna / chłopak (Główny bohater)",
            "aliases": ["Hero Beta"],
        },
    }
    sb._rebuild_actor_aliases_index()

    anilist_meta = {
        "title_romaji": "Synthetic Chronicles",
        "characters": [
            {
                "name": "Guardian Alpha",
                "gender": "kobieta / dziewczyna",
                "gender_raw": "Female",
                "has_verified_gender": True,
                "role": "Postać drugoplanowa",
            },
            {
                "name": "Mage Gamma",
                "gender": "kobieta / dziewczyna",
                "gender_raw": "Female",
                "has_verified_gender": True,
                "role": "Postać drugoplanowa",
            },
            {
                "name": "Hero Beta",
                "gender": "kobieta / dziewczyna",
                "gender_raw": "Female",
                "has_verified_gender": True,
                "role": "Główny bohater",
            },
        ],
    }

    sb.synchronize_from_metadata_and_profile(anilist_meta=anilist_meta, episode_profile=None)

    guardian = sb.data["characters"]["Guardian Alpha"]
    assert guardian["gender"] == "FEMALE"
    assert guardian["grammatical_gender"] == "FEMININE"
    assert guardian["source"] == "anilist"
    assert guardian["has_verified_gender"] is True
    assert guardian["priority"] == "P0"

    mage = sb.data["characters"]["Mage Gamma"]
    assert mage["gender"] == "FEMALE"
    assert mage["grammatical_gender"] == "FEMININE"
    assert mage["source"] == "anilist"

    hero = sb.data["characters"]["Hero Beta"]
    assert hero["gender"] == "MALE"
    assert hero["grammatical_gender"] == "MASCULINE"
    assert hero["source"] == "anilist"


# ------------------------------------------------------------------------------
# Test 3 (OBS-29): Clutter drop capitalizes next line while preserving ellipsis
# ------------------------------------------------------------------------------
@pytest.mark.unit
def test_obs29_clutter_drop_capitalizes_following_lowercase_line_but_preserves_ellipsis():
    assert _capitalize_leading_dialogue_char("nic nie idzie tak, jak trzeba.") == "Nic nie idzie tak, jak trzeba."
    assert _capitalize_leading_dialogue_char(r"{\i1}nic nie idzie.") == r"{\i1}Nic nie idzie."
    assert _capitalize_leading_dialogue_char("- nic nie idzie.") == "- Nic nie idzie."
    assert _capitalize_leading_dialogue_char("...nikogo zabijać.") == "...nikogo zabijać."
    assert _capitalize_leading_dialogue_char("…cisza.") == "…cisza."

    # Simulate exact export sequence after clutter drop
    export_sequence = [
        ("Man…", "Ech…"),
        ("nothing goes right.", "nic nie idzie tak, jak trzeba."),
        ("Uh...", "Och!"),
        ("Wait...", "...nikogo zabijać."),
        ("Hmph", "Uch!"),
        ("quiet...", "…cisza."),
    ]
    exported_pl = []
    dropped_prev_clutter = False
    for en_txt, pl_txt in export_sequence:
        if is_isolated_paralinguistic_clutter(en_txt, pl_txt, is_sign=False):
            dropped_prev_clutter = True
            continue
        out = _capitalize_leading_dialogue_char(pl_txt) if dropped_prev_clutter else pl_txt
        dropped_prev_clutter = False
        exported_pl.append(out)

    assert exported_pl == [
        "Nic nie idzie tak, jak trzeba.",
        "...nikogo zabijać.",
        "…cisza.",
    ]


# ------------------------------------------------------------------------------
# Test 4 (OBS-31): Speaker change lowercase uses raw_actor and negative overlap
# ------------------------------------------------------------------------------
@pytest.mark.unit
def test_obs31_speaker_change_lowercase_uses_raw_actor_and_negative_overlap():
    # Different raw_actor (when speaker_name empty or "Postać") with overlap -650 ms -> True
    assert MultimodalTranslator._is_speaker_change_lowercase(
        {"speaker_name": "Hero", "raw_actor": "HERO", "start_ms": 63560, "end_ms": 64880, "pl": "Hę?"},
        {"speaker_name": "", "raw_actor": "GUEST A", "start_ms": 64230, "end_ms": 65860, "pl": "posłuchaj nowej teorii!"},
    ) is True

    # Two anonymous lines with significant overlap (-400 ms <= -300 ms) -> True
    assert MultimodalTranslator._is_speaker_change_lowercase(
        {"speaker_name": "", "raw_actor": "", "start_ms": 0, "end_ms": 1000, "pl": "Gotowe?"},
        {"speaker_name": "", "raw_actor": "", "start_ms": 600, "end_ms": 1500, "pl": "chodźmy!"},
    ) is True

    # Two anonymous lines with normal positive gap (+200 ms) -> False
    assert MultimodalTranslator._is_speaker_change_lowercase(
        {"speaker_name": "", "raw_actor": "", "start_ms": 0, "end_ms": 1000, "pl": "Idę tam"},
        {"speaker_name": "", "raw_actor": "", "start_ms": 1200, "end_ms": 2000, "pl": "teraz."},
    ) is False

    # Same raw_actor -> False
    assert MultimodalTranslator._is_speaker_change_lowercase(
        {"speaker_name": "", "raw_actor": "HERO", "start_ms": 0, "end_ms": 1000, "pl": "Czekaj"},
        {"speaker_name": "", "raw_actor": "HERO", "start_ms": 1200, "end_ms": 2000, "pl": "i tyle."},
    ) is False

    # Ellipsis start suppressed even with overlap -650 ms -> False
    assert MultimodalTranslator._is_speaker_change_lowercase(
        {"speaker_name": "Hero", "raw_actor": "HERO", "start_ms": 63560, "end_ms": 64880, "pl": "Czekaj..."},
        {"speaker_name": "", "raw_actor": "GUEST A", "start_ms": 64230, "end_ms": 65860, "pl": "...i tyle."},
    ) is False


# ------------------------------------------------------------------------------
# Test 5 (OBS-33): Mid-word JP particles + UNKNOWN actor never force FEMININE/p0_bible
# ------------------------------------------------------------------------------
@pytest.mark.unit
def test_obs33_whisper_midword_particles_and_unknown_actor_never_emit_false_feminine_or_p0_bible(
    tmp_path: Path, monkeypatch
):
    # Part 1: WhisperDisambiguator sentence-final boundaries
    t_noyoni = WhisperDisambiguator.disambiguate_line(clean_en="He said it like a catchphrase", jp_audio="口癖のように言っていたらしい")
    assert t_noyoni.speaker_gender is None

    t_nokoto = WhisperDisambiguator.disambiguate_line(clean_en="Everyone calls the group that", jp_audio="集団のことをみんな呼び始めている")
    assert t_nokoto.speaker_gender is None

    t_wakaru = WhisperDisambiguator.disambiguate_line(clean_en="I understand", jp_audio="わかったよ")
    assert t_wakaru.speaker_gender is None

    t_romaji = WhisperDisambiguator.disambiguate_line(clean_en="In this world I think", jp_audio="watashi no sekai")
    assert t_romaji.speaker_gender is None

    t_fem_wayo = WhisperDisambiguator.disambiguate_line(clean_en="I don't know that!", jp_audio="そんなの知らないわよ！")
    assert t_fem_wayo.speaker_gender == "FEMALE"

    t_fem_kashira = WhisperDisambiguator.disambiguate_line(clean_en="I wonder.", jp_audio="そうかしら。")
    assert t_fem_kashira.speaker_gender == "FEMALE"

    # Part 2: End-to-end _process_phase1_only with SeriesBible UNKNOWN P2 + P0 FEMALE
    monkeypatch.setattr("time.sleep", lambda s: None)
    monkeypatch.setattr("client_factory.global_rate_limiter.acquire", lambda: None)
    monkeypatch.setattr("context_cache.ContextCacheManager.get_or_create_cache", lambda *a, **kw: "__IMPLICIT_CACHE_95__")

    bible_file = tmp_path / "synthetic_obs33_bible.json"
    sb = SeriesBible(bible_path=bible_file, storage_dir=tmp_path)
    sb.data["characters"] = {
        "ELDER A": {
            "name": "ELDER A",
            "gender": "UNKNOWN",
            "grammatical_gender": "UNKNOWN",
            "confidence": 0.0,
            "priority": "P2",
            "has_verified_gender": False,
            "aliases": ["ELDER A"],
        },
        "PostacAlfa": {
            "name": "PostacAlfa",
            "gender": "FEMALE",
            "grammatical_gender": "FEMININE",
            "confidence": 1.0,
            "priority": "P0",
            "has_verified_gender": True,
            "aliases": ["PostacAlfa"],
        },
    }
    sb._rebuild_actor_aliases_index()

    ep_profile = EpisodeProfile(
        episode_theme="Synthetic Mixed Scene",
        tone_and_genre="Fantasy",
        dialogue_stylization="Natural",
        dramatic_sequences=[
            DramaticSequence(
                sequence_name="Scena mieszana",
                time_range="00:00 - 05:00",
                dramatic_summary="Rozmowa starszego mężczyzny i bohaterki",
                dominant_tone="Neutralny",
                characters_present=["ELDER A", "PostacAlfa"],
                female_only_scene=False,
                male_only_scene=False,
            )
        ],
    )

    resp_obj = BatchTranslationResponse(
        scene_diagnosis=SceneDiagnosis(
            dramatic_context="Syntetyczna scena mieszana",
            dialogue_flow="Dwóch rozmówców",
            audio_intent_check="Weryfikacja płci P0 i UNKNOWN",
            dominant_tone="Neutralny",
        ),
        translations=[
            LineTranslation(
                id=1,
                polish_text="Zawsze mówił ludziom, że zna PostacAlfa.",
                speaker_gender="UNKNOWN",
                speaker_name="ELDER A",
                addressee="PostacAlfa",
            ),
            LineTranslation(
                id=2,
                polish_text="Tak, dokładnie tak było.",
                speaker_gender="FEMALE",
                speaker_name="PostacAlfa",
                addressee="ELDER A",
            ),
        ],
    )
    payload_text = resp_obj.model_dump_json()

    def _handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "candidates": [{"content": {"role": "model", "parts": [{"text": payload_text}]}}],
                "usageMetadata": {
                    "promptTokenCount": 600,
                    "cachedContentTokenCount": 0,
                    "candidatesTokenCount": 90,
                    "thoughtsTokenCount": 0,
                },
            },
        )

    tr = MultimodalTranslator(api_key="mock_k0", model="gemini-4-hydrogen", enable_verifier=False)
    tr.enable_vision = False
    mock_c = _make_mock_genai_client(_handler)
    tr.client_pool_f1.clients = [mock_c]
    tr.client_pool.clients = [mock_c]
    tr.client = mock_c
    tr.series_bible = sb
    tr.character_registry = {"ELDER A": "UNKNOWN", "PostacAlfa": "kobieta (P0)"}
    # Deliberately smear scene gender with female mention to confirm mixed sequence + UNKNOWN guard blocks it
    tr.episode_scene_genders = {0: "kobieta", 1: "kobieta"}
    tr.scene_is_female_only = False

    class _WhisperStub:
        def transcribe_batch_scene(self, scene_wav_path: str, batch_start_ms: int, events, initial_prompt: str = "") -> Dict[int, str]:
            return {
                1: "口癖のように言っていたらしい",
                2: "ええ、その通りね",
            }

    tr.whisper = _WhisperStub()

    dummy_mkv = tmp_path / "dummy.mkv"
    dummy_mkv.write_bytes(b"")
    dummy_wav = _write_silent_wav(tmp_path / "slice.wav")
    monkeypatch.setattr("translator.extract_audio_slice", lambda *a, **kw: dummy_wav)

    ev1 = pysubs2.SSAEvent(start=1000, end=4000, name="ELDER A", text="He always told people about PostacAlfa.")
    ev2 = pysubs2.SSAEvent(start=4500, end=7000, name="PostacAlfa", text="Yes, that is true.")
    batch_events = [(0, ev1, ev1.text, ""), (1, ev2, ev2.text, "")]

    p1 = tr._process_phase1_only(
        b_idx=0,
        batch=batch_events,
        untranslated_in_batch=batch_events,
        batches=[batch_events],
        video_path=str(dummy_mkv),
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
    items = p1["pass1_items"]
    assert len(items) == 2

    # ELDER A: must NOT inherit FEMININE and must NOT get speaker_gender_source == "p0_bible"
    assert items[0]["raw_actor"] == "ELDER A"
    assert items[0]["speaker_gender"] not in ("FEMININE", "kobieta", "FEMALE")
    assert items[0]["speaker_gender_source"] != "p0_bible"
    assert "Mówca: ELDER A (FEMININE)" not in items[0]["telemetry_tag"]
    assert "Mówca: FEMININE" not in items[0]["telemetry_tag"]
    assert "Adresat: PostacAlfa (FEMININE)" in items[0]["telemetry_tag"]

    # Confirmed P0 female character retains female speaker gender + FEMININE telemetry + p0_bible
    assert items[1]["speaker_gender"] == "kobieta"
    assert "(FEMININE)" in items[1]["telemetry_tag"]
    assert items[1]["speaker_gender_source"] == "p0_bible"

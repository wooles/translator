# -*- coding: utf-8 -*-
"""
Standard 16.0b Test Suite:
- Single canonical SeriesBible.get_dual_pair_gender_type (AST + functional)
- Closure of the false-P0 factory (audio/Whisper, EpisodeProfile sync, lexical roles, RAM sanitization)
- Immutable CharacterGenderSSOT + EN-script contradiction audit + Discourse / F1-F2 / EQG / Logger consistency
- Offline-first metadata.get_anime_context enrichment when genres & tags are empty
- tools/audit_series_bibles.py P0_WHISPER_PROMOTED + --fix-whisper-p0 --dry-run / --apply
"""

from __future__ import annotations

import ast
import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pysubs2
import pytest

import avt_linter
import metadata
import series_memory as sm
from pipeline_logger import EpisodeFlightRecorder
from scene_discourse import SceneDiscourseGraph
from series_memory import CharacterGenderSSOT, SeriesBible
from tools import audit_series_bibles as asb
from translator import MultimodalTranslator


# ==============================================================================
# 1. Duplicate SeriesBible.get_dual_pair_gender_type Elimination (AST + Behavior)
# ==============================================================================


@pytest.mark.unit
def test_ast_series_bible_has_single_get_dual_pair_gender_type_definition():
    """AST static check: SeriesBible must define get_dual_pair_gender_type strictly ONCE."""
    src = Path(sm.__file__).read_text(encoding="utf-8")
    tree = ast.parse(src)
    sb_classes = [n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "SeriesBible"]
    assert len(sb_classes) == 1
    defs = [
        n.lineno
        for n in sb_classes[0].body
        if isinstance(n, ast.FunctionDef) and n.name == "get_dual_pair_gender_type"
    ]
    assert len(defs) == 1, f"Expected strictly 1 get_dual_pair_gender_type definition, found at lines: {defs}"


@pytest.mark.unit
def test_get_dual_pair_gender_type_handles_pairs_rejects_triples_and_generics(tmp_path: Path):
    """Canonical get_dual_pair_gender_type supports 2-arg & list, rejects >=3 groups and generic/sign labels."""
    bible = SeriesBible(anime_title="SyntheticDualTest", storage_dir=tmp_path)
    bible.data["characters"] = {
        "Liora": {"gender": "FEMALE", "has_verified_gender": True, "priority": "P0"},
        "Maren": {"gender": "FEMALE", "has_verified_gender": True, "priority": "P0"},
        "Dorian": {"gender": "MALE", "has_verified_gender": True, "priority": "P0"},
        "Talin": {"gender": "MALE", "has_verified_gender": True, "priority": "P0"},
    }

    # 2 positional args & 2-element lists
    assert bible.get_dual_pair_gender_type("Liora", "Maren") == "DUAL_FEMALE"
    assert bible.get_dual_pair_gender_type(["Liora", "Maren"]) == "DUAL_FEMALE"
    assert bible.get_dual_pair_gender_type("Dorian", "Talin") == "DUAL_MALE"
    assert bible.get_dual_pair_gender_type(["Liora", "Dorian"]) == "DUAL_MIXED"
    assert bible.get_dual_pair_gender_type("Liora", "Dorian") == "DUAL_MIXED"
    # Case-insensitive deduplication of the exact same 2 speakers
    assert bible.get_dual_pair_gender_type(["Liora", "liora", "Maren"]) == "DUAL_FEMALE"

    # 3+ distinct characters MUST return UNKNOWN (never falsely break at 2!)
    assert bible.get_dual_pair_gender_type(["Liora", "Maren", "Dorian"]) == "UNKNOWN"
    assert bible.get_dual_pair_gender_type(["Dorian", "Talin", "Liora", "Maren"]) == "UNKNOWN"

    # Generic / sign labels filtered out -> fewer than 2 named characters -> UNKNOWN
    assert bible.get_dual_pair_gender_type(["Liora", "Crowd"]) == "UNKNOWN"
    assert bible.get_dual_pair_gender_type(["Liora", "Sign"]) == "UNKNOWN"
    assert bible.get_dual_pair_gender_type(["Liora"]) == "UNKNOWN"
    assert bible.get_dual_pair_gender_type([]) == "UNKNOWN"


# ==============================================================================
# 2. Closure of the False-P0 Factory & Provenance Rigor in SeriesBible
# ==============================================================================


@pytest.mark.unit
def test_update_character_gender_from_audio_caps_at_p1_locks_and_rejects_noise(tmp_path: Path):
    """Audio/Whisper/F0 updates NEVER grant P0 or has_verified_gender=True, preserve lock, reject noise/extras."""
    bible = SeriesBible(anime_title="SyntheticAudioP1", storage_dir=tmp_path)
    bible.data["characters"] = {}

    # Default Whisper source
    assert bible.update_character_gender_from_audio("CharX", "MALE") is True
    rec = bible.data["characters"]["CharX"]
    assert rec["gender"] == "MALE"
    assert rec["priority"] == "P1"
    assert rec["has_verified_gender"] is False
    assert rec["confidence"] <= 0.80
    assert rec["gender_source"] == "whisper_audio"
    assert "CharX" in bible.data.get("declensions", {})

    # Symmetrical lock blocks opposite audio overwrite
    assert bible.update_character_gender_from_audio("CharX", "FEMALE") is False
    assert bible.data["characters"]["CharX"]["gender"] == "MALE"

    # Explicit f0_audio source
    assert bible.update_character_gender_from_audio("Vespera", "FEMALE", source_label="f0_audio") is True
    rec_f0 = bible.data["characters"]["Vespera"]
    assert rec_f0["priority"] == "P1"
    assert rec_f0["has_verified_gender"] is False
    assert rec_f0["confidence"] == 0.80
    assert rec_f0["gender_source"] == "f0_audio"

    # Technical / noise / ordinal extra labels MUST be rejected
    for bad_label in ("SFX", "Alien", "Sound", "Guard1", "Recruit E", "Mercenary B", "Crowd"):
        assert bible.update_character_gender_from_audio(bad_label, "MALE") is False, f"Should reject '{bad_label}'"
        assert bad_label not in bible.data["characters"]


@pytest.mark.unit
def test_synchronize_from_metadata_and_profile_never_promotes_profiler_to_p0(tmp_path: Path):
    """EpisodeProfile dossiers, name_declensions, and continuity_bridge_alerts stay P1 / unverified and respect P0."""
    bible = SeriesBible(anime_title="SyntheticProfileSync", storage_dir=tmp_path)
    bible.data["characters"] = {
        "Aurelia": {
            "name": "Aurelia",
            "gender": "FEMALE",
            "grammatical_gender": "FEMININE",
            "priority": "P0",
            "has_verified_gender": True,
            "confidence": 0.99,
            "source": "anilist",
            "description": "Główna bohaterka",
            "aliases": ["Aurelia"],
        }
    }

    fake_profile = SimpleNamespace(
        character_dossiers=[
            SimpleNamespace(name="Kaelen", gender="MALE", first_person_pronouns=["ore"], age_and_role="rycerz"),
            # Conflicting profiler guess on verified P0 Aurelia must NOT overwrite Aurelia
            SimpleNamespace(name="Aurelia", gender="MALE", first_person_pronouns=[], age_and_role="błędny domysł"),
        ],
        name_declensions=[
            SimpleNamespace(
                character_name="Soren",
                gender="MALE",
                mianownik="Soren",
                dopelniacz="Sorena",
                celownik="Sorenowi",
                biernik="Sorena",
                narzednik="Sorenem",
                miejscownik="Sorenie",
                wolacz="Sorenie",
            )
        ],
        continuity_bridge_alerts=[
            SimpleNamespace(
                term_or_event="Selene",
                continuity_guidance="Kobieta wspominana jako dawna mentorka",
            )
        ],
        character_relationships=[],
    )

    bible.synchronize_from_metadata_and_profile(anilist_meta=None, episode_profile=fake_profile)

    for cname in ("Kaelen", "Soren", "Selene"):
        rec = bible.data["characters"][cname]
        assert rec["priority"] == "P1", f"{cname} must not be P0"
        assert rec["has_verified_gender"] is False, f"{cname} must not have has_verified_gender=True"
        assert rec["confidence"] <= 0.80
        assert rec["gender_source"] == "profiler_inference"

    # Existing verified P0 character stays untouched
    aur = bible.data["characters"]["Aurelia"]
    assert aur["gender"] == "FEMALE"
    assert aur["priority"] == "P0"
    assert aur["has_verified_gender"] is True


@pytest.mark.unit
def test_populate_secondary_actor_tags_distinguishes_inherent_nouns_from_lexical_roles(tmp_path: Path):
    """Non-inherent lexical roles get P1 / has_verified_gender=False / lexical_role; direct inherent nouns keep verified."""
    bible = SeriesBible(anime_title="SyntheticLexicalRoles", storage_dir=tmp_path)
    bible.data["characters"] = {}
    bible.populate_secondary_actor_tags(["Boy", "Girl", "MobMan", "MobWoman"])

    assert bible.data["characters"]["Boy"]["has_verified_gender"] is True
    assert bible.data["characters"]["Boy"]["gender_source"] == "inherent_noun"
    assert bible.data["characters"]["Girl"]["has_verified_gender"] is True
    assert bible.data["characters"]["Girl"]["gender_source"] == "inherent_noun"

    for role_lbl, exp_g in (("MobMan", "MALE"), ("MobWoman", "FEMALE")):
        rec = bible.data["characters"][role_lbl]
        assert rec["gender"] == exp_g
        assert rec["priority"] == "P1"
        assert rec["has_verified_gender"] is False
        assert rec["confidence"] == 0.85
        assert rec["gender_source"] == "lexical_role"


@pytest.mark.unit
def test_sanitize_loaded_bible_in_ram_degrades_whisper_p0_and_clears_sfx_while_keeping_clean_p0(tmp_path: Path):
    """_sanitize_loaded_bible_in_ram degrades stale Whisper-P0 to P1, clears SFX gender, preserves clean P0."""
    bible = SeriesBible(anime_title="SyntheticRamSanitize", storage_dir=tmp_path)
    bible.data["characters"] = {
        "Talin": {
            "name": "Talin",
            "gender": "FEMALE",
            "grammatical_gender": "FEMININE",
            "priority": "P0",
            "has_verified_gender": True,
            "confidence": 0.95,
            "description": "KOBIETA (zweryfikowano z audio seiyū Whisper)",
            "aliases": ["Talin"],
        },
        "SFX": {
            "name": "SFX",
            "gender": "FEMALE",
            "grammatical_gender": "FEMININE",
            "priority": "P0",
            "has_verified_gender": True,
            "confidence": 0.95,
            "description": "Efekt dźwiękowy",
            "aliases": ["SFX"],
        },
        "Aurelia": {
            "name": "Aurelia",
            "gender": "FEMALE",
            "grammatical_gender": "FEMININE",
            "priority": "P0",
            "has_verified_gender": True,
            "confidence": 0.99,
            "source": "anilist",
            "description": "Główna bohaterka",
            "aliases": ["Aurelia"],
        },
    }

    bible._sanitize_loaded_bible_in_ram()

    # Stale Whisper-P0 degraded in RAM to P1 / unverified
    talin = bible.data["characters"]["Talin"]
    assert talin["priority"] == "P1"
    assert talin["has_verified_gender"] is False
    assert talin["confidence"] <= 0.80
    assert talin["gender_source"] == "whisper_audio"

    # Technical label SFX either removed or cleared to UNKNOWN / P2 / unverified
    if "SFX" in bible.data["characters"]:
        sfx = bible.data["characters"]["SFX"]
        assert sfx["gender"] == "UNKNOWN"
        assert sfx["has_verified_gender"] is False
        assert sfx["priority"] == "P2"

    # Clean P0 preserved intact
    aur = bible.data["characters"]["Aurelia"]
    assert aur["gender"] == "FEMALE"
    assert aur["priority"] == "P0"
    assert aur["has_verified_gender"] is True


# ==============================================================================
# 3. CharacterGenderSSOT + EN Contradiction Audit + Pipeline / EQG Consistency
# ==============================================================================


@pytest.mark.unit
def test_character_gender_ssot_degrades_contradicted_whisper_p1_and_protects_p0(tmp_path: Path):
    """
    - Non-P0 Whisper entry marked MALE contradicted by EN script ('she/her') -> degraded to UNKNOWN in SSOT.
    - Genuine P0 entry contradicted by EN script -> preserved, logged as warning_only_p0_preserved.
    - Vocative / possessive kinship lines do NOT create false contradictions.
    """
    bible = SeriesBible(anime_title="SyntheticSSOTAudit", storage_dir=tmp_path)
    bible.data["characters"] = {
        "Liora": {
            "name": "Liora",
            "gender": "MALE",
            "grammatical_gender": "MASCULINE",
            "priority": "P1",
            "has_verified_gender": False,
            "confidence": 0.80,
            "gender_source": "whisper_audio",
            "description": "MĘŻCZYZNA (zweryfikowano z audio seiyū Whisper)",
            "aliases": ["Liora"],
        },
        "Dorian": {
            "name": "Dorian",
            "gender": "MALE",
            "grammatical_gender": "MASCULINE",
            "priority": "P0",
            "has_verified_gender": True,
            "confidence": 0.99,
            "source": "anilist",
            "description": "Główny bohater",
            "aliases": ["Dorian"],
        },
        "Maren": {
            "name": "Maren",
            "gender": "FEMALE",
            "grammatical_gender": "FEMININE",
            "priority": "P1",
            "has_verified_gender": False,
            "confidence": 0.80,
            "gender_source": "profiler_inference",
            "description": "Uczennica",
            "aliases": ["Maren"],
        },
    }

    events = [
        # Strong unambiguous female 3P references to Liora (contradicts Whisper MALE)
        pysubs2.SSAEvent(start=1000, end=3000, name="Dorian", text="Where did Liora go? She left her cloak here."),
        pysubs2.SSAEvent(start=3500, end=5500, name="Maren", text="I saw Liora running north. She looked worried."),
        # Vocative & possessive kinship lines for Maren -> must NOT contradict Maren=FEMALE
        pysubs2.SSAEvent(start=10000, end=12000, name="Dorian", text="Maren, he is coming right now!"),
        pysubs2.SSAEvent(start=12500, end=14500, name="Dorian", text="Maren's father is strong. He won the duel."),
        # Contradiction against genuine P0 Dorian -> warning only, NEVER overwrite P0
        pysubs2.SSAEvent(start=20000, end=22000, name="Maren", text="Look at Dorian, she is hiding."),
        pysubs2.SSAEvent(start=22500, end=24500, name="Liora", text="Dorian forgot her sword again."),
    ]

    ssot = bible.build_episode_gender_ssot(events=events)
    assert isinstance(ssot, CharacterGenderSSOT)

    # Liora degraded to UNKNOWN
    liora_rec = ssot.resolve("Liora")
    assert liora_rec is not None
    assert liora_rec.gender == "UNKNOWN"
    assert liora_rec.has_verified_gender is False
    assert liora_rec.source == "contradicted_by_en_script"
    assert ssot.is_verified_p0("Liora") is False

    # Maren NOT falsely contradicted by vocative or possessive kinship
    maren_rec = ssot.resolve("Maren")
    assert maren_rec is not None
    assert maren_rec.gender == "FEMALE"
    assert ssot.is_verified_p0("Maren") is False

    # Dorian P0 preserved despite warning
    dorian_rec = ssot.resolve("Dorian")
    assert dorian_rec is not None
    assert dorian_rec.gender == "MALE"
    assert ssot.is_verified_p0("Dorian") is True

    by_char = {c["character"]: c for c in ssot.contradictions}
    assert "Liora" in by_char and by_char["Liora"]["action"] == "degraded_to_unknown"
    assert "Dorian" in by_char and by_char["Dorian"]["action"] == "warning_only_p0_preserved"
    assert "Maren" not in by_char

    stats = ssot.summary_stats()
    assert stats["p0_count"] == 1
    assert stats["p1_count"] == 1
    assert len(stats["contradictions"]) == 2


@pytest.mark.unit
def test_ssot_consistency_across_translator_source_tags_eqg_and_flight_recorder(tmp_path: Path):
    """
    Verifies:
    1. _classify_bible_speaker_gender_source emits 'p0_bible' ONLY for verified P0, 'p1_bible' for P1,
       'whisper_marker' for whisper_audio, 'f0_audio' for f0_audio, and None for contradicted entries.
    2. EpisodeQualityGate respects gender_ssot (does not let loose character_registry overwrite SSOT P0
       and does not resurrect contradicted Whisper genders).
    3. EpisodeFlightRecorder.log_subsystem_health persists gender_ssot summary.
    """
    bible = SeriesBible(anime_title="SyntheticPipelineSSOT", storage_dir=tmp_path)
    bible.data["characters"] = {
        "Aurelia": {
            "name": "Aurelia",
            "gender": "FEMALE",
            "grammatical_gender": "FEMININE",
            "priority": "P0",
            "has_verified_gender": True,
            "confidence": 0.99,
            "source": "anilist",
            "aliases": ["Aurelia"],
        },
        "Soren": {
            "name": "Soren",
            "gender": "MALE",
            "grammatical_gender": "MASCULINE",
            "priority": "P1",
            "has_verified_gender": False,
            "confidence": 0.80,
            "gender_source": "profiler_inference",
            "aliases": ["Soren"],
        },
        "Kaelen": {
            "name": "Kaelen",
            "gender": "MALE",
            "grammatical_gender": "MASCULINE",
            "priority": "P1",
            "has_verified_gender": False,
            "confidence": 0.80,
            "gender_source": "whisper_audio",
            "aliases": ["Kaelen"],
        },
        "Vespera": {
            "name": "Vespera",
            "gender": "FEMALE",
            "grammatical_gender": "FEMININE",
            "priority": "P1",
            "has_verified_gender": False,
            "confidence": 0.80,
            "gender_source": "f0_audio",
            "aliases": ["Vespera"],
        },
    }
    ssot = bible.build_episode_gender_ssot(events=[])

    # 1. Translator speaker_gender_source truthfulness
    tr = MultimodalTranslator.__new__(MultimodalTranslator)
    tr.series_bible = bible
    tr.episode_gender_ssot = ssot
    assert tr._classify_bible_speaker_gender_source("Aurelia") == "p0_bible"
    assert tr._classify_bible_speaker_gender_source("Soren") == "p1_bible"
    assert tr._classify_bible_speaker_gender_source("Kaelen") == "whisper_marker"
    assert tr._classify_bible_speaker_gender_source("Vespera") == "f0_audio"
    assert tr._classify_bible_speaker_gender_source("UnknownHero") is None

    # 2. SceneDiscourseGraph sees Aurelia=FEMININE matching SSOT
    disc = SceneDiscourseGraph.arbitrate_event_telemetry(
        raw_actor="Aurelia",
        series_bible=bible,
        is_internal_monologue=False,
    )
    assert disc.get("grammatical_gender") == "FEMININE"

    # 3. EpisodeQualityGate uses gender_ssot over conflicting loose character_registry
    subs = pysubs2.SSAFile()
    subs.events.append(pysubs2.SSAEvent(start=1000, end=3000, name="Aurelia", text="Poszedłem tam wczoraj."))
    # Poison character_registry with opposite gender ("mężczyzna") for Aurelia; SSOT P0 FEMALE MUST win!
    fixed_subs, fixes = avt_linter.EpisodeQualityGate.audit_and_fix_entire_episode(
        subs,
        character_registry={"Aurelia": "mężczyzna (błędny wpis)"},
        series_bible=bible,
        strict_positive_domain=True,
        gender_ssot=ssot,
    )
    assert "Poszłam" in fixed_subs.events[0].text, f"SSOT P0 FEMALE should win over poisoned registry, got: {fixed_subs.events[0].text}"

    # 4. FlightRecorder persists gender_ssot in subsystem_health
    fr = EpisodeFlightRecorder(anime_slug="ssot_test", filename="ep01", trace_dir=tmp_path / "logs")
    fr.log_subsystem_health(
        whisper={"enabled": False},
        f0_diarizer={"librosa_available": True},
        scene_snapper={"cuts_status": "skipped"},
        contact_sheets={"enabled": False},
        recurring_signs={"cache_hits": 0},
        gender_ssot=ssot.summary_stats(),
    )
    fr.finalize()
    events_jsonl = [
        json.loads(line)
        for line in fr.jsonl_path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    sh_events = [e for e in events_jsonl if e.get("stage") == "subsystem_health"]
    assert len(sh_events) == 1
    assert sh_events[0]["payload"]["gender_ssot"]["p0_count"] == 1
    assert sh_events[0]["payload"]["gender_ssot"]["p1_count"] == 3


# ==============================================================================
# 4. Metadata Enrichment in metadata.get_anime_context
# ==============================================================================


@pytest.mark.unit
def test_get_anime_context_offline_when_genres_present_and_enriches_when_empty(tmp_path: Path, monkeypatch):
    """
    - When local SeriesBible has non-empty genres -> 0 AniList calls.
    - When local SeriesBible has empty genres & tags -> enriches via AniList while keeping source='local_series_bible'
      and never overwriting existing P0 characters.
    """
    # Case 1: local bible already has genres -> 0 calls to fetch_anilist_metadata
    bible_full = SeriesBible(anime_title="SyntheticFullMeta", storage_dir=tmp_path)
    bible_full.data["genres"] = ["Fantasy", "Action"]
    bible_full.data["characters"] = {
        "Aurelia": {"gender": "FEMALE", "has_verified_gender": True, "priority": "P0", "description": "Główna bohaterka"},
        "Dorian": {"gender": "MALE", "has_verified_gender": True, "priority": "P0", "description": "Rycerz"},
    }
    bible_full.save()

    orig_sb_init = sm.SeriesBible.__init__

    def _patched_init(self, anime_title="Unknown", storage_dir=None, slug=None):
        orig_sb_init(self, anime_title=anime_title, storage_dir=tmp_path, slug=slug)

    monkeypatch.setattr(sm.SeriesBible, "__init__", _patched_init)
    metadata._ANILIST_DISABLED = False
    metadata._ANILIST_CONSECUTIVE_FAILURES = 0

    with patch.object(metadata, "fetch_anilist_metadata") as mock_al:
        ctx_full = metadata.get_anime_context("SyntheticFullMeta - 01.mkv")
        assert ctx_full is not None
        assert ctx_full["source"] == "local_series_bible"
        assert ctx_full["genres"] == ["Fantasy", "Action"]
        assert "anilist_enriched" not in ctx_full
        mock_al.assert_not_called()

    # Case 2: local bible has >= 2 characters but empty genres & tags -> enriches from AniList safely
    bible_empty = SeriesBible(anime_title="SyntheticEmptyMeta", storage_dir=tmp_path)
    bible_empty.data["genres"] = []
    bible_empty.data["tags"] = []
    bible_empty.data["characters"] = {
        "Aurelia": {
            "gender": "FEMALE",
            "has_verified_gender": True,
            "priority": "P0",
            "confidence": 0.99,
            "description": "Główna bohaterka",
        },
        "Soren": {
            "gender": "UNKNOWN",
            "has_verified_gender": False,
            "priority": "P2",
            "confidence": 0.50,
            "description": "Postać poboczna",
        },
    }
    bible_empty.save()

    mock_anilist_payload = {
        "title_romaji": "SyntheticEmptyMeta",
        "title_native": "合成アニメ",
        "genres": ["Drama", "Historical"],
        "tags": ["Politics", "Swordplay"],
        "setting_tags": ["Historical"],
        "detected_domains": ["COURT"],
        "characters": [
            # Opposite gender for P0 Aurelia MUST NOT overwrite P0
            {"name": "Aurelia", "gender": "mężczyzna", "gender_raw": "MALE", "role": "Postać"},
            # Missing gender for unverified Soren SHOULD be filled
            {"name": "Soren", "gender": "mężczyzna", "gender_raw": "MALE", "role": "Postać"},
            # New S2 character SHOULD be appended
            {"name": "Vespera", "gender": "kobieta", "gender_raw": "FEMALE", "role": "Postać"},
        ],
    }

    with patch.object(metadata, "fetch_anilist_metadata", return_value=mock_anilist_payload) as mock_al:
        ctx_enr = metadata.get_anime_context("SyntheticEmptyMeta - 02.mkv")
        assert ctx_enr is not None
        assert ctx_enr["source"] == "local_series_bible"
        assert ctx_enr.get("anilist_enriched") is True
        assert ctx_enr["genres"] == ["Drama", "Historical"]
        assert ctx_enr["tags"] == ["Politics", "Swordplay"]
        assert ctx_enr["title_native"] == "合成アニメ"
        mock_al.assert_called_once()

        by_name = {c["name"]: c for c in ctx_enr["characters"]}
        assert by_name["Aurelia"]["gender_raw"] == "FEMALE"  # P0 preserved!
        assert by_name["Soren"]["gender_raw"] == "MALE"  # UNKNOWN filled!
        assert "Vespera" in by_name and by_name["Vespera"]["gender_raw"] == "FEMALE"  # New char appended!

    # Case 3: _ANILIST_DISABLED = True -> 0 calls even when genres & tags are empty
    metadata._ANILIST_DISABLED = True
    metadata._ANILIST_CONSECUTIVE_FAILURES = 0
    try:
        with patch.object(metadata, "fetch_anilist_metadata") as mock_al:
            ctx_off = metadata.get_anime_context("SyntheticEmptyMeta - 02.mkv")
            assert ctx_off is not None
            assert ctx_off["source"] == "local_series_bible"
            mock_al.assert_not_called()
    finally:
        metadata._ANILIST_DISABLED = False
        metadata._ANILIST_CONSECUTIVE_FAILURES = 0


# ==============================================================================
# 5. tools/audit_series_bibles.py: P0_WHISPER_PROMOTED & --fix-whisper-p0
# ==============================================================================


@pytest.mark.unit
def test_audit_series_bibles_detects_p0_whisper_promoted_and_dry_run_vs_apply(tmp_path: Path, capsys):
    """
    - P0_WHISPER_PROMOTED flags ANY Whisper/F0 entry promoted to P0 even for non-suspicious names.
    - --fix-whisper-p0 --dry-run does NOT modify files on disk.
    - --fix-whisper-p0 --apply atomically degrades Whisper-P0 -> P1 and clears technical noise, keeping clean P0 intact.
    """
    bibles_dir = tmp_path / "bibles"
    out_dir = tmp_path / "reports"
    bibles_dir.mkdir()

    bible_payload = {
        "anime_title": "SyntheticRemediation",
        "characters": {
            "Kaelen": {
                "name": "Kaelen",
                "gender": "MALE",
                "grammatical_gender": "MASCULINE",
                "priority": "P0",
                "has_verified_gender": True,
                "confidence": 0.95,
                "description": "MĘŻCZYZNA (zweryfikowano z audio seiyū Whisper)",
            },
            "SFX": {
                "name": "SFX",
                "gender": "FEMALE",
                "grammatical_gender": "FEMININE",
                "priority": "P0",
                "has_verified_gender": True,
                "confidence": 0.95,
                "description": "Dźwięk tła (zweryfikowano z audio seiyū Whisper)",
            },
            "Alien": {
                "name": "Alien",
                "gender": "MALE",
                "grammatical_gender": "MASCULINE",
                "priority": "P1",
                "has_verified_gender": False,
                "confidence": 0.80,
                "description": "Obcy w tle",
            },
            "Aurelia": {
                "name": "Aurelia",
                "gender": "FEMALE",
                "grammatical_gender": "FEMININE",
                "priority": "P0",
                "has_verified_gender": True,
                "confidence": 0.99,
                "source": "anilist",
                "description": "Główna bohaterka",
            },
        },
        "relations": {},
        "declensions": {},
    }
    bible_path = bibles_dir / "SyntheticRemediation_bible.json"
    raw_before = (json.dumps(bible_payload, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    bible_path.write_bytes(raw_before)

    # 1. Audit mode detects P0_WHISPER_PROMOTED on ordinary name 'Kaelen' and confirms RAM auto-healing
    audit_res = asb.run_bible_audit(bibles_dir, out_dir)
    promoted = [f for f in audit_res["findings"] if f["code"] == "P0_WHISPER_PROMOTED"]
    promoted_keys = {f["key"] for f in promoted}
    assert "Kaelen" in promoted_keys
    assert all(f["auto_healed_in_ram"] is True for f in promoted)

    # 2. CLI --fix-whisper-p0 --dry-run MUST NOT modify disk bytes
    rc_dry = asb.main(["--bibles-dir", str(bibles_dir), "--fix-whisper-p0", "--dry-run"])
    assert rc_dry == 0
    out_dry = capsys.readouterr().out
    assert "mode=dry-run" in out_dry
    assert "DEGRADE_WHISPER_P0_TO_P1" in out_dry
    assert "CLEAR_TECHNICAL_NOISE_GENDER" in out_dry
    assert bible_path.read_bytes() == raw_before

    # 3. CLI --fix-whisper-p0 --apply writes atomically and cleans ONLY targeted records
    rc_apply = asb.main(["--bibles-dir", str(bibles_dir), "--fix-whisper-p0", "--apply"])
    assert rc_apply == 0
    out_apply = capsys.readouterr().out
    assert "mode=apply" in out_apply
    assert "files_written=1" in out_apply

    cleaned = json.loads(bible_path.read_text(encoding="utf-8"))
    kaelen = cleaned["characters"]["Kaelen"]
    assert kaelen["priority"] == "P1"
    assert kaelen["has_verified_gender"] is False
    assert kaelen["confidence"] <= 0.80
    assert kaelen["gender_source"] == "whisper_audio"

    for noise_k in ("SFX", "Alien"):
        n_rec = cleaned["characters"][noise_k]
        assert n_rec["gender"] == "UNKNOWN"
        assert n_rec["priority"] == "P2"
        assert n_rec["has_verified_gender"] is False

    # Genuine P0 Aurelia untouched!
    aur = cleaned["characters"]["Aurelia"]
    assert aur["gender"] == "FEMALE"
    assert aur["priority"] == "P0"
    assert aur["has_verified_gender"] is True
    assert aur["confidence"] == 0.99

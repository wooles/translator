"""Standard 13.x-5 (5a-5e): Deterministic telemetry, batch-boundary, P0 FEMALE guard, F1 cache parity & temp cleanup tests (Z1-pure, 0.00 PLN)."""

from __future__ import annotations

import threading
from datetime import date
from types import SimpleNamespace
from typing import Any, Dict, List, Optional
from unittest.mock import MagicMock

import pysubs2
import pytest

from profiler import DramaticSequence, EpisodeProfiler
from translator import (
    MultimodalTranslator,
    _TECHNICAL_ACTOR_SUFFIXES,
    _classify_collective_speaker_actor,
)


class _InMemoryBible:
    """Minimal RAM-only SeriesBible stub (zero disk I/O, Z1-pure)."""

    def __init__(
        self,
        characters: Dict[str, Dict[str, Any]],
        relations: Optional[Dict[str, str]] = None,
    ):
        self.anime_title = "TestSeriesBeta"
        self.slug = "test_series_beta"
        self.characters = characters
        self.relations = relations or {}
        self.data = {
            "characters": characters,
            "relations": self.relations,
            "places": {},
            "glossary": {},
        }

    def get_character(self, name: str) -> Optional[Dict[str, Any]]:
        return self.resolve_character_record(name)

    def resolve_character_record(self, name: str) -> Optional[Dict[str, Any]]:
        if not name:
            return None
        low = str(name).strip().lower()
        for k, rec in self.characters.items():
            if k.lower() == low:
                return rec
            for al in rec.get("aliases") or []:
                if str(al).strip().lower() == low:
                    return rec
        return None

    def get_character_gender(self, name: str, allow_generic_nouns: bool = False) -> Optional[str]:
        rec = self.resolve_character_record(name)
        return rec.get("gender") if isinstance(rec, dict) else None

    def get_relations_snapshot(self) -> Dict[str, str]:
        return dict(self.relations)

    def get_declension_paradigm(self, name: str) -> None:
        return None


def _make_event(
    start_ms: int,
    end_ms: int,
    actor: str,
    text: str,
    style: str = "Default",
    is_internal_monologue: bool = False,
) -> pysubs2.SSAEvent:
    ev = pysubs2.SSAEvent(start=start_ms, end=end_ms, style=style, name=actor, text=text)
    if is_internal_monologue:
        ev.is_internal_monologue = True
    return ev


def _make_stub_translator(bible: _InMemoryBible) -> MultimodalTranslator:
    tr = MultimodalTranslator.__new__(MultimodalTranslator)
    tr.series_bible = bible
    tr.character_registry = {
        k: ("mężczyzna" if v.get("gender") == "MALE" else "kobieta")
        for k, v in bible.characters.items()
        if v.get("gender") in ("MALE", "FEMALE")
    }
    tr.combined_glossary = {}
    tr.tm = None
    tr.profiler = None
    tr.style_report = None
    tr.keep_honorifics = False
    tr.scene_is_female_only = False
    tr.scene_has_male = True
    tr.scene_cuts_ms = []
    tr.episode_scene_genders = {}
    tr.episode_scene_polylogues = {}
    tr.actor_gender_consensus = {}
    tr._episode_knowledge_cached = True
    tr._active_episode_profile = None
    tr._sticky_tv_by_sequence = {}
    tr._sticky_tv_last_ms = {}
    tr.series_title = "TestSeriesBeta"
    tr.lock = threading.Lock()
    tr._thread_local = threading.local()
    tr.flight_recorder = None
    tr.whisper = None
    tr.user_feedback = SimpleNamespace(
        find_relevant_feedback=lambda *a, **kw: [],
        format_for_prompt=lambda *a, **kw: "",
    )
    tr.glossary_manager = SimpleNamespace(
        format_for_prompt=lambda *a, **kw: "",
    )
    tr.model = "gemini-4-hydrogen"
    tr.max_image_width = 640
    tr.concurrent_batches = 1
    tr.current_episode_tokens = {"prompt": 0, "cached": 0, "output": 0, "model": tr.model}
    return tr


@pytest.mark.unit
def test_13x5a_monologue_slash_i_suffix_preserves_individual_p0_gender():
    assert {"i", "o", "os"}.issubset(_TECHNICAL_ACTOR_SUFFIXES)

    bible = _InMemoryBible(
        characters={
            "SpeakerA": {"gender": "MALE", "priority": "P0", "has_verified_gender": True, "aliases": []},
            "LadyB": {"gender": "FEMALE", "priority": "P0", "has_verified_gender": True, "aliases": []},
            "LordC": {"gender": "MALE", "priority": "P0", "has_verified_gender": True, "aliases": []},
            "SisterD": {"gender": "FEMALE", "priority": "P0", "has_verified_gender": True, "aliases": []},
        }
    )

    # Individual speaker with monologue/offscreen technical suffixes -> NOT collective
    assert _classify_collective_speaker_actor("SpeakerA/I", series_bible=bible) is None
    assert _classify_collective_speaker_actor("SpeakerA/OS", series_bible=bible) is None
    assert _classify_collective_speaker_actor("SpeakerA/O", series_bible=bible) is None
    assert _classify_collective_speaker_actor("LadyB/I", series_bible=bible) is None

    # True dual/collective speakers must keep collective classification
    assert _classify_collective_speaker_actor("/", series_bible=bible) == "DUAL_DIALOGUE"
    assert _classify_collective_speaker_actor("SpeakerA/LordC", series_bible=bible) == "VIRILE"
    assert _classify_collective_speaker_actor("LadyB/SisterD", series_bible=bible) == "NON_VIRILE"

    # End-to-end F1 prompt telemetry & F2 pass1_items check: preserves MASCULINE/FEMININE and p0_bible
    tr = _make_stub_translator(bible)
    ev1 = _make_event(1000, 3000, "SpeakerA/I", r"{\i1}I should have noticed sooner.{\i0}", style="Italics")
    ev2 = _make_event(3500, 5500, "LadyB/OS", "I waited all evening.", style="Default")
    batch = [
        (0, ev1, "I should have noticed sooner.", ""),
        (1, ev2, "I waited all evening.", ""),
    ]

    prompt = tr._prepare_batch_prompt(batch, [])
    assert "Mówca: SpeakerA/I (MASCULINE)" in prompt or "Mówca: SpeakerA (MASCULINE)" in prompt
    assert "Mówca: LadyB/OS (FEMININE)" in prompt or "Mówca: LadyB (FEMININE)" in prompt

    # Verify _process_phase1_only sets speaker_gender_source == "p0_bible" (never collective_shield)
    mock_resp = SimpleNamespace(
        translations=[
            SimpleNamespace(id=1, polish_text=r"{\i1}Powinienem był zauważyć wcześniej.{\i0}", speaker_gender="MALE"),
            SimpleNamespace(id=2, polish_text="Czekałam cały wieczór.", speaker_gender="FEMALE"),
        ],
        characters_identified=[],
        scene_diagnosis=None,
        scene_description="",
    )
    tr._call_gemini_with_retry = MagicMock(return_value=mock_resp)
    tr._audit_batch0_context_cache = MagicMock()
    tr._audit_batch_context_cache = MagicMock()
    pbar = SimpleNamespace(write=lambda *a, **kw: None, set_postfix_str=lambda *a, **kw: None)

    p1 = tr._process_phase1_only(
        b_idx=0,
        batch=batch,
        untranslated_in_batch=batch,
        batches=[batch],
        history=[],
        translated_results={},
        video_path=None,
        anime_meta={},
        anime_context_str="",
        episode_profile=None,
        episode_profile_str="",
        series_bible_str="",
        manga_canon_str="",
        combined_glossary={},
        all_user_rules=[],
        is_ass=True,
        pbar=pbar,
    )
    items = p1["pass1_items"]
    assert len(items) == 2
    assert items[0]["speaker_gender"] == "mężczyzna"
    assert items[0]["speaker_gender_source"] == "p0_bible"
    assert items[1]["speaker_gender"] == "kobieta"
    assert items[1]["speaker_gender_source"] == "p0_bible"


@pytest.mark.unit
def test_13x5b_entity_mention_enrichment_preserves_male_only_scene_on_absent_female_mention():
    bible = _InMemoryBible(
        characters={
            "SpeakerA": {"gender": "MALE", "priority": "P0", "has_verified_gender": True, "aliases": []},
            "LordC": {"gender": "MALE", "priority": "P0", "has_verified_gender": True, "aliases": []},
            "LadyB": {"gender": "FEMALE", "priority": "P0", "has_verified_gender": True, "aliases": []},
            "SisterD": {"gender": "FEMALE", "priority": "P0", "has_verified_gender": True, "aliases": []},
        }
    )

    # Sequence 1: pure male locker-room gossip mentioning absent LadyB (never speaks nearby)
    seq_male_gossip = DramaticSequence(
        sequence_name="BoysGossip",
        time_range="00:00:10 - 00:00:40",
        dramatic_summary="Two male characters talk about absent female peer.",
        dominant_tone="casual",
        characters_present=["SpeakerA", "LordC"],
        female_only_scene=False,
        male_only_scene=True,
        topology_type="DYAD",
    )
    # Sequence 2: tagged male_only_scene=True, but SisterD actually speaks vocally within grace window
    seq_male_with_vocal_female = DramaticSequence(
        sequence_name="HallwayEntry",
        time_range="00:01:10 - 00:01:40",
        dramatic_summary="Male speakers joined vocally by SisterD.",
        dominant_tone="neutral",
        characters_present=["SpeakerA", "LordC"],
        female_only_scene=False,
        male_only_scene=True,
        topology_type="POLYLOGUE",
    )

    events = [
        _make_event(12000, 14500, "SpeakerA", "Did you hear LadyB won the regional contest?"),
        _make_event(15000, 17500, "LordC", "Yeah, LadyB is way out of our league."),
        # SisterD speaks vocally inside seq 2 (within boundary_grace_ms)
        _make_event(68000, 69500, "SisterD", "Hold on, wait for me!"),
        _make_event(72000, 74500, "SpeakerA", "Hey, SisterD just got here too."),
    ]

    enriched = EpisodeProfiler.enrich_sequences_with_entity_mentions(
        [seq_male_gossip, seq_male_with_vocal_female],
        events=events,
        series_bible=bible,
    )
    reconciled = EpisodeProfiler.reconcile_prepass_with_p0(enriched, series_bible=bible)

    # Case 1: Absent LadyB in gossip is NOT injected -> male_only_scene stays True
    assert "LadyB" not in reconciled[0].characters_present
    assert reconciled[0].male_only_scene is True
    assert reconciled[0].female_only_scene is False

    # Case 2: Vocally present SisterD IS injected -> male_only_scene flips to False
    assert "SisterD" in reconciled[1].characters_present
    assert reconciled[1].male_only_scene is False

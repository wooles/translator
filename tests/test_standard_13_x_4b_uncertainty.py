"""Standard 13.x-4b: Tests for Entity-Mention Cast Enrichment, Adresat_2os UNCERTAIN + F2 Escalation, and Cross-Batch Sticky T-V Memory (Z1-pure, 0.00 PLN)."""

from __future__ import annotations

import re
from types import SimpleNamespace
from typing import Any, Dict, List, Optional

import pysubs2
import pytest

from profiler import DramaticSequence, EpisodeProfile, EpisodeProfiler
from translator import (
    MultimodalTranslator,
    _collect_local_addressee_candidates,
    _has_formal_tv_drift_in_pl,
    _has_polish_2p_sg_gendered_form,
)


class _InMemoryBible:
    """Minimal RAM-only SeriesBible stub (zero disk I/O, Z1-pure)."""

    def __init__(
        self,
        characters: Dict[str, Dict[str, Any]],
        relations: Optional[Dict[str, str]] = None,
    ):
        self.anime_title = "TestSeriesAlpha"
        self.slug = "test_series_alpha"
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


def _make_seq(
    sequence_name: str,
    time_range: str,
    characters_present: List[str],
    female_only_scene: bool = False,
    male_only_scene: bool = False,
    topology_type: str = "POLYLOGUE",
) -> DramaticSequence:
    return DramaticSequence(
        sequence_name=sequence_name,
        time_range=time_range,
        dramatic_summary="Synthetic test scene.",
        dominant_tone="neutral",
        characters_present=characters_present,
        female_only_scene=female_only_scene,
        male_only_scene=male_only_scene,
        topology_type=topology_type,
    )


def _make_stub_translator(bible: _InMemoryBible, profile: EpisodeProfile) -> MultimodalTranslator:
    tr = MultimodalTranslator.__new__(MultimodalTranslator)
    tr.series_bible = bible
    tr.character_registry = {
        k: ("mężczyzna" if v["gender"] == "MALE" else "kobieta")
        for k, v in bible.characters.items()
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
    tr._active_episode_profile = profile
    tr._sticky_tv_by_sequence = {}
    tr._sticky_tv_last_ms = {}
    tr.series_title = "TestSeriesAlpha"
    return tr


@pytest.mark.unit
def test_13x4b_entity_mention_cast_enrichment_adds_mentioned_character_without_breaking_female_only():
    bible = _InMemoryBible(
        characters={
            "SpeakerA": {"gender": "FEMALE", "priority": "P0", "has_verified_gender": True, "aliases": []},
            "LadyB": {"gender": "FEMALE", "priority": "P0", "has_verified_gender": True, "aliases": []},
            "LordC": {"gender": "MALE", "priority": "P0", "has_verified_gender": True, "aliases": []},
            "GuardD": {"gender": "MALE", "priority": "P0", "has_verified_gender": True, "aliases": ["Master GuardD"]},
            "NorthFort": {
                "gender": "MALE",
                "category": "TOPONYM",
                "priority": "P0",
                "has_verified_gender": True,
                "aliases": [],
            },
        }
    )

    seq_mixed = _make_seq(
        sequence_name="CourtyardClash",
        time_range="00:00:00 - 00:01:00",
        characters_present=["SpeakerA", "LadyB", "LordC"],
        female_only_scene=False,
        male_only_scene=False,
        topology_type="POLYLOGUE",
    )
    seq_fem_gossip = _make_seq(
        sequence_name="TeaRoomGossip",
        time_range="00:02:00 - 00:03:00",
        characters_present=["LadyB", "SpeakerA"],
        female_only_scene=True,
        male_only_scene=False,
        topology_type="DYAD",
    )
    seq_fem_boundary_vocal = _make_seq(
        sequence_name="HallwayEntry",
        time_range="00:05:00 - 00:06:00",
        characters_present=["LadyB", "SpeakerA"],
        female_only_scene=True,
        male_only_scene=False,
        topology_type="DYAD",
    )

    events = [
        # Mixed scene: GuardD is NOT in characters_present yet, but mentioned in EN
        _make_event(5000, 9000, "SpeakerA", "Why must Father get hurt for you to take down a beast?!"),
        _make_event(
            9420,
            13000,
            "LadyB",
            "It seems like, when Master GuardD felled the beast near NorthFort, rumors spread.",
            style="Italics",
            is_internal_monologue=True,
        ),
        # Female-only gossip scene: LordC is absent (never spoke within boundary_grace_ms)
        _make_event(125000, 128000, "LadyB", "I heard LordC departed for the frontier last night."),
        _make_event(129000, 132000, "SpeakerA", "Let us keep working quietly without him."),
        # Boundary vocal speaker: GuardD speaks 10s before seq_fem_boundary_vocal and is mentioned inside
        _make_event(288000, 290000, "GuardD", "Stay right behind me."),
        _make_event(305000, 308000, "LadyB", "GuardD already checked the corridor."),
    ]

    enriched = EpisodeProfiler.enrich_sequences_with_entity_mentions(
        [seq_mixed, seq_fem_gossip, seq_fem_boundary_vocal],
        events=events,
        series_bible=bible,
        boundary_grace_ms=25000,
    )
    reconciled = EpisodeProfiler.reconcile_prepass_with_p0(enriched, series_bible=bible)

    # 1) GuardD added to mixed sequence in RAM; TOPONYM NorthFort must NOT be added
    assert "GuardD" in reconciled[0].characters_present
    assert "NorthFort" not in reconciled[0].characters_present
    assert reconciled[0].female_only_scene is False

    # 2) Absent male gossip mention must NOT break female_only_scene=True
    assert "LordC" not in reconciled[1].characters_present
    assert reconciled[1].female_only_scene is True

    # 3) Male speaker who actually spoke within boundary_grace_ms IS added and flips female_only_scene
    assert "GuardD" in reconciled[2].characters_present
    assert reconciled[2].female_only_scene is False


@pytest.mark.unit
def test_13x4b_uncertain_2p_gender_replaces_silent_obs13c_drop_with_nearby_candidates():
    assert _has_polish_2p_sg_gendered_form("Czemu ojciec musi ucierpieć, żebyś powaliła bestię?!") is True
    assert _has_polish_2p_sg_gendered_form("Zraniłaś ojca! Weź za to odpowiedzialność!") is True
    assert _has_polish_2p_sg_gendered_form("Idź natychmiast do bramy.") is False

    bible = _InMemoryBible(
        characters={
            "SpeakerA": {"gender": "FEMALE", "priority": "P0", "has_verified_gender": True, "aliases": []},
            "LadyB": {"gender": "FEMALE", "priority": "P0", "has_verified_gender": True, "aliases": []},
            "LordC": {"gender": "MALE", "priority": "P0", "has_verified_gender": True, "aliases": []},
            "GuardD": {"gender": "MALE", "priority": "P0", "has_verified_gender": True, "aliases": []},
        }
    )
    seq = _make_seq(
        sequence_name="HallConfrontation",
        time_range="00:00:00 - 00:01:00",
        characters_present=["SpeakerA", "LadyB", "LordC"],
        female_only_scene=False,
        male_only_scene=False,
        topology_type="POLYLOGUE",
    )
    profile = EpisodeProfile(dramatic_sequences=[seq])
    tr = _make_stub_translator(bible, profile)

    ev0 = _make_event(
        10000,
        14000,
        "SpeakerA",
        "Why must Father get hurt for you to take down a beast?!",
        target_speaker=None,
        target_confidence=0.0,
    )
    ev1 = _make_event(
        14420,
        18000,
        "LadyB",
        "It seems like, when Master GuardD felled the beast, nobody warned her.",
        style="Italics",
        is_internal_monologue=True,
    )
    ev2 = _make_event(
        18500,
        21500,
        "SpeakerA",
        "You wounded Father! Take responsibility for this!",
        target_speaker="LordC",
        target_confidence=0.85,
    )
    ev3 = _make_event(
        22000,
        24500,
        "LordC",
        "Everyone stay back right now.",
        target_speaker=None,
        target_confidence=0.0,
    )

    batch_events = [
        (0, ev0, ev0.text, ""),
        (1, ev1, ev1.text, ""),
        (2, ev2, ev2.text, ""),
        (3, ev3, ev3.text, ""),
    ]

    # Direct candidate collector check
    cands0 = _collect_local_addressee_candidates(
        batch_events=batch_events,
        curr_pos=0,
        curr_speaker="SpeakerA",
        series_bible=bible,
        episode_profile=profile,
        character_registry=tr.character_registry,
        active_seq=seq,
    )
    assert cands0[0]["name"] == "GuardD"
    assert cands0[0]["gender"] == "MASCULINE"
    assert cands0[0]["source"] == "mentioned_nearby"

    # F1 prompt assertions
    prompt = tr._prepare_batch_prompt(
        batch_events=batch_events,
        history_context=[],
        episode_profile=profile,
    )
    assert "🧭 Adresat_2os: UNCERTAIN" in prompt
    assert "GuardD[MASCULINE, wspomniany obok]" in prompt
    assert "hipoteza_niska" in prompt

    # Contract check: format_dry_telemetry_tag brackets NEVER contain UNCERTAIN or AMBIGUOUS
    for tel_line in [ln for ln in prompt.splitlines() if "📡 TELEMETRIA:" in ln]:
        assert "UNCERTAIN" not in tel_line
        assert "AMBIGUOUS" not in tel_line

    # F2 escalation check in a crowded 15-line batch (active batch_cap)
    pass1_items: List[Dict[str, Any]] = []
    for i in range(13):
        pass1_items.append(
            {
                "id": i + 1,
                "orig_idx": i,
                "en": f"We must inspect sector {i + 1} before the storm hits the eastern wall tonight.",
                "pl": f"Musimy sprawdzić sektor {i + 1}, zanim burza uderzy dziś w mur.",
                "notes": "[Mówca: LordC (MASCULINE)]",
                "speaker_name": "LordC",
                "speaker_confidence": 1.0,
                "target_confidence": 1.0,
                "calque_score": 0.1,
                "cps": 14.0,
                "pl_cps": 14.0,
                "is_sign": False,
                "is_song": False,
                "is_internal_monologue": False,
                "is_uncertain_2p_gender": False,
            }
        )
    item_subj = {
        "id": 14,
        "orig_idx": 13,
        "en": "Why must Father get hurt for you to take down a beast?!",
        "pl": "Czemu ojciec musi ucierpieć, żebyś powaliła bestię?!",
        "notes": "[Mówca: SpeakerA (FEMININE)]",
        "speaker_name": "SpeakerA",
        "speaker_confidence": 1.0,
        "target_confidence": 0.0,
        "calque_score": 0.0,
        "cps": 14.0,
        "pl_cps": 14.0,
        "is_sign": False,
        "is_song": False,
        "is_internal_monologue": False,
        "is_uncertain_2p_gender": True,
        "local_addressee_candidates_str": "GuardD[MASCULINE, wspomniany obok], LordC[MASCULINE], LadyB[FEMININE]",
    }
    item_past = {
        "id": 15,
        "orig_idx": 14,
        "en": "You hurt Father!",
        "pl": "Zraniłaś ojca!",
        "notes": "[Mówca: SpeakerA (FEMININE)]",
        "speaker_name": "SpeakerA",
        "speaker_confidence": 1.0,
        "target_confidence": 0.85,
        "calque_score": 0.0,
        "cps": 10.0,
        "pl_cps": 10.0,
        "is_sign": False,
        "is_song": False,
        "is_internal_monologue": False,
        "is_uncertain_2p_gender": True,
        "local_addressee_candidates_str": "GuardD[MASCULINE, wspomniany obok], LordC[MASCULINE, hipoteza_niska], LadyB[FEMININE]",
    }
    pass1_items.extend([item_subj, item_past])

    sc1, crit1, reasons1 = tr._score_phase2_editorial_risk_detailed(item_subj)
    sc2, crit2, reasons2 = tr._score_phase2_editorial_risk_detailed(item_past)
    assert sc1 >= 120 and crit1 is True and any(r.startswith("unverified_2p_gender:+") for r in reasons1)
    assert sc2 >= 120 and crit2 is True and any(r.startswith("unverified_2p_gender:+") for r in reasons2)

    selected = tr._select_hydrogen_phase2_candidates(pass1_items, total_batches=6, episode_line_cap=60)
    sel_by_id = {it["id"]: it for it in selected}
    assert 14 in sel_by_id and 15 in sel_by_id
    assert item_subj["f2_selected"] is True and item_past["f2_selected"] is True
    assert "[CHECK_2P_GENDER:" in sel_by_id[14]["notes"]
    assert "GuardD[MASCULINE, wspomniany obok]" in sel_by_id[14]["notes"]
    assert "[CHECK_2P_GENDER:" in sel_by_id[15]["notes"]


@pytest.mark.unit
def test_13x4b_cross_batch_sticky_tv_memory_survives_batch_boundary_and_third_party_interjection():
    bible = _InMemoryBible(
        characters={
            "ButlerE": {"gender": "MALE", "priority": "P0", "has_verified_gender": True, "aliases": []},
            "LadyB": {"gender": "FEMALE", "priority": "P0", "has_verified_gender": True, "aliases": []},
            "GuardD": {"gender": "MALE", "priority": "P0", "has_verified_gender": True, "aliases": []},
        },
        relations={
            "ButlerE -> LadyB": "Zwrot: 'Pani / Panienko' [reżim: FORMALNY]",
        },
    )
    seq = _make_seq(
        sequence_name="BanquetDance",
        time_range="00:00:00 - 00:02:00",
        characters_present=["ButlerE", "LadyB", "GuardD"],
        female_only_scene=False,
        male_only_scene=False,
        topology_type="POLYLOGUE",
    )
    profile = EpisodeProfile(dramatic_sequences=[seq])
    tr = _make_stub_translator(bible, profile)

    # Batch 1 ends with confirmed ButlerE -> LadyB formal dialogue
    b1_ev0 = _make_event(
        5000,
        8000,
        "ButlerE",
        "LadyB, may I have this dance?",
        target_speaker="LadyB",
        target_confidence=0.95,
    )
    b1_ev1 = _make_event(
        8200,
        10000,
        "LadyB",
        "Very well, thank you.",
        target_speaker="ButlerE",
        target_confidence=0.95,
    )
    b1_events = [(0, b1_ev0, b1_ev0.text, ""), (1, b1_ev1, b1_ev1.text, "")]
    prompt_b1 = tr._prepare_batch_prompt(batch_events=b1_events, history_context=[], episode_profile=profile)
    assert "🤝 Rejestr T-V (ButlerE -> LadyB): pan/pani" in prompt_b1
    assert any("butlere" in seq_map for seq_map in tr._sticky_tv_by_sequence.values())

    # Batch 2 starts with 3rd-party interjection GuardD, then blind ButlerE line (conf=0.0), then LadyB reply
    b2_ev0 = _make_event(11000, 12500, "GuardD", "Oh... Haha...", target_speaker=None, target_confidence=0.0)
    b2_ev1 = _make_event(
        13000,
        16500,
        "ButlerE",
        "Do you know why he brought you here?",
        target_speaker=None,
        target_confidence=0.0,
    )
    b2_ev2 = _make_event(17000, 19500, "LadyB", "No, I have no idea.", target_speaker="ButlerE", target_confidence=0.95)
    b2_events = [(2, b2_ev0, b2_ev0.text, ""), (3, b2_ev1, b2_ev1.text, ""), (4, b2_ev2, b2_ev2.text, "")]

    prompt_b2 = tr._prepare_batch_prompt(
        batch_events=b2_events,
        history_context=[{"speaker": "LadyB", "en": b1_ev1.text, "pl": "Dobrze, dziękuję."}],
        episode_profile=profile,
    )
    assert "🤝 Rejestr T-V (ButlerE -> LadyB): pan/pani" in prompt_b2

    # F2 sticky recovery + automatic F2 escalation on informal drift
    sticky_f2 = tr._resolve_sticky_tv_directive(
        speaker_name="ButlerE",
        target_actor_name=None,
        eff_tgt_conf=0.0,
        clean_en=b2_ev1.text,
        batch_events=b2_events,
        curr_pos=1,
        active_seq=seq,
        episode_profile=profile,
        curr_start_ms=13000,
        curr_end_ms=16500,
    )
    assert sticky_f2 is not None
    assert sticky_f2[0] == "LadyB"
    assert sticky_f2[1].startswith("pan/pani")

    drift_item = {
        "id": 2,
        "orig_idx": 3,
        "en": b2_ev1.text,
        "pl": "Wiesz, dlaczego on cię tu przyprowadził?",
        "notes": f"[Mówca: ButlerE (MASCULINE)] [Zwrot T-V: {sticky_f2[1]}]",
        "tv_directive": sticky_f2[1],
        "speaker_name": "ButlerE",
        "speaker_confidence": 1.0,
        "target_confidence": 0.0,
        "calque_score": 0.0,
        "cps": 11.0,
        "pl_cps": 11.0,
        "is_sign": False,
        "is_song": False,
        "is_internal_monologue": False,
    }
    sc_d, crit_d, reasons_d = tr._score_phase2_editorial_risk_detailed(drift_item)
    assert sc_d >= 120 and crit_d is True and any(r.startswith("tv_register_drift:+") for r in reasons_d)

    formal_ok_item = dict(drift_item, pl="Czy wie pani, dlaczego on panią tu przyprowadził?")
    assert _has_formal_tv_drift_in_pl(formal_ok_item["pl"], formal_ok_item["notes"]) is False
    _, _, reasons_ok = tr._score_phase2_editorial_risk_detailed(formal_ok_item)
    assert not any(r.startswith("tv_register_drift:") for r in reasons_ok)

    # Vocative pointing explicitly to another character (GuardD) must suppress sticky LadyB pan/pani
    voc_other_tv = tr._resolve_sticky_tv_directive(
        speaker_name="ButlerE",
        target_actor_name=None,
        eff_tgt_conf=0.0,
        clean_en="GuardD, wait right there!",
        batch_events=b2_events,
        curr_pos=1,
        active_seq=seq,
        episode_profile=profile,
        curr_start_ms=13000,
        curr_end_ms=16500,
    )
    assert voc_other_tv is None

    # Cold-start Path 2b: sole formal speaker recovers pan/pani even without prior sticky memory
    tr._sticky_tv_by_sequence.clear()
    tr._sticky_tv_last_ms.clear()
    sole_formal_tv = tr._resolve_sticky_tv_directive(
        speaker_name="ButlerE",
        target_actor_name=None,
        eff_tgt_conf=0.0,
        clean_en=b2_ev1.text,
        batch_events=b2_events,
        curr_pos=1,
        active_seq=seq,
        episode_profile=profile,
        curr_start_ms=13000,
        curr_end_ms=16500,
    )
    assert sole_formal_tv is not None and sole_formal_tv[0] == "LadyB" and sole_formal_tv[1].startswith("pan/pani")


@pytest.mark.unit
def test_13x4b_mixed_relation_speaker_does_not_get_false_formal_sticky_tv():
    bible = _InMemoryBible(
        characters={
            "LordC": {"gender": "MALE", "priority": "P0", "has_verified_gender": True, "aliases": []},
            "RivalF": {"gender": "MALE", "priority": "P0", "has_verified_gender": True, "aliases": []},
            "LadyB": {"gender": "FEMALE", "priority": "P0", "has_verified_gender": True, "aliases": []},
        },
        relations={
            "LordC -> RivalF": "Zwrot: 'Pan / Oficjalnie' [reżim: FORMALNY]",
            "LordC -> LadyB": "Zwrot: 'ty / LadyB' [reżim: POUFNY]",
        },
    )
    seq1 = _make_seq(
        sequence_name="CouncilChamber",
        time_range="00:00:00 - 00:01:00",
        characters_present=["LordC", "RivalF"],
        female_only_scene=False,
        male_only_scene=True,
        topology_type="DYAD",
    )
    seq2 = _make_seq(
        sequence_name="GardenWalk",
        time_range="00:03:00 - 00:04:00",
        characters_present=["LordC", "LadyB"],
        female_only_scene=False,
        male_only_scene=False,
        topology_type="DYAD",
    )
    profile = EpisodeProfile(dramatic_sequences=[seq1, seq2])
    tr = _make_stub_translator(bible, profile)

    # Sequence 1: formal talk with RivalF seeds sticky memory for Seq 1
    s1_ev0 = _make_event(
        10000,
        13000,
        "LordC",
        "RivalF, please review the decree.",
        target_speaker="RivalF",
        target_confidence=0.95,
    )
    s1_ev1 = _make_event(
        13500,
        16000,
        "RivalF",
        "Understood.",
        target_speaker="LordC",
        target_confidence=0.95,
    )
    prompt_s1 = tr._prepare_batch_prompt(
        batch_events=[(0, s1_ev0, s1_ev0.text, ""), (1, s1_ev1, s1_ev1.text, "")],
        history_context=[],
        episode_profile=profile,
    )
    assert "🤝 Rejestr T-V (LordC -> RivalF): pan/pani" in prompt_s1

    # Sequence 2 (>45s later, RivalF absent): blind line with LadyB must NOT receive formal pan/pani
    s2_ev0 = _make_event(
        185000,
        188500,
        "LordC",
        "So... you mean to say it failed?",
        target_speaker=None,
        target_confidence=0.0,
    )
    s2_ev1 = _make_event(
        189000,
        191500,
        "LadyB",
        "Yes, completely.",
        target_speaker="LordC",
        target_confidence=0.95,
    )
    s2_events = [(2, s2_ev0, s2_ev0.text, ""), (3, s2_ev1, s2_ev1.text, "")]

    res_tv = tr._resolve_sticky_tv_directive(
        speaker_name="LordC",
        target_actor_name=None,
        eff_tgt_conf=0.0,
        clean_en=s2_ev0.text,
        batch_events=s2_events,
        curr_pos=0,
        active_seq=seq2,
        episode_profile=profile,
        curr_start_ms=185000,
        curr_end_ms=188500,
    )
    assert res_tv is None

    prompt_s2 = tr._prepare_batch_prompt(
        batch_events=s2_events,
        history_context=[],
        episode_profile=profile,
    )
    assert "pan/pani" not in prompt_s2

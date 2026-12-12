"""Standard 13.x-6 (P4: 6a-6c): T-V role-desc isolation, courtly honorifics, Sticky T-V guard, post-EQG \\NN shield, E1 gate calibration, OP/ED Lyrics actor classification & positioned sign wrap cap (Z1-pure, 0.00 PLN)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, List, Optional

import pysubs2
import pytest

from avt_formatter import split_subtitle_syntactically
from profiler import DramaticSequence, EpisodeProfile
from style_matrix import EventRole, StyleMatrixReport
from tools.audit_e1_gate import evaluate_episode_e1
from translator import (
    MultimodalTranslator,
    _extract_tv_directive_from_desc,
    _restore_checkpoint_token_stats,
    _sanitize_post_eqg_double_backslash_n,
)


class _InMemoryBible:
    """Minimal RAM-only SeriesBible stub (zero disk I/O, Z1-pure)."""

    def __init__(
        self,
        characters: Dict[str, Dict[str, Any]],
        relations: Optional[Dict[str, str]] = None,
    ):
        self.anime_title = "TestSeriesCourt"
        self.slug = "test_series_court"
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
) -> pysubs2.SSAEvent:
    ev = pysubs2.SSAEvent(start=start_ms, end=end_ms, style=style, name=actor, text=text)
    if target_speaker is not None:
        ev.target_speaker = target_speaker
        ev.target_actor = target_speaker
    if target_confidence is not None:
        ev.target_confidence = target_confidence
    return ev


def _make_stub_translator(bible: _InMemoryBible, profile: Optional[EpisodeProfile] = None) -> MultimodalTranslator:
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
    tr._active_episode_profile = profile
    tr._sticky_tv_by_sequence = {}
    tr._sticky_tv_last_ms = {}
    tr.series_title = "TestSeriesCourt"
    return tr


@pytest.mark.unit
def test_13x6a_extract_tv_directive_ignores_role_desc_pani_and_separates_courtly_titles():
    # Bug #1: parenthetical role description "(Pani do służki)" must NEVER trigger pan/pani
    assert _extract_tv_directive_from_desc("Zwrot: 'MaidB / ty' (Pani do służki)") == "na ty (MaidB / ty)"
    assert _extract_tv_directive_from_desc("Zwrot: 'LadyA / ty' (Pani do przyjaciółki)") == "na ty (LadyA / ty)"
    assert _extract_tv_directive_from_desc("Zwrot: 'MaidB' (Pani do służki)") is None

    # Courtly honorifics -> "dworski (...)", NOT modern 3rd-person "pan/pani"
    assert _extract_tv_directive_from_desc("Zwrot: 'Wasza Wysokość' (Dama dworu do Pani)") == "dworski (Wasza Wysokość)"
    assert _extract_tv_directive_from_desc("Zwrot: 'Panie' (Sługa do Władcy)") == "dworski (Panie)"
    assert _extract_tv_directive_from_desc("Zwrot: 'Wasza Cesarska Mość / Panie' (Gwardzista do Władcy)") == "dworski (Wasza Cesarska Mość / Panie)"
    assert _extract_tv_directive_from_desc("Panie") == "dworski (Panie)"
    assert _extract_tv_directive_from_desc("Wasza Wysokość") == "dworski (Wasza Wysokość)"

    # Modern 3rd-person formal pan/pani & titular vocatives -> preserved 100%
    assert _extract_tv_directive_from_desc("Zwrot: 'Pani / Panienko' [reżim: FORMALNY]") == "pan/pani (Pani / Panienko)"
    assert _extract_tv_directive_from_desc("Zwrot: 'Pan / Panie Prezesie / Mistrzu Gildii'") == "pan/pani (Pan / Panie Prezesie / Mistrzu Gildii)"


@pytest.mark.unit
def test_13x6a_sticky_tv_does_not_bleed_when_obs13c_hypothesis_points_to_other_speaker():
    bible = _InMemoryBible(
        characters={
            "ButlerE": {"gender": "MALE", "priority": "P0", "has_verified_gender": True, "aliases": []},
            "LordC": {"gender": "MALE", "priority": "P0", "has_verified_gender": True, "aliases": []},
            "RivalF": {"gender": "MALE", "priority": "P0", "has_verified_gender": True, "aliases": []},
        },
        relations={
            "ButlerE -> LordC": "Zwrot: 'Pan / Panie Prezesie' [reżim: FORMALNY]",
        },
    )
    seq_poly = DramaticSequence(
        sequence_name="HallwayPolylogue",
        time_range="00:00:00 - 00:01:00",
        dramatic_summary="Three speakers exchange remarks in a hallway.",
        dominant_tone="formal",
        characters_present=["ButlerE", "LordC", "RivalF"],
        female_only_scene=False,
        male_only_scene=True,
        topology_type="POLYLOGUE",
    )
    tr = _make_stub_translator(bible)

    ev0 = _make_event(1000, 3000, "ButlerE", "Right this way, please.", target_speaker="LordC", target_confidence=0.95)
    ev1 = _make_event(3500, 5000, "LordC", "Understood.")
    ev2 = _make_event(5500, 7500, "RivalF", "Wait a second!")
    # Suppressed OBS-13c hypothesis (0.85 < 0.90) pointing to RivalF (NOT LordC!)
    ev3 = _make_event(8000, 10000, "ButlerE", "Do you mind stepping aside?", target_speaker="RivalF", target_confidence=0.85)
    # Blind line (conf 0.0, no competing hypothesis) should still inherit Sticky T-V for LordC
    ev4 = _make_event(10500, 12500, "ButlerE", "Please wait here.", target_speaker=None, target_confidence=0.0)

    batch = [
        (0, ev0, "Right this way, please.", ""),
        (1, ev1, "Understood.", ""),
        (2, ev2, "Wait a second!", ""),
        (3, ev3, "Do you mind stepping aside?", ""),
        (4, ev4, "Please wait here.", ""),
    ]

    # Seed Path 1 formal sticky memory ButlerE -> LordC
    res0 = tr._resolve_sticky_tv_directive(
        speaker_name="ButlerE",
        target_actor_name="LordC",
        eff_tgt_conf=0.95,
        clean_en="Right this way, please.",
        batch_events=batch,
        curr_pos=0,
        active_seq=seq_poly,
        curr_start_ms=1000,
        curr_end_ms=3000,
    )
    assert res0 is not None and res0[0] == "LordC" and res0[1].startswith("pan/pani")

    # Line 3: OBS-13c hypothesis points to RivalF with conf=0.85 -> must NOT bleed LordC's pan/pani!
    res3 = tr._resolve_sticky_tv_directive(
        speaker_name="ButlerE",
        target_actor_name=None,
        eff_tgt_conf=0.0,
        clean_en="Do you mind stepping aside?",
        batch_events=batch,
        curr_pos=3,
        active_seq=seq_poly,
        curr_start_ms=8000,
        curr_end_ms=10000,
    )
    assert res3 is None

    # Line 4: Truly blind line (conf=0.0) still recovers Sticky T-V for nearby LordC
    res4 = tr._resolve_sticky_tv_directive(
        speaker_name="ButlerE",
        target_actor_name=None,
        eff_tgt_conf=0.0,
        clean_en="Please wait here.",
        batch_events=batch,
        curr_pos=4,
        active_seq=seq_poly,
        curr_start_ms=10500,
        curr_end_ms=12500,
    )
    assert res4 is not None and res4[0] == "LordC" and res4[1].startswith("pan/pani")


@pytest.mark.unit
def test_13x6a_post_eqg_double_backslash_n_shield_repairs_new_corruption_without_touching_valid_nie():
    ev_corrupted = _make_event(
        1000,
        4000,
        "Sign",
        r"{\pos(320,182)}Rwące wody\NNuniosły je z dala od pałacu.",
        style="Sign",
    )
    ev_valid_nie = _make_event(
        5000,
        7500,
        "LadyA",
        r"To ostatnie słowo.\NNie mów tak.",
        style="Default",
    )
    ev_vector = _make_event(
        8000,
        9000,
        "Sign",
        r"{\p1}m 0 0 l 10 10\NN{\p0}",
        style="Sign",
    )

    pre_eqg = [
        r"{\pos(320,182)}Rwące wody uniosły\Nje z dala od pałacu.",
        r"To ostatnie słowo.\NNie mów tak.",
        r"{\p1}m 0 0 l 10 10\NN{\p0}",
    ]

    fixed = _sanitize_post_eqg_double_backslash_n(
        [ev_corrupted, ev_valid_nie, ev_vector],
        pre_eqg_texts=pre_eqg,
    )
    assert fixed == 1
    assert ev_corrupted.text == r"{\pos(320,182)}Rwące wody\Nuniosły je z dala od pałacu."
    assert ev_valid_nie.text == r"To ostatnie słowo.\NNie mów tak."
    assert ev_vector.text == r"{\p1}m 0 0 l 10 10\NN{\p0}"


@pytest.mark.unit
def test_13x6a_checkpoint_restore_preserves_cache_write_and_mode():
    target_f1: Dict[str, Any] = {"prompt": 0, "cached": 0, "output": 0, "model": "gemini-4-hydrogen"}
    baseline_f1: Dict[str, Any] = {}
    restored_f1 = {
        "prompt": 120_000,
        "cached": 80_000,
        "output": 4_500,
        "flex_prompt": 120_000,
        "flex_cached": 80_000,
        "flex_output": 4_500,
        "cache_write": 30_000,
        "flex_cache_write": 30_000,
        "cache_control_mode": "OFF",
        "model": "gemini-4-hydrogen",
    }
    _restore_checkpoint_token_stats(restored_f1, target_f1, baseline_f1)
    assert target_f1["cache_write"] == 30_000
    assert target_f1["flex_cache_write"] == 30_000
    assert target_f1["cache_control_mode"] == "OFF"
    assert baseline_f1["cache_write"] == 30_000
    assert baseline_f1["flex_cache_write"] == 30_000
    assert baseline_f1["cache_control_mode"] == "OFF"

    # Legacy checkpoint without cache_write / cache_control_mode must NOT inject bogus keys
    target_legacy: Dict[str, Any] = {"prompt": 0, "cached": 0, "output": 0, "model": "gemini-4-hydrogen"}
    baseline_legacy: Dict[str, Any] = {}
    _restore_checkpoint_token_stats(
        {"prompt": 50_000, "cached": 40_000, "output": 1_000, "model": "gemini-4-hydrogen"},
        target_legacy,
        baseline_legacy,
    )
    assert "cache_write" not in target_legacy
    assert "flex_cache_write" not in target_legacy
    assert "cache_control_mode" not in target_legacy


def _write_synthetic_e1_episode(
    tmp_path: Path,
    pl_events: List[pysubs2.SSAEvent],
    en_events: List[pysubs2.SSAEvent],
    jsonl_records: List[Dict[str, Any]],
) -> Dict[str, Any]:
    pl_file = tmp_path / "ep_pl.ass"
    en_file = tmp_path / "ep_en.ass"
    ev_file = tmp_path / "ep_events.jsonl"

    pl_subs = pysubs2.SSAFile()
    pl_subs.styles["Default"] = pysubs2.SSAStyle()
    pl_subs.styles["Bordered_Narration_Upper"] = pysubs2.SSAStyle(alignment=pysubs2.Alignment.TOP_CENTER)
    pl_subs.events = pl_events
    pl_subs.save(str(pl_file), encoding="utf-8")

    en_subs = pysubs2.SSAFile()
    en_subs.styles["Default"] = pysubs2.SSAStyle()
    en_subs.styles["Bordered_Narration_Upper"] = pysubs2.SSAStyle(alignment=pysubs2.Alignment.TOP_CENTER)
    en_subs.events = en_events
    en_subs.save(str(en_file), encoding="utf-8")

    with ev_file.open("w", encoding="utf-8") as fh:
        for rec in jsonl_records:
            fh.write(json.dumps(rec, ensure_ascii=False) + "\n")

    return evaluate_episode_e1(ev_file, pl_file, en_file)


@pytest.mark.unit
def test_13x6b_gate_catches_double_backslash_n_on_sign_and_allows_valid_new_sentence_nie(tmp_path: Path):
    pl_events = [
        _make_event(
            1000,
            4000,
            "Sign",
            r"{\pos(320,182)}Rwące wody\NNuniosły je z dala\Nod pałacu.",
            style="Bordered_Narration_Upper",
        ),
        _make_event(
            5000,
            8000,
            "LadyA",
            r"To koniec.\NNie wracaj.",
            style="Default",
        ),
    ]
    en_events = [
        _make_event(1000, 4000, "Sign", "Raging waters carried them far from the palace.", style="Bordered_Narration_Upper"),
        _make_event(5000, 8000, "LadyA", "It is over. Do not come back.", style="Default"),
    ]
    jsonl_records = [
        {
            "stage": "line_evolution",
            "line_id": 0,
            "payload": {
                "line_id": 0,
                "start_ms": 1000,
                "actor": "Sign",
                "style": "Bordered_Narration_Upper",
                "is_sign": True,
                "en_text": "Raging waters carried them far from the palace.",
                "telemetry_tag": "[Mówca: sign (NEUTRAL)]",
                "notes_meta": {},
            },
        },
        {
            "stage": "line_evolution",
            "line_id": 1,
            "payload": {
                "line_id": 1,
                "start_ms": 5000,
                "actor": "LadyA",
                "style": "Default",
                "is_sign": False,
                "en_text": "It is over. Do not come back.",
                "telemetry_tag": "[Mówca: LadyA (FEMININE)]",
                "notes_meta": {},
            },
        },
    ]

    res = _write_synthetic_e1_episode(tmp_path, pl_events, en_events, jsonl_records)
    stray_flags = [f for f in res["red_flags"] if f["code"] == "STRAY_BACKSLASH"]
    assert len(stray_flags) == 1
    assert stray_flags[0]["ass_idx"] == 1
    assert r"\NNuniosły" in stray_flags[0]["snippet"]


@pytest.mark.unit
def test_13x6b_gate_ignores_courtly_wasza_wysokosc_and_name_layer_in_number_2p(tmp_path: Path):
    pl_events = [
        _make_event(1000, 3500, "MaidB", "Wasza Wysokość, ochroniłaś mnie mimo zagrożenia.", style="Default"),
        _make_event(4000, 6000, "GuardD", "Tak, Wasza Cesarska Mość!", style="Default"),
        _make_event(6500, 9000, "MaidB", "Nie, zostanę z Waszą Wysokością.", style="Default"),
        _make_event(9500, 12000, "RivalF", "Może każe zamknąć wasz zakład.", style="Default"),
    ]
    en_events = [
        _make_event(1000, 3500, "MaidB", "Your Highness, you protected me despite the danger.", style="Default"),
        _make_event(4000, 6000, "GuardD", "Yes, Your Imperial Majesty!", style="Default"),
        _make_event(6500, 9000, "MaidB", "No, I will stay with Your Highness.", style="Default"),
        _make_event(9500, 12000, "RivalF", "He might order your shop closed.", style="Default"),
    ]
    jsonl_records = [
        {
            "stage": "scene_discourse",
            "payload": {
                "turns": [
                    {"speaker": "MaidB", "events": 1, "target": "LadyA", "gender": "FEMALE", "conf": 0.95, "number": "SINGULAR", "plural": False},
                    {"speaker": "GuardD", "events": 1, "target": "LordC", "gender": "MALE", "conf": 0.95, "number": "SINGULAR", "plural": False},
                    {"speaker": "MaidB", "events": 1, "target": "LadyA", "gender": "FEMALE", "conf": 0.95, "number": "SINGULAR", "plural": False},
                    {"speaker": "RivalF", "events": 1, "target": "Name", "gender": "MALE", "conf": 0.95, "number": "SINGULAR", "plural": False},
                ]
            },
        },
        {
            "stage": "line_evolution",
            "line_id": 0,
            "payload": {"line_id": 0, "start_ms": 1000, "actor": "MaidB", "style": "Default", "en_text": en_events[0].text, "telemetry_tag": "[Mówca: MaidB (FEMININE) | Adresat: LadyA (FEMININE)]", "notes_meta": {"obs13c_target_conf": 0.95}},
        },
        {
            "stage": "line_evolution",
            "line_id": 1,
            "payload": {"line_id": 1, "start_ms": 4000, "actor": "GuardD", "style": "Default", "en_text": en_events[1].text, "telemetry_tag": "[Mówca: GuardD (MASCULINE) | Adresat: LordC (MASCULINE)]", "notes_meta": {"obs13c_target_conf": 0.95}},
        },
        {
            "stage": "line_evolution",
            "line_id": 2,
            "payload": {"line_id": 2, "start_ms": 6500, "actor": "MaidB", "style": "Default", "en_text": en_events[2].text, "telemetry_tag": "[Mówca: MaidB (FEMININE) | Adresat: LadyA (FEMININE)]", "notes_meta": {"obs13c_target_conf": 0.95}},
        },
        {
            "stage": "line_evolution",
            "line_id": 3,
            "payload": {"line_id": 3, "start_ms": 9500, "actor": "RivalF", "style": "Default", "en_text": en_events[3].text, "telemetry_tag": "[Mówca: RivalF (MASCULINE)]", "notes_meta": {}},
        },
    ]

    res = _write_synthetic_e1_episode(tmp_path, pl_events, en_events, jsonl_records)
    num_flags = [f for f in res["amber_flags"] if f["code"] == "NUMBER_2P_MISMATCH"]
    assert num_flags == []


@pytest.mark.unit
def test_13x6b_gate_tv_register_drift_skips_courtly_panie_and_role_desc_preserves_modern_pan_pani(tmp_path: Path):
    pl_events = [
        _make_event(1000, 3500, "LadyA", "Czy nie mówiłaś, że wysyła listy?", style="Default"),
        _make_event(4000, 6500, "GuardD", "Zabiła ci matkę.", style="Default"),
        _make_event(7000, 9500, "ButlerE", "Powinnaś lepiej znać swoją wartość.", style="Default"),
    ]
    en_events = [
        _make_event(1000, 3500, "LadyA", "Didn't you say she sends letters?", style="Default"),
        _make_event(4000, 6500, "GuardD", "She killed your mother.", style="Default"),
        _make_event(7000, 9500, "ButlerE", "You should know your own worth better.", style="Default"),
    ]
    jsonl_records = [
        {
            "stage": "series_bible_loaded",
            "payload": {
                "slug": "test_series_court",
                "characters": {
                    "LadyA": {"gender": "FEMALE", "priority": "P0", "has_verified_gender": True},
                    "MaidB": {"gender": "FEMALE", "priority": "P0", "has_verified_gender": True},
                    "GuardD": {"gender": "MALE", "priority": "P0", "has_verified_gender": True},
                    "LordC": {"gender": "MALE", "priority": "P0", "has_verified_gender": True},
                    "ButlerE": {"gender": "MALE", "priority": "P0", "has_verified_gender": True},
                    "RivalF": {"gender": "FEMALE", "priority": "P0", "has_verified_gender": True},
                },
                "relations": {
                    "LadyA -> MaidB": "Zwrot: 'MaidB / ty' (Pani do służki)",
                    "GuardD -> LordC": "Zwrot: 'Wasza Cesarska Mość / Panie' (Sługa do Władcy)",
                    "ButlerE -> RivalF": "Zwrot: 'Pani / Panienko' [reżim: FORMALNY]",
                },
            },
        },
        {
            "stage": "line_evolution",
            "line_id": 0,
            "payload": {
                "line_id": 0,
                "start_ms": 1000,
                "actor": "LadyA",
                "style": "Default",
                "en_text": en_events[0].text,
                "telemetry_tag": "[Mówca: LadyA (FEMININE) | Adresat: MaidB (FEMININE)]",
                "notes_meta": {"a3_tv_hint": "pan/pani (MaidB / ty)"},
            },
        },
        {
            "stage": "line_evolution",
            "line_id": 1,
            "payload": {
                "line_id": 1,
                "start_ms": 4000,
                "actor": "GuardD",
                "style": "Default",
                "en_text": en_events[1].text,
                "telemetry_tag": "[Mówca: GuardD (MASCULINE) | Adresat: LordC (MASCULINE)]",
                "notes_meta": {"a3_tv_hint": "pan/pani (Wasza Cesarska Mość / Panie)"},
            },
        },
        {
            "stage": "line_evolution",
            "line_id": 2,
            "payload": {
                "line_id": 2,
                "start_ms": 7000,
                "actor": "ButlerE",
                "style": "Default",
                "en_text": en_events[2].text,
                "telemetry_tag": "[Mówca: ButlerE (MASCULINE) | Adresat: RivalF (FEMININE)]",
                "notes_meta": {"a3_tv_hint": "pan/pani (Pani / Panienko)"},
            },
        },
    ]

    res = _write_synthetic_e1_episode(tmp_path, pl_events, en_events, jsonl_records)
    tv_flags = [f for f in res["amber_flags"] if f["code"] == "TV_REGISTER_DRIFT"]
    assert len(tv_flags) == 1
    assert tv_flags[0]["ass_idx"] == 3
    assert "ButlerE" in tv_flags[0]["snippet"]


@pytest.mark.unit
def test_13x6c_style_matrix_classifies_op_ed_lyrics_by_actor_before_all_caps():
    subs = pysubs2.SSAFile()
    subs.styles["Default"] = pysubs2.SSAStyle()
    subs.styles["Italics"] = pysubs2.SSAStyle(italic=True)
    subs.styles["Default - Top"] = pysubs2.SSAStyle(alignment=pysubs2.Alignment.TOP_CENTER)

    subs.events = [
        _make_event(1000, 4000, "OP Lyrics", "MYSTERIOUS", style="Italics"),
        _make_event(4500, 7500, "ED Lyrics", "The dream you saw", style="Default - Top"),
        _make_event(8000, 10000, "Insert Song", "RISE AGAIN", style="Default"),
        _make_event(11000, 13000, "Edgar", "STOP!", style="Default"),
        _make_event(14000, 16000, "Top", "CHAPTER ONE", style="Default"),
    ]
    report = StyleMatrixReport(subs)

    assert report.event_roles[0] == EventRole.SONG_LYRICS
    assert report.is_song(0) is True
    assert report.is_screen_sign(0) is False

    assert report.event_roles[1] == EventRole.SONG_LYRICS
    assert report.is_song(1) is True

    assert report.event_roles[2] == EventRole.SONG_LYRICS
    assert report.is_song(2) is True

    # Negative controls: character/layer names containing 'ed'/'op' substrings must NOT trigger SONG_LYRICS
    assert report.event_roles[3] != EventRole.SONG_LYRICS
    assert report.event_roles[4] != EventRole.SONG_LYRICS
    assert report.event_roles[4] == EventRole.SIGN_OVERLAY


@pytest.mark.unit
def test_13x6c_positioned_sign_under_48_chars_never_wraps_to_3_lines_or_double_nn():
    # Case 1: Positioned sign with 1 existing \N (42 clean chars)
    sign_with_break = r"{\fad(1000,1000)\pos(320,182)\blur2}Rwące wody uniosły\Nje z dala od pałacu."
    out_with_break = split_subtitle_syntactically(
        sign_with_break,
        max_line_len=38,
        is_ass=True,
        is_sign=True,
    )
    assert out_with_break.count(r"\N") <= 1
    assert r"\NN" not in out_with_break
    assert r"\N\N" not in out_with_break

    # Case 2: Positioned sign WITHOUT \N in input (42 clean chars -> previously wrapped to 3 lines because 42 > 18*2)
    sign_no_break = r"{\fad(1000,1000)\pos(320,182)\blur2}Rwące wody uniosły je z dala od pałacu."
    out_no_break = split_subtitle_syntactically(
        sign_no_break,
        max_line_len=38,
        is_ass=True,
        is_sign=True,
    )
    assert out_no_break.count(r"\N") <= 1
    assert r"\NN" not in out_no_break
    assert r"\N\N" not in out_no_break

    # Case 3: Positioned sign with 24+20 chars (44 clean chars) -> stays <= 2 lines
    sign_44 = r"{\pos(320,182)}Stare kroniki wspominają o mrocznym dworze."
    out_44 = split_subtitle_syntactically(sign_44, max_line_len=38, is_ass=True, is_sign=True)
    assert out_44.count(r"\N") <= 1
    assert r"\NN" not in out_44

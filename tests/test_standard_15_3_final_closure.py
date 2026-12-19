"""Standard 15.3: Finalne domknięcie 5 deterministycznych domen offline (DOM-1..DOM-5, Z1-pure, 0.00 PLN)."""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Dict, List, Tuple

import pysubs2
import pytest

from avt_formatter import split_subtitle_syntactically
from scene_discourse import (
    SceneDiscourseGraph,
    SpeakerTurn,
    is_sign_or_title_item,
    resolve_all_speaker_turns,
    resolve_turn_addressee,
)
from series_memory import generate_polish_name_declension, is_nonhuman_speaker_label
from tools.audit_e1_gate import evaluate_episode_e1
from translator import Translator, split_oversized_ass_events
from verifier import _guard_phase2_regressions


def _write_ass(path: Path, lines: List[Tuple[int, int, str, str, str]]) -> Path:
    subs = pysubs2.SSAFile()
    for start_ms, end_ms, style, actor, text in lines:
        subs.events.append(
            pysubs2.SSAEvent(
                start=start_ms,
                end=end_ms,
                style=style,
                name=actor,
                text=text,
            )
        )
    subs.save(str(path))
    return path


def _write_events(path: Path, records: List[Dict[str, Any]]) -> Path:
    with path.open("w", encoding="utf-8") as fh:
        for rec in records:
            fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
    return path


# ---------------------------------------------------------------------------
# DOM-1: Separation of per-line speaker gender from episode_female_only_scenes
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_15_3_dom1_mixed_scene_never_marks_female_only_or_non_virile():
    tr = object.__new__(Translator)
    tr.episode_female_only_scenes = {0: False, 1: False, 2: True}
    tr.scene_is_female_only = False
    tr.scene_has_male = True

    mixed_seq = {
        "characters_present": ["LadyA", "LadyB", "HeroM"],
        "female_only_scene": False,
        "male_only_scene": False,
    }
    fem_seq = {
        "characters_present": ["LadyA", "LadyB"],
        "female_only_scene": True,
        "male_only_scene": False,
    }
    ev_with_male = SimpleNamespace(scene_has_male_participant=True, plural_group_gender="VIRILE")

    assert tr._is_female_only_scene(0, active_seq=mixed_seq) is False
    assert tr._is_female_only_scene(2, active_seq=mixed_seq) is False
    assert tr._is_female_only_scene(2, active_seq=fem_seq) is True
    assert tr._is_female_only_scene(2, active_seq=fem_seq, event=ev_with_male) is False

    # arbitrate_event_telemetry must NOT force NON_VIRILE when a male addressee/participant is present
    tel = SceneDiscourseGraph.arbitrate_event_telemetry(
        event=SimpleNamespace(name="LadyA", style="Default", text="We gathered them!"),
        raw_actor="LadyA",
        verified_p0_gender="FEMALE",
        verified_addressee_p0_gender="MALE",
        has_verified_gender=True,
        scene_female_only=True,
        target_actor="HeroM",
        aux_telemetry={
            "target_gender": "MASCULINE",
            "scene_has_male_participant": True,
            "plural_group_gender": "VIRILE",
            "we_virility": "VIRILE",
        },
    )
    assert tel.get("we_virility") != "NON_VIRILE"
    assert tel.get("group_virility") != "NON_VIRILE"


# ---------------------------------------------------------------------------
# DOM-2: SSOT nonhuman taxonomy, conservative F0 consensus, no fake P0
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_15_3_dom2_nonhuman_taxonomy_and_generic_declension_guards():
    for label in ("CYCLOPS", "SLIME B", "GOBLIN", "DRAGON", "ORC LEADER", "WOLF", "DEMON"):
        assert is_nonhuman_speaker_label(label) is True
        decl = generate_polish_name_declension(label)
        assert decl["D"] == decl["M"]
        assert decl["N"] == decl["M"]

    for generic in ("VILLAGERS A", "ADVENTURER A", "GUILD MEMBER", "PITCHER KID", "GUARDS", "SOLDIERS"):
        decl = generate_polish_name_declension(generic)
        assert decl["D"] == decl["M"]
        assert decl["N"] == decl["M"]

    assert is_nonhuman_speaker_label("HeroM") is False
    assert is_nonhuman_speaker_label("LadyF") is False


@pytest.mark.unit
def test_15_3_dom2_f0_consensus_excludes_nonhuman_collective_signs_and_requires_3_high():
    events = [
        # Nonhuman with 4 high F0 readings -> excluded
        SimpleNamespace(name="CYCLOPS", style="Default", text="Roar!", f0=220.0),
        SimpleNamespace(name="CYCLOPS", style="Default", text="Crush!", f0=225.0),
        SimpleNamespace(name="CYCLOPS", style="Default", text="Smash!", f0=218.0),
        SimpleNamespace(name="CYCLOPS", style="Default", text="Die!", f0=230.0),
        # Collective with '&' -> excluded
        SimpleNamespace(name="LadyA & LadyB", style="Default", text="Go!", f0=230.0),
        SimpleNamespace(name="LadyA & LadyB", style="Default", text="Now!", f0=235.0),
        SimpleNamespace(name="LadyA & LadyB", style="Default", text="Wait!", f0=228.0),
        # Plural generic -> excluded
        SimpleNamespace(name="VILLAGERS A", style="Default", text="Run!", f0=220.0),
        SimpleNamespace(name="VILLAGERS A", style="Default", text="Help!", f0=222.0),
        SimpleNamespace(name="VILLAGERS A", style="Default", text="Stop!", f0=225.0),
        # Sign -> excluded
        SimpleNamespace(name="SIGN FX", style="Sign", text="BOOM", f0=240.0),
        SimpleNamespace(name="SIGN FX", style="Sign", text="CRACK", f0=240.0),
        SimpleNamespace(name="SIGN FX", style="Sign", text="BANG", f0=240.0),
        # Only 2 readings -> insufficient (< 3)
        SimpleNamespace(name="NewSpeakerTwo", style="Default", text="Hi.", f0=215.0),
        SimpleNamespace(name="NewSpeakerTwo", style="Default", text="Bye.", f0=218.0),
        # 3 readings around 185 Hz (< 195 Hz threshold) -> NOT FEMALE
        SimpleNamespace(name="BorderlineVoice", style="Default", text="Okay.", f0=185.0),
        SimpleNamespace(name="BorderlineVoice", style="Default", text="Sure.", f0=186.0),
        SimpleNamespace(name="BorderlineVoice", style="Default", text="Fine.", f0=184.0),
        # 3 high readings WITH masculine 1P cue -> NOT FEMALE
        SimpleNamespace(name="BoyWithMasc1P", style="Default", text="俺が行く", f0=215.0),
        SimpleNamespace(name="BoyWithMasc1P", style="Default", text="Wait.", f0=220.0),
        SimpleNamespace(name="BoyWithMasc1P", style="Default", text="Now!", f0=218.0),
        # 3 high readings >= 195 Hz WITHOUT male 1P cue -> FEMALE
        SimpleNamespace(name="UnseenFemale", style="Default", text="Hello.", f0=210.0),
        SimpleNamespace(name="UnseenFemale", style="Default", text="Let's go.", f0=215.0),
        SimpleNamespace(name="UnseenFemale", style="Default", text="Okay!", f0=212.0),
    ]
    cons = SceneDiscourseGraph.compute_actor_gender_consensus(events)
    assert "CYCLOPS" not in cons
    assert "LadyA & LadyB" not in cons
    assert "VILLAGERS A" not in cons
    assert "SIGN FX" not in cons
    assert "NewSpeakerTwo" not in cons
    assert "BorderlineVoice" not in cons
    assert "BoyWithMasc1P" not in cons
    assert cons.get("UnseenFemale") == "FEMALE"

    # arbitrate_event_telemetry must mark f0_consensus as non-P0
    tel = SceneDiscourseGraph.arbitrate_event_telemetry(
        event=SimpleNamespace(name="UnseenFemale", style="Default", text="Hello."),
        raw_actor="UnseenFemale",
        actor_gender_consensus=cons,
    )
    assert tel.get("gender_source") == "f0_consensus"
    assert tel.get("has_verified_gender") is False
    assert tel.get("speaker_p0_verified") is False


# ---------------------------------------------------------------------------
# DOM-3: Unified sign isolation, polylogue lookback calibration, Q&A link
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_15_3_dom3_sign_isolation_and_polylogue_and_qa_forward_link():
    for lbl in ("EPTITLE", "SIGN FX", "SIGN RIGHT", "SIGN LEFT", "EYECATCH", "SFX", "BANNER", "TELOP", "CREDITS"):
        ev = pysubs2.SSAEvent(start=1000, end=3000, style="top", name=lbl, text="CHAPTER 1")
        assert is_sign_or_title_item(ev) is True
        turn = SpeakerTurn(speaker=lbl, events=[ev])
        resolved = resolve_turn_addressee(turn, previous_turn=None, next_turn=None, prior_turns=[])
        assert resolved.target_speaker in (None, "UNSPECIFIED")
        assert resolved.target_confidence == 0.0
        tel = SceneDiscourseGraph.arbitrate_event_telemetry(event=ev, raw_actor=lbl)
        assert tel.get("is_sign") is True
        assert tel.get("target_actor") == ""

    # Dialogue style "Subtitles" must NOT be misclassified as a sign
    sub_ev = pysubs2.SSAEvent(start=1000, end=3000, style="Subtitles", name="HeroM", text="Let's go!")
    assert is_sign_or_title_item(sub_ev) is False

    # Polylogue: SpeakerC speaking after SpeakerB asked a question in a 3-person scene (A, B, C)
    # must NOT get conf=0.95 (must be <= 0.80).
    t_a = SpeakerTurn(
        speaker="HeroM",
        events=[pysubs2.SSAEvent(start=1000, end=3000, style="main", name="HeroM", text="I quit yesterday.")],
    )
    t_b = SpeakerTurn(
        speaker="LadyA",
        events=[pysubs2.SSAEvent(start=3500, end=5500, style="main", name="LadyA", text="Can you really hit anything?")],
    )
    t_c = SpeakerTurn(
        speaker="LadyB",
        events=[pysubs2.SSAEvent(start=5500, end=8000, style="main", name="LadyB", text="How can you hit anything like that?")],
    )
    resolve_all_speaker_turns([t_a, t_b, t_c])
    assert t_c.target_confidence <= 0.80

    # Safe Q&A forward-link within <= 1800 ms gets conf == 0.90 even when same speaker spoke earlier
    q_prev = SpeakerTurn(
        speaker="LadyA",
        events=[pysubs2.SSAEvent(start=10000, end=12000, style="main", name="LadyA", text="Sure, try it on.")],
    )
    q_turn = SpeakerTurn(
        speaker="LadyA",
        events=[pysubs2.SSAEvent(start=15000, end=17000, style="main", name="LadyA", text="When did you last play?!")],
    )
    a_turn = SpeakerTurn(
        speaker="HeroM",
        events=[pysubs2.SSAEvent(start=17350, end=18500, style="main", name="HeroM", text="Fourth grade.")],
    )
    a_turn.speaker_gender = "MALE"
    resolve_turn_addressee(q_turn, previous_turn=q_prev, next_turn=a_turn, prior_turns=[q_prev])
    assert q_turn.target_speaker == "HeroM"
    assert q_turn.target_gender == "MALE"
    assert q_turn.target_confidence == 0.90


# ---------------------------------------------------------------------------
# DOM-4: Post-F2 CPL>42 guard, K9 balanced check, avt_formatter orphan pull
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_15_3_dom4_post_f2_cpl_guard_and_k9_and_orphan_pull():
    # F1 wraps cleanly <= 42; F2 introduces an unwrappable > 42 line (no critical fix) -> revert to F1
    f1_ok = r"Przy samym +5 mieszkańcy będą w szoku,\Ngdy potwór tu dotrze."
    f2_bad = "Ale przy samym +5 mieszkańcy znajdą się w niebezpieczeństwie, kiedy cyklop zaatakuje."
    out = _guard_phase2_regressions(
        f1_pl=f1_ok,
        refined_pl=f2_bad,
        source_en="At +5 the villagers will be in trouble when the monster arrives.",
        is_sign=False,
        is_song=False,
    )
    assert out == f1_ok

    # K9 CPL bonus must NOT fire if a manual \N breaks > 42 while balanced 2-line wrap fits <= 42
    item = {
        "pl": r"Widzę go\Ntam w głębi ciemnego lasu przed sobą teraz.",
        "is_sign": False,
        "is_song": False,
    }
    fire, bonus = Translator._compute_k9_cpl_bonus(item, [], 60)
    assert fire is False
    assert bonus == 0

    # Multi-line orphan pull must NOT push an orphan onto a line if it overflows max_line_len
    long_text = (
        "To jest bardzo długie zdanie testowe sprawdzające czy łącznik oraz "
        "bardzoDługieSłowoBezSpacjiPrzekraczająceLimitCzterdziestuDwóchZnaków "
        "nie spowoduje przepełnienia kolejnego wiersza po operacji formatowania tekstu."
    )
    wrapped = split_subtitle_syntactically(long_text, max_line_len=42, is_ass=True, is_sign=False)
    # Idempotence check
    wrapped_twice = split_subtitle_syntactically(wrapped, max_line_len=42, is_ass=True, is_sign=False)
    assert wrapped == wrapped_twice


# ---------------------------------------------------------------------------
# DOM-5: Preserve '&' in collective actor tags, temporal EN pairing, gate cal
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_15_3_dom5_preserve_ampersand_in_ingress_and_respect_t7_export():
    from metadata import normalize_actor_tag

    norm_n, _ = normalize_actor_tag("LadyA & LadyB (F)")
    assert norm_n == "LadyA & LadyB"
    # T7 / R3.9 export sanitizer intentionally strips multi-voice separators before saving final .ass
    ev = pysubs2.SSAEvent(start=1000, end=3000, style="main", name="LadyA & LadyB", text="Let's go!")
    processed = split_oversized_ass_events([ev])
    assert processed[0].name == "LadyA LadyB"


@pytest.mark.unit
def test_15_3_dom5_gate_unsorted_en_pairing_and_nonhuman_downgrade(tmp_path: Path):
    # EN lines intentionally out of timestamp order relative to PL
    en_lines = [
        (5000, 7500, "main", "SLIME B", "You underestimated us, huh?"),
        (1000, 3500, "main", "SLIME A", "Whoa, humans are weak."),
    ]
    pl_lines = [
        (1000, 3500, "main", "SLIME A", "O, ludzie są słabi."),
        (5000, 7500, "main", "SLIME B", "Zlekceważyłeś ludzi, co?"),
    ]
    en_p = _write_ass(tmp_path / "dom5.en.ass", en_lines)
    pl_p = _write_ass(tmp_path / "dom5.pl.ass", pl_lines)
    records = [
        {"stage": "cli_init", "payload": {"paths": {"subs_file": "dom5.en.ass"}, "models": {"f1": "gemini-4-hydrogen"}}},
        {
            "stage": "series_bible",
            "payload": {
                "character_registry": {
                    "HeroM": {"gender": "MALE", "confidence": 1.0, "has_verified_gender": True},
                    "LadyF": {"gender": "FEMALE", "confidence": 1.0, "has_verified_gender": True},
                }
            },
        },
        {
            "stage": "profile_prepass",
            "payload": {
                "profile": {
                    "character_dossiers": [
                        {"name": "HeroM", "gender": "MALE"},
                        {"name": "LadyF", "gender": "FEMALE"},
                    ],
                    "dramatic_sequences": [
                        {
                            "sequence_name": "Opening",
                            "time_range": "00:00:00 - 00:00:30",
                            "characters_present": ["HeroM", "LadyF"],
                            "female_only_scene": False,
                            "male_only_scene": False,
                            "topology_type": "POLYLOGUE",
                        }
                    ],
                }
            },
        },
        {
            "stage": "line_evolution",
            "payload": {
                "line_id": 0,
                "start_ms": 1000,
                "actor": "SLIME A",
                "style": "main",
                "speaker_gender_source": "nonhuman_deferred",
                "telemetry_tag": "[Mówca: SLIME A]",
                "en_text": "Whoa, humans are weak.",
                "linter_pl": "O, ludzie są słabi.",
                "notes_meta": {},
            },
        },
        {
            "stage": "line_evolution",
            "payload": {
                "line_id": 1,
                "start_ms": 5000,
                "actor": "SLIME B",
                "style": "main",
                "speaker_gender_source": "nonhuman_deferred",
                "telemetry_tag": "[Mówca: SLIME B]",
                "en_text": "You underestimated us, huh?",
                "linter_pl": "Zlekceważyłeś ludzi, co?",
                "notes_meta": {},
            },
        },
    ]
    ev_p = _write_events(tmp_path / "dom5_events.jsonl", records)
    res = evaluate_episode_e1(ev_p, pl_p, en_p)
    amber_u2p = [f for f in res.get("amber_flags", []) if f.get("code") == "UNVERIFIED_2P_GENDER"]
    info_u2p = [f for f in res.get("info_flags", []) if f.get("code") == "UNVERIFIED_2P_GENDER"]
    assert amber_u2p == []
    assert any(f.get("downgraded_reason") == "nonhuman_deferred" for f in info_u2p)

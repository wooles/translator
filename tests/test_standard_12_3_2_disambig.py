# -*- coding: utf-8 -*-
"""
Non-tautological Z1-pure tests for Standard 12.3.2 #9 (#9a-#9e):
EN Ambiguous Pronoun & Number Disambiguator, NUMBER_2P_MISMATCH gate,
ellipsis >5s / speaker-change capitalization, and positioned sign parens guard.
0.00 PLN, 0 external network calls, 0 anime/character proper nouns.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, List

import pysubs2
import pytest

import series_memory
from avt_linter import EpisodeQualityGate
from series_memory import SeriesBible
from tools.audit_e1_gate import evaluate_episode_e1
from translator import (
    MultimodalTranslator,
    _capitalize_leading_dialogue_char,
    _propagate_turn_addressee_number,
    _should_capitalize_after_sentence_end,
    _strip_spurious_leading_ellipsis_on_speaker_change,
    _strip_spurious_positioned_sign_parens,
    format_dry_telemetry_tag,
    is_generic_impersonal_you,
)
from whisper_disambiguator import WhisperDisambiguator


def _write_ass(path: Path, events: List[pysubs2.SSAEvent]) -> Path:
    subs = pysubs2.SSAFile()
    for ev in events:
        subs.events.append(ev)
    subs.save(str(path), encoding="utf-8")
    return path


def _write_events(path: Path, records: List[Dict[str, Any]]) -> Path:
    path.write_text(
        "\n".join(json.dumps(r, ensure_ascii=False) for r in records) + "\n",
        encoding="utf-8",
    )
    return path


def _make_offline_translator(tmp_path: Path) -> MultimodalTranslator:
    tr = MultimodalTranslator(
        api_key="mock_k0",
        model="gemini-4-hydrogen",
        enable_verifier=False,
        keep_honorifics=False,
        use_whisper=False,
        trace_log=False,
        trace_dir=str(tmp_path),
    )
    tr.verifier = None
    tr.tm = None
    tr.client = None
    tr.client_pool = None
    tr.client_pool_f1 = None
    tr.profiler = type("P", (), {"profile_episode": staticmethod(lambda *a, **kw: None)})()
    tr.manga_canon = type("M", (), {"get_or_discover_canon": staticmethod(lambda *a, **kw: None)})()
    tr.character_registry = {
        "SpeakerA": "Mężczyzna, gracz.",
        "SpeakerB": "Mężczyzna, kolega z drużyny.",
        "SpeakerC": "Mężczyzna, obserwator.",
    }
    tr.series_title = "TeamAlpha"
    sb = SeriesBible("TeamAlpha", storage_dir=tmp_path)
    sb.data["characters"] = {
        "SpeakerA": {"gender": "MALE", "grammatical_gender": "MASCULINE", "priority": "P0", "has_verified_gender": True},
        "SpeakerB": {"gender": "MALE", "grammatical_gender": "MASCULINE", "priority": "P0", "has_verified_gender": True},
        "SpeakerC": {"gender": "MALE", "grammatical_gender": "MASCULINE", "priority": "P0", "has_verified_gender": True},
    }
    sb._rebuild_actor_aliases_index()
    tr.series_bible = sb
    return tr


@pytest.mark.unit
def test_9a_whisper_plural_markers_exclude_3p_and_bare_tachi(tmp_path: Path):
    # 3rd-person plural forms must live in THIRD_PERSON_PLURAL_MARKERS and never trigger 2P PLURAL
    assert "aitsura" in WhisperDisambiguator.THIRD_PERSON_PLURAL_MARKERS
    assert "koitsura" in WhisperDisambiguator.THIRD_PERSON_PLURAL_MARKERS
    assert "あいつら" in WhisperDisambiguator.THIRD_PERSON_PLURAL_MARKERS
    for forbidden in ("tachi", "たち", "達", "domo", "ども", "共", "aitsura", "koitsura", "あいつら", "こいつら"):
        assert forbidden not in WhisperDisambiguator.PLURAL_MARKERS

    t_aitsura = WhisperDisambiguator.disambiguate_line(
        clean_en="What's this? You're worried about them?",
        jp_audio="なんだあいつらが心配か",
    )
    assert t_aitsura.addressee_number == "SINGULAR"

    t_koitsura = WhisperDisambiguator.disambiguate_line(
        clean_en="Look at these guys.",
        jp_audio="こいつらを見ろ",
    )
    assert t_koitsura.addressee_number != "PLURAL"

    # 1st-person plural -tachi must never trigger 2P PLURAL
    assert WhisperDisambiguator.disambiguate_line(clean_en="We will do our best.", jp_audio="僕たち").addressee_number != "PLURAL"
    assert WhisperDisambiguator.disambiguate_line(clean_en="We are ready.", jp_audio="俺たち").addressee_number != "PLURAL"
    assert WhisperDisambiguator.disambiguate_line(clean_en="It's our fault.", jp_audio="boku-tachi").addressee_number != "PLURAL"
    assert WhisperDisambiguator.disambiguate_line(clean_en="Wait.", jp_audio="皆無だ").addressee_number != "PLURAL"

    # True 2P plural markers must still trigger PLURAL
    assert WhisperDisambiguator.disambiguate_line(clean_en="Look at yourselves.", jp_audio="君たち").addressee_number == "PLURAL"
    assert WhisperDisambiguator.disambiguate_line(clean_en="Wait.", jp_audio="お前ら").addressee_number == "PLURAL"
    assert WhisperDisambiguator.disambiguate_line(clean_en="Wait.", jp_audio="みんな").addressee_number == "PLURAL"

    # _resolve_line_addressee must keep single SpeakerB instead of overwriting with grupa_mężczyzn on aitsura
    tr = _make_offline_translator(tmp_path)
    ev0 = pysubs2.SSAEvent(start=1000, end=2500, style="Default", name="SpeakerB", text="I'm fine.")
    ev1 = pysubs2.SSAEvent(start=2600, end=4200, style="Default", name="SpeakerA", text="What's this? You're worried about them?")
    setattr(ev1, "target_speaker", "SpeakerB")
    setattr(ev1, "target_gender", "MALE")
    setattr(ev1, "target_confidence", 0.95)
    batch = [
        (0, ev0, ev0.text, ""),
        (1, ev1, ev1.text, ""),
    ]
    cat, lbl = tr._resolve_line_addressee(
        event=ev1,
        raw_phase1_addressee="grupa_mężczyzn",
        batch_events=batch,
        event_idx=1,
        whisper_text="なんだあいつらが心配か",
        clean_text=ev1.text,
    )
    assert cat == "mężczyzna"
    assert cat != "grupa_mężczyzn"
    assert "SpeakerB" in (lbl or "")


@pytest.mark.unit
def test_9b_cascade_turn_propagation_generic_you_dyad_and_ambiguous(tmp_path: Path):
    # Level 1 & 2: PLURAL propagation across a speaker turn (ignoring SIGN and */I interruptions <= 4500 ms)
    ev0 = pysubs2.SSAEvent(start=1000, end=3000, style="Default", name="SpeakerA", text="I'd like to talk with your parents.")
    ev_sign = pysubs2.SSAEvent(start=3100, end=3600, style="Signs", name="SIGN", text=r"{\pos(10,20)}SchoolBeta")
    ev_thought = pysubs2.SSAEvent(start=3700, end=4200, style="Italics", name="SpeakerC/I", text="(What is this about?)")
    ev1 = pysubs2.SSAEvent(start=4500, end=7000, style="Default", name="SpeakerA", text="But your futures will be brighter if you come here.")
    ev2 = pysubs2.SSAEvent(start=7500, end=9500, style="Default", name="SpeakerA", text="Call the number on the card.")
    turn_map_en = _propagate_turn_addressee_number(
        [(0, ev0, ev0.text, ""), (1, ev_sign, "SchoolBeta", r"{\pos(10,20)}"), (2, ev_thought, ev_thought.text, ""), (3, ev1, ev1.text, ""), (4, ev2, ev2.text, "")],
        batch_whisper={},
        batch_clean_texts={0: ev0.text, 1: "SchoolBeta", 2: ev_thought.text, 3: ev1.text, 4: ev2.text},
    )
    assert turn_map_en.get(0) == "PLURAL"
    assert turn_map_en.get(3) == "PLURAL"
    assert turn_map_en.get(4) == "PLURAL"

    # Level 1 JP backward propagation: line 2 has 君たち -> propagates to line 1 of same speaker turn
    jp0 = pysubs2.SSAEvent(start=1000, end=2500, style="Default", name="SpeakerA", text="Where are you going?")
    jp1 = pysubs2.SSAEvent(start=3000, end=4800, style="Default", name="SpeakerA", text="Are you coming too?")
    turn_map_jp = _propagate_turn_addressee_number(
        [(0, jp0, jp0.text, ""), (1, jp1, jp1.text, "")],
        batch_whisper={0: "どこ行くんだ", 1: "君たちも来るのか"},
    )
    assert turn_map_jp.get(0) == "PLURAL"
    assert turn_map_jp.get(1) == "PLURAL"

    # Level 2 negative check: "you all right?" must NOT trigger PLURAL
    assert WhisperDisambiguator.disambiguate_line(clean_en="Are you all right?", jp_audio="daijoubu?").addressee_number == "SINGULAR"

    # Level 3: generic/impersonal you detector
    assert is_generic_impersonal_you("If you don't swing at the first pitch, you're no good.") is True
    assert is_generic_impersonal_you("Once you get stuck, it's hard.") is True
    assert is_generic_impersonal_you("SpeakerB, are you worried?") is False
    assert is_generic_impersonal_you("SpeakerB, if you miss, run!") is False

    # Level 3, 4 & 5 integration via _prepare_batch_prompt (without breaking format_dry_telemetry_tag contract)
    assert "AMBIGUOUS" not in format_dry_telemetry_tag(
        speaker_gender="MASCULINE",
        target_gender="AMBIGUOUS",
        speaker_name="SpeakerA",
    )

    tr = _make_offline_translator(tmp_path)
    # Level 4: 2 vocal speakers + 1 thought observer SpeakerC/I -> vocal dyad, NO artificial POLYLOGUE or group label
    d0 = pysubs2.SSAEvent(start=10000, end=12000, style="Default", name="SpeakerA", text="Where were you yesterday?")
    d1 = pysubs2.SSAEvent(start=12200, end=14000, style="Default", name="SpeakerB", text="At SchoolBeta practicing.")
    d2 = pysubs2.SSAEvent(start=14200, end=16000, style="Italics", name="SpeakerC/I", text="(They seem serious today.)")
    prompt_dyad = tr._prepare_batch_prompt(
        batch_events=[(0, d0, d0.text, ""), (1, d1, d1.text, ""), (2, d2, d2.text, "")],
        history_context=[],
    )
    assert "POLYLOGUE" not in prompt_dyad
    assert "Adresat: Grupa Mężczyzn" not in prompt_dyad
    assert "Adresat: SpeakerB (MASCULINE)" in prompt_dyad

    # Level 3 & 5 inside a 3-vocal-speaker scene: generic line emits GENERIC_IMPERSONAL; ungrounded 2P emits AMBIGUOUS hint outside [...]
    a0 = pysubs2.SSAEvent(start=20000, end=22000, style="Default", name="SpeakerA", text="If you don't swing at the first pitch, you're no good.")
    a1 = pysubs2.SSAEvent(start=22500, end=24500, style="Default", name="SpeakerB", text="You might be missing something important.")
    a2 = pysubs2.SSAEvent(start=25000, end=27000, style="Default", name="SpeakerC", text="Watch carefully.")
    prompt_ambig = tr._prepare_batch_prompt(
        batch_events=[(0, a0, a0.text, ""), (1, a1, a1.text, ""), (2, a2, a2.text, "")],
        history_context=[],
    )
    assert "Tryb 2. osoby: GENERIC_IMPERSONAL" in prompt_ambig
    assert "Liczba_2os: AMBIGUOUS" in prompt_ambig
    # Telemetry [...] brackets themselves never contain AMBIGUOUS
    for tline in prompt_ambig.splitlines():
        if "📡 TELEMETRIA:" in tline:
            assert "AMBIGUOUS" not in tline


@pytest.mark.unit
def test_9c_audit_e1_gate_number_2p_mismatch(tmp_path: Path):
    # Case 1: SINGULAR addressee + 2P-PL verb in PL without JP/EN plural/dual cues (aitsura must NOT excuse it!) -> NUMBER_2P_MISMATCH
    en_bad = _write_ass(
        tmp_path / "num_bad.en.ass",
        [pysubs2.SSAEvent(start=1000, end=3000, style="Default", name="SpeakerA", text="What's this? You're worried about them?")],
    )
    pl_bad = _write_ass(
        tmp_path / "num_bad.pl.ass",
        [pysubs2.SSAEvent(start=1000, end=3000, style="Default", name="SpeakerA", text="Co jest? Martwicie się o nich?")],
    )
    ev_bad = _write_events(
        tmp_path / "num_bad_events.jsonl",
        [
            {"stage": "cli_init", "payload": {"paths": {"subs_file": str(en_bad)}, "models": {"f1": "gemini-4-hydrogen"}}},
            {
                "stage": "scene_discourse",
                "payload": {
                    "turns": [
                        "<SpeakerTurn speaker='SpeakerA' events=1 duration=2000ms target='SpeakerB' gender='MALE' conf=0.95 number='SINGULAR' plural=False lock=False male_in_scene=True group_gender='VIRILE' you_group='VIRILE'>"
                    ]
                },
            },
            {
                "stage": "line_evolution",
                "payload": {
                    "line_id": 0,
                    "start_ms": 1000,
                    "end_ms": 3000,
                    "actor": "SpeakerA",
                    "en_text": "What's this? You're worried about them?",
                    "jp_audio": "なんだあいつらが心配か",
                    "telemetry_tag": "[Mówca: SpeakerA (MASCULINE) | Adresat: SpeakerB (MASCULINE)]",
                    "notes_meta": {"obs13c_target_conf": 0.95},
                    "linter_pl": "Co jest? Martwicie się o nich?",
                },
            },
        ],
    )
    res_bad = evaluate_episode_e1(ev_bad, pl_bad, en_bad)
    num_flags = [f for f in res_bad["amber_flags"] if f["code"] == "NUMBER_2P_MISMATCH"]
    assert len(num_flags) == 1
    assert "'Martwicie'" in num_flags[0]["snippet"]
    assert res_bad["status"] == "AMBER-SPOT" and res_bad["exit_code"] == 2

    # Case 2: Valid duals/plurals (you two, you guys, 君たち) and -cie noun/adverb whitelist -> 0 NUMBER_2P_MISMATCH
    ok_cases = [
        ("You two did great.", "Świetnie zagraliście.", "futari tomo"),
        ("You guys better run.", "Lepiej uciekajcie.", ""),
        ("Listen carefully.", "Posłuchajcie uważnie.", "君たち、よく聞け"),
        ("Of course, you're still living in this world.", "Oczywiście, twoje życie na tym świecie\\Nw tym momencie ma sens.", "omae no jinsei"),
    ]
    en_ok_evs = [
        pysubs2.SSAEvent(start=1000 + i * 6000, end=5000 + i * 6000, style="Default", name="SpeakerA", text=en_t)
        for i, (en_t, _, _) in enumerate(ok_cases)
    ]
    pl_ok_evs = [
        pysubs2.SSAEvent(start=1000 + i * 6000, end=5000 + i * 6000, style="Default", name="SpeakerA", text=pl_t)
        for i, (_, pl_t, _) in enumerate(ok_cases)
    ]
    en_ok = _write_ass(tmp_path / "num_ok.en.ass", en_ok_evs)
    pl_ok = _write_ass(tmp_path / "num_ok.pl.ass", pl_ok_evs)
    ev_ok = _write_events(
        tmp_path / "num_ok_events.jsonl",
        [
            {"stage": "cli_init", "payload": {"paths": {"subs_file": str(en_ok)}, "models": {"f1": "gemini-4-hydrogen"}}},
            {
                "stage": "scene_discourse",
                "payload": {
                    "turns": [
                        "<SpeakerTurn speaker='SpeakerA' events=1 duration=2000ms target='SpeakerB' gender='MALE' conf=0.95 number='SINGULAR' plural=False lock=False male_in_scene=True group_gender='VIRILE' you_group='VIRILE'>"
                        for _ in ok_cases
                    ]
                },
            },
            *[
                {
                    "stage": "line_evolution",
                    "payload": {
                        "line_id": i,
                        "start_ms": 1000 + i * 6000,
                        "end_ms": 5000 + i * 6000,
                        "actor": "SpeakerA",
                        "en_text": en_t,
                        "jp_audio": jp_t,
                        "telemetry_tag": "[Mówca: SpeakerA (MASCULINE) | Adresat: SpeakerB (MASCULINE)]",
                        "notes_meta": {"obs13c_target_conf": 0.95},
                        "linter_pl": pl_t,
                    },
                }
                for i, (en_t, pl_t, jp_t) in enumerate(ok_cases)
            ],
        ],
    )
    res_ok = evaluate_episode_e1(ev_ok, pl_ok, en_ok)
    assert not any(f["code"] == "NUMBER_2P_MISMATCH" for f in res_ok["amber_flags"])
    assert res_ok["status"] == "GREEN" and res_ok["exit_code"] == 0


@pytest.mark.unit
def test_9d_ellipsis_pause_over_5s_and_leading_ellipsis_on_speaker_change(tmp_path: Path):
    # 1. Same speaker after '...' with 13250 ms gap & EN starting uppercase sentence -> True (capitalize)
    assert (
        _should_capitalize_after_sentence_end(
            curr_text="wiedziałem.",
            curr_speaker="SpeakerA/I",
            curr_track="bottom",
            last_ended_by_track={"bottom": False},
            last_ended_by_speaker={"speakera/i": False},
            curr_start_ms=911650,
            last_end_ms_by_speaker={"speakera/i": 898400},
            last_ended_ellipsis_by_speaker={"speakera/i": True},
            orig_en="I knew it.",
        )
        is True
    )
    # 2. Same speaker after '...' with short 800 ms gap -> False (preserve lowercase continuation)
    assert (
        _should_capitalize_after_sentence_end(
            curr_text="ale to nie koniec.",
            curr_speaker="SpeakerA/I",
            curr_track="bottom",
            last_ended_by_track={"bottom": False},
            last_ended_by_speaker={"speakera/i": False},
            curr_start_ms=899200,
            last_end_ms_by_speaker={"speakera/i": 898400},
            last_ended_ellipsis_by_speaker={"speakera/i": True},
            orig_en="but it isn't over.",
        )
        is False
    )

    # 3. Audit gate detects LOWERCASE_AFTER_SENTENCE_END on > 5s same-speaker ellipsis gap, not on 800 ms gap
    en_gap = _write_ass(
        tmp_path / "gap.en.ass",
        [
            pysubs2.SSAEvent(start=10000, end=14000, style="Italics", name="SpeakerA/I", text="This spot feels kinda..."),
            pysubs2.SSAEvent(start=27250, end=29000, style="Italics", name="SpeakerA/I", text="I knew it."),
            pysubs2.SSAEvent(start=30000, end=32000, style="Italics", name="SpeakerA/I", text="Actually..."),
            pysubs2.SSAEvent(start=32800, end=34500, style="Italics", name="SpeakerA/I", text="never mind."),
        ],
    )
    pl_gap = _write_ass(
        tmp_path / "gap.pl.ass",
        [
            pysubs2.SSAEvent(start=10000, end=14000, style="Italics", name="SpeakerA/I", text="To miejsce wydaje się jakieś..."),
            pysubs2.SSAEvent(start=27250, end=29000, style="Italics", name="SpeakerA/I", text="wiedziałem."),
            pysubs2.SSAEvent(start=30000, end=32000, style="Italics", name="SpeakerA/I", text="W sumie..."),
            pysubs2.SSAEvent(start=32800, end=34500, style="Italics", name="SpeakerA/I", text="nieważne."),
        ],
    )
    ev_gap = _write_events(
        tmp_path / "gap_events.jsonl",
        [{"stage": "cli_init", "payload": {"paths": {"subs_file": str(en_gap)}, "models": {"f1": "gemini-4-hydrogen"}}}],
    )
    res_gap = evaluate_episode_e1(ev_gap, pl_gap, en_gap)
    lc_flags = [f for f in res_gap["amber_flags"] if f["code"] == "LOWERCASE_AFTER_SENTENCE_END"]
    assert len(lc_flags) == 1 and lc_flags[0]["ass_idx"] == 2

    # 4. Leading ellipsis stripping on speaker change when EN starts fresh uppercase sentence
    assert (
        _strip_spurious_leading_ellipsis_on_speaker_change(
            "...nie przepraszaj.",
            orig_en="Don't apologize.",
            curr_speaker="SpeakerB",
            prev_speaker="SpeakerA",
        )
        == "Nie przepraszaj."
    )
    assert (
        _strip_spurious_leading_ellipsis_on_speaker_change(
            "…myślałeś, że się uda?",
            orig_en="You thought it would work?",
            curr_speaker="SpeakerB",
            prev_speaker="SpeakerA",
        )
        == "Myślałeś, że się uda?"
    )
    # Keep ellipsis when EN explicitly begins with '...' or same speaker continues
    assert (
        _strip_spurious_leading_ellipsis_on_speaker_change(
            "...i wtedy poszliśmy.",
            orig_en="...and then we left.",
            curr_speaker="SpeakerB",
            prev_speaker="SpeakerA",
        )
        == "...i wtedy poszliśmy."
    )
    assert (
        _strip_spurious_leading_ellipsis_on_speaker_change(
            "...co?",
            orig_en="Huh?",
            curr_speaker="SpeakerA",
            prev_speaker="SpeakerA",
        )
        == "...co?"
    )


@pytest.mark.unit
def test_9e_strip_spurious_parens_on_positioned_signs_only(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    # Direct unit assertions on _strip_spurious_positioned_sign_parens
    assert _strip_spurious_positioned_sign_parens("(TeamAlpha)", "TeamAlpha", r"{\pos(100,200)}") == "TeamAlpha"
    assert _strip_spurious_positioned_sign_parens("(TeamAlpha)", "TeamAlpha", r"{\move(10,20,30,40)}") == "TeamAlpha"
    assert (
        _strip_spurious_positioned_sign_parens("(Pozycje w obronie)", "Positions (Defense)", r"{\pos(120,240)}")
        == "Pozycje w obronie"
    )
    assert (
        _strip_spurious_positioned_sign_parens("Pozycje (obrona)", "Positions (Defense)", r"{\pos(120,240)}")
        == "Pozycje (obrona)"
    )
    assert _strip_spurious_positioned_sign_parens("(A) (B)", "A B", r"{\pos(120,240)}") == "(A) (B)"
    assert _strip_spurious_positioned_sign_parens("(Oryginał)", "(Original)", r"{\pos(120,240)}") == "(Oryginał)"
    assert _strip_spurious_positioned_sign_parens(r"{\an8}(Plansza)", "Board", r"{\an8}") == r"{\an8}(Plansza)"

    # Full translate_file offline recomposition verification for #9d + #9e combined
    tr = _make_offline_translator(tmp_path)
    monkeypatch.setattr("translator.get_anime_context", lambda *a, **kw: {})
    monkeypatch.setattr(
        series_memory,
        "SeriesBible",
        lambda *a, **kw: SeriesBible(*a, storage_dir=tmp_path, **kw),
    )
    monkeypatch.setattr(EpisodeQualityGate, "audit_and_fix_entire_episode", staticmethod(lambda subs_arg, *a, **kw: (subs_arg, [])))

    in_ass = tmp_path / "syn_disambig.en.ass"
    out_ass = tmp_path / "syn_disambig.pl.ass"
    events = [
        pysubs2.SSAEvent(start=1000, end=3000, style="Signs", name="sign", text=r"{\pos(159,310)}TeamAlpha"),
        pysubs2.SSAEvent(start=3500, end=5500, style="Signs", name="sign", text=r"{\move(10,20,40,20)}(Original)"),
        pysubs2.SSAEvent(start=6000, end=8000, style="Default", name="SIGN", text=r"{\an8}Board"),
        pysubs2.SSAEvent(start=10000, end=14000, style="Italics", name="SpeakerA/I", text="This spot feels kinda..."),
        pysubs2.SSAEvent(start=27250, end=29000, style="Italics", name="SpeakerA/I", text="I knew it."),
        pysubs2.SSAEvent(start=30000, end=31000, style="Default", name="SpeakerA", text="I'm so—"),
        pysubs2.SSAEvent(start=31000, end=32500, style="Default", name="SpeakerB", text="Don't apologize."),
    ]
    _write_ass(in_ass, events)
    cp_path = in_ass.with_suffix(".checkpoint.json")
    cp_path.write_text(
        json.dumps(
            {
                "translated_results": {
                    "0": "(TeamAlpha)",
                    "1": "(Oryginał)",
                    "2": "(Plansza)",
                    "3": "To miejsce wydaje się jakieś...",
                    "4": "wiedziałem.",
                    "5": "Prze...",
                    "6": "...nie przepraszaj.",
                }
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    tr.translate_file(str(in_ass), output_path=str(out_ass))
    out_subs = pysubs2.load(str(out_ass), encoding="utf-8")
    assert len(out_subs.events) == 7
    assert out_subs.events[0].text.endswith("TeamAlpha") and "(TeamAlpha)" not in out_subs.events[0].text
    assert out_subs.events[1].text.endswith("(Oryginał)")
    assert "(Plansza)" in out_subs.events[2].text
    assert out_subs.events[4].text.endswith("Wiedziałem.")
    assert out_subs.events[6].text == "Nie przepraszaj."

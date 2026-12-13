# -*- coding: utf-8 -*-
"""
Regression tests for Standard 13.x-10 (10a -> 10b).
100% Z1-pure (zero anime/character proper names, zero network calls).
"""

import json
from pathlib import Path
import sys

import pysubs2

_TOOLS_DIR = str(Path(__file__).resolve().parent.parent / "tools")
if _TOOLS_DIR not in sys.path:
    sys.path.insert(0, _TOOLS_DIR)

from audit_e1_gate import evaluate_episode_e1
from glossary_manager import GlossaryManager
from translator import enforce_locked_glossary_terms


def test_13x10a_locked_glossary_preserves_inflected_three_letter_noun_in_multiword_term():
    glossary_era = [{"term_en": "New Holy Era", "translation_pl": "Nowa Era Dawna"}]

    # Genitive 3-letter noun ("Era" -> "Ery") in 3-word term must NOT degrade to nominative
    out_gen = enforce_locked_glossary_terms(
        en_text="December 5th, 767, New Holy Era",
        candidate_pl="5 grudnia 767 roku Nowej Ery Dawnej",
        phase1_pl="5 grudnia 767 roku Nowej Era Dawna",
        glossary_entries=glossary_era,
    )
    assert out_gen == "5 grudnia 767 roku Nowej Ery Dawnej"

    # Locative 4-letter form ("Era" -> "Erze") must also remain preserved
    out_loc = enforce_locked_glossary_terms(
        en_text="In the New Holy Era, peace finally came.",
        candidate_pl="W Nowej Erze Dawnej nastał pokój.",
        phase1_pl="W Nowej Era Dawna nastał pokój.",
        glossary_entries=glossary_era,
    )
    assert out_loc == "W Nowej Erze Dawnej nastał pokój."

    # Another 3-letter inflected noun ("Oko" / "Oka") in a 3-word organization title
    glossary_eye = [{"term_en": "Order of the Golden Eye", "translation_pl": "Zakon Złotego Oka"}]
    out_eye = enforce_locked_glossary_terms(
        en_text="Knights of the Order of the Golden Eye arrived.",
        candidate_pl="Rycerze Zakonu Złotego Oka przybyli.",
        phase1_pl="Rycerze Zakon Złotego Oka przybyli.",
        glossary_entries=glossary_eye,
    )
    assert out_eye == "Rycerze Zakonu Złotego Oka przybyli."


def test_13x10a_glossary_manager_protects_surname_after_middle_initial():
    glossary = {"Westland": "Zachodnia"}

    out_mixed, _ = GlossaryManager.apply_deterministic_overrides(
        "Wielki książę DukeA F. Westland z księstwa Westland",
        glossary,
    )
    assert out_mixed == "Wielki książę DukeA F. Westland z księstwa Zachodnia"

    out_surname_only, _ = GlossaryManager.apply_deterministic_overrides(
        "DukeA F. Westland wydał rozkaz.",
        glossary,
    )
    assert out_surname_only == "DukeA F. Westland wydał rozkaz."

    out_place_only, _ = GlossaryManager.apply_deterministic_overrides(
        "Wojska z Westland wkroczyły o świcie.",
        glossary,
    )
    assert out_place_only == "Wojska z Zachodnia wkroczyły o świcie."


def _write_synthetic_episode(tmp_path: Path, pl_lines, en_lines, records):
    pl_subs = pysubs2.SSAFile()
    en_subs = pysubs2.SSAFile()
    for start, end, style, name, text in pl_lines:
        pl_subs.events.append(pysubs2.SSAEvent(start=start, end=end, style=style, name=name, text=text))
    for start, end, style, name, text in en_lines:
        en_subs.events.append(pysubs2.SSAEvent(start=start, end=end, style=style, name=name, text=text))
    pl_path = tmp_path / "ep.pl.ass"
    en_path = tmp_path / "ep.en.ass"
    ev_path = tmp_path / "ep_events.jsonl"
    pl_subs.save(str(pl_path))
    en_subs.save(str(en_path))
    ev_path.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in records) + "\n", encoding="utf-8")
    return ev_path, pl_path, en_path


def test_13x10b_gate_allows_legitimate_newline_before_capital_n_word_and_still_catches_eqg_double_n(tmp_path):
    pl_lines = [
        (1000, 4500, "Default", "NarratorA", r"Aż nadszedł 5 grudnia 767 roku\NNowej Ery Dawnej."),
        (5500, 8500, "Default", "NarratorA", r"Fale wody\NNuniosły statek."),
    ]
    en_lines = [
        (1000, 4500, "Default", "NarratorA", "Until December 5th, 767 of the New Holy Era arrived."),
        (5500, 8500, "Default", "NarratorA", "The rushing waves carried the ship away."),
    ]
    records = [
        {
            "stage": "series_bible",
            "payload": {
                "bible_summary": {"slug": "synth_double_n"},
                "character_registry": {
                    "NarratorA": {"gender": "MALE", "confidence": 0.99, "has_verified_gender": True},
                },
                "relations": {},
            },
        },
        {
            "stage": "line_evolution",
            "payload": {
                "line_id": 0,
                "start_ms": 1000,
                "actor": "NarratorA",
                "en_text": "Until December 5th, 767 of the New Holy Era arrived.",
                "linter_pl": r"Aż nadszedł 5 grudnia 767 roku\NNowej Ery Dawnej.",
                "telemetry_tag": "[Mówca: NarratorA (MASCULINE)]",
                "is_sign": False,
                "is_song": False,
                "is_internal_monologue": False,
            },
        },
        {
            "stage": "line_evolution",
            "payload": {
                "line_id": 1,
                "start_ms": 5500,
                "actor": "NarratorA",
                "en_text": "The rushing waves carried the ship away.",
                "linter_pl": r"Fale wody\Nuniosły statek.",
                "telemetry_tag": "[Mówca: NarratorA (MASCULINE)]",
                "is_sign": False,
                "is_song": False,
                "is_internal_monologue": False,
            },
        },
    ]
    ev_path, pl_path, en_path = _write_synthetic_episode(tmp_path, pl_lines, en_lines, records)
    res = evaluate_episode_e1(ev_path, pl_path, en_path)

    bs_flags = [f for f in res["red_flags"] if f["code"] == "STRAY_BACKSLASH"]
    assert len(bs_flags) == 1
    assert bs_flags[0]["ass_idx"] == 2
    assert r"\NNuniosły" in bs_flags[0]["snippet"]

# -*- coding: utf-8 -*-
"""
Regression tests for Standard 13.x-10 (10a -> 10b).
100% Z1-pure (zero anime/character proper names, zero network calls).
"""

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

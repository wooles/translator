# -*- coding: utf-8 -*-
"""
Regression tests for Standard 13.x-12 (12a -> 12b+12c).
100% Z1-pure (zero anime/character proper names, zero network calls).
"""

from series_memory import SeriesBible
from translator import (
    _guard_f2_silent_lexical_drift,
    sanitize_sub_text,
)


def test_13x12a_bare_alias_verbatim_in_en_is_never_overwritten_by_different_canon(tmp_path):
    bible = SeriesBible(series_name="SynthAliasGuard", db_path=str(tmp_path / "synth_alias_bible.json"))
    bible.data["characters"] = {
        "SecretName": {
            "name": "SecretName",
            "gender": "FEMALE",
            "grammatical_gender": "FEMININE",
            "confidence": 0.99,
            "priority": "P0",
            "has_verified_gender": True,
            "aliases": ["SecretName", "CoverName"],
        }
    }
    bible.data["declensions"] = {
        "SecretName": {"M": "SecretName", "D": "SecretName", "N": "SecretName"}
    }

    out = bible.substitute_canonical_honorific_alias(
        text="CoverName, co się stało?",
        source_en="CoverName, what is wrong?",
        series_bible=bible,
        declensions=bible.data["declensions"],
        characters=bible.data["characters"],
    )
    assert out == "CoverName, co się stało?"


def test_13x12a_honorific_alias_in_en_still_normalizes_to_canonical_declension(tmp_path):
    bible = SeriesBible(series_name="SynthHonorificAlias", db_path=str(tmp_path / "synth_hon_bible.json"))
    bible.data["characters"] = {
        "HeroNick": {
            "name": "HeroNick",
            "gender": "MALE",
            "grammatical_gender": "MASCULINE",
            "confidence": 0.99,
            "priority": "P0",
            "has_verified_gender": True,
            "aliases": ["HeroNick", "Nick-chan", "Nick"],
        }
    }
    bible.data["declensions"] = {
        "HeroNick": {"M": "HeroNick", "N": "HeroNickiem"}
    }

    out = bible.substitute_canonical_honorific_alias(
        text="Może pójdę z Nick.",
        source_en="Maybe I'll go with Nick-chan.",
        series_bible=bible,
        declensions=bible.data["declensions"],
        characters=bible.data["characters"],
    )
    assert out == "Może pójdę z HeroNickiem."


def test_13x12b_sanitize_sub_text_repairs_quoted_ass_tags_and_deduplicates():
    assert sanitize_sub_text('Nic nie dało, {"i1"}sygnał{"i0"}!') == r"Nic nie dało, {\i1}sygnał{\i0}!"
    assert sanitize_sub_text(r'{\i1}{"i1"}Hasło, hasło,{"i0"}{\i0}') == r"{\i1}Hasło, hasło,{\i0}"
    assert sanitize_sub_text("{'b1'}Uwaga{'b0'}") == r"{\b1}Uwaga{\b0}"


def test_13x12c_silent_f2_drift_guard_lowers_spurious_cap_after_comma_newline_and_preserves_proper_noun():
    # Silent capitalization directly after ',\N' with changes_made=None -> lowered
    p1 = r"Jestem tylko staruszkiem,\Nktóry pilnuje domu."
    cand_bad = r"Jestem tylko staruszkiem,\NKtóry pilnuje domu."
    out_fixed, tag_fixed = _guard_f2_silent_lexical_drift(p1, cand_bad, changes_made=None)
    assert out_fixed == r"Jestem tylko staruszkiem,\Nktóry pilnuje domu."
    assert tag_fixed == "post_f2:silent_mid_sentence_cap_revert"

    # Proper noun capitalized in phase1_pl -> preserved untouched
    p1_prop = "Słuchaj uważnie, Marku."
    cand_prop = r"Słuchaj uważnie,\NMarku."
    out_prop, tag_prop = _guard_f2_silent_lexical_drift(p1_prop, cand_prop, changes_made=None)
    assert out_prop == r"Słuchaj uważnie,\NMarku."
    assert tag_prop is None

    # Explicit changes_made -> not overridden
    out_exp, tag_exp = _guard_f2_silent_lexical_drift(p1, cand_bad, changes_made="Korekta")
    assert out_exp == cand_bad
    assert tag_exp is None

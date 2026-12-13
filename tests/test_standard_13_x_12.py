# -*- coding: utf-8 -*-
"""
Regression tests for Standard 13.x-12 (12a -> 12b+12c).
100% Z1-pure (zero anime/character proper names, zero network calls).
"""

from series_memory import SeriesBible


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

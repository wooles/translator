# -*- coding: utf-8 -*-
"""
Non-tautological Z1-pure tests for Standard 12.3.2 #5:
SeriesBible RAM alias sanitization (Zero-Cosmetic, 0 B diff on *_bible.json)
and protection against adult character hijacking by age variants
(LITTLE / YOUNG / CHILD <NAME>).
0.00 PLN, 0 network calls, 0 anime proper nouns.
"""

from __future__ import annotations

import json
import urllib.request
from pathlib import Path

import pysubs2
import pytest

from scene_discourse import SceneDiscourseGraph
from series_memory import (
    POISONED_SINGLE_WORD_ALIASES,
    SeriesBible,
    _extract_age_variant_base,
    is_poisoned_single_word_alias,
)


def _disable_network(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ENABLE_EXTERNAL_GENDER_RESOLVER", "false")

    def _forbid_http(*args, **kwargs):
        raise AssertionError("Network HTTP call is forbidden in offline unit tests")

    monkeypatch.setattr(urllib.request, "urlopen", _forbid_http)


@pytest.mark.unit
def test_5a_poisoned_single_word_aliases_scrubbed_in_ram_zero_disk_diff(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    _disable_network(monkeypatch)
    bible_file = tmp_path / "synthetic_series_a_bible.json"
    raw_data = {
        "anime_title": "Synthetic Series A",
        "characters": {
            "HeroAlpha no Haha": {
                "gender": "FEMALE",
                "grammatical_gender": "FEMININE",
                "priority": "P0",
                "has_verified_gender": True,
                "confidence": 0.95,
                "aliases": ["Haha", "HeroAlpha no Haha", "no"],
                "description": "KOBIETA",
            },
            "DRAGON RIGHT": {
                "gender": "MALE",
                "grammatical_gender": "MASCULINE",
                "priority": "P0",
                "has_verified_gender": True,
                "confidence": 0.95,
                "aliases": ["DRAGON", "DRAGON RIGHT", "RIGHT"],
                "description": "MĘŻCZYZNA",
            },
            "PERSON LEFT": {
                "gender": "UNKNOWN",
                "grammatical_gender": "UNKNOWN",
                "priority": "P1",
                "has_verified_gender": False,
                "confidence": 0.50,
                "aliases": ["PERSON", "LEFT", "PERSON LEFT"],
                "description": "postać",
            },
        },
        "declensions": {},
        "glossary": {},
        "relations": {},
        "relationships": {},
    }
    bible_file.write_text(json.dumps(raw_data, ensure_ascii=False, indent=2), encoding="utf-8")
    bytes_before = bible_file.read_bytes()

    sb = SeriesBible(anime_title="Synthetic Series A", storage_dir=tmp_path)
    assert Path(sb.file_path) == bible_file

    chars = sb.data["characters"]
    assert "HeroAlpha no Haha" in chars
    assert "DRAGON RIGHT" in chars

    for bad in ("no", "Haha", "haha"):
        assert bad not in [a.lower() for a in chars["HeroAlpha no Haha"].get("aliases", [])]
    for bad in ("right", "dragon"):
        assert bad not in [a.lower() for a in chars["DRAGON RIGHT"].get("aliases", [])]
    if "PERSON LEFT" in chars:
        for bad in ("person", "left"):
            assert bad not in [a.lower() for a in chars["PERSON LEFT"].get("aliases", [])]

    for poisoned_tok in ("no", "haha", "right", "dragon", "person", "left"):
        assert poisoned_tok in POISONED_SINGLE_WORD_ALIASES
        assert is_poisoned_single_word_alias(poisoned_tok) is True
        assert poisoned_tok not in sb._actor_aliases_index
        assert sb.resolve_character_record(poisoned_tok) is None
        assert sb.get_character_gender(poisoned_tok, allow_generic_nouns=False) == "UNKNOWN"

    for non_lexical_tok in ("no", "haha", "right", "person", "left"):
        assert sb.get_character_gender(non_lexical_tok) == "UNKNOWN"

    # Zero-Cosmetic invariant: exact 0 B diff on disk
    assert bible_file.read_bytes() == bytes_before


@pytest.mark.unit
def test_5b_scene_discourse_no_longer_matches_no_or_right_as_addressee(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    _disable_network(monkeypatch)
    bible_file = tmp_path / "synthetic_series_b_bible.json"
    raw_data = {
        "anime_title": "Synthetic Series B",
        "characters": {
            "HeroAlpha no Haha": {
                "gender": "FEMALE",
                "grammatical_gender": "FEMININE",
                "priority": "P0",
                "has_verified_gender": True,
                "confidence": 0.95,
                "aliases": ["Haha", "HeroAlpha no Haha", "no"],
                "description": "KOBIETA",
            },
            "DRAGON RIGHT": {
                "gender": "MALE",
                "grammatical_gender": "MASCULINE",
                "priority": "P0",
                "has_verified_gender": True,
                "confidence": 0.95,
                "aliases": ["DRAGON", "DRAGON RIGHT", "RIGHT"],
                "description": "MĘŻCZYZNA",
            },
            "PERSON LEFT": {
                "gender": "UNKNOWN",
                "grammatical_gender": "UNKNOWN",
                "priority": "P1",
                "has_verified_gender": False,
                "confidence": 0.50,
                "aliases": ["PERSON", "LEFT", "PERSON LEFT"],
                "description": "postać",
            },
            "SpeakerOne": {
                "gender": "MALE",
                "grammatical_gender": "MASCULINE",
                "priority": "P0",
                "has_verified_gender": True,
                "confidence": 0.95,
                "aliases": ["SpeakerOne"],
                "description": "MĘŻCZYZNA",
            },
        },
        "declensions": {},
        "glossary": {},
        "relations": {},
        "relationships": {},
    }
    bible_file.write_text(json.dumps(raw_data, ensure_ascii=False, indent=2), encoding="utf-8")
    bytes_before = bible_file.read_bytes()

    sb = SeriesBible(anime_title="Synthetic Series B", storage_dir=tmp_path)

    events = [
        pysubs2.SSAEvent(start=1000, end=3000, style="Default", name="SpeakerOne", text="No, that's not what this is."),
        pysubs2.SSAEvent(start=9000, end=11000, style="Default", name="SpeakerOne", text="What? No way."),
        pysubs2.SSAEvent(start=17000, end=19000, style="Default", name="SpeakerOne", text="Right, let's go."),
    ]
    SceneDiscourseGraph.build_discourse_topology(events, series_bible=sb)

    for ev in events:
        tgt = getattr(ev, "target_speaker", None)
        assert tgt != "HeroAlpha no Haha", f"False addressee hijack on {ev.text!r}: {tgt!r}"
        assert tgt != "DRAGON RIGHT", f"False addressee hijack on {ev.text!r}: {tgt!r}"
        assert tgt != "PERSON LEFT", f"False addressee hijack on {ev.text!r}: {tgt!r}"

    assert bible_file.read_bytes() == bytes_before


@pytest.mark.unit
def test_5c_age_variant_inherits_gender_from_base_first_name_and_never_hijacks_adult(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    _disable_network(monkeypatch)
    bible_file = tmp_path / "synthetic_series_c_bible.json"
    raw_data = {
        "anime_title": "Synthetic Series C",
        "characters": {
            "LITTLE HeroAlpha": {
                "gender": "FEMALE",
                "grammatical_gender": "FEMININE",
                "priority": "P0",
                "has_verified_gender": True,
                "confidence": 0.95,
                "aliases": ["HeroAlpha", "LITTLE HeroAlpha"],
                "description": "KOBIETA",
            },
            "HeroAlpha SurnameBeta": {
                "gender": "MALE",
                "grammatical_gender": "MASCULINE",
                "priority": "P0",
                "has_verified_gender": True,
                "confidence": 0.95,
                "aliases": ["HeroAlpha", "HeroAlpha SurnameBeta", "SurnameBeta"],
                "description": "MĘŻCZYZNA",
            },
            "YOUNG HeroineGamma": {
                "gender": "UNKNOWN",
                "grammatical_gender": "UNKNOWN",
                "priority": "P1",
                "has_verified_gender": False,
                "confidence": 0.50,
                "aliases": ["HeroineGamma", "YOUNG HeroineGamma"],
                "description": "postać",
            },
            "HeroineGamma SurnameDelta": {
                "gender": "FEMALE",
                "grammatical_gender": "FEMININE",
                "priority": "P0",
                "has_verified_gender": True,
                "confidence": 0.95,
                "aliases": ["HeroineGamma", "HeroineGamma SurnameDelta"],
                "description": "KOBIETA",
            },
            "CoachObserver": {
                "gender": "MALE",
                "grammatical_gender": "MASCULINE",
                "priority": "P0",
                "has_verified_gender": True,
                "confidence": 0.95,
                "aliases": ["CoachObserver"],
                "description": "MĘŻCZYZNA",
            },
        },
        "declensions": {},
        "glossary": {},
        "relations": {},
        "relationships": {},
    }
    bible_file.write_text(json.dumps(raw_data, ensure_ascii=False, indent=2), encoding="utf-8")
    bytes_before = bible_file.read_bytes()

    sb = SeriesBible(anime_title="Synthetic Series C", storage_dir=tmp_path)
    chars = sb.data["characters"]

    # 1. LITTLE HeroAlpha inherits MALE/MASCULINE and loses bare "HeroAlpha" alias
    assert chars["LITTLE HeroAlpha"]["gender"] == "MALE"
    assert chars["LITTLE HeroAlpha"]["grammatical_gender"] == "MASCULINE"
    assert "heroalpha" not in [a.lower() for a in chars["LITTLE HeroAlpha"].get("aliases", [])]

    # 2. YOUNG HeroineGamma inherits FEMALE/FEMININE and loses bare "HeroineGamma" alias
    assert chars["YOUNG HeroineGamma"]["gender"] == "FEMALE"
    assert chars["YOUNG HeroineGamma"]["grammatical_gender"] == "FEMININE"
    assert "heroinegamma" not in [a.lower() for a in chars["YOUNG HeroineGamma"].get("aliases", [])]

    # 3. O(1) index and gender lookup map bare first name to adult character, never age variant
    assert sb._actor_aliases_index.get("heroalpha") == "HeroAlpha SurnameBeta"
    assert sb._actor_aliases_index.get("heroinegamma") == "HeroineGamma SurnameDelta"
    assert sb.get_character_gender("HeroAlpha") == "MALE"
    assert sb.get_character_gender("LITTLE HeroAlpha") == "MALE"
    assert sb.get_character_gender("HeroineGamma") == "FEMALE"

    # 4. SceneDiscourseGraph resolves vocative "HeroAlpha." to adult MALE, never LITTLE HeroAlpha
    events = [
        pysubs2.SSAEvent(start=1000, end=3500, style="Default", name="CoachObserver", text="HeroAlpha. You caught it."),
    ]
    SceneDiscourseGraph.build_discourse_topology(events, series_bible=sb)
    assert getattr(events[0], "target_speaker", None) == "HeroAlpha SurnameBeta"
    assert getattr(events[0], "target_gender", None) == "MALE"

    # 5. Zero-Cosmetic invariant: exact 0 B diff on disk
    assert bible_file.read_bytes() == bytes_before


@pytest.mark.unit
def test_5d_real_bible_ram_sanitization_zero_disk_diff(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    _disable_network(monkeypatch)
    bible_dir = Path(__file__).resolve().parent.parent / "series_memory"
    bible_files = sorted(bible_dir.glob("*_bible.json"))
    assert len(bible_files) >= 1

    forbidden_poisoned = {"no", "right", "left", "person", "haha"}

    for bf in bible_files:
        bytes_before = bf.read_bytes()
        slug = bf.stem[:-6] if bf.stem.endswith("_bible") else bf.stem
        sb = SeriesBible(anime_title=slug, storage_dir=tmp_path, bible_path=bf)

        # 1. Exact 0 B diff on disk after load() + RAM sanitization
        assert bf.read_bytes() == bytes_before, f"Disk file mutated by SeriesBible.load(): {bf.name}"

        chars = sb.data.get("characters", {})
        non_variant_tokens = sb._collect_non_variant_base_tokens(chars)

        # 2. No multi-word character retains poisoned single-word aliases in RAM
        for ck, cv in chars.items():
            if "->" in str(ck) or not isinstance(cv, dict):
                continue
            als_lower = [str(a).strip().lower() for a in (cv.get("aliases") or []) if str(a).strip()]
            if len(str(ck).strip().split()) > 1:
                leaked = forbidden_poisoned.intersection(als_lower)
                assert not leaked, f"{bf.name} :: {ck!r} leaked poisoned aliases {leaked}"

            # 3. No age variant keeps bare <X> alias when a non-variant character owns <X>
            age_base = _extract_age_variant_base(str(ck))
            if age_base:
                base_low = age_base.lower()
                if base_low in non_variant_tokens:
                    assert base_low not in als_lower, (
                        f"{bf.name} :: age variant {ck!r} still holds bare base alias {base_low!r}"
                    )

        for bad_tok in forbidden_poisoned:
            assert bad_tok not in sb._actor_aliases_index, (
                f"{bf.name} :: poisoned token {bad_tok!r} present in _actor_aliases_index"
            )


@pytest.mark.unit
def test_5e_token_splitter_does_not_regenerate_poisoned_aliases(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    _disable_network(monkeypatch)
    sb = SeriesBible(anime_title="Synthetic Series E", storage_dir=tmp_path)
    sb.data["characters"] = {
        "RivalOmega SurnameTheta": {
            "gender": "MALE",
            "grammatical_gender": "MASCULINE",
            "priority": "P0",
            "has_verified_gender": True,
            "confidence": 0.95,
            "aliases": [],
            "description": "MĘŻCZYZNA",
        },
        "RivalOmega no Haha": {
            "gender": "FEMALE",
            "grammatical_gender": "FEMININE",
            "priority": "P0",
            "has_verified_gender": True,
            "confidence": 0.95,
            "aliases": [],
            "description": "KOBIETA",
        },
        "ENEMY RIGHT": {
            "gender": "MALE",
            "grammatical_gender": "MASCULINE",
            "priority": "P0",
            "has_verified_gender": True,
            "confidence": 0.95,
            "aliases": [],
            "description": "MĘŻCZYZNA",
        },
        "LITTLE RivalOmega": {
            "gender": "FEMALE",
            "grammatical_gender": "FEMININE",
            "priority": "P1",
            "has_verified_gender": False,
            "confidence": 0.60,
            "aliases": [],
            "description": "KOBIETA",
        },
    }
    sb._sanitize_loaded_bible_in_ram()
    chars = sb.data["characters"]

    # Token splitter must never generate poisoned aliases "no", "Haha", "ENEMY", "RIGHT"
    haha_als = [a.lower() for a in chars["RivalOmega no Haha"].get("aliases", [])]
    assert "no" not in haha_als
    assert "haha" not in haha_als
    assert "rivalomega" not in haha_als

    enemy_als = [a.lower() for a in chars["ENEMY RIGHT"].get("aliases", [])]
    assert "enemy" not in enemy_als
    assert "right" not in enemy_als

    # Age variant inherits MALE from RivalOmega SurnameTheta and never steals "RivalOmega" alias
    little_als = [a.lower() for a in chars["LITTLE RivalOmega"].get("aliases", [])]
    assert chars["LITTLE RivalOmega"]["gender"] == "MALE"
    assert "rivalomega" not in little_als
    assert "little" not in little_als

    # Adult character owns bare "rivalomega" in aliases and in _actor_aliases_index
    adult_als = [a.lower() for a in chars["RivalOmega SurnameTheta"].get("aliases", [])]
    assert "rivalomega" in adult_als
    assert sb._actor_aliases_index.get("rivalomega") == "RivalOmega SurnameTheta"
    for bad in ("no", "haha", "enemy", "right", "little"):
        assert bad not in sb._actor_aliases_index

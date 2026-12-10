# -*- coding: utf-8 -*-
"""
Non-tautological Z1-pure tests for Standard 12.3.2 #2:
ExternalGenderResolver (Page.characters multi-candidate franchise selection,
HTTP 404 outside Circuit Breaker, unnamed/technical role pre-filter,
anilist_meta RAM-only local cast priority, SeriesBible in-memory reconcile).
0.00 PLN, 0 real network calls, 0 anime proper nouns.
"""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Dict, List

import pytest

from metadata import ExternalGenderResolver, is_unresolvable_role
from series_memory import SeriesBible


class _MockHTTPResponse:
    def __init__(self, payload: Dict[str, Any]):
        self._raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")

    def read(self) -> bytes:
        return self._raw

    def __enter__(self) -> "_MockHTTPResponse":
        return self

    def __exit__(self, exc_type, exc_val, exc_tb) -> None:
        return None


def _reset_resolver(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setattr(ExternalGenderResolver, "CACHE_FILE", tmp_path / ".external_character_cache.json")
    monkeypatch.setattr(ExternalGenderResolver, "_resolve_from_local_fansub_lexicons", classmethod(lambda cls, *a, **k: None))
    ExternalGenderResolver.reset_circuit_breaker(clear_local_cast=True)
    ExternalGenderResolver._MEMORY_CACHE = {}


@pytest.mark.unit
def test_2a_page_characters_selects_matching_franchise_among_multiple_candidates(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    _reset_resolver(monkeypatch, tmp_path)
    captured_queries: List[str] = []

    page_payload = {
        "data": {
            "Page": {
                "characters": [
                    {
                        "name": {"full": "HeroAlpha Foreign", "native": "", "alternative": []},
                        "gender": "Female",
                        "media": {"nodes": [{"title": {"romaji": "Other Unrelated Saga", "english": "Other Unrelated Saga"}}]},
                    },
                    {
                        "name": {"full": "HeroAlpha", "native": "", "alternative": ["Alpha"]},
                        "gender": "Male",
                        "media": {"nodes": [{"title": {"romaji": "SyntheticSeries", "english": "Synthetic Series"}}]},
                    },
                    {
                        "name": {"full": "HeroAlpha Third", "native": "", "alternative": []},
                        "gender": "Female",
                        "media": {"nodes": [{"title": {"romaji": "Another Distinct Show", "english": "Another Distinct Show"}}]},
                    },
                ]
            }
        }
    }

    def _mock_urlopen_page(req, timeout=3.0):
        body = json.loads(req.data.decode("utf-8"))
        captured_queries.append(body.get("query", ""))
        return _MockHTTPResponse(page_payload)

    monkeypatch.setattr(urllib.request, "urlopen", _mock_urlopen_page)
    res_male = ExternalGenderResolver.resolve_character_gender("HeroAlpha", series_slug="synthetic_series")
    assert res_male == "MALE"
    assert len(captured_queries) == 1
    assert "Page(" in captured_queries[0]
    assert "characters(search: $search)" in captured_queries[0]

    # Legacy {"data": {"Character": ...}} payload backwards compatibility
    legacy_payload = {
        "data": {
            "Character": {
                "name": {"full": "EntityCompanion", "native": "", "alternative": []},
                "gender": "Female",
                "media": {"nodes": [{"title": {"romaji": "SyntheticSeries", "english": "Synthetic Series"}}]},
            }
        }
    }
    monkeypatch.setattr(urllib.request, "urlopen", lambda req, timeout=3.0: _MockHTTPResponse(legacy_payload))
    res_legacy = ExternalGenderResolver.resolve_character_gender("EntityCompanion", series_slug="synthetic_series")
    assert res_legacy == "FEMALE"


@pytest.mark.unit
def test_2b_http_404_does_not_trip_circuit_breaker(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    _reset_resolver(monkeypatch, tmp_path)
    calls = {"count": 0}

    def _mock_urlopen_404_then_200(req, timeout=3.0):
        calls["count"] += 1
        if calls["count"] <= 5:
            raise urllib.error.HTTPError(
                url="https://graphql.anilist.co",
                code=404,
                msg="Not Found",
                hdrs=None,
                fp=None,
            )
        return _MockHTTPResponse(
            {
                "data": {
                    "Page": {
                        "characters": [
                            {
                                "name": {"full": "HeroineBeta", "native": "", "alternative": []},
                                "gender": "Female",
                                "media": {"nodes": [{"title": {"romaji": "SyntheticSeries", "english": "Synthetic Series"}}]},
                            }
                        ]
                    }
                }
            }
        )

    monkeypatch.setattr(urllib.request, "urlopen", _mock_urlopen_404_then_200)
    for idx in range(5):
        out = ExternalGenderResolver.resolve_character_gender(f"MissingName{idx}", series_slug="synthetic_series")
        assert out is None
        assert ExternalGenderResolver._FAILURES == 0
        assert ExternalGenderResolver._CIRCUIT_OPEN is False

    # 6th call succeeds with HTTP 200 because 404s never opened Circuit Breaker
    res6 = ExternalGenderResolver.resolve_character_gender("HeroineBeta", series_slug="synthetic_series")
    assert res6 == "FEMALE"
    assert calls["count"] == 6
    assert ExternalGenderResolver._FAILURES == 0
    assert ExternalGenderResolver._CIRCUIT_OPEN is False

    # 3 consecutive HTTP 503 errors DO trip Circuit Breaker
    def _mock_urlopen_503(req, timeout=3.0):
        raise urllib.error.HTTPError(
            url="https://graphql.anilist.co",
            code=503,
            msg="Service Unavailable",
            hdrs=None,
            fp=None,
        )

    monkeypatch.setattr(urllib.request, "urlopen", _mock_urlopen_503)
    for idx in range(3):
        out = ExternalGenderResolver.resolve_character_gender(f"TransientErr{idx}", series_slug="synthetic_series")
        assert out is None
    assert ExternalGenderResolver._FAILURES == 3
    assert ExternalGenderResolver._CIRCUIT_OPEN is True


@pytest.mark.unit
def test_2c_prefilter_blocks_anonymous_and_technical_roles_zero_http(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    _reset_resolver(monkeypatch, tmp_path)
    http_calls = {"count": 0}

    def _forbid_http(req, timeout=3.0):
        http_calls["count"] += 1
        raise AssertionError("HTTP must never be called for unresolvable role labels")

    monkeypatch.setattr(urllib.request, "urlopen", _forbid_http)

    blocked_roles = [
        "TEAMMATE A",
        "UMPIRE",
        "GUARD 1",
        "PLAYER 2",
        "SIGN",
        "COACH",
        "TEAMALPHA PLAYERS",
        "ANNOUNCER",
        "SpeakerA/SpeakerB",
        "CROWD",
        "CATCHER/I",
        "OLD MAN",
        "X",
        "123",
    ]
    for role in blocked_roles:
        assert is_unresolvable_role(role) is True, f"Expected pre-filter to block {role!r}"
        assert ExternalGenderResolver.is_unresolvable_role(role) is True
        assert ExternalGenderResolver.resolve_character_gender(role, series_slug="synthetic_series") is None

    assert http_calls["count"] == 0
    assert ExternalGenderResolver._FAILURES == 0
    assert ExternalGenderResolver._MEMORY_CACHE == {}

    # Valid proper names (including synthetic names and single /I monologue suffix) pass pre-filter
    for valid_name in ("HeroAlpha", "syntheticheroinebeta", "EntityCompanion", "HeroAlpha/I", "RivalGamma"):
        assert ExternalGenderResolver.is_unresolvable_role(valid_name) is False, f"False positive block on {valid_name!r}"


@pytest.mark.unit
def test_2d_anilist_meta_local_cast_priority_over_http(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    _reset_resolver(monkeypatch, tmp_path)

    http_calls = {"count": 0}

    def _boom_http(req, timeout=3.0):
        http_calls["count"] += 1
        raise AssertionError("HTTP should never be invoked when anilist_meta local cast resolves gender")

    monkeypatch.setattr(urllib.request, "urlopen", _boom_http)

    sb = SeriesBible("SyntheticSeries", storage_dir=tmp_path)
    sb.register_anilist_meta(
        {
            "characters": [
                {"name": "HeroAlpha SurnameBeta", "gender_raw": "MALE", "aliases": ["AlphaNick"]},
                {"name": "HeroineBeta SurnameGamma", "gender_raw": "FEMALE"},
                {"name": "RivalGamma SharedFamily", "gender_raw": "MALE"},
                {"name": "SisterDelta SharedFamily", "gender_raw": "FEMALE"},
            ]
        }
    )

    # Full name, given name, unique surname, and alias resolve via RAM local cast with 0 HTTP calls
    assert ExternalGenderResolver.resolve_character_gender("HeroAlpha SurnameBeta", series_slug="synthetic_series") == "MALE"
    assert ExternalGenderResolver.resolve_character_gender("HeroAlpha", series_slug="synthetic_series") == "MALE"
    assert ExternalGenderResolver.resolve_character_gender("SurnameBeta", series_slug="synthetic_series") == "MALE"
    assert ExternalGenderResolver.resolve_character_gender("AlphaNick", series_slug="synthetic_series") == "MALE"
    assert ExternalGenderResolver.resolve_character_gender("HeroineBeta", series_slug="synthetic_series") == "FEMALE"
    assert ExternalGenderResolver.resolve_character_gender("SurnameGamma", series_slug="synthetic_series") == "FEMALE"

    # Ambiguous shared family surname (MALE + FEMALE members) must return None from local token match (no guessing)
    assert ExternalGenderResolver._resolve_from_local_cast("SharedFamily", series_slug="synthetic_series") is None
    # Unique given names within that family still resolve unambiguously
    assert ExternalGenderResolver.resolve_character_gender("RivalGamma", series_slug="synthetic_series") == "MALE"
    assert ExternalGenderResolver.resolve_character_gender("SisterDelta", series_slug="synthetic_series") == "FEMALE"
    assert http_calls["count"] == 0


@pytest.mark.unit
def test_2e_series_bible_reconcile_uses_local_cast_and_skips_generic_zero_disk_diff(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    _reset_resolver(monkeypatch, tmp_path)

    http_calls = {"count": 0}

    def _boom_http(req, timeout=3.0):
        http_calls["count"] += 1
        raise AssertionError("HTTP must not be called when local cast handles known char and pre-filter skips generics")

    monkeypatch.setattr(urllib.request, "urlopen", _boom_http)

    sb = SeriesBible("SyntheticSeries", storage_dir=tmp_path)
    bible_file = Path(sb.file_path)
    sb.data["characters"] = {
        "HeroAlpha": {"gender": "UNKNOWN", "confidence": 0.50, "priority": "P1", "has_verified_gender": False},
        "TEAMMATE A": {"gender": "UNKNOWN", "confidence": 0.50, "priority": "P1", "has_verified_gender": False},
        "UMPIRE": {"gender": "UNKNOWN", "confidence": 0.50, "priority": "P1", "has_verified_gender": False},
    }
    sb.save()
    disk_before = bible_file.read_bytes()

    sb.register_anilist_meta(
        {
            "characters": [
                {"name": "HeroAlpha SurnameBeta", "gender_raw": "MALE"},
                {"name": "HeroineBeta SurnameGamma", "gender_raw": "FEMALE"},
            ]
        }
    )
    sb._reconcile_registry_gender_in_memory(episode_profile=None)

    # HeroAlpha resolved in RAM to P0 MALE without HTTP; generic roles untouched without HTTP
    assert sb.data["characters"]["HeroAlpha"]["gender"] == "MALE"
    assert sb.data["characters"]["HeroAlpha"]["has_verified_gender"] is True
    assert sb.data["characters"]["HeroAlpha"]["priority"] == "P0"
    assert sb.data["characters"]["TEAMMATE A"]["gender"] == "UNKNOWN"
    assert sb.data["characters"]["UMPIRE"]["gender"] == "UNKNOWN"
    assert http_calls["count"] == 0

    # Zero-Cosmetic invariant: 0 B diff on disk
    assert bible_file.read_bytes() == disk_before

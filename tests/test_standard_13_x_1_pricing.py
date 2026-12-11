# -*- coding: utf-8 -*-
"""Standard 13.x-1: Date-gated Gemini 4 paid cache writes (1.25x from 2027-01-12) & F2 cache toggle (Z1-pure, 0.00 PLN)."""

from __future__ import annotations

import types as py_types
from datetime import date
from typing import Any, List

import pytest
from google.genai import types

from context_cache import ContextCacheManager
from pricing_guard import (
    GEMINI_4_CACHE_WRITE_MULTIPLIER,
    GEMINI_4_PAID_CACHE_WRITES_EFFECTIVE_DATE,
    PricingGuard,
)
from verifier import DialogueVerifier, LeanRefinedBatchResponse, LeanRefinedLine, RefinedBatchResponse, RefinedLine


def _sample_verifier_batch():
    return [
        {
            "id": 1,
            "orig_idx": 1,
            "start_ms": 1000,
            "end_ms": 2500,
            "speaker": "SpeakerA",
            "en": "Let us inspect the courtyard now.",
            "pl": "Sprawdźmy teraz dziedziniec.",
            "speaker_confidence": 1.0,
            "target_confidence": 1.0,
        }
    ]


def _extract_cache_control_mode(cfg: types.GenerateContentConfig) -> Any:
    native_cc = getattr(cfg, "cache_control", None)
    if native_cc is not None:
        return native_cc.get("mode") if isinstance(native_cc, dict) else getattr(native_cc, "mode", None)
    ho = getattr(cfg, "http_options", None)
    if ho is None:
        return None
    extra_body = ho.get("extra_body") if isinstance(ho, dict) else getattr(ho, "extra_body", None)
    if isinstance(extra_body, dict) and isinstance(extra_body.get("cacheControl"), dict):
        return extra_body["cacheControl"].get("mode")
    return None


@pytest.mark.unit
def test_13x1_date_gated_pricing_before_and_after_2027_01_12(monkeypatch):
    monkeypatch.delenv("GEMINI4_PAID_CACHE_WRITES", raising=False)
    monkeypatch.delenv("RATE_HYDROGEN_CACHE_WRITE", raising=False)

    assert GEMINI_4_PAID_CACHE_WRITES_EFFECTIVE_DATE == date(2027, 1, 12)
    assert GEMINI_4_CACHE_WRITE_MULTIPLIER == 1.25
    assert PricingGuard.is_gemini4_paid_cache_writes_active(date(2027, 1, 11)) is False
    assert PricingGuard.is_gemini4_paid_cache_writes_active(date(2027, 1, 12)) is True

    f1_base = {"prompt": 269_059, "cached": 0, "output": 32_519, "model": "gemini-4-hydrogen"}
    f2_base = {"prompt": 183_171, "cached": 0, "output": 17_281, "model": "gemini-4-hydrogen"}
    f1_mixed = {**f1_base, "flex_prompt": 245_800, "flex_cached": 0, "flex_output": 29_710}
    f2_flex = {**f2_base, "flex_prompt": 183_171, "flex_cached": 0, "flex_output": 17_281}

    # Before effective date (2027-01-11): identical to 12.2.4 baseline (1.0x)
    std_before = PricingGuard.calculate_actual_cost_breakdown(
        f1_base, f2_base, usd_pln=4.0, as_of_date=date(2027, 1, 11)
    )
    assert std_before["paid_cache_writes_active"] is False
    assert std_before["cache_write_multiplier"] == 1.0
    assert std_before["net_pln"] == 4.21
    assert std_before["standard_net_pln"] == 4.21

    mixed_before = PricingGuard.calculate_actual_cost_breakdown(
        f1_mixed, f2_flex, usd_pln=4.0, as_of_date=date(2027, 1, 11)
    )
    assert mixed_before["paid_cache_writes_active"] is False
    assert mixed_before["cache_write_multiplier"] == 1.0
    assert mixed_before["net_pln"] == 2.22

    # On effective date (2027-01-12): uncached input billed at 1.25x (with 0.5x flex discount preserved)
    std_after = PricingGuard.calculate_actual_cost_breakdown(
        f1_base, f2_base, usd_pln=4.0, as_of_date=date(2027, 1, 12)
    )
    assert std_after["paid_cache_writes_active"] is True
    assert std_after["cache_write_multiplier"] == 1.25
    assert std_after["f1_net_pln"] == 2.99
    assert std_after["f2_net_pln"] == 1.89
    assert std_after["net_pln"] == 4.89
    assert std_after["standard_net_pln"] == 4.21

    # Verify cached (0.05x) and output stay unchanged while uncached input rises by +25%
    cached_sample = {"prompt": 200_000, "cached": 100_000, "output": 10_000, "model": "gemini-4-hydrogen"}
    c_before = PricingGuard.calculate_actual_cost_breakdown(
        cached_sample, usd_pln=4.0, as_of_date=date(2027, 1, 11)
    )
    c_after = PricingGuard.calculate_actual_cost_breakdown(
        cached_sample, usd_pln=4.0, as_of_date=date(2027, 1, 12)
    )
    # 100k uncached * ($1.50 * 0.25 / 1M) * 4.0 PLN/USD = +0.15 PLN
    assert round(c_after["net_pln"] - c_before["net_pln"], 2) == 0.15

    # Pure Flex on 2027-01-12 preserves exact 0.5x discount on the 1.25x write rate
    flex_sample = {**cached_sample, "service_tier": "flex"}
    f_after = PricingGuard.calculate_actual_cost_breakdown(
        flex_sample, usd_pln=4.0, as_of_date=date(2027, 1, 12)
    )
    # std after: (100k*0.075 + 100k*1.875 + 10k*7.5)/1e6 * 4 = 0.27 * 4 = 1.08 PLN -> flex = 0.54 PLN
    assert c_after["net_pln"] == 1.08
    assert f_after["net_pln"] == 0.54
    assert PricingGuard.calculate_actual_cost_pln(flex_sample, usd_pln=4.0, as_of_date=date(2027, 1, 12)) == 0.54

    # Mixed Flex F1 + Flex F2 on 2027-01-12
    mixed_after = PricingGuard.calculate_actual_cost_breakdown(
        f1_mixed, f2_flex, usd_pln=4.0, as_of_date=date(2027, 1, 12)
    )
    assert mixed_after["paid_cache_writes_active"] is True
    assert mixed_after["net_pln"] > mixed_before["net_pln"]
    # Expected delta: ((std_unc + 0.5 * flex_unc) * 0.375 / 1e6) * 4.0
    expected_delta_usd = (
        ((269_059 - 245_800) + 0.5 * 245_800 + 0.5 * 183_171) / 1_000_000
    ) * (1.50 * 0.25)
    assert abs(mixed_after["net_pln"] - round(2.2169135 + expected_delta_usd * 4.0, 2)) <= 0.01


@pytest.mark.unit
def test_13x1_explicit_cache_write_tokens_and_optout_off(monkeypatch):
    monkeypatch.delenv("RATE_HYDROGEN_CACHE_WRITE", raising=False)
    eff = date(2027, 1, 12)

    # Explicit cache_write_tokens: 20k @ 0.05x + 30k @ 1.25x + 50k @ 1.0x
    stats_explicit = {
        "model": "gemini-4-hydrogen",
        "prompt": 100_000,
        "cached": 20_000,
        "cache_write_tokens": 30_000,
        "output": 0,
    }
    res_exp = PricingGuard.calculate_actual_cost_breakdown(stats_explicit, usd_pln=4.0, as_of_date=eff)
    # (20k*0.075 + 30k*1.875 + 50k*1.50) / 1e6 * 4.0 = 0.13275 * 4.0 = 0.531 -> 0.53 PLN
    assert res_exp["net_pln"] == 0.53

    # Exact grosz check at 1M scale + mixed flex_cache_write split
    stats_mixed_cw = {
        "model": "gemini-4-hydrogen",
        "prompt": 1_000_000,
        "cached": 200_000,
        "cache_write": 300_000,
        "flex_prompt": 600_000,
        "flex_cached": 0,
        "flex_cache_write": 200_000,
        "flex_output": 0,
        "output": 0,
    }
    res_mixed_cw = PricingGuard.calculate_actual_cost_breakdown(stats_mixed_cw, usd_pln=4.0, as_of_date=eff)
    # std_cached=200k -> 0.015 USD
    # std_cw=100k, flex_cw=200k -> (100k + 100k)/1e6 * 1.875 = 0.375 USD
    # std_plain=100k, flex_plain=400k -> (100k + 200k)/1e6 * 1.50 = 0.450 USD
    # total USD = 0.840 -> * 4.0 = 3.36 PLN exact
    assert res_mixed_cw["net_pln"] == 3.36

    # Opt-out cache_control_mode="OFF" (no cached): full 100k billed at 1.0x (0.60 PLN, NOT 0.75 PLN)
    stats_off = {
        "model": "gemini-4-hydrogen",
        "prompt": 100_000,
        "cached": 0,
        "output": 0,
        "cache_control_mode": "OFF",
    }
    res_off = PricingGuard.calculate_actual_cost_breakdown(stats_off, usd_pln=4.0, as_of_date=eff)
    assert res_off["net_pln"] == 0.60
    assert res_off["standard_net_pln"] == 0.60

    # Compare with default cache enabled (no OFF, no explicit cw) -> 1.25x = 0.75 PLN
    stats_on = {"model": "gemini-4-hydrogen", "prompt": 100_000, "cached": 0, "output": 0}
    res_on = PricingGuard.calculate_actual_cost_breakdown(stats_on, usd_pln=4.0, as_of_date=eff)
    assert res_on["net_pln"] == 0.75


@pytest.mark.unit
def test_13x1_gemini3_models_unaffected_after_2027_01_12():
    for model_name in ("gemini-3.7-flash", "gemini-3.1-pro-preview", "gemini-3.5-flash-lite"):
        stats = {"model": model_name, "prompt": 500_000, "cached": 100_000, "output": 40_000}
        before = PricingGuard.calculate_actual_cost_breakdown(
            stats, usd_pln=4.0, as_of_date=date(2026, 12, 11)
        )
        after = PricingGuard.calculate_actual_cost_breakdown(
            stats, usd_pln=4.0, as_of_date=date(2027, 2, 1)
        )
        assert after["net_pln"] == before["net_pln"], f"Unexpected surcharge for {model_name}"
        assert after["f1_net_pln"] == before["f1_net_pln"]


@pytest.mark.unit
def test_13x1_verifier_f2_env_switch_default_on_and_optout_off(monkeypatch):
    monkeypatch.setenv("AVT_SERVICE_TIER", "flex")
    monkeypatch.delenv("GEMINI_CACHE_CONTROL_MODE", raising=False)
    monkeypatch.setattr(ContextCacheManager, "get_or_create_cache", lambda **kw: "__IMPLICIT_CACHE_95__")

    captured_cfgs: List[types.GenerateContentConfig] = []

    class _MockModels:
        def generate_content(self, *, model: str, contents: Any, config: Any):
            captured_cfgs.append(config)
            return py_types.SimpleNamespace(
                parsed=LeanRefinedBatchResponse(
                    lines=[LeanRefinedLine(id=1, refined_pl="Sprawdźmy dziedziniec.", changes_made="Zwięzłość")]
                ),
                usage_metadata=py_types.SimpleNamespace(
                    prompt_token_count=1000,
                    cached_content_token_count=200,
                    candidates_token_count=60,
                    thoughts_token_count=20,
                ),
                sdk_http_response=py_types.SimpleNamespace(headers={"X-Gemini-Service-Tier": "flex"}),
            )

    mock_client = py_types.SimpleNamespace(models=_MockModels())

    # Case 1: Default (no GEMINI_CACHE_CONTROL_F2) -> flex preserved, NO cacheControl OFF
    monkeypatch.delenv("GEMINI_CACHE_CONTROL_F2", raising=False)
    v_default = DialogueVerifier(client=mock_client, model="gemini-4-hydrogen")
    v_default.client_pool = None
    res_def = v_default.verify_batch(_sample_verifier_batch(), batch_idx=0)
    assert len(res_def) == 1
    assert len(captured_cfgs) == 1
    cfg_def = captured_cfgs[0]
    assert cfg_def.http_options is not None
    assert cfg_def.http_options.headers.get("X-Gemini-Service-Tier") == "flex"
    assert _extract_cache_control_mode(cfg_def) is None
    assert "cache_control_mode" not in v_default.current_episode_tokens
    assert "cache_control_mode" not in v_default._thread_local.last_batch_token_usage

    # Case 2: GEMINI_CACHE_CONTROL_F2=off -> flex preserved AND cacheControl OFF injected + recorded
    monkeypatch.setenv("GEMINI_CACHE_CONTROL_F2", "off")
    v_off = DialogueVerifier(client=mock_client, model="gemini-4-hydrogen")
    v_off.client_pool = None
    res_off = v_off.verify_batch(_sample_verifier_batch(), batch_idx=0)
    assert len(res_off) == 1
    assert len(captured_cfgs) == 2
    cfg_off = captured_cfgs[1]
    assert cfg_off.http_options is not None
    assert cfg_off.http_options.headers.get("X-Gemini-Service-Tier") == "flex"
    assert str(_extract_cache_control_mode(cfg_off)).upper() == "OFF"
    assert v_off.current_episode_tokens.get("cache_control_mode") == "OFF"
    assert v_off._thread_local.last_batch_token_usage.get("cache_control_mode") == "OFF"


@pytest.mark.unit
def test_13x1_verifier_f2_env_switch_noop_on_gemini3_and_captures_cache_write_tokens(monkeypatch):
    monkeypatch.delenv("AVT_SERVICE_TIER", raising=False)
    monkeypatch.delenv("GEMINI_CACHE_CONTROL_MODE", raising=False)
    monkeypatch.setenv("GEMINI_CACHE_CONTROL_F2", "off")

    captured_g3: List[types.GenerateContentConfig] = []

    class _MockG3Models:
        def generate_content(self, *, model: str, contents: Any, config: Any):
            captured_g3.append(config)
            return py_types.SimpleNamespace(
                parsed=RefinedBatchResponse(
                    lines=[RefinedLine(id=1, refined_pl="Sprawdźmy dziedziniec.", changes_made="Zwięzłość")]
                ),
                usage_metadata=py_types.SimpleNamespace(
                    prompt_token_count=800,
                    cached_content_token_count=100,
                    candidates_token_count=40,
                    thoughts_token_count=10,
                ),
            )

    monkeypatch.setattr(ContextCacheManager, "get_or_create_cache", lambda **kw: "cachedContents/mock_g3")
    v_g3 = DialogueVerifier(client=py_types.SimpleNamespace(models=_MockG3Models()), model="gemini-3.7-flash")
    v_g3.client_pool = None
    res_g3 = v_g3.verify_batch(_sample_verifier_batch(), batch_idx=0)
    assert len(res_g3) == 1
    assert len(captured_g3) == 1
    assert _extract_cache_control_mode(captured_g3[0]) is None

    # Capture cache_write_token_count=12345 on gemini-4-hydrogen (with flex tier)
    monkeypatch.setenv("AVT_SERVICE_TIER", "flex")
    monkeypatch.delenv("GEMINI_CACHE_CONTROL_F2", raising=False)
    monkeypatch.setattr(ContextCacheManager, "get_or_create_cache", lambda **kw: "__IMPLICIT_CACHE_95__")

    class _MockH2Models:
        def generate_content(self, *, model: str, contents: Any, config: Any):
            return py_types.SimpleNamespace(
                parsed=LeanRefinedBatchResponse(
                    lines=[LeanRefinedLine(id=1, refined_pl="Sprawdźmy dziedziniec.", changes_made=None)]
                ),
                usage_metadata=py_types.SimpleNamespace(
                    prompt_token_count=15000,
                    cached_content_token_count=2000,
                    cache_write_token_count=12345,
                    candidates_token_count=80,
                    thoughts_token_count=20,
                ),
                sdk_http_response=py_types.SimpleNamespace(headers={"X-Gemini-Service-Tier": "flex"}),
            )

    v_h2 = DialogueVerifier(client=py_types.SimpleNamespace(models=_MockH2Models()), model="gemini-4-hydrogen")
    v_h2.client_pool = None
    res_h2 = v_h2.verify_batch(_sample_verifier_batch(), batch_idx=0)
    assert len(res_h2) == 1
    assert v_h2.current_episode_tokens["cache_write"] == 12345
    assert v_h2.current_episode_tokens["flex_cache_write"] == 12345
    assert v_h2._thread_local.last_batch_token_usage["cache_write"] == 12345

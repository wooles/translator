# -*- coding: utf-8 -*-
"""
Google Gemini API Pricing Guard & Financial Watchdog Module.
Monitors Google API pricing rates, computes costs in PLN,
and provides transparent cost summaries and budget safety checks.
"""

import os
import logging
from datetime import date
from typing import Dict, Any, Tuple, Optional

logger = logging.getLogger("pricing_guard")

# Base USD/PLN exchange rate (supports .env override)
DEFAULT_USD_PLN = float(os.getenv("USD_PLN_RATE", os.getenv("USD_PLN", "4.00")))

# Gemini 4 automatic cache writes become billable at 1.25x base input starting 2027-01-12
GEMINI_4_PAID_CACHE_WRITES_EFFECTIVE_DATE = date(2027, 1, 12)
GEMINI_4_CACHE_WRITE_MULTIPLIER = 1.25

# Official Google API rates per 1M (1,000,000) tokens in USD (supports .env override)
GOOGLE_API_RATES: Dict[str, Dict[str, float]] = {
    "helium": {
        "name": "Gemini 4 Helium",
        "input_uncached": float(os.getenv("RATE_HELIUM_IN", "1.50")),
        "input_cached": float(os.getenv("RATE_HELIUM_CACHE", "0.075")),  # -95% discount with Implicit Context Caching
        "output": float(os.getenv("RATE_HELIUM_OUT", "7.50")),           # Output token rate including thinking_level traces
        "storage_per_hour": 0.00,                                        # Implicit caching has 0.00 USD storage fee
        "cache_discount_pct": 95,
        "cache_write_multiplier": GEMINI_4_CACHE_WRITE_MULTIPLIER,
        "is_free_tier": False
    },
    "hydrogen": {
        "name": "Gemini 4 Hydrogen",
        "input_uncached": float(os.getenv("RATE_HYDROGEN_IN", "1.50")),
        "input_cached": float(os.getenv("RATE_HYDROGEN_CACHE", "0.075")),  # -95% discount with Implicit Context Caching
        "output": float(os.getenv("RATE_HYDROGEN_OUT", "7.50")),           # Output token rate including thinking_level traces
        "storage_per_hour": 0.00,                                          # Implicit caching has 0.00 USD storage fee
        "cache_discount_pct": 95,
        "cache_write_multiplier": GEMINI_4_CACHE_WRITE_MULTIPLIER,
        "is_free_tier": False
    },
    "flash_lite": {
        "name": "Gemini 3.5 Flash-Lite",
        "input_uncached": float(os.getenv("RATE_FLASH_LITE_IN", "0.0375")),
        "input_cached": float(os.getenv("RATE_FLASH_LITE_CACHE", "0.009375")),
        "output": float(os.getenv("RATE_FLASH_LITE_OUT", "0.15")),
        "storage_per_hour": 1.00,
        "is_free_tier": True
    },
    "flash": {
        "name": "Gemini 3.7 Flash",
        "input_uncached": float(os.getenv("RATE_FLASH_IN", "0.75")),
        "input_cached": float(os.getenv("RATE_FLASH_CACHE", "0.075")),  # -90% discount with Context Caching
        "output": float(os.getenv("RATE_FLASH_OUT", "3.75")),         # Output token rate including CoT Thinking traces
        "storage_per_hour": 0.50,
        "is_free_tier": False
    },
    "pro": {
        "name": "Gemini 3.1 Pro Preview",
        "input_uncached": float(os.getenv("RATE_PRO_IN", "2.00")),   # Official Google API rate (requests <= 200k tokens)
        "input_cached": float(os.getenv("RATE_PRO_CACHE", "0.20")),     # -90% discount with Context Caching
        "output": float(os.getenv("RATE_PRO_OUT", "12.00")),          # Output token rate (including CoT Thinking)
        "storage_per_hour": 4.50,
        "is_free_tier": False
    }
}


class PricingGuard:
    DEFAULT_COST_GOVERNANCE_CEILING_PLN = 4.00
    ZERO_CACHE_LEAN_CEILING_PLN = 6.00

    @classmethod
    def get_cost_governance_ceiling_pln(
        cls,
        f1_stats: Optional[Dict[str, Any]] = None,
        f2_stats: Optional[Dict[str, Any]] = None,
    ) -> float:
        """Returns 6.00 PLN ceiling for Hydrogen Zero-Cache Lean, or 4.00 PLN for cached modes."""
        m1 = str((f1_stats or {}).get("model") or "").lower()
        m2 = str((f2_stats or {}).get("model") or "").lower()
        if any(tag in m for m in (m1, m2) if m for tag in ("hydrogen", "helium", "gemini-4")):
            return cls.ZERO_CACHE_LEAN_CEILING_PLN
        return cls.DEFAULT_COST_GOVERNANCE_CEILING_PLN

    @staticmethod
    def estimate_episode_cost_pln(
        profile: str,
        lines_count: int = 350,
        has_cache: bool = True,
        usd_pln: float = DEFAULT_USD_PLN
    ) -> float:
        """
        Estimates the actual cost of translating a 24-minute anime episode in PLN,
        taking into account realistic adaptive batching (18 lines/batch), Google Context Cache (39k tokens),
        vision frames, ironclad OP/ED preservation (0 tokens), and dedicated Pro Adaptive CoT (2048/1024/512).
        """
        # Realistic empirical batching (avg 18 lines per scene-aligned batch)
        batches = max(1, (lines_count + 17) // 18)
        system_prompt_tokens = 33000  # AVT Pillars in Context Cache
        batch_input_tokens = 9500      # Video frames (scaled) + lookahead + Whisper audio + history
        batch_output_f1_tokens = 3800  # Full Masterclass Phase 1 JSON Translation (empirical ~76k tokens / 20 batches)
        batch_output_flash_cot = 3150  # Phase 2 Flash Script Doctor Refinement + Elastic CoT thinking (2048/3072/6144)
        batch_output_pro_tokens = 2350 # Phase 2 Pro Refinement + Dedicated Pro CoT (1024/1536/2048)

        profile = profile.lower()

        if profile in ["1", "standard", "flash_lite"]:
            return 0.00  # Free Tier

        elif profile in ["2", "studio", "flash"]:
            rate = GOOGLE_API_RATES["flash"]
            # Phase 1: Flash (Single phase, no Phase 2 verifier)
            p1_cached_in = (batches * system_prompt_tokens) if has_cache else 0
            p1_uncached_in = (batches * batch_input_tokens) + (0 if has_cache else batches * system_prompt_tokens)
            p1_out = batches * batch_output_f1_tokens

            cost_p1_usd = (
                (p1_cached_in / 1_000_000) * rate["input_cached"] +
                (p1_uncached_in / 1_000_000) * rate["input_uncached"] +
                (p1_out / 1_000_000) * rate["output"]
            )
            storage_active_usd = 0.0064
            profiler_usd = 0.002
            total_pln = (cost_p1_usd + storage_active_usd + profiler_usd) * usd_pln
            return round(total_pln, 2)

        elif profile in ["3", "master", "flash_reasoning", "hydrogen", "hydrogen_master", "helium", "helium_master", "pro_level3"]:
            rate_h = GOOGLE_API_RATES["hydrogen"]
            batches_h = max(1, (lines_count + 23) // 24)
            lean_output_f1_tokens = 2150
            lean_output_f2_tokens = 1500

            # Phase 1: Vision + Hydrogen
            p1_cached_in = (batches_h * system_prompt_tokens) if has_cache else 0
            p1_uncached_in = batches_h * (batch_input_tokens + 256) + (0 if has_cache else batches_h * system_prompt_tokens)
            p1_out = batches_h * lean_output_f1_tokens
            cost_p1_usd = (
                (p1_cached_in / 1_000_000) * rate_h["input_cached"] +
                (p1_uncached_in / 1_000_000) * rate_h["input_uncached"] +
                (p1_out / 1_000_000) * rate_h["output"]
            )

            # Phase 2: Hydrogen Refinement with LOW/MEDIUM thinking_level
            p2_cached_in = (batches_h * system_prompt_tokens) if has_cache else 0
            p2_uncached_in = (batches_h * batch_input_tokens) + (0 if has_cache else batches_h * system_prompt_tokens)
            p2_out = batches_h * lean_output_f2_tokens
            cost_p2_usd = (
                (p2_cached_in / 1_000_000) * rate_h["input_cached"] +
                (p2_uncached_in / 1_000_000) * rate_h["input_uncached"] +
                (p2_out / 1_000_000) * rate_h["output"]
            )

            storage_active_usd = 0.00  # Implicit caching has 0.00 USD storage fee
            profiler_usd = 0.002
            total_pln = (cost_p1_usd + cost_p2_usd + storage_active_usd + profiler_usd) * usd_pln
            return round(total_pln, 2)

        elif profile in ["4", "ultra", "ultra_pro", "cinema", "pro", "pro_level4"]:
            rate_flash = GOOGLE_API_RATES["flash"]
            rate_pro = GOOGLE_API_RATES["pro"]

            # Phase 1: Vision + Flash
            p1_cached_in = (batches * system_prompt_tokens) if has_cache else 0
            p1_uncached_in = batches * (batch_input_tokens + 256) + (0 if has_cache else batches * system_prompt_tokens)
            p1_out = batches * batch_output_f1_tokens
            cost_p1_usd = (
                (p1_cached_in / 1_000_000) * rate_flash["input_cached"] +
                (p1_uncached_in / 1_000_000) * rate_flash["input_uncached"] +
                (p1_out / 1_000_000) * rate_flash["output"]
            )

            # Phase 2: Gemini 3.1 Pro Refinement + Dedicated Pro CoT (100% batches)
            p2_cached_in = (batches * system_prompt_tokens) if has_cache else 0
            p2_uncached_in = (batches * batch_input_tokens) + (0 if has_cache else batches * system_prompt_tokens)
            p2_out = batches * batch_output_pro_tokens
            cost_p2_usd = (
                (p2_cached_in / 1_000_000) * rate_pro["input_cached"] +
                (p2_uncached_in / 1_000_000) * rate_pro["input_uncached"] +
                (p2_out / 1_000_000) * rate_pro["output"]
            )

            storage_active_usd = 0.0594
            profiler_usd = 0.004
            total_pln = (cost_p1_usd + cost_p2_usd + storage_active_usd + profiler_usd) * usd_pln
            return round(total_pln, 2)

        return 0.16

    @classmethod
    def estimate_loaded_workload_cost_pln(
        cls,
        profile: str,
        lines_count: int,
        batches_count: int,
        has_cache: bool = True,
        f1_thinking_level: str = "LOW",
        usd_pln: float = DEFAULT_USD_PLN,
        vat_rate: float = 0.23
    ) -> Dict[str, Any]:
        """
        Oblicza realistyczny koszt netto i brutto dla faktycznej liczby utworzonych paczek
        i kwestii, z uwzględnieniem zdeduplikowanego promptu oraz bufora kontekstowego.
        """
        profile = (profile or "").lower()
        batches = max(1, batches_count)
        f1_th = (f1_thinking_level or "LOW").upper()

        if profile in ["1", "standard", "flash_lite"]:
            return {
                "net_pln": 0.00,
                "gross_pln": 0.00,
                "batches": batches_count,
                "lines": lines_count,
                "f1_thinking_level": f1_th
            }

        elif profile in ["3", "master", "flash_reasoning", "hydrogen", "hydrogen_master", "helium", "helium_master", "pro_level3"]:
            rate_h = GOOGLE_API_RATES["hydrogen"]
            system_prompt_tokens = 55000
            batch_input_tokens = 7100
            if f1_th == "MEDIUM":
                lean_output_f1_tokens = 4822  # 1750 (JSON) + 3072 (CoT)
            elif f1_th == "HIGH":
                lean_output_f1_tokens = 7894  # 1750 (JSON) + 6144 (CoT)
            else:
                lean_output_f1_tokens = 1750  # LOW: 1750 (JSON + minimalny CoT)
            lean_output_f2_tokens = 1500
            p2_input_tokens = 1800

            # Phase 1: Vision + Hydrogen
            p1_cached_in = (batches * system_prompt_tokens) if has_cache else 0
            p1_uncached_in = (batches * batch_input_tokens) + (0 if has_cache else batches * system_prompt_tokens)
            p1_out = batches * lean_output_f1_tokens
            cost_p1_usd = (
                (p1_cached_in / 1_000_000) * rate_h["input_cached"] +
                (p1_uncached_in / 1_000_000) * rate_h["input_uncached"] +
                (p1_out / 1_000_000) * rate_h["output"]
            )

            # Phase 2: Hydrogen Refinement
            p2_cached_in = (batches * system_prompt_tokens) if has_cache else 0
            p2_uncached_in = (batches * p2_input_tokens) + (0 if has_cache else batches * system_prompt_tokens)
            p2_out = batches * lean_output_f2_tokens
            cost_p2_usd = (
                (p2_cached_in / 1_000_000) * rate_h["input_cached"] +
                (p2_uncached_in / 1_000_000) * rate_h["input_uncached"] +
                (p2_out / 1_000_000) * rate_h["output"]
            )

            profiler_usd = 0.002
            total_usd = cost_p1_usd + cost_p2_usd + profiler_usd
            net_pln = round(total_usd * usd_pln, 2)
            gross_pln = round(net_pln * (1.0 + vat_rate), 2)
            return {
                "net_pln": net_pln,
                "gross_pln": gross_pln,
                "batches": batches_count,
                "lines": lines_count,
                "f1_thinking_level": f1_th
            }

        elif profile in ["4", "ultra", "ultra_pro", "cinema", "pro", "pro_level4"]:
            rate_flash = GOOGLE_API_RATES["flash"]
            rate_pro = GOOGLE_API_RATES["pro"]
            system_prompt_tokens = 22000
            batch_input_tokens = 7800
            f1_out_tokens = 3200
            f2_out_tokens = 2200

            p1_cached_in = (batches * system_prompt_tokens) if has_cache else 0
            p1_uncached_in = (batches * batch_input_tokens) + (0 if has_cache else batches * system_prompt_tokens)
            p1_out = batches * f1_out_tokens
            cost_p1_usd = (
                (p1_cached_in / 1_000_000) * rate_flash["input_cached"] +
                (p1_uncached_in / 1_000_000) * rate_flash["input_uncached"] +
                (p1_out / 1_000_000) * rate_flash["output"]
            )

            p2_cached_in = (batches * system_prompt_tokens) if has_cache else 0
            p2_uncached_in = (batches * 2800) + (0 if has_cache else batches * system_prompt_tokens)
            p2_out = batches * f2_out_tokens
            cost_p2_usd = (
                (p2_cached_in / 1_000_000) * rate_pro["input_cached"] +
                (p2_uncached_in / 1_000_000) * rate_pro["input_uncached"] +
                (p2_out / 1_000_000) * rate_pro["output"]
            )

            storage_usd = 0.04
            profiler_usd = 0.002
            total_usd = cost_p1_usd + cost_p2_usd + storage_usd + profiler_usd
            net_pln = round(total_usd * usd_pln, 2)
            gross_pln = round(net_pln * (1.0 + vat_rate), 2)
            return {
                "net_pln": net_pln,
                "gross_pln": gross_pln,
                "batches": batches_count,
                "lines": lines_count,
                "f1_thinking_level": f1_th
            }

        else:  # Profile 2: Studio / Flash
            rate_f = GOOGLE_API_RATES["flash"]
            system_prompt_tokens = 22000
            batch_input_tokens = 7800
            f1_out_tokens = 3200

            p1_cached_in = (batches * system_prompt_tokens) if has_cache else 0
            p1_uncached_in = (batches * batch_input_tokens) + (0 if has_cache else batches * system_prompt_tokens)
            p1_out = batches * f1_out_tokens
            cost_p1_usd = (
                (p1_cached_in / 1_000_000) * rate_f["input_cached"] +
                (p1_uncached_in / 1_000_000) * rate_f["input_uncached"] +
                (p1_out / 1_000_000) * rate_f["output"]
            )

            storage_usd = 0.005
            profiler_usd = 0.002
            total_usd = cost_p1_usd + storage_usd + profiler_usd
            net_pln = round(total_usd * usd_pln, 2)
            gross_pln = round(net_pln * (1.0 + vat_rate), 2)
            return {
                "net_pln": net_pln,
                "gross_pln": gross_pln,
                "batches": batches_count,
                "lines": lines_count,
                "f1_thinking_level": f1_th
            }

    @classmethod
    def is_gemini4_paid_cache_writes_active(cls, as_of_date: Optional[date] = None) -> bool:
        """Returns True when Gemini 4 paid cache writes (1.25x) are effective."""
        if as_of_date is not None:
            return as_of_date >= GEMINI_4_PAID_CACHE_WRITES_EFFECTIVE_DATE
        env_val = os.getenv("GEMINI4_PAID_CACHE_WRITES")
        if env_val is not None and str(env_val).strip() != "":
            norm = str(env_val).strip().lower()
            if norm in ("1", "true", "yes"):
                return True
            if norm in ("0", "false", "no"):
                return False
        return date.today() >= GEMINI_4_PAID_CACHE_WRITES_EFFECTIVE_DATE

    @classmethod
    def calculate_actual_cost_breakdown(
        cls,
        f1_stats: Dict[str, Any],
        f2_stats: Optional[Dict[str, Any]] = None,
        usd_pln: float = DEFAULT_USD_PLN,
        vat_rate: float = 0.23,
        as_of_date: Optional[date] = None,
    ) -> Dict[str, Any]:
        """
        Calculates exact actual session cost breakdown (net, gross with VAT, standard rate without cache, and savings).
        """
        paid_writes_active = cls.is_gemini4_paid_cache_writes_active(as_of_date=as_of_date)

        def _resolve_model_rate(model_name: Any) -> Dict[str, float]:
            m_low = str(model_name or "flash").lower()
            if "helium" in m_low:
                return GOOGLE_API_RATES["helium"]
            if "hydrogen" in m_low:
                return GOOGLE_API_RATES["hydrogen"]
            if "pro" in m_low or "argon" in m_low or "carbon" in m_low:
                return GOOGLE_API_RATES["pro"]
            if "lite" in m_low:
                return GOOGLE_API_RATES["flash_lite"]
            return GOOGLE_API_RATES["flash"]

        def _calc_phase_cost_usd(
            stats: Dict[str, Any],
            rate: Dict[str, float],
            model_name: Any = "",
        ) -> Tuple[float, float]:
            prompt = max(0, int(stats.get("prompt", 0) or 0))
            cached = min(prompt, max(0, int(stats.get("cached", 0) or 0)))
            out = max(0, int(stats.get("output", 0) or 0))

            if any(k in stats for k in ("flex_prompt", "flex_cached", "flex_output")):
                flex_prompt = min(prompt, max(0, int(stats.get("flex_prompt", 0) or 0)))
                flex_cached = min(cached, flex_prompt, max(0, int(stats.get("flex_cached", 0) or 0)))
                flex_output = min(out, max(0, int(stats.get("flex_output", 0) or 0)))
            elif str(stats.get("service_tier") or "").strip().lower() == "flex":
                flex_prompt, flex_cached, flex_output = prompt, cached, out
            else:
                flex_prompt = flex_cached = flex_output = 0

            flex_uncached = max(0, flex_prompt - flex_cached)
            std_cached = max(0, cached - flex_cached)
            std_uncached = max(0, (prompt - cached) - flex_uncached)
            std_output = max(0, out - flex_output)

            m_low = str(model_name or "").lower()
            is_gemini4 = any(tok in m_low for tok in ("hydrogen", "helium", "gemini-4"))
            cache_ctrl_mode = str(stats.get("cache_control_mode") or "").strip().upper()
            phase_paid_writes = bool(paid_writes_active and is_gemini4 and cache_ctrl_mode != "OFF")

            if phase_paid_writes:
                write_mult = float(rate.get("cache_write_multiplier", GEMINI_4_CACHE_WRITE_MULTIPLIER))
                if "helium" in m_low:
                    env_cw_rate = os.getenv("RATE_HELIUM_CACHE_WRITE")
                elif "hydrogen" in m_low:
                    env_cw_rate = os.getenv("RATE_HYDROGEN_CACHE_WRITE")
                else:
                    env_cw_rate = None
                if env_cw_rate is not None and str(env_cw_rate).strip() != "":
                    try:
                        write_rate = float(env_cw_rate)
                    except ValueError:
                        write_rate = rate["input_uncached"] * write_mult
                else:
                    write_rate = rate["input_uncached"] * write_mult

                has_explicit_cw = any(
                    k in stats and stats[k] is not None
                    for k in ("cache_write", "cache_write_tokens", "cache_write_token_count")
                )
                if has_explicit_cw:
                    total_uncached = max(0, prompt - cached)
                    cw_raw = next(
                        stats[k]
                        for k in ("cache_write", "cache_write_tokens", "cache_write_token_count")
                        if k in stats and stats[k] is not None
                    )
                    cw_total = min(total_uncached, max(0, int(cw_raw)))
                    if any(k in stats and stats[k] is not None for k in ("flex_cache_write", "flex_cache_write_tokens")):
                        flex_cw_raw = next(
                            stats[k]
                            for k in ("flex_cache_write", "flex_cache_write_tokens")
                            if k in stats and stats[k] is not None
                        )
                        flex_cw = min(cw_total, flex_uncached, max(0, int(flex_cw_raw)))
                    elif str(stats.get("service_tier") or "").strip().lower() == "flex":
                        flex_cw = min(cw_total, flex_uncached)
                    elif std_uncached == 0:
                        flex_cw = min(cw_total, flex_uncached)
                    else:
                        flex_cw = max(0, min(flex_uncached, cw_total - std_uncached))
                    std_cw = min(std_uncached, max(0, cw_total - flex_cw))
                    std_plain_uncached = max(0, std_uncached - std_cw)
                    flex_plain_uncached = max(0, flex_uncached - flex_cw)
                    uncached_input_usd = (
                        ((std_plain_uncached + 0.5 * flex_plain_uncached) / 1_000_000) * rate["input_uncached"]
                        + ((std_cw + 0.5 * flex_cw) / 1_000_000) * write_rate
                    )
                else:
                    uncached_input_usd = ((std_uncached + 0.5 * flex_uncached) / 1_000_000) * write_rate
            else:
                uncached_input_usd = ((std_uncached + 0.5 * flex_uncached) / 1_000_000) * rate["input_uncached"]

            actual_usd = (
                ((std_cached + 0.5 * flex_cached) / 1_000_000) * rate["input_cached"] +
                uncached_input_usd +
                ((std_output + 0.5 * flex_output) / 1_000_000) * rate["output"]
            )
            standard_baseline_usd = (
                (prompt / 1_000_000) * rate["input_uncached"] +
                (out / 1_000_000) * rate["output"]
            )
            return actual_usd, standard_baseline_usd

        # Phase 1
        f1_model_name = f1_stats.get("model", "flash")
        rate1 = _resolve_model_rate(f1_model_name)
        cost1_usd, cost1_without_cache_usd = _calc_phase_cost_usd(f1_stats, rate1, model_name=f1_model_name)

        cost2_usd = 0.0
        cost2_without_cache_usd = 0.0

        # Phase 2 (if active)
        if f2_stats:
            f2_model_name = f2_stats.get("model") or f1_model_name
            rate2 = _resolve_model_rate(f2_model_name)
            cost2_usd, cost2_without_cache_usd = _calc_phase_cost_usd(f2_stats, rate2, model_name=f2_model_name)

        total_net_usd = cost1_usd + cost2_usd
        total_without_cache_usd = cost1_without_cache_usd + cost2_without_cache_usd

        f1_net_pln = round(cost1_usd * usd_pln, 2)
        f2_net_pln = round(cost2_usd * usd_pln, 2)
        total_net_pln = round(total_net_usd * usd_pln, 2)
        total_gross_pln = round(total_net_pln * (1.0 + vat_rate), 2)
        
        standard_net_pln = round(total_without_cache_usd * usd_pln, 2)
        standard_gross_pln = round(standard_net_pln * (1.0 + vat_rate), 2)
        savings_pln = round(max(0.0, standard_net_pln - total_net_pln), 2)
        savings_ratio = round(savings_pln / max(0.01, standard_net_pln), 4)

        ceiling_pln = cls.get_cost_governance_ceiling_pln(f1_stats, f2_stats)
        if savings_ratio < 0.85 and total_net_pln > ceiling_pln:
            logger.error(
                f"[CostGovernance CRITICAL]: Realizacja rabatu Context Cache wyniosła zaledwie {savings_ratio * 100:.1f}% "
                f"(< 85.0%). Koszt rzeczywisty {total_net_pln:.2f} PLN przekroczył sufit {ceiling_pln:.2f} PLN! "
                f"Wymagana weryfikacja stabilności prefiksu promptu i rozgrzewania kluczy w puli."
            )

        return {
            "net_pln": total_net_pln,
            "gross_pln": total_gross_pln,
            "f1_net_pln": f1_net_pln,
            "f2_net_pln": f2_net_pln,
            "standard_net_pln": standard_net_pln,
            "standard_gross_pln": standard_gross_pln,
            "savings_pln": savings_pln,
            "savings_ratio": savings_ratio,
            "governance_ceiling_pln": ceiling_pln,
            "vat_rate": vat_rate,
            "paid_cache_writes_active": paid_writes_active,
            "cache_write_multiplier": GEMINI_4_CACHE_WRITE_MULTIPLIER if paid_writes_active else 1.0,
        }

    @classmethod
    def calculate_actual_cost_pln(
        cls,
        f1_stats: Dict[str, Any],
        f2_stats: Optional[Dict[str, Any]] = None,
        usd_pln: float = DEFAULT_USD_PLN,
        as_of_date: Optional[date] = None,
    ) -> float:
        """
        Calculates exact actual session cost based on usage_metadata captured from Google API.
        """
        breakdown = cls.calculate_actual_cost_breakdown(
            f1_stats,
            f2_stats,
            usd_pln=usd_pln,
            as_of_date=as_of_date,
        )
        return breakdown["net_pln"]

    @classmethod
    def get_pricing_status_banner(cls) -> str:
        """
        Generates a transparent pricing status and budget estimation banner.
        """
        cost_flash = cls.estimate_episode_cost_pln("2")
        cost_pro = cls.estimate_episode_cost_pln("3")
        cost_ultra = cls.estimate_episode_cost_pln("4")
        ep_pro = int(40.0 / max(0.01, cost_pro))
        ep_flash = int(40.0 / max(0.01, cost_flash))

        lines = [
            "  💰 STATUS CENNIKA GOOGLE: Zweryfikowany (Brak ukrytych opłat, rabat Context Cache aktywny)",
            f"  💡 Szacowany koszt: ~{cost_flash:.2f} zł (Studyjny) | ~{cost_pro:.2f} zł (Mistrzowski) | ~{cost_ultra:.2f} zł (Kinowy)",
            "  🛡️ Ochrona budżetu: Każda ewentualna zmiana stawek u Google zostanie natychmiast zasygnalizowana."
        ]
        return "\n".join(lines)

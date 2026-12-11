# -*- coding: utf-8 -*-
"""Pre-patch Gemini 4 Paid Cache Writes tests: cacheControl opt-out & F1 env switch (Z1-pure, 0.00 PLN)."""

from __future__ import annotations

import json
import types as py_types
from pathlib import Path
from typing import Any, List

import pytest
from google.genai import types
from PIL import Image

import sign_detector
from model_resolver import (
    apply_cache_control_to_config,
    apply_service_tier_to_config,
    resolve_cache_control_mode,
)
from profiler import EpisodeProfiler
from sign_detector import VisualSignDetector


def _assert_has_cache_control_off(cfg: types.GenerateContentConfig) -> None:
    native_cc = getattr(cfg, "cache_control", None)
    if native_cc is not None:
        mode_val = native_cc.get("mode") if isinstance(native_cc, dict) else getattr(native_cc, "mode", None)
        assert str(mode_val).upper() == "OFF"
        return
    ho = getattr(cfg, "http_options", None)
    assert ho is not None, "Expected http_options with extra_body.cacheControl when native cache_control is absent"
    extra_body = ho.get("extra_body") if isinstance(ho, dict) else getattr(ho, "extra_body", None)
    assert isinstance(extra_body, dict)
    assert extra_body.get("cacheControl") == {"mode": "OFF"}


@pytest.mark.unit
def test_apply_cache_control_off_on_gemini4_preserves_flex_headers():
    base_cfg = {
        "response_mime_type": "application/json",
        "http_options": {"headers": {"X-Custom-Trace": "1"}, "extra_body": {"customFlag": True}},
    }

    # Order 1: flex -> cacheControl OFF
    cfg_1 = apply_service_tier_to_config(base_cfg, "flex", "gemini-4-hydrogen")
    cfg_1 = apply_cache_control_to_config(cfg_1, "OFF", "gemini-4-hydrogen")
    parsed_1 = types.GenerateContentConfig(**cfg_1)
    _assert_has_cache_control_off(parsed_1)
    assert parsed_1.http_options is not None
    assert parsed_1.http_options.headers.get("X-Gemini-Service-Tier") == "flex"
    assert parsed_1.http_options.headers.get("X-Custom-Trace") == "1"
    assert parsed_1.http_options.extra_body.get("customFlag") is True

    # Order 2: cacheControl OFF -> flex (commutativity)
    cfg_2 = apply_cache_control_to_config(base_cfg, "OFF", "gemini-4-hydrogen")
    cfg_2 = apply_service_tier_to_config(cfg_2, "flex", "gemini-4-hydrogen")
    parsed_2 = types.GenerateContentConfig(**cfg_2)
    _assert_has_cache_control_off(parsed_2)
    assert parsed_2.http_options is not None
    assert parsed_2.http_options.headers.get("X-Gemini-Service-Tier") == "flex"
    assert parsed_2.http_options.headers.get("X-Custom-Trace") == "1"
    assert parsed_2.http_options.extra_body.get("customFlag") is True

    # Fallback path for object without model_copy
    bare_ho = py_types.SimpleNamespace(headers={"X-Origin": "test"}, extra_body={"keep": 1})
    cfg_3 = apply_cache_control_to_config({"http_options": bare_ho}, "OFF", "gemini-4-hydrogen")
    cfg_3 = apply_service_tier_to_config(cfg_3, "flex", "gemini-4-hydrogen")
    parsed_3 = types.GenerateContentConfig(**cfg_3)
    _assert_has_cache_control_off(parsed_3)
    assert parsed_3.http_options.headers.get("X-Gemini-Service-Tier") == "flex"
    assert parsed_3.http_options.headers.get("X-Origin") == "test"
    assert parsed_3.http_options.extra_body.get("keep") == 1


@pytest.mark.unit
def test_apply_cache_control_noop_on_gemini3_and_auto_mode():
    orig = {"response_mime_type": "application/json", "temperature": 0.2}

    # Gemini 3 / Flash model with mode="OFF" -> untouched
    res_g3 = apply_cache_control_to_config(orig, "OFF", "gemini-3.8-flash")
    assert res_g3 == orig
    assert "http_options" not in res_g3
    assert "cache_control" not in res_g3

    # Gemini 4 Hydrogen with mode="auto" -> untouched
    res_auto = apply_cache_control_to_config(orig, "auto", "gemini-4-hydrogen")
    assert res_auto == orig
    assert "http_options" not in res_auto
    assert "cache_control" not in res_auto


@pytest.mark.unit
def test_profiler_and_sign_detector_pass_cache_control_off_for_hydrogen(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("AVT_SERVICE_TIER", "flex")

    captured_profiler_configs: List[Any] = []

    class _MockProfilerModels:
        def generate_content(self, *, model: str, contents: Any, config: Any):
            captured_profiler_configs.append((model, config))
            return py_types.SimpleNamespace(
                text=json.dumps(
                    {
                        "setting_and_era": "Synthetic academy",
                        "tone_and_genre": "Drama",
                        "dialogue_stylization": "Natural spoken Polish",
                        "relationship_notes": "SpeakerA and SpeakerB are allies.",
                    }
                )
            )

    mock_profiler_client = py_types.SimpleNamespace(models=_MockProfilerModels())
    mock_profiler_client.clients = [mock_profiler_client]
    mock_profiler_client.get_client = lambda *a, **k: mock_profiler_client

    prof = EpisodeProfiler(mock_profiler_client, model="gemini-4-hydrogen")
    prof.profile_episode(subs_text_sample="00:00:01 SpeakerA: Hello there.")

    assert len(captured_profiler_configs) == 1
    p_model, p_cfg = captured_profiler_configs[0]
    assert p_model == "gemini-4-hydrogen"
    assert isinstance(p_cfg, types.GenerateContentConfig)
    _assert_has_cache_control_off(p_cfg)
    assert p_cfg.http_options is not None
    assert p_cfg.http_options.headers.get("X-Gemini-Service-Tier") == "flex"

    # VisualSignDetector on gemini-4-hydrogen
    captured_sign_configs: List[Any] = []

    class _MockSignModels:
        def generate_content(self, *, model: str, contents: Any, config: Any):
            captured_sign_configs.append((model, config))
            return py_types.SimpleNamespace(
                text=json.dumps(
                    {
                        "is_title_or_banner": True,
                        "original_text": "PROLOGUE",
                        "translation_pl": "PROLOG",
                        "screen_region": "center",
                    }
                )
            )

    dummy_video = tmp_path / "sample.mkv"
    dummy_video.write_bytes(b"00")
    dummy_frame = tmp_path / "frame.png"
    Image.new("RGB", (16, 16), color=(0, 0, 0)).save(dummy_frame)

    monkeypatch.setattr(sign_detector, "extract_frame_at_timestamp", lambda *a, **k: str(dummy_frame))

    mock_sign_client = py_types.SimpleNamespace(models=_MockSignModels())
    events = VisualSignDetector.detect_signs_in_gaps(
        video_path=str(dummy_video),
        gaps=[(1000, 6000)],
        client=mock_sign_client,
        model="gemini-4-hydrogen",
    )
    assert len(events) == 1
    assert len(captured_sign_configs) == 1
    s_model, s_cfg = captured_sign_configs[0]
    assert s_model == "gemini-4-hydrogen"
    assert isinstance(s_cfg, types.GenerateContentConfig)
    _assert_has_cache_control_off(s_cfg)
    assert s_cfg.http_options is not None
    assert s_cfg.http_options.headers.get("X-Gemini-Service-Tier") == "flex"


@pytest.mark.unit
def test_resolve_cache_control_mode_env_override(monkeypatch):
    monkeypatch.delenv("GEMINI_CACHE_CONTROL_F1", raising=False)
    monkeypatch.delenv("GEMINI_CACHE_CONTROL_MODE", raising=False)

    assert resolve_cache_control_mode(env_var="GEMINI_CACHE_CONTROL_F1", default="auto") == "AUTO"

    monkeypatch.setenv("GEMINI_CACHE_CONTROL_F1", "off")
    assert resolve_cache_control_mode(env_var="GEMINI_CACHE_CONTROL_F1", default="auto") == "OFF"

    monkeypatch.delenv("GEMINI_CACHE_CONTROL_F1", raising=False)
    monkeypatch.setenv("GEMINI_CACHE_CONTROL_MODE", "off")
    assert resolve_cache_control_mode(env_var="GEMINI_CACHE_CONTROL_F1", default="auto") == "OFF"

    # Explicit F1 override takes precedence over global GEMINI_CACHE_CONTROL_MODE
    monkeypatch.setenv("GEMINI_CACHE_CONTROL_F1", "auto")
    assert resolve_cache_control_mode(env_var="GEMINI_CACHE_CONTROL_F1", default="auto") == "AUTO"

    # Explicit raw_mode values
    for falsy_tok in ("off", "OFF", "false", "0", "disable", "disabled"):
        assert resolve_cache_control_mode(raw_mode=falsy_tok) == "OFF"
    for auto_tok in ("auto", "AUTO", "on", ""):
        assert resolve_cache_control_mode(raw_mode=auto_tok) == "AUTO"

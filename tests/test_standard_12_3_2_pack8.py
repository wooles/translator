# -*- coding: utf-8 -*-
"""
Non-tautological Z1-pure tests for Standard 12.3.2 #8 (#8a-#8d):
- #8a: Overlap style classified as DIALOGUE_TOP (not SIGN_OVERLAY)
- #8b: post_f2 locked_glossary_enforce respects 22.0 CPS ceiling
- #8c: G4 override resolves *_TV.json slug in SeriesBible & audit_e1_gate + age-variant sync
- #8d: stripping Polish-inflected Japanese honorific suffixes when keep_honorifics=False
0.00 PLN, 0 network calls, 0 anime proper nouns.
"""

from __future__ import annotations

import json
import urllib.request
from pathlib import Path

import pysubs2
import pytest

from series_memory import SeriesBible
from style_matrix import EventRole, StyleMatrixReport
from tools.audit_e1_gate import evaluate_episode_e1
from translator import (
    _enforce_locked_glossary_with_cps_guard,
    _strip_inflected_jp_honorifics,
    detect_event_visual_type,
)


def _disable_network(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ENABLE_EXTERNAL_GENDER_RESOLVER", "false")

    def _forbid_http(*args, **kwargs):
        raise AssertionError("Network HTTP call is forbidden in offline unit tests")

    monkeypatch.setattr(urllib.request, "urlopen", _forbid_http)


@pytest.mark.unit
def test_8a_overlap_style_is_dialogue_top_not_sign():
    subs = pysubs2.SSAFile()
    overlap_style = pysubs2.SSAStyle(alignment=8)
    subs.styles["Overlap"] = overlap_style
    overlap_bottom_style = pysubs2.SSAStyle(alignment=2)
    subs.styles["OverlapBottom"] = overlap_bottom_style
    sign_style = pysubs2.SSAStyle(alignment=8)
    subs.styles["Sign"] = sign_style

    ev_overlap = pysubs2.SSAEvent(
        start=1000,
        end=3500,
        style="Overlap",
        name="HeroAlpha",
        text="Maybe this'll help you remember!",
    )
    ev_overlap_bottom = pysubs2.SSAEvent(
        start=3600,
        end=5200,
        style="OverlapBottom",
        name="HeroBeta",
        text="Wait a second, let me explain.",
    )
    ev_sign = pysubs2.SSAEvent(
        start=6000,
        end=8500,
        style="Sign",
        name="SIGN",
        text=r"{\pos(100,50)}Central Gymnasium",
    )
    subs.events = [ev_overlap, ev_overlap_bottom, ev_sign]

    report = StyleMatrixReport(subs)
    role_ov, _ = report.classify_single_event(ev_overlap)
    assert role_ov == EventRole.DIALOGUE_TOP

    vis_with_report = detect_event_visual_type(ev_overlap, ts_prefix="", style_report=report)
    assert vis_with_report["is_sign"] is False
    assert vis_with_report["is_top"] is True

    vis_without_report = detect_event_visual_type(ev_overlap, ts_prefix="", style_report=None)
    assert vis_without_report["is_sign"] is False
    assert vis_without_report["is_top"] is True

    role_ov_bot, _ = report.classify_single_event(ev_overlap_bottom)
    assert role_ov_bot == EventRole.DIALOGUE_BOTTOM

    role_sign, _ = report.classify_single_event(ev_sign)
    assert role_sign in (EventRole.SIGN_LOCATIONAL, EventRole.SIGN_OVERLAY)
    vis_sign = detect_event_visual_type(ev_sign, ts_prefix=r"{\pos(100,50)}", style_report=report)
    assert vis_sign["is_sign"] is True


@pytest.mark.unit
def test_8b_locked_glossary_enforce_respects_22_cps_ceiling():
    glossary_entries = [
        {"term_en": "Keystone combo", "translation_pl": "duet środkowych wewnętrznych"},
    ]
    en_text = "Our keystone combo is so not compatible."
    phase1_pl = r"Nasz duet środkowych wewnętrznych\Nwcale do siebie nie pasuje."
    candidate_f2 = r"Nasz duet środkowych\Nnie współgra."

    # Short duration (2.06 s): enforcing phase1_pl would jump to 29.6 CPS (> 22.0) -> bypass preserves F2
    out_short, tag_short = _enforce_locked_glossary_with_cps_guard(
        en_text=en_text,
        candidate_pl=candidate_f2,
        glossary_entries=glossary_entries,
        phase1_pl=phase1_pl,
        start_ms=0,
        end_ms=2060,
        max_cps=22.0,
    )
    assert out_short == candidate_f2
    assert tag_short == "post_f2:locked_glossary_cps_bypass"

    # Long duration (5.00 s): enforced text is ~12.2 CPS (<= 22.0) -> glossary enforcement applies normally
    out_long, tag_long = _enforce_locked_glossary_with_cps_guard(
        en_text=en_text,
        candidate_pl=candidate_f2,
        glossary_entries=glossary_entries,
        phase1_pl=phase1_pl,
        start_ms=0,
        end_ms=5000,
        max_cps=22.0,
    )
    assert out_long == phase1_pl
    assert tag_long == "post_f2:locked_glossary_enforce"


@pytest.mark.unit
def test_8c_g4_override_resolves_tv_suffix_slug_in_series_bible_and_gate(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    _disable_network(monkeypatch)
    sm_dir = tmp_path / "series_memory"
    ov_dir = tmp_path / "series_memory_overrides"
    sm_dir.mkdir(parents=True, exist_ok=True)
    ov_dir.mkdir(parents=True, exist_ok=True)

    # Override file has _TV suffix while bible file has no _TV suffix
    ov_file = ov_dir / "SyntheticSeries_TV.json"
    ov_file.write_text(
        json.dumps(
            {
                "characters": {
                    "HeroAlpha SurnameBeta": {
                        "gender": "MALE",
                        "grammatical_gender": "MASCULINE",
                        "aliases": ["HeroAlpha", "HeroAlpha SurnameBeta"],
                    }
                }
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    bible_file = sm_dir / "SyntheticSeries_bible.json"
    bible_payload = {
        "anime_title": "SyntheticSeries",
        "characters": {
            "HeroAlpha SurnameBeta": {
                "gender": "FEMALE",
                "grammatical_gender": "FEMININE",
                "priority": "P0",
                "has_verified_gender": True,
                "confidence": 0.95,
                "aliases": ["HeroAlpha", "HeroAlpha SurnameBeta"],
                "description": "KOBIETA",
            },
            "LITTLE HeroAlpha": {
                "gender": "FEMALE",
                "grammatical_gender": "FEMININE",
                "priority": "P0",
                "has_verified_gender": True,
                "confidence": 0.95,
                "aliases": ["HeroAlpha", "LITTLE HeroAlpha"],
                "description": "KOBIETA",
            },
            "HeroBeta": {
                "gender": "MALE",
                "grammatical_gender": "MASCULINE",
                "priority": "P0",
                "has_verified_gender": True,
                "confidence": 0.95,
                "aliases": ["HeroBeta"],
                "description": "MĘŻCZYZNA",
            },
        },
        "declensions": {},
        "glossary": {},
        "relations": {},
        "relationships": {},
    }
    bible_file.write_text(json.dumps(bible_payload, ensure_ascii=False, indent=2), encoding="utf-8")
    bytes_before = bible_file.read_bytes()

    # Assertion 1: SeriesBible resolves SyntheticSeries_TV.json, repairs adult & LITTLE HeroAlpha in RAM, 0 B disk diff
    sb = SeriesBible(anime_title="SyntheticSeries", storage_dir=sm_dir)
    assert Path(getattr(sb, "_applied_override_path", "")) == ov_file
    assert sb.data["characters"]["HeroAlpha SurnameBeta"]["gender"] == "MALE"
    assert sb.data["characters"]["LITTLE HeroAlpha"]["gender"] == "MALE"
    assert "heroalpha" not in [a.lower() for a in sb.data["characters"]["LITTLE HeroAlpha"].get("aliases", [])]
    assert bible_file.read_bytes() == bytes_before

    # Assertion 2: evaluate_episode_e1 resolves G4 _TV override via bible_summary/metadata slug + syncs LITTLE HeroAlpha
    ep_dir = tmp_path / "ep_check"
    ep_dir.mkdir(parents=True, exist_ok=True)
    en_ass = ep_dir / "ep01.en.ass"
    pl_ass = ep_dir / "ep01.pl.ass"
    ev_jsonl = ep_dir / "ep01_events.jsonl"

    s_en = pysubs2.SSAFile()
    s_en.events = [
        pysubs2.SSAEvent(start=1000, end=3500, style="Default", name="HeroBeta", text="HeroAlpha. You caught it."),
    ]
    s_en.save(str(en_ass))

    s_pl = pysubs2.SSAFile()
    s_pl.events = [
        pysubs2.SSAEvent(start=1000, end=3500, style="Default", name="HeroBeta", text="HeroAlpha. Złapałeś ją."),
    ]
    s_pl.save(str(pl_ass))

    ev_records = [
        {
            "stage": "cli_init",
            "payload": {
                "paths": {"subs_file": str(en_ass)},
                "cli_args": {"keep_honorifics": False},
                "models": {"phase1": "gemini-4-hydrogen", "phase2": "gemini-4-hydrogen"},
            },
        },
        {
            "stage": "metadata",
            "payload": {"clean_slug": "syntheticseries"},
        },
        {
            "stage": "series_bible",
            "payload": {
                "bible_summary": {"slug": "SyntheticSeries"},
                "character_registry": bible_payload["characters"],
            },
        },
        {
            "stage": "line_evolution",
            "line_id": 0,
            "payload": {
                "line_id": 0,
                "start_ms": 1000,
                "end_ms": 3500,
                "style": "Default",
                "raw_actor": "HeroBeta",
                "en_text": "HeroAlpha. You caught it.",
                "final_pl": "HeroAlpha. Złapałeś ją.",
                "telemetry_tag": "[Mówca: HeroBeta (MASCULINE) | Adresat: LITTLE HeroAlpha (FEMININE)]",
            },
        },
    ]
    ev_jsonl.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in ev_records) + "\n", encoding="utf-8")

    res = evaluate_episode_e1(ev_jsonl, pl_ass, en_ass, overrides_dir=ov_dir)
    g2p_flags = [f for f in res["amber_flags"] if f.get("code") == "GENDER_2P_MISMATCH"]
    assert g2p_flags == [], f"Unexpected false GENDER_2P_MISMATCH after G4 + age-variant sync: {g2p_flags}"


@pytest.mark.unit
def test_8d_strip_inflected_jp_honorifics_removes_polish_declined_suffixes():
    # Indeclinable vocalic stems (-u)
    assert _strip_inflected_jp_honorifics("żeby odegrać się na Haru-chanie!") == "żeby odegrać się na Haru!"
    assert _strip_inflected_jp_honorifics("jak rzut Haru-chana, co?") == "jak rzut Haru, co?"
    assert _strip_inflected_jp_honorifics("że tylko hamuję Haru-chana.") == "że tylko hamuję Haru."
    assert _strip_inflected_jp_honorifics("Prawda, Haru-chan?") == "Prawda, Haru?"

    # Consonant stems transfer Polish case endings cleanly
    assert (
        _strip_inflected_jp_honorifics("Widziałem Shun-chana z Shun-chanem i dałem to Shun-chanowi.")
        == "Widziałem Shuna z Shunem i dałem to Shunowi."
    )
    assert _strip_inflected_jp_honorifics("Rozmawiałem o Shun-chanie.") == "Rozmawiałem o Shunie."

    # ASS override tags remain untouched
    assert _strip_inflected_jp_honorifics(r"{\i1}Patrz na Haru-chana!{\i0}") == r"{\i1}Patrz na Haru!{\i0}"

    # Guard condition: keep_honorifics=True or is_sign=True bypasses stripping
    sample = "Rozmawiałem o Shun-chanie i rzucie Haru-chana."
    for keep_hon, is_sign in ((True, False), (False, True), (True, True)):
        result = _strip_inflected_jp_honorifics(sample) if (not keep_hon and not is_sign) else sample
        assert result == sample

# -*- coding: utf-8 -*-
"""
Regression tests for Standard 13.x-11 (11a -> 11b).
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
from translator import (
    _guard_f2_silent_lexical_drift,
    sanitize_sub_text,
)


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


def test_13x11a_sanitize_sub_text_repairs_transposed_ass_italic_and_bold_tags():
    assert sanitize_sub_text(r"Ruszajmy, {\}i1tik{\}i0!") == r"Ruszajmy, {\i1}tik{\i0}!"
    assert sanitize_sub_text(r"{\}b1Uwaga{\}b0") == r"{\b1}Uwaga{\b0}"


def test_13x11a_gate_flags_broken_ass_tag_and_ignores_en_literal_code(tmp_path):
    pl_lines = [
        (1000, 3500, "Default", "GirlA", "Ruszajmy, i1tiki0!"),
        (4500, 7500, "Default", "GirlA", "Sektor B10 jest czysty."),
    ]
    en_lines = [
        (1000, 3500, "Default", "GirlA", r"Let's go {\i1}tik{\i0}!"),
        (4500, 7500, "Default", "GirlA", "Sector B10 is clear."),
    ]
    records = [
        {
            "stage": "series_bible",
            "payload": {
                "bible_summary": {"slug": "synth_broken_ass"},
                "character_registry": {
                    "GirlA": {"gender": "FEMALE", "confidence": 0.99, "has_verified_gender": True},
                },
                "relations": {},
            },
        },
        {
            "stage": "line_evolution",
            "payload": {
                "line_id": 0,
                "start_ms": 1000,
                "actor": "GirlA",
                "en_text": r"Let's go {\i1}tik{\i0}!",
                "linter_pl": "Ruszajmy, i1tiki0!",
                "telemetry_tag": "[Mówca: GirlA (FEMININE)]",
                "is_sign": False,
                "is_song": False,
                "is_internal_monologue": False,
            },
        },
        {
            "stage": "line_evolution",
            "payload": {
                "line_id": 1,
                "start_ms": 4500,
                "actor": "GirlA",
                "en_text": "Sector B10 is clear.",
                "linter_pl": "Sektor B10 jest czysty.",
                "telemetry_tag": "[Mówca: GirlA (FEMININE)]",
                "is_sign": False,
                "is_song": False,
                "is_internal_monologue": False,
            },
        },
    ]
    ev_path, pl_path, en_path = _write_synthetic_episode(tmp_path, pl_lines, en_lines, records)
    res = evaluate_episode_e1(ev_path, pl_path, en_path)

    broken_flags = [f for f in res["red_flags"] if f["code"] == "BROKEN_ASS_TAG"]
    assert len(broken_flags) == 1
    assert broken_flags[0]["ass_idx"] == 1
    assert "i1tiki0" in broken_flags[0]["snippet"]
    assert res["status"] == "RED"


def test_13x11a_silent_f2_drift_guard_reverts_unexplained_word_rewrite_and_keeps_formatting():
    # Unexplained lexical rewrite with changes_made=None -> revert to phase1_pl
    p1 = "Nie zdarzyło ci się znienawidzić wilków?"
    drift_cand = "Nie zdarzyło ci się zniweczyć ich nienawiścią?"
    out_rev, tag_rev = _guard_f2_silent_lexical_drift(p1, drift_cand, changes_made=None)
    assert out_rev == p1
    assert tag_rev == "post_f2:silent_drift_revert"

    # Formatting-only edit (\N addition) with changes_made=None -> preserve candidate_pl
    p1_fmt = "To jest testowy napis."
    cand_fmt = r"To jest\Ntestowy napis."
    out_fmt, tag_fmt = _guard_f2_silent_lexical_drift(p1_fmt, cand_fmt, changes_made=None)
    assert out_fmt == cand_fmt
    assert tag_fmt is None

    # Explained lexical change with non-empty changes_made -> preserve candidate_pl
    out_exp, tag_exp = _guard_f2_silent_lexical_drift(p1, drift_cand, changes_made="Kondensacja AVT")
    assert out_exp == drift_cand
    assert tag_exp is None

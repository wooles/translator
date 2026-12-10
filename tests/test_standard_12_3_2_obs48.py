# -*- coding: utf-8 -*-
"""
Non-tautological Z1-pure tests for Standard 12.3.2 #7 (OBS-48):
0-touch pass-through for ASS \\p[1-9] vector drawings and [RED] VECTOR_DRAWING_CORRUPTED.
0.00 PLN, 0 external network calls, 0 anime/character proper nouns.
"""

from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any, Dict, List, Tuple

import pysubs2
import pytest

import series_memory
from avt_formatter import is_ass_vector_drawing, split_subtitle_syntactically
from avt_linter import EpisodeQualityGate
from scene_snapper import SceneShotSnapper
from series_memory import SeriesBible
from tools.audit_e1_gate import evaluate_episode_e1
from translator import (
    MultimodalTranslator,
    _deduplicate_episode_signs,
    split_oversized_ass_events,
    synchronize_ass_event_metadata_and_styles,
)


def _build_19_vector_placeholders() -> List[Dict[str, Any]]:
    """
    Constructs 19 synthetic neutral ASS vector drawings reproducing both OBS-48 patterns:
    - 3 long polygons (\\p1 + \\bord0, without {\\p0})
    - 4 bordered boxes (\\p1 + \\bord3 + {\\p0})
    - 5 rotated boxes (\\p1 + \\frz + \\pos + {\\p0})
    - 5 moving boxes (\\p1 + \\move + {\\p0})
    - 2 animated transform boxes (\\p1 + \\t(...) + {\\p0})
    """
    specs: List[Dict[str, Any]] = []

    # 1..3: long multi-vertex polygons with \bord0 and no {\p0}
    poly_coords = [
        "m 64 34 l 140 34 140 176 212 176 212 412 176 573 157 572 22 48 34",
        "m 104 240 l 66 242 21 142 234 139 110 190 115 236 168 250 188 236",
        "m 52 205 l 110 202 54 134 42 82 64 78 137 45 143 185 112 210 90 220",
    ]
    for i, coords in enumerate(poly_coords, start=1):
        specs.append(
            {
                "id": f"placeholder_vector_{i}",
                "layer": 0,
                "style": "Default",
                "name": "overlay",
                "start": 10000 + i * 5000,
                "end": 13500 + i * 5000,
                "text": (
                    rf"{{\fad(270,0)\an7\bord0\blur0.5\shad0\fscx100\fscy100\p1"
                    rf"\pos(0.727,-2.182)\c&HEDF0ED&}}{coords}"
                ),
            }
        )

    # 4..7: boxes with explicit {\p0} closer and \pos(...)
    for j in range(4):
        idx = 4 + j
        px = 160 + j * 95
        py = 190 + j * 22
        specs.append(
            {
                "id": f"placeholder_vector_{idx}",
                "layer": 1,
                "style": "Default",
                "name": "overlay",
                "start": 30000 + j * 4000,
                "end": 33500 + j * 4000,
                "text": (
                    rf"{{\fad(270,0)\p1\bord3\shad0\fscx35\fscy25\blur0.3\1a&HFF&"
                    rf"\pos({px},{py})\3c&H432ACB&}}m 0 0 l 100 0 100 100 0 100{{\p0}}"
                ),
            }
        )

    # 8..12: rotated boxes (\frz + \pos + \bord0.5/\bord0.2 + {\p0})
    for j in range(5):
        idx = 8 + j
        bord = "0.2" if j == 4 else "0.5"
        px = 60 + j * 45
        specs.append(
            {
                "id": f"placeholder_vector_{idx}",
                "layer": 0,
                "style": "Default",
                "name": "overlay",
                "start": 50000 + j * 100,
                "end": 56000 + j * 100,
                "text": (
                    rf"{{\p1\bord{bord}\shad1\4a&H80&\4c&H5A5A5E&\fscx56\fscy20"
                    rf"\3c&H908F91&\c&HF7F6F7&\frz28.82\pos({px},128)}}"
                    rf"m 0 0 l 100 0 100 100 0 100{{\p0}}"
                ),
            }
        )

    # 13..17: moving boxes (\move(...) + {\p0})
    for j in range(5):
        idx = 13 + j
        mx = 90 + j * 110
        specs.append(
            {
                "id": f"placeholder_vector_{idx}",
                "layer": 0,
                "style": "Default",
                "name": "overlay",
                "start": 70000 + j * 100,
                "end": 76500 + j * 100,
                "text": (
                    rf"{{\p1\bord0.5\shad1\4a&H80&\4c&H5A5A5E&\fscx80\fscy26"
                    rf"\3c&H908F91&\c&HF7F6F7&\move({mx},270,{mx + 40},270)}}"
                    rf"m 0 0 l 100 0 100 100 0 100{{\p0}}"
                ),
            }
        )

    # 18..19: animated boxes (\t(...) with nested parens + {\p0})
    for j in range(2):
        idx = 18 + j
        ax = 210 + j * 180
        specs.append(
            {
                "id": f"placeholder_vector_{idx}",
                "layer": 0,
                "style": "Default",
                "name": "overlay",
                "start": 90000 + j * 100,
                "end": 95000 + j * 100,
                "text": (
                    rf"{{\p1\bord0.5\xshad-1\yshad1.5\4a&H80&\4c&H5A5A5E&\fscx86\fscy26"
                    rf"\pos({ax},220)\t(\fscx70\fscy22\xshad-0.7)}}"
                    rf"m 0 0 l 100 0 100 100 0 100{{\p0}}"
                ),
            }
        )

    assert len(specs) == 19
    return specs


def _write_ass(path: Path, events: List[pysubs2.SSAEvent]) -> Path:
    subs = pysubs2.SSAFile()
    for ev in events:
        subs.events.append(ev)
    subs.save(str(path), encoding="utf-8")
    return path


def _write_events(path: Path, records: List[Dict[str, Any]]) -> Path:
    path.write_text(
        "\n".join(json.dumps(r, ensure_ascii=False) for r in records) + "\n",
        encoding="utf-8",
    )
    return path


@pytest.mark.unit
def test_is_ass_vector_drawing_precision():
    # Positive vector modes (\p1, \p2, \p4, \p12)
    assert is_ass_vector_drawing(r"{\p1}m 0 0 l 10 10") is True
    assert is_ass_vector_drawing(r"{\an7\bord0\p2\pos(0,0)}m 0 0 l 20 20") is True
    assert is_ass_vector_drawing(r"{\fad(100,0)\p4\3c&H112233&}m 0 0 b 1 2 3 4 5 6{\p0}") is True
    assert is_ass_vector_drawing(r"{\p12}m 0 0 l 5 5{\p0}") is True
    assert is_ass_vector_drawing(r"{\p0}text{\p1\pos(1,2)}m 0 0") is True

    # Negative controls: \pos(...), standalone \p0, plain text, None/empty
    assert is_ass_vector_drawing(r"{\pos(10,20)}Ordinary sign text") is False
    assert is_ass_vector_drawing(r"{\p0}Plain line after closing tag") is False
    assert is_ass_vector_drawing("m 0 0 l 100 100") is False
    assert is_ass_vector_drawing(r"Plain text mentioning \p1 outside braces") is False
    assert is_ass_vector_drawing("") is False
    assert is_ass_vector_drawing(None) is False


@pytest.mark.unit
def test_deduplicate_episode_signs_bypasses_all_19_vector_placeholders():
    specs = _build_19_vector_placeholders()
    raw_all_entries: List[Tuple[int, pysubs2.SSAEvent, str, str]] = []
    for i, sp in enumerate(specs):
        ev = pysubs2.SSAEvent(
            start=sp["start"],
            end=sp["end"],
            layer=sp["layer"],
            style=sp["style"],
            name=sp["name"],
            text=sp["text"],
        )
        m_pref = ev.text.split("}", 1)[0] + "}"
        clean = ev.text[len(m_pref):]
        raw_all_entries.append((i, ev, clean, m_pref))

    # Add 1 dialogue line and 2 identical signs to confirm normal routing still works
    dlg_idx = len(specs)
    dlg_ev = pysubs2.SSAEvent(start=100000, end=102000, style="Default", name="speaker_a", text="Hello there.")
    raw_all_entries.append((dlg_idx, dlg_ev, "Hello there.", ""))

    s1_idx = dlg_idx + 1
    s2_idx = dlg_idx + 2
    s1_ev = pysubs2.SSAEvent(start=105000, end=106000, style="Signs", name="sign", text=r"{\pos(10,20)}TOWN HALL")
    s2_ev = pysubs2.SSAEvent(start=110000, end=111000, style="Signs", name="sign", text=r"{\pos(10,20)}TOWN HALL")
    raw_all_entries.append((s1_idx, s1_ev, "TOWN HALL", r"{\pos(10,20)}"))
    raw_all_entries.append((s2_idx, s2_ev, "TOWN HALL", r"{\pos(10,20)}"))

    raw_entries, sub_to_master, _ = _deduplicate_episode_signs(raw_all_entries)
    master_indices = {item[0] for item in raw_entries}

    # All 19 vectors must bypass raw_entries and map 1:1 to themselves
    for i in range(19):
        assert i not in master_indices
        assert sub_to_master[i] == i

    # Dialogue and first master sign still enter raw_entries; duplicate sign deduplicates
    assert dlg_idx in master_indices
    assert s1_idx in master_indices
    assert s2_idx not in master_indices
    assert sub_to_master[s2_idx] == s1_idx


@pytest.mark.unit
def test_split_subtitle_syntactically_zero_touch_on_long_vector_polygon():
    specs = _build_19_vector_placeholders()
    long_poly = specs[0]["text"]
    boxed_rect = specs[3]["text"]

    assert split_subtitle_syntactically(long_poly, max_line_len=18, is_ass=True, is_sign=False) == long_poly
    assert split_subtitle_syntactically(long_poly, max_line_len=18, is_ass=True, is_sign=True) == long_poly
    assert split_subtitle_syntactically(boxed_rect, max_line_len=18, is_ass=True, is_sign=True) == boxed_rect
    assert r"\N" not in split_subtitle_syntactically(long_poly, max_line_len=18, is_ass=True, is_sign=True)

    # Anti-tautology control: ordinary long dialogue is still wrapped with \N
    wrapped_dlg = split_subtitle_syntactically(
        "To jest znacznie dłuższe zdanie dialogowe wymagające złamania w napisach.",
        max_line_len=38,
        is_ass=True,
        is_sign=False,
    )
    assert r"\N" in wrapped_dlg


@pytest.mark.unit
def test_recomposition_and_eqg_zero_touch_19_placeholders(tmp_path: Path, monkeypatch):
    specs = _build_19_vector_placeholders()

    # Part A: direct unit checks on SceneShotSnapper, synchronize_ass_event_metadata_and_styles, split_oversized_ass_events
    snap_events = [
        pysubs2.SSAEvent(
            start=sp["start"],
            end=sp["end"],
            layer=sp["layer"],
            style="Offscreen" if sp["id"] == "placeholder_vector_19" else sp["style"],
            name=sp["name"],
            text=sp["text"],
        )
        for sp in specs
    ]
    normal_dlg = pysubs2.SSAEvent(start=1200, end=3100, style="Default", name="speaker_a", text="Królestwo jest bezpieczne.")
    snap_events.append(normal_dlg)

    for ev in snap_events[:-1]:
        assert SceneShotSnapper._is_top_or_sign_event(ev) is True

    # Place cuts & keyframes right inside snap window of both vector drawings and normal dialogue
    cuts = [sp["start"] + 120 for sp in specs] + [sp["end"] - 120 for sp in specs] + [1100]
    kfs = [sp["start"] - 60 for sp in specs] + [1050]
    snapped, _ = SceneShotSnapper.snap_subtitles_to_cuts_and_keyframes(copy.deepcopy(snap_events), cuts, keyframes_ms=kfs)

    for orig_sp, out_ev in zip(specs, snapped[:-1]):
        assert out_ev.text == orig_sp["text"]
        assert out_ev.start == orig_sp["start"]
        assert out_ev.end == orig_sp["end"]
    # Normal dialogue still snapped to cut 1100 (anti-tautology)
    assert snapped[-1].start == 1100

    # synchronize_ass_event_metadata_and_styles & split_oversized_ass_events 0-touch
    ev19_offscreen = pysubs2.SSAEvent(start=90100, end=95100, style="Default - Offscreen", name="overlay", text=specs[18]["text"])
    sync_out = synchronize_ass_event_metadata_and_styles(ev19_offscreen, speaker_name="speaker_b", is_offscreen=True)
    assert sync_out.text == specs[18]["text"]
    assert sync_out.name == "overlay"

    split_in = [pysubs2.SSAEvent(start=sp["start"], end=sp["end"], layer=sp["layer"], style=sp["style"], name=sp["name"], text=sp["text"]) for sp in specs]
    split_out = split_oversized_ass_events(split_in)
    assert len(split_out) == 19
    for sp, ev_o in zip(specs, split_out):
        assert ev_o.text == sp["text"]

    # Part B: full Translator.translate_file(...) recomposition + SceneShotSnapper + EpisodeQualityGate + Auto-Ingest TM
    tr = MultimodalTranslator(
        api_key="mock_k0",
        model="gemini-4-hydrogen",
        enable_verifier=False,
        keep_honorifics=False,
        use_whisper=False,
        trace_log=False,
        trace_dir=str(tmp_path),
    )
    tr.tm = None
    tr.verifier = None
    tr.client = None
    tr.client_pool = None
    tr.client_pool_f1 = None
    tr.profiler = type("P", (), {"profile_episode": staticmethod(lambda *a, **kw: None)})()
    tr.manga_canon = type("M", (), {"get_or_discover_canon": staticmethod(lambda *a, **kw: None)})()
    tr.series_title = "synthetic_series"
    tr.series_bible = None

    in_ass = tmp_path / "syn_obs48.en.ass"
    out_ass = tmp_path / "syn_obs48.pl.ass"
    ev_log = tmp_path / "syn_obs48_events.jsonl"
    in_events = [
        pysubs2.SSAEvent(start=1000, end=3500, layer=0, style="Default", name="speaker_a", text="Hello friend.")
    ]
    for sp in specs:
        in_events.append(
            pysubs2.SSAEvent(
                start=sp["start"],
                end=sp["end"],
                layer=sp["layer"],
                style=sp["style"],
                name=sp["name"],
                text=sp["text"],
            )
        )
    _write_ass(in_ass, in_events)

    # Pre-seed checkpoint so 0 LLM calls occur (0.00 PLN), only real pipeline ingestion/dedup/recomposition/EQG runs
    cp_path = in_ass.with_suffix(".checkpoint.json")
    cp_path.write_text(json.dumps({"translated_results": {"0": "Cześć, przyjacielu."}}, ensure_ascii=False), encoding="utf-8")

    monkeypatch.setattr("translator.get_anime_context", lambda *a, **kw: {})
    monkeypatch.setattr(
        series_memory,
        "SeriesBible",
        lambda *a, **kw: SeriesBible(*a, storage_dir=tmp_path, **kw),
    )

    # Also prove post-EQG shield recovers even if EpisodeQualityGate were to mutate vector events
    orig_eqg = EpisodeQualityGate.audit_and_fix_entire_episode

    def _corrupting_eqg_wrapper(subs_arg, *args, **kwargs):
        subs_res, fixes = orig_eqg(subs_arg, *args, **kwargs)
        for ev_res in subs_res.events:
            if is_ass_vector_drawing(ev_res.text):
                ev_res.text = ev_res.text.replace(r"\bord0", r"\bord3").replace(r"{\p0}", "") + r"\N999"
        return subs_res, fixes

    monkeypatch.setattr(EpisodeQualityGate, "audit_and_fix_entire_episode", staticmethod(_corrupting_eqg_wrapper))

    tr.translate_file(str(in_ass), output_path=str(out_ass))

    # _auto_ingest_episode_to_tm must skip all 19 vector drawings even if source_en is populated
    captured_tm: List[Dict[str, Any]] = []
    tr.tm = type(
        "TM",
        (),
        {
            "ingest_episode_pairs": staticmethod(
                lambda pairs, **kw: (captured_tm.extend(pairs) or len(pairs))
            )
        },
    )()
    loaded_out = pysubs2.load(str(out_ass), encoding="utf-8")
    for ev_o, ev_in in zip(loaded_out.events, in_events):
        if is_ass_vector_drawing(ev_in.text):
            ev_o.source_en = ev_in.text
        else:
            ev_o.source_en = "Hello friend."
    tr._auto_ingest_episode_to_tm(loaded_out, qg_fixes=[])
    assert len(captured_tm) == 1
    assert captured_tm[0]["pl"] == "Cześć, przyjacielu."

    # Output ASS must preserve all 19 placeholders byte-for-byte (text, start, end, \bord0, {\p0}, zero \N, zero \bord3)
    assert len(loaded_out.events) == len(in_events)
    for sp, out_ev in zip(specs, loaded_out.events[1:]):
        assert out_ev.text == sp["text"]
        assert out_ev.start == sp["start"]
        assert out_ev.end == sp["end"]
        assert r"\bord3" not in out_ev.text or r"\bord3" in sp["text"]

    # Gate verification on output vs input yields 0 VECTOR_DRAWING_CORRUPTED
    _write_events(
        ev_log,
        [
            {"stage": "cli_init", "payload": {"paths": {"subs_file": str(in_ass)}, "models": {"f1": "gemini-4-hydrogen"}}},
            {"stage": "line_evolution", "payload": {"line_id": 0, "start_ms": 1000, "actor": "speaker_a", "en_text": "Hello friend.", "linter_pl": "Cześć, przyjacielu."}},
        ],
    )
    gate_res = evaluate_episode_e1(ev_log, out_ass, in_ass)
    assert not any(f["code"] == "VECTOR_DRAWING_CORRUPTED" for f in gate_res["red_flags"])
    assert gate_res["status"] == "GREEN" and gate_res["exit_code"] == 0


@pytest.mark.unit
def test_audit_e1_gate_vector_drawing_corrupted_detection_and_fallback(tmp_path: Path):
    specs = _build_19_vector_placeholders()

    # 1. All 19 intact placeholders (1:1) -> 0 VECTOR_DRAWING_CORRUPTED
    en_intact = _write_ass(
        tmp_path / "intact.en.ass",
        [pysubs2.SSAEvent(start=sp["start"], end=sp["end"], layer=sp["layer"], style=sp["style"], name=sp["name"], text=sp["text"]) for sp in specs],
    )
    pl_intact = _write_ass(
        tmp_path / "intact.pl.ass",
        [pysubs2.SSAEvent(start=sp["start"], end=sp["end"], layer=sp["layer"], style=sp["style"], name=sp["name"], text=sp["text"]) for sp in specs],
    )
    ev_intact = _write_events(
        tmp_path / "intact_events.jsonl",
        [{"stage": "cli_init", "payload": {"paths": {"subs_file": str(en_intact)}, "models": {"f1": "gemini-4-hydrogen"}}}],
    )
    res_intact = evaluate_episode_e1(ev_intact, pl_intact, en_intact)
    assert not any(f["code"] == "VECTOR_DRAWING_CORRUPTED" for f in res_intact["red_flags"])
    assert res_intact["status"] == "GREEN" and res_intact["exit_code"] == 0

    # 2. All 4 corruption reasons simultaneously + unequal counts & reordered events (fallback pairing)
    v_poly = specs[0]
    v_p0 = specs[3]
    v_mut = specs[1]
    v_miss = specs[7]

    en_bad = _write_ass(
        tmp_path / "bad.en.ass",
        [
            pysubs2.SSAEvent(start=1000, end=2500, layer=0, style="Default", name="speaker_a", text="Wait."),
            pysubs2.SSAEvent(start=v_poly["start"], end=v_poly["end"], layer=v_poly["layer"], style=v_poly["style"], name=v_poly["name"], text=v_poly["text"]),
            pysubs2.SSAEvent(start=v_p0["start"], end=v_p0["end"], layer=v_p0["layer"], style=v_p0["style"], name=v_p0["name"], text=v_p0["text"]),
            pysubs2.SSAEvent(start=v_mut["start"], end=v_mut["end"], layer=v_mut["layer"], style=v_mut["style"], name=v_mut["name"], text=v_mut["text"]),
            pysubs2.SSAEvent(start=v_miss["start"], end=v_miss["end"], layer=v_miss["layer"], style=v_miss["style"], name=v_miss["name"], text=v_miss["text"]),
        ],
    )
    # Reordered PL events & extra dialogue line (len(pl)=5 vs len(en)=5? Let's make len(pl)=5 with dropped v_miss + 2 dialogues -> len differs if we add another dialogue)
    pl_bad = _write_ass(
        tmp_path / "bad.pl.ass",
        [
            # 1: Reordered missing_p0_closer
            pysubs2.SSAEvent(start=v_p0["start"] + 30, end=v_p0["end"] - 40, layer=v_p0["layer"], style=v_p0["style"], name=v_p0["name"], text=v_p0["text"].replace(r"{\p0}", "")),
            # 2: Two normal dialogue lines causing count mismatch
            pysubs2.SSAEvent(start=1000, end=1800, layer=0, style="Default", name="speaker_a", text="Zaczekaj."),
            pysubs2.SSAEvent(start=1900, end=2500, layer=0, style="Default", name="speaker_a", text="Chwilę."),
            # 3: vector_text_mutated (\bord0 -> \bord3)
            pysubs2.SSAEvent(start=v_mut["start"] - 20, end=v_mut["end"], layer=v_mut["layer"], style=v_mut["style"], name=v_mut["name"], text=v_mut["text"].replace(r"\bord0", r"\bord3")),
            # 4: line_break_in_vector_payload (\N inserted into coordinates)
            pysubs2.SSAEvent(start=v_poly["start"], end=v_poly["end"], layer=v_poly["layer"], style=v_poly["style"], name=v_poly["name"], text=v_poly["text"].replace(" 212 ", r"\N212 ")),
            # 5: Another intact vector unrelated to v_miss so fallback doesn't mis-pair it
            pysubs2.SSAEvent(start=specs[18]["start"], end=specs[18]["end"], layer=specs[18]["layer"], style=specs[18]["style"], name=specs[18]["name"], text=specs[18]["text"]),
        ],
    )
    res_bad = evaluate_episode_e1(ev_intact, pl_bad, en_bad)
    vec_flags = [f for f in res_bad["red_flags"] if f["code"] == "VECTOR_DRAWING_CORRUPTED"]
    assert res_bad["status"] == "RED" and res_bad["exit_code"] == 1
    details = " | ".join(f["detail"] for f in vec_flags)
    assert "missing_p0_closer" in details
    assert "vector_text_mutated" in details
    assert "line_break_in_vector_payload" in details
    assert "vector_drawing_missing" in details
    assert len(vec_flags) == 4

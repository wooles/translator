# -*- coding: utf-8 -*-
"""
Unit tests for Phase S offline corpus & telemetry probes (tools/corpus_telemetry_probes.py).
100% Z1-pure, 0.00 PLN, synthetic tmp_path fixtures only, zero network calls.
"""

from __future__ import annotations

from collections import Counter
import hashlib
import json
from pathlib import Path
import sys

import pysubs2
import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
TOOLS_DIR = REPO_ROOT / "tools"
for _p in (str(REPO_ROOT), str(TOOLS_DIR)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import corpus_telemetry_probes as ctp
import metadata as md


def _write_ass(path: Path, events: list[tuple[int, int, str, str, str]], extra_styles: dict[str, int] | None = None) -> Path:
    subs = pysubs2.SSAFile()
    subs.styles["Default"] = pysubs2.SSAStyle(alignment=pysubs2.Alignment.BOTTOM_CENTER)
    subs.styles["Main"] = pysubs2.SSAStyle(alignment=pysubs2.Alignment.BOTTOM_CENTER)
    subs.styles["Italics"] = pysubs2.SSAStyle(alignment=pysubs2.Alignment.BOTTOM_CENTER, italic=True)
    subs.styles["ep title"] = pysubs2.SSAStyle(alignment=pysubs2.Alignment.TOP_CENTER)
    subs.styles["Sign"] = pysubs2.SSAStyle(alignment=pysubs2.Alignment.TOP_CENTER)
    for st_name, align in (extra_styles or {}).items():
        subs.styles[st_name] = pysubs2.SSAStyle(alignment=pysubs2.Alignment(align))
    for start, end, style, actor, text in events:
        subs.events.append(pysubs2.SSAEvent(start=start, end=end, style=style, name=actor, text=text))
    path.parent.mkdir(parents=True, exist_ok=True)
    subs.save(str(path))
    return path


def _build_synthetic_prod_episode(root: Path, series_slug: str = "SynthSeries", ep_tag: str = "ep01_synth") -> Path:
    ep_dir = root / series_slug / ep_tag
    ep_dir.mkdir(parents=True, exist_ok=True)
    en_path = _write_ass(
        ep_dir / "ep01.en.ass",
        [
            (1000, 3000, "Main", "HeroAlpha", "We spoke with the Seven Great Mages."),
            (3200, 5000, "Main", "HeroAlpha", "Wait..."),
            (5000, 6800, "Main", "HeroAlpha", "Oh yes, we must hurry!"),
            (11000, 13000, "Main", "HeroineBeta", "Did you really hear 700 voices?"),
            (13500, 15500, "Main", "HeroAlpha", "Episode 12 will decide our fate."),
            (16000, 18500, "ep title", "Title", r"Episode 12\NThe Iron Citadel"),
            (19000, 21000, "Sign", "Sign", r"{\pos(200,140)}Hall of Scholars"),
        ],
    )
    pl_path = _write_ass(
        ep_dir / "ep01.ass",
        [
            (1000, 3000, "Main", "HeroAlpha", "Rozmawialiśmy z Siedmioma Wielkimi Magami."),
            (3200, 5000, "Main", "HeroAlpha", "Czekaj..."),
            (5000, 6800, "Main", "HeroAlpha", "och tak, musimy się spieszyć!"),
            (11000, 13000, "Main", "HeroineBeta", "Naprawdę słyszałeś te głosy?"),
            (13500, 15500, "Main", "HeroAlpha", "Odcinek 12 przesądzi o naszym losie."),
            (16000, 18500, "ep title", "Title", r"Odcinek 12\NŻelazna Cytadela"),
            (19000, 21000, "Sign", "Sign", r"{\pos(200,140)}Sala Uczonych"),
        ],
    )
    ev_records = [
        {"stage": "cli_init", "payload": {"paths": {"subs_file": str(en_path)}, "models": {"f1": "gemini-4-hydrogen"}}},
        {
            "stage": "series_bible",
            "payload": {
                "locked_glossary": {"Seven Great Mages": "Siedmiu Wielkich Magów"},
                "relations": {"HeroAlpha -> HeroineBeta": "Zwrot: 'Pani Heroino' (rycerz -> dama dworu) [KOBIETA (Adresat)]"},
            },
        },
        {
            "stage": "line_evolution",
            "payload": {
                "line_id": 0, "batch_id": 0, "start_ms": 1000, "end_ms": 3000,
                "actor": "HeroAlpha", "raw_actor": "HeroAlpha", "style": "Main",
                "en_text": "We spoke with the Seven Great Mages.",
                "telemetry_tag": "[Mówca: HeroAlpha (MASCULINE) | Grupa_1os_lm: VIRILE]",
                "phase1_pl": "Rozmawiałyśmy z Siedmioma Wielkimi Magami.",
                "phase2_pl": "Rozmawialiśmy z Siedmioma Wielkimi Magami.",
                "linter_pl": "Rozmawialiśmy z Siedmioma Wielkimi Magami.",
                "is_sign": False, "is_song": False, "is_internal_monologue": False,
                "f2_selected": False,
                "notes_meta": {"a3_tv_hint": "pan/pani (Pani Heroino)"},
            },
        },
        {
            "stage": "line_evolution",
            "payload": {
                "line_id": 1, "batch_id": 0, "start_ms": 3200, "end_ms": 5000,
                "actor": "HeroAlpha", "raw_actor": "HeroAlpha", "style": "Main",
                "en_text": "Wait...",
                "telemetry_tag": "[Mówca: HeroAlpha (MASCULINE) | Adresat: HeroineBeta (FEMININE)]",
                "phase1_pl": "Czekaj...",
                "linter_pl": "Czekaj...",
                "is_sign": False, "is_song": False, "is_internal_monologue": False,
                "f2_selected": False,
                "notes_meta": {"a3_tv_hint": "pan/pani"},
            },
        },
        {
            "stage": "line_evolution",
            "payload": {
                "line_id": 2, "batch_id": 0, "start_ms": 5000, "end_ms": 6800,
                "actor": "HeroAlpha", "raw_actor": "HeroAlpha", "style": "Main",
                "en_text": "Oh yes, we must hurry!",
                "telemetry_tag": "[Mówca: HeroAlpha (MASCULINE) | Adresat: HeroineBeta (FEMININE)]",
                "phase1_pl": "och tak, zapomniałeś o planie!",
                "linter_pl": "och tak, musimy się spieszyć!",
                "is_sign": False, "is_song": False, "is_internal_monologue": False,
                "f2_selected": False,
                "notes_meta": {},
            },
        },
        {
            "stage": "line_evolution",
            "payload": {
                "line_id": 3, "batch_id": 0, "start_ms": 11000, "end_ms": 13000,
                "actor": "HeroineBeta", "raw_actor": "HeroineBeta", "style": "Main",
                "en_text": "Did you really hear 700 voices?",
                "telemetry_tag": "[Mówca: HeroineBeta (FEMININE)]",
                "phase1_pl": "Proszę pana, czy pan naprawdę słyszał głosy?",
                "linter_pl": "Naprawdę słyszałeś te głosy?",
                "is_sign": False, "is_song": False, "is_internal_monologue": False,
                "f2_selected": True,
                "notes_meta": {},
            },
        },
        {
            "stage": "line_evolution",
            "payload": {
                "line_id": 4, "batch_id": 0, "start_ms": 13500, "end_ms": 15500,
                "actor": "HeroAlpha", "raw_actor": "HeroAlpha", "style": "Main",
                "en_text": "Episode 12 will decide our fate.",
                "telemetry_tag": "[Mówca: HeroAlpha (MASCULINE)]",
                "phase1_pl": "Odcinek 12 przesądzi o naszym losie.",
                "linter_pl": "Odcinek 12 przesądzi o naszym losie.",
                "is_sign": True, "is_song": False, "is_internal_monologue": False,
                "f2_selected": False,
                "notes_meta": {},
            },
        },
    ]
    ev_path = ep_dir / "ep01_events.jsonl"
    ev_path.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in ev_records) + "\n", encoding="utf-8")
    return ep_dir


def _build_synthetic_bible(bibles_dir: Path, name: str = "SynthSeries_bible.json") -> Path:
    bibles_dir.mkdir(parents=True, exist_ok=True)
    payload = {
        "anime_title": "SynthSeries",
        "characters": {
            "HeroAlpha": {
                "gender": "MALE", "priority": "P0", "confidence": 1.0,
                "has_verified_gender": True, "aliases": ["Cień"],
                "description": "Główny bohater",
            },
            "HeroineBeta": {
                "gender": "FEMALE", "priority": "P1", "confidence": 0.9,
                "has_verified_gender": False, "aliases": ["Mimi"],
                "description": "Dama dworu",
            },
        },
        "relations": {
            "HeroAlpha -> HeroineBeta": (
                "Zwrot: 'Pani Heroino' (rycerz -> dama dworu) "
                "[MĘŻCZYZNA (Adresat) - W 2. os. lp. 'ty' wymóg form męskich: byłeś / zrobiłeś / jesteś pewien]"
            ),
        },
        "declensions": {
            "HeroAlpha": {"M": "HeroAlpha", "D": "HeroAlphy", "C": "HeroAlphie", "B": "HeroAlphę", "N": "HeroAlphą", "Ms": "HeroAlphie", "W": "HeroAlpho", "gender": "MALE"},
        },
        "terminology": {"Seven Great Mages": "Siedmiu Wielkich Magów"},
    }
    bp = bibles_dir / name
    bp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return bp


@pytest.mark.unit
def test_phase_s_parse_probes_and_s9_glossary_inflection():
    assert ctp.parse_probes_arg("all") == list(ctp.ALL_PHASE_S_PROBES)
    assert ctp.parse_probes_arg("S9, 12, s18") == [9, 12, 18]
    with pytest.raises(ValueError):
        ctp.parse_probes_arg("99")

    s9 = ctp.ProbeS9GlossaryInflection(
        [{"term_en": "Seven Great Mages", "translation_pl": "Siedmiu Wielkich Magów", "source": "synth"}]
    )
    s9.run_synthetic_matrix()
    s9.check_corpus_pair(
        "They spoke with the Seven Great Mages yesterday.",
        "Rozmawiali wczoraj z Siedmioma Wielkimi Magami.",
        "SynthSeries",
        "ep01",
    )
    res = s9.to_dict()
    assert res["status"] == "PASS"
    assert res["synthetic_checked"] >= 50
    assert res["degradations"] == 0
    assert res["idempotence_failures"] == 0
    assert res["corpus_pairs_checked"] == 1


@pytest.mark.unit
def test_phase_s_s10_f2_selection_gender_and_cap_bypass(tmp_path: Path):
    prod_root = tmp_path / "prod"
    _build_synthetic_prod_episode(prod_root)
    bibles = ctp._load_all_local_bibles(tmp_path / "empty_bibles")
    prod_eps = ctp._load_production_episodes(prod_root, bibles)

    res = ctp.run_probe_s10_f2_selection_gender(prod_eps)
    assert res["status"] == "PASS"
    assert res["fn_missed_verified_mismatches"] == 0
    assert res["fp_on_negative_controls"] == 0
    assert res["real_verified_mismatches_total"] == 2  # line #0 (1P MALE+łyśmy) & line #2 (2P FEMALE+łeś)
    assert res["historical_missed_in_log"] == 2
    assert res["now_caught_on_7f214c8"] == 2


@pytest.mark.unit
def test_phase_s_s11_style_and_s12_capitalization(tmp_path: Path):
    # S11: spoken calls + Episode sentences vs genuine title cards + long ALL CAPS without '!'
    ass_path = _write_ass(
        tmp_path / "s11.en.ass",
        [
            (1000, 2000, "Main", "HeroAlpha", "AKA!"),
            (2100, 4000, "Main", "HeroAlpha", "Episode 12 will begin soon."),
            (4100, 6000, "Main", "HeroAlpha", "LONG UNPUNCTUATED SHOUT HERE"),
            (6100, 8000, "ep title", "Title", r"Episode 12\NThe Final Act"),
            (8100, 10000, "Main", "", "CHAPTER 5"),
        ],
    )
    subs = pysubs2.load(str(ass_path))
    s11 = ctp.ProbeS11StyleSpokenVsSign()
    s11.scan_subs(subs, "synth:s11", "SynthSeries")
    res11 = s11.to_dict()
    assert res11["status"] == "PASS"
    assert res11["spoken_main_as_sign_fp"] == 0
    assert res11["real_title_card_fn"] == 0
    assert res11["other_spoken_as_sign_count"] == 1

    # S12: synthetic controls + real ordered sequence
    s12 = ctp.ProbeS12CapitalizationPauseEllipsis()
    s12.run_synthetic_controls()
    s12.evaluate_sequence(
        [
            {"start_ms": 1000, "end_ms": 2000, "style": "Main", "speaker": "HeroAlpha", "en": "Wait...", "pl": "Czekaj...", "is_internal_monologue": False},
            {"start_ms": 2000, "end_ms": 3500, "style": "Main", "speaker": "HeroAlpha", "en": "Let's go!", "pl": "chodźmy!", "is_internal_monologue": False},
            {"start_ms": 3700, "end_ms": 5000, "style": "Main", "speaker": "HeroAlpha", "en": "If you wait,", "pl": "Jeśli zaczekasz,", "is_internal_monologue": False},
            {"start_ms": 5200, "end_ms": 6500, "style": "Main", "speaker": "HeroAlpha", "en": "we can win.", "pl": "możemy wygrać.", "is_internal_monologue": False},
        ],
        "synth:s12",
    )
    res12 = s12.to_dict()
    assert res12["status"] == "PASS"
    assert res12["missed_long_pause_or_ellipsis_cap"] == 0
    assert res12["fp_true_continuation_cap"] == 0
    assert res12["checked_lowercase_transitions"] >= 6


@pytest.mark.unit
def test_phase_s_s13_number_omission_and_s14_tv_relations(tmp_path: Path):
    # S13
    s13 = ctp.ProbeS13NumberOmission()
    s13.run_synthetic_matrix()
    s13.check_pair("700?", "Hę?", "synth:ep01", "SynthSeries", is_prod=True)
    s13.check_pair("It cost 100 yen.", "Kosztowało mnie stówę.", "synth:ep01", "SynthSeries", is_prod=False)
    res13 = s13.to_dict()
    assert res13["synthetic_time_date_pct_fp"] == 0
    assert res13["prod_hits"] == 1
    assert res13["total_hits"] >= 1

    # S14: synthetic + bible F3 RAM healing + clean formal line FP test
    bibles_dir = tmp_path / "bibles"
    _build_synthetic_bible(bibles_dir)
    bibles = ctp._load_all_local_bibles(bibles_dir)
    prod_root = tmp_path / "prod"
    _build_synthetic_prod_episode(prod_root)
    prod_eps = ctp._load_production_episodes(prod_root, bibles)

    s14 = ctp.ProbeS14TvHonorificRelations()
    s14.run_synthetic_and_bibles(bibles)
    for ep in prod_eps:
        s14.evaluate_production_episode(ep)
    s14.check_corpus_pl_line("Proszę pana, czy pan pamięta ten dokument?", "SynthSeries", "ep01")
    res14 = s14.to_dict()
    assert res14["synthetic_tp_recall_pct"] == 100.0
    assert res14["synthetic_clean_formal_fp"] == 0
    assert res14["corpus_clean_formal_fp"] == 0
    assert res14["bibles_disk_conflicts"] == 1
    assert res14["bibles_ram_healed_count"] == 1
    assert res14["bibles_ram_remaining_conflicts"] == 0


@pytest.mark.unit
def test_phase_s_s15_2p_blind_shield_and_s16_alias_bibles(tmp_path: Path):
    # S15: B2-9 shield eliminates false scene_discourse plural on locative -cie while keeping true plural
    s15 = ctp.ProbeS15TwoPBlindPolylogue()
    s15.check_corpus_en_pl_pair("Are you staying in the county?", "Zostajesz w powiecie?", "SynthSeries", "ep01")
    s15.check_corpus_en_pl_pair("Did you understand, Your Highness?", "Zrozumiałaś, Wasza Wysokość?", "SynthSeries", "ep01")
    res15 = s15.to_dict()
    sh = res15["b2_9_shield_eval"]
    assert sh["checked_plain_you_pairs"] == 2
    assert sh["after_translator_shield_contradictions"] == 0

    # S16: bare EN alias immunity, is_polish_adjective scan, and read-only bible summary
    bibles_dir = tmp_path / "bibles"
    _build_synthetic_bible(bibles_dir)
    bibles = ctp._load_all_local_bibles(bibles_dir)
    prod_root = tmp_path / "prod"
    _build_synthetic_prod_episode(prod_root)
    prod_eps = ctp._load_production_episodes(prod_root, bibles)
    actor_freq = Counter({"HeroAlpha": 12, "HeroineBeta": 9, "Annette": 5, "Czarny": 4})

    res16 = ctp.run_probe_s16_alias_relations_bible(
        bibles_dir, bibles, prod_eps, actor_freq, min_actor_freq=3
    )
    assert res16["bare_en_alias_overwritten"] == 0
    assert res16["alias_idempotence_failures"] == 0
    assert res16["corpus_unique_actor_names_checked"] == 4
    assert res16["is_polish_adjective_actor_hits"] == 1  # 'Czarny' only; 'Annette'/'HeroAlpha'/'HeroineBeta' clean
    assert res16["local_bibles_audit_summary"]["bibles_scanned"] == 1


@pytest.mark.unit
def test_phase_s_s17_sign_vectors_and_s18_full_replay(tmp_path: Path):
    # S17
    s17 = ctp.ProbeS17SignFormatterVectors()
    s17.run_synthetic_checks()
    assert s17.inspect_event_vector(r"{\p1}m 0 0 l 10 10{\p0}", "SynthSeries", "ep01") is True
    assert s17.inspect_event_vector(r"{\ p1}m 0 0 l 10 10{\p0}", "SynthSeries", "ep01") is True
    assert s17.inspect_event_vector(r"{\pos(100,100)}Zwykły szyld", "SynthSeries", "ep01") is False
    s17.add_sign(r"{\pos(200,140)}Sala Uczonych", "SynthSeries", "ep01", en_hint="Hall of Scholars")
    s17.add_sign(r"{}{\pos(200,140)}Tablica Ogłoszeń", "SynthSeries", "ep01", en_hint="Notice Board")
    s17.finalize_sign_stress()
    res17 = s17.to_dict()
    assert res17["synth_vector_missed"] == 0
    assert res17["corpus_vectors_detected"] == 2
    assert res17["corpus_vectors_escaped_spaced_p"] == 0
    assert res17["empty_brace_prefix_hits"] == 1
    assert res17["sign_idempotence_failures"] == 0
    assert res17["sign_tag_corruptions"] == 0

    # S18
    prod_root = tmp_path / "prod"
    _build_synthetic_prod_episode(prod_root)
    bibles = ctp._load_all_local_bibles(tmp_path / "empty_bibles")
    prod_eps = ctp._load_production_episodes(prod_root, bibles)
    res18 = ctp.run_probe_s18_telemetry_replay(prod_eps, {})
    assert res18["episodes_replayed"] == 1
    assert res18["totals"]["glossary_degradations"] == 0
    assert res18["totals"]["verified_gender_mismatches_escalated"] == res18["totals"]["verified_gender_mismatches_total"]
    assert res18["totals"]["cap_fp"] == 0
    assert res18["episodes"][0]["style_sign_to_dlg"] == 1  # line #4 flipped from historical is_sign=True -> DIALOGUE


@pytest.mark.unit
def test_phase_s_end_to_end_cli_readonly_and_zero_network(tmp_path: Path, monkeypatch):
    # Guard against any HTTP/network call
    def _forbid_network(*args, **kwargs):
        raise AssertionError("Network resolver must never be invoked during offline Phase S probes!")

    monkeypatch.setattr(md.ExternalGenderResolver, "resolve_character_gender", staticmethod(_forbid_network))
    prev_cb_before = md.ExternalGenderResolver._CIRCUIT_OPEN

    # Build synthetic corpus index + EN/PL ASS + production triple + bible + canon
    corpus_dir = tmp_path / "corpus_files"
    en_sub = _write_ass(
        corpus_dir / "ep01.en.ass",
        [
            (1000, 3000, "Main", "HeroAlpha", "We met the Seven Great Mages."),
            (3200, 5000, "Main", "HeroAlpha", "Are you staying in the county?"),
            (5500, 7500, "Sign", "Sign", r"{\pos(200,150)}Grand Gate"),
        ],
    )
    pl_sub = _write_ass(
        corpus_dir / "ep01.pl.ass",
        [
            (1000, 3000, "Main", "HeroAlpha", "Spotkaliśmy się z Siedmioma Wielkimi Magami."),
            (3200, 5000, "Main", "HeroAlpha", "Zostajesz w powiecie?"),
            (5500, 7500, "Sign", "Sign", r"{\pos(200,150)}Wielka Brama"),
        ],
    )
    index_path = tmp_path / "corpus_index.jsonl"
    index_path.write_text(
        json.dumps({
            "episode_id": "synth_ep01",
            "series_folder": "SynthSeries",
            "ext_pl_path": str(pl_sub),
            "ext_en_path": str(en_sub),
        }, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )

    prod_root = tmp_path / "prod"
    _build_synthetic_prod_episode(prod_root)
    bibles_dir = tmp_path / "bibles"
    bible_path = _build_synthetic_bible(bibles_dir)
    canon_dir = tmp_path / "canon"
    canon_dir.mkdir(parents=True, exist_ok=True)
    canon_file = canon_dir / "synth_canon.json"
    canon_file.write_text(json.dumps({"glossary": {"Seven Great Mages": "Siedmiu Wielkich Magów"}}, ensure_ascii=False), encoding="utf-8")

    # Record SHA-256 hashes of all input files to prove strictly read-only execution
    tracked_inputs = [index_path, en_sub, pl_sub, bible_path, canon_file] + sorted(prod_root.rglob("*"))
    before_hashes = {
        p: hashlib.sha256(p.read_bytes()).hexdigest()
        for p in tracked_inputs
        if p.is_file()
    }

    out_dir = tmp_path / "out"
    rc = ctp.main([
        "--index", str(index_path),
        "--extracted-dir", str(tmp_path / "extracted_empty"),
        "--corpus-dir", str(prod_root),
        "--bibles-dir", str(bibles_dir),
        "--canon-dir", str(canon_dir),
        "--out-dir", str(out_dir),
        "--probes", "all",
    ])
    assert rc == 0
    assert md.ExternalGenderResolver._CIRCUIT_OPEN == prev_cb_before

    # Verify JSON & Markdown outputs exist and cover S9-S18 + Phase B3
    json_out = out_dir / "sondy_9_18_findings.json"
    md_out = out_dir / "raport_sond_9_18.md"
    assert json_out.is_file() and md_out.is_file()

    data = json.loads(json_out.read_text(encoding="utf-8"))
    assert data["summary"]["api_cost_pln"] == 0.0
    assert data["summary"]["corpus_episodes_pl"] == 1
    assert data["summary"]["production_episodes"] == 1
    assert data["summary"]["local_bibles_loaded"] == 1
    for pid in [f"S{i}" for i in range(9, 19)]:
        assert pid in data["probes"] and not data["probes"][pid].get("skipped")

    md_text = md_out.read_text(encoding="utf-8")
    for heading in ("## S9", "## S10", "## S11", "## S12", "## S13", "## S14", "## S15", "## S16", "## S17", "## S18", "Fazę B3"):
        assert heading in md_text

    # Strict read-only invariant: every single input file is byte-for-byte unchanged
    for p, digest in before_hashes.items():
        assert hashlib.sha256(p.read_bytes()).hexdigest() == digest, f"Input file mutated during read-only run: {p}"

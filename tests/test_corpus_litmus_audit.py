# -*- coding: utf-8 -*-
r"""
Deterministic unit tests for tools/corpus_litmus_audit.py (Phase A2 / P20).
100% Z1-pure, 0.00 PLN, synthetic tmp_path fixtures only (no E:\ access).
"""

from __future__ import annotations

import json
from pathlib import Path
import sys

import pysubs2

_TOOLS_DIR = str(Path(__file__).resolve().parent.parent / "tools")
if _TOOLS_DIR not in sys.path:
    sys.path.insert(0, _TOOLS_DIR)

import corpus_litmus_audit as cla
import series_memory as sm


def _write_ass(
    path: Path,
    events: list[tuple[int, int, str, str, str]],
) -> Path:
    subs = pysubs2.SSAFile()
    align_top = getattr(pysubs2, "Alignment", None)
    top_val = align_top.TOP_CENTER if align_top is not None else 8
    subs.styles["Sign"] = pysubs2.SSAStyle(alignment=top_val)
    subs.styles["OP"] = pysubs2.SSAStyle(alignment=top_val)
    for start_ms, end_ms, style, actor, text in events:
        subs.append(pysubs2.SSAEvent(start=start_ms, end=end_ms, style=style, name=actor, text=text))
    path.parent.mkdir(parents=True, exist_ok=True)
    subs.save(str(path), encoding="utf-8")
    return path


def test_litmus_mutator_probe_captures_mutations_and_idempotence():
    """Verifies isolated probe behavior over all 10 mutators, top_diff_patterns, and idempotence checks."""
    trackers = [
        cla.MutatorProbeTracker(order, m_id, fn, orig_fn, prefilter, max_examples=25)
        for order, m_id, fn, orig_fn, prefilter in cla._get_mutator_specs()
    ]
    by_id = {tr.mutator_id: tr for tr in trackers}

    synthetic_lines = [
        ("SeriaAlfa", "ep01", "Idziemy do miasto KrainaBeta jeszcze dziś."),
        ("SeriaBeta", "ep01", "Wracamy do miasto KrainaBeta przed zmrokiem."),
        ("SeriaAlfa", "ep01", "Nie mam czas na takie rozmowy."),
        ("SeriaAlfa", "ep01", "Od mnie niczego więcej nie usłyszysz."),
        ("SeriaGamma", "ep02", "Z mojego powodu wszyscy tutaj ucierpieli."),
        ("SeriaAlfa", "ep01", "Już przychodzę, tylko zamknę drzwi!"),
        ("SeriaAlfa", "ep01", "Kamień spada w dół do wąwozu."),
        ("SeriaAlfa", "ep01", "Zamek Zamek KrainaBeta stoi od wieków."),
        ("SeriaAlfa", "ep01", "Widziałem Bohater'a w lesie."),
        ("SeriaAlfa", "ep01", "Pójdziemy w butach, czy bez?"),
        ("SeriaAlfa", "ep01", "To jest zwykłe zdanie bez błędów."),
    ]
    for series, ep_id, line in synthetic_lines:
        for tr in trackers:
            tr.check_line(line, series, ep_id)

    assert by_id["sanitize_toponymic_preposition_governance"].mutated_lines_count == 2
    assert by_id["sanitize_toponymic_preposition_governance"].affected_series == {"SeriaAlfa", "SeriaBeta"}
    assert by_id["sanitize_toponymic_preposition_governance"].diff_patterns[("miasto", "miasta")] == 2
    assert by_id["sanitize_genitive_of_negation"].mutated_lines_count == 1
    assert by_id["sanitize_genitive_of_negation"].diff_patterns[("czas", "czasu")] == 1
    assert by_id["sanitize_lexical_text"].mutated_lines_count >= 1
    assert by_id["sanitize_pronominal_somatic_possession"].mutated_lines_count == 1
    assert by_id["sanitize_deictic_motion_vector"].mutated_lines_count == 1
    assert by_id["sanitize_sensory_pleonasm"].mutated_lines_count == 1
    assert by_id["sanitize_toponymic_pleonasms_and_stuttering"].mutated_lines_count == 1
    assert by_id["clean_fake_name_apostrophes"].mutated_lines_count == 1
    assert by_id["clean_fake_name_apostrophes"].diff_patterns[("Bohater'a", "Bohatera")] == 1
    assert by_id["strip_binary_alt_comma_before_czy"].mutated_lines_count == 1
    assert by_id["strip_binary_alt_comma_before_czy"].diff_patterns[("butach,", "butach")] == 1

    # Non-idempotent custom mutator check
    def _unstable(text: str) -> str:
        return text + "!" if "test" in text else text

    unstable_tr = cla.MutatorProbeTracker(99, "unstable_test", _unstable, _unstable, lambda _: True)
    unstable_tr.check_line("To jest test.", "SeriaTest", "ep99")
    res = unstable_tr.to_dict(10)
    assert res["mutated_lines_count"] == 1
    assert res["idempotence_failures"] == 1
    assert res["idempotence_failure_examples"][0]["after_1"] == "To jest test.!"
    assert res["idempotence_failure_examples"][0]["after_2"] == "To jest test.!!"


def test_litmus_prefilters_match_raw_mutators_on_edge_cases():
    """Ensures fast prefilters yield 100% identical results to raw series_memory mutators."""
    edge_lines = [
        r"Uważaj!\Nz przed domu widać bramę.",
        r"To\Nouji!",
        r"Z miasta nie uciekniesz.",
        "Nie mam wcale teraz czasu ani czas na to.",
        "Nie mam czas, ale mam plan.",
        r"Pójdziemy?\NChyba tak, czy nie?",
        "Kamień spada w dół prosto na plac.",
        "Zamek Zamek Alfa stoi w dolinie.",
        "Widziałem Bohater'a wczoraj.",
        r"{\i1}Dla mię to żaden kłopot.{\i0}",
        "Zwykłe zdanie bez żadnych wzorców mutacji.",
    ]
    specs = cla._get_mutator_specs()
    for line in edge_lines:
        for _, m_id, fn, _, prefilter in specs:
            raw_out = fn(line)
            fast_out = fn(line) if prefilter(line) else line
            assert fast_out == raw_out, f"Prefilter mismatch for {m_id} on {line!r}"


def test_litmus_declension_pathology_detector_flags_corrupt_cases():
    """Verifies detection of SOFT_CONSONANT_ORTHO_CORRUPTION, DOUBLE_VOWEL_COLLISION, APOSTROPHE_ARTIFACT, FOREIGN_GLYPH, EMPTY_OR_TRUNCATED, and INVARIABLE."""
    # 1. Synthetic corrupt declension dictionaries
    corrupt_soft = {
        "M": "PostacAlfa", "D": "Postaća", "C": "Postaćowi", "B": "Postaća",
        "N": "Postaćem", "Ms": "Postaćie", "W": "Postaćie",
    }
    codes_soft = {c for c, _ in cla.detect_declension_pathologies("PostacAlfa", corrupt_soft, "MALE")}
    assert "SOFT_CONSONANT_ORTHO_CORRUPTION" in codes_soft

    corrupt_double_vowel = {
        "M": "HeroKuro", "D": "HeroKuroo", "C": "HeroKuroowi", "B": "HeroKuroo",
        "N": "HeroKuroem", "Ms": "HeroKuro", "W": "HeroKuro",
    }
    codes_dv = {c for c, _ in cla.detect_declension_pathologies("HeroKuro", corrupt_double_vowel, "MALE")}
    assert "DOUBLE_VOWEL_COLLISION" in codes_dv

    corrupt_apo = {
        "M": "SpeakerBeta", "D": "SpeakerBeta'a", "C": "SpeakerBeta'owi", "B": "SpeakerBeta'a",
        "N": "SpeakerBeta'em", "Ms": "SpeakerBeta'cie", "W": "SpeakerBeta",
    }
    codes_apo = {c for c, _ in cla.detect_declension_pathologies("SpeakerBeta", corrupt_apo, "MALE")}
    assert "APOSTROPHE_ARTIFACT" in codes_apo

    corrupt_glyph = {
        "M": "BohaterAlfa", "D": "BohaterAlfaø", "C": "BohaterAlfaowi", "B": "BohaterAlfaa",
        "N": "BohaterAlfaem", "Ms": "BohaterAlfe", "W": "BohaterAlfa",
    }
    codes_glyph = {c for c, _ in cla.detect_declension_pathologies("BohaterAlfa", corrupt_glyph, "MALE")}
    assert "FOREIGN_GLYPH_OR_NON_PL_CHAR" in codes_glyph
    assert "DOUBLE_VOWEL_COLLISION" in codes_glyph

    corrupt_trunc = {
        "M": "PostacBardzoDluga", "D": "Po", "C": "", "B": "PostacBardzoDluga",
        "N": "PostacBardzoDluga", "Ms": "PostacBardzoDluga", "W": "PostacBardzoDluga",
    }
    codes_trunc = {c for c, _ in cla.detect_declension_pathologies("PostacBardzoDluga", corrupt_trunc, "MALE")}
    assert "EMPTY_OR_TRUNCATED_CASE" in codes_trunc

    # 2. Valid Polish -ia -> -ii must NOT false-trigger DOUBLE_VOWEL_COLLISION
    valid_fem_ia = sm.generate_polish_name_declension("EntityLoria", gender="FEMALE")
    codes_valid = {c for c, _ in cla.detect_declension_pathologies("EntityLoria", valid_fem_ia, "FEMALE")}
    assert "DOUBLE_VOWEL_COLLISION" not in codes_valid

    # 3. Live generate_polish_name_declension probes for real pathologies in series_memory.py
    live_soft = sm.generate_polish_name_declension("MaleHeroś", gender="MALE")
    assert any(c == "SOFT_CONSONANT_ORTHO_CORRUPTION" for c, _ in cla.detect_declension_pathologies("MaleHeroś", live_soft, "MALE"))

    # Synthetic declension dicts verify pathology detectors independently of fixed B2-2 generator
    synth_apo = {
        "M": "HeroBramte", "D": "HeroBramte", "C": "HeroBramte",
        "B": "HeroBramte", "N": "HeroBramte", "Ms": "HeroBramte'cie", "W": "HeroBramte",
    }
    assert any(c == "APOSTROPHE_ARTIFACT" for c, _ in cla.detect_declension_pathologies("HeroBramte", synth_apo, "MALE"))

    synth_inv = {
        "M": "FemaleHeroKasne", "D": "FemaleHeroKasny", "C": "FemaleHeroKasnie",
        "B": "FemaleHeroKasnę", "N": "FemaleHeroKasną", "Ms": "FemaleHeroKasnie", "W": "FemaleHeroKasno",
    }
    assert any(c == "UNEXPECTED_DECLENSION_OF_INVARIABLE" for c, _ in cla.detect_declension_pathologies("FemaleHeroKasne", synth_inv, "FEMALE"))


def test_litmus_actor_normalization_filters_technical_and_non_name_tags():
    """Verifies Probe 2 actor normalization over mode qualifiers, technical stops, and 1-2 word capitalized rule."""
    assert cla.normalize_actor_name_for_declension("HeroAlfa (FB)") == "HeroAlfa"
    assert cla.normalize_actor_name_for_declension("FB/HeroAlfa") == "HeroAlfa"
    assert cla.normalize_actor_name_for_declension("HeroAlfa/O") == "HeroAlfa"
    assert cla.normalize_actor_name_for_declension("PostacAlfa PostacBeta (off)") == "PostacAlfa PostacBeta"
    assert cla.normalize_actor_name_for_declension("Sign") is None
    assert cla.normalize_actor_name_for_declension("Narrator") is None
    assert cla.normalize_actor_name_for_declension("offscreen") is None
    assert cla.normalize_actor_name_for_declension("Soldier 1") is None
    assert cla.normalize_actor_name_for_declension("HeroAlfa and HeroBeta") is None
    assert cla.normalize_actor_name_for_declension("HeroAlfa & HeroBeta") is None
    assert cla.normalize_actor_name_for_declension("HeroAlfa/HeroBeta") is None
    assert cla.normalize_actor_name_for_declension("HeroAlfa PostacBeta PostacGamma") is None


def test_litmus_en_pl_pair_probes_evaluate_number_drop_and_sign_truncation(tmp_path: Path):
    """Verifies Probe 3 checks on EN-PL pairs (IoU >= 0.70 filter, number drop, sign truncation, multi-actor taxonomy)."""
    en_path = _write_ass(
        tmp_path / "ep01.en.ass",
        [
            # Pair 1: exact overlap (IoU = 1.0), EN >=10 dropped & colloquial PL word present
            (1000, 3000, "Default", "HeroAlfa and HeroBeta", "That costs 250 yen right now!"),
            # Pair 2: exact overlap (IoU = 1.0), EN >=10 properly preserved via Polish numeral word
            (3500, 5500, "Default", "HeroAlfa & HeroGamma", "There are 300 knights ahead."),
            # Pair 3: low IoU (1000..3000 vs 2000..4000 => IoU = 1000/3000 = 0.333 < 0.70) -> MUST NOT trigger
            (6000, 8000, "Default", "HeroAlfa+HeroDelta", "Wait 999 seconds before entering."),
            # Sign pair 1: long sign >= 60c, exact overlap, PL < 30%
            (
                10000, 14000, "Sign", "Sign",
                "ROYAL ACADEMY OF ANCIENT ARTS GRAND ENTRANCE CEREMONY HALL NO. 4",
            ),
            # Multi-actor Name patterns in dialogue events (ASS-safe delimiters)
            (15000, 17000, "Default", "HeroAlfa x HeroBeta", "Yes, we are ready."),
            (20000, 22000, "Default", "HeroAlfa/HeroBeta/I", "(Thinking together.)"),
        ],
    )
    pl_path = _write_ass(
        tmp_path / "ep01.pl.ass",
        [
            (1000, 3000, "Default", "HeroAlfa and HeroBeta", "Kosztuje naprawdę sporo!"),
            (3500, 5500, "Default", "HeroAlfa & HeroGamma", "Tam jest trzysta rycerzy."),
            (6900, 8900, "Default", "HeroAlfa+HeroDelta", "Poczekaj chwilę przed wejściem."),
            (10000, 14000, "Sign", "Sign", "Wielka Aula."),
            (15000, 17000, "Default", "HeroAlfa x HeroBeta", "Tak, jesteśmy gotowi."),
            (20000, 22000, "Default", "HeroAlfa/HeroBeta/I", "(Myślimy razem.)"),
        ],
    )
    # Note shifted event 6000..8000 vs 6900..8900 -> start diff 900 > tol_ms(500);
    # Test also overlapping pair within tol_ms=400 whose IoU < 0.70 (10000..13000 vs 10400..11200)
    # Let's add it cleanly by editing the subtitle set via a second pair event:
    en_subs = pysubs2.load(str(en_path), encoding="utf-8")
    pl_subs = pysubs2.load(str(pl_path), encoding="utf-8")
    en_subs.append(pysubs2.SSAEvent(start=25000, end=27000, style="Default", name="HeroAlfa", text="Keep all 850 coins safe."))
    pl_subs.append(pysubs2.SSAEvent(start=25400, end=26800, style="Default", name="HeroAlfa", text="Zachowaj wszystkie monety."))
    # IoU for 25000..27000 vs 25400..26800 is 1400 / 2000 = 0.70; let's make it 25400..26500 -> 1100/2000 = 0.55 < 0.70!
    pl_subs.events[-1].end = 26500
    en_subs.save(str(en_path), encoding="utf-8")
    pl_subs.save(str(pl_path), encoding="utf-8")

    idx_path = tmp_path / "corpus_index.jsonl"
    idx_path.write_text(
        json.dumps({
            "record_key": "ep01",
            "series_folder": "SeriaTestowaAlfa",
            "episode_id": "ep01",
            "ext_pl_path": str(pl_path),
            "ext_en_path": str(en_path),
        }) + "\n",
        encoding="utf-8",
    )

    out_dir = tmp_path / "out"
    findings = cla.run_litmus_audit(
        index_path=idx_path,
        out_dir=out_dir,
        min_actor_freq=1,
        min_iou=0.70,
    )

    p3 = findings["probe_3_gate_en_pl"]
    nd = p3["LITMUS_DIALOGUE_NUMBER_DROPPED"]
    assert nd["hits_count"] == 1  # only "250"; "300"->"trzysta" ignored, "999"/"850" < 0.70 IoU skipped
    assert [x["number"] for x in nd["top_30_en_numbers"]] == ["250"]
    assert "sporo" in {x["word"] for x in nd["top_30_pl_words"]}

    st = p3["LITMUS_SIGN_OVER_TRUNCATION"]
    assert st["total_long_sign_pairs_checked"] == 1
    assert st["hits_count"] == 1
    assert st["examples"][0]["pl"] == "Wielka Aula."

    multi = p3["LITMUS_UNHANDLED_MULTI_ACTOR_PATTERNS"]
    pat_map = {p["pattern"]: p for p in multi["patterns"]}
    assert "WORD_JOINER_AND_I" in pat_map and pat_map["WORD_JOINER_AND_I"]["handled_by_sm_delim"] is True
    assert "WORD_JOINER_X_VS" in pat_map and pat_map["WORD_JOINER_X_VS"]["handled_by_sm_delim"] is False
    assert "SLASH_MULTI_WITH_MODE" in pat_map and pat_map["SLASH_MULTI_WITH_MODE"]["handled_by_sm_delim"] is True
    assert "AMPERSAND_JOINER" in pat_map and pat_map["AMPERSAND_JOINER"]["handled_by_sm_delim"] is True
    assert "PLUS_JOINER" in pat_map and pat_map["PLUS_JOINER"]["handled_by_sm_delim"] is True

    # Direct taxonomy checks for comma-delimited & parenthetical patterns
    assert cla.classify_multi_actor_tag("HeroAlfa, HeroBeta, HeroGamma") == ("COMMA_3PLUS", False)
    assert cla.classify_multi_actor_tag("HeroAlfa, HeroBeta") == ("COMMA_2PART", False)
    assert cla.classify_multi_actor_tag("Main (HeroAlfa, HeroBeta)") == ("PAREN_MULTI", False)
    assert cla.classify_multi_actor_tag("Main (HeroAlfa & HeroBeta)") == ("PAREN_MULTI", False)
    assert cla.classify_multi_actor_tag("HeroAlfa (off/fb)") is None


def test_litmus_cli_generates_json_and_markdown_reports(tmp_path: Path):
    """End-to-end CLI run verifying litmus_findings.json and raport_papierek_lakmusowy_e.md generation."""
    ex_dir = tmp_path / "extracted"
    ex_dir.mkdir(parents=True)

    en1 = _write_ass(
        ex_dir / "ep1.en.ass",
        [
            (1000, 3000, "Default", "MaleHeroś (FB)", "We have 400 silver coins here."),
            (3200, 5200, "Default", "Sign", "Plain English sign test line."),
        ],
    )
    pl1 = _write_ass(
        tmp_path / "ep1.pl.ass",
        [
            (1000, 3000, "Default", "MaleHeroś (FB)", "Nie mam czas na spory, mam sporo monet."),
            (3100, 3900, "Default", "MaleHeroś", "Idę do miasto KrainaBeta."),
            (4000, 4800, "Default", "FB/MaleHeroś", "Pójdziemy razem, czy nie?"),
            # Must be filtered by StyleMatrixReport / is_ass_vector_drawing:
            (5000, 7000, "Sign", "Sign", "SZYLD EKRANOWY"),
            (7100, 8100, "OP", "OP", "Opening song line"),
            (8200, 9000, "Default", "Main", r"{\p1}m 0 0 l 50 0 50 50{\p0}"),
        ],
    )
    # 3 occurrences of MaleHeroś -> passes min_actor_freq=3; Sign/Main/OP filtered out
    (ex_dir / "extract_state.jsonl").write_text(
        json.dumps({"record_key": "ep1_key", "status": "ok", "pl_path": str(pl1), "en_path": str(en1)}) + "\n",
        encoding="utf-8",
    )
    idx_path = tmp_path / "corpus_index.jsonl"
    idx_path.write_text(
        json.dumps({
            "record_key": "ep1_key",
            "series_folder": "SeriaTestowaAlfa",
            "episode_id": "ep01",
            "ext_pl_path": str(pl1),
            "ext_en_path": None,
        }) + "\n",
        encoding="utf-8",
    )

    out_dir = tmp_path / "out_reports"
    rc = cla.main([
        "--index", str(idx_path),
        "--extracted-dir", str(ex_dir),
        "--out-dir", str(out_dir),
        "--limit-episodes", "0",
    ])
    assert rc == 0

    json_file = out_dir / "litmus_findings.json"
    md_file = out_dir / "raport_papierek_lakmusowy_e.md"
    assert json_file.exists()
    assert md_file.exists()

    payload = json.loads(json_file.read_text(encoding="utf-8"))
    assert payload["summary"]["episodes_pl"] == 1
    assert payload["summary"]["episodes_en_pl_pairs"] == 1
    assert payload["summary"]["dialogue_lines_pl"] == 3
    assert payload["summary"]["unique_actor_names_declined"] == 1
    assert len(payload["probe_1_mutators"]["mutators"]) == 10
    assert payload["probe_2_declension"]["pathologies"]["SOFT_CONSONANT_ORTHO_CORRUPTION"]["count"] == 1
    assert payload["probe_3_gate_en_pl"]["LITMUS_DIALOGUE_NUMBER_DROPPED"]["hits_count"] == 1
    assert len(payload["phase_b2_prioritization"]) >= 1

    md_text = md_file.read_text(encoding="utf-8")
    assert "## 1. Sonda 1" in md_text
    assert "## 2. Sonda 2" in md_text
    assert "## 3. Sonda 3" in md_text
    assert "## 4. Automatyczna Priorytetyzacja na Fazę B2" in md_text
    assert "sanitize_genitive_of_negation" in md_text
    assert "SOFT_CONSONANT_ORTHO_CORRUPTION" in md_text
    assert "LITMUS_DIALOGUE_NUMBER_DROPPED" in md_text


def test_litmus_probe5_avt_linter_fixed_replacements_and_hygiene(tmp_path: Path):
    """Verifies Probe 5: block-compiled AVTLinter.FIXED_REPLACEMENTS, Phase 7 hygiene, and 4 standalone mutators."""
    probe_fr = cla.AvtLinterFixedReplacementsProbe(chunk_size=26, max_examples_per_rule=10)
    probe_fr.check_line("To nie robi żadnego sensu.", "SeriaTestP5", "ep01")
    probe_fr.check_line("Jesteś patetyczny.", "SeriaTestP5", "ep01")
    probe_fr.check_line("Jestem w porządku.", "SeriaTestP5", "ep01")
    probe_fr.check_line("Wielki Chagan przybył.", "SeriaTestP5", "ep01")
    fr_out = probe_fr.to_dict(total_dialogue_lines=10)
    assert fr_out["total_rules"] >= 350
    assert fr_out["active_rules_count"] >= 2
    assert fr_out["total_mutated_events"] >= 3
    assert any(r["top_diff_patterns"] for r in fr_out["top_40_rules"])

    # Verify block alternation engine matches running every rule individually (0 misses)
    import re
    direct_hits = set()
    test_lines = ["Jesteś patetyczny.", "Jestem w porządku.", "Co masz na myśli?", "Wielki Chagan przybył."]
    probe_cmp = cla.AvtLinterFixedReplacementsProbe(chunk_size=26)
    for tl in test_lines:
        probe_cmp.check_line(tl, "S1", "ep1")
    for idx, item in enumerate(cla.avt_linter.AVTLinter.FIXED_REPLACEMENTS):
        c_pat = re.compile(item[0])
        for tl in test_lines:
            if c_pat.sub(item[1], tl) != tl:
                direct_hits.add(idx)
    assert direct_hits == set(probe_cmp.counts.keys())

    ex_dir = tmp_path / "ext"
    ex_dir.mkdir()
    pl1 = _write_ass(
        tmp_path / "p5.pl.ass",
        [
            (1000, 3000, "Default", "AktorP5", "Jesteś patetyczny. Jestem w porządku."),
            (3100, 5000, "Default", "AktorP5", "To ty jesteście naprawdę dziwni."),
            (5100, 7000, "Default", "AktorP5", "Cześć, Bramtzie! Nie jestem sam ."),
        ],
    )
    (ex_dir / "extract_state.jsonl").write_text(
        json.dumps({"record_key": "k_p5", "status": "ok", "pl_path": str(pl1), "en_path": None}) + "\n",
        encoding="utf-8",
    )
    idx_path = tmp_path / "idx_p5.jsonl"
    idx_path.write_text(
        json.dumps({"record_key": "k_p5", "series_folder": "SeriaP5", "episode_id": "ep01", "ext_pl_path": str(pl1)}) + "\n",
        encoding="utf-8",
    )
    out_dir = tmp_path / "out_p5"
    findings = cla.run_litmus_audit(idx_path, out_dir, extracted_dir=ex_dir, probes="5")
    p5 = findings["probe_5_avt_linter"]
    assert p5["skipped"] is False
    assert p5["fixed_replacements"]["total_mutated_events"] >= 1
    assert p5["phase_7_hygiene"]["mutated_lines_count"] >= 1
    assert len(p5["phase_7_hygiene"]["top_25_fix_labels"]) >= 1
    sm_by_id = {m["id"]: m for m in p5["standalone_mutators"]}
    assert set(sm_by_id.keys()) == {
        "strip_false_ablative_instrumental",
        "strip_false_feminine_instrumental",
        "fix_masculine_vocative_tz",
        "fix_hybrid_ty_jestescie",
    }
    assert sm_by_id["fix_hybrid_ty_jestescie"]["mutated_lines_count"] == 1
    assert sm_by_id["fix_masculine_vocative_tz"]["mutated_lines_count"] == 1
    assert any(it["lock_status"] == "Z16_LOCKED" for it in findings["phase_b2_prioritization"])


def test_litmus_probe6_translator_postprocessors_and_sign_pipeline(tmp_path: Path):
    """Verifies Probe 6a (4 translator.py post-processors) and Probe 6b (unique signs pipeline + 5 error detectors)."""
    # Unit verification of all 5 sign error detectors
    e1 = cla._detect_sign_pipeline_errors("PIERWSZE DRUGIE TRZECIE", r"PIERWSZE\NDRUGIE\NTRZECIE", r"PIERWSZE\NDRUGIE\NTRZECIE")
    assert "SIGN_VERTICAL_COLUMN" in e1
    e2 = cla._detect_sign_pipeline_errors("Alfa-Beta", r"Alfa -\NBeta", r"Alfa -\NBeta")
    assert "SIGN_HYPHEN_BROKEN_TO_DASH" in e2
    e3 = cla._detect_sign_pipeline_errors(r"{\pos(10,20)}Tekst", "Tekst", "Tekst")
    assert "SIGN_TAG_CORRUPTION" in e3
    e4 = cla._detect_sign_pipeline_errors("Oryginał", "Zmieniony tekst", "Zmieniony tekst")
    assert "SIGN_TEXT_MUTATION" in e4
    e5 = cla._detect_sign_pipeline_errors("Szyld", "Szyld", "InnySzyld")
    assert "SIGN_IDEMPOTENCE_FAILURE" in e5

    ex_dir = tmp_path / "ext"
    ex_dir.mkdir()
    pl1 = _write_ass(
        tmp_path / "p6.pl.ass",
        [
            (1000, 3000, "Default", "AktorP6", "Rozmowa z Aktorem-kuna."),
            (3100, 4500, "Default", "AktorP6", "Cześć \u0430ktorze."),
            (4600, 6000, "Default", "AktorP6", r"Cześć {\}i1mowa{\}i0!"),
            (6100, 7500, "Default", "AktorP6", "- Pojedyncza linia dialogu."),
            # Signs: two duplicates -> 1 unique sign (total_sign_occurrences=2); vector/OP must be excluded
            (8000, 9500, "Sign", "Sign", r"{\pos(100,200)}(Napis testowy)"),
            (9600, 11000, "Sign", "Sign", r"{\pos(100,200)}(Napis testowy)"),
            (11100, 12000, "Sign", "Sign", r"{\pos(50,50)}Zwykły szyld"),
            (12100, 13000, "OP", "OP", "Tekst piosenki"),
            (13100, 14000, "Default", "Main", r"{\p1}m 0 0 l 20 0 20 20{\p0}"),
        ],
    )
    (ex_dir / "extract_state.jsonl").write_text(
        json.dumps({"record_key": "k_p6", "status": "ok", "pl_path": str(pl1), "en_path": None}) + "\n",
        encoding="utf-8",
    )
    idx_path = tmp_path / "idx_p6.jsonl"
    idx_path.write_text(
        json.dumps({"record_key": "k_p6", "series_folder": "SeriaP6", "episode_id": "ep01", "ext_pl_path": str(pl1)}) + "\n",
        encoding="utf-8",
    )
    findings = cla.run_litmus_audit(idx_path, tmp_path / "out_p6", extracted_dir=ex_dir, probes="6")
    p6 = findings["probe_6_translator_and_signs"]
    assert p6["skipped"] is False
    pp_map = {m["id"]: m for m in p6["translator_postprocessors"]}
    assert pp_map["_strip_inflected_jp_honorifics"]["mutated_lines_count"] == 1
    assert pp_map["_normalize_cyrillic_homoglyphs_in_latin"]["mutated_lines_count"] == 1
    assert pp_map["sanitize_sub_text"]["mutated_lines_count"] >= 1
    assert pp_map["clean_orphaned_dialogue_dashes"]["mutated_lines_count"] >= 1
    assert cla.tr.clean_orphaned_dialogue_dashes("- Pojedyncza linia dialogu.") == "Pojedyncza linia dialogu."

    sp = p6["sign_pipeline"]
    assert sp["total_sign_occurrences"] == 3
    assert sp["unique_signs_evaluated"] == 2
    assert sp["error_classes"]["SIGN_TEXT_MUTATION"]["unique_signs_count"] >= 1


def test_litmus_probe7_gate_all_detectors_and_morph_blindspots(tmp_path: Path):
    """Verifies Probe 7a (all 10 single-line detectors) and Probe 7b (lam, -cie, and T-V signals)."""
    ex_dir = tmp_path / "ext"
    ex_dir.mkdir()
    pl1 = _write_ass(
        tmp_path / "p7.pl.ass",
        [
            (1000, 2000, "Default", "A", "To jest i1tajny kod."),
            (2100, 3000, "Default", "A", r"Zły ukośnik \tutaj jest."),
            (3100, 4000, "Default", "A", r"{\an8(1}Tekst i ((uwaga)) tutaj."),
            (4100, 5000, "Default", "A", "To ma <i>tag html</i> w sobie."),
            (5100, 6000, "Default", "A", "Znak kontrolny \x07 tutaj."),
            (6100, 7000, "Default", "A", "Cześć, Rozmówco-chan!"),
            (7100, 8000, "Default", "A", "Chwileczkę.. to dziwne...."),
            (8100, 9000, "Default", "A", r"Poszedł i\Nzostał sam."),
            (9100, 10000, "Default", "A", r"Podwójna\N\Nlinia w środku."),
            (10100, 11000, "Default", "A", "Pani Królowa przybyła tutaj."),
            # Probe 7b: MORPH_UNLISTED_NON_VERB_LAM (Zwołam -> flagged; Poszłam -> valid past, ignored)
            (11100, 12000, "Default", "A", "Zwołam radę! Poszłam już wcześniej."),
            # Probe 7b: -cie blindspots + T-V signals (macie 1 bare + 3 prep, wejście 1 bare + 3 prep)
            (12100, 13000, "Default", "A", "Macie czas? Widzę tam wejście!"),
            (13100, 14000, "Default", "A", "Leżał na macie po wejście i znowu na macie bez wejście."),
            (14100, 15000, "Default", "A", "Stałem na macie przy wejście i mówiłem panu, że ty wiesz."),
        ],
    )
    (ex_dir / "extract_state.jsonl").write_text(
        json.dumps({"record_key": "k_p7", "status": "ok", "pl_path": str(pl1), "en_path": None}) + "\n",
        encoding="utf-8",
    )
    idx_path = tmp_path / "idx_p7.jsonl"
    idx_path.write_text(
        json.dumps({"record_key": "k_p7", "series_folder": "SeriaP7", "episode_id": "ep01", "ext_pl_path": str(pl1)}) + "\n",
        encoding="utf-8",
    )
    findings = cla.run_litmus_audit(idx_path, tmp_path / "out_p7", extracted_dir=ex_dir, probes="7")
    p7 = findings["probe_7_gate_full_and_morph"]
    assert p7["skipped"] is False
    dets = p7["single_line_detectors"]
    for det_name in (
        "LITMUS_BROKEN_ASS_TAG",
        "LITMUS_STRAY_BACKSLASH",
        "LITMUS_UNBALANCED_ASS_PARENS",
        "LITMUS_HTML_TAG_LEAK",
        "LITMUS_CONTROL_CHAR_LEAK",
        "LITMUS_HONORIFIC_LEAK",
        "LITMUS_BAD_ELLIPSIS",
        "LITMUS_ORPHAN_LINE_BREAK",
        "LITMUS_DOUBLE_NEWLINE",
        "LITMUS_DOUBLE_OR_BROKEN_TITLE",
    ):
        assert dets[det_name]["hits_count"] >= 1, f"Missing trigger for {det_name}"

    morph = p7["morph_and_register_probes"]
    lam_toks = {t["token"]: t for t in morph["MORPH_UNLISTED_NON_VERB_LAM"]["top_40_tokens"]}
    assert "zwołam" in lam_toks
    assert "poszłam" not in lam_toks

    cie_m2p = {x["token"]: x for x in morph["MORPH_NON_PREPOSITIONAL_CIE_NOUNS"]["top_50_matched_2p_cie"]}
    cie_all = {x["token"]: x for x in morph["MORPH_NON_PREPOSITIONAL_CIE_NOUNS"]["top_50_unlisted_cie_nouns"]}
    assert "macie" in cie_m2p and cie_m2p["macie"]["prep_count"] == 3 and cie_m2p["macie"]["bare_count"] == 1
    assert "wejście" in cie_all and cie_all["wejście"]["prep_count"] == 3 and cie_all["wejście"]["bare_count"] == 1

    tv = morph["GATE_TV_REGISTER_SIGNALS"]
    assert tv["informal_hits_count"] >= 1
    assert tv["formal_hits_count"] >= 1
    assert tv["both_on_same_line_hits"] >= 1


def test_litmus_probe8_scene_discourse_and_extra_sm_mutators(tmp_path: Path):
    """Verifies Probe 8: SD_FALSE_PLURAL_2P_ON_SINGULAR_EN, SD_DUAL_VOICE_FALSE_POSITIVE, and 3 extra sm mutators."""
    ex_dir = tmp_path / "ext"
    ex_dir.mkdir()
    en1 = _write_ass(
        ex_dir / "p8.en.ass",
        [
            (1000, 3000, "Default", "Tomasz", "Did you see that sudden clash?"),
        ],
    )
    pl1 = _write_ass(
        tmp_path / "p8.pl.ass",
        [
            (1000, 3000, "Default", "Tomasz", "Widziałeś to spięcie?"),
            (3100, 4500, "Default", "Tomasz", r"- Pierwsza część.\N- Druga część tego samego mówcy."),
            (4600, 6000, "Default", "Rozmówca", "Poszedłeś tam wczoraj?"),
            (6100, 7500, "Default", "Tomasz", "Tak, poszedłem tam wczoraj."),
            (7600, 9000, "Default", "Tomasz", "Walczy dla Król Demonów."),
            (9100, 10500, "Default", "Rozmówca", "Idę do Tomasz po pracy."),
        ],
    )
    (ex_dir / "extract_state.jsonl").write_text(
        json.dumps({"record_key": "k_p8", "status": "ok", "pl_path": str(pl1), "en_path": str(en1)}) + "\n",
        encoding="utf-8",
    )
    idx_path = tmp_path / "idx_p8.jsonl"
    idx_path.write_text(
        json.dumps({"record_key": "k_p8", "series_folder": "SeriaP8", "episode_id": "ep01", "ext_pl_path": str(pl1)}) + "\n",
        encoding="utf-8",
    )
    findings = cla.run_litmus_audit(idx_path, tmp_path / "out_p8", extracted_dir=ex_dir, probes="8")
    p8 = findings["probe_8_discourse_and_extra_sm"]
    assert p8["skipped"] is False

    sd_fp = p8["SD_FALSE_PLURAL_2P_ON_SINGULAR_EN"]
    assert sd_fp["checked_plain_en_you_pairs"] == 1
    assert sd_fp["hits_count"] == 1
    assert any(x["token"] == "spięcie" for x in sd_fp["top_30_trigger_pl_tokens"])

    dv_fp = p8["SD_DUAL_VOICE_FALSE_POSITIVE"]
    assert dv_fp["false_positive_hits"] == 1

    sm_map = {m["id"]: m for m in p8["series_memory_extra_mutators"]}
    assert sm_map["naturalize_adjacency_rejoinder"]["mutated_lines_count"] == 1
    assert sm_map["sanitize_canon_compound_oblique_cases"]["mutated_lines_count"] == 1
    assert sm_map["fix_undecorated_names"]["mutated_lines_count"] == 1
    assert any(it["lock_status"] == "DEF02_LOCKED" for it in findings["phase_b2_prioritization"])


def test_litmus_probes_selector_and_out_prefix(tmp_path: Path, capsys):
    """Verifies `--probes`, `--out-prefix`, and skipping unselected probes cleanly."""
    import pytest

    ex_dir = tmp_path / "ext"
    ex_dir.mkdir()
    pl1 = _write_ass(
        tmp_path / "sel.pl.ass",
        [
            (1000, 3000, "Default", "Aktor", "To nie robi żadnego sensu.."),
        ],
    )
    (ex_dir / "extract_state.jsonl").write_text(
        json.dumps({"record_key": "k_sel", "status": "ok", "pl_path": str(pl1), "en_path": None}) + "\n",
        encoding="utf-8",
    )
    idx_path = tmp_path / "idx_sel.jsonl"
    idx_path.write_text(
        json.dumps({"record_key": "k_sel", "series_folder": "SeriaSel", "episode_id": "ep01", "ext_pl_path": str(pl1)}) + "\n",
        encoding="utf-8",
    )
    out_dir = tmp_path / "out_sel"
    rc = cla.main([
        "--index", str(idx_path),
        "--extracted-dir", str(ex_dir),
        "--out-dir", str(out_dir),
        "--probes", "5,7",
        "--out-prefix", "a2plus_",
    ])
    assert rc == 0
    capsys.readouterr()

    pref_json = out_dir / "a2plus_litmus_findings.json"
    pref_md = out_dir / "a2plus_raport_papierek_lakmusowy_e.md"
    assert pref_json.exists()
    assert pref_md.exists()
    assert not (out_dir / "litmus_findings.json").exists()
    assert not (out_dir / "raport_papierek_lakmusowy_e.md").exists()

    payload = json.loads(pref_json.read_text(encoding="utf-8"))
    assert payload["config"]["probes"] == [5, 7]
    assert payload["config"]["out_prefix"] == "a2plus_"
    assert payload["probe_1_mutators"]["skipped"] is True
    assert payload["probe_2_declension"]["skipped"] is True
    assert payload["probe_3_gate_en_pl"]["skipped"] is True
    assert payload["probe_5_avt_linter"]["skipped"] is False
    assert payload["probe_6_translator_and_signs"]["skipped"] is True
    assert payload["probe_7_gate_full_and_morph"]["skipped"] is False
    assert payload["probe_8_discourse_and_extra_sm"]["skipped"] is True

    md_text = pref_md.read_text(encoding="utf-8")
    assert "## 5. Sonda 5" in md_text
    assert "## 7. Sonda 7" in md_text

    with pytest.raises(SystemExit):
        cla.main(["--index", str(idx_path), "--probes", "99"])

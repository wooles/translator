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

    live_apo = sm.generate_polish_name_declension("HeroBramte", gender="MALE")
    assert any(c == "APOSTROPHE_ARTIFACT" for c, _ in cla.detect_declension_pathologies("HeroBramte", live_apo, "MALE"))

    live_inv = sm.generate_polish_name_declension("FemaleHeroKasne", gender="FEMALE")
    assert any(c == "UNEXPECTED_DECLENSION_OF_INVARIABLE" for c, _ in cla.detect_declension_pathologies("FemaleHeroKasne", live_inv, "FEMALE"))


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
            (1000, 3000, "Default", "HeroAlfa and HeroBeta", "Kosztuje dokładnie dychę!"),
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
    assert "dychę" in {x["word"] for x in nd["top_30_pl_words"]}

    st = p3["LITMUS_SIGN_OVER_TRUNCATION"]
    assert st["total_long_sign_pairs_checked"] == 1
    assert st["hits_count"] == 1
    assert st["examples"][0]["pl"] == "Wielka Aula."

    multi = p3["LITMUS_UNHANDLED_MULTI_ACTOR_PATTERNS"]
    pat_map = {p["pattern"]: p for p in multi["patterns"]}
    assert "WORD_JOINER_AND_I" in pat_map and pat_map["WORD_JOINER_AND_I"]["handled_by_sm_delim"] is False
    assert "WORD_JOINER_X_VS" in pat_map and pat_map["WORD_JOINER_X_VS"]["handled_by_sm_delim"] is False
    assert "SLASH_MULTI_WITH_MODE" in pat_map and pat_map["SLASH_MULTI_WITH_MODE"]["handled_by_sm_delim"] is False
    assert "AMPERSAND_JOINER" in pat_map and pat_map["AMPERSAND_JOINER"]["handled_by_sm_delim"] is True
    assert "PLUS_JOINER" in pat_map and pat_map["PLUS_JOINER"]["handled_by_sm_delim"] is True

    # Direct taxonomy checks for comma-delimited & parenthetical patterns
    assert cla.classify_multi_actor_tag("HeroAlfa, HeroBeta, HeroGamma") == ("COMMA_3PLUS", False)
    assert cla.classify_multi_actor_tag("HeroAlfa, HeroBeta") == ("COMMA_2PART", False)
    assert cla.classify_multi_actor_tag("Main (HeroAlfa, HeroBeta)") == ("PAREN_MULTI", False)
    assert cla.classify_multi_actor_tag("Main (HeroAlfa & HeroBeta)") == ("PAREN_MULTI", True)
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

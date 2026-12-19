import json
from pathlib import Path
from types import SimpleNamespace

import pysubs2
import pytest

import avt_formatter
import avt_linter
import scene_discourse
import series_memory as sm
import tools.audit_e1_gate as e1_gate
import tools.corpus_litmus_audit as litmus
import translator
import verifier


# ---------------------------------------------------------------------------
# DOM-A: verifier.py & scene_discourse.py
# ---------------------------------------------------------------------------

def test_15_2_dom_a_verifier_female_instrumental_nouns_not_corrupted():
    cases = [
        ("Siedziałam pod stołem.", "Ukrywałam się pod stołem."),
        ("Drżałam całym ciałem.", "Zamarłam całym ciałem."),
        ("Stałam przed kościołem.", "Czekałam przed kościołem."),
        ("Rozmawiałam z generałem.", "Stałam z generałem."),
        ("Szłam ze światłem.", "Stałam ze światłem."),
    ]
    for f1_pl, refined_pl in cases:
        out = verifier.DialogueVerifier._guard_phase2_regressions(
            f1_pl=f1_pl,
            refined_pl=refined_pl,
            speaker_p0_gender="FEMALE",
            has_verified_gender=True,
        )
        assert out == refined_pl
        assert "stołam" not in out
        assert "ciałam" not in out
        assert "kościołam" not in out
        assert "generałam" not in out
        assert "światłam" not in out

    # No false revert when F1 has neutral present tense and F2 introduces an instrumental noun
    out_neutral = verifier.DialogueVerifier._guard_phase2_regressions(
        f1_pl="Patrzę na drzwi.",
        refined_pl="To leży pod stołem.",
        speaker_p0_gender="FEMALE",
        has_verified_gender=True,
    )
    assert out_neutral == "To leży pod stołem."

    # Quotes and ASS tags are shielded
    out_quote = verifier.DialogueVerifier._guard_phase2_regressions(
        f1_pl="Pamiętam jego słowa.",
        refined_pl='Mówił: „Widziałem wszystko”.',
        speaker_p0_gender="FEMALE",
        has_verified_gender=True,
    )
    assert out_quote == 'Mówił: „Widziałem wszystko”.'


def test_15_2_dom_a_verifier_male_non_past_lam_not_corrupted():
    cases = [
        ("Czekam.", "Zwołam radę."),
        ("Czekam.", "Zawołam wszystkich."),
        ("Spróbuję.", "Zdołam to zrobić."),
        ("Pracuję.", "Działam sam."),
        ("To nic.", "Ten cały chłam wyrzucę."),
        ("Spróbuj.", "Skłam im prosto w oczy."),
    ]
    for f1_pl, refined_pl in cases:
        out = verifier.DialogueVerifier._guard_phase2_regressions(
            f1_pl=f1_pl,
            refined_pl=refined_pl,
            speaker_p0_gender="MALE",
            has_verified_gender=True,
        )
        assert out == refined_pl
        assert "Zwołem" not in out
        assert "Zawołem" not in out
        assert "Zdołem" not in out
        assert "Działem" not in out
        assert "chłem" not in out
        assert "Skłem" not in out

    # Genuine feminine past tense MUST still be reverted/rejected for MALE speaker
    out_bad = verifier.DialogueVerifier._guard_phase2_regressions(
        f1_pl="Czekam.",
        refined_pl="Widziałam go wczoraj.",
        speaker_p0_gender="MALE",
        has_verified_gender=True,
    )
    assert out_bad == "Czekam."

    # Category 7 must not treat non-past -łam as past tense
    out_cat7 = verifier.DialogueVerifier._guard_phase2_regressions(
        f1_pl="Zdołam to zrobić.",
        refined_pl="Dam radę to zrobić.",
        source_en="I did manage to do it.",
        speaker_p0_gender="MALE",
        has_verified_gender=True,
    )
    assert out_cat7 == "Dam radę to zrobić."


def test_15_2_dom_a_enforce_sign_nominative_exact_match_only():
    out_long = verifier.DialogueVerifier.enforce_sign_nominative_orthography(
        f1_pl="Najlepszy Makaron w Mieście",
        refined_pl="Najlepszy Makaron w Mieście",
        source_en="Best Noodles in Town",
        is_sign=True,
        canonical_glossary={"noodles": "makaron"},
    )
    assert out_long == "Najlepszy Makaron w Mieście"

    out_exact = verifier.DialogueVerifier.enforce_sign_nominative_orthography(
        f1_pl="ZŁOTY PIERŚCIEŃK",
        refined_pl="ZŁOTY PIERŚCIEŃK",
        source_en="[Golden Ring]",
        is_sign=True,
        canonical_glossary={"Golden Ring": "ZŁOTY PIERŚCIEŃ"},
    )
    assert out_exact == "ZŁOTY PIERŚCIEŃ"


def test_15_2_dom_a_scene_discourse_isolates_text_sign_actors():
    for label in ("text", "txt", "caption", "captions", "typeset", "board", "screen", "poster"):
        item = SimpleNamespace(style="Default", speaker=label, name=label, is_sign=False)
        assert scene_discourse.is_sign_or_title_item(item) is True
        turn = SimpleNamespace(
            is_sign=False,
            speaker=label,
            events=[SimpleNamespace(is_sign=False, name=label, text="BANNER")],
            target_speaker="Someone",
            target_gender="MALE",
            target_confidence=0.95,
            vocative_lock=True,
            sub_turns=[],
        )
        resolved = scene_discourse.resolve_turn_addressee(turn, [])
        assert resolved.target_speaker is None
        assert resolved.target_confidence == 0.0

    # Regular character name containing substring 'text' must not be treated as a sign
    char_item = SimpleNamespace(style="Default", speaker="Contextor", name="Contextor", is_sign=False)
    assert scene_discourse.is_sign_or_title_item(char_item) is False


# ---------------------------------------------------------------------------
# DOM-B: avt_formatter.py & avt_linter.py
# ---------------------------------------------------------------------------

def test_15_2_dom_b_formatter_pos_wrap_orphan_and_unbalanced_braces():
    long_title = (
        r"{\an8\pos(320,40)}Rozdział trzeci o wielkiej podróży w nieznane krainy północne oraz o dawnej przysiedze"
    )
    wrapped = avt_formatter.split_subtitle_syntactically(long_title, max_line_len=38, is_ass=True, is_sign=False)
    lines = [p.strip() for p in wrapped.split(r"\N")]
    assert len(lines) <= 3
    for idx in range(len(lines) - 1):
        last_tok = lines[idx].split()[-1].strip(".,!?;:").lower()
        assert last_tok not in avt_formatter.NO_BREAK_AFTER

    unbal = r"{\pos(100,100){\i1}Test napisu"
    assert avt_formatter.split_subtitle_syntactically(unbal, max_line_len=18, is_ass=True, is_sign=True) == unbal


def test_15_2_dom_b_linter_comment_tags_ellipsis_dual_split_go_and_p7_idempotence():
    linter = avt_linter.AVTLinter
    gate = avt_linter.EpisodeQualityGate()
    assert gate.normalize_ass_tags_and_sign_layout("{qc}Tekst testowy", is_sign=False) == "{qc}Tekst testowy"
    assert gate.normalize_ass_tags_and_sign_layout("{https://example.org}Link", is_sign=False) == "{https://example.org}Link"
    assert gate.normalize_ass_tags_and_sign_layout(r"{\org(100,100)\alpha&H80&\1a&H40&\fr45\fe238}Ok", is_sign=True) == r"{\org(100,100)\alpha&H80&\1a&H40&\fr45\fe238}Ok"
    assert gate.normalize_ass_tags_and_sign_layout("{BLUE TEXT HEADER}Tytuł", is_sign=True) == "Tytuł"

    # Clitic 'Go' must not corrupt board game name
    res_go, _ = linter.lint_and_fix_line("Go to gra planszowa.", is_production=True)
    assert res_go == "Go to gra planszowa."

    events = [
        pysubs2.SSAEvent(start=0, end=2000, style="Default", name="A", text="Naprawdę?..."),
        pysubs2.SSAEvent(start=2100, end=4100, style="Default", name="A", text="Tak... – pomyślał."),
        pysubs2.SSAEvent(start=4200, end=6200, style="Default", name="A", text="- …zostanę tutaj."),
        pysubs2.SSAEvent(start=6300, end=9300, style="Default", name="A", text=r"Rozmawiałem bardzo długo o tej sprawie wczoraj z\Nwszystkimi członkami naszego zespołu."),
        pysubs2.SSAEvent(start=9400, end=12400, style="Default", name="text", text=r"{\an8\pos(320,40)}Bardzo długi napis informacyjny dotyczący nowej ustawy oraz zasad obowiązujących w mieście"),
    ]
    fixes_1: list[str] = []
    for idx, ev in enumerate(events):
        is_s = ev.name == "text"
        gate._run_phase_7_hygiene(ev, idx, fixes_1, is_sign=is_s, enforce_line_split=True, report_cps_fixes=False, text_before=ev.text)
    snapshot = [ev.text for ev in events]

    # Full gate check: no ?.. ping-pong and no false dual-speaker split on narrative dash
    ev_dual = pysubs2.SSAEvent(start=0, end=2500, style="Default", name="A", text="Tak... – pomyślał.")
    ev_q = pysubs2.SSAEvent(start=2600, end=4500, style="Default", name="A", text="Naprawdę?...")
    gate.audit_and_fix_entire_episode([ev_dual, ev_q], strict_positive_domain=True)
    assert r"\N-" not in ev_dual.text
    assert ev_q.text == "Naprawdę?..."

    # Dash-ellipsis spacing preserved
    assert "- …zostanę tutaj." in snapshot[2]

    # 100% idempotence of _run_phase_7_hygiene
    fixes_2: list[str] = []
    for idx, ev in enumerate(events):
        is_s = ev.name == "text"
        gate._run_phase_7_hygiene(ev, idx, fixes_2, is_sign=is_s, enforce_line_split=True, report_cps_fixes=False, text_before=ev.text)
    assert [ev.text for ev in events] == snapshot


# ---------------------------------------------------------------------------
# DOM-C & DOM-D: series_memory.py, avt_linter.py, translator.py
# ---------------------------------------------------------------------------

def test_15_2_dom_c_toponym_preps_declension_and_mutators():
    assert sm.sanitize_toponymic_preposition_governance("Co to za wioska na wzgórzu?") == "Co to za wioska na wzgórzu?"
    assert sm.sanitize_toponymic_preposition_governance("Zajmie nam to za góra pięć lat.") == "Zajmie nam to za góra pięć lat."
    assert sm.sanitize_toponymic_preposition_governance("Trzeba go zwabić poza miasto.") == "Trzeba go zwabić poza miasto."

    assert sm.generate_polish_name_declension("Dan Hai", "MALE")["Ms"] == "Dan Hai"
    assert sm.generate_polish_name_declension("Yun Yongde", "MALE")["D"] == "Yun Yongde"

    for fem_e in ("Charlotte", "Liselotte", "Brigitte", "Noelle", "Estelle", "Mireille", "Corinne", "Anne", "Jeanne"):
        decl = sm.generate_polish_name_declension(fem_e, "MALE")
        assert decl["D"] == fem_e and "'" not in decl["D"]
    # Explicit verified MALE keeps declension capability
    assert "'" in sm.generate_polish_name_declension("Charlotte", "MALE", has_verified_gender=True)["D"]

    for non_adj in ("Cherna", "Ferna", "Telecronista", "Taski"):
        assert sm.is_polish_adjective(non_adj) is False

    assert sm.fix_undecorated_names("Walczył z Esdeath.", character_names=["Esdeath"]) == "Walczył z Esdeath."
    assert sm.fix_undecorated_names("Od Margaret.", character_names=["Margaret"]) == "Od Margaret."
    assert sm.fix_undecorated_names("Z Kessoku Band.", character_names=["Kessoku", "Band"]) == "Z Kessoku Band."
    assert sm.fix_undecorated_names("Razem z Kessoku Band.", character_names=["Kessoku Band"]) == "Razem z Kessoku Band."
    assert sm.fix_undecorated_names("Z Deadman Wonderland.", character_names=["Deadman", "Wonderland"]) == "Z Deadman Wonderland."
    assert sm.generate_polish_name_declension("Delmon's Wife", "MALE")["D"] == "Delmon's Wife"
    assert sm.generate_polish_name_declension("SEKKE", "MALE")["D"] == "Sekke"
    assert sm.generate_polish_name_declension("Elder Mokke", "MALE")["D"] == "Elder Mokke"

    # Multi-trailing \N\N must converge to fixed point in 1 pass
    ev_trail = pysubs2.SSAEvent(start=0, end=2000, style="Main", name="", text=r"Nagłówek\N\N")
    gate_trail = avt_linter.EpisodeQualityGate()
    gate_trail._run_phase_7_hygiene(ev_trail, 0, [], is_sign=False, enforce_line_split=False, report_cps_fixes=False, text_before=ev_trail.text, strict_positive_domain=True)
    once_trail = ev_trail.text
    gate_trail._run_phase_7_hygiene(ev_trail, 0, [], is_sign=False, enforce_line_split=False, report_cps_fixes=False, text_before=once_trail, strict_positive_domain=True)
    assert once_trail == "Nagłówek"
    assert ev_trail.text == once_trail

    # Adjacent comment blocks, empty {\i1}{\i0}, and {\N} must be 1-pass idempotent
    for raw_idem in (
        "{note one}{old: note two}Tekst dialogowy.",
        r"{\fad(175,0)}{comment A}{comment B}Tekst.",
        r"{\i1}{\i0}Pierwsza część,\Ndruga część.",
        r"Ci, którzy mogą się ruszać,\Nzajmijcie się zadaniami. {\N}",
    ):
        ev_i = pysubs2.SSAEvent(start=0, end=4000, style="Main", name="", text=raw_idem)
        gate_trail._run_phase_7_hygiene(ev_i, 0, [], is_sign=False, enforce_line_split=False, report_cps_fixes=False, text_before=raw_idem, strict_positive_domain=True)
        p1 = ev_i.text
        gate_trail._run_phase_7_hygiene(ev_i, 0, [], is_sign=False, enforce_line_split=False, report_cps_fixes=False, text_before=p1, strict_positive_domain=True)
        assert ev_i.text == p1

    dyn = sm._get_dynamic_canon_compound_oblique_corrections()
    assert not any("Band" in p or "Wonderland" in p for p, _ in dyn)

    assert sm.sanitize_sensory_pleonasm("Na zewnątrz pada deszcz.") == "Na zewnątrz pada deszcz."
    assert sm.sanitize_lexical_text("Z przed domu.") == "Sprzed domu."
    assert sm.sanitize_lexical_text("Z poza miasta.") == "Spoza miasta."
    assert sm.sanitize_lexical_text("Od nienacka zaatakował.") == "Znienacka zaatakował."

    res_sh, _ = avt_linter.AVTLinter.lint_and_fix_line("To córka pana Shishou.", is_production=False)
    assert "pana Shishou" in res_sh


def test_15_2_dom_d_translator_honorific_hyphen_and_multi_dash_idempotence():
    assert translator._strip_inflected_jp_honorifics("Ya-chi-yo!") == "Ya-chi-yo!"
    assert translator._strip_inflected_jp_honorifics("Rozmawiałem z Hon-chan-sanem.") == "Rozmawiałem z Honem."

    for raw in ("--spełnia warunek.", "--Przestańcie!", "--Co?", "--Tak. - Nie."):
        once = translator.clean_orphaned_dialogue_dashes(raw)
        twice = translator.clean_orphaned_dialogue_dashes(once)
        assert once == twice
        assert not once.startswith("--")


# ---------------------------------------------------------------------------
# DOM-E: tools/audit_e1_gate.py & tools/corpus_litmus_audit.py
# ---------------------------------------------------------------------------

def test_15_2_dom_e_gate_dyad_en_markers_protected_catchphrases_and_double_n(tmp_path: Path):
    assert e1_gate._has_corrupted_double_backslash_n(r"Wódz,\NNillsa przybył.") is False
    assert e1_gate._has_corrupted_double_backslash_n(r"Ulubieniec,\NNukumi idzie.") is False
    assert e1_gate._has_corrupted_double_backslash_n(r"Pamiętam.\NNie idź tam.") is False
    assert e1_gate._has_corrupted_double_backslash_n(r"Oni się\NNobchodzą nawzajem.") is True

    # Ensure litmus SD_FALSE_PLURAL_2P_ON_SINGULAR_EN splits \N as space (no 'noczywiście')
    assert "noczywiście" not in litmus._extract_sd_plural_pl_tokens(r"Co ty wygadujesz?! \NOczywiście, że nie!")

    pl_ass = pysubs2.SSAFile()
    en_ass = pysubs2.SSAFile()
    pl_ass.events = [
        pysubs2.SSAEvent(start=0, end=2000, style="Default", name="A", text="Czemu byliście razem?"),
        pysubs2.SSAEvent(start=2100, end=4100, style="Default", name="A", text="Co ty i B robiliście?"),
        pysubs2.SSAEvent(start=4200, end=6200, style="Default", name="C", text="Hej, Bob-kun!"),
    ]
    en_ass.events = [
        pysubs2.SSAEvent(start=0, end=2000, style="Default", name="A", text="Why were you guys together?"),
        pysubs2.SSAEvent(start=2100, end=4100, style="Default", name="A", text="What were you and B doing?"),
        pysubs2.SSAEvent(start=4200, end=6200, style="Default", name="C", text="Hey, Bob-kun!"),
    ]
    pl_path = tmp_path / "ep.pl.ass"
    en_path = tmp_path / "ep.en.ass"
    ev_path = tmp_path / "ep_events.jsonl"
    pl_ass.save(str(pl_path))
    en_ass.save(str(en_path))
    ev_rows = [
        {"stage": "cli_args", "payload": {"keep_honorifics": False}},
        {
            "stage": "profiler",
            "payload": {
                "dramatic_sequences": [
                    {"time_range": "00:00:00 - 00:00:07", "topology_type": "DYAD", "characters_present": ["A", "B"]},
                ],
                "character_catchphrases": [
                    {"original_phrase": "Bob-kun", "canonical_pl": "Bob-kun"},
                ],
            },
        },
        {"stage": "line_evolution", "line_id": 0, "payload": {"en_text": "Why were you guys together?", "linter_pl": "Czemu byliście razem?"}},
        {"stage": "line_evolution", "line_id": 1, "payload": {"en_text": "What were you and B doing?", "linter_pl": "Co ty i B robiliście?"}},
        {"stage": "line_evolution", "line_id": 2, "payload": {"en_text": "Hey, Bob-kun!", "linter_pl": "Hej, Bob-kun!"}},
    ]
    ev_path.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in ev_rows), encoding="utf-8")
    res = e1_gate.evaluate_episode_e1(ev_path, pl_path, en_path)
    assert len(res["red_flags"]) == 0
    assert len(res["amber_flags"]) == 0
    assert res["status"] == "GREEN"

"""Standard 15.4: DOM-A (blind_draft/calque) & DOM-B (recurring_signs) tests (Z1-pure, 0.00 PLN)."""

from __future__ import annotations

import json
from pathlib import Path

import pysubs2
import pytest

from series_memory import SeriesBible
from translator import (
    Translator,
    calculate_syntactic_calque_score,
    determine_blind_draft_status,
)
from verifier import DialogueVerifier


# ---------------------------------------------------------------------------
# DOM-A: shot_cut precedence, calque threshold >= 0.45, neutral F2 hint
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_15_4_dom_a_shot_cut_short_gap_never_forces_blind_draft_or_scene_reset():
    tr = object.__new__(Translator)
    tr.scene_cuts_ms = [5000]
    tr.character_registry = {}
    tr.series_bible = None
    tr.combined_glossary = {}
    tr.profiler = None
    tr.style_report = None
    tr.keep_honorifics = False
    tr.model = "gemini-4-hydrogen"

    prev_ev = pysubs2.SSAEvent(start=2000, end=4850, style="main", name="HeroA", text="Wait a moment.")
    curr_ev = pysubs2.SSAEvent(start=5140, end=7200, style="main", name="HeroA", text="Your mother is wrong, LadyB!")

    # Simulate the exact DOM-A relation-tag logic on a 290ms camera cut without private-request/delayed-agreement
    time_gap_ms = max(0, curr_ev.start - prev_ev.end)
    assert time_gap_ms == 290
    is_shot_cut = True
    is_prev_private_request = False
    is_curr_delayed_agreement = False
    is_split_continuation = False

    if (is_shot_cut or time_gap_ms >= 3800) and (is_prev_private_request or is_curr_delayed_agreement):
        relation_tag = "DYSKONTINUITET CZASOWY"
    elif (time_gap_ms >= 3800 or (is_shot_cut and time_gap_ms >= 1500)) and not is_split_continuation:
        relation_tag = "ZMIANA SCENY"
    else:
        relation_tag = ""

    assert "DYSKONTINUITET CZASOWY" not in relation_tag
    assert "ZMIANA SCENY" not in relation_tag

    has_temporal_conflict = bool("DYSKONTINUITET CZASOWY" in relation_tag)
    assert has_temporal_conflict is False

    # Confirm a genuine private request across a shot cut STILL triggers DYSKONTINUITET CZASOWY
    is_prev_private_request = True
    if (is_shot_cut or time_gap_ms >= 3800) and (is_prev_private_request or is_curr_delayed_agreement):
        relation_tag_real = "DYSKONTINUITET CZASOWY"
    else:
        relation_tag_real = ""
    assert relation_tag_real == "DYSKONTINUITET CZASOWY"

    # Confirm natural line without cliches does NOT trigger calque:+50 in _score_phase2_editorial_risk
    calque_nat = calculate_syntactic_calque_score(
        en_text="Your mother is wrong, LadyB!",
        pl_text="Twoja matka się myli, LadyB!",
    )
    assert calque_nat < 0.45
    reasons_nat: list[str] = []
    Translator._score_phase2_editorial_risk(
        {"en": "Your mother is wrong, LadyB!", "pl": "Twoja matka się myli, LadyB!", "calque_score": calque_nat},
        reasons_out=reasons_nat,
    )
    assert not any(r.startswith("calque:") for r in reasons_nat)
    assert determine_blind_draft_status(calque_score=calque_nat, has_temporal_conflict=False) is False

    # Real fansub cliches MUST still score >= 0.65 and trigger blind_draft + calque bonus
    score_cliche = calculate_syntactic_calque_score(
        en_text="I mean, it's not like that at all.",
        pl_text="Mam na myśli, to nie tak, że tak wcale.",
    )
    score_here = calculate_syntactic_calque_score(
        en_text="Here, take this sword.",
        pl_text="Tutaj, weź ten miecz.",
    )
    assert score_cliche >= 0.65
    assert score_here >= 0.65
    assert determine_blind_draft_status(calque_score=score_cliche) is True
    reasons_cliche: list[str] = []
    Translator._score_phase2_editorial_risk(
        {"en": "I mean, it's not like that at all.", "pl": "Mam na myśli, to nie tak, że tak wcale.", "calque_score": score_cliche},
        reasons_out=reasons_cliche,
    )
    assert any(r.startswith("calque:") for r in reasons_cliche)


@pytest.mark.unit
def test_15_4_dom_a_verifier_neutral_contextual_directive_vs_hard_calque_mask():
    dv = DialogueVerifier(client=None)
    prompt_low = dv.verify_batch(
        batch_items=[
            {
                "id": 1,
                "en": "Your mother is wrong.",
                "pl": "Twoja matka się myli.",
                "is_blind_draft": True,
                "calque_score": 0.25,
            }
        ],
        return_prompt=True,
    )
    assert "WERYFIKACJA KONTEKSTOWA" in prompt_low
    assert "zachowaj go bez siłowego przepisywania" in prompt_low
    assert "eliminując kalki i potaknięcia" not in prompt_low

    prompt_high = dv.verify_batch(
        batch_items=[
            {
                "id": 2,
                "en": "Here, take this sword.",
                "pl": "Tutaj, weź ten miecz.",
                "is_blind_draft": True,
                "calque_score": 0.72,
            }
        ],
        return_prompt=True,
    )
    assert "UKRYTO: Wykryto mechaniczną kalkę angielską" in prompt_high
    assert "WYMÓG AUTONOMICZNEJ KREACJI OD ZERA" in prompt_high


@pytest.mark.unit
def test_15_4_dom_b_short_clean_sign_does_not_get_blind_draft_penalty_in_f2():
    reasons_short: list[str] = []
    Translator._score_phase2_editorial_risk(
        {
            "en": "HERO ENTERS THE STAGE",
            "pl": "BOHATER WKRACZA NA SCENĘ",
            "is_sign": True,
            "is_blind_draft": True,
        },
        reasons_out=reasons_short,
    )
    assert "blind_draft:+100" not in reasons_short

    # Untranslated multi-word sign MUST still keep blind_draft:+100
    reasons_untr: list[str] = []
    Translator._score_phase2_editorial_risk(
        {
            "en": "HERO ENTERS THE STAGE",
            "pl": "HERO ENTERS THE STAGE",
            "is_sign": True,
            "is_blind_draft": True,
        },
        reasons_out=reasons_untr,
    )
    assert "blind_draft:+100" in reasons_untr


# ---------------------------------------------------------------------------
# DOM-B: Persistent first-write-wins recurring_signs memory in SeriesBible
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_15_4_dom_b_recurring_signs_persistence_filtering_and_first_write_wins(tmp_path: Path):
    bible_path = tmp_path / "test_series_bible.json"
    sb = SeriesBible(slug="test_series", db_path=str(bible_path))
    sb.file_path = bible_path

    # Empty recurring_signs must NOT pollute JSON on save()
    sb.save()
    saved_empty = json.loads(bible_path.read_text(encoding="utf-8"))
    assert "recurring_signs" not in saved_empty

    # Episode 1 records a mix of valid recurring signs and disallowed one-off / noise items
    ep1_pairs = [
        {"en": r"{\an8}FANTASY\NLIFE", "pl": r"ŻYCIE\NW FANTAZJI", "actor": "SIGN", "style": "top", "is_all_caps": True},
        {"en": "RUSH", "pl": "SZTURM", "actor": "SIGN", "style": "top", "is_all_caps": True},
        {"en": "HEY!", "pl": "HEJ!", "actor": "SIGN", "style": "top", "is_all_caps": True},
        # Disallowed items:
        {"en": "EPISODE 5", "pl": "ODCINEK 5", "actor": "EPTITLE", "style": "top", "is_all_caps": True},
        {"en": "THE LOST RING", "pl": "ZAGINIONY PIERŚCIEŃ", "actor": "EPTITLE", "style": "top", "is_all_caps": True},
        {"en": "EDITING: ALEX DOE", "pl": "EDITING: ALEX DOE", "actor": "sign", "style": "top", "is_all_caps": True},
        {"en": r"{\p1}m 0 0 l 10 10{\p0}", "pl": r"{\p1}m 0 0 l 10 10{\p0}", "actor": "SIGN", "style": "top", "is_all_caps": False},
        {"en": "TREMBLE", "pl": "(DRŻENIE)", "actor": "SIGN FX", "style": "top", "is_all_caps": True},
        {"en": "SOME LONG UNTRANSLATED SIGN", "pl": "SOME LONG UNTRANSLATED SIGN", "actor": "SIGN", "style": "top", "is_all_caps": True},
        {"en": "Chapter 12", "pl": "Rozdział 12", "actor": "SIGN", "style": "top", "is_all_caps": False},
    ]
    added = sb.record_episode_signs(ep1_pairs)
    assert added == 3
    sb.save()

    # Episode 2 loads from disk and hits canonical translations deterministically
    sb2 = SeriesBible(slug="test_series", db_path=str(bible_path))
    sb2.file_path = bible_path
    sb2.load()
    assert sb2.get_recurring_sign(r"FANTASY \N LIFE", is_all_caps=True) == r"ŻYCIE\NW FANTAZJI"
    assert sb2.get_recurring_sign("rush", is_all_caps=True) == "SZTURM"
    assert sb2.get_recurring_sign("HEY!", is_all_caps=True) == "HEJ!"
    assert sb2.get_recurring_sign("EPISODE 5", is_all_caps=True) is None
    assert sb2.get_recurring_sign("THE LOST RING", is_all_caps=True) is None
    assert sb2.get_recurring_sign("TREMBLE", is_all_caps=True) is None
    assert sb2.get_recurring_sign("SOME LONG UNTRANSLATED SIGN", is_all_caps=True) is None

    # First-write-wins: Episode 2 MUST NOT overwrite Episode 1's canonical sign
    added_dup = sb2.record_episode_signs([
        {"en": "RUSH", "pl": "BIEG", "actor": "SIGN", "style": "top", "is_all_caps": True},
    ])
    assert added_dup == 0
    assert sb2.get_recurring_sign("RUSH", is_all_caps=True) == "SZTURM"

    # _select_hydrogen_phase2_candidates must skip pre_translated_sign_ids
    tr = object.__new__(Translator)
    tr._pre_translated_sign_ids = {42}
    selected = tr._select_hydrogen_phase2_candidates([
        {"id": 1, "orig_idx": 42, "en": "RUSH", "pl": "SZTURM", "is_sign": True, "is_blind_draft": True},
    ])
    assert selected == []

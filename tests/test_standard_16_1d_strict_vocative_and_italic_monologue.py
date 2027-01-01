# -*- coding: utf-8 -*-
"""
Standard 16.1d: Regression tests covering:
1. Strict vocative boundary in _match_strict_vocative_name, _is_explicit_vocative_for_label,
   and _resolve_line_addressee (Steps 1 & 1b): blocking 3rd-person direct/prepositional complements
   ('Have you seen Alice?', 'Where is Alice?', 'Did you tell Alice?', 'What happened to Alice?',
   'Are you looking for Alice?', 'I was worried about Alice!').
2. Preserving genuine vocatives ('Alice, have you seen Bob?', 'Have you seen him, Alice?',
   'Listen, Alice.', 'Master Bob.', 'Alice!', 'Hey Bob, stop!').
3. Self-vocative guard (speaker 'Alice' never resolves to herself).
4. Closing is_internal_monologue mismatch for short lines in explicit italic styles
   ('italics', 'DefaultItalics', 'FlashbackItalics') while preserving spoken short replies
   in 'Default' style under quiet audio.
"""
import threading
from types import SimpleNamespace

import pysubs2
import pytest


def _make_translator_stub(sb):
    from translator import MultimodalTranslator

    tr = MultimodalTranslator.__new__(MultimodalTranslator)
    tr.lock = threading.Lock()
    tr._thread_local = threading.local()
    tr.concurrent_batches = 1
    tr.model = "gemini-4-hydrogen"
    tr.model_phase1 = "gemini-4-hydrogen"
    tr.series_bible = sb
    tr.episode_gender_ssot = sb.build_episode_gender_ssot(events=[])
    tr.character_registry = {
        "Alice": "kobieta",
        "Bob": "mężczyzna",
        "Carl": "mężczyzna",
    }
    tr.combined_glossary = {}
    tr.style_report = None
    tr._active_episode_profile = None
    tr.episode_scene_genders = {}
    tr.episode_female_only_scenes = {}
    tr.episode_scene_polylogues = {}
    tr.actor_gender_consensus = {}
    tr.profile_line_alerts = {}
    tr.scene_cuts_ms = []
    tr.black_intervals_ms = []
    tr.effective_scene_boundaries = []
    tr.hard_scene_boundaries = []
    tr._sticky_tv_by_sequence = {}
    tr._sticky_tv_last_ms = {}
    tr._pre_translated_sign_ids = set()
    tr.tm = None
    tr.whisper = None
    tr.flight_recorder = None
    tr.max_image_width = 540
    tr.keep_honorifics = True
    tr._episode_knowledge_cached = True
    return tr


def _make_three_char_bible(tmp_path):
    from series_memory import SeriesBible

    sb = SeriesBible(anime_title="SeriaVoc161d", storage_dir=tmp_path)
    sb.data["characters"] = {
        "Alice": {
            "name": "Alice",
            "gender": "FEMALE",
            "grammatical_gender": "FEMININE",
            "priority": "P0",
            "has_verified_gender": True,
            "confidence": 0.98,
            "source": "anilist",
            "aliases": ["Alice"],
        },
        "Bob": {
            "name": "Bob",
            "gender": "MALE",
            "grammatical_gender": "MASCULINE",
            "priority": "P0",
            "has_verified_gender": True,
            "confidence": 0.98,
            "source": "anilist",
            "aliases": ["Bob"],
        },
        "Carl": {
            "name": "Carl",
            "gender": "MALE",
            "grammatical_gender": "MASCULINE",
            "priority": "P0",
            "has_verified_gender": True,
            "confidence": 0.98,
            "source": "anilist",
            "aliases": ["Carl"],
        },
    }
    sb.data["relations"] = {
        "Bob -> Alice": "Zwrot: 'Pani' [reżim: FORMALNY]",
        "Bob -> Carl": "Zwrot: 'Panie' [reżim: FORMALNY]",
    }
    return sb


# =============================================================================
# TEST 1: "Have you seen Alice?" (Bob -> Carl) never resolves to Alice
# =============================================================================


@pytest.mark.unit
def test_16_1d_have_you_seen_alice_never_resolves_as_vocative_addressee(tmp_path):
    from translator import _is_explicit_vocative_for_label

    sb = _make_three_char_bible(tmp_path)
    tr = _make_translator_stub(sb)

    ev0 = pysubs2.SSAEvent(start=1000, end=2500, name="Bob", text="Have you seen Alice?")
    ev1 = pysubs2.SSAEvent(start=2700, end=3800, name="Carl", text="No.")
    batch = [(0, ev0, ev0.text, ""), (1, ev1, ev1.text, "")]

    assert _is_explicit_vocative_for_label(ev0, ev0.text, "Alice (Kobieta)") is False

    cat, lbl = tr._resolve_line_addressee(
        event=ev0,
        raw_phase1_addressee=None,
        batch_events=batch,
        event_idx=0,
        whisper_text="",
        clean_text=ev0.text,
        orig_idx=0,
    )
    assert lbl is None or "Alice" not in str(lbl), f"3rd-person object Alice hijacked addressee: cat={cat}, lbl={lbl}"
    if lbl is not None:
        assert "Carl" in str(lbl) and cat == "mężczyzna"


# =============================================================================
# TEST 2: Negative 3rd-person complement cases never trigger vocative on Alice
# =============================================================================


@pytest.mark.unit
def test_16_1d_third_person_object_and_prepositional_complements_blocked(tmp_path):
    from translator import _is_explicit_vocative_for_label, _match_strict_vocative_name

    sb = _make_three_char_bible(tmp_path)
    tr = _make_translator_stub(sb)

    negative_lines = [
        "Have you seen Alice?",
        "Where is Alice?",
        "Did you tell Alice?",
        "What happened to Alice?",
        "Are you looking for Alice?",
        "I was worried about Alice!",
        "Did you find Alice?",
        "Actually, Alice is here.",
    ]
    for line in negative_lines:
        ev = pysubs2.SSAEvent(start=1000, end=2500, name="Bob", text=line)
        assert _match_strict_vocative_name(line, "Alice", current_speaker="Bob") is False, (
            f"False vocative match on 3rd-person line: {line!r}"
        )
        assert _is_explicit_vocative_for_label(ev, line, "Alice (Kobieta)") is False
        cat, lbl = tr._resolve_line_addressee(
            event=ev,
            raw_phase1_addressee=None,
            batch_events=[(0, ev, line, "")],
            event_idx=0,
            whisper_text="",
            clean_text=line,
            orig_idx=0,
        )
        assert lbl is None or "Alice" not in str(lbl), (
            f"Line {line!r} falsely resolved addressee to Alice: cat={cat}, lbl={lbl}"
        )


# =============================================================================
# TEST 3: Positive genuine vocative cases (including Step 1 & Step 1b)
# =============================================================================


@pytest.mark.unit
def test_16_1d_genuine_vocatives_still_resolve_accurately(tmp_path):
    from translator import _is_explicit_vocative_for_label, _match_strict_vocative_name

    sb = _make_three_char_bible(tmp_path)
    tr_reg = _make_translator_stub(sb)
    # Also test Step 1b (empty character_registry, resolution via SeriesBible)
    tr_bible_only = _make_translator_stub(sb)
    tr_bible_only.character_registry = {}

    positive_cases = [
        ("Carl", "Alice, have you seen Bob?", "Alice", "kobieta"),
        ("Carl", "Have you seen him, Alice?", "Alice", "kobieta"),
        ("Carl", "Listen, Alice.", "Alice", "kobieta"),
        ("Carl", "Master Bob.", "Bob", "mężczyzna"),
        ("Carl", "Alice!", "Alice", "kobieta"),
        ("Carl", "Hey Bob, stop!", "Bob", "mężczyzna"),
    ]
    for spk, line, expected_name, expected_cat in positive_cases:
        ev = pysubs2.SSAEvent(start=1000, end=2500, name=spk, text=line)
        assert _match_strict_vocative_name(line, expected_name, current_speaker=spk) is True, (
            f"Missed genuine vocative {expected_name!r} in {line!r}"
        )
        assert _is_explicit_vocative_for_label(ev, line, f"{expected_name} (Test)") is True

        for label_mode, tr in (("registry", tr_reg), ("bible_1b", tr_bible_only)):
            cat, lbl = tr._resolve_line_addressee(
                event=ev,
                raw_phase1_addressee=None,
                batch_events=[(0, ev, line, "")],
                event_idx=0,
                whisper_text="",
                clean_text=line,
                orig_idx=0,
            )
            assert cat == expected_cat and expected_name in str(lbl or ""), (
                f"[{label_mode}] Line {line!r} expected ({expected_cat}, {expected_name}), got ({cat}, {lbl})"
            )

    # Specifically verify Bob is NOT matched as vocative in "Alice, have you seen Bob?"
    assert _match_strict_vocative_name("Alice, have you seen Bob?", "Bob", current_speaker="Carl") is False


# =============================================================================
# TEST 4: Self-vocative guard
# =============================================================================


@pytest.mark.unit
def test_16_1d_self_vocative_guard_prevents_speaker_addressing_self(tmp_path):
    from translator import _is_explicit_vocative_for_label, _match_strict_vocative_name

    sb = _make_three_char_bible(tmp_path)
    tr = _make_translator_stub(sb)

    for line in ("Wait, Alice?", "Alice!", '"Alice, come here."'):
        ev = pysubs2.SSAEvent(start=1000, end=2500, name="Alice", text=line)
        assert _match_strict_vocative_name(line, "Alice", current_speaker="Alice") is False
        assert _is_explicit_vocative_for_label(ev, line, "Alice (Kobieta)") is False
        cat, lbl = tr._resolve_line_addressee(
            event=ev,
            raw_phase1_addressee=None,
            batch_events=[(0, ev, line, "")],
            event_idx=0,
            whisper_text="",
            clean_text=line,
            orig_idx=0,
        )
        assert lbl is None or "Alice" not in str(lbl), f"Self-vocative resolved Alice to herself on {line!r}: {lbl}"


# =============================================================================
# TEST 5: Short lines in explicit italic styles stay is_internal_monologue=True
# =============================================================================


@pytest.mark.unit
def test_16_1d_short_italic_style_lines_stay_internal_monologue_with_zero_target(tmp_path):
    sb = _make_three_char_bible(tmp_path)
    tr = _make_translator_stub(sb)

    ev_prev = pysubs2.SSAEvent(start=1000, end=2500, style="Default", name="Carl", text="Look over there!")
    ev_it1 = pysubs2.SSAEvent(start=2700, end=3700, style="italics", name="Bob", text="That man?")
    ev_it2 = pysubs2.SSAEvent(start=3900, end=4700, style="DefaultItalics", name="Bob", text="Ah.")
    ev_it3 = pysubs2.SSAEvent(start=4900, end=5800, style="FlashbackItalics", name="Bob", text="Really?")
    ev_next = pysubs2.SSAEvent(start=6000, end=7500, style="Default", name="Carl", text="Do you recognize him?")

    all_evs = [ev_prev, ev_it1, ev_it2, ev_it3, ev_next]
    for i, e in enumerate(all_evs):
        e._orig_idx = i
    batch = [(i, e, e.text, "") for i, e in enumerate(all_evs)]

    telem = tr._resolve_batch_telemetry_ssot(batch_events=batch)

    for idx, label in ((1, "italics/'That man?'"), (2, "DefaultItalics/'Ah.'"), (3, "FlashbackItalics/'Really?'")):
        dec = telem[idx]
        assert dec.is_internal_monologue is True, f"{label} lost is_internal_monologue=True"
        assert dec.target_confidence == 0.0, f"{label} kept non-zero target_confidence={dec.target_confidence}"
        assert "Adresat:" not in dec.telemetry_tag, f"{label} leaked Adresat in telemetry_tag: {dec.telemetry_tag}"
        assert dec.tv_directive is None, f"{label} leaked tv_directive={dec.tv_directive}"


# =============================================================================
# TEST 6: Short spoken replies in Default style remain is_internal_monologue=False
# =============================================================================


@pytest.mark.unit
def test_16_1d_short_spoken_replies_in_default_style_remain_spoken_under_quiet_audio(tmp_path):
    sb = _make_three_char_bible(tmp_path)
    tr = _make_translator_stub(sb)

    ev0 = pysubs2.SSAEvent(start=1000, end=2500, style="Default", name="Carl", text="Are you ready to go?")
    ev1 = pysubs2.SSAEvent(start=2700, end=3400, style="Default", name="Bob", text="Ah.")
    ev2 = pysubs2.SSAEvent(start=3600, end=4300, style="Default", name="Bob", text="Yes.")
    ev3 = pysubs2.SSAEvent(start=4500, end=5200, style="Default", name="Bob", text="Wait!")
    # Even if upstream low-RMS heuristic mistakenly marked a Default spoken short reply as internal:
    ev1.is_internal_monologue = True
    ev2.is_internal_monologue = True
    ev3.is_internal_monologue = True

    all_evs = [ev0, ev1, ev2, ev3]
    for i, e in enumerate(all_evs):
        e._orig_idx = i
    batch = [(i, e, e.text, "") for i, e in enumerate(all_evs)]

    quiet_prosody = {
        2: "cichy głos / obniżona energia głosu (szept lub spokojna replika)",
        3: "cichy głos / obniżona energia głosu (szept lub spokojna replika)",
        4: "cichy głos / obniżona energia głosu (szept lub spokojna replika)",
    }
    telem = tr._resolve_batch_telemetry_ssot(batch_events=batch, prosody_tags=quiet_prosody)

    for idx in (1, 2, 3):
        assert telem[idx].is_internal_monologue is False, (
            f"Short spoken Default reply idx={idx} ({all_evs[idx].text!r}) falsely marked as monologue"
        )

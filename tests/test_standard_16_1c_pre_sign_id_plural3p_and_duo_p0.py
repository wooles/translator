# -*- coding: utf-8 -*-
"""
Standard 16.1c: Regression tests covering all 4 deterministic fixes:
1. _select_hydrogen_phase2_candidates _pre_translated_sign_ids orig_idx vs local batch_id isolation + CPL>42 selection.
2. WhisperDisambiguator + resolve_addressee_gender 3rd-person minna/zen'in exclusion (no false PLURAL / Grupa).
3. Genuine group vocatives & hard 2P plural JP markers still resolve to PLURAL.
4. _collect_local_addressee_candidates & _merge_weak_obs13c_hypothesis P0 verification boundary (no P1 f0/whisper/relation gender leak).
5. SeriesBible duet record ('ALICE & BOB') single-alias scrubbing, P0 survival through RAM sanitization & resolve_character_record precedence.
6. _propagate_turn_addressee_number 1-on-1 turn with 3rd-person minna does NOT propagate PLURAL to adjacent 2P lines.
"""
import threading
from types import SimpleNamespace

import pysubs2
import pytest


def _make_translator_stub(sb=None):
    from translator import MultimodalTranslator

    tr = MultimodalTranslator.__new__(MultimodalTranslator)
    tr.lock = threading.Lock()
    tr._thread_local = threading.local()
    tr.concurrent_batches = 1
    tr.model = "gemini-4-hydrogen"
    tr.model_phase1 = "gemini-4-hydrogen"
    tr.series_bible = sb
    tr.episode_gender_ssot = sb.build_episode_gender_ssot(events=[]) if sb is not None else None
    tr.character_registry = {}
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


# =============================================================================
# TEST 1: _pre_translated_sign_ids orig_idx vs local batch_id collision
# =============================================================================


@pytest.mark.unit
def test_16_1c_pre_translated_sign_ids_does_not_drop_dialogue_with_matching_batch_id():
    tr = _make_translator_stub()
    # Global orig_idx=3 is a pre-translated recurring sign in batch 0
    tr._pre_translated_sign_ids = {3}

    # In a later batch, a spoken dialogue has local batch id=3, global orig_idx=240, and CPL > 42
    long_single_line = "To jest zdecydowanie zbyt długa pojedyncza linia dialogowa przekraczająca czterdzieści dwa znaki."
    assert len(long_single_line) > 42

    pass1_items = [
        {
            "id": 1,
            "orig_idx": 238,
            "en": "We should leave now.",
            "pl": "Powinniśmy już iść.",
            "notes": "",
            "speaker_name": "Marek",
            "speaker_confidence": 1.0,
            "target_confidence": 1.0,
            "calque_score": 0.0,
            "cps": 10.0,
            "pl_cps": 10.0,
            "is_sign": False,
            "is_song": False,
            "is_internal_monologue": False,
        },
        {
            "id": 3,
            "orig_idx": 240,
            "en": "This is a very long single dialogue line that needs splitting in phase two.",
            "pl": long_single_line,
            "notes": "",
            "speaker_name": "Marek",
            "speaker_confidence": 1.0,
            "target_confidence": 1.0,
            "calque_score": 0.0,
            "cps": 16.0,
            "pl_cps": 16.0,
            "is_sign": False,
            "is_song": False,
            "is_internal_monologue": False,
        },
        # Actual pre-translated sign (orig_idx=3, is_sign=True) MUST still be excluded
        {
            "id": 4,
            "orig_idx": 3,
            "en": "PROLOGUE CHAPTER ONE TITLE SCREEN THAT IS VERY LONG",
            "pl": "PROLOG ROZDZIAŁ PIERWSZY BARDZO DŁUGA PLANSZA TYTUŁOWA PONAD LIMIT",
            "notes": "",
            "speaker_name": "SIGN",
            "speaker_confidence": 0.0,
            "target_confidence": 0.0,
            "calque_score": 0.0,
            "cps": 25.0,
            "pl_cps": 25.0,
            "is_sign": True,
            "is_song": False,
            "is_internal_monologue": False,
        },
    ]

    selected = tr._select_hydrogen_phase2_candidates(pass1_items, total_batches=6, episode_line_cap=115)
    sel_by_oid = {it["orig_idx"]: it for it in selected}

    assert 240 in sel_by_oid, f"Dialogue orig_idx=240 (batch id=3) was dropped by _pre_translated_sign_ids={{3}}: {selected}"
    assert 3 not in sel_by_oid, "Pre-translated sign orig_idx=3 should remain excluded"
    reasons_240 = [str(r) for r in (sel_by_oid[240].get("f2_score_reasons") or [])]
    assert any("cpl_over_42" in r for r in reasons_240), f"Expected cpl_over_42 reason on orig_idx=240, got {reasons_240}"


# =============================================================================
# TEST 2 & 3: 3rd-person minna/zen'in vs genuine 2P group vocatives/markers
# =============================================================================


@pytest.mark.unit
def test_16_1c_third_person_minna_and_zenin_never_force_plural_addressee(tmp_path):
    from series_memory import SeriesBible
    from whisper_disambiguator import WhisperDisambiguator

    third_person_cases = [
        ("村のみんな、あんたのことを認めてないよ", "The villagers don't respect you at all."),
        ("みんな勘違いしてるだけだ", "Everyone thinks something's happened to you."),
        ("村人全員の服に印がついていた", "There was a mark on all the villagers' clothes."),
        ("みんなを引き連れてきたのか", "Did you bring everyone along?"),
        ("みんなが君を待っている", "Everyone is waiting for you."),
        ("みんなはもう帰ったよ", "Everybody already went home."),
        ("minna ga matte iru", "Everyone is waiting for you."),
    ]
    for jp, en in third_person_cases:
        wdd = WhisperDisambiguator.disambiguate_line(clean_en=en, jp_audio=jp)
        assert wdd.addressee_number != "PLURAL", (
            f"3rd-person collective falsely classified as PLURAL: jp={jp!r}, en={en!r}, tag={wdd}"
        )

    # End-to-end check on MultimodalTranslator._resolve_line_addressee:
    # Confirmed 1-on-1 exchange between Marek (P0 MALE) and Anna (P0 FEMALE) must stay singular Anna!
    sb = SeriesBible(anime_title="SeriaMinna161c", storage_dir=tmp_path)
    sb.data["characters"] = {
        "Marek": {"gender": "MALE", "priority": "P0", "has_verified_gender": True, "confidence": 0.98, "source": "anilist"},
        "Anna": {"gender": "FEMALE", "priority": "P0", "has_verified_gender": True, "confidence": 0.98, "source": "anilist"},
    }
    tr = _make_translator_stub(sb)
    ev0 = pysubs2.SSAEvent(start=1000, end=2500, name="Anna", text="Why are they staring at me?")
    ev1 = pysubs2.SSAEvent(start=2700, end=4500, name="Marek", text="Everyone thinks something's happened to you.")
    batch = [(0, ev0, ev0.text, ""), (1, ev1, ev1.text, "")]

    cat, lbl = tr._resolve_line_addressee(
        event=ev1,
        raw_phase1_addressee=None,
        batch_events=batch,
        event_idx=1,
        whisper_text="みんな勘違いしてるんだよ",
        clean_text=ev1.text,
        orig_idx=1,
    )
    assert cat == "kobieta", f"3rd-person minna overwrote singular addressee Anna with {cat!r} ({lbl!r})"
    assert "Grupa" not in str(lbl or "")


@pytest.mark.unit
def test_16_1c_genuine_group_vocative_and_hard_2p_plural_markers_stay_plural():
    from whisper_disambiguator import WhisperDisambiguator

    plural_cases = [
        ("みんな、行くぞ！", "Everyone, let's go!"),
        ("みんな、気をつけて！", "Be careful, everyone!"),
        ("あんたらの望む条件は何だ", "What conditions do you want?"),
        ("お前たち、下がってろ！", "Stay back!"),
        ("皆様、ようこそ", "Welcome."),
        ("諸君、準備はいいか", "Are you ready?"),
        ("みんな大丈夫？", "Are you all right?"),
        ("Minna, kiite!", "Listen up!"),
    ]
    for jp, en in plural_cases:
        wdd = WhisperDisambiguator.disambiguate_line(clean_en=en, jp_audio=jp)
        assert wdd.addressee_number == "PLURAL", (
            f"Genuine 2P plural marker lost PLURAL classification: jp={jp!r}, en={en!r}, tag={wdd}"
        )


# =============================================================================
# TEST 4: P0 verification boundary in CHECK_2P_GENDER candidate collection
# =============================================================================


@pytest.mark.unit
def test_16_1c_check_2p_gender_candidates_never_leak_unverified_p1_genders(tmp_path):
    from series_memory import SeriesBible
    from translator import _collect_local_addressee_candidates, _merge_weak_obs13c_hypothesis

    sb = SeriesBible(anime_title="SeriaCheck2P161c", storage_dir=tmp_path)
    sb.data["characters"] = {
        "Marek": {
            "gender": "MALE",
            "priority": "P0",
            "has_verified_gender": True,
            "confidence": 0.98,
            "source": "anilist",
            "aliases": ["Marek"],
        },
        "Anna": {
            "gender": "FEMALE",
            "priority": "P0",
            "has_verified_gender": True,
            "confidence": 0.98,
            "source": "anilist",
            "aliases": ["Anna"],
        },
        # Unverified P1 records from noisy heuristics (f0_audio / whisper_audio / relation_inference)
        "BeastF0": {
            "gender": "FEMALE",
            "priority": "P1",
            "has_verified_gender": False,
            "confidence": 0.80,
            "gender_source": "f0_audio",
            "aliases": ["BeastF0"],
        },
        "ScoutWhisp": {
            "gender": "FEMALE",
            "priority": "P1",
            "has_verified_gender": False,
            "confidence": 0.80,
            "gender_source": "whisper_audio",
            "aliases": ["ScoutWhisp"],
        },
        "GuardRel": {
            "gender": "MALE",
            "priority": "P1",
            "has_verified_gender": False,
            "confidence": 0.80,
            "gender_source": "relation_inference",
            "aliases": ["GuardRel"],
        },
    }

    ev0 = pysubs2.SSAEvent(start=1000, end=2500, name="Marek", text="Did you see BeastF0 and Anna over there?")
    ev1 = pysubs2.SSAEvent(start=2700, end=4200, name="BeastF0", text="Roar!")
    ev2 = pysubs2.SSAEvent(start=4400, end=5800, name="ScoutWhisp", text="Over here!")
    ev3 = pysubs2.SSAEvent(start=6000, end=7400, name="Anna", text="Watch out!")
    batch = [
        (0, ev0, ev0.text, ""),
        (1, ev1, ev1.text, ""),
        (2, ev2, ev2.text, ""),
        (3, ev3, ev3.text, ""),
    ]

    cands = _collect_local_addressee_candidates(
        batch_events=batch,
        curr_pos=0,
        curr_speaker="Marek",
        series_bible=sb,
        character_registry={"BeastF0": "kobieta", "ScoutWhisp": "kobieta", "GuardRel": "mężczyzna", "Anna": "kobieta"},
    )
    by_name = {c["name"]: c for c in cands}

    # Verified P0 Anna keeps FEMININE (and is picked up as mentioned_nearby)
    assert by_name["Anna"]["gender"] == "FEMININE"
    assert by_name["Anna"]["source"] == "mentioned_nearby"
    # Unverified P1 BeastF0 & ScoutWhisp MUST NOT get FEMININE (and BeastF0 must not be registered via P0 mention_map)
    assert by_name["BeastF0"]["gender"] == "UNKNOWN", f"P1 f0_audio leaked gender: {by_name['BeastF0']}"
    assert by_name["BeastF0"]["source"] != "mentioned_nearby"
    assert by_name["ScoutWhisp"]["gender"] == "UNKNOWN", f"P1 whisper_audio leaked gender: {by_name['ScoutWhisp']}"

    # _merge_weak_obs13c_hypothesis also forces UNKNOWN for unverified P1 relation_inference record
    merged = _merge_weak_obs13c_hypothesis(
        candidates=cands,
        raw_hyp_name="GuardRel",
        raw_hyp_conf=0.85,
        curr_speaker="Marek",
        series_bible=sb,
        character_registry={"GuardRel": "mężczyzna"},
    )
    guard_entry = next(c for c in merged if c["name"] == "GuardRel")
    assert guard_entry["gender"] == "UNKNOWN", f"P1 relation_inference leaked gender in weak hypothesis: {guard_entry}"


# =============================================================================
# TEST 5: Duet record ('ALICE & BOB') must NEVER swallow/shadow single P0 'Alice'
# =============================================================================


@pytest.mark.unit
def test_16_1c_duet_record_does_not_swallow_or_shadow_single_p0_anilist_character(tmp_path):
    from series_memory import SeriesBible

    sb = SeriesBible(anime_title="SeriaDuet161c", storage_dir=tmp_path)
    sb.data["characters"] = {
        "ALICE & BOB": {
            "name": "ALICE & BOB",
            "gender": "MALE",
            "grammatical_gender": "MASCULINE",
            "priority": "P1",
            "has_verified_gender": False,
            "confidence": 0.80,
            "aliases": ["ALICE", "ALICE & BOB"],
            "description": "duet ze skryptu",
        }
    }

    anilist_meta = {
        "source": "anilist",
        "characters": [
            {
                "name": "Alice",
                "gender": "FEMALE",
                "has_verified_gender": True,
                "priority": "P0",
                "confidence": 0.98,
                "role": "MAIN",
                "description": "główna bohaterka",
            }
        ],
    }

    sb.synchronize_from_metadata_and_profile(anilist_meta=anilist_meta)

    # 1. Single P0 'Alice' registered separately, and polluted alias 'ALICE' scrubbed from 'ALICE & BOB'
    assert "Alice" in sb.data["characters"]
    assert sb.data["characters"]["Alice"]["gender"] == "FEMALE"
    assert sb.data["characters"]["Alice"]["has_verified_gender"] is True
    assert sb.data["characters"]["Alice"]["priority"] == "P0"
    assert "ALICE" not in sb.data["characters"]["ALICE & BOB"].get("aliases", [])
    assert sb.data["characters"]["ALICE & BOB"].get("aliases") == ["ALICE & BOB"]

    # 2. RAM sanitization (including Block 8b) MUST NOT merge/delete 'Alice' into 'ALICE & BOB'
    sb._sanitize_loaded_bible_in_ram()
    assert "Alice" in sb.data["characters"], "Block 8b swallowed single P0 'Alice' into 'ALICE & BOB'!"
    assert sb.data["characters"]["Alice"]["gender"] == "FEMALE"
    assert sb.data["characters"]["Alice"]["has_verified_gender"] is True
    assert sb.data["characters"]["Alice"]["priority"] == "P0"
    assert "ALICE" not in sb.data["characters"]["ALICE & BOB"].get("aliases", [])

    # 3. resolve_character_record('ALICE') resolves to single P0 'Alice' (NOT 'ALICE & BOB')
    rec = sb.resolve_character_record("ALICE")
    assert rec is not None
    assert rec.get("name") == "Alice"
    assert rec.get("gender") == "FEMALE"
    assert rec.get("has_verified_gender") is True
    assert rec.get("priority") == "P0"

    # 4. CharacterGenderSSOT also verifies 'ALICE' as P0 FEMALE
    ssot = sb.build_episode_gender_ssot(events=[])
    assert ssot.is_verified_p0("ALICE") is True
    assert ssot.get_gender("ALICE") == "FEMALE"


# =============================================================================
# TEST 6: _propagate_turn_addressee_number does not propagate 3P minna PLURAL
# =============================================================================


@pytest.mark.unit
def test_16_1c_propagate_turn_addressee_number_ignores_3p_minna_in_1on1_turn():
    from translator import _propagate_turn_addressee_number

    ev0 = pysubs2.SSAEvent(start=1000, end=2800, name="Marek", text="Everyone thinks something's happened to you.")
    ev1 = pysubs2.SSAEvent(start=3000, end=4800, name="Marek", text="You should head back right now.")
    ev2 = pysubs2.SSAEvent(start=5000, end=6600, name="Marek", text="Don't worry about them.")

    batch_events = [
        (10, ev0, ev0.text, ""),
        (11, ev1, ev1.text, ""),
        (12, ev2, ev2.text, ""),
    ]
    whisper_map = {
        1: "みんな勘違いしてるんだよ、あんたのこと",
        2: "今は戻ったほうがいい",
        3: "気にするな",
    }

    overrides = _propagate_turn_addressee_number(
        batch_events=batch_events,
        batch_whisper=whisper_map,
    )
    for oid in (10, 11, 12):
        assert overrides.get(oid) != "PLURAL", (
            f"3rd-person minna falsely propagated PLURAL onto orig_idx={oid}: {overrides}"
        )

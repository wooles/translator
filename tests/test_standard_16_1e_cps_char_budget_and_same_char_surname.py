# -*- coding: utf-8 -*-
"""
Standard 16.1e: Regression tests covering:
1. Concrete character budget directive in F2 cps_over_22 notes alongside literal
   '[Kondensacja AVT: przekroczono 22 CPS]' tag.
2. _same_k15_character canonical surname/given-name resolution across separate SeriesBible
   records ('MERCER' vs 'ALEX' -> 'Alex Mercer') without merging siblings or conflicting genders.
3. _collect_local_addressee_candidates immunity from adding the speaker's own surname record
   as a competing addressee candidate.
"""
import re
import threading

import pysubs2
import pytest


def _make_translator_stub():
    from translator import MultimodalTranslator

    tr = MultimodalTranslator.__new__(MultimodalTranslator)
    tr.lock = threading.Lock()
    tr._thread_local = threading.local()
    tr.concurrent_batches = 1
    tr.model = "gemini-4-hydrogen"
    tr.model_phase1 = "gemini-4-hydrogen"
    tr.series_bible = None
    tr.episode_gender_ssot = None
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
# TEST 1: CPS > 22 emits exact tag + concrete char budget <= int(dur_s * 22.0)
# =============================================================================


@pytest.mark.unit
def test_16_1e_cps_over_22_emits_concrete_char_budget_and_keeps_legacy_tag():
    tr = _make_translator_stub()
    # 57 visible characters over 2.46s -> 23.17 CPS (> 22.0), int(2.46 * 22.0) == 54, int(2.46 * 21.0) == 51
    pl_57 = "To jest zdecydowanie za długa linia dialogowa na ekranie!"
    assert len(pl_57) == 57
    dur_s = 2.46

    items = [
        {
            "id": 1,
            "orig_idx": 10,
            "start_ms": 0,
            "end_ms": 2460,
            "duration_s": dur_s,
            "speaker": "Alex",
            "en": "This is definitely way too long for a single subtitle line!",
            "pl": pl_57,
            "notes": "",
            "is_sign": False,
            "is_song": False,
            "is_internal_monologue": False,
        }
    ]
    selected = tr._select_hydrogen_phase2_candidates(items, total_batches=6, episode_line_cap=115)
    assert len(selected) == 1
    notes = str(selected[0].get("notes") or "")
    assert "[Kondensacja AVT: przekroczono 22 CPS]" in notes
    assert "[Limit znaków: obecnie 57 zn. / 2.46s — skróć OBOWIĄZKOWO do <= 51 zn.]" in notes

    m_lim = re.search(r"do <= (\d+) zn\.\]", notes)
    assert m_lim is not None
    target_max = int(m_lim.group(1))
    assert target_max <= int(dur_s * 22.0)
    assert target_max == 51


# =============================================================================
# TEST 2: _same_k15_character matches separate surname & given-name alias records
# =============================================================================


@pytest.mark.unit
def test_16_1e_same_k15_character_resolves_surname_and_given_name_records(tmp_path):
    from series_memory import SeriesBible
    from translator import _same_k15_character

    sb = SeriesBible(anime_title="SeriaSame161e", storage_dir=tmp_path)
    sb.data["characters"] = {
        "Alex Mercer": {
            "name": "Alex Mercer",
            "gender": "MALE",
            "priority": "P0",
            "has_verified_gender": True,
            "confidence": 0.98,
            "source": "anilist",
            "aliases": ["ALEX", "Alex Mercer"],
        },
        "MERCER": {
            "name": "MERCER",
            "gender": "MALE",
            "priority": "P0",
            "has_verified_gender": True,
            "confidence": 0.95,
            "source": "series_bible_p0",
            "aliases": ["MERCER"],
        },
    }

    assert _same_k15_character("MERCER", "ALEX", sb) is True
    assert _same_k15_character("ALEX", "MERCER", sb) is True
    assert _same_k15_character("MERCER", "Alex Mercer", sb) is True


# =============================================================================
# TEST 3: Siblings sharing surname & opposite-gender surname stay distinct
# =============================================================================


@pytest.mark.unit
def test_16_1e_same_k15_character_keeps_siblings_and_opposite_gender_distinct(tmp_path):
    from series_memory import SeriesBible
    from translator import _same_k15_character

    sb = SeriesBible(anime_title="SeriaSiblings161e", storage_dir=tmp_path)
    sb.data["characters"] = {
        "Alex Mercer": {
            "name": "Alex Mercer",
            "gender": "MALE",
            "priority": "P0",
            "has_verified_gender": True,
            "confidence": 0.98,
            "source": "anilist",
            "aliases": ["ALEX", "Alex Mercer"],
        },
        "Dana Mercer": {
            "name": "Dana Mercer",
            "gender": "FEMALE",
            "priority": "P0",
            "has_verified_gender": True,
            "confidence": 0.98,
            "source": "anilist",
            "aliases": ["DANA", "Dana Mercer"],
        },
        "Victor Mercer": {
            "name": "Victor Mercer",
            "gender": "MALE",
            "priority": "P0",
            "has_verified_gender": True,
            "confidence": 0.98,
            "source": "anilist",
            "aliases": ["VICTOR", "Victor Mercer"],
        },
        "MERCER": {
            "name": "MERCER",
            "gender": "FEMALE",
            "priority": "P0",
            "has_verified_gender": True,
            "confidence": 0.95,
            "source": "series_bible_p0",
            "aliases": ["MERCER"],
        },
    }

    # Siblings sharing surname (opposite gender & same gender) MUST stay False
    assert _same_k15_character("Alex Mercer", "Dana Mercer", sb) is False
    assert _same_k15_character("Alex Mercer", "Victor Mercer", sb) is False
    # Conflicting gender surname record vs full-name record MUST return False
    assert _same_k15_character("MERCER", "Alex Mercer", sb) is False
    assert _same_k15_character("MERCER", "ALEX", sb) is False


# =============================================================================
# TEST 4: _collect_local_addressee_candidates does not add speaker's own surname
# =============================================================================


@pytest.mark.unit
def test_16_1e_collect_candidates_excludes_speakers_own_surname_in_dyad(tmp_path):
    from series_memory import SeriesBible
    from translator import _collect_local_addressee_candidates

    sb = SeriesBible(anime_title="SeriaDyad161e", storage_dir=tmp_path)
    sb.data["characters"] = {
        "Alex Mercer": {
            "name": "Alex Mercer",
            "gender": "MALE",
            "priority": "P0",
            "has_verified_gender": True,
            "confidence": 0.98,
            "source": "anilist",
            "aliases": ["ALEX", "Alex Mercer"],
        },
        "MERCER": {
            "name": "MERCER",
            "gender": "MALE",
            "priority": "P0",
            "has_verified_gender": True,
            "confidence": 0.95,
            "source": "series_bible_p0",
            "aliases": ["MERCER"],
        },
        "CLAIRE": {
            "name": "CLAIRE",
            "gender": "FEMALE",
            "priority": "P0",
            "has_verified_gender": True,
            "confidence": 0.98,
            "source": "anilist",
            "aliases": ["CLAIRE"],
        },
    }

    ev0 = pysubs2.SSAEvent(start=1000, end=2600, name="CLAIRE", text="Mercer, are you sure about this?")
    ev1 = pysubs2.SSAEvent(start=2800, end=4200, name="ALEX", text="Did you check the lock?")
    batch = [
        (0, ev0, ev0.text, ""),
        (1, ev1, ev1.text, ""),
    ]

    cands = _collect_local_addressee_candidates(
        batch_events=batch,
        curr_pos=1,
        curr_speaker="ALEX",
        series_bible=sb,
    )
    cand_names = [c["name"] for c in cands]
    cand_genders = {c["gender"] for c in cands if c["gender"] in ("MASCULINE", "FEMININE")}

    assert "MERCER" not in cand_names, f"Speaker's own surname leaked into addressee candidates: {cands}"
    assert "CLAIRE" in cand_names
    # Only FEMININE candidate present -> never triggers mixed-gender CHECK_2P_GENDER
    assert cand_genders == {"FEMININE"}


# =============================================================================
# TEST 5: Dialogue <= 22 CPS does NOT receive '[Limit znaków: ...]' note
# =============================================================================


@pytest.mark.unit
def test_16_1e_dialogue_at_or_below_22_cps_receives_no_char_limit_note():
    tr = _make_translator_stub()
    # 30 chars / 2.00s = 15.0 CPS <= 22.0
    pl_ok = "Wszystko jest już pod kontrolą."
    items = [
        {
            "id": 1,
            "orig_idx": 1,
            "start_ms": 0,
            "end_ms": 2000,
            "duration_s": 2.0,
            "speaker": "Alex",
            "en": "Everything is under control now.",
            "pl": pl_ok,
            "notes": "",
            "calque_score": 0.80,  # forces F2 selection without CPS > 22
            "is_blind_draft": True,
            "is_sign": False,
            "is_song": False,
            "is_internal_monologue": False,
        }
    ]
    selected = tr._select_hydrogen_phase2_candidates(items, total_batches=6, episode_line_cap=115)
    assert len(selected) == 1
    notes = str(selected[0].get("notes") or "")
    assert "[Limit znaków:" not in notes
    assert "[Kondensacja AVT: przekroczono 22 CPS]" not in notes

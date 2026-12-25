# -*- coding: utf-8 -*-
"""
Standard 16.0c Test Suite (Z1-pure, 100% offline, 0.00 PLN):
1. Addressee SSOT & Confidence Monotonicity (conflict -> 0.0, forward_lookahead cap <= 0.75, turn-continuation shield)
2. Profiler Mega-Sequence Decoupling (Sticky T-V local window + Path 1 clear + thread safety, K15 local sub-scene guard, mentor T-V)
3. Profiler [MM:SS] Timestamps + Versioned / SHA-256 Validated Atomic Cache
4. scene_discourse._detect_event_vocative & resolve_turn_addressee ('..., I mean.' guard + concrete dyad identity for 'Yes, ma'am!')
5. F2 Selector intra_turn_2p_gender_drift (+250, A1 pair notes, verifier P0 bypass) + K9 CPL>42 fix
"""

from __future__ import annotations

import concurrent.futures
import json
import threading
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import pysubs2
import pytest

import profiler as prof_mod
from profiler import DramaticSequence, EpisodeProfile, EpisodeProfiler
from scene_discourse import (
    SpeakerTurn,
    _detect_event_vocative,
    resolve_turn_addressee,
)
from series_memory import SeriesBible
from translator import (
    MultimodalTranslator,
    _apply_k15_dramatic_sequence_telemetry_guard,
    _compute_effective_target_confidence,
    _detect_intra_turn_2p_gender_drift,
    _extract_tv_directive_from_desc,
    _format_profiler_dialogue_sample,
)
from verifier import DialogueVerifier, _guard_phase2_regressions


def _make_bible(tmp_path: Path, name: str = "Synth160cSeries") -> SeriesBible:
    sb = SeriesBible(anime_title=name, storage_dir=tmp_path)
    sb.data["characters"] = {
        "Dorian": {"name": "Dorian", "gender": "MALE", "grammatical_gender": "MASCULINE", "priority": "P0", "has_verified_gender": True, "aliases": ["Dorian"]},
        "Kaelen White": {"name": "Kaelen White", "gender": "MALE", "grammatical_gender": "MASCULINE", "priority": "P0", "has_verified_gender": True, "aliases": ["Kaelen White", "Kaelen"]},
        "Liora": {"name": "Liora", "gender": "FEMALE", "grammatical_gender": "FEMININE", "priority": "P0", "has_verified_gender": True, "aliases": ["Liora"]},
        "Maren": {"name": "Maren", "gender": "FEMALE", "grammatical_gender": "FEMININE", "priority": "P0", "has_verified_gender": True, "aliases": ["Maren"]},
        "Vespera": {"name": "Vespera", "gender": "FEMALE", "grammatical_gender": "FEMININE", "priority": "P0", "has_verified_gender": True, "aliases": ["Vespera"]},
        "LordC": {"name": "LordC", "gender": "MALE", "grammatical_gender": "MASCULINE", "priority": "P0", "has_verified_gender": True, "aliases": ["LordC"]},
        "RivalF": {"name": "RivalF", "gender": "MALE", "grammatical_gender": "MASCULINE", "priority": "P0", "has_verified_gender": True, "aliases": ["RivalF"]},
    }
    sb.data["relations"] = {
        "Dorian -> LordC": "Zwrot: 'Panie LordC' [reżim: FORMALNY]",
        "Dorian -> RivalF": "Zwrot: 'ty' (rywale)",
    }
    sb._rebuild_actor_aliases_index()
    return sb


def _make_stub_translator(sb: SeriesBible) -> MultimodalTranslator:
    tr = MultimodalTranslator.__new__(MultimodalTranslator)
    tr.lock = threading.Lock()
    tr.series_bible = sb
    tr.character_registry = {
        k: ("mężczyzna" if v.get("gender") == "MALE" else "kobieta")
        for k, v in sb.data.get("characters", {}).items()
    }
    tr.FEMALE_ROLE_KEYWORDS = ["female", "kobieta", "dziewczyn", "żeńsk"]
    tr.MALE_ROLE_KEYWORDS = ["male", "mężczyzna", "chłopak", "męsk"]
    tr.scene_cuts_ms = []
    tr.black_intervals_ms = []
    tr.hard_scene_boundaries = []
    tr.episode_scene_genders = {}
    tr.episode_female_only_scenes = {}
    tr._sticky_tv_by_sequence = {}
    tr._sticky_tv_last_ms = {}
    tr.combined_glossary = {}
    return tr


# ==============================================================================
# 1. Addressee SSOT & Confidence Monotonicity
# ==============================================================================


@pytest.mark.unit
def test_compute_effective_target_confidence_conflict_returns_zero_and_caps_forward_lookahead():
    # Conflict between SceneDiscourseGraph target_speaker ("Dorian") and local lbl ("Liora (Kobieta)") -> MUST be 0.0!
    ev_conflict = pysubs2.SSAEvent(start=1000, end=3000, name="Maren", text="You are right.")
    ev_conflict.target_speaker = "Dorian"
    ev_conflict.target_confidence = 0.85
    ev_conflict.vocative_lock = False

    conf_conflict = _compute_effective_target_confidence(
        ev_conflict,
        line_addr_cat="kobieta",
        line_addr_lbl="Liora (Kobieta)",
    )
    assert conf_conflict == 0.0, f"Conflicting addressee sources must return 0.0, never 0.95; got {conf_conflict}"

    # Unconfirmed forward_lookahead without SceneDiscourseGraph confirmation -> capped at <= 0.75
    ev_fla = pysubs2.SSAEvent(start=4000, end=6000, name="Maren", text="Come here.")
    ev_fla.target_speaker = None
    ev_fla.target_confidence = 0.0
    ev_fla.vocative_lock = False
    ev_fla._addr_resolution_source = "forward_lookahead"

    conf_fla = _compute_effective_target_confidence(
        ev_fla,
        line_addr_cat="mężczyzna",
        line_addr_lbl="Dorian (Mężczyzna)",
    )
    assert conf_fla <= 0.75

    # Explicit vocative_lock still overrides cleanly to 0.98
    ev_voc = pysubs2.SSAEvent(start=7000, end=9000, name="Maren", text="Liora, come here!")
    ev_voc.target_speaker = "Dorian"
    ev_voc.vocative_lock = True
    assert _compute_effective_target_confidence(ev_voc, "kobieta", "Liora (Kobieta)") == pytest.approx(0.98)


@pytest.mark.unit
def test_resolve_line_addressee_blocks_forward_lookahead_hijack_during_same_speaker_turn(tmp_path: Path):
    sb = _make_bible(tmp_path)
    tr = _make_stub_translator(sb)

    # Case A: Same speaker ("Liora") continues turn (gap 400ms <= 2500ms) with SceneDiscourseGraph conf=0.80 -> Dorian,
    # followed immediately by a 3rd interrupting speaker ("Maren"). Must NOT hijack to Maren!
    ev0 = pysubs2.SSAEvent(start=10000, end=12000, name="Liora", text="Listen to what I found.")
    ev0.target_speaker = "Dorian"
    ev0.target_gender = "MALE"
    ev0.target_confidence = 0.80

    ev1 = pysubs2.SSAEvent(start=12400, end=14400, name="Liora", text="You have to be careful.")
    ev1.target_speaker = "Dorian"
    ev1.target_gender = "MALE"
    ev1.target_confidence = 0.80

    ev2 = pysubs2.SSAEvent(start=14700, end=16200, name="Maren", text="Hold on!")

    batch = [(i, ev, ev.text, "") for i, ev in enumerate((ev0, ev1, ev2))]
    cat, lbl = tr._resolve_line_addressee(
        event=ev1,
        raw_phase1_addressee=None,
        batch_events=batch,
        event_idx=1,
        clean_text=ev1.text,
        orig_idx=1,
    )
    assert cat == "mężczyzna"
    assert lbl is not None and "Dorian" in lbl and "Maren" not in lbl

    # Case B: Same-speaker continuation with NO prior target -> must return (None, None), NOT Maren from future!
    ev0_u = pysubs2.SSAEvent(start=20000, end=22000, name="Liora", text="Wait a moment.")
    ev1_u = pysubs2.SSAEvent(start=22500, end=24500, name="Liora", text="You missed something.")
    ev2_u = pysubs2.SSAEvent(start=24800, end=26000, name="Maren", text="Hey!")
    # Include male speaker Dorian in batch so 2b all-female cast fallback doesn't trigger
    ev3_u = pysubs2.SSAEvent(start=35000, end=37000, name="Dorian", text="Later scene.")
    batch_u = [(i, ev, ev.text, "") for i, ev in enumerate((ev0_u, ev1_u, ev2_u, ev3_u))]

    cat_u, lbl_u = tr._resolve_line_addressee(
        event=ev1_u,
        raw_phase1_addressee=None,
        batch_events=batch_u,
        event_idx=1,
        clean_text=ev1_u.text,
        orig_idx=1,
    )
    assert cat_u is None and lbl_u is None

    # Case C: Genuine turn opening (idx=0, NOT same-speaker continuation) allows Forward Lookahead with <= 0.75 cap
    ev_open = pysubs2.SSAEvent(start=50000, end=51500, name="Liora", text="Are you ready?")
    ev_reply = pysubs2.SSAEvent(start=51800, end=53200, name="Dorian", text="Always.")
    batch_open = [(0, ev_open, ev_open.text, ""), (1, ev_reply, ev_reply.text, "")]
    cat_o, lbl_o = tr._resolve_line_addressee(
        event=ev_open,
        raw_phase1_addressee=None,
        batch_events=batch_open,
        event_idx=0,
        clean_text=ev_open.text,
        orig_idx=0,
    )
    assert cat_o == "mężczyzna" and lbl_o and "Dorian" in lbl_o
    assert getattr(ev_open, "_addr_resolution_source", "") == "forward_lookahead"
    assert _compute_effective_target_confidence(ev_open, cat_o, lbl_o) <= 0.75


# ==============================================================================
# 2. Mega-Sequence Decoupling (Sticky T-V, K15, Thread Safety, Mentor T-V)
# ==============================================================================


@pytest.mark.unit
def test_sticky_tv_blocks_megasequence_bleed_clears_on_confirmed_switch_and_is_thread_safe(tmp_path: Path):
    sb = _make_bible(tmp_path)
    tr = _make_stub_translator(sb)

    mega_seq = DramaticSequence(
        sequence_name="FiveMinuteAct",
        time_range="00:00 - 05:00",
        dramatic_summary="Long multi-battle sequence.",
        dominant_tone="Tense",
        characters_present=["Dorian", "LordC", "RivalF", "Liora", "Maren"],
        female_only_scene=False,
        male_only_scene=False,
        topology_type="POLYLOGUE",
    )

    # Build a 40-line batch where LordC only speaks at line 0..1 (1s..4s), and Dorian speaks blind 2P at line 35 (95s)
    evs = [
        pysubs2.SSAEvent(start=1000, end=3000, name="Dorian", text="Right away, sir."),
        pysubs2.SSAEvent(start=3200, end=5000, name="LordC", text="Good."),
    ]
    for k in range(2, 35):
        t0 = 6000 + k * 2500
        evs.append(pysubs2.SSAEvent(start=t0, end=t0 + 2000, name="Maren" if k % 2 == 0 else "Liora", text="Keep pushing!"))
    evs.append(pysubs2.SSAEvent(start=95000, end=97000, name="Dorian", text="Do you think you can stop me?"))
    batch = [(i, ev, ev.text, "") for i, ev in enumerate(evs)]

    # Seed formal sticky memory on line 0 (Dorian -> LordC)
    seed = tr._resolve_sticky_tv_directive(
        speaker_name="Dorian",
        target_actor_name="LordC",
        eff_tgt_conf=0.95,
        clean_en=evs[0].text,
        batch_events=batch,
        curr_pos=0,
        active_seq=mega_seq,
        curr_start_ms=1000,
        curr_end_ms=3000,
    )
    assert seed is not None and seed[0] == "LordC" and seed[1].startswith("pan/pani")

    # Line 35 (90s later, >3 lines away): LordC is in mega_seq.characters_present, NOT in local ±3 / <=15s window -> MUST return None!
    leaked = tr._resolve_sticky_tv_directive(
        speaker_name="Dorian",
        target_actor_name=None,
        eff_tgt_conf=0.0,
        clean_en=evs[35].text,
        batch_events=batch,
        curr_pos=35,
        active_seq=mega_seq,
        curr_start_ms=95000,
        curr_end_ms=97000,
    )
    assert leaked is None, f"Sticky T-V must NOT bleed across 35 lines via active_seq.characters_present; got {leaked}"

    # Path 1 confirmed switch to informal/no-relation partner clears stale formal memory
    tr_clear = _make_stub_translator(sb)
    # Remove RivalF relation so _resolve_tv_address_form returns None (new non-formal interlocutor)
    sb.data["relations"].pop("Dorian -> RivalF", None)
    e0 = pysubs2.SSAEvent(start=1000, end=3000, name="Dorian", text="As you wish.")
    e1 = pysubs2.SSAEvent(start=3200, end=4500, name="LordC", text="Proceed.")
    e2 = pysubs2.SSAEvent(start=5000, end=7000, name="Dorian", text="Stay back, RivalF.")
    e3 = pysubs2.SSAEvent(start=7200, end=9000, name="Dorian", text="You won't win.")
    small_batch = [(i, ev, ev.text, "") for i, ev in enumerate((e0, e1, e2, e3))]

    assert tr_clear._resolve_sticky_tv_directive(
        speaker_name="Dorian", target_actor_name="LordC", eff_tgt_conf=0.95,
        clean_en=e0.text, batch_events=small_batch, curr_pos=0, active_seq=mega_seq,
        curr_start_ms=1000, curr_end_ms=3000,
    ) is not None
    # Confirmed switch to RivalF (conf=0.95, tv_hint=None) clears LordC from sticky memory
    assert tr_clear._resolve_sticky_tv_directive(
        speaker_name="Dorian", target_actor_name="RivalF", eff_tgt_conf=0.95,
        clean_en=e2.text, batch_events=small_batch, curr_pos=2, active_seq=mega_seq,
        curr_start_ms=5000, curr_end_ms=7000,
    ) is None
    # Blind line e3 right after does NOT resurrect stale LordC (even though e1 is within ±3 lines!)
    assert tr_clear._resolve_sticky_tv_directive(
        speaker_name="Dorian", target_actor_name=None, eff_tgt_conf=0.0,
        clean_en=e3.text, batch_events=small_batch, curr_pos=3, active_seq=mega_seq,
        curr_start_ms=7200, curr_end_ms=9000,
    ) is None

    # Thread-safety stress test via ThreadPoolExecutor
    def _worker(idx_w: int) -> None:
        tr._resolve_sticky_tv_directive(
            speaker_name="Dorian",
            target_actor_name="LordC" if idx_w % 2 == 0 else None,
            eff_tgt_conf=0.95 if idx_w % 2 == 0 else 0.0,
            clean_en="Wait here.",
            batch_events=small_batch,
            curr_pos=0 if idx_w % 2 == 0 else 2,
            active_seq=mega_seq,
            curr_start_ms=1000 + idx_w * 50,
            curr_end_ms=1500 + idx_w * 50,
        )

    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as ex:
        list(ex.map(_worker, range(64)))


@pytest.mark.unit
def test_k15_local_all_female_subscene_not_forced_virile_by_megasequence_male(tmp_path: Path):
    sb = _make_bible(tmp_path)
    mega_seq = DramaticSequence(
        sequence_name="ParallelBattles",
        time_range="10:00 - 15:00",
        dramatic_summary="Four separate battles across the academy.",
        dominant_tone="Action",
        characters_present=["Dorian", "Liora", "Maren", "Vespera"],
        female_only_scene=False,
        male_only_scene=False,
        topology_type="POLYLOGUE",
    )
    local_fem_ctx = [
        {"speaker": "Liora", "speaker_gender": "FEMININE", "en_text": "Watch your flank!", "start_ms": 620000, "end_ms": 622000},
        {"speaker": "Maren", "speaker_gender": "FEMININE", "en_text": "Got it!", "start_ms": 622500, "end_ms": 624000},
    ]
    ev_local = pysubs2.SSAEvent(start=624500, end=626500, name="Vespera", text="You girls ready? We've got this!")
    ev_local.male_in_scene = False
    ev_local.scene_has_male_participant = False

    res = _apply_k15_dramatic_sequence_telemetry_guard(
        active_seq=mega_seq,
        en_text=ev_local.text,
        speaker_name="Vespera",
        speaker_gender_gram="FEMININE",
        target_name="Grupa Kobiet",
        target_gender_gram="FEMININE",
        target_conf=0.95,
        addressee_cat="grupa_kobiet",
        pl_grp="NON_VIRILE",
        you_grp="NON_VIRILE",
        polylogue="POLYLOGUE (n=3)",
        series_bible=sb,
        recent_spoken_context=local_fem_ctx,
        curr_start_ms=624500,
        event=ev_local,
    )
    assert res["you_grp"] == "NON_VIRILE"
    assert res["you_grp_forced"] is False
    assert res["pl_grp"] == "NON_VIRILE"


@pytest.mark.unit
def test_extract_tv_directive_mentor_vocative_vs_official_and_playful():
    # Pure mentor vocative without pan/pani, without [reżim: FORMALNY], and without official hierarchy -> None
    assert _extract_tv_directive_from_desc("Zwrot: 'Mistrzyni' (Uczeń i mistrzyni)") is None
    assert _extract_tv_directive_from_desc("Zwrot: 'Mistrzyni' (Uczeń i mentorka)") is None
    assert _extract_tv_directive_from_desc("Zwrot: 'Mistrzu' (Mentor i uczeń)") is None

    # Explicit [reżim: FORMALNY] or military/official hierarchy MUST stay pan/pani
    assert _extract_tv_directive_from_desc("Zwrot: 'Mistrzyni' (Uczeń i mistrzyni) [reżim: FORMALNY]") == "pan/pani (Mistrzyni)"
    assert _extract_tv_directive_from_desc("Zwrot: 'Kapitanie' (Podwładny i przełożony)") == "pan/pani (Kapitanie)"
    assert _extract_tv_directive_from_desc("Zwrot: 'Mistrzu' (Podwładny i przełożony)") == "pan/pani (Mistrzu)"

    # Playful peer relation preserves na ty (backward-compat 14.x-0)
    assert _extract_tv_directive_from_desc("Zwrot: 'Mistrzu' (Żartobliwa relacja uczennica-mistrz)") == "na ty (Mistrzu)"


# ==============================================================================
# 3. Profiler [MM:SS] Timestamps & Versioned Atomic Cache
# ==============================================================================


@pytest.mark.unit
def test_profiler_sample_formatting_has_mmss_and_cache_invalidates_on_sha_change(tmp_path: Path):
    ev1 = pysubs2.SSAEvent(start=1057000, end=1059000, name="Dorian", text="Master?")
    ev2 = pysubs2.SSAEvent(start=5000, end=7000, name="", text="Hello there.")
    sample = _format_profiler_dialogue_sample([(0, ev1, "Master?", ""), (1, ev2, "Hello there.", "")])
    assert "[17:37] Dorian: Master?" in sample
    assert "[00:05] Postać: Hello there." in sample

    # Mock Gemini client returning a valid EpisodeProfile JSON
    fake_profile_dict = EpisodeProfile(
        setting_and_era="Academy fantasy",
        dramatic_sequences=[
            DramaticSequence(
                sequence_name="Duel A",
                time_range="17:30 - 18:00",
                dramatic_summary="Short duel.",
                dominant_tone="Tense",
                characters_present=["Dorian", "Liora"],
            )
        ],
    ).model_dump()

    mock_resp = MagicMock()
    mock_resp.text = json.dumps(fake_profile_dict, ensure_ascii=False)
    gen_mock = MagicMock(return_value=mock_resp)
    mock_client = SimpleNamespace(models=SimpleNamespace(generate_content=gen_mock))
    mock_pool = SimpleNamespace(get_client=lambda: mock_client, clients=[mock_client])

    prof = EpisodeProfiler(client=mock_pool, model="gemini-4-hydrogen")
    cache_file = tmp_path / "ep01.profile.json"

    # 1. Cold run: calls API once, writes versioned atomic cache (no leftover .tmp)
    p1 = prof.profile_episode(subs_text_sample=sample, cache_path=str(cache_file))
    assert p1.setting_and_era == "Academy fantasy"
    assert gen_mock.call_count == 1
    assert cache_file.exists()
    assert not list(tmp_path.glob("*.tmp"))
    raw_cached = json.loads(cache_file.read_text(encoding="utf-8"))
    assert raw_cached["_cache_meta"]["version"] == prof_mod.PROFILE_CACHE_VERSION
    assert "sample_sha256" in raw_cached["_cache_meta"]

    # Verify prompt Section 8 mentions reading time_range from script timestamp prefixes
    sent_prompt = gen_mock.call_args.kwargs["contents"]
    assert "prefiksów znaczników czasu" in sent_prompt

    # 2. Warm hit with identical sample -> 0 additional API calls
    p2 = prof.profile_episode(subs_text_sample=sample, cache_path=str(cache_file))
    assert p2.setting_and_era == "Academy fantasy"
    assert gen_mock.call_count == 1

    # 3. Changed sample -> SHA-256 mismatch invalidates cache and regenerates
    sample_v2 = sample + "\n[18:05] Liora: It's over."
    prof.profile_episode(subs_text_sample=sample_v2, cache_path=str(cache_file))
    assert gen_mock.call_count == 2

    # 4. Stale legacy unversioned cache (no _cache_meta) against [MM:SS] timestamped sample -> invalidated!
    cache_file.write_text(json.dumps(fake_profile_dict, ensure_ascii=False), encoding="utf-8")
    prof.profile_episode(subs_text_sample=sample_v2, cache_path=str(cache_file))
    assert gen_mock.call_count == 3


# ==============================================================================
# 4. scene_discourse._detect_event_vocative & resolve_turn_addressee
# ==============================================================================


@pytest.mark.unit
def test_detect_event_vocative_rejects_i_mean_and_resolves_concrete_dyad_for_maam_sir(tmp_path: Path):
    sb = _make_bible(tmp_path)

    # 3rd-person clarifications MUST NOT return vocative or set vocative_lock
    for clar_line in (
        "Kaelen White, I mean.",
        "I mean Kaelen White.",
        "Kaelen, you know.",
        "Specifically Kaelen White.",
    ):
        voc_a, voc_g = _detect_event_vocative(clar_line, series_bible=sb, current_speaker="Liora")
        assert voc_a is None and voc_g is None, f"Should reject 3P clarification '{clar_line}', got {(voc_a, voc_g)}"

    # End-to-end turn check: "Kaelen White, I mean." must NOT vocative-lock onto Kaelen White
    t_clar = SpeakerTurn(
        speaker="Liora",
        events=[pysubs2.SSAEvent(start=1000, end=3000, name="Liora", text="Kaelen White, I mean.")],
    )
    resolve_turn_addressee(t_clar, series_bible=sb)
    assert t_clar.vocative_lock is False
    assert t_clar.target_speaker != "Kaelen White"

    # Active dyad with Liora (FEMALE): "Yes, ma'am!" preserves concrete target_speaker="Liora" (NOT bare "Ma'am")
    t_prev_f = SpeakerTurn(
        speaker="Liora",
        events=[pysubs2.SSAEvent(start=10000, end=12000, name="Liora", text="Hold the line!")],
    )
    t_reply_maam = SpeakerTurn(
        speaker="Dorian",
        events=[pysubs2.SSAEvent(start=12300, end=13500, name="Dorian", text="Yes, ma'am!")],
    )
    resolve_turn_addressee(t_reply_maam, previous_turn=t_prev_f, prior_turns=[t_prev_f], series_bible=sb)
    assert t_reply_maam.target_speaker == "Liora"
    assert t_reply_maam.target_gender == "FEMALE"
    assert t_reply_maam.vocative_lock is True
    assert t_reply_maam.target_confidence == pytest.approx(0.98)

    # Active dyad with Dorian (MALE): "Yes, sir!" preserves concrete target_speaker="Dorian" (NOT bare "Sir")
    t_prev_m = SpeakerTurn(
        speaker="Dorian",
        events=[pysubs2.SSAEvent(start=20000, end=22000, name="Dorian", text="Move out now!")],
    )
    t_reply_sir = SpeakerTurn(
        speaker="Maren",
        events=[pysubs2.SSAEvent(start=22300, end=23500, name="Maren", text="Yes, sir!")],
    )
    resolve_turn_addressee(t_reply_sir, previous_turn=t_prev_m, prior_turns=[t_prev_m], series_bible=sb)
    assert t_reply_sir.target_speaker == "Dorian"
    assert t_reply_sir.target_gender == "MALE"
    assert t_reply_sir.vocative_lock is True


# ==============================================================================
# 5. F2 Selector intra_turn_2p_gender_drift & Verifier Integration
# ==============================================================================


@pytest.mark.unit
def test_f2_selector_detects_and_escalates_intra_turn_2p_gender_drift_with_pair_notes():
    tr = MultimodalTranslator(api_key="mock_key_z1_test", model="gemini-4-hydrogen", enable_verifier=True)

    # 16 items so len > 10 (batch_cap=8); fill top slots with blind_draft so drift pair MUST bypass cap via hard_l1_gender_positions
    items = []
    for i in range(10):
        items.append(
            {
                "id": i + 1,
                "orig_idx": i + 1,
                "start_ms": i * 5000,
                "end_ms": i * 5000 + 2000,
                "speaker": f"Spk_{i}",
                "en": "Let us proceed calmly.",
                "pl": "Przejdźmy do tego spokojnie.",
                "is_blind_draft": True,
            }
        )

    # Pair 1 (positions 10 & 11): masculine past 'ulepszyłeś' + feminine copula adj 'jesteś co najwyżej przeciętna'
    items.append(
        {
            "id": 28,
            "orig_idx": 28,
            "start_ms": 60000,
            "end_ms": 62000,
            "speaker": "Kaelen",
            "en": "You improved your technique.",
            "pl": "Może i ulepszyłeś technikę.",
            "is_blind_draft": False,
        }
    )
    items.append(
        {
            "id": 29,
            "orig_idx": 29,
            "start_ms": 62500,
            "end_ms": 64500,
            "speaker": "Kaelen",
            "en": "Still, you are mediocre at best.",
            "pl": "Ale nadal jesteś co najwyżej przeciętna.",
            "is_blind_draft": False,
        }
    )

    # Pair 2 (positions 12 & 13): feminine past 'miałaś' + masculine past 'narzuciłeś'
    items.append(
        {
            "id": 257,
            "orig_idx": 257,
            "start_ms": 80000,
            "end_ms": 82000,
            "speaker": "Liora",
            "en": "You had no choice back then.",
            "pl": "Nie miałaś wtedy wyboru.",
            "is_blind_draft": False,
        }
    )
    items.append(
        {
            "id": 259,
            "orig_idx": 259,
            "start_ms": 82600,
            "end_ms": 84500,
            "speaker": "Liora",
            "en": "Yet you forced this burden on yourself.",
            "pl": "A jednak narzuciłeś sobie ten ciężar.",
            "is_blind_draft": False,
        }
    )

    # Negative controls:
    # (a) Vocative switches addressee -> NO drift
    items.append(
        {
            "id": 300,
            "orig_idx": 300,
            "start_ms": 100000,
            "end_ms": 102000,
            "speaker": "Dorian",
            "en": "Kaelen, you did well.",
            "pl": "Kaelen, dobrze to zrobiłeś.",
            "is_blind_draft": False,
        }
    )
    items.append(
        {
            "id": 301,
            "orig_idx": 301,
            "start_ms": 102300,
            "end_ms": 104000,
            "speaker": "Dorian",
            "en": "Liora, you were brave too.",
            "pl": "Liora, ty też byłaś dzielna.",
            "is_blind_draft": False,
        }
    )
    # (b) 2P plural (-liście / -łyście) -> NO singular gender drift
    items.append(
        {
            "id": 302,
            "orig_idx": 302,
            "start_ms": 120000,
            "end_ms": 122000,
            "speaker": "Maren",
            "en": "You all fought hard.",
            "pl": "Dzielnie walczyliście i nie poddałyście się.",
            "is_blind_draft": False,
        }
    )
    # (c) Quoted masculine inside feminine turn -> NO drift
    items.append(
        {
            "id": 303,
            "orig_idx": 303,
            "start_ms": 140000,
            "end_ms": 142000,
            "speaker": "Vespera",
            "en": "He said 'you failed', yet you survived.",
            "pl": "Powiedział \"zawiodłeś\", ale jednak przetrwałaś.",
            "is_blind_draft": False,
        }
    )

    raw_map = _detect_intra_turn_2p_gender_drift(items)
    assert set(raw_map.keys()) == {10, 11, 12, 13}
    assert raw_map[10] == [11] and raw_map[11] == [10]
    assert raw_map[12] == [13] and raw_map[13] == [12]

    selected = tr._select_hydrogen_phase2_candidates(items, total_batches=15, episode_line_cap=115)
    sel_by_id = {it["id"]: it for it in selected}

    for lid_a, lid_b in ((28, 29), (257, 259)):
        assert lid_a in sel_by_id and lid_b in sel_by_id
        for cur_id, other_id in ((lid_a, lid_b), (lid_b, lid_a)):
            it_s = sel_by_id[cur_id]
            assert it_s.get("has_intra_turn_2p_gender_drift") is True
            assert any(r.startswith("intra_turn_2p_gender_drift:+250") for r in it_s.get("f2_score_reasons", []))
            assert f"[Para spójności z #{other_id}: ujednolić rodzaj gramatyczny 2P" in it_s.get("notes", "")

    # Negative controls NOT flagged with intra_turn_2p_gender_drift
    for neg_id in (300, 301, 302, 303):
        orig_neg = next(it for it in items if it["id"] == neg_id)
        assert not any(r.startswith("intra_turn_2p_gender_drift:") for r in orig_neg.get("f2_score_reasons", []))

    # Verifier Category-5 blind-turn guard allows gender unification when has_intra_turn_2p_gender_drift=True
    guarded = _guard_phase2_regressions(
        f1_pl="A jednak narzuciłeś sobie ten ciężar.",
        refined_pl="A jednak narzuciłaś sobie ten ciężar.",
        source_en="Yet you forced this burden on yourself.",
        target_p0_gender=None,
        has_intra_turn_2p_gender_drift=True,
    )
    assert guarded == "A jednak narzuciłaś sobie ten ciężar."
    # Without the drift flag, Category-5 guard preserves F1 gender in a blind turn
    guarded_no_flag = _guard_phase2_regressions(
        f1_pl="A jednak narzuciłeś sobie ten ciężar.",
        refined_pl="A jednak narzuciłaś sobie ten ciężar.",
        source_en="Yet you forced this burden on yourself.",
        target_p0_gender=None,
        has_intra_turn_2p_gender_drift=False,
    )
    assert guarded_no_flag == "A jednak narzuciłeś sobie ten ciężar."

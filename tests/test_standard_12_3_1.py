# -*- coding: utf-8 -*-
r"""
Standard 12.3.1 Non-Tautological Z1-Pure Regression & Integration Suite (0.00 PLN).
Covers: K15 (D6/D8/D9 + female-only guard), K13 (bidirectional OBS-42), OBS-46, OBS-47,
K14 (-ałem nouns & instrumental prepositions), K16 (glossary word boundaries),
K12 (snap_subtitles_to_shot_cuts <= 22.0 CPS ceiling), and K17 (proper-noun \N orphan guard).
"""

import json
import threading
import types
from pathlib import Path

import pysubs2
import pytest

from avt_formatter import snap_subtitles_to_shot_cuts
from avt_linter import EpisodeQualityGate
from context_cache import ContextCacheManager
from profiler import DramaticSequence, EpisodeProfile
from series_memory import SeriesBible
from tools.audit_e1_gate import evaluate_episode_e1
from translator import (
    BatchTranslationResponse,
    LineTranslation,
    MultimodalTranslator,
    SceneDiagnosis,
    _apply_k15_dramatic_sequence_telemetry_guard,
    enforce_locked_glossary_terms,
    format_dry_telemetry_tag,
    sanitize_sub_text,
)
from verifier import DialogueVerifier, RefinedBatchResponse, RefinedLine


class _DummyPbar:
    def write(self, *args, **kwargs):
        pass

    def set_postfix_str(self, *args, **kwargs):
        pass


def _make_translator_stub(tmp_path: Path, sb: SeriesBible) -> MultimodalTranslator:
    tr = MultimodalTranslator(api_key="mock_key_z1_test", model="gemini-4-hydrogen", enable_verifier=False)
    tr.series_bible = sb
    tr.character_registry = {
        cname: (
            "mężczyzna"
            if str(cdata.get("gender", "")).upper() == "MALE"
            else ("kobieta" if str(cdata.get("gender", "")).upper() == "FEMALE" else "nieznana")
        )
        for cname, cdata in sb.data.get("characters", {}).items()
    }
    tr.combined_glossary = {}
    tr.scene_cuts_ms = []
    tr.episode_scene_genders = {}
    tr.episode_scene_polylogues = {}
    tr.scene_is_female_only = False
    tr.scene_has_male = False
    tr.actor_gender_consensus = {}
    tr.profiler = None
    tr.tm = None
    tr._batch0_cache_telemetry_reported = True
    tr.trace_dir = str(tmp_path)
    return tr


def _write_ass(path: Path, rows: list[tuple[int, int, str, str, str]]) -> Path:
    subs = pysubs2.SSAFile()
    for start_ms, end_ms, style, actor, text in rows:
        ev = pysubs2.SSAEvent(start=start_ms, end=end_ms, text=text)
        ev.style = style
        ev.name = actor
        subs.events.append(ev)
    subs.save(str(path), encoding="utf-8")
    return path


def _write_events(path: Path, recs: list[dict]) -> Path:
    with path.open("w", encoding="utf-8") as fh:
        for rec in recs:
            fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
    return path


def _make_synth_bible(tmp_path: Path, name: str = "SynthSeries1231") -> SeriesBible:
    sb = SeriesBible(name, storage_dir=tmp_path)
    sb.data["characters"]["Valeria"] = {
        "name": "Valeria",
        "gender": "FEMALE",
        "grammatical_gender": "FEMININE",
        "priority": "P0",
        "has_verified_gender": True,
        "aliases": ["Valeria"],
    }
    sb.data["characters"]["Mila"] = {
        "name": "Mila",
        "gender": "FEMALE",
        "grammatical_gender": "FEMININE",
        "priority": "P0",
        "has_verified_gender": True,
        "aliases": ["Mila"],
    }
    sb.data["characters"]["Elena"] = {
        "name": "Elena",
        "gender": "FEMALE",
        "grammatical_gender": "FEMININE",
        "priority": "P0",
        "has_verified_gender": True,
        "aliases": ["Elena", "Elena Vance"],
    }
    sb.data["characters"]["Marcus"] = {
        "name": "Marcus",
        "gender": "MALE",
        "grammatical_gender": "MASCULINE",
        "priority": "P0",
        "has_verified_gender": True,
        "aliases": ["Marcus", "Marcus Reed"],
    }
    return sb


# ------------------------------------------------------------------------------
# 1. K15 (D6): Mixed POLYLOGUE blocks artificial 'Grupa Kobiet' & NON_VIRILE 2P
# ------------------------------------------------------------------------------
@pytest.mark.unit
def test_k15_d6_polylogue_mixed_blocks_grupa_kobiet_and_forces_virile_2p(tmp_path: Path):
    sb = _make_synth_bible(tmp_path)
    seq_mixed = DramaticSequence(
        sequence_name="Sekwencja 4: Negocjacje",
        time_range="00:15:30 - 00:22:30",
        dramatic_summary="Wielostronne rozmowy w obecności delegatów obu płci.",
        dominant_tone="Dyplomatyczny, napięty",
        characters_present=["Valeria", "Mila", "Marcus"],
        female_only_scene=False,
        male_only_scene=False,
        topology_type="POLYLOGUE",
    )
    res = _apply_k15_dramatic_sequence_telemetry_guard(
        active_seq=seq_mixed,
        en_text="Can you assist in our defection?",
        speaker_name="Valeria",
        speaker_gender_gram="FEMININE",
        target_name="Grupa Kobiet",
        target_gender_gram="FEMININE",
        target_conf=1.0,
        addressee_cat="grupa_kobiet",
        pl_grp="NON_VIRILE",
        you_grp="NON_VIRILE",
        polylogue="POLYLOGUE (n=9)",
        series_bible=sb,
    )
    tag = format_dry_telemetry_tag(
        speaker_gender="FEMININE",
        speaker_name="Valeria",
        target_gender=res["target_gender_gram"],
        target_confidence=res["target_conf"],
        target_name=res["target_name"],
        plural_group_gender=res["pl_grp"],
        plural_confidence=1.0,
        you_group_gender=res["you_grp"],
        you_group_confidence=1.0,
        polylogue=res["polylogue"],
        target_min_confidence=0.90,
    )
    assert "Adresat: Grupa Kobiet" not in tag
    assert "Grupa_2os_lm: VIRILE" in tag
    assert "Grupa_1os_lm: VIRILE" in tag
    assert "Scena: POLYLOGUE" in tag


# ------------------------------------------------------------------------------
# 2. K15 (D8): Strict DYAD blocks POLYLOGUE/VIRILE_2P & restores DYAD partner
# ------------------------------------------------------------------------------
@pytest.mark.unit
def test_k15_d8_dyad_blocks_polylogue_escalation_and_restores_dyad_partner(tmp_path: Path):
    sb = _make_synth_bible(tmp_path)
    seq_dyad = DramaticSequence(
        sequence_name="Sekwencja 2: Rozmowa na tarasie",
        time_range="00:03:30 - 00:06:00",
        dramatic_summary="Kameralny dialog dwójki głównych bohaterów.",
        dominant_tone="Kameralny, emocjonalny",
        characters_present=["Marcus Reed", "Elena Vance"],
        female_only_scene=False,
        male_only_scene=False,
        topology_type="DYAD",
    )
    res_spoken = _apply_k15_dramatic_sequence_telemetry_guard(
        active_seq=seq_dyad,
        en_text="You're strong. You fight without running away.",
        speaker_name="MARCUS",
        speaker_gender_gram="MASCULINE",
        target_name=None,
        target_gender_gram=None,
        target_conf=0.0,
        addressee_cat=None,
        pl_grp="VIRILE",
        you_grp="VIRILE",
        polylogue="POLYLOGUE (n=5)",
        is_internal_monologue=False,
        series_bible=sb,
    )
    tag = format_dry_telemetry_tag(
        speaker_gender="MASCULINE",
        speaker_name="MARCUS",
        target_gender=res_spoken["target_gender_gram"],
        target_confidence=res_spoken["target_conf"],
        target_name=res_spoken["target_name"],
        plural_group_gender=res_spoken["pl_grp"],
        plural_confidence=1.0,
        you_group_gender=res_spoken["you_grp"],
        you_group_confidence=1.0 if res_spoken["you_grp"] else 0.0,
        polylogue=res_spoken["polylogue"],
        target_min_confidence=0.90,
    )
    assert "Scena: DYAD" in tag
    assert "POLYLOGUE" not in tag
    assert "Grupa_2os_lm" not in tag
    assert "Adresat: Elena Vance (FEMININE)" in tag

    # Internal monologue inside DYAD must NOT get a forced external addressee
    res_thought = _apply_k15_dramatic_sequence_telemetry_guard(
        active_seq=seq_dyad,
        en_text="(She has no idea.)",
        speaker_name="MARCUS",
        speaker_gender_gram="MASCULINE",
        target_name=None,
        target_gender_gram=None,
        target_conf=0.0,
        addressee_cat=None,
        pl_grp="VIRILE",
        you_grp="VIRILE",
        polylogue="POLYLOGUE (n=5)",
        is_internal_monologue=True,
        series_bible=sb,
    )
    assert res_thought["polylogue"] == "DYAD"
    assert res_thought["you_grp"] is None
    assert res_thought["target_name"] is None


# ------------------------------------------------------------------------------
# 3. K15 (D9): Mixed POLYLOGUE + FEMALE speaker + 'we/our/us' -> VIRILE 1P
# ------------------------------------------------------------------------------
@pytest.mark.unit
def test_k15_d9_mixed_polylogue_female_speaker_we_forces_virile_1p_keeps_female_addressee(tmp_path: Path):
    sb = _make_synth_bible(tmp_path)
    seq_poly = DramaticSequence(
        sequence_name="Sekwencja 1: Narada",
        time_range="00:00:00 - 00:03:00",
        dramatic_summary="Narada zespołu śledczego.",
        dominant_tone="Służbowy",
        characters_present=["Valeria", "Mila", "Marcus"],
        female_only_scene=False,
        male_only_scene=False,
        topology_type="POLYLOGUE",
    )
    for en_cue in ("We'd track you down.", "We can finish this.", "We're heading out.", "This is our plan.", "Follow us."):
        res_we = _apply_k15_dramatic_sequence_telemetry_guard(
            active_seq=seq_poly,
            en_text=en_cue,
            speaker_name="Mila",
            speaker_gender_gram="FEMININE",
            target_name="Valeria",
            target_gender_gram="FEMININE",
            target_conf=1.0,
            addressee_cat="kobieta",
            pl_grp="NON_VIRILE",
            you_grp=None,
            polylogue="POLYLOGUE (n=4)",
            series_bible=sb,
        )
        assert res_we["pl_grp"] == "VIRILE", f"Failed on {en_cue!r}"
        assert res_we["target_name"] == "Valeria"

    # Without collective 1P cue, existing NON_VIRILE is not needlessly overridden
    res_no_we = _apply_k15_dramatic_sequence_telemetry_guard(
        active_seq=seq_poly,
        en_text="Wait right there.",
        speaker_name="Mila",
        speaker_gender_gram="FEMININE",
        target_name="Valeria",
        target_gender_gram="FEMININE",
        target_conf=1.0,
        addressee_cat="kobieta",
        pl_grp="NON_VIRILE",
        you_grp=None,
        polylogue="POLYLOGUE (n=4)",
        series_bible=sb,
    )
    assert res_no_we["pl_grp"] == "NON_VIRILE"


# ------------------------------------------------------------------------------
# 4. K15 Anti-regression: female_only_scene == True preserves NON_VIRILE
# ------------------------------------------------------------------------------
@pytest.mark.unit
def test_k15_female_only_scene_true_preserves_non_virile_untouched(tmp_path: Path):
    sb = _make_synth_bible(tmp_path)
    seq_fem_only = DramaticSequence(
        sequence_name="Sekwencja 7: Tylko kobiety",
        time_range="00:20:00 - 00:23:00",
        dramatic_summary="Rozmowa wyłącznie bohaterek.",
        dominant_tone="Swobodny",
        characters_present=["Valeria", "Mila"],
        female_only_scene=True,
        male_only_scene=False,
        topology_type="DYAD",
    )
    res = _apply_k15_dramatic_sequence_telemetry_guard(
        active_seq=seq_fem_only,
        en_text="We'd help all of you right now.",
        speaker_name="Valeria",
        speaker_gender_gram="FEMININE",
        target_name="Grupa Kobiet",
        target_gender_gram="FEMININE",
        target_conf=1.0,
        addressee_cat="grupa_kobiet",
        pl_grp="NON_VIRILE",
        you_grp="NON_VIRILE",
        polylogue="DYAD",
        series_bible=sb,
    )
    assert res["pl_grp"] == "NON_VIRILE"
    assert res["you_grp"] == "NON_VIRILE"
    assert res["target_name"] == "Grupa Kobiet"


# ------------------------------------------------------------------------------
# 5. K15 E2E: Real _prepare_batch_prompt (F1) & _process_phase1_only (F2)
# ------------------------------------------------------------------------------
@pytest.mark.unit
def test_k15_end_to_end_f1_prompt_and_f2_telemetry_apply_sequence_guards(tmp_path: Path, monkeypatch):
    sb = _make_synth_bible(tmp_path)
    tr = _make_translator_stub(tmp_path, sb)

    ep_profile = EpisodeProfile(
        setting_and_era="Współczesne miasto i akademia",
        relationship_notes="Marcus i Elena są partnerami.",
        dramatic_sequences=[
            DramaticSequence(
                sequence_name="Sekwencja A: Dyada",
                time_range="00:01:00 - 00:02:00",
                dramatic_summary="Dialog dwuosobowy.",
                dominant_tone="Szczery",
                characters_present=["Marcus", "Elena"],
                female_only_scene=False,
                male_only_scene=False,
                topology_type="DYAD",
            ),
            DramaticSequence(
                sequence_name="Sekwencja B: Polilog",
                time_range="00:03:00 - 00:05:00",
                dramatic_summary="Narada wieloosobowa.",
                dominant_tone="Zdecydowany",
                characters_present=["Mila", "Valeria", "Marcus"],
                female_only_scene=False,
                male_only_scene=False,
                topology_type="POLYLOGUE",
            ),
        ],
    )
    tr._active_episode_profile = ep_profile
    ev_d8 = pysubs2.SSAEvent(start=70000, end=73000, style="Default", name="Marcus", text="You're strong.")
    ev_d9 = pysubs2.SSAEvent(start=190000, end=193000, style="Default", name="Mila", text="We'd track you down.")
    ev_extra = pysubs2.SSAEvent(start=194000, end=196000, style="Default", name="Valeria", text="Right.")
    setattr(ev_d9, "target_speaker", "Valeria")
    setattr(ev_d9, "target_confidence", 1.0)
    tr.episode_scene_genders = {0: "mężczyzna", 1: "kobieta", 2: "kobieta"}
    tr.episode_scene_polylogues = {0: "POLYLOGUE (n=5)", 1: "POLYLOGUE (n=4)", 2: "POLYLOGUE (n=4)"}

    batch = [
        (0, ev_d8, ev_d8.text, ""),
        (1, ev_d9, ev_d9.text, ""),
        (2, ev_extra, ev_extra.text, ""),
    ]
    prompt_txt = tr._prepare_batch_prompt(
        batch_events=batch,
        history_context=[],
        episode_profile=ep_profile,
    )
    # Line 0 (D8 DYAD) must emit Scena: DYAD and restore Elena as Adresat
    assert "Scena: DYAD" in prompt_txt
    assert "Adresat: Elena (FEMININE)" in prompt_txt
    # Line 1 (D9 mixed POLYLOGUE) must emit Grupa_1os_lm: VIRILE
    assert "Grupa_1os_lm: VIRILE" in prompt_txt

    # F2 telemetry path via _process_phase1_only (mocking LLM call only)
    monkeypatch.setattr(tr, "_audit_batch_context_cache", lambda *a, **k: None)
    monkeypatch.setattr(
        tr,
        "_call_gemini_with_retry",
        lambda *a, **k: types.SimpleNamespace(
            scene_diagnosis=SceneDiagnosis(
                dramatic_context="Dialog w sekwencji",
                dialogue_flow="Płynny",
                audio_intent_check="Neutralny",
            ),
            characters_identified=[],
            scene_description="",
            translations=[
                types.SimpleNamespace(id=1, polish_text="Jesteś silna.", speaker_gender=None, addressee=None, speaker_name="Marcus"),
                types.SimpleNamespace(id=2, polish_text="Namierzylibyśmy cię.", speaker_gender=None, addressee=None, speaker_name="Mila"),
                types.SimpleNamespace(id=3, polish_text="Dobrze.", speaker_gender=None, addressee=None, speaker_name="Valeria"),
            ],
        ),
    )
    p1_res = tr._process_phase1_only(
        b_idx=1,
        batch=batch,
        untranslated_in_batch=batch,
        batches=[batch],
        video_path=None,
        is_ass=True,
        anime_meta=None,
        episode_profile=ep_profile,
        anime_context_str="",
        episode_profile_str="",
        series_bible_str="",
        manga_canon_str="",
        combined_glossary={},
        all_user_rules=[],
        translated_results={},
        history=[],
        pbar=_DummyPbar(),
    )
    it_d8 = p1_res["pass1_items"][0]
    it_d9 = p1_res["pass1_items"][1]
    assert "Scena: DYAD" in it_d8["telemetry_tag"]
    assert "Grupa_2os_lm" not in it_d8["telemetry_tag"]
    assert it_d8["addressee_label"] == "Elena"
    assert "Grupa_1os_lm: VIRILE" in it_d9["telemetry_tag"]


# ------------------------------------------------------------------------------
# 6. K13 Positive: Bidirectional OBS-42 Default/Main -> Italics/Flashback_Italics
# ------------------------------------------------------------------------------
@pytest.mark.unit
def test_k13_bidirectional_obs42_main_to_flashback_italics_triggers_on_sentence_end_or_flashback_shift():
    # Main (ellipsis) -> Flashback_Italics (lowercase after flashback shift & new EN sentence)
    prev_main = {
        "style": "Main",
        "speaker_name": "Elena",
        "start_ms": 437990,
        "end_ms": 440900,
        "pl": "Założyłam go, bo spędzamy dziś razem dzień...",
        "is_internal_monologue": False,
    }
    curr_fb = {
        "style": "Flashback_Italics",
        "speaker_name": "Elena",
        "start_ms": 443330,
        "end_ms": 445970,
        "en": r"Tomorrow's date with Marcus \Nis going to be wonderful.",
        "pl": "jutrzejsza randka z Marcusem będzie cudowna.",
        "is_internal_monologue": True,
    }
    assert MultimodalTranslator._is_speaker_change_lowercase(prev_main, curr_fb) is True

    # Default (full period) -> Italics (lowercase new EN sentence)
    prev_period = {
        "style": "Default",
        "speaker_name": "Elena",
        "start_ms": 1000,
        "end_ms": 2500,
        "pl": "To było wczoraj.",
        "is_internal_monologue": False,
    }
    curr_it = {
        "style": "Italics",
        "speaker_name": "Elena",
        "start_ms": 2600,
        "end_ms": 4200,
        "en": "I still remember every single word.",
        "pl": "wciąż pamiętam każde słowo.",
        "is_internal_monologue": True,
    }
    assert MultimodalTranslator._is_speaker_change_lowercase(prev_period, curr_it) is True

    # Classic Italics -> Default still triggers
    assert MultimodalTranslator._is_speaker_change_lowercase(
        {"style": "Italics", "speaker_name": "Elena", "start_ms": 1000, "end_ms": 2000, "pl": "W takim razie...", "is_internal_monologue": True},
        {"style": "Default", "speaker_name": "Elena", "start_ms": 2100, "end_ms": 4000, "en": "We cannot remain here long.", "pl": "nie możemy tu długo zostać.", "is_internal_monologue": False},
    ) is True


# ------------------------------------------------------------------------------
# 7. K13 Negative: Same-style continuations & fragments remain False
# ------------------------------------------------------------------------------
@pytest.mark.unit
def test_k13_bidirectional_obs42_preserves_same_style_continuations_and_fragments():
    # Same style Default -> Default after comma or no period
    assert MultimodalTranslator._is_speaker_change_lowercase(
        {"style": "Default", "speaker_name": "Elena", "start_ms": 1000, "end_ms": 2000, "pl": "Jeśli tak zrobisz,", "is_internal_monologue": False},
        {"style": "Default", "speaker_name": "Elena", "start_ms": 2050, "end_ms": 3500, "en": "tomorrow will be too late.", "pl": "jutro będzie już za późno.", "is_internal_monologue": False},
    ) is False

    # Same style Flashback_Italics -> Flashback_Italics after comma/ellipsis
    assert MultimodalTranslator._is_speaker_change_lowercase(
        {"style": "Flashback_Italics", "speaker_name": "Elena", "start_ms": 1000, "end_ms": 2000, "pl": "W tamtej chwili...", "is_internal_monologue": True},
        {"style": "Flashback_Italics", "speaker_name": "Elena", "start_ms": 2200, "end_ms": 3800, "en": "he walked away without a word.", "pl": "odszedł bez słowa.", "is_internal_monologue": True},
    ) is False

    # Default -> Italics (non-flashback) after comma must NOT false-trigger
    assert MultimodalTranslator._is_speaker_change_lowercase(
        {"style": "Default", "speaker_name": "Elena", "start_ms": 1000, "end_ms": 2000, "pl": "Wiem jedno,", "is_internal_monologue": False},
        {"style": "Italics", "speaker_name": "Elena", "start_ms": 2100, "end_ms": 3500, "en": "That path leads nowhere.", "pl": "ta ścieżka prowadzi donikąd.", "is_internal_monologue": True},
    ) is False

    # Track isolation (bottom vs top) P1 still holds
    assert MultimodalTranslator._is_speaker_change_lowercase(
        {"style": "Main", "speaker_name": "Elena", "start_ms": 1000, "end_ms": 2000, "pl": "Koniec zdania."},
        {"style": "Top", "speaker_name": "Marcus", "start_ms": 2100, "end_ms": 3500, "en": "Let's move.", "pl": "ruszajmy."},
    ) is False


# ------------------------------------------------------------------------------
# 8. OBS-46: Escaped \{\i1} strip & \Nie/\Na/\Nikt protection in sanitize_sub_text
# ------------------------------------------------------------------------------
@pytest.mark.unit
def test_obs46_escaped_italic_strip_and_sanitize_sub_text_protect_nie_and_stray_slashes():
    assert sanitize_sub_text(r"\{\i1}\Nie mam doświadczenia.\{\i0}") == r"{\i1}Nie mam doświadczenia.{\i0}"
    assert sanitize_sub_text(r"\Więc obiad i kolacja odpadają.\\") == "Więc obiad i kolacja odpadają."
    assert sanitize_sub_text(r"{\i1}\Nikt o tym nie wie.\{\i0}") == r"{\i1}Nikt o tym nie wie.{\i0}"
    assert sanitize_sub_text("\\Na pewno wrócimy.\\)") == "Na pewno wrócimy.)"
    # Real line break \N before preposition 'w' must NOT be corrupted to 'Nw'
    assert sanitize_sub_text(r"wejdzie\Nw Prąd Północny") == r"wejdzie\Nw Prąd Północny"


# ------------------------------------------------------------------------------
# 9. OBS-46: EQG Phase 7 preserves leading 'Nie' & strips stray backslashes
# ------------------------------------------------------------------------------
@pytest.mark.unit
def test_obs46_eqg_phase7_preserves_leading_nie_and_strips_stray_backslashes():
    subs = pysubs2.SSAFile()
    subs.events.append(
        pysubs2.SSAEvent(
            start=1000,
            end=5000,
            style="Flashback_Italics",
            name="Valeria",
            text="\\Nie mam doświadczenia\\Nw randkowaniu z dżentelmenami.\\",
        )
    )
    subs.events.append(
        pysubs2.SSAEvent(
            start=6000,
            end=9000,
            style="Main",
            name="Valeria",
            text=r"{\i1}\Nie mogę tak dalej.",
        )
    )
    fixed, _ = EpisodeQualityGate.audit_and_fix_entire_episode(subs, strict_positive_domain=True)
    assert fixed.events[0].text == r"Nie mam doświadczenia\Nw randkowaniu z dżentelmenami."
    assert not fixed.events[0].text.startswith("ie ")
    assert fixed.events[1].text == r"{\i1}Nie mogę tak dalej."


# ------------------------------------------------------------------------------
# 10. OBS-46: audit_e1_gate emits RED STRAY_BACKSLASH and passes clean ASS
# ------------------------------------------------------------------------------
@pytest.mark.unit
def test_obs46_audit_e1_gate_flags_stray_backslash_red_and_passes_clean_ass(tmp_path: Path):
    en_ass = _write_ass(
        tmp_path / "obs46.en.ass",
        [
            (1000, 3000, "Flashback_Italics", "Valeria", "So both are out."),
            (3100, 6000, "Flashback_Italics", "Valeria", "I have no experience."),
            (6100, 8000, "Default", "Valeria", "Clean sentence."),
        ],
    )
    pl_bad = _write_ass(
        tmp_path / "obs46_bad.pl.ass",
        [
            (1000, 3000, "Flashback_Italics", "Valeria", r"\{\i1}Więc oba odpadają.\{\i0}"),
            (3100, 6000, "Flashback_Italics", "Valeria", "\\Nie mam doświadczenia.\\"),
            (6100, 8000, "Default", "Valeria", r"Czyste zdanie.\NDruga linia."),
        ],
    )
    ev_p = _write_events(
        tmp_path / "obs46_events.jsonl",
        [
            {"stage": "cli_init", "payload": {"paths": {"subs_file": "obs46.en.ass"}, "models": {"f1": "gemini-4-hydrogen"}}},
            {"stage": "line_evolution", "payload": {"line_id": 0, "actor": "Valeria", "style": "Flashback_Italics", "en_text": "So both are out.", "linter_pl": r"\{\i1}Więc oba odpadają.\{\i0}"}},
            {"stage": "line_evolution", "payload": {"line_id": 1, "actor": "Valeria", "style": "Flashback_Italics", "en_text": "I have no experience.", "linter_pl": "\\Nie mam doświadczenia.\\"}},
            {"stage": "line_evolution", "payload": {"line_id": 2, "actor": "Valeria", "style": "Default", "en_text": "Clean sentence.", "linter_pl": r"Czyste zdanie.\NDruga linia."}},
        ],
    )
    res_bad = evaluate_episode_e1(ev_p, pl_bad, en_ass)
    sb_flags = [f for f in res_bad["red_flags"] if f["code"] == "STRAY_BACKSLASH"]
    assert res_bad["status"] == "RED" and res_bad["exit_code"] == 1
    assert [f["ass_idx"] for f in sb_flags] == [1, 2]

    pl_ok = _write_ass(
        tmp_path / "obs46_ok.pl.ass",
        [
            (1000, 3000, "Flashback_Italics", "Valeria", "Więc oba odpadają."),
            (3100, 6000, "Flashback_Italics", "Valeria", "Nie mam doświadczenia."),
            (6100, 8000, "Default", "Valeria", r"Czyste zdanie.\NDruga linia."),
        ],
    )
    res_ok = evaluate_episode_e1(ev_p, pl_ok, en_ass)
    assert not any(f["code"] == "STRAY_BACKSLASH" for f in res_ok["red_flags"])
    assert res_ok["status"] == "GREEN"


# ------------------------------------------------------------------------------
# 11. OBS-47: DialogueVerifier.verify_batch repairs \N\t, \N\r, \N\b, \N\f
# ------------------------------------------------------------------------------
@pytest.mark.unit
def test_obs47_verifier_verify_batch_repairs_control_chars_in_raw_json_and_parsed(monkeypatch):
    monkeypatch.setattr(ContextCacheManager, "get_or_create_cache", staticmethod(lambda *a, **k: "__IMPLICIT_CACHE_95__"))

    dv = DialogueVerifier.__new__(DialogueVerifier)
    dv.model = "gemini-4-hydrogen"
    dv.lock = threading.Lock()
    dv.current_episode_tokens = {"prompt": 0, "cached": 0, "output": 0}
    dv.client_pool = None
    dv.system_prompt = ""
    dv._thread_local = threading.local()

    # Case A: SDK response.parsed with literal ASCII control bytes (\t, \r, \b, \f) after \N
    class _ParsedClient:
        class models:
            @staticmethod
            def generate_content(**kw):
                return types.SimpleNamespace(
                    parsed=RefinedBatchResponse(
                        lines=[
                            RefinedLine(id=1, refined_pl="Czemu oni\\N\tak się zachowują?", changes_made="styl"),
                            RefinedLine(id=2, refined_pl="To prawda\\N\bo idziemy\\N\fajnie\\N\razem.", changes_made=""),
                        ]
                    ),
                    text="",
                    usage_metadata=None,
                )

    dv.client = _ParsedClient()
    dv.client_f2 = dv.client
    items = [
        {"id": 1, "en": "Why do they behave like that?", "pl": r"Czemu oni\Ntak się zachowują?", "style": "Default"},
        {"id": 2, "en": "Because we go together.", "pl": r"To prawda\Nbo idziemy\Nfajnie\Nrazem.", "style": "Default"},
    ]
    out_parsed = dv.verify_batch(items)
    assert out_parsed[0].refined_pl == r"Czemu oni\Ntak się zachowują?"
    # Even when healed text equals F1 draft, OBS-47 diagnostic note must survive normalize_phase2_line_and_reason
    assert "OBS-47" in (out_parsed[0].changes_made or "")
    assert out_parsed[1].refined_pl == r"To prawda\Nbo idziemy\Nfajnie\Nrazem."
    assert "OBS-47" in (out_parsed[1].changes_made or "")

    # Case B: Raw JSON string containing \\N\t, \\N\b, \\N\f, \\N\r escapes before json.loads
    class _RawJsonClient:
        class models:
            @staticmethod
            def generate_content(**kw):
                raw_json = (
                    '{"lines":['
                    '{"id":1,"refined_pl":"Czemu oni\\\\N\\tak się zachowują?","changes_made":""},'
                    '{"id":2,"refined_pl":"To prawda\\\\N\\bo idziemy\\\\N\\fajnie\\\\N\\razem.","changes_made":""}'
                    ']}'
                )
                return types.SimpleNamespace(parsed=None, text=raw_json, usage_metadata=None)

    dv.client = _RawJsonClient()
    dv.client_f2 = dv.client
    out_json = dv.verify_batch(items)
    assert out_json[0].refined_pl == r"Czemu oni\Ntak się zachowują?"
    assert out_json[1].refined_pl == r"To prawda\Nbo idziemy\Nfajnie\Nrazem."


# ------------------------------------------------------------------------------
# 12. OBS-47: sanitize_sub_text restores \t/\r/\b/\f after \N before collapse
# ------------------------------------------------------------------------------
@pytest.mark.unit
def test_obs47_sanitize_sub_text_and_crlf_preserve_characters_after_newline():
    assert sanitize_sub_text("Czemu oni\\N\tak?") == r"Czemu oni\Ntak?"
    assert sanitize_sub_text("To\\N\bo tak.") == r"To\Nbo tak."
    assert sanitize_sub_text("Wygląda\\N\fajnie.") == r"Wygląda\Nfajnie."
    assert sanitize_sub_text("Chodźmy\\N\razem.") == r"Chodźmy\Nrazem."
    # Lone stray control byte \x08 / \x0c stripped, legitimate \r\n handled cleanly
    assert "\x08" not in sanitize_sub_text("A\x08B\x0cC")


# ------------------------------------------------------------------------------
# 13. K14 Positive: -ałem nouns & instrumental prepositions yield 0 false RED
# ------------------------------------------------------------------------------
@pytest.mark.unit
def test_k14_audit_e1_gate_alem_nouns_and_instrumental_prepositions_no_false_red(tmp_path: Path):
    sb_dir = tmp_path / "series_memory"
    sb_dir.mkdir()
    lines = [
        ("We don't know about dairy.", "Nie wiem, jak z nabiałem,"),
        ("This happened with participation.", "Stało się to z naszym udziałem."),
        ("It is under the table.", "Leży pod stołem."),
        ("They wait in front of the squad.", "Czekają przed oddziałem."),
        ("Material was ready.", "Materiałem zajęłam się rano."),
    ]
    en_ass = _write_ass(
        tmp_path / "k14.en.ass",
        [(i * 2000, i * 2000 + 1800, "Default", "Mila", en_t) for i, (en_t, _) in enumerate(lines)],
    )
    pl_ass = _write_ass(
        tmp_path / "k14.pl.ass",
        [(i * 2000, i * 2000 + 1800, "Default", "Mila", pl_t) for i, (_, pl_t) in enumerate(lines)],
    )
    ev_p = _write_events(
        tmp_path / "k14_events.jsonl",
        [
            {"stage": "cli_init", "payload": {"paths": {"subs_file": "k14.en.ass"}, "models": {"f1": "gemini-4-hydrogen"}}},
            {
                "stage": "series_bible",
                "payload": {
                    "character_registry": {
                        "Mila": {"gender": "FEMALE", "grammatical_gender": "FEMININE", "priority": "P0", "has_verified_gender": True}
                    }
                },
            },
            *[
                {"stage": "line_evolution", "payload": {"line_id": i, "actor": "Mila", "style": "Default", "en_text": en_t, "linter_pl": pl_t}}
                for i, (en_t, pl_t) in enumerate(lines)
            ],
        ],
    )
    res = evaluate_episode_e1(ev_p, pl_ass, en_ass)
    assert not any(f["code"] == "GENDER_1P_MISMATCH" for f in res["red_flags"]), res["red_flags"]
    assert res["status"] == "GREEN"


# ------------------------------------------------------------------------------
# 14. K14 Negative: Real masculine 1P verbs spoken by P0 FEMALE still flag RED
# ------------------------------------------------------------------------------
@pytest.mark.unit
def test_k14_audit_e1_gate_still_flags_real_masculine_1p_verbs_by_female_speaker(tmp_path: Path):
    en_ass = _write_ass(
        tmp_path / "k14_bad.en.ass",
        [(0, 2000, "Default", "Mila", "I wondered whose daughter you are."), (2100, 4000, "Default", "Mila", "I went there early.")],
    )
    pl_ass = _write_ass(
        tmp_path / "k14_bad.pl.ass",
        [(0, 2000, "Default", "Mila", "Zastanawiałem się, czyją jesteś córką."), (2100, 4000, "Default", "Mila", "Poszedłem tam wcześnie.")],
    )
    ev_p = _write_events(
        tmp_path / "k14_bad_events.jsonl",
        [
            {"stage": "cli_init", "payload": {"paths": {"subs_file": "k14_bad.en.ass"}, "models": {"f1": "gemini-4-hydrogen"}}},
            {
                "stage": "series_bible",
                "payload": {
                    "character_registry": {
                        "Mila": {"gender": "FEMALE", "grammatical_gender": "FEMININE", "priority": "P0", "has_verified_gender": True}
                    }
                },
            },
            {"stage": "line_evolution", "payload": {"line_id": 0, "actor": "Mila", "style": "Default", "en_text": "I wondered whose daughter you are.", "linter_pl": "Zastanawiałem się, czyją jesteś córką."}},
            {"stage": "line_evolution", "payload": {"line_id": 1, "actor": "Mila", "style": "Default", "en_text": "I went there early.", "linter_pl": "Poszedłem tam wcześnie."}},
        ],
    )
    res = evaluate_episode_e1(ev_p, pl_ass, en_ass)
    g1p = [f for f in res["red_flags"] if f["code"] == "GENDER_1P_MISMATCH"]
    assert res["status"] == "RED" and [f["ass_idx"] for f in g1p] == [1, 2]


# ------------------------------------------------------------------------------
# 15. K16: Unicode word boundaries in enforce_locked_glossary_terms
# ------------------------------------------------------------------------------
@pytest.mark.unit
def test_k16_word_boundaries_in_enforce_locked_glossary_terms_block_substrings():
    glossary = [
        {"term_en": "Ball", "translation_pl": "ball"},
        {"term_en": "Out", "translation_pl": "aut"},
        {"term_en": "War", "translation_pl": "Wojna"},
    ]
    # Substrings ('fastball', 'without', 'warning') must NOT trigger F1 rollback
    res_fastball = enforce_locked_glossary_terms(
        en_text="A more powerful fastball than before, without any warning.",
        candidate_pl="Mocniejszy fastball niż wcześniej, bez żadnego ostrzeżenia.",
        glossary_entries=glossary,
        phase1_pl="Mocniejszy ball niż wcześniej, bez autu.",
    )
    assert res_fastball == "Mocniejszy fastball niż wcześniej, bez żadnego ostrzeżenia."

    # Standalone 'Out' inside PL must not be falsely satisfied by 'autobus'
    res_aut = enforce_locked_glossary_terms(
        en_text="That runner is out!",
        candidate_pl="Ten biegacz wsiadł do autobusu!",
        glossary_entries=glossary,
        phase1_pl="Ten biegacz ma aut!",
    )
    assert res_aut == "Ten biegacz ma aut!"


# ------------------------------------------------------------------------------
# 16. K16: F1 prompt pinning & F2 canonical_glossary:+30 use word boundaries
# ------------------------------------------------------------------------------
@pytest.mark.unit
def test_k16_f1_pinning_and_f2_canonical_glossary_scorer_enforce_word_boundaries(tmp_path: Path):
    sb = _make_synth_bible(tmp_path)
    tr = _make_translator_stub(tmp_path, sb)
    tr.combined_glossary = {"Ball": "ball", "War": "Wojna"}

    ev_sub = pysubs2.SSAEvent(start=1000, end=3000, style="Default", name="Marcus", text="A more powerful fastball without warning!")
    ev_word = pysubs2.SSAEvent(start=4000, end=6000, style="Default", name="Marcus", text="Wait for a ball during the war.")

    prompt_sub = tr._prepare_batch_prompt(batch_events=[(0, ev_sub, ev_sub.text, "")], history_context=[])
    assert "'Ball' => 'ball'" not in prompt_sub
    assert "'War' => 'Wojna'" not in prompt_sub

    prompt_word = tr._prepare_batch_prompt(batch_events=[(0, ev_word, ev_word.text, "")], history_context=[])
    assert "'Ball' => 'ball'" in prompt_word
    assert "'War' => 'Wojna'" in prompt_word

    # F2 scorer should NOT award canonical_glossary:+30 for substring 'fastball' vs standalone 'ball'
    item_sub = {
        "id": 1,
        "en": ev_sub.text,
        "pl": "Mocniejszy fastball bez ostrzeżenia!",
        "duration_s": 2.0,
        "cps": 18.0,
        "canonical_glossary_term": "",
    }
    _, _, reasons_sub = tr._score_phase2_editorial_risk_detailed(item_sub)
    assert not any(r.startswith("canonical_glossary:") for r in reasons_sub)


# ------------------------------------------------------------------------------
# 17. K12: snap_subtitles_to_shot_cuts blocks start/end snaps > 22.0 CPS
# ------------------------------------------------------------------------------
@pytest.mark.unit
def test_k12_snap_subtitles_to_shot_cuts_blocks_cps_above_22_on_start_and_end_snaps():
    # 18 chars over 900ms = 20.0 CPS (<= 22.0). Start cut +140ms (760ms -> 23.7 CPS) & end cut 860ms (22.5 CPS) must be blocked!
    ev = pysubs2.SSAEvent(start=1000, end=1900, text="Nie patrz na nich!")
    snap_subtitles_to_shot_cuts([ev], shot_cuts_ms=[1140, 1840], max_snap_gap_ms=350)
    assert ev.start == 1000
    assert ev.end == 1900

    # Pure end-snap shrinking duration into > 22.0 CPS must also be blocked
    ev_end = pysubs2.SSAEvent(start=5000, end=5950, text="Bardzo szybka kwestia.")
    snap_subtitles_to_shot_cuts([ev_end], shot_cuts_ms=[5850], max_snap_gap_ms=350)
    assert ev_end.end == 5950


# ------------------------------------------------------------------------------
# 18. K12 Negative/Regression: safe snapping within <= 22.0 CPS still works
# ------------------------------------------------------------------------------
@pytest.mark.unit
def test_k12_snap_subtitles_to_shot_cuts_allows_safe_lengthening_and_under_22_cps():
    ev_long = pysubs2.SSAEvent(start=1050, end=3000, text="Nie patrz na nich!")
    snap_subtitles_to_shot_cuts([ev_long], shot_cuts_ms=[1000, 3100], max_snap_gap_ms=200)
    assert ev_long.start == 1000
    assert ev_long.end == 3060

    class _DummyEvent:
        def __init__(self, start: int, end: int):
            self.start = start
            self.end = end

    dummy = _DummyEvent(1050, 2900)
    snap_subtitles_to_shot_cuts([dummy], shot_cuts_ms=[1000, 3000], max_snap_gap_ms=200)
    assert dummy.start == 1000
    assert dummy.end == 2960


# ------------------------------------------------------------------------------
# 19. K17: EQG Phase 7 prevents orphan preposition after proper-noun \N shift
# ------------------------------------------------------------------------------
@pytest.mark.unit
def test_k17_eqg_phase7_prevents_orphan_preposition_after_proper_noun_newline_shift(tmp_path: Path):
    subs = pysubs2.SSAFile()
    subs.events.append(
        pysubs2.SSAEvent(
            start=15700,
            end=19800,
            style="Default",
            name="Marcus",
            text=r"wejdzie w Prąd\NPółnocny tuż przy wybrzeżu.",
        )
    )
    subs.events.append(
        pysubs2.SSAEvent(
            start=20000,
            end=23000,
            style="Default",
            name="Marcus",
            text=r"Spotkamy się wszyscy w\NŚwiątyni Ognia.",
        )
    )
    fixed, _ = EpisodeQualityGate.audit_and_fix_entire_episode(
        subs,
        custom_glossary={"Northern Current": "Prąd Północny"},
        enforce_line_split=True,
        strict_positive_domain=True,
    )
    assert fixed.events[0].text == r"wejdzie\Nw Prąd Północny tuż przy wybrzeżu."
    assert " Nw " not in fixed.events[0].text
    assert fixed.events[1].text == r"Spotkamy się wszyscy\Nw Świątyni Ognia."

    en_ass = _write_ass(
        tmp_path / "k17.en.ass",
        [(15700, 19800, "Default", "Marcus", "we expect it to follow the Northern Current close to shore."), (20000, 23000, "Default", "Marcus", "Let us all meet at the Fire Temple.")],
    )
    pl_ass = _write_ass(
        tmp_path / "k17.pl.ass",
        [(15700, 19800, "Default", "Marcus", fixed.events[0].text), (20000, 23000, "Default", "Marcus", fixed.events[1].text)],
    )
    ev_p = _write_events(
        tmp_path / "k17_events.jsonl",
        [
            {"stage": "cli_init", "payload": {"paths": {"subs_file": "k17.en.ass"}, "models": {"f1": "gemini-4-hydrogen"}}},
            {"stage": "line_evolution", "payload": {"line_id": 0, "actor": "Marcus", "style": "Default", "en_text": "we expect it to follow the Northern Current close to shore.", "linter_pl": fixed.events[0].text}},
            {"stage": "line_evolution", "payload": {"line_id": 1, "actor": "Marcus", "style": "Default", "en_text": "Let us all meet at the Fire Temple.", "linter_pl": fixed.events[1].text}},
        ],
    )
    res_e1 = evaluate_episode_e1(ev_p, pl_ass, en_ass)
    assert not any(f["code"] == "ORPHAN_LINE_BREAK" for f in res_e1["amber_flags"])
    assert res_e1["status"] == "GREEN"

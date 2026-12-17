# -*- coding: utf-8 -*-
"""
Regression tests for Standard 14.x-0 (0a -> 0b -> 0c -> 0d -> 0e).
100% Z1-pure (zero anime/character proper names, zero network calls).
"""

import json
from pathlib import Path
import sys
from types import SimpleNamespace

import pysubs2

_TOOLS_DIR = str(Path(__file__).resolve().parent.parent / "tools")
if _TOOLS_DIR not in sys.path:
    sys.path.insert(0, _TOOLS_DIR)

from audit_e1_gate import (
    _PL_FORMAL_TV_RE,
    _PL_INFORMAL_TV_RE,
    _find_corrupted_n_prefix_token,
    _find_dropped_dialogue_number,
    _has_corrupted_double_backslash_n,
    evaluate_episode_e1,
)
from avt_formatter import _is_proper_name_pair_split, split_subtitle_syntactically
from profiler import _sanitize_brief_declension_summary, format_lean_episode_brief
from series_memory import (
    EntityCategory,
    SeriesBible,
    _is_multi_speaker_delimited_tag,
    extract_clean_speaker_name,
    generate_polish_name_declension,
    sanitize_toponymic_preposition_governance,
)
from style_matrix import EventRole, StyleMatrixReport, analyze_subtitles
from translator import (
    MultimodalTranslator,
    _extract_tv_directive_from_desc,
    _resolve_tv_address_form,
)


def test_14x0a_playful_peer_titular_nickname_resolves_to_na_ty_while_formal_stays_pan_pani():
    assert (
        _extract_tv_directive_from_desc("Zwrot: 'Mistrzu' (Żartobliwa relacja uczennica-mistrz)")
        == "na ty (Mistrzu)"
    )
    assert (
        _extract_tv_directive_from_desc("Zwrot: 'Mistrzu' (Uczennica i mentor w sprawach sercowych)")
        == "na ty (Mistrzu)"
    )

    # Profile relationship tuple with relationship_type propagated through _resolve_tv_address_form
    ep_profile = SimpleNamespace(
        characters=[
            SimpleNamespace(
                speaker="StudentA",
                listener="MentorB",
                address_form="Mistrzu",
                relationship_type="Żartobliwa relacja uczennica-mistrz",
            )
        ]
    )
    assert _resolve_tv_address_form("StudentA", "MentorB", series_bible=None, episode_profile=ep_profile) == "na ty (Mistrzu)"

    # True formal titular / explicit pan/pani remain formal
    assert (
        _extract_tv_directive_from_desc("Zwrot: 'Kapitanie' (Podwładny i przełożony)")
        == "pan/pani (Kapitanie)"
    )
    assert (
        _extract_tv_directive_from_desc("Zwrot: 'Panie Janie' (Żartobliwa relacja)")
        == "pan/pani (Panie Janie)"
    )


def test_14x0b_informal_tv_regex_matches_extended_2p_verbs_and_excludes_false_positives():
    for positive in (
        "Dlaczego o to spytasz?",
        "Jeśli zniszczysz tę pieczęć, wszystko przepadnie.",
        "Co teraz uczynisz?",
        "Czy potrafisz to udowodnić?",
        "Czy mógłbyś otworzyć bramę?",
        "Natychmiast przestań!",
    ):
        assert _PL_INFORMAL_TV_RE.search(positive), f"Expected informal T-V match in: {positive}"

    for negative in (
        "To jest nasz dom.",
        "To wasz obowiązek.",
        "Wciśnij ten klawisz.",
        "Niech pan zapyta jutro.",
        "Proszę zaczekać tutaj.",
    ):
        assert not _PL_INFORMAL_TV_RE.search(negative), f"Unexpected informal T-V match in: {negative}"
    assert _PL_FORMAL_TV_RE.search("Niech pan zapyta jutro.")
    assert _PL_FORMAL_TV_RE.search("Proszę zaczekać tutaj.")


def test_14x0c_audio_f0_and_profiler_promote_unknown_p2_and_protect_p0_boy_and_collective(tmp_path):
    bible = SeriesBible(series_name="SynthAudioPromoteSeries", db_path=str(tmp_path / "synth_14x0c_bible.json"))
    bible.data["characters"] = {
        "Neran": {
            "name": "Neran",
            "description": "postać",
            "gender": "UNKNOWN",
            "grammatical_gender": "UNKNOWN",
            "has_verified_gender": False,
            "confidence": 0.50,
            "priority": "P2",
            "aliases": ["Neran"],
            "entity_category": EntityCategory.ANTHROPONYM.value,
        },
        "Soran": {
            "name": "Soran",
            "description": "postać",
            "gender": "UNKNOWN",
            "grammatical_gender": "UNKNOWN",
            "has_verified_gender": False,
            "confidence": 0.50,
            "priority": "P2",
            "aliases": ["Soran"],
            "entity_category": EntityCategory.ANTHROPONYM.value,
        },
        "HeroMale": {
            "name": "HeroMale",
            "description": "MĘŻCZYZNA (zweryfikowano z AniList)",
            "gender": "MALE",
            "grammatical_gender": "MASCULINE",
            "has_verified_gender": True,
            "confidence": 0.98,
            "priority": "P0",
            "aliases": ["HeroMale"],
            "entity_category": EntityCategory.ANTHROPONYM.value,
        },
        "VerifiedLady": {
            "name": "VerifiedLady",
            "description": "KOBIETA (zweryfikowano z AniList)",
            "gender": "FEMALE",
            "grammatical_gender": "FEMININE",
            "has_verified_gender": True,
            "confidence": 0.98,
            "priority": "P0",
            "aliases": ["VerifiedLady"],
            "entity_category": EntityCategory.ANTHROPONYM.value,
        },
        "TownCrowd": {
            "name": "TownCrowd",
            "description": "Rola zbiorowa / orszak / tło",
            "gender": "UNKNOWN",
            "grammatical_gender": "UNKNOWN",
            "has_verified_gender": False,
            "confidence": 0.50,
            "priority": "P2",
            "aliases": ["TownCrowd"],
            "entity_category": EntityCategory.ANTHROPONYM.value,
        },
        "IronRelic": {
            "name": "IronRelic",
            "description": "artefakt",
            "gender": "UNKNOWN",
            "grammatical_gender": "UNKNOWN",
            "has_verified_gender": False,
            "confidence": 0.50,
            "priority": "P2",
            "aliases": ["IronRelic"],
            "entity_category": "OBJECT",
        },
    }
    # Stale default male declension generated when gender was UNKNOWN
    bible.data["declensions"] = {
        "Neran": generate_polish_name_declension("Neran", "UNKNOWN"),
        "Soran": generate_polish_name_declension("Soran", "UNKNOWN"),
    }
    assert bible.data["declensions"]["Neran"]["N"] == "Neranem"
    assert bible.data["declensions"]["Soran"]["N"] == "Soranem"

    # 1. UNKNOWN/P2 consonantal name promoted via f0_audio -> FEMALE, FEMININE, P1, indeclinable declension
    assert bible.update_character_gender_from_audio("Neran", "FEMALE", source_label="f0_audio") is True
    rec_neran = bible.data["characters"]["Neran"]
    assert rec_neran["gender"] == "FEMALE"
    assert rec_neran["grammatical_gender"] == "FEMININE"
    assert rec_neran["priority"] == "P1"
    assert rec_neran["has_verified_gender"] is False
    assert rec_neran["confidence"] >= 0.80
    assert bible.data["declensions"]["Neran"]["N"] == "Neran"
    assert bible.data["declensions"]["Neran"]["D"] == "Neran"

    # 2. P0 MALE, Young <Male>, Boy, collective, and non-anthroponym are strictly protected
    assert bible.update_character_gender_from_audio("HeroMale", "FEMALE", source_label="f0_audio") is False
    assert bible.data["characters"]["HeroMale"]["gender"] == "MALE"
    assert bible.update_character_gender_from_audio("Young HeroMale", "FEMALE", source_label="f0_audio") is False
    assert bible.update_character_gender_from_audio("Boy A", "FEMALE", source_label="f0_audio") is False
    assert bible.update_character_gender_from_audio("TownCrowd", "FEMALE", source_label="f0_audio") is False
    assert bible.data["characters"]["TownCrowd"]["gender"] == "UNKNOWN"
    assert bible.update_character_gender_from_audio("IronRelic", "FEMALE", source_label="f0_audio") is False
    assert bible.data["characters"]["IronRelic"]["gender"] == "UNKNOWN"

    # 3. Profiler update_from_episode_profile promotes UNKNOWN/P2 -> FEMALE/P1 + rebuilds declension,
    #    while protecting P0 FEMALE against MALE overwrite and protecting collective roles
    bible.update_from_episode_profile(
        episode_name="Ep01",
        characters={
            "Soran": {"gender": "FEMALE", "description": "KOBIETA (urzędniczka)"},
            "VerifiedLady": {"gender": "MALE", "description": "MĘŻCZYZNA (błędny strzał)"},
            "TownCrowd": {"gender": "FEMALE", "description": "KOBIETA (tło)"},
        },
    )
    rec_soran = bible.data["characters"]["Soran"]
    assert rec_soran["gender"] == "FEMALE"
    assert rec_soran["grammatical_gender"] == "FEMININE"
    assert rec_soran["priority"] == "P1"
    assert bible.data["declensions"]["Soran"]["N"] == "Soran"
    assert bible.data["characters"]["VerifiedLady"]["gender"] == "FEMALE"
    assert bible.data["characters"]["TownCrowd"]["gender"] == "UNKNOWN"

    # 4. translator._arbitrate_speaker_gender persists f0_audio gender into SeriesBible + character_registry
    bible.data["characters"]["Kalen"] = {
        "name": "Kalen",
        "description": "postać",
        "gender": "UNKNOWN",
        "grammatical_gender": "UNKNOWN",
        "has_verified_gender": False,
        "confidence": 0.50,
        "priority": "P2",
        "aliases": ["Kalen"],
        "entity_category": EntityCategory.ANTHROPONYM.value,
    }
    bible.data["declensions"]["Kalen"] = generate_polish_name_declension("Kalen", "UNKNOWN")
    tr = MultimodalTranslator.__new__(MultimodalTranslator)
    tr.series_bible = bible
    tr.character_registry = {}
    tr.episode_scene_genders = {}
    tr.lock = None

    ev = pysubs2.SSAEvent(start=1000, end=3000, name="Kalen", style="Default", text="I understand.")
    res_g, alerts = tr._arbitrate_speaker_gender(
        event=ev,
        raw_phase1_gender="",
        batch_id=1,
        speaker_tags={1: "[GŁOS: wysoki tembr ~245 Hz]"},
        whisper_transcriptions={},
    )
    assert res_g == "kobieta"
    assert any("źródło=f0_audio" in a for a in alerts)
    assert bible.data["characters"]["Kalen"]["gender"] == "FEMALE"
    assert bible.data["characters"]["Kalen"]["priority"] == "P1"
    assert bible.data["declensions"]["Kalen"]["N"] == "Kalen"
    assert "kobieta" in tr.character_registry.get("Kalen", "").lower()


def test_14x0d_avt_formatter_protects_two_word_proper_name_pairs_and_cleans_space_before_newline():
    assert _is_proper_name_pair_split(["do", "nas", "Marek"], ["Nowak", "z"]) is True
    assert _is_proper_name_pair_split(["do", "nas", "Marek"], ["Nowak."]) is True
    assert _is_proper_name_pair_split(["Jan"], ["Kowalski", "przyszedł"]) is True
    assert _is_proper_name_pair_split(["Marek."], ["Nowak"]) is False
    assert _is_proper_name_pair_split(["Ale"], ["Jan", "przyszedł"]) is False
    assert _is_proper_name_pair_split(["Nie"], ["Jan", "Kowalski"]) is False
    assert _is_proper_name_pair_split(["KRZYK"], ["Nowak"]) is False

    # Mid-sentence two-word proper name near center must NEVER split between first & last name
    out_mid = split_subtitle_syntactically(
        "Dzisiaj wieczorem przyjdzie do nas Marek Nowak z nową wiadomością.",
        is_ass=True,
    )
    assert r"Marek\NNowak" not in out_mid
    assert r" \N" not in out_mid
    assert "Marek Nowak" in out_mid

    out_short_pair = split_subtitle_syntactically(
        "Dzisiaj wieczorem przyjdzie do nas Jan Lin z nową wiadomością.",
        is_ass=True,
    )
    assert r"Jan\NLin" not in out_short_pair
    assert r" \N" not in out_short_pair
    assert "Jan Lin" in out_short_pair

    # Sentence-start proper name pair must NOT split mid-name
    out_start1 = split_subtitle_syntactically(
        "Nie Jan Kowalski jest problemem w tym pokoju, lecz czas.",
        is_ass=True,
    )
    assert r"Jan\NKowalski" not in out_start1
    assert "Jan Kowalski" in out_start1

    out_start2 = split_subtitle_syntactically(
        "Jan Kowalski przyszedł tu z bardzo ważną sprawą.",
        is_ass=True,
    )
    assert r"Jan\NKowalski" not in out_start2
    assert "Jan Kowalski" in out_start2

    # Common sentence-start word before a single name is NOT treated as a proper name pair
    out_normal = split_subtitle_syntactically(
        "Ale Jan przyszedł dzisiaj do szkoły bardzo wcześnie rano.",
        is_ass=True,
    )
    assert r"\N" in out_normal
    assert r" \N" not in out_normal

    # Stray space before \N is always cleaned for ASS output
    out_space = split_subtitle_syntactically(
        "To jest pierwszy wiersz \\NTo jest drugi wiersz.",
        is_ass=True,
    )
    assert r" \N" not in out_space


def test_14x0e_audit_e1_gate_excludes_locked_verbatim_catchphrases_from_en_leak_only(tmp_path):
    events_path = tmp_path / "synth_14x0e_events.jsonl"
    en_path = tmp_path / "synth_14x0e.en.ass"
    pl_path = tmp_path / "synth_14x0e.pl.ass"

    # Synthetic 3-word incantation locked verbatim (original_phrase == canonical_pl)
    incantation = "Ignis ferrum lumen!"
    untranslated_en = "This whole sentence should have been translated."

    en_subs = pysubs2.SSAFile()
    en_subs.append(pysubs2.SSAEvent(start=1000, end=3000, style="Default", name="MageA", text=incantation))
    en_subs.append(pysubs2.SSAEvent(start=4000, end=6000, style="Default", name="MageA", text=untranslated_en))
    en_subs.save(str(en_path))

    pl_subs = pysubs2.SSAFile()
    pl_subs.append(pysubs2.SSAEvent(start=1000, end=3000, style="Default", name="MageA", text=incantation))
    pl_subs.append(pysubs2.SSAEvent(start=4000, end=6000, style="Default", name="MageA", text=untranslated_en))
    pl_subs.save(str(pl_path))

    records = [
        {
            "stage": "profile_prepass",
            "payload": {
                "profile": {
                    "character_dossiers": [{"name": "MageA", "gender": "FEMALE"}],
                    "character_catchphrases": [
                        {
                            "character_name": "MageA",
                            "original_phrase": incantation,
                            "canonical_pl": incantation,
                            "context_notes": "Arcane incantation kept verbatim.",
                        }
                    ],
                }
            },
        },
        {
            "stage": "line_evolution",
            "payload": {
                "line_id": 1,
                "ass_idx": 1,
                "actor": "MageA",
                "source_en": incantation,
                "final_pl": incantation,
            },
        },
        {
            "stage": "line_evolution",
            "payload": {
                "line_id": 2,
                "ass_idx": 2,
                "actor": "MageA",
                "source_en": untranslated_en,
                "final_pl": untranslated_en,
            },
        },
    ]
    events_path.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in records) + "\n", encoding="utf-8")

    res = evaluate_episode_e1(events_path=events_path, pl_path=pl_path, en_path=en_path)
    en_leaks = [f for f in res["red_flags"] if f.get("code") == "EN_LEAK"]
    assert len(en_leaks) == 1
    assert en_leaks[0]["ass_idx"] == 2

    # Clean episode with only the locked verbatim incantation -> 0 EN_LEAK flags (RED=0)
    pl_subs_clean = pysubs2.SSAFile()
    pl_subs_clean.append(pysubs2.SSAEvent(start=1000, end=3000, style="Default", name="MageA", text=incantation))
    pl_subs_clean.append(pysubs2.SSAEvent(start=4000, end=6000, style="Default", name="MageA", text="To całe zdanie powinno zostać przetłumaczone."))
    pl_subs_clean_path = tmp_path / "synth_14x0e_clean.pl.ass"
    pl_subs_clean.save(str(pl_subs_clean_path))

    res_clean = evaluate_episode_e1(events_path=events_path, pl_path=pl_subs_clean_path, en_path=en_path)
    assert not [f for f in res_clean["red_flags"] if f.get("code") == "EN_LEAK"]
    assert len(res_clean["red_flags"]) == 0


def test_14x0f_number_2p_mismatch_downgrades_to_info_in_polylogue_and_stays_amber_in_dyad(tmp_path):
    # Case 1: POLYLOGUE (n=7) with 2P plural form while scene_discourse says SINGULAR -> [INFO], GREEN (exit_code=0)
    en_poly = tmp_path / "poly_14x0f.en.ass"
    pl_poly = tmp_path / "poly_14x0f.pl.ass"
    ev_poly = tmp_path / "poly_14x0f_events.jsonl"

    s_en = pysubs2.SSAFile()
    s_en.append(pysubs2.SSAEvent(start=1000, end=3500, style="Default", name="SpeakerA", text="You can lock it from inside."))
    s_en.save(str(en_poly))

    s_pl = pysubs2.SSAFile()
    s_pl.append(pysubs2.SSAEvent(start=1000, end=3500, style="Default", name="SpeakerA", text="Możecie zamknąć od środka."))
    s_pl.save(str(pl_poly))

    poly_records = [
        {"stage": "cli_init", "payload": {"paths": {"subs_file": str(en_poly)}, "models": {"f1": "gemini-4-hydrogen"}}},
        {
            "stage": "scene_discourse",
            "payload": {
                "turns": [
                    "<SpeakerTurn speaker='SpeakerA' events=1 duration=2500ms target='SpeakerB' gender='FEMALE' conf=0.95 number='SINGULAR' plural=False lock=False male_in_scene=True group_gender='VIRILE' you_group='VIRILE'>"
                ]
            },
        },
        {
            "stage": "line_evolution",
            "payload": {
                "line_id": 0,
                "start_ms": 1000,
                "end_ms": 3500,
                "actor": "SpeakerA",
                "en_text": "You can lock it from inside.",
                "jp_audio": "",
                "telemetry_tag": "[Mówca: SpeakerA (FEMALE) | Adresat: SpeakerB (FEMALE) | Scena: POLYLOGUE (n=7)]",
                "notes_meta": {"obs13c_target_conf": 0.95},
                "linter_pl": "Możecie zamknąć od środka.",
            },
        },
    ]
    ev_poly.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in poly_records) + "\n", encoding="utf-8")

    res_poly = evaluate_episode_e1(events_path=ev_poly, pl_path=pl_poly, en_path=en_poly)
    assert res_poly["amber_flags"] == []
    assert res_poly["status"] == "GREEN"
    assert res_poly["exit_code"] == 0
    info_poly = [f for f in res_poly.get("info_flags", []) if f.get("code") == "NUMBER_2P_MISMATCH_POLYLOGUE"]
    assert len(info_poly) == 1
    assert "'Możecie'" in info_poly[0]["snippet"]

    # Case 2: DYAD (n=2) with 2P plural form while scene_discourse says SINGULAR -> stays AMBER-SPOT (exit_code=2)
    ev_dyad = tmp_path / "dyad_14x0f_events.jsonl"
    dyad_records = [
        {"stage": "cli_init", "payload": {"paths": {"subs_file": str(en_poly)}, "models": {"f1": "gemini-4-hydrogen"}}},
        {
            "stage": "scene_discourse",
            "payload": {
                "turns": [
                    "<SpeakerTurn speaker='SpeakerA' events=1 duration=2500ms target='SpeakerB' gender='FEMALE' conf=0.95 number='SINGULAR' plural=False lock=False male_in_scene=True group_gender='VIRILE' you_group='VIRILE'>"
                ]
            },
        },
        {
            "stage": "line_evolution",
            "payload": {
                "line_id": 0,
                "start_ms": 1000,
                "end_ms": 3500,
                "actor": "SpeakerA",
                "en_text": "You can lock it from inside.",
                "jp_audio": "",
                "telemetry_tag": "[Mówca: SpeakerA (FEMALE) | Adresat: SpeakerB (FEMALE) | Scena: DYAD (n=2)]",
                "notes_meta": {"obs13c_target_conf": 0.95},
                "linter_pl": "Możecie zamknąć od środka.",
            },
        },
    ]
    ev_dyad.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in dyad_records) + "\n", encoding="utf-8")

    res_dyad = evaluate_episode_e1(events_path=ev_dyad, pl_path=pl_poly, en_path=en_poly)
    amber_dyad = [f for f in res_dyad["amber_flags"] if f.get("code") == "NUMBER_2P_MISMATCH"]
    assert len(amber_dyad) == 1
    assert res_dyad["status"] == "AMBER-SPOT"
    assert res_dyad["exit_code"] == 2
    assert not [f for f in res_dyad.get("info_flags", []) if f.get("code") == "NUMBER_2P_MISMATCH_POLYLOGUE"]


def test_14x0f_multi_speaker_delimited_tags_treated_as_collective_in_populate_and_ram_sanitize(tmp_path):
    assert _is_multi_speaker_delimited_tag("OsobaA; OsobaB; OsobaC") is True
    assert _is_multi_speaker_delimited_tag("OsobaA & OsobaB") is True
    assert _is_multi_speaker_delimited_tag("OsobaA + OsobaB") is True
    assert _is_multi_speaker_delimited_tag("OsobaA") is False
    assert _is_multi_speaker_delimited_tag("Kowalski, Jan") is False

    bible = SeriesBible(series_name="SynthMultiSpeaker14x0f", db_path=str(tmp_path / "synth_14x0f_bible.json"))
    tag = "OsobaA; OsobaB; OsobaC"
    bible.populate_secondary_actor_tags([tag])

    rec = bible.data["characters"][tag]
    assert rec["gender"] == "UNKNOWN"
    assert rec["grammatical_gender"] == "UNKNOWN"
    assert rec["priority"] == "P2"
    assert rec["has_verified_gender"] is False
    assert "rola zbiorowa" in rec["description"].lower()
    assert rec["aliases"] == [tag]

    # Audio F0 must NOT promote collective multi-speaker tag
    assert bible.update_character_gender_from_audio(tag, "FEMALE", source_label="f0_audio") is False
    assert bible.data["characters"][tag]["gender"] == "UNKNOWN"

    # RAM sanitizer must heal corrupted multi-speaker entry mistakenly stored as FEMALE/P1
    bible.data["characters"][tag] = {
        "name": tag,
        "gender": "FEMALE",
        "grammatical_gender": "FEMININE",
        "confidence": 0.80,
        "priority": "P1",
        "has_verified_gender": False,
        "description": "KOBIETA (f0_audio)",
        "aliases": [tag, "OsobaA", "OsobaB"],
        "entity_category": EntityCategory.ANTHROPONYM.value,
    }
    bible._sanitize_loaded_bible_in_ram()
    healed = bible.data["characters"][tag]
    assert healed["gender"] == "UNKNOWN"
    assert healed["grammatical_gender"] == "UNKNOWN"
    assert healed["priority"] == "P2"
    assert healed["has_verified_gender"] is False
    assert "rola zbiorowa" in healed["description"].lower()
    assert healed["aliases"] == [tag]


def test_14x0g_avt_formatter_preserves_capital_n_words_after_ass_newline():
    out_name = split_subtitle_syntactically(
        "Długie milczenie Nady Lian było karą dla Króla Lata",
        max_line_len=38,
        is_ass=True,
    )
    assert "Nady" in out_name
    assert r"\Nady" not in out_name
    assert all(len(part) <= 38 for part in out_name.split(r"\N"))

    out_comma = split_subtitle_syntactically(
        "Długie zdanie wprowadzające do wątku, Nieprawda jest trudna do ukrycia.",
        max_line_len=38,
        is_ass=True,
    )
    assert r"\NNieprawda" in out_comma
    assert r"\Nieprawda" not in out_comma


def test_14x0g_plural_virility_1p_female_subgroup_anchors_and_regression_guard(tmp_path):
    def _run_case(tag: str, chars_present, pl_text: str, en_text: str, telemetry_tag: str):
        en_p = tmp_path / f"{tag}.en.ass"
        pl_p = tmp_path / f"{tag}.pl.ass"
        ev_p = tmp_path / f"{tag}_events.jsonl"

        s_en = pysubs2.SSAFile()
        s_en.append(pysubs2.SSAEvent(start=2000, end=5000, style="Default", name="Bohaterka", text=en_text))
        s_en.save(str(en_p))

        s_pl = pysubs2.SSAFile()
        s_pl.append(pysubs2.SSAEvent(start=2000, end=5000, style="Default", name="Bohaterka", text=pl_text))
        s_pl.save(str(pl_p))

        records = [
            {"stage": "cli_init", "payload": {"paths": {"subs_file": str(en_p)}, "models": {"f1": "gemini-4-hydrogen"}}},
            {
                "stage": "profile_prepass",
                "payload": {
                    "profile": {
                        "character_dossiers": [
                            {"name": "Bohaterka", "gender": "FEMALE"},
                            {"name": "Towarzyszka", "gender": "FEMALE"},
                            {"name": "Cesarz", "gender": "MALE"},
                        ],
                        "dramatic_sequences": [
                            {
                                "time_range": "00:00:00-00:01:00",
                                "female_only_scene": False,
                                "male_only_scene": False,
                                "characters_present": chars_present,
                            }
                        ],
                    }
                },
            },
            {
                "stage": "line_evolution",
                "payload": {
                    "line_id": 0,
                    "start_ms": 2000,
                    "end_ms": 5000,
                    "actor": "Bohaterka",
                    "en_text": en_text,
                    "telemetry_tag": telemetry_tag,
                    "linter_pl": pl_text,
                },
            },
        ]
        ev_p.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in records) + "\n", encoding="utf-8")
        return evaluate_episode_e1(events_path=ev_p, pl_path=pl_p, en_path=en_p)

    # 1. Mixed scene with explicit role labels ('Służka', 'Matka Bohaterki') -> >=3 females + anchored subgroup -> GREEN
    res_roles = _run_case(
        "roles_3f",
        ["Bohaterka", "Cesarz", "Służka", "Matka Bohaterki"],
        "Nocy, gdy matka zabrała mnie i uciekłyśmy.",
        "The night mother took me and we fled.",
        "[Mówca: Bohaterka (FEMININE) | Adresat: MOTHER (FEMININE) | Grupa_1os_lm: NON_VIRILE]",
    )
    assert not [f for f in res_roles["amber_flags"] if f.get("code") == "PLURAL_VIRILITY_CONFLICT"]
    assert res_roles["status"] == "GREEN"
    assert res_roles["exit_code"] == 0

    # 2. Mixed scene with <3 women (only Bohaterka + Cesarz) but explicit 'matka' + Grupa_1os_lm: NON_VIRILE -> 0 flags
    res_companion = _run_case(
        "companion_2p",
        ["Bohaterka", "Cesarz"],
        "Nocy, gdy matka zabrała mnie i uciekłyśmy.",
        "The night mother took me and we fled.",
        "[Mówca: Bohaterka (FEMININE) | Grupa_1os_lm: NON_VIRILE]",
    )
    assert not [f for f in res_companion["amber_flags"] if f.get("code") == "PLURAL_VIRILITY_CONFLICT"]
    assert res_companion["status"] == "GREEN"

    # 3. Mixed scene with 2 women (<3) and bare 1P non-virile without female addressee or companion noun -> STILL 1 flag
    res_bare = _run_case(
        "bare_conflict",
        ["Bohaterka", "Towarzyszka", "Cesarz"],
        "Poszłyśmy tam same.",
        "We went there.",
        "[Mówca: Bohaterka (FEMININE) | Grupa_1os_lm: NON_VIRILE]",
    )
    pv_flags = [f for f in res_bare["amber_flags"] if f.get("code") == "PLURAL_VIRILITY_CONFLICT"]
    assert len(pv_flags) == 1

    # 4. Mixed scene with 2 women (<3) where female addressee is an EXCLUDED 2P object ('cię'/'you', D9 regression) -> STILL 1 flag
    res_d9_excl = _run_case(
        "d9_excluded_2p_obj",
        ["Bohaterka", "Towarzyszka", "Cesarz"],
        "Namierzyłybyśmy cię.",
        "We'd track you down.",
        "[Mówca: Bohaterka (FEMININE) | Adresat: Towarzyszka (FEMININE) | Grupa_1os_lm: NON_VIRILE]",
    )
    pv_flags_d9 = [f for f in res_d9_excl["amber_flags"] if f.get("code") == "PLURAL_VIRILITY_CONFLICT"]
    assert len(pv_flags_d9) == 1


def test_14x0h_unverified_2p_gender_scene_boundary_stop_and_long_turn_fallback(tmp_path):
    def _eval_seq(tag: str, lines, boundaries, dossiers):
        en_p = tmp_path / f"{tag}.en.ass"
        pl_p = tmp_path / f"{tag}.pl.ass"
        ev_p = tmp_path / f"{tag}_events.jsonl"

        s_en = pysubs2.SSAFile()
        s_pl = pysubs2.SSAFile()
        le_records = []
        for idx, (st, en, actor, en_t, pl_t, tel) in enumerate(lines):
            s_en.append(pysubs2.SSAEvent(start=st, end=en, style="Default", name=actor, text=en_t))
            s_pl.append(pysubs2.SSAEvent(start=st, end=en, style="Default", name=actor, text=pl_t))
            le_records.append(
                {
                    "stage": "line_evolution",
                    "payload": {
                        "line_id": idx,
                        "start_ms": st,
                        "end_ms": en,
                        "actor": actor,
                        "en_text": en_t,
                        "telemetry_tag": tel,
                        "linter_pl": pl_t,
                    },
                }
            )
        s_en.save(str(en_p))
        s_pl.save(str(pl_p))

        records = [
            {"stage": "cli_init", "payload": {"paths": {"subs_file": str(en_p)}, "models": {"f1": "gemini-4-hydrogen"}}},
            {
                "stage": "profile_prepass",
                "payload": {
                    "profile": {
                        "character_dossiers": dossiers,
                        "dramatic_sequences": [
                            {
                                "time_range": "00:00:00-00:02:00",
                                "female_only_scene": False,
                                "male_only_scene": False,
                                "characters_present": [d["name"] for d in dossiers],
                            }
                        ],
                    }
                },
            },
            {
                "stage": "scene_discourse",
                "payload": {
                    "scene_boundaries": boundaries,
                    "turns": [],
                },
            },
            *le_records,
        ]
        ev_p.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in records) + "\n", encoding="utf-8")
        return evaluate_episode_e1(events_path=ev_p, pl_path=pl_p, en_path=en_p)

    dossiers_3 = [
        {"name": "SpeakerA", "gender": "FEMALE"},
        {"name": "LordC", "gender": "MALE"},
        {"name": "LadyB", "gender": "FEMALE"},
    ]

    # 1. 0h-1: SpeakerA -> LordC -> SpeakerA, then scene cut before LadyB (+5s) -> 0 UNVERIFIED_2P_GENDER (GREEN)
    lines_cut = [
        (10000, 12000, "SpeakerA", "Sorry you waited.", "Przepraszam, że czekałeś.", "[Mówca: SpeakerA (FEMININE)]"),
        (12500, 14500, "LordC", "No problem.", "Żaden problem.", "[Mówca: LordC (MASCULINE)]"),
        (14600, 15500, "SpeakerA", "What?", "Co?", "[Mówca: SpeakerA (FEMININE)]"),
        (17000, 19000, "LadyB", "I am so full!", "Ale się najadłam!", "[Mówca: LadyB (FEMININE)]"),
    ]
    res_cut = _eval_seq("0h1_cut", lines_cut, [16000], dossiers_3)
    assert not [f for f in res_cut["amber_flags"] if f.get("code") == "UNVERIFIED_2P_GENDER"]
    assert res_cut["status"] == "GREEN"
    assert res_cut["exit_code"] == 0

    # 2. 0h-1 counterexample: no scene boundary between LordC and LadyB -> STILL 1 UNVERIFIED_2P_GENDER
    res_nocut = _eval_seq("0h1_nocut", lines_cut, [], dossiers_3)
    u2p_nocut = [f for f in res_nocut["amber_flags"] if f.get("code") == "UNVERIFIED_2P_GENDER"]
    assert len(u2p_nocut) == 1

    # 3. 0h-2: Long single-speaker turn > 20s with no other vocal speaker in ±15s,
    #    nearest prev (-18s) and nearest next (+22s) are both LadyB (FEMALE) matching 'zrobiłaś' -> GREEN
    dossiers_4 = [
        {"name": "LordC", "gender": "MALE"},
        {"name": "LadyB", "gender": "FEMALE"},
        {"name": "DukeD", "gender": "MALE"},
    ]
    lines_long_ok = [
        (28000, 30000, "LadyB", "What are you doing?", "Co tu robisz?", "[Mówca: LadyB (FEMININE)]"),
        (31000, 47000, "LordC", "I thought about this for a long time.", "Długo o tym myślałem.", "[Mówca: LordC (MASCULINE)]"),
        (48000, 50000, "LordC", "Just like you did for me.", "Tak jak ty to dla mnie zrobiłaś.", "[Mówca: LordC (MASCULINE)]"),
        (50500, 56000, "LordC", "I will not give up.", "Nie poddam się.", "[Mówca: LordC (MASCULINE)]"),
        (72000, 74000, "LadyB", "You look wonderful.", "Wyglądasz wspaniale.", "[Mówca: LadyB (FEMININE)]"),
    ]
    res_long_ok = _eval_seq("0h2_long_ok", lines_long_ok, [], dossiers_4)
    assert not [f for f in res_long_ok["amber_flags"] if f.get("code") == "UNVERIFIED_2P_GENDER"]
    assert res_long_ok["status"] == "GREEN"
    assert res_long_ok["exit_code"] == 0

    # 4. 0h-2 counterexample: prev (-18s) is MALE (DukeD), next (+20s) is FEMALE (LadyB) -> STILL 1 UNVERIFIED_2P_GENDER
    lines_long_mix = [
        (28000, 30000, "DukeD", "What are you doing?", "Co tu robisz?", "[Mówca: DukeD (MASCULINE)]"),
        (31000, 47000, "LordC", "I thought about this for a long time.", "Długo o tym myślałem.", "[Mówca: LordC (MASCULINE)]"),
        (48000, 50000, "LordC", "Just like you did for me.", "Tak jak ty to dla mnie zrobiłaś.", "[Mówca: LordC (MASCULINE)]"),
        (50500, 56000, "LordC", "I will not give up.", "Nie poddam się.", "[Mówca: LordC (MASCULINE)]"),
        (70000, 72000, "LadyB", "You look wonderful.", "Wyglądasz wspaniale.", "[Mówca: LadyB (FEMININE)]"),
    ]
    res_long_mix = _eval_seq("0h2_long_mix", lines_long_mix, [], dossiers_4)
    u2p_mix = [f for f in res_long_mix["amber_flags"] if f.get("code") == "UNVERIFIED_2P_GENDER"]
    assert len(u2p_mix) == 1


def test_14x0i_b1_b2_style_matrix_signs_pos_move_and_compact_karaoke_styles():
    subs = pysubs2.SSAFile()
    subs.info["PlayResX"] = "1920"
    subs.info["PlayResY"] = "1080"
    for st in (
        "Default",
        "Main",
        "Znaki",
        "Plansza",
        "CustomPlate",
        "ED2EN1",
        "ED2EN2",
        "OP1JP",
        "OP1PL",
        "OPRomaji",
        "EDKanji",
        "OP1Kara",
        "EditorNote",
        "Open",
        "Opera",
        "Option",
    ):
        subs.styles[st] = pysubs2.SSAStyle()

    subs.events = [
        # B1: Polish sign style in bottom quarter with \pos + typographic tags -> SIGN_LOCATIONAL
        pysubs2.SSAEvent(start=1000, end=3000, style="Znaki", name="", text=r"{\pos(960,942)\fnArial\fs130}Tablica informacyjna"),
        # B1: Non-dialogue custom style in bottom quarter with \pos + typographic tags -> SIGN_LOCATIONAL
        pysubs2.SSAEvent(start=3500, end=5500, style="CustomPlate", name="", text=r"{\pos(960,950)\fnSans\fs90\bord2}Stacja główna"),
        # B1: Non-dialogue custom style in bottom quarter with \move + typographic tags -> SIGN_LOCATIONAL
        pysubs2.SSAEvent(start=6000, end=8000, style="CustomPlate", name="", text=r"{\move(900,920,960,940)\fad(100,100)}Napis przesuwny"),
        # B1: Upper 75% \move -> SIGN_LOCATIONAL
        pysubs2.SSAEvent(start=8500, end=10500, style="Default", name="", text=r"{\move(400,200,450,220)}Ruchomy szyld"),
        # B1 negative control: Regular Default dialogue with \pos near bottom without sign styling -> DIALOGUE_BOTTOM
        pysubs2.SSAEvent(start=11000, end=13000, style="Default", name="HeroA", text=r"{\pos(960,950)}Zwykła kwestia dialogowa."),
        # B1 negative control: Regular Default dialogue with \pos + \fad near bottom -> DIALOGUE_BOTTOM
        pysubs2.SSAEvent(start=13500, end=15500, style="Default", name="HeroA", text=r"{\pos(960,950)\fad(150,150)}Kwestia z przejściem."),
        # B2: Compact karaoke styles -> SONG_LYRICS
        pysubs2.SSAEvent(start=16000, end=18000, style="ED2EN1", name="", text="Singing in the twilight sky"),
        pysubs2.SSAEvent(start=18500, end=20500, style="ED2EN2", name="", text="Following the distant star"),
        pysubs2.SSAEvent(start=21000, end=23000, style="OP1JP", name="", text="Hikari no mukou e"),
        pysubs2.SSAEvent(start=23500, end=25500, style="OP1PL", name="", text="Ku dalekiemu światłu"),
        pysubs2.SSAEvent(start=26000, end=28000, style="OPRomaji", name="", text="Kaze no naka de"),
        pysubs2.SSAEvent(start=28500, end=30500, style="EDKanji", name="", text="夜空の向こう"),
        pysubs2.SSAEvent(start=31000, end=33000, style="OP1Kara", name="", text="Kimi to aruku"),
        # B2 negative controls: must NOT become SONG_LYRICS
        pysubs2.SSAEvent(start=33500, end=35500, style="EditorNote", name="", text="Uwaga techniczna."),
        pysubs2.SSAEvent(start=36000, end=38000, style="Main", name="HeroA", text="To jest normalny dialog."),
        pysubs2.SSAEvent(start=38500, end=40500, style="Open", name="HeroA", text="Otwarte drzwi."),
        pysubs2.SSAEvent(start=41000, end=43000, style="Opera", name="HeroA", text="Idziemy do opery."),
        pysubs2.SSAEvent(start=43500, end=45500, style="Option", name="HeroA", text="Wybierz jedną opcję."),
    ]
    report = analyze_subtitles(subs)

    assert report.event_roles[0] == EventRole.SIGN_LOCATIONAL
    assert report.event_roles[1] == EventRole.SIGN_LOCATIONAL
    assert report.event_roles[2] == EventRole.SIGN_LOCATIONAL
    assert report.event_roles[3] == EventRole.SIGN_LOCATIONAL
    assert report.event_roles[4] == EventRole.DIALOGUE_BOTTOM
    assert report.event_roles[5] == EventRole.DIALOGUE_BOTTOM

    for idx in range(6, 13):
        assert report.event_roles[idx] == EventRole.SONG_LYRICS, f"Expected SONG_LYRICS at idx={idx} ({subs.events[idx].style})"

    assert report.event_roles[13] == EventRole.STAFF_METADATA
    assert report.event_roles[14] == EventRole.DIALOGUE_BOTTOM
    assert report.event_roles[15] != EventRole.SONG_LYRICS
    assert report.event_roles[16] != EventRole.SONG_LYRICS
    assert report.event_roles[17] != EventRole.SONG_LYRICS


def test_14x0i_b3_avt_formatter_cleans_space_before_tag_newline_and_balances_cpl():
    # 1. Space before ASS tag block preceding \N must be stripped while preserving spaces inside tags
    out_tag = split_subtitle_syntactically(
        r"{\i1}Pierwsza część zdania {\i0}\N{\i1}druga część zdania.{\i0}",
        max_line_len=42,
        is_ass=True,
    )
    assert r" {\i0}\N" not in out_tag
    assert r"{\i0}\N{\i1}" in out_tag

    out_font_space = split_subtitle_syntactically(
        r"Pierwszy wiersz {\fnTimes New Roman}\NDrugi wiersz tutaj.",
        max_line_len=42,
        is_ass=True,
    )
    assert r" {\fnTimes New Roman}\N" not in out_font_space
    assert r"{\fnTimes New Roman}\N" in out_font_space

    # 2. 78-char sentence with an early comma must NOT split 25/52 overflow; stays <= 42 CPL per line
    sent_78 = "Skoro już tu przyszliśmy, możemy spokojnie obejrzeć cały stary dwór wieczorem."
    assert len(sent_78) == 78
    out_78 = split_subtitle_syntactically(sent_78, max_line_len=42, is_ass=True)
    parts_78 = out_78.split(r"\N")
    assert len(parts_78) == 2
    assert max(len(p) for p in parts_78) <= 42, f"Unexpected CPL overflow: {parts_78}"

    # 3. 90-char sentence where no <= 42 split exists -> best_min_max_idx prevents lopsided 17/72 overflow
    sent_90 = "Naprawdę sądzisz, że zwykły człowiek zdołałby samodzielnie przygotować skomplikowany plan?"
    assert len(sent_90) > 84
    out_90 = split_subtitle_syntactically(sent_90, max_line_len=42, is_ass=True)
    parts_90 = out_90.split(r"\N")
    assert len(parts_90) == 2
    assert max(len(p) for p in parts_90) <= 48, f"Expected balanced min-max split, got: {parts_90}"


def test_14x0i_b4_e1_gate_n_prefix_and_double_nn_path2_zero_fp_and_preserves_real_corruptions():
    # Path 2 (no le_ref): valid Polish capitalized N-words and synthetic foreign proper names -> 0 FP
    for clean_line in (
        "Ten wielki wojownik Nieśmiertelny przetrwał wszystko.",
        "Sługa Najwyższego władcy wszedł do sali.",
        "Spotkałem dawnych przyjaciół Nokkurabo w lesie.",
        "Zupełnie jak Nihemo w tamtym tygodniu.",
        "Dzień dobry, panie Narokawa.",
    ):
        assert _find_corrupted_n_prefix_token(clean_line, le_entry=None) is None, f"Unexpected FP on: {clean_line}"

    # Path 2 (no le_ref): real post-EQG N+vowel corruptions MUST still be detected
    assert _find_corrupted_n_prefix_token("W klasie wszyscy Nobchodzą się ze mną ostrożnie.", le_entry=None) == "Nobchodzą"
    assert _find_corrupted_n_prefix_token("W końcu Nuciekł za mur miasta.", le_entry=None) == "Nuciekł"
    assert _find_corrupted_n_prefix_token("A więc, Nostatecznie wygraliśmy starcie.", le_entry=None) == "Nostatecznie"

    # Path 2 \NN (no le_ref): legitimate Polish N-words & recurring episode names -> 0 FP
    assert _has_corrupted_double_backslash_n(r"Proszę\NNacisnąć czerwony przycisk.", le_entry=None) is False
    assert _has_corrupted_double_backslash_n(r"Wojownik\NNieśmiertelny powstał.", le_entry=None) is False
    assert (
        _has_corrupted_double_backslash_n(
            r"Rozmawiał z\NNoriko wczoraj.",
            le_entry=None,
            episode_bare_cap_n_words={"Noriko"},
        )
        is False
    )
    # Real corrupted \NNuniosły MUST still be caught without le_ref
    assert _has_corrupted_double_backslash_n(r"Rwące wody\NNuniosły łódź.", le_entry=None) is True


def test_14x0i_b5_e1_gate_en_leak_requires_en_signal_word_and_allows_romaji_stutter_foreign(tmp_path):
    en_path = tmp_path / "b5_en_leak.en.ass"
    pl_path = tmp_path / "b5_en_leak.pl.ass"
    ev_path = tmp_path / "b5_en_leak_events.jsonl"

    lines = [
        ("La la la la la la...", "La la la la la la..."),
        ("Eins, zwei, drei!", "Eins, zwei, drei!"),
        ("Das stärkste Gefängnis!", "Das stärkste Gefängnis!"),
        ("Kagami no Magatama.", "Kagami no Magatama."),
        ("A-Akira Takahashi.", "A-Akira Takahashi."),
        ("I cannot believe you did that right now.", "I cannot believe you did that right now."),
    ]
    s_en = pysubs2.SSAFile()
    s_pl = pysubs2.SSAFile()
    records = [{"stage": "cli_init", "payload": {"paths": {"subs_file": str(en_path)}, "models": {"f1": "gemini-4-hydrogen"}}}]
    for idx, (en_t, pl_t) in enumerate(lines):
        st, en = 1000 + idx * 3000, 3500 + idx * 3000
        s_en.append(pysubs2.SSAEvent(start=st, end=en, style="Default", name="SpeakerA", text=en_t))
        s_pl.append(pysubs2.SSAEvent(start=st, end=en, style="Default", name="SpeakerA", text=pl_t))
        records.append(
            {
                "stage": "line_evolution",
                "payload": {
                    "line_id": idx,
                    "start_ms": st,
                    "actor": "SpeakerA",
                    "en_text": en_t,
                    "linter_pl": pl_t,
                },
            }
        )
    s_en.save(str(en_path))
    s_pl.save(str(pl_path))
    ev_path.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in records) + "\n", encoding="utf-8")

    res = evaluate_episode_e1(events_path=ev_path, pl_path=pl_path, en_path=en_path)
    en_leaks = [f for f in res["red_flags"] if f.get("code") == "EN_LEAK"]
    assert len(en_leaks) == 1
    assert en_leaks[0]["ass_idx"] == 6
    assert "cannot believe" in en_leaks[0]["snippet"]


def test_14x0i_b6_series_memory_actor_mode_prefix_suffix_and_slash_multi_speaker():
    # Mode prefix before '/' -> extracts speaker name (second segment)
    assert extract_clean_speaker_name("FF/NameA") == "NameA"
    assert extract_clean_speaker_name("FB/NameA") == "NameA"
    assert extract_clean_speaker_name("ID/NameA") == "NameA"
    assert extract_clean_speaker_name("Internal/NameA") == "NameA"

    # Mode suffix after '/' -> extracts speaker name (first segment)
    assert extract_clean_speaker_name("NameA/ID") == "NameA"
    assert extract_clean_speaker_name("NameA/Internal") == "NameA"
    assert extract_clean_speaker_name("NameA/Telepathy") == "NameA"
    assert extract_clean_speaker_name("NameA/I") == "NameA"
    assert extract_clean_speaker_name("NameA (Flashback)/VO") == "NameA"

    # Multi-speaker delimiter check for '/' vs mode tokens
    assert _is_multi_speaker_delimited_tag("NameA/Internal") is False
    assert _is_multi_speaker_delimited_tag("NameA/ID") is False
    assert _is_multi_speaker_delimited_tag("NameA/Telepathy") is False
    assert _is_multi_speaker_delimited_tag("FF/NameA") is False
    assert _is_multi_speaker_delimited_tag("NameA/I") is False
    assert _is_multi_speaker_delimited_tag("NameA/NameB") is True
    assert _is_multi_speaker_delimited_tag("NameA / NameB") is True
    assert _is_multi_speaker_delimited_tag("NameA; NameB") is True
    assert _is_multi_speaker_delimited_tag("NameA & NameB") is True
    assert _is_multi_speaker_delimited_tag("NameA + NameB") is True
    assert _is_multi_speaker_delimited_tag("Kowalski, Jan") is False


def test_14x0j_1_profiler_brief_prefers_bible_declensions_and_sanitizes_foreign_glyphs():
    profile_stub = {
        "show_name": "SynthSeries",
        "name_declensions": [
            {
                "character_name": "Klara",
                "declension_summary": "M: Klara, D: Klary, C: Klarze, B: Klarę, N: Klarq, Ms: Klarze, W: Klaro",
            },
            {
                "character_name": "Mira",
                "declension_summary": "M: Mira, D: Miry, C: Mirze, B: Mirē, N: Mirā, Ms: Mirze, W: Miro",
            },
            {
                "character_name": "Quin",
                "declension_summary": "M: Quin, D: Quina, C: Quinowi, B: Quina, N: Quinem, Ms: Quinie, W: Quinie",
            },
        ],
    }
    bible_decls = {
        "klara": {
            "M": "Klara",
            "D": "Klary",
            "C": "Klarze",
            "B": "Klarę",
            "N": "Klarą",
            "Ms": "Klarze",
            "W": "Klaro",
        }
    }

    brief_with_bible = format_lean_episode_brief(profile_stub, bible_declensions=bible_decls)
    assert "N: Klarą" in brief_with_bible
    assert "Klarq" not in brief_with_bible
    assert "B: Mirę, N: Mirą" in brief_with_bible
    assert "Mirā" not in brief_with_bible
    assert "M: Quin, D: Quina, C: Quinowi, B: Quina, N: Quinem" in brief_with_bible

    # Without bible_declensions: both N: Klarq and N: Klarā are repaired deterministically to N: Klarą
    assert (
        _sanitize_brief_declension_summary(
            "Klara",
            "M: Klara, D: Klary, C: Klarze, B: Klarę, N: Klarq, Ms: Klarze, W: Klaro",
            bible_declensions=None,
        )
        == "M: Klara, D: Klary, C: Klarze, B: Klarę, N: Klarą, Ms: Klarze, W: Klaro"
    )
    assert (
        _sanitize_brief_declension_summary(
            "Klara",
            "M: Klara, D: Klary, C: Klarze, B: Klarę, N: Klarā, Ms: Klarze, W: Klaro",
            bible_declensions=None,
        )
        == "M: Klara, D: Klary, C: Klarze, B: Klarę, N: Klarą, Ms: Klarze, W: Klaro"
    )
    # Name legitimately containing 'q' keeps 'q' intact even in N:/B:
    assert (
        _sanitize_brief_declension_summary(
            "Tariq",
            "M: Tariq, D: Tariqa, B: Tariq, N: Tariq",
            bible_declensions=None,
        )
        == "M: Tariq, D: Tariqa, B: Tariq, N: Tariq"
    )


def test_14x0j_2_toponym_prep_governance_preserves_directional_accusative_after_na():
    # Directional accusative after 'na' on ambiguous masculine inanimate heads must stay untouched
    assert (
        sanitize_toponymic_preposition_governance("Gracze proszeni są na plac w Strefie Pustkowi.")
        == "Gracze proszeni są na plac w Strefie Pustkowi."
    )
    assert (
        sanitize_toponymic_preposition_governance("Ruszyli na zamek Północy.")
        == "Ruszyli na zamek Północy."
    )
    assert (
        sanitize_toponymic_preposition_governance("Weszli na most Wschodni.")
        == "Weszli na most Wschodni."
    )

    # Unambiguous prepositions ('do', 'w', 'z') must continue to inflect nominative-frozen head nouns
    assert (
        sanitize_toponymic_preposition_governance("Weszli do zamek Północy.")
        == "Weszli do zamku Północy."
    )
    assert (
        sanitize_toponymic_preposition_governance("Weszli do plac Północy.")
        == "Weszli do placu Północy."
    )
    assert (
        sanitize_toponymic_preposition_governance("W akademia Północy.")
        == "W akademii Północy."
    )
    assert (
        sanitize_toponymic_preposition_governance("W las Północy.")
        == "W las Północy."
    )
    assert (
        sanitize_toponymic_preposition_governance("Wyszli z zamek Północy.")
        == "Wyszli z zamku Północy."
    )


def test_14x0j_3_avt_formatter_an5_without_pos_uses_34_cpl_two_lines():
    # Centered {\an5} without \pos/\move uses 34 CPL -> clean 2-line split
    msg = r"{\an5}ALARM: ZBIERZMY SIĘ. SZYBKO. BEZ KONTAKTU DO SPOTKANIA."
    out = split_subtitle_syntactically(msg, is_ass=True, is_sign=True)
    assert out.startswith(r"{\an5}")
    assert out.count(r"\N") == 1, f"Expected 2 lines, got: {out}"
    parts = out[len(r"{\an5}"):].split(r"\N")
    assert all(len(p) <= 34 for p in parts), f"Expected <= 34 CPL per line, got: {parts}"

    # {\pos(120,80)\an5} STILL enforces tight 18 CPL wrapping
    msg_pos = r"{\pos(120,80)\an5}ALARM: ZBIERZMY SIĘ. SZYBKO. BEZ KONTAKTU DO SPOTKANIA."
    out_pos = split_subtitle_syntactically(msg_pos, is_ass=True, is_sign=True)
    assert out_pos.count(r"\N") >= 2, f"Expected tight 18 CPL multi-line wrap for \\pos+\\an5, got: {out_pos}"


def test_14x0j_4_gate_downgrades_srt_no_actor_track_to_info_and_keeps_red_for_ass_with_actors(tmp_path):
    # Case 1: Source track without actor column (converted .srt / empty Name & raw_actor="", anonymous_ratio=1.0)
    en_srt_ass = tmp_path / "srt_ep.extracted.ass"
    pl_srt_ass = tmp_path / "srt_ep.pl.ass"
    ev_srt = tmp_path / "srt_ep_events.jsonl"

    s_en_no_act = pysubs2.SSAFile()
    s_en_no_act.append(pysubs2.SSAEvent(start=1000, end=3500, style="Default", name="", text="Everything looks calm tonight."))
    s_en_no_act.save(str(en_srt_ass))

    s_pl_no_act = pysubs2.SSAFile()
    s_pl_no_act.append(pysubs2.SSAEvent(start=1000, end=3500, style="Default", name="", text="Dzisiejszej nocy wszystko jest spokojne."))
    s_pl_no_act.save(str(pl_srt_ass))

    srt_records = [
        {"stage": "cli_init", "payload": {"paths": {"subs_file": "source_ep.srt"}, "models": {"f1": "gemini-4-hydrogen"}}},
        {
            "stage": "scene_discourse",
            "payload": {
                "episode_scene_genders_summary": {"anonymous_ratio": 1.0},
                "turns": [],
            },
        },
        {
            "stage": "line_evolution",
            "payload": {
                "line_id": 0,
                "start_ms": 1000,
                "actor": "",
                "raw_actor": "",
                "en_text": "Everything looks calm tonight.",
                "linter_pl": "Dzisiejszej nocy wszystko jest spokojne.",
            },
        },
    ]
    ev_srt.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in srt_records) + "\n", encoding="utf-8")

    res_srt = evaluate_episode_e1(events_path=ev_srt, pl_path=pl_srt_ass, en_path=en_srt_ass)
    assert res_srt["red_flags"] == []
    assert res_srt["amber_flags"] == []
    assert res_srt["status"] == "GREEN"
    assert res_srt["exit_code"] == 0
    info_srt = [f for f in res_srt.get("info_flags", []) if f.get("code") == "SRT_NO_ACTOR_TRACK"]
    assert len(info_srt) == 1

    # Case 2: Source .ass WITH non-empty actors and anonymous_ratio=0.65 -> STILL RED: HIGH_ANONYMOUS_RATIO
    en_ass = tmp_path / "ass_ep.en.ass"
    pl_ass = tmp_path / "ass_ep.pl.ass"
    ev_ass = tmp_path / "ass_ep_events.jsonl"

    s_en_act = pysubs2.SSAFile()
    s_en_act.append(pysubs2.SSAEvent(start=1000, end=3500, style="Default", name="SpeakerA", text="Everything looks calm tonight."))
    s_en_act.save(str(en_ass))

    s_pl_act = pysubs2.SSAFile()
    s_pl_act.append(pysubs2.SSAEvent(start=1000, end=3500, style="Default", name="SpeakerA", text="Dzisiejszej nocy wszystko jest spokojne."))
    s_pl_act.save(str(pl_ass))

    ass_records = [
        {"stage": "cli_init", "payload": {"paths": {"subs_file": str(en_ass)}, "models": {"f1": "gemini-4-hydrogen"}}},
        {
            "stage": "scene_discourse",
            "payload": {
                "episode_scene_genders_summary": {"anonymous_ratio": 0.65},
                "turns": [],
            },
        },
        {
            "stage": "line_evolution",
            "payload": {
                "line_id": 0,
                "start_ms": 1000,
                "actor": "SpeakerA",
                "raw_actor": "SpeakerA",
                "en_text": "Everything looks calm tonight.",
                "linter_pl": "Dzisiejszej nocy wszystko jest spokojne.",
            },
        },
    ]
    ev_ass.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in ass_records) + "\n", encoding="utf-8")

    res_ass = evaluate_episode_e1(events_path=ev_ass, pl_path=pl_ass, en_path=en_ass)
    high_anon = [f for f in res_ass["red_flags"] if f.get("code") == "HIGH_ANONYMOUS_RATIO"]
    assert len(high_anon) == 1
    assert res_ass["status"] == "RED"
    assert res_ass["exit_code"] == 1
    assert not [f for f in res_ass.get("info_flags", []) if f.get("code") == "SRT_NO_ACTOR_TRACK"]


def test_14x0k_1_unverified_2p_gender_suppresses_fp_on_verified_bible_name_vocative_and_guards_contradiction(tmp_path):
    def _run_case(tag: str, pl_line: str, en_line: str):
        en_p = tmp_path / f"{tag}.en.ass"
        pl_p = tmp_path / f"{tag}.pl.ass"
        ev_p = tmp_path / f"{tag}_events.jsonl"

        lines_en = [
            (1000, 3000, "Default", "Marek", "Let's check the lake first."),
            (4000, 6000, "Default", "Elena", "Sure, let's go."),
            (7000, 10000, "Default", "SpeakerF", en_line),
        ]
        lines_pl = [
            (1000, 3000, "Default", "Marek", "Sprawdźmy najpierw jezioro."),
            (4000, 6000, "Default", "Elena", "Jasne, chodźmy."),
            (7000, 10000, "Default", "SpeakerF", pl_line),
        ]

        s_en = pysubs2.SSAFile()
        s_pl = pysubs2.SSAFile()
        le_recs = []
        for idx, ((st, en, stl, act, txt_en), (_, _, _, _, txt_pl)) in enumerate(zip(lines_en, lines_pl)):
            s_en.append(pysubs2.SSAEvent(start=st, end=en, style=stl, name=act, text=txt_en))
            s_pl.append(pysubs2.SSAEvent(start=st, end=en, style=stl, name=act, text=txt_pl))
            le_recs.append(
                {
                    "stage": "line_evolution",
                    "payload": {
                        "line_id": idx,
                        "start_ms": st,
                        "end_ms": en,
                        "actor": act,
                        "en_text": txt_en,
                        "telemetry_tag": f"[Mówca: {act} ({'MASCULINE' if act == 'Marek' else 'FEMININE'}) | Scena: POLYLOGUE (n=3)]",
                        "linter_pl": txt_pl,
                    },
                }
            )
        s_en.save(str(en_p))
        s_pl.save(str(pl_p))

        records = [
            {"stage": "cli_init", "payload": {"paths": {"subs_file": str(en_p)}, "models": {"f1": "gemini-4-hydrogen"}}},
            {
                "stage": "series_bible",
                "payload": {
                    "character_registry": {
                        "SpeakerF": {"gender": "FEMALE", "priority": "P0", "has_verified_gender": True, "aliases": ["SpeakerF"]},
                        "Elena Kowalski": {
                            "gender": "FEMALE",
                            "priority": "P0",
                            "has_verified_gender": True,
                            "aliases": ["Elena", "Kowalski"],
                        },
                        "Marek Kowalski": {
                            "gender": "MALE",
                            "priority": "P0",
                            "has_verified_gender": True,
                            "aliases": ["Marek", "Kowalski"],
                        },
                    },
                    "declensions": {
                        "Elena": {"M": "Elena", "D": "Eleny", "C": "Elenie", "B": "Elenę", "N": "Eleną", "Ms": "Elenie", "W": "Eleno"},
                        "Marek": {"M": "Marek", "D": "Marka", "C": "Markowi", "B": "Marka", "N": "Markiem", "Ms": "Marku", "W": "Marku"},
                    },
                },
            },
            {
                "stage": "profile_prepass",
                "payload": {
                    "profile": {
                        "character_dossiers": [
                            {"name": "SpeakerF", "gender": "FEMALE"},
                            {"name": "Elena", "gender": "FEMALE"},
                            {"name": "Marek", "gender": "MALE"},
                        ],
                        "dramatic_sequences": [
                            {
                                "sequence_name": "LakesidePolylogue",
                                "time_range": "00:00:00 - 00:00:30",
                                "female_only_scene": False,
                                "male_only_scene": False,
                                "topology_type": "POLYLOGUE",
                                "characters_present": ["SpeakerF", "Elena", "Marek"],
                            }
                        ],
                    }
                },
            },
            *le_recs,
        ]
        ev_p.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in records) + "\n", encoding="utf-8")
        return evaluate_episode_e1(events_path=ev_p, pl_path=pl_p, en_path=en_p)

    # Case 1 (FP suppression): explicit verified female name in vocative position -> 0 UNVERIFIED_2P_GENDER (GREEN)
    res_fem_nom = _run_case(
        "c1_fem_nom",
        r"Chwila, Elena, jeszcze\Nnie weszłaś do wody, co?",
        "Wait, Elena, you haven't gone in the water yet, have you?",
    )
    assert not [f for f in res_fem_nom["amber_flags"] if f.get("code") == "UNVERIFIED_2P_GENDER"]
    assert res_fem_nom["status"] == "GREEN"
    assert res_fem_nom["exit_code"] == 0

    res_fem_voc = _run_case(
        "c1_fem_voc",
        "Eleno! Jeszcze nie weszłaś do wody?",
        "Elena! Haven't you gone in the water yet?",
    )
    assert not [f for f in res_fem_voc["amber_flags"] if f.get("code") == "UNVERIFIED_2P_GENDER"]
    assert res_fem_voc["status"] == "GREEN"

    # Case 2 (Contradiction guard): male name vocative + feminine 2P verb -> STILL flagged!
    res_contra = _run_case(
        "c2_contra",
        r"Chwila, Marek, jeszcze\Nnie weszłaś do wody, co?",
        "Wait, Marek, you haven't gone in the water yet, have you?",
    )
    assert len([f for f in res_contra["amber_flags"] if f.get("code") == "UNVERIFIED_2P_GENDER"]) == 1
    assert res_contra["status"] == "AMBER-SPOT"

    # Case 3 (Preposition guard): prepositional phrase "z Eleną" is NOT a vocative -> STILL flagged!
    res_prep = _run_case(
        "c3_prep",
        "Rozmawiałeś z Eleną o tym?",
        "Did you talk with Elena about that?",
    )
    assert len([f for f in res_prep["amber_flags"] if f.get("code") == "UNVERIFIED_2P_GENDER"]) == 1

    res_prep_comma = _run_case(
        "c3_prep_comma",
        "Rozmawiałeś, z Eleną, o tym?",
        "Did you talk, with Elena, about that?",
    )
    assert len([f for f in res_prep_comma["amber_flags"] if f.get("code") == "UNVERIFIED_2P_GENDER"]) == 1

    # Case 4 (Ambiguous shared surname guard): "Kowalski" belongs to both M & F -> STILL flagged!
    res_ambig = _run_case(
        "c4_ambig",
        r"Chwila, Kowalski, jeszcze\Nnie wszedłeś do wody?",
        "Wait, Kowalski, haven't you gone in the water yet?",
    )
    assert len([f for f in res_ambig["amber_flags"] if f.get("code") == "UNVERIFIED_2P_GENDER"]) == 1


def test_14x0k_2_gate_flags_dialogue_number_dropped_as_amber_and_allows_polish_numeral_words(tmp_path):
    # Direct unit checks for helper boundaries
    assert _find_dropped_dialogue_number("Huh? Uh, um... 700?", "Hę?") == "700"
    assert _find_dropped_dialogue_number("Over 20,000 points.", "Ponad 20 tysięcy punktów.") is None
    assert _find_dropped_dialogue_number("At least 18 years old.", "Co najmniej osiemnaście lat.") is None
    assert _find_dropped_dialogue_number("At least 18 years old.", "Miał osiemnastu uczniów.") is None
    assert _find_dropped_dialogue_number("There were 100 people.", "Była tam setka osób.") is None
    assert _find_dropped_dialogue_number("It's 12:30 already.", "Już wpół do pierwszej.") is None
    assert _find_dropped_dialogue_number("I'm 100% sure.", "Jestem całkowicie pewien.") is None
    assert _find_dropped_dialogue_number("On the 10th floor.", "Na dziesiątym piętrze.") is None
    assert _find_dropped_dialogue_number("Floor 21st corridor.", "Korytarz piętra.") is None
    assert _find_dropped_dialogue_number("Check Ep. 12 and #14 (v2).", "Sprawdź notatki.") is None
    assert _find_dropped_dialogue_number("Width is 10.5 meters.", "Szerokość jest mała.") is None

    # Full evaluate_episode_e1 verification (Case 1: 700 -> "Hę?" emits AMBER-SPOT, valid cases -> 0 flags)
    en_p = tmp_path / "k2_num.en.ass"
    pl_p = tmp_path / "k2_num.pl.ass"
    ev_p = tmp_path / "k2_num_events.jsonl"

    pairs = [
        ("Huh? Uh, um... 700?", "Hę?"),
        ("Over 20,000 points.", "Ponad 20 tysięcy punktów."),
        ("At least 18 years old.", "Co najmniej osiemnaście lat."),
        ("There were 100 people.", "Była tam setka osób."),
        ("It's 12:30 already.", "Już wpół do pierwszej."),
        ("I'm 100% sure.", "Jestem całkowicie pewien."),
        ("On the 10th floor.", "Na dziesiątym piętrze."),
    ]
    s_en = pysubs2.SSAFile()
    s_pl = pysubs2.SSAFile()
    records = [
        {"stage": "cli_init", "payload": {"paths": {"subs_file": str(en_p)}, "models": {"f1": "gemini-4-hydrogen"}}},
    ]
    for idx, (en_t, pl_t) in enumerate(pairs):
        st, en = 1000 + idx * 3500, 3800 + idx * 3500
        s_en.append(pysubs2.SSAEvent(start=st, end=en, style="Default", name="SpeakerA", text=en_t))
        s_pl.append(pysubs2.SSAEvent(start=st, end=en, style="Default", name="SpeakerA", text=pl_t))
        records.append(
            {
                "stage": "line_evolution",
                "payload": {
                    "line_id": idx,
                    "start_ms": st,
                    "end_ms": en,
                    "actor": "SpeakerA",
                    "en_text": en_t,
                    "linter_pl": pl_t,
                },
            }
        )
    s_en.save(str(en_p))
    s_pl.save(str(pl_p))
    ev_p.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in records) + "\n", encoding="utf-8")

    res = evaluate_episode_e1(events_path=ev_p, pl_path=pl_p, en_path=en_p)
    num_flags = [f for f in res["amber_flags"] if f.get("code") == "DIALOGUE_NUMBER_DROPPED"]
    assert len(num_flags) == 1
    assert num_flags[0]["ass_idx"] == 1
    assert "'700'" in num_flags[0]["snippet"]
    assert res["status"] == "AMBER-SPOT"
    assert res["exit_code"] == 2


def test_b1_1_na_directional_accusative_rule_covers_all_toponymic_heads():
    """B1-1: Dual-governance 'na' stays untouched across all toponymic heads; unambiguous prepositions still inflect."""
    preserved = [
        "Ruszyli na plac Północy.",
        "Ruszyli na miasto Światła.",
        "Wypłynęli na morze Południa.",
        "Wrócili na wieś Doliny.",
        "Najechali na królestwo Północy.",
        "Wtargnęli na pałac Wschodu.",
        "Dotarli na port Zachodu.",
        "Zeszli na loch Ciemności.",
        "Weszli na klasztor Wzgórza.",
        "Idziemy na plac i na port.",
    ]
    for sample in preserved:
        assert sanitize_toponymic_preposition_governance(sample) == sample

    assert sanitize_toponymic_preposition_governance("Weszli do zamek Północy.") == "Weszli do zamku Północy."
    assert sanitize_toponymic_preposition_governance("Mieszkali przy miasto Światła.") == "Mieszkali przy mieście Światła."
    assert sanitize_toponymic_preposition_governance("Uczyli się w akademia Światła.") == "Uczyli się w akademii Światła."
    assert sanitize_toponymic_preposition_governance("Wjechali w las Północy.") == "Wjechali w las Północy."


def test_b1_2_prepositional_rules_eliminate_cie_and_lem_false_positives_for_unlisted_nouns():
    """B1-2: Syntactic prepositional rules classify -cie/-łem nouns safely without brittle wordlists, preserving real verbs."""
    import re
    import profiler
    from series_memory import (
        POLISH_NON_VERB_CIE_SSOT,
        POLISH_NON_VERB_LEM_SSOT,
        is_prepositional_non_verb_cie,
        is_prepositional_non_verb_lem,
    )
    from tools import audit_e1_gate as gate

    assert {"zespołem", "wydziałem", "ciałem"}.issubset(POLISH_NON_VERB_LEM_SSOT)
    assert {"szczęście", "skrócie", "wszechświecie", "życie"}.issubset(POLISH_NON_VERB_CIE_SSOT)

    # Syntactic prepositional detection on completely unlisted/synthetic nouns
    for txt, tok in [
        ("Wszystko błyszczało w krysztalocie.", "krysztalocie"),
        ("Kot siedział na parapecie.", "parapecie"),
        ("To stało na nowym parapecie.", "parapecie"),
    ]:
        m = re.search(rf"\b{tok}\b", txt)
        assert m and is_prepositional_non_verb_cie(txt, m.start())

    for txt, tok in [
        ("Z całym zespołem daliśmy radę.", "zespołem"),
        ("Przed nowym fotelem stał stół.", "fotelem"),
        ("Pod ciężkim czółnem płynęła woda.", "czółnem"),
    ]:
        m = re.search(rf"\b{tok}\b", txt)
        assert m and is_prepositional_non_verb_lem(txt, m.start())

    # True verbs must NOT trigger prepositional non-verb rules
    m_v2 = re.search(r"\bWidzieliście\b", "Widzieliście to?")
    m_v1 = re.search(r"\bZrobiłem\b", "Zrobiłem to sam.")
    m_v1_prep = re.search(r"\brozmawiałem\b", "Z tym przyjacielem rozmawiałem wczoraj.")
    assert m_v2 and not is_prepositional_non_verb_cie("Widzieliście to?", m_v2.start())
    assert m_v1 and not is_prepositional_non_verb_lem("Zrobiłem to sam.", m_v1.start())
    assert m_v1_prep and not is_prepositional_non_verb_lem("Z tym przyjacielem rozmawiałem wczoraj.", m_v1_prep.start())

    # Audit E1 gate 1P helper + profiler Self-Virility morphology
    assert gate._has_1p_gendered_verb("Z całym zespołem poszły na patrol.") is False
    assert gate._has_1p_gendered_verb("Zrobiłem to sam.") is True
    assert gate._find_matched_2p_pl_token("Widzieliście to?") == "Widzieliście"
    assert gate._find_matched_2p_pl_token("W krysztalocie było jasno.") is None

    has_sv_false, _, forms_false = profiler.verify_self_virility_morphology("Rozmawiali o tym z całym zespołem.")
    assert not has_sv_false and forms_false == []
    has_sv_true, _, forms_true = profiler.verify_self_virility_morphology("Zrobiłem to sam wczoraj.")
    assert has_sv_true and any(f.lower() == "zrobiłem" for f in forms_true)


def test_b1_3_ssot_unification_and_z1_clean_entity_type():
    """B1-3: SSOT unification across translator/glossary_manager/profiler/audit_e1_gate + Z1-pure SeriesBible.get_speaker_entity_type."""
    from pathlib import Path
    import series_memory
    import translator
    import glossary_manager
    from tools import audit_e1_gate as gate

    assert {"incoming", "outgoing", "subject line", "upper left", "upper right", "lower left", "lower right", "n", "p"}.issubset(
        series_memory._ACTOR_MODE_TOKENS
    )
    assert translator._TECHNICAL_ACTOR_SUFFIXES >= series_memory._ACTOR_MODE_TOKENS

    for dup_attr in (
        "_PARTICIPANT_AGE_PREFIXES",
        "_PARTICIPANT_KIN_HEADS",
        "_MASC_NOUN_LEM_EXCEPTIONS",
        "_PL_2P_CIE_WHITELIST",
    ):
        assert not hasattr(gate, dup_attr), f"Duplicate {dup_attr} must not exist in audit_e1_gate"
    gate_src = Path(gate.__file__).read_text(encoding="utf-8")
    assert "_e1_age_pfx" not in gate_src
    assert "_e1_age_prefixes" not in gate_src
    assert "_e1_kin_heads" not in gate_src

    assert hasattr(series_memory, "DESCRIPTOR_STEM_GROUPS")
    gm_src = Path(glossary_manager.__file__).read_text(encoding="utf-8")
    assert "from series_memory import DESCRIPTOR_STEM_GROUPS" in gm_src
    assert "DESCRIPTOR_STEM_GROUPS = [" not in gm_src

    sm_src = Path(series_memory.__file__).read_text(encoding="utf-8")
    for forbidden_lit in ("arneb", "arunebu"):
        assert forbidden_lit not in sm_src.lower()


def test_b1_4_sentence_start_rule_and_long_sign_no_18_cpl_column():
    """B1-4 + P19 0l-1: Sentence-start non-name rule covers pronouns/inflected verbs + long signs avoid 18 CPL columns."""
    from avt_formatter import _is_sentence_start_non_name

    # Function words and verbal forms at index 0 must not glue to following capitalized proper names
    assert _is_sentence_start_non_name("Że") is True
    assert _is_sentence_start_non_name("Tego") is True
    assert _is_sentence_start_non_name("Mnie") is True
    assert _is_sentence_start_non_name("Zrobiłem") is True
    assert _is_sentence_start_non_name("Piotr") is False

    assert _is_proper_name_pair_split(["Że"], ["Piotr", "poszedł"]) is False
    assert _is_proper_name_pair_split(["Tego"], ["Marek", "nie", "wiedział"]) is False
    assert _is_proper_name_pair_split(["Mnie"], ["Anna", "pomogła"]) is False
    assert _is_proper_name_pair_split(["Zrobiłem"], ["Anna", "to", "sam"]) is False
    assert _is_proper_name_pair_split(["Jan"], ["Kowalski", "przyszedł"]) is True

    # P19 0l-1 (Case 1): 430-char chat block with {\an7} (no \pos) wraps cleanly <= 14 lines (not 24-29 narrow columns)
    chat_430 = (
        r"{\an7}"
        + "To jest przykładowa wiadomość na czacie grupowym po lekcjach szkolnych. "
        + "Uczniowie ustalają wspólną godzinę powrotu ze spotkania w bibliotece oraz "
        + "przekazują sobie krótkie przypomnienia dotyczące jutrzejszych zajęć. "
        + "Każdy uczestnik dopisuje swoje uwagi przed zamknięciem wątku i potwierdza udział, "
        + "aby nikt nie spóźnił się na poranne przygotowania do szkolnego festiwalu wiosennego "
        + "oraz koncertu finałowego."
    )
    out_chat = split_subtitle_syntactically(chat_430, max_line_len=38, is_ass=True, is_sign=True)
    chat_lines = out_chat[len(r"{\an7}"):].split(r"\N")
    assert len(chat_lines) <= 14, f"Expected <= 14 lines for 430-char chat, got {len(chat_lines)}: {chat_lines}"

    # P19 0l-1 (Case 2): 280-char long description with explicit {\an7\pos(232,159)} wraps cleanly <= 10 lines
    desc_280 = (
        r"{\an7\pos(232,159)}"
        + "Krótki opis nowej powieści obyczajowej przedstawiającej losy trojga przyjaciół "
        + "próbujących pogodzić codzienne obowiązki z pracą w szkolnym klubie literackim, "
        + "gdzie każde spotkanie przynosi nieoczekiwane rozmowy i ważne decyzje przed nadchodzącymi zawodami."
    )
    out_desc = split_subtitle_syntactically(desc_280, max_line_len=38, is_ass=True, is_sign=True)
    desc_lines = out_desc[len(r"{\an7\pos(232,159)}"):].split(r"\N")
    assert len(desc_lines) <= 10, f"Expected <= 10 lines for 280-char description, got {len(desc_lines)}: {desc_lines}"


def test_b1_5_long_sign_budget_and_sign_over_truncation_gate(tmp_path):
    """B1-5 / P19 0l-2: Long signs >= 50 EN chars avoid 17 CPS cap in F2 payload; gate flags <30% truncation as AMBER-SPOT."""
    from translator import (
        _append_phase2_long_sign_budget_rule,
        _prepare_long_sign_f2_items,
        compute_long_sign_char_limit,
    )

    en_letter_108 = (
        "To the student council president: please stay after afternoon classes today "
        "to review the spring budget report."
    )
    assert len(en_letter_108) >= 100
    expected_limit = compute_long_sign_char_limit(en_letter_108)
    assert expected_limit == max(int(len(en_letter_108) * 1.15), 60)

    f2_items = _prepare_long_sign_f2_items([
        {
            "id": 1,
            "is_sign": True,
            "duration_s": 1.34,
            "en": en_letter_108,
            "pl": "Do przewodniczącego samorządu: zostań po lekcjach, aby omówić raport budżetowy.",
            "condensation_directive": "HARD_CONDENSE: MAX 22 CHARS!",
            "cps_warning": "Tempo CPS: 65.0 (czas 1.3s)",
            "visual_subtext": "",
        }
    ])
    assert f2_items[0]["duration_s"] is None
    assert f2_items[0]["condensation_directive"] == ""
    assert f2_items[0]["cps_warning"] == ""
    assert f2_items[0]["sign_char_limit"] == expected_limit
    assert str(expected_limit) in f2_items[0]["visual_subtext"]

    rules_str = _append_phase2_long_sign_budget_rule("", f2_items)
    assert "DŁUGIE NAPISY EKRANOWE / LISTY" in rules_str
    assert str(expected_limit) in rules_str

    # Gate SIGN_OVER_TRUNCATION: 108 EN -> 19 PL triggers AMBER-SPOT; full >= 40 PL stays GREEN
    def _run_sign_case(tag: str, pl_text: str):
        en_p = tmp_path / f"{tag}.en.ass"
        pl_p = tmp_path / f"{tag}.pl.ass"
        ev_p = tmp_path / f"{tag}_events.jsonl"
        s_en = pysubs2.SSAFile()
        s_pl = pysubs2.SSAFile()
        s_en.append(pysubs2.SSAEvent(start=1000, end=2340, style="Sign", name="Sign", text=en_letter_108))
        s_pl.append(pysubs2.SSAEvent(start=1000, end=2340, style="Sign", name="Sign", text=pl_text))
        s_en.save(str(en_p))
        s_pl.save(str(pl_p))
        ev_p.write_text(
            "\n".join([
                json.dumps({"stage": "cli_init", "payload": {"paths": {"subs_file": str(en_p)}, "models": {"f1": "gemini-4-hydrogen"}}}),
                json.dumps({
                    "stage": "line_evolution",
                    "payload": {
                        "line_id": 0,
                        "start_ms": 1000,
                        "end_ms": 2340,
                        "is_sign": True,
                        "en_text": en_letter_108,
                        "linter_pl": pl_text,
                    },
                }),
            ]) + "\n",
            encoding="utf-8",
        )
        return evaluate_episode_e1(events_path=ev_p, pl_path=pl_p, en_path=en_p)

    res_trunc = _run_sign_case("trunc", "Czekaj po lekcjach!")
    trunc_flags = [f for f in res_trunc["amber_flags"] if f.get("code") == "SIGN_OVER_TRUNCATION"]
    assert len(trunc_flags) == 1
    assert "EN(" in trunc_flags[0]["snippet"]
    assert res_trunc["status"] == "AMBER-SPOT"

    res_full = _run_sign_case(
        "full",
        "Do przewodniczącego samorządu: proszę zostać dzisiaj po popołudniowych lekcjach, aby omówić raport budżetu wiosennego.",
    )
    assert [f for f in res_full["amber_flags"] if f.get("code") == "SIGN_OVER_TRUNCATION"] == []
    assert res_full["status"] == "GREEN"


def test_b2_1_sanitize_toponymic_pleonasms_and_stuttering():
    """B2-1: Word-boundary descriptor pleonasms, no substring corruption on rzec/rzek, and 100% idempotence."""
    from series_memory import sanitize_toponymic_pleonasms_and_stuttering as fn

    # Legitimate pleonasm & stuttering collapse + idempotence
    cases = [
        ("z prowincji Prowincja Prowincja KrainaAlfa", "z prowincji KrainaAlfa"),
        ("Prowincja Prowincja KrainaAlfa", "Prowincja KrainaAlfa"),
        ("Prowincja Prowincja Prowincja KrainaAlfa", "Prowincja KrainaAlfa"),
        ("Zamek Zamek Zamek TwierdzaBeta", "Zamek TwierdzaBeta"),
        ("nad rzeką Rzeka DolinaGamma", "nad rzeką DolinaGamma"),
    ]
    for src, expected in cases:
        out = fn(src)
        assert out == expected, f"{src!r} -> {out!r} != {expected!r}"
        assert fn(out) == out, f"Non-idempotent: {out!r} -> {fn(out)!r}"

    # Must NEVER corrupt common words containing descriptor substrings or reduplicated non-descriptors
    protected = [
        "Przekracza rzekę DolinaAlfa o świcie.",
        "Trzecioklasistom Rzeka Alfa jest dobrze znana.",
        "Sprzeciwił się rzece KrainaBeta.",
        "Zobaczył przeciwnika na Rzece Gamma.",
        "Walczył przeciwko Rzece Delta.",
        "Stary dworzec Rzeka Epsilon stoi pusty.",
        "Musi przechować rzekę skarbów.",
        "Chcą przekroczyć Rzekę Omega przed nocą.",
        "Prowincja KrainaAlfa leży na północy.",
        "Bara Bara krzyknął tłum.",
        "Niko Niko uśmiechnął się szeroko.",
    ]
    for src in protected:
        assert fn(src) == src, f"Corrupted protected text: {src!r} -> {fn(src)!r}"


def test_b2_2_generate_polish_name_declension_and_adjective_guards():
    """B2-2: Indeclinable female non-a names, apostrophe-free Ms (-cie/-dzie), Western -e UNKNOWN guard, and vowel-stem -a PWN rules."""
    from series_memory import generate_polish_name_declension as decl, is_polish_adjective

    # 1. UNEXPECTED_DECLENSION_OF_INVARIABLE & is_polish_adjective foreign/ALL-CAPS guards
    for tok in ("ANNE", "KATE", "VERNE", "Anne", "Jeanne", "Annette", "Lorne", "Signe", "Allne"):
        assert is_polish_adjective(tok) is False, f"{tok} falsely classified as adjective"
    assert is_polish_adjective("czarne") is True
    assert is_polish_adjective("srebrne") is True

    for fem_name in ("Irene", "Helene", "Anne", "Nene", "Annette", "Maki"):
        d = decl(fem_name, "FEMALE")
        assert all(v == fem_name for v in d.values()), f"Female non-a name declined: {fem_name} -> {d}"

    # Polish feminine -a adjectival surnames still decline properly
    d_adj_fem = decl("Kowalska", "FEMALE")
    assert d_adj_fem["D"] == "Kowalskiej" and d_adj_fem["N"] == "Kowalską"

    # 2. APOSTROPHE_ARTIFACT: -te -> -cie, -de -> -dzie (NO 'cie/'dzie) & UNKNOWN Western feminine -e indeclinable
    assert decl("Pete", "MALE")["Ms"] == "Pecie"
    assert decl("White", "MALE")["Ms"] == "Whicie"
    assert decl("Claude", "MALE")["Ms"] == "Claudzie"
    assert decl("Stude", "MALE")["Ms"] == "Studzie"
    for unk_fem in ("Annette", "Juliette", "Camille", "Estelle", "Marianne", "Corinne", "Emmemme"):
        d_u = decl(unk_fem, "UNKNOWN")
        assert all(v == unk_fem for v in d_u.values()), f"UNKNOWN Western feminine {unk_fem} declined: {d_u}"

    # 3. DOUBLE_VOWEL_COLLISION: -V+ia, -C+ia, -ea, -oa, -ua
    d_v_ia = decl("Maia", "FEMALE")
    assert d_v_ia["D"] == "Mai" and d_v_ia["C"] == "Mai" and d_v_ia["Ms"] == "Mai" and d_v_ia["W"] == "Maio"
    d_c_ia = decl("Livia", "FEMALE")
    assert d_c_ia["D"] == "Livii" and d_c_ia["C"] == "Livii" and d_c_ia["Ms"] == "Livii"
    d_ea = decl("Galilea", "FEMALE")
    assert d_ea["D"] == "Galilei" and d_ea["B"] == "Galileę" and d_ea["N"] == "Galileą" and d_ea["W"] == "Galileo"
    d_oa_short = decl("Noa", "FEMALE")
    assert all(v == "Noa" for v in d_oa_short.values())
    d_oa_long = decl("Genoa", "FEMALE")
    assert d_oa_long["D"] == "Genoi" and d_oa_long["W"] == "Genoa"
    d_ua = decl("Manua", "FEMALE")
    assert d_ua["D"] == "Manui" and d_ua["W"] == "Manuo"


def test_b2_3_origin_undecorated_names_and_canon_oblique():
    """B2-3: Origin case sensitivity + surname lookahead, undecorated names idempotence/casing/gender guard, and canon oblique ASS/idempotence."""
    from series_memory import (
        sanitize_toponymic_origin_and_companionship as fn_orig,
        fix_undecorated_names as fn_undec,
        _fix_undecorated_male_names_impl as fn_undec_m,
        sanitize_canon_compound_oblique_cases as fn_canon,
    )

    # 1. sanitize_toponymic_origin_and_companionship: NO mutation on lowercase pronouns/common nouns
    for safe_s in (
        "Wrócili z nią do domu.",
        "Przyszli z tobą na naradę.",
        "Wyszli ze mną przed bramę.",
        "Przybyli z pomocą o świcie.",
        "Wrócił z dziewczyną z miasta.",
    ):
        assert fn_orig(safe_s) == safe_s, f"Mutated safe lowercase instrumental: {safe_s} -> {fn_orig(safe_s)}"

    # Toponym companionship with custom glossary: strips -em alone, skips when followed by capitalized surname
    cg = {"Valdoren": "Królestwo Valdoren"}
    out_top = fn_orig("Sojusz z Valdorenem trwa.", custom_glossary=cg)
    assert out_top == "Sojusz z Valdoren trwa."
    assert fn_orig(out_top, custom_glossary=cg) == out_top
    out_surname = fn_orig("Rozmawiałem z Valdorenem Kowalskim wczoraj.", custom_glossary=cg)
    assert out_surname == "Rozmawiałem z Valdorenem Kowalskim wczoraj."

    # 2. fix_undecorated_names: case preservation, female/invariable protection, ASS tag protection, 100% idempotence
    assert fn_undec("Poszedłem z Karo po pracy.", character_names=["KARO"]) == "Poszedłem z Karo po pracy."
    assert fn_undec("Idę do Tomasz po pracy.", character_names=["TOMASZ"]) == "Idę do Tomasza po pracy."
    assert fn_undec("List od Mire!", character_names=["Mire"]) == "List od Mire!"
    assert fn_undec("Rozmawiałem z Eveline.", character_names=["Eveline"]) == "Rozmawiałem z Eveline."
    assert fn_undec("Prezent dla Ave!", character_names=["Ave"]) == "Prezent dla Ave!"
    assert fn_undec(r"{\pos(10,20)}Idę do Tomasz.", character_names=["Tomasz"]) == r"{\pos(10,20)}Idę do Tomasza."
    assert fn_undec(r"{\komentarz do Tomasz}Cześć.", character_names=["Tomasz"]) == r"{\komentarz do Tomasz}Cześć."

    # Idempotence on explicit male names
    for sample in (
        "Idę do Tomasz po pracy.",
        "To jest prezent dla Marek.",
        "Poszedłem z Piotr na spacer.",
    ):
        once = fn_undec(sample, character_names=["Tomasz", "Marek", "Piotr"])
        assert fn_undec(once, character_names=["Tomasz", "Marek", "Piotr"]) == once

    # Direct apostrophe idempotence in fix_undecorated_male_names
    assert fn_undec_m("List od Pete'a!", character_names=["Pete"]) == "List od Pete'a!"

    # 3. sanitize_canon_compound_oblique_cases: ASS block protection & full idempotence
    assert fn_canon("Walczy dla Król Demonów.") == "Walczy dla Króla Demonów."
    assert fn_canon("Walczy dla Króla Demonów.") == "Walczy dla Króla Demonów."
    assert fn_canon(r"{\komentarz dla Król Demonów}Idziemy.") == r"{\komentarz dla Król Demonów}Idziemy."
    assert fn_canon("Rozmawiamy o Drzewo Świata.") == "Rozmawiamy o Drzewo Świata."
    assert fn_canon("Idę do Taro Kamury.") == "Idę do Taro Kamury."
    assert fn_canon("Rozmawiam z Karo Moryną.") == "Rozmawiam z Karo Moryną."


def test_b2_4_clean_fake_name_apostrophes_and_romaji_mora_e():
    """B2-4: Full-syllable romaji -e validation, Polish-ending-only apostrophe guard, ASS protection, and PWN -Cy'ego/-Ce'a preservation."""
    from series_memory import clean_fake_name_apostrophes as fn_apo, is_japanese_cv_mora_e_name as fn_mora

    # 1. Full-syllable romaji validation for -e names
    for valid_jp in ("Daisuke", "Nanase", "Tsubame", "Shinnosuke", "Kaede"):
        assert fn_mora(valid_jp) is True, f"Valid romaji -e rejected: {valid_jp}"
    for western_e in ("Eugene", "Jade", "Solitaire", "White", "Wayne", "Fate", "Blackmore", "Diane", "Pete", "Verne"):
        assert fn_mora(western_e) is False, f"Western silent-e misclassified as Japanese mora: {western_e}"

    # 2. Protected English contractions, romaji n', PWN consonant+y, PWN silent-e, and ASS blocks
    protected = [
        "It's fine, Let's go, Don't stop, You're ready, Women's team.",
        "Ten'yuu i Kan'ami rozmawiają.",
        "Dom Andy'ego, Harry'ego, Billy'ego i Ivy'ego.",
        "Miecz Eugene'a, Jade'a, Solitaire'a, White'a, Wayne'a, Fate'a i Blackmore'a.",
        r"{\komentarz Bohater'a}Witaj w domu.",
    ]
    for txt in protected:
        assert fn_apo(txt) == txt, f"Protected apostrophe corrupted: {txt!r} -> {fn_apo(txt)!r}"

    # 3. Fake apostrophes still cleaned & 100% idempotent
    cleaned_cases = [
        ("Widziałem Ray'a wczoraj.", "Widziałem Raya wczoraj."),
        ("Widziałem Bohater'a w lesie.", "Widziałem Bohatera w lesie."),
        ("Daj to Daisuke'a!", "Daj to Daisuke!"),
        ("Rozmawiałem z Rin'a.", "Rozmawiałem z Rin."),
    ]
    for src, expected in cleaned_cases:
        out = fn_apo(src)
        assert out == expected, f"{src!r} -> {out!r} != {expected!r}"
        assert fn_apo(out) == out


def test_b2_5_sanitize_toponymic_preposition_governance():
    """B2-5: Dual-case preposition guard (only fem -a), invariable case preservation, and foreign proper names."""
    fn = sanitize_toponymic_preposition_governance

    # 1. Dual-case prepositions (w/we/o/po/za/pod/nad/przed): B == M non-(-a) nouns MUST remain untouched
    preserved_dual = [
        "Wpadli w morze Południa.",
        "Zstąpił w otchłań Ciemności.",
        "Runął w przepaść Zapomnienia.",
        "Walczył o oddział Zwiadowców.",
        "Oddał życie za Zakon Światła.",
        "Weszli w plac zabaw.",
        "Wszedł pod zamek Północy.",
        "Przeleciał nad las Wschodu.",
        "Wyszedł przed pałac Króla.",
        "Przeszedł w wrota Świątyni.",
    ]
    for s in preserved_dual:
        assert fn(s) == s
        assert fn(fn(s)) == s

    # Feminine -a nouns (B != M) after dual-case prepositions STILL inflect
    assert fn("Uczyli się w Akademia Magii.") == "Uczyli się w akademii Magii."
    assert fn("Schowali się w Cytadela Cieni.") == "Schowali się w cytadeli Cieni."
    assert fn("Ukryli się za Wieża Północy.") == "Ukryli się za wieżą Północy."
    assert fn("Stanęli przed Brama Zachodu.") == "Stanęli przed bramą Zachodu."

    # Unambiguous prepositions (Genitive/Dative/przy) still inflect non-(-a) heads
    assert fn("Weszli do zamek Północy.") == "Weszli do zamku Północy."
    assert fn("Uciekają z Wieża Babel.") == "Uciekają z wieży Babel."
    assert fn("Wstąpiłem do Gildia Kupców.") == "Wstąpiłem do gildii Kupców."
    assert fn("Wkroczyliśmy do Las Mroku.") == "Wkroczyliśmy do lasu Mroku."
    assert fn("Idziemy do Miasto Elds.") == "Idziemy do miasta Elds."
    assert fn("Stali przy Las Północy.") == "Stali przy lesie Północy."

    # 2. Invariable heads (inflected.lower() == head.lower()): preserve original capitalization
    assert fn("Wracamy do Imperium Północy.") == "Wracamy do Imperium Północy."
    assert fn("Uciekli z Sanktuarium Cieni.") == "Uciekli z Sanktuarium Cieni."

    # 3. Foreign two-word proper names (Port Artur, Las Vegas, Loch Ness) stay untouched
    for foreign_name in (
        "Płyniemy do Port Artur.",
        "Lecimy do Las Vegas.",
        "Byliśmy przy Loch Ness.",
        "Wrócili z Port Royal.",
        "Pojechali do Las Palmas.",
    ):
        assert fn(foreign_name) == foreign_name
        assert fn(fn(foreign_name)) == foreign_name

    # Idempotence across mutated samples + ASS tag shielding
    for s in (
        "Uczyli się w Akademia Magii.",
        "Weszli do zamek Północy.",
        "{\\comment do zamek Północy} Idziemy do zamek Północy.",
    ):
        out = fn(s)
        assert fn(out) == out
    assert fn("{\\comment do zamek Północy} Idziemy do zamek Północy.").startswith("{\\comment do zamek Północy}")


def test_b2_6_punctuation_lexical_and_preposition_fixes():
    """B2-6: strip_binary_alt_comma_before_czy guards, no surname truncation, Witaj/slander/zazdrości fixes."""
    import re
    from series_memory import (
        sanitize_lexical_text,
        sanitize_closed_idioms_and_prepositions,
        strip_binary_alt_comma_before_czy,
    )

    # 1. strip_binary_alt_comma_before_czy:
    # 1a. Repeated correlative 'czy ..., czy ...' within the same sentence MUST keep the comma
    for s in (
        "Czy chcesz herbatę, czy nie?",
        "Czy pójdziesz w kapciach, czy bez?",
        "Nieważne, czy się zgodzisz, czy nie.",
    ):
        assert sanitize_lexical_text(s) == s
        assert sanitize_lexical_text(sanitize_lexical_text(s)) == s

    # 1b. Subordinate clauses before ', czy' MUST keep the comma
    for s in (
        "Skoro już tu jesteś, czy nie pomożesz?",
        "Jeśli wygrasz, czy nie wrócisz?",
        "Jeżeli pada, czy tak zostawisz?",
        "Gdyby przyszedł, czy nie powiedziałbyś mu?",
        "Kiedy wrócisz, czy nie zadzwonisz?",
        "Choć to trudne, czy nie spróbujesz?",
        "Chociaż późno, czy nie wyjdziemy?",
        "Ponieważ się boję, czy nie zostaniesz?",
        "Bo widzisz, czy nie lepiej poczekać?",
        "Zrobiłem to, żeby zobaczyć, czy nie kłamie.",
        "Zanim odejdziesz, czy nie powiesz prawdy?",
        "Dopóki trwa noc, czy nie powinniśmy czekać?",
        "Mimo chłodu, czy nie wyjdziemy?",
    ):
        assert sanitize_lexical_text(s) == s

    # 1c. Vocative after ...\N boundary (both new regex and legacy \b caller regex)
    voc_line = "Wróciłeś...\\NMariko, czy tak?"
    assert sanitize_lexical_text(voc_line) == voc_line
    legacy_re = re.compile(r"\b([A-Za-ząćęłńóśźż0-9\-]+),\s+czy\s+(bez|nie|tak)\b")
    assert legacy_re.sub(strip_binary_alt_comma_before_czy, voc_line) == voc_line

    # True binary alternatives still strip comma and stay idempotent
    for raw, exp in (
        ("Będziesz w kapciach, czy bez?", "Będziesz w kapciach czy bez?"),
        ("Pójdziesz tam dzisiaj, czy nie?", "Pójdziesz tam dzisiaj czy nie?"),
        ("Czy to prawda? Pójdziesz tam, czy nie?", "Czy to prawda? Pójdziesz tam czy nie?"),
    ):
        out = sanitize_lexical_text(raw)
        assert out == exp
        assert sanitize_lexical_text(out) == out

    # 2. No blind '-a' truncation on surnames after titles
    for s in (
        "Pan Kurosawa przyszedł na spotkanie.",
        "Doktor Kagawa ukończył badania.",
        "Profesor Kimura napisał raport.",
        "Pan Morikawa Satoru wygrał turniej.",
    ):
        assert sanitize_lexical_text(s) == s

    # 3. TYPO_NORMALIZATIONS & sanitize_closed_idioms_and_prepositions (Z16-amendment #16: 'Witaj z powrotem' preserved)
    assert sanitize_lexical_text("Witaj z powrotem, braciszku!") == "Witaj z powrotem, braciszku!"
    assert sanitize_lexical_text("Szefie, witaj z powrotem.") == "Szefie, witaj z powrotem."
    assert sanitize_lexical_text("Witaj z powrotem w domu") == "Witaj z powrotem w domu"
    assert sanitize_lexical_text("Witajcie z powrotem, drużyno!") == "Witajcie z powrotem, drużyno!"
    assert sanitize_lexical_text("Ale żenada!") == "Ale żenada!"
    assert sanitize_lexical_text("Żenada.") == "Żenada."
    assert sanitize_lexical_text("On wyleciał ze szkoły rok temu.") == "On wyleciał ze szkoły rok temu."

    # 'z zazdrości' MUST NOT become 'ze zazdrości'; 'ze stali' / 'ze złota' / 'ze strachu' remain active
    assert sanitize_closed_idioms_and_prepositions("Zrobił to z zazdrości.") == "Zrobił to z zazdrości."
    assert sanitize_lexical_text("Pękł z zazdrości.") == "Pękł z zazdrości."
    assert sanitize_closed_idioms_and_prepositions("Miecz z stali i z strachu.") == "Miecz ze stali i ze strachu."

    # Idempotence on all modified lexical outputs
    for s in (
        "Witaj z powrotem, braciszku!",
        "Szefie, witaj z powrotem.",
        "Witaj z powrotem w domu",
        "Będziesz w kapciach, czy bez?",
        "Miecz z stali i z zazdrości.",
    ):
        out = sanitize_lexical_text(s)
        assert sanitize_lexical_text(out) == out


def test_b2_7_translator_sanitizers_and_idempotence():
    """B2-7: sanitize_sub_text (\\N ale, <Mrówka>, preserve_ass_tags), clean_orphaned_dialogue_dashes, _strip_inflected_jp_honorifics."""
    from translator import (
        sanitize_sub_text,
        clean_orphaned_dialogue_dashes,
        _strip_inflected_jp_honorifics,
    )

    # 1. sanitize_sub_text: mid-sentence ' \Nale' / ' \Nod' / ' \Naby' / ' \Nani' MUST NOT become 'Nale'/'Nod'
    for sample in (
        r"Chciałem przyjść, \Nale zabrakło czasu.",
        r"Wróciliśmy \Nod razu do bazy.",
        r"Zrób to szybko, \Naby zdążyć.",
        r"Ani tutaj, \Nani tam.",
    ):
        out = sanitize_sub_text(sample, is_ass=True)
        assert out == sample
        assert sanitize_sub_text(out, is_ass=True) == out

    # Leading / after '}' / after opening punct '\Nie' / '\Na' still repaired (OBS-46)
    assert sanitize_sub_text(r"{\i1}\Nie mam pojęcia.{\i0}", is_ass=True) == r"{\i1}Nie mam pojęcia.{\i0}"
    assert sanitize_sub_text(r"\Na pewno wrócimy.", is_ass=True) == "Na pewno wrócimy."

    # Angle-bracketed Polish/fantasy names MUST NOT be eaten as HTML tags
    for sample in (
        "Typ zwiadowczy <Mrówka>",
        "Klasa <Lew> oraz <Wilk>",
        "<i>Kursywa</i> i <Mrówka>",
    ):
        out = sanitize_sub_text(sample, is_ass=True)
        assert "<Mrówka>" in out or "<Lew>" in out
        assert sanitize_sub_text(out, is_ass=True) == out
    assert sanitize_sub_text("<font color='#fff'>Tekst</font><br>Koniec", is_ass=True) == "TekstKoniec"

    # Default preserve_ass_tags=False keeps Z16 test_system.py:377 positioning strip;
    # preserve_ass_tags=True retains legal ASS override tags and strips empty '{}' / comments '{komentarz}'
    assert sanitize_sub_text(r"{\pos(100,200)\an8}Wszyscy patrzą na bohatera") == "Wszyscy patrzą na bohatera"
    assert (
        sanitize_sub_text(r"{\pos(100,200)\an8}{komentarz}{}Tekst{\fad(100,100)}", is_ass=True, preserve_ass_tags=True)
        == r"{\pos(100,200)\an8}Tekst{\fad(100,100)}"
    )

    # 2. clean_orphaned_dialogue_dashes: preserve {\i1}, 100% idempotence, preserve decorative '— Tytuł —'
    assert clean_orphaned_dialogue_dashes(r"{\i1}- Pojedyncza myśl.{\i0}") == r"{\i1}Pojedyncza myśl.{\i0}"
    assert clean_orphaned_dialogue_dashes("— Tytuł Odcinka —") == "— Tytuł Odcinka —"
    assert clean_orphaned_dialogue_dashes(r"{\an8}— Prolog —") == r"{\an8}— Prolog —"
    for sample in (
        r"{\i1}- Pierwsza.\N{\i1}- Druga.",
        r"- {\i1}- Pierwsza.\N- {\i1}- Druga.",
        r"{\pos(100,200)}- Gratulacje... - {\c&H0000FF&}Dziękuję!",
        r"{\i1}- Gdzie idziesz?{\i0}\N{\i1}Wracam do domu.{\i0}",
        r"- {\i1}- Pojedyncza linia.",
        r"Cześć!\N{\c&H0000FF&}- Hejka!",
        "— Rozdział 1 —",
    ):
        once = clean_orphaned_dialogue_dashes(sample)
        twice = clean_orphaned_dialogue_dashes(once)
        assert twice == once, f"Non-idempotent dash cleanup: {sample!r} -> {once!r} -> {twice!r}"
        assert r"- {\i1}- " not in once

    # 3. _strip_inflected_jp_honorifics: protect historical '-chan', lowercase onomatopoeia, chained idempotence
    assert _strip_inflected_jp_honorifics("Kubilaj-chan rządził imperium.") == "Kubilaj-chan rządził imperium."
    assert _strip_inflected_jp_honorifics("Czyngis-chanem i Batu-chana.") == "Czyngis-chanem i Batu-chana."
    assert _strip_inflected_jp_honorifics("Ogedej-chan rozkazał odwrót.") == "Ogedej-chan rozkazał odwrót."
    assert _strip_inflected_jp_honorifics("Słychać tylko ra-ta-tan w oddali!") == "Słychać tylko ra-ta-tan w oddali!"
    assert _strip_inflected_jp_honorifics("Ra-ta-tan! Co za rytm!") == "Ra-ta-tan! Co za rytm!"
    assert _strip_inflected_jp_honorifics("Ćwiczy Tai-chi od rana.") == "Ćwiczy Tai-chi od rana."
    chained = _strip_inflected_jp_honorifics("Rozmawiałem z Hon-chan-sanem.")
    assert chained == "Rozmawiałem z Honem."
    assert _strip_inflected_jp_honorifics(chained) == chained
    chained_bare = _strip_inflected_jp_honorifics("Hej, Hon-chan-san!")
    assert chained_bare == "Hej, Hon!"
    assert _strip_inflected_jp_honorifics(chained_bare) == chained_bare


def test_b2_8_avt_formatter_sign_stability_and_idempotence():
    """B2-8: SIGN_IDEMPOTENCE_FAILURE, SIGN_VERTICAL_COLUMN (\\h + min_sign_cpl=24), SIGN_TAG_CORRUPTION."""
    from avt_formatter import clean_text_for_len, split_subtitle_syntactically
    from avt_linter import EpisodeQualityGate

    gate = EpisodeQualityGate()

    # 1. SIGN_IDEMPOTENCE_FAILURE: decorative or single-dash signs NEVER become dual-speaker '- ...\\N- ...'
    dash_sign = r"{\an8}- O ja! To twoja młodsza siostra? Jest przeurocza!"
    s1 = split_subtitle_syntactically(dash_sign, is_ass=True, is_sign=True)
    s2 = split_subtitle_syntactically(s1, is_ass=True, is_sign=True)
    assert s2 == s1, f"Sign dash not idempotent: {s1!r} -> {s2!r}"
    assert r"\N- " not in s2

    dec_sign = r"{\an8}— Tytuł Rozdziału —"
    assert split_subtitle_syntactically(dec_sign, is_ass=True, is_sign=True) == dec_sign

    # 3-line positioned sign <= 48 chars stays idempotent across split + normalize_ass_tags_and_sign_layout
    three_line_sign = r"{\pos(965,279)}Nawet jeśli\N tylko ja powinnam\N myśleć o sobie..."
    st3 = gate.normalize_ass_tags_and_sign_layout(
        split_subtitle_syntactically(three_line_sign, is_ass=True, is_sign=True),
        is_sign=True,
    )
    st4 = gate.normalize_ass_tags_and_sign_layout(
        split_subtitle_syntactically(st3, is_ass=True, is_sign=True),
        is_sign=True,
    )
    assert st4 == st3, f"Sign chain not idempotent: stage3={st3!r} vs stage4={st4!r}"

    # 2. SIGN_VERTICAL_COLUMN: \\h padding collapsed in length measurement; positioned signs > 45 chars use min_sign_cpl=24
    padded_sign = r"{\pos(66,1300)\an7}Poimprezować\N\h\h\h\h\h\h\h\h\h\h\h\h\h\h\h\h\h\hz rodziną i przyjaciółmi"
    assert clean_text_for_len(padded_sign) == "Poimprezować z rodziną i przyjaciółmi"
    out_pad = split_subtitle_syntactically(padded_sign, is_ass=True, is_sign=True)
    assert out_pad.count(r"\N") == 1, f"Hard-space padded sign shattered into column: {out_pad!r}"
    assert split_subtitle_syntactically(out_pad, is_ass=True, is_sign=True) == out_pad

    long_pos_sign = r"{\pos(500,300)}Profesor Wydziału Historycznego Uniwersytetu Północnego"
    out_long = split_subtitle_syntactically(long_pos_sign, is_ass=True, is_sign=True)
    segs_long = [clean_text_for_len(p) for p in out_long.split(r"\N")]
    single_word_segs = sum(1 for seg in segs_long if len(seg.split()) <= 1)
    assert single_word_segs < max(2, len(segs_long) - 1), f"Vertical column on positioned sign: {out_long!r}"
    st3_long = gate.normalize_ass_tags_and_sign_layout(out_long, is_sign=True)
    st4_long = gate.normalize_ass_tags_and_sign_layout(
        split_subtitle_syntactically(st3_long, is_ass=True, is_sign=True),
        is_sign=True,
    )
    assert st4_long == st3_long

    # 3. SIGN_TAG_CORRUPTION: multi-line sign with inline override tags ({\fs80}, {\c...}) preserves inline tags
    inline_sign = r"{\an5\pos(419,163)}Prywatna Akademia Północy \NKapitan drużyny koszykówki \N{\fs80} Marek Nowak"
    out_inline = split_subtitle_syntactically(inline_sign, is_ass=True, is_sign=True)
    assert r"{\fs80}" in out_inline
    assert split_subtitle_syntactically(out_inline, is_ass=True, is_sign=True) == out_inline


def test_b2_9_multi_actor_prepositional_cie_and_translator_guards():
    """B2-9: POLISH_NON_VERB_LEM_SSOT, multi-actor AND/SLASH_WITH_MODE, prep+det -cie, and translator DEF-02 shields."""
    import re
    import pysubs2
    from series_memory import (
        POLISH_NON_VERB_CIE_SSOT,
        POLISH_NON_VERB_LEM_SSOT,
        _is_multi_speaker_delimited_tag,
        is_polish_adjective,
        is_prepositional_non_verb_cie,
    )
    from translator import (
        _is_verified_dual_voice_event,
        _is_verified_plural_2p_line,
        extract_typesetting_tags,
    )

    # 1. 'badałem' removed from POLISH_NON_VERB_LEM_SSOT; Polish 'obronne' adjective preserved
    assert "badałem" not in POLISH_NON_VERB_LEM_SSOT
    assert is_polish_adjective("obronne") is True
    assert is_polish_adjective("Anne") is False
    assert is_polish_adjective("Charlotte") is False

    # 2. Multi-actor delimited tags: '/' with mode token AND word joiners ('and', 'i', 'vs.')
    for multi in (
        "HERO_A/HERO_B/I",
        "ALPHA/BETA/GAMMA/I",
        "Kora and Mela",
        "Bram and Luna (ad)",
        "CHILD A AND D",
        "Marek i Anna",
        "Rycerz vs. Smok",
    ):
        assert _is_multi_speaker_delimited_tag(multi) is True, f"Expected multi-actor: {multi}"
    for single in ("HERO_A/I", "HERO_A/OFFSCREEN", "HERO_A/FLASHBACK/I", "Marek", "Kowalski, Jan"):
        assert _is_multi_speaker_delimited_tag(single) is False, f"Expected single-actor: {single}"

    # 3. Extended is_prepositional_non_verb_cie (prep + det [+ adj] + noun) & POLISH_NON_VERB_CIE_SSOT
    for noun_word in (
        "zaklęcie", "podejście", "pożarcie", "oszuście", "ściągnięcie",
        "pokrycie", "zaczerpnięcie", "dobrobycie", "eskorcie",
    ):
        assert noun_word in POLISH_NON_VERB_CIE_SSOT

    for phrase, target_word in (
        ("W tym teście nie było błędów.", "teście"),
        ("W tej yukacie wygląda elegancko.", "yukacie"),
        ("Na moim uniwersytecie wykłada profesor.", "uniwersytecie"),
        ("W swojej nowej komnacie czekała cisza.", "komnacie"),
        ("Na jego koncie nic nie zostało.", "koncie"),
        ("Przy jej portrecie stoi świeca.", "portrecie"),
        ("W tej dużej chacie mieszka zielarka.", "chacie"),
        ("W tym wystawnym bankiecie uczestniczyli goście.", "bankiecie"),
    ):
        m = re.search(rf"\b{target_word}\b", phrase)
        assert m is not None
        assert is_prepositional_non_verb_cie(phrase, m.start()) is True, f"Missed prep+det noun: {phrase}"

    for verb_phrase, target_verb in (
        ("O tym wiecie już od dawna.", "wiecie"),
        ("O nim mówicie za często.", "mówicie"),
        ("Z nim idziecie do lasu.", "idziecie"),
        ("O tym myślicie każdego dnia.", "myślicie"),
        ("W tym widzicie rozwiązanie.", "widzicie"),
        ("Po tym poznacie prawdę.", "poznacie"),
        ("Nad tym pracujecie od tygodnia.", "pracujecie"),
    ):
        m = re.search(rf"\b{target_verb}\b", verb_phrase)
        assert m is not None
        assert is_prepositional_non_verb_cie(verb_phrase, m.start()) is False, f"False non-verb on 2P verb: {verb_phrase}"

    # 4. translator._is_verified_plural_2p_line shield (0 B in scene_discourse.py)
    for non_plural in (
        "Wasza Wysokość, proszę usiąść.",
        "Wasza Królewska Mość, raport jest gotowy.",
        "W tym teście pojawiło się dziwne zaklęcie.",
        "W swojej nowej komnacie zmieniła podejście.",
        "Na jego koncie i przy jej portrecie w eskorcie.",
        "To było doskonałe pokrycie i zaczerpnięcie tchu.",
    ):
        assert _is_verified_plural_2p_line(non_plural) is False, f"False plural detected: {non_plural}"

    for true_plural in (
        "Czy wy wiecie, co robicie?",
        "O tym wiecie najlepiej!",
        "Idźcie natychmiast na posterunek!",
        "Wasze zadanie jest proste.",
        "Widzieliście to na własne oczy?",
    ):
        assert _is_verified_plural_2p_line(true_plural) is True, f"Missed real 2P plural: {true_plural}"

    # 5. translator._is_verified_dual_voice_event shield (explicit \N + no single named actor)
    ev_anon_dual = pysubs2.SSAEvent(start=1000, end=3000, name="", text=r"- Cześć!\N- Hejka!")
    ev_multi_dual = pysubs2.SSAEvent(start=1000, end=3000, name="HeroA and HeroB", text=r"- Cześć!\N- Hejka!")
    ev_single_named = pysubs2.SSAEvent(start=1000, end=3000, name="HeroA", text=r"- Pierwsza.\N- Druga.")
    ev_bare_nl = pysubs2.SSAEvent(start=1000, end=3000, name="", text="- Pierwsza.\n- Druga.")
    assert _is_verified_dual_voice_event(ev_anon_dual) is True
    assert _is_verified_dual_voice_event(ev_multi_dual) is True
    assert _is_verified_dual_voice_event(ev_single_named) is False
    assert _is_verified_dual_voice_event(ev_bare_nl) is False

    # 6. extract_typesetting_tags preserves inline override tags inside sign body (SIGN_TAG_CORRUPTION fix)
    pref, rem = extract_typesetting_tags(r"{\an5\pos(400,160)}Akademia Północy \N{\fs80} Marek Nowak")
    assert pref == r"{\an5\pos(400,160)}"
    assert r"{\fs80}" in rem


def test_b2_10_audit_e1_gate_calibration_all_six_rules(tmp_path: Path):
    """B2-10: Number words/percent/fractions, 1:N sign truncation, morph -łam, Pani Doktor, grade-A break, \\NN N-words."""
    import json
    import pysubs2
    from tools import audit_e1_gate as gate

    # 1. _PL_NUMBER_WORD_RE + _find_dropped_dialogue_number
    for en_s, pl_s in (
        ("There are 10 of them.", "Jest ich dziesięcioro."),
        ("I found 12 volunteers.", "Znalazłem kilkoro ochotników."),
        ("Give me 10 coins.", "Daj mi dychę!"),
        ("It costs 100 coins.", "Kosztuje stówę."),
        ("Wait 15 minutes.", "Poczekaj kwadrans."),
        ("In 24 hours we leave.", "Za dobę wyruszamy."),
        ("After 12 months of training.", "Po całym roku treningu."),
        ("Over 100 years ago.", "Przed stuleciami."),
        ("That is 100 percent certain.", "To całkowita pewność."),
        ("Not even 1/100 of his strength.", "Nawet ułamek jego siły."),
        ("Score dropped to 10 points.", "Wynik spadł do zera."),
    ):
        assert gate._find_dropped_dialogue_number(en_s, pl_s) is None, f"FP dropped number: {en_s!r} / {pl_s!r}"
    # True numeric drop MUST still trigger
    assert gate._find_dropped_dialogue_number("There are 40 soldiers outside.", "Na zewnątrz stoi mnóstwo żołnierzy.") == "40"

    # 2. Morphosyntactic -łam rule (_is_non_past_or_noun_lam)
    for neutral_lam in ("zwołam", "skłam", "nakłam", "okłam", "wywołam", "podziałam", "oddziałam", "zapałam", "chłam", "szlam", "odłam", "przełam"):
        assert gate._is_non_past_or_noun_lam(neutral_lam) is True, f"Expected non-past/noun -łam: {neutral_lam}"
    assert gate._is_non_past_or_noun_lam("ułam", "Znalazłem w ułam kamienia.", 12) is True
    for real_past_fem in ("poszłam", "widziałam", "powiedziałam", "wiedziałam", "siedziałam", "spałam", "łapałam", "zmokłam", "uciekłam", "zrobiłam"):
        assert gate._is_non_past_or_noun_lam(real_past_fem) is False, f"False neutral on real past fem: {real_past_fem}"
    assert gate._has_1p_gendered_verb("Zaraz zwołam radę i podziałam.") is False
    assert gate._has_1p_gendered_verb("Wczoraj widziałam burzę.") is True

    # 3. _DOUBLE_OR_BROKEN_TITLE_RE: allow valid Polish 'Pani Doktor/Profesor/Dyrektor/Prezydent/Minister/Mecenas'
    for valid_title in (
        "Dzień dobry, Pani Doktor!",
        "Pani Profesor ma wykład.",
        "Rozmawiałem z Pani Dyrektor.",
        "Pani Prezydent ogłosiła decyzję.",
        "Pani Minister przybyła na salę.",
        "Pani Mecenas zabierze głos.",
    ):
        assert gate._DOUBLE_OR_BROKEN_TITLE_RE.search(valid_title) is None, f"FP double title: {valid_title}"
    for broken_title in ("Pan Pan Kowalski", "Pani Pani Anna", "Panie Panie!", "Doktor Doktor", "Małżonka Małżonka", "pani Księżniczka"):
        assert gate._DOUBLE_OR_BROKEN_TITLE_RE.search(broken_title) is not None, f"Missed broken title: {broken_title}"

    # 4. _ORPHAN_BREAK_RE: allow uppercase grade/group letters ('drużynie A\\N', 'klasy A\\N', 'planu A\\N', 'oceną A\\N')
    for ok_grade in (
        r"Jestem w drużynie A\Nod zeszłego roku.",
        r"Zawodnicy drużyny A\Nwygrali mecz.",
        r"Uczniowie klasy A\Nidą pierwsi.",
        r"Członkowie grupy A\Nczekają na sygnał.",
        r"Trzymamy się planu A\Nbez zmian.",
        r"Zdała z oceną A\Ni wyróżnieniem.",
    ):
        assert gate._ORPHAN_BREAK_RE.search(ok_grade) is None, f"FP orphan break on grade/class A: {ok_grade}"
    for bad_orphan in (r"Poszedł w\Nlas.", r"Kot i\Npies.", r"Tak. A\Nty?", r"W\Ndomu cicho."):
        assert gate._ORPHAN_BREAK_RE.search(bad_orphan) is not None, f"Missed real orphan break: {bad_orphan}"

    # 5. _has_corrupted_double_backslash_n: allow Polish N-words ('Na','No','Nie','Nic','Nigdy','Nasz','Nikt','Nagle','Nawet','Nadal','Numer','Niszcz') & EN N-names
    for ok_n in (
        (r"Czekaj,\NNa pewno!", ""),
        (r"No cóż,\NNo dobrze.", ""),
        (r"Słuchaj,\NNie ruszaj się.", ""),
        (r"Spokojnie,\NNic się nie stało.", ""),
        (r"Pamiętaj,\NNigdy nie wracaj.", ""),
        (r"Gotowi,\NNasz czas nadszedł.", ""),
        (r"Cisza,\NNikt nie usłyszy.", ""),
        (r"Wtedy,\NNagle zgasło światło.", ""),
        (r"Wiem,\NNawet ty nie wierzysz.", ""),
        (r"Zostań,\NNadal tu jestem.", ""),
        (r"Sprawdź,\NNumer siedem.", ""),
        (r"Rozkaz,\NNiszcz wszystko!", ""),
        (r"Widziałem,\NNordena wczoraj.", "I saw Norden yesterday."),
        (r"Znam,\NNorbuka dobrze.", "I know Norbuk well."),
        (r"Zapytaj,\NNoralii o drogę.", "Ask Noralia for directions."),
    ):
        assert gate._has_corrupted_double_backslash_n(ok_n[0], en_ref=ok_n[1], le_entry=None) is False, f"FP \\NN: {ok_n}"
    assert gate._has_corrupted_double_backslash_n(r"Rwące wody\NNuniosły łódź.", le_entry=None) is True

    # 6. SIGN_OVER_TRUNCATION 1:N guard (len(pl_dialogues) != len(en_dialogues) with >= 2 overlapping PL signs)
    en_ass = tmp_path / "sign1n.en.ass"
    pl_ass = tmp_path / "sign1n.pl.ass"
    ev_jsonl = tmp_path / "sign1n.events.jsonl"
    ev_jsonl.write_text("", encoding="utf-8")

    en_s = pysubs2.SSAFile()
    en_s.events.append(pysubs2.SSAEvent(start=1000, end=5000, style="Sign", name="Sign", text="Very Long Official Notice Board Announcement Covering The Entire Town Square"))
    en_s.save(str(en_ass))

    pl_s = pysubs2.SSAFile()
    pl_s.events.append(pysubs2.SSAEvent(start=1000, end=5000, style="Sign", name="Sign", text="Ogłoszenie"))
    pl_s.events.append(pysubs2.SSAEvent(start=1000, end=5000, style="Sign", name="Sign", text="Rynku Głównego"))
    pl_s.save(str(pl_ass))

    res_1n = gate.evaluate_episode_e1(ev_jsonl, pl_ass, en_ass)
    assert not any(f["code"] == "SIGN_OVER_TRUNCATION" for f in res_1n["amber_flags"])


def test_z16_amendment_16_avt_linter_and_somatic_safety():
    """Z16-amendment #16: AVTLinter FIXED_REPLACEMENTS, ablative guard, Phase 7/sign idempotence, somatic & typo safety."""
    import re
    import pysubs2
    from avt_linter import AVTLinter, EpisodeQualityGate, strip_false_ablative_instrumental
    from series_memory import (
        sanitize_lexical_text,
        sanitize_pronominal_somatic_possession,
        sanitize_closed_idioms_and_prepositions,
    )
    from translator import sanitize_sub_text
    from tools.corpus_litmus_audit import SignPipelineProbe

    def _run_fixed_replacements(text: str) -> str:
        cur = text
        for item in AVTLinter.FIXED_REPLACEMENTS:
            if re.search(item[0], cur):
                cur = re.sub(item[0], item[1], cur)
        return cur

    # 1. Commit 1: FIXED_REPLACEMENTS safety, punctuation, casing, and 100% idempotence
    fr_cases = [
        ("Pan Nowak przyszedł na spotkanie.", "Pan Nowak przyszedł na spotkanie."),
        ("Pani Kowalska czeka na raport.", "Pani Kowalska czeka na raport."),
        ("Zapytał pana Zielińskiego o drogę.", "Zapytał pana Zielińskiego o drogę."),
        ('Powiedział "dziękuję" i wyszedł.', 'Powiedział "dziękuję" i wyszedł.'),
        ('Słowo "Pokój" oznacza ciszę.', 'Słowo "Pokój" oznacza ciszę.'),
        ("To nie wydaje się być prawdą.", "To nie wydaje się prawdą."),
        ("Wydaje się być bardzo zmęczony.", "Wydaje się bardzo zmęczony."),
        ("Nie ma wątpliwości, że wygramy.", "Bez wątpienia wygramy."),
        ("To nie ma wątpliwości, że zadziała.", "To bez wątpienia zadziała."),
        ("To boli! Boli!", "Ała! Boli!"),
        ("T-To boli!", "T-To boli!"),
        ("C-Co masz na myśli?", "C-Co masz na myśli?"),
        ("Co masz na myśli?", "O co ci chodzi?"),
        ("Powinna pani sama obejrzeć ten pokój.", "Powinna pani sama obejrzeć ten pokój."),
        ("Jest tu pani sama?", "Jest tu pani sama?"),
        ("Życzę wam dobrej nocy.", "Życzę wam dobrej nocy."),
        ("Życzę ci dobrej nocy.", "Życzę ci dobrej nocy."),
        ("Dobrej nocy.", "Dobranoc."),
        ("Oto jest Babilon.", "Oto jest Babilon."),
        ("Oto jest pytanie.", "Oto jest pytanie."),
        ("Oto jest.", "Proszę."),
        ("Dobre pytanie.", "Trudno powiedzieć."),
        ("Dobre pytanie...", "Trudno powiedzieć..."),
        ("C-C-Czekaj!", "Czekaj!"),
        ("Co?????", "Co?"),
        (r"{\fnArial???}Co???", r"{\fnArial???}Co?"),
        ("Alfa Alfa", "Alfa Alfa"),
        ("w prowincji prowincji Alfa", "w prowincji Alfa"),
        ("zamek zamek zamek Alfa", "zamek Alfa"),
        ("Witaj z powrotem!", "Witaj z powrotem!"),
        ("Nie ma mowy, żebyś poszedł.", "Nie ma mowy, żebyś poszedł."),
        ("Mówię poważnie.", "Mówię poważnie."),
        ("Stul pysk!", "Stul pysk!"),
        ("Zrobiłem to dla zabicia czasu.", "Zrobiłem to dla zabicia czasu."),
        ("Bez jaj!", "Bez jaj!"),
        ("Czyż nie?", "Czyż nie?"),
        ("Oj tam, nic się nie stało.", "Oj tam, nic się nie stało."),
    ]
    for raw, exp in fr_cases:
        out1 = _run_fixed_replacements(raw)
        out2 = _run_fixed_replacements(out1)
        assert out1 == exp, f"FIXED_REPLACEMENTS mismatch: {raw!r} -> {out1!r} != {exp!r}"
        assert out2 == out1, f"FIXED_REPLACEMENTS non-idempotent: {raw!r} -> {out1!r} -> {out2!r}"

    # 2. Commit 1: strip_false_ablative_instrumental case-sensitive proper-noun guard
    for neg in (
        "Uciekła z chłopakiem.",
        "Wrócił z powrotem.",
        "Chcieli uciec ze złotem.",
        "Wrócić z księciem na dwór.",
        "Przybył z wojskiem o świcie.",
    ):
        res_neg, _ = strip_false_ablative_instrumental(neg)
        assert res_neg == neg, f"Ablative mutated common noun: {neg!r} -> {res_neg!r}"
    res_pos, _ = strip_false_ablative_instrumental("Pochodzi z Belgradem.")
    assert res_pos == "Pochodzi z Belgrad."

    # 3. Commit 2: Phase 7 hygiene idempotence, \N<vowel> guard, empty source_en guard, and sign chain idempotence
    assert sanitize_sub_text(r"{\i1}Tekst{\i0}\Nale potem", is_ass=True) == r"{\i1}Tekst{\i0}\Nale potem"
    assert sanitize_sub_text(r"{\i1}\Nie mam pojęcia.{\i0}", is_ass=True) == r"{\i1}Nie mam pojęcia.{\i0}"
    assert sanitize_sub_text(r"{\an8}{\i1}\Nikt nie wie.", is_ass=True, preserve_ass_tags=True) == r"{\an8}{\i1}Nikt nie wie."

    hygiene_samples = [
        r"To jest trudne \N ale wykonalne.",
        r"{\i1}Tekst{\i0}\Nale potem wrócimy.",
        r"od\Ndomu naszego",
        r"ruch reformacyjny pomoże nam\Nją rozpowszechnić.",
        r"{\an8}{\i1}Wiele szkół zaczyna dziś wakacje.{\i0}",
        r"{\c&Hffffff&}{\i1}- Pierwsza linia.{\i0}\N{\c&Hffffff&}- Druga linia.",
        "Dobrze?",
    ]
    for sample in hygiene_samples:
        e1 = pysubs2.SSAEvent(start=1000, end=4000, text=sample, style="Default")
        EpisodeQualityGate._run_phase_7_hygiene(e1, 0, [], False, False, False, e1.text, strict_positive_domain=True)
        e2 = pysubs2.SSAEvent(start=1000, end=4000, text=e1.text, style="Default")
        EpisodeQualityGate._run_phase_7_hygiene(e2, 0, [], False, False, False, e2.text, strict_positive_domain=True)
        assert e1.text == e2.text, f"Phase 7 hygiene non-idempotent: {sample!r} -> {e1.text!r} -> {e2.text!r}"
        assert not re.search(r"(?<!\\)N(?:ale|od)\b", e1.text)

    # Empty source_en must NEVER strip '?' from 'Dobrze?'
    ev_q = pysubs2.SSAEvent(start=1000, end=3000, text="Dobrze?", style="Default")
    EpisodeQualityGate._run_phase_7_hygiene(ev_q, 0, [], False, False, False, ev_q.text, strict_positive_domain=True)
    assert ev_q.text == "Dobrze?"

    # Sign pipeline idempotence on per-char gradients and duplicate leading color blocks
    gradient_sign = (
        r"{\blur3\fnArial\c&H000000&\1a&HB4&\move(855,148,855,239)}"
        r"Bo{\1a&HB2&}ga{\1a&HB0&}t{\1a&HAE&}e{\1a&HAC&} "
        r"d{\1a&HAB&}o{\1a&HA9&}ś{\1a&HA7&}w{\1a&HA5&}i{\1a&HA2&}a{\1a&HA0&}d{\1a&H9E&}c{\1a&H9C&}z{\1a&H9A&}e{\1a&H98&}n{\1a&H96&}i{\1a&H94&}e{\1a&H92&} "
        r"a{\1a&H90&}k{\1a&H8E&}a{\1a&H8C&}d{\1a&H8A&}e{\1a&H88&}m{\1a&H86&}i{\1a&H84&}c{\1a&H82&}k{\1a&H80&}i{\1a&H7E&}e!"
    )
    for sign_in in (
        gradient_sign,
        r"{\c&HFFFFFF&}{\c&H000000&}Napis ekranowy",
        r"{\c&HFFFFFF&}{\1c&H000000&}Napis ekranowy",
        r"{\c&H000000&}{\c&HFFFFFF&}Napis ekranowy",
    ):
        sp1 = SignPipelineProbe.run_production_sign_chain(sign_in, None, EpisodeQualityGate)
        sp2 = SignPipelineProbe.run_production_sign_chain(sp1, None, EpisodeQualityGate)
        assert sp1 == sp2, f"Sign chain non-idempotent: {sign_in!r}\n  P1={sp1!r}\n  P2={sp2!r}"
        assert "Nakademickie" not in sp1

    # 4. Commit 3: series_memory somatic, relational, slang, 'życzyć dobrej nocy', and 'z żelaza' safety
    for keep_somatic in (
        "Rozwodzę się z twoim ojcem.",
        "W jego oczach kryje się obsesja.",
        "W jej sercu była rana.",
        "Rozmawiałem z moją matką.",
    ):
        assert sanitize_pronominal_somatic_possession(keep_somatic) == keep_somatic

    assert sanitize_pronominal_somatic_possession("Zamknij twoje oczy!") == "Zamknij oczy!"
    assert sanitize_pronominal_somatic_possession("Podnieś twoje ręce!") == "Podnieś ręce!"
    assert sanitize_pronominal_somatic_possession("Zdejmij twoje buty.") == "Zdejmij buty."
    assert sanitize_pronominal_somatic_possession("Uratowałeś moje życie!") == "Uratowałeś mi życie!"
    assert sanitize_pronominal_somatic_possession("Ocaliła twoje życie.") == "Ocaliła ci życie."
    assert sanitize_pronominal_somatic_possession("To wszystko z mojego powodu.") == "To wszystko przeze mnie."
    assert sanitize_pronominal_somatic_possession("To z twojego powodu.") == "To przez ciebie."

    assert sanitize_lexical_text("Życzę wam dobrej nocy.") == "Życzę wam dobrej nocy."
    assert sanitize_lexical_text("Dobrej nocy.") == "Dobranoc."
    assert sanitize_closed_idioms_and_prepositions("Miecz z żelaza i z stali.") == "Miecz z żelaza i ze stali."
    for keep_reg in (
        "Witaj z powrotem!",
        "Nie ma mowy, żebyśmy przegrali.",
        "Stul pysk!",
        "Zrobiłem to dla zabicia czasu.",
        "Bez jaj!",
    ):
        assert sanitize_lexical_text(keep_reg) == keep_reg
        assert sanitize_closed_idioms_and_prepositions(keep_reg) == keep_reg


def test_14x0m_f1_parenthetical_keys_and_hrabia_titles_declension():
    """14.x-0m F1: 100%-domain declension of parenthetical '(...)' keys and -hrabia/-grabia masculine titles."""
    import re
    from series_memory import generate_polish_name_declension

    paren_suffix_bad_re = re.compile(r"\)[a-ząćęłńóśźż]+")

    # 1. Trailing balanced parenthetical alias — decline head only, never glue suffix after ')'
    for g in ("FEMALE", "UNKNOWN"):
        d_f = generate_polish_name_declension("Bohaterka A (Imię B)", gender=g)
        assert d_f["M"] == "Bohaterka A (Imię B)"
        assert d_f["D"] == "Bohaterki A (Imię B)"
        assert d_f["C"] == "Bohaterce A (Imię B)"
        assert d_f["B"] == "Bohaterkę A (Imię B)"
        assert d_f["N"] == "Bohaterką A (Imię B)"
        assert d_f["Ms"] == "Bohaterce A (Imię B)"
        assert d_f["W"] == "Bohaterko A (Imię B)"
        assert all(not paren_suffix_bad_re.search(v) for v in d_f.values())

    d_m = generate_polish_name_declension("Mistrz X (Alias Y)", gender="MALE")
    assert d_m["M"] == "Mistrz X (Alias Y)"
    assert d_m["D"] == "Mistrza X (Alias Y)"
    assert d_m["C"] == "Mistrzowi X (Alias Y)"
    assert d_m["N"] == "Mistrzem X (Alias Y)"
    assert d_m["Ms"] == "Mistrzu X (Alias Y)"
    assert all(not paren_suffix_bad_re.search(v) for v in d_m.values())

    # Leading/middle parenthesis never takes case suffix on ')'
    d_lead = generate_polish_name_declension("(Alias) Mistrz", gender="MALE")
    assert all(not paren_suffix_bad_re.search(v) for v in d_lead.values())

    # 2. All prefixed masculine noble titles ending in -hrabia / -grabia (NEVER *hrabii)
    for g in ("MALE", "UNKNOWN"):
        d_w = generate_polish_name_declension("Wicehrabia Północy", gender=g)
        assert d_w["M"] == "Wicehrabia Północy"
        assert d_w["D"] == "Wicehrabiego Północy"
        assert d_w["C"] == "Wicehrabiemu Północy"
        assert d_w["B"] == "Wicehrabiego Północy"
        assert d_w["N"] == "Wicehrabią Północy"
        assert d_w["Ms"] == "Wicehrabim Północy"
        assert d_w["W"] == "Wicehrabio Północy"

        d_b = generate_polish_name_declension("Burgrabia Zamek", gender=g)
        assert d_b["M"] == "Burgrabia Zamek"
        assert d_b["D"] == "Burgrabiego Zamek"
        assert d_b["C"] == "Burgrabiemu Zamek"
        assert d_b["B"] == "Burgrabiego Zamek"
        assert d_b["N"] == "Burgrabią Zamek"
        assert d_b["Ms"] == "Burgrabim Zamek"
        assert d_b["W"] == "Burgrabio Zamek"

    d_land = generate_polish_name_declension("Landgrabia", gender="MALE")
    assert d_land["D"] == "Landgrabiego" and d_land["C"] == "Landgrabiemu" and d_land["Ms"] == "Landgrabim"
    d_pal = generate_polish_name_declension("Palatyn-hrabia", gender="MALE")
    assert d_pal["D"] == "Palatyn-hrabiego" and d_pal["W"] == "Palatyn-hrabio"


def test_14x0m_f2_f3_corrupt_declensions_and_relation_ram_auto_heal(tmp_path):
    """14.x-0m F2+F3: Full-domain corrupt declension detection and RAM-only auto-healing on SeriesBible.load()."""
    import json
    from series_memory import SeriesBible

    bible_payload = {
        "anime_title": "TestSeriesF2F3",
        "characters": {
            "Jan White": {
                "gender": "MALE",
                "grammatical_gender": "MASCULINE",
                "has_verified_gender": True,
                "confidence": 0.99,
                "priority": "P0",
                "description": "Główny bohater",
                "aliases": ["Jan White"],
            },
            "Alder (Cień)": {
                "gender": "MALE",
                "grammatical_gender": "MASCULINE",
                "has_verified_gender": True,
                "confidence": 0.99,
                "priority": "P0",
                "description": "Ukryta tożsamość",
                "aliases": ["Alder (Cień)"],
            },
            "Wicehrabia X": {
                "gender": "MALE",
                "grammatical_gender": "MASCULINE",
                "has_verified_gender": True,
                "confidence": 0.99,
                "priority": "P0",
                "description": "Arystokrata",
                "aliases": ["Wicehrabia X"],
            },
            "Nori": {
                "gender": "FEMALE",
                "grammatical_gender": "FEMININE",
                "has_verified_gender": True,
                "confidence": 0.99,
                "priority": "P0",
                "description": "Młoda uczennica",
                "aliases": ["Nori"],
            },
            "DamaAlfa": {
                "gender": "MALE",
                "grammatical_gender": "MASCULINE",
                "has_verified_gender": False,
                "confidence": 0.55,
                "priority": "P2",
                "description": "Postać (wyodrębniono z relacji serii)",
                "aliases": ["DamaAlfa"],
            },
        },
        "relations": {
            "Sługa -> DamaAlfa": (
                "Zwrot: 'Moja Pani' (sługa -> szlachcianka) "
                "[MĘŻCZYZNA (Adresat) - W 2. os. lp. 'ty' wymóg form męskich: byłeś / zrobiłeś / jesteś pewien]"
            ),
        },
        "declensions": {
            "Jan White": {
                "M": "Jan White",
                "D": "Jana White'a",
                "C": "Janowi White'owi",
                "B": "Jana White'a",
                "N": "Janem White'em",
                "Ms": "Jan White'cie",
                "W": "Jan White",
                "gender": "MALE",
            },
            "Alder (Cień)": {
                "M": "Alder (Cień)",
                "D": "Aldera (Cień)a",
                "C": "Alderowi (Cień)owi",
                "B": "Aldera (Cień)a",
                "N": "Alderem (Cień)em",
                "Ms": "Alderze (Cień)ie",
                "W": "Alderze (Cień)ie",
                "gender": "MALE",
            },
            "Mira (Alias)": {
                "M": "Mira (Alias)",
                "D": "Mira (Alias)a",
                "C": "Mira (Alias)owi",
                "B": "Mira (Alias)a",
                "N": "Mira (Alias)em",
                "Ms": "Mira (Alias)ie",
                "W": "Mira (Alias)",
                "gender": "FEMALE",
            },
            "Wicehrabia X": {
                "M": "Wicehrabia X",
                "D": "Wicehrabii X",
                "C": "Wicehrabii X",
                "B": "Wicehrabię X",
                "N": "Wicehrabią X",
                "Ms": "Wicehrabii X",
                "W": "Wicehrabio X",
                "gender": "MALE",
            },
            "Nori": {
                "M": "Nori",
                "D": "Norię",
                "C": "Nori",
                "B": "Norię",
                "N": "Norią",
                "Ms": "Nori",
                "W": "Nori",
                "gender": "FEMALE",
            },
        },
    }

    bible_file = tmp_path / "TestSeriesF2F3_bible.json"
    bible_file.write_text(json.dumps(bible_payload, ensure_ascii=False, indent=2), encoding="utf-8")
    raw_before = bible_file.read_bytes()

    bible = SeriesBible("TestSeriesF2F3", storage_dir=tmp_path)
    decls = bible.data["declensions"]

    # All 4 corrupt declensions auto-healed in RAM with gender preserved
    assert "Whicie" in decls["Jan White"]["Ms"] and "'cie" not in decls["Jan White"]["Ms"]
    assert decls["Jan White"].get("gender") == "MALE"

    # Both parenthetical keys healed without any ')a'/')owi'/')em' suffix remaining in RAM
    assert "Mira" in decls
    assert all(")" not in str(v) for k_c, v in decls["Mira"].items() if k_c != "gender")
    assert decls["Mira"]["D"] == "Miry"
    assert decls["Mira"].get("gender") == "FEMALE"

    assert "Alder" in decls
    assert all(")" not in str(v) for k_c, v in decls["Alder"].items() if k_c != "gender")
    assert decls["Alder"]["D"] == "Aldera"
    assert decls["Alder"].get("gender") == "MALE"

    assert decls["Wicehrabia X"]["D"] == "Wicehrabiego X"
    assert "Wicehrabii" not in decls["Wicehrabia X"]["D"]
    assert decls["Wicehrabia X"].get("gender") == "MALE"

    assert decls["Nori"]["D"] == "Nori"
    assert decls["Nori"].get("gender") == "FEMALE"

    # Relation contradiction healed in RAM
    rel_healed = bible.data["relations"]["Sługa -> DamaAlfa"]
    assert "[KOBIETA (Adresat)" in rel_healed
    assert "[MĘŻCZYZNA (Adresat)" not in rel_healed
    assert bible.data["characters"]["DamaAlfa"]["gender"] == "FEMALE"

    # Strict Zero-Cosmetic invariant: 0 bytes modified on disk
    assert bible_file.read_bytes() == raw_before


def test_14x0n_rc1_locked_glossary_preserves_inflected_3word_numeral_phrases():
    """14.x-0n (RC-1): Full Polish numeral stem equivalence & preservation of inflected 2/3-word glossary terms."""
    from translator import _polish_glossary_stem, enforce_locked_glossary_terms

    # 1. Canonical cardinal numeral stem equivalence across cases (M, D, C, N, Ms)
    numeral_groups = [
        ("siedmioma", "siedmiu", "siedem"),
        ("pięcioma", "pięciu", "pięć"),
        ("sześcioma", "sześciu", "sześć"),
        ("ośmioma", "ośmiu", "osiem"),
        ("dziewięcioma", "dziewięciu", "dziewięć"),
        ("dziesięcioma", "dziesięciu", "dziesięć"),
        ("czterema", "czterech", "cztery"),
        ("trzema", "trzech", "trzy"),
        ("dwoma", "dwóch", "dwiema", "dwa", "dwu"),
        ("dwunastoma", "dwunastu", "dwanaście"),
        ("dwudziestoma", "dwudziestu", "dwadzieścia"),
    ]
    for grp in numeral_groups:
        stems = {_polish_glossary_stem(tok) for tok in grp}
        assert len(stems) == 1, f"Numeral stems diverged for {grp}: {stems}"

    # 2. 3-word canonical numeral phrases stay intact across instrumental, dative, locative (no case regression)
    glossary_3w = [
        {"term_en": "Seven Great Mages", "translation_pl": "Siedmiu Wielkich Magów"},
        {"term_en": "Four Great Kings", "translation_pl": "Czterech Wielkich Królów"},
        {"term_en": "Three Great Masters", "translation_pl": "Trzech Wielkich Mistrzów"},
        {"term_en": "Five Ancient Guardians", "translation_pl": "Pięciu Dawnych Strażników"},
        {"term_en": "Two Sacred Knights", "translation_pl": "Dwóch Świętych Rycerzy"},
    ]
    inflected_3w_cases = [
        ("He spoke with the Seven Great Mages.", "Rozmawiał z Siedmioma Wielkimi Magami.", "Rozmawiał z Siedmiu Wielkich Magów."),
        ("We owe respect to the Seven Great Mages.", "Siedmiu Wielkim Magom należy się szacunek.", "Siedmiu Wielkich Magów należy się szacunek."),
        ("Legends tell about the Seven Great Mages.", "Legendy mówią o Siedmiu Wielkich Magach.", None),
        ("She stood with the Four Great Kings.", "Stanęła razem z Czterema Wielkimi Królami.", "Stanęła z Czterech Wielkich Królów."),
        ("They bowed before the Three Great Masters.", "Pokłonili się przed Trzema Wielkimi Mistrzami.", "Pokłonili się przed Trzech Wielkich Mistrzów."),
        ("We prayed to the Five Ancient Guardians.", "Modliliśmy się do Pięciu Dawnych Strażników, z Pięcioma Dawnymi Strażnikami u boku.", None),
        ("He rode with the Two Sacred Knights.", "Jechał z Dwoma Świętymi Rycerzami.", None),
    ]
    for en_s, cand_pl, p1_pl in inflected_3w_cases:
        out = enforce_locked_glossary_terms(en_s, cand_pl, glossary_3w, phase1_pl=p1_pl)
        assert out == cand_pl, f"Corrupted inflected 3-word canonical term: {cand_pl!r} -> {out!r}"

    # 3. 2-word inflected canonical phrases stay intact across cases
    glossary_2w = [
        {"term_en": "Seven Mages", "translation_pl": "Siedmiu Magów"},
        {"term_en": "Grand Master", "translation_pl": "Wielki Mistrz"},
        {"term_en": "Blade of Fire", "translation_pl": "Miecz Ognia"},
    ]
    for en_s, cand_pl in [
        ("He met the Seven Mages.", "Spotkał się z Siedmioma Magami."),
        ("They spoke to the Seven Mages.", "Przemówili do Siedmiu Magom i o Siedmiu Magach."),
        ("She trained under the Grand Master.", "Trenowała pod okiem Wielkiego Mistrza oraz z Wielkim Mistrzem."),
        ("He fought with the Blade of Fire.", "Walczył Mieczem Ognia."),
    ]:
        out = enforce_locked_glossary_terms(en_s, cand_pl, glossary_2w)
        assert out == cand_pl, f"Corrupted inflected 2-word canonical term: {cand_pl!r} -> {out!r}"

    # 4. Wrong synonyms MUST still be corrected to canonical glossary terms
    wrong_3w = enforce_locked_glossary_terms(
        "The Seven Great Mages arrived.",
        "Siedmiu Potężnych Czarodziejów przybyło.",
        glossary_3w,
    )
    assert wrong_3w == "Siedmiu Wielkich Magów przybyło."

    wrong_2w = enforce_locked_glossary_terms(
        "He drew the Blade of Fire.",
        "Dobył Ognisty Miecz.",
        glossary_2w,
    )
    assert wrong_2w == "Dobył Miecz Ognia."


def test_14x0n_rc2_f2_escalates_verified_1p_and_2p_gender_mismatch_past_cap():
    """14.x-0n (RC-2): Verified 1P/2P gender contradictions score +250, bypass batch_cap/hard_half_cap, and emit 0 FP."""
    from translator import MultimodalTranslator

    score_fn = MultimodalTranslator._score_phase2_editorial_risk_detailed

    # 1. All 4 contradiction directions trigger +250, critical_cot=True, and append corrective F2 note
    positive_cases = [
        # (item, expected_reason_prefix)
        (
            {
                "id": 1, "en": "We got it right!", "pl": "Dostałyśmy właściwą odpowiedź!",
                "speaker_name": "HeroAlpha", "speaker_gender": "MALE", "speaker_confidence": 0.98,
                "plural_group_gender": "VIRILE", "notes": "",
            },
            "verified_1p_gender_mismatch:+250",
        ),
        (
            {
                "id": 2, "en": "I saw it yesterday.", "pl": "Widziałam to wczoraj.",
                "speaker_name": "HeroAlpha", "speaker_gender_gram": "MASCULINE", "notes": "",
            },
            "verified_1p_gender_mismatch:+250",
        ),
        (
            {
                "id": 3, "en": "I should leave.", "pl": "Powinnam już iść.",
                "telemetry_tag": "[Mówca: HeroAlpha (MASCULINE)]", "notes": "",
            },
            "verified_1p_gender_mismatch:+250",
        ),
        (
            {
                "id": 4, "en": "I did my best.", "pl": "Zrobiłem wszystko, co mogłem.",
                "speaker_name": "HeroineBeta", "speaker_gender": "FEMALE", "speaker_confidence": 0.97, "notes": "",
            },
            "verified_1p_gender_mismatch:+250",
        ),
        (
            {
                "id": 5, "en": "I would go there.", "pl": "Poszedłbym tam od razu.",
                "telemetry_tag": "[Mówca: HeroineBeta (FEMININE)]", "notes": "",
            },
            "verified_1p_gender_mismatch:+250",
        ),
        (
            {
                "id": 6, "en": "Did you forget?", "pl": "Zapomniałeś o naszym planie?",
                "target_gender": "FEMALE", "target_confidence": 0.95, "notes": "",
            },
            "verified_2p_gender_mismatch:+250",
        ),
        (
            {
                "id": 7, "en": "You should rest.", "pl": "Powinieneś teraz odpocząć.",
                "addressee_gender": "FEMININE", "target_confidence": 0.92, "notes": "",
            },
            "verified_2p_gender_mismatch:+250",
        ),
        (
            {
                "id": 8, "en": "Are you sure?", "pl": "Jesteś pewien, że dasz radę?",
                "telemetry_tag": "[Mówca: HeroAlpha (MASCULINE) | Adresat: HeroineBeta (FEMININE)]", "notes": "",
            },
            "verified_2p_gender_mismatch:+250",
        ),
        (
            {
                "id": 9, "en": "Could you help me?", "pl": "Mógłbyś mi w tym pomóc?",
                "target_gender": "FEMALE", "target_confidence": 0.90, "notes": "",
            },
            "verified_2p_gender_mismatch:+250",
        ),
        (
            {
                "id": 10, "en": "Did you see him?", "pl": "Widziałaś go przed chwilą?",
                "target_gender": "MALE", "target_confidence": 0.96, "notes": "",
            },
            "verified_2p_gender_mismatch:+250",
        ),
        (
            {
                "id": 11, "en": "You should listen.", "pl": "Powinnaś posłuchać uważnie.",
                "telemetry_tag": "[Mówca: HeroineBeta (FEMININE) | Adresat: HeroAlpha (MASCULINE)]", "notes": "",
            },
            "verified_2p_gender_mismatch:+250",
        ),
        (
            {
                "id": 12, "en": "Are you ready?", "pl": "Jesteś gotowa na start?",
                "target_gender": "MASCULINE", "target_confidence": 0.88, "notes": "",
            },
            "verified_2p_gender_mismatch:+250",
        ),
    ]
    for it, expected_reason in positive_cases:
        sc, crit, reasons = score_fn(it)
        assert expected_reason in reasons, f"Missing {expected_reason} for {it['pl']!r}: {reasons}"
        assert sc >= 250 and crit is True
        assert "[Korekta płci" in it["notes"]

    # 2. Zero false positives on present/imperative/noun -łam, instrumental -łem, quotes, collectives, low-conf, plural
    negative_cases = [
        {"en": "I am calling you!", "pl": "Wołam cię od rana!", "speaker_gender": "MALE"},
        {"en": "I act calmly.", "pl": "Działam spokojnie i zdołam to skończyć.", "speaker_gender": "MALE"},
        {"en": "What trash!", "pl": "Co za chłam, nie kłam i nie złam umowy!", "speaker_gender": "MALE"},
        {"en": "She said it.", "pl": 'Powiedziała: „Zrobiłam to wczoraj”.', "speaker_gender": "MALE"},
        {"en": "My whole body hurts.", "pl": "Drżę całym ciałem przy tym stole.", "speaker_gender": "FEMALE"},
        {"en": "Under the table.", "pl": "Klucz leży pod stołem, walczymy ze złem.", "speaker_gender": "FEMALE"},
        {"en": "In this test.", "pl": "W tym teście nie było żadnych pułapek.", "speaker_gender": "FEMALE"},
        {"en": "He said it.", "pl": 'Powiedział: „Zrobiłem wszystko”.', "speaker_gender": "FEMALE"},
        {"en": "Collective line.", "pl": "Zrobiłyśmy to razem!", "speaker_gender": "MALE", "is_collective": True},
        {"en": "Multi-speaker.", "pl": "Zrobiłyśmy to razem!", "speaker_name": "HeroAlpha/HeroineBeta", "speaker_gender": "MALE"},
        {"en": "Low conf speaker.", "pl": "Zrobiłam to.", "speaker_gender": "MALE", "speaker_confidence": 0.60},
        {"en": "Plural addressee.", "pl": "Zrobiłeś to dobrze.", "target_gender": "FEMALE", "is_plural_addressee": True},
        {"en": "Uncertain 2P.", "pl": "Zrobiłeś to dobrze.", "target_gender": "FEMALE", "is_uncertain_2p_gender": True},
        {"en": "Low conf target.", "pl": "Zrobiłeś to dobrze.", "target_gender": "FEMALE", "target_confidence": 0.70},
        {"en": "Monologue.", "pl": "Zrobiłeś to dobrze.", "target_gender": "FEMALE", "is_internal_monologue": True},
    ]
    for it in negative_cases:
        _, _, reasons = score_fn(it)
        assert not any(r.startswith(("verified_1p_gender_mismatch:", "verified_2p_gender_mismatch:")) for r in reasons), (
            f"False positive gender mismatch for {it['pl']!r}: {reasons}"
        )

    # 3. Hard bypass past batch_cap / hard_half_cap / obs40_max_cap even with episode_line_cap=1 and high p90
    tr = MultimodalTranslator.__new__(MultimodalTranslator)
    high_risk_fillers = [
        {
            "id": i,
            "en": f"High risk missing and singing filler sentence number {i} with many words here.",
            "pl": f"Wypełniacz wysokiego ryzyka numer {i} z wieloma słowami.",
            "is_missing_translation": True,
            "is_song": True,
            "calque_score": 0.9,
            "cps": 32.0,
            "audio_alert": "alert",
            "ambiguity_note": "note",
            "canonical_glossary_term": "term",
            "notes": "pułapka_profilera zmiana trybu przełom relacji",
            "speaker_name": "NeutralSpeaker",
            "start_ms": i * 2000,
            "end_ms": i * 2000 + 1500,
        }
        for i in range(1, 17)
    ]
    mismatch_targets = [
        {
            "id": 101, "en": "We ran away!", "pl": "Uciekłyśmy!",
            "speaker_name": "HeroAlpha", "speaker_gender": "MALE", "speaker_confidence": 0.99,
            "start_ms": 40000, "end_ms": 41500, "notes": "",
        },
        {
            "id": 102, "en": "I won.", "pl": "Wygrałem.",
            "speaker_name": "HeroineBeta", "speaker_gender": "FEMALE", "speaker_confidence": 0.99,
            "start_ms": 42000, "end_ms": 43500, "notes": "",
        },
        {
            "id": 103, "en": "You knew it!", "pl": "Wiedziałeś o tym!",
            "speaker_name": "HeroAlpha", "target_gender": "FEMALE", "target_confidence": 0.95,
            "start_ms": 44000, "end_ms": 45500, "notes": "",
        },
        {
            "id": 104, "en": "You shouldn't go.", "pl": "Nie powinnaś tam iść.",
            "speaker_name": "HeroineBeta", "target_gender": "MALE", "target_confidence": 0.95,
            "start_ms": 46000, "end_ms": 47500, "notes": "",
        },
    ]
    batch_items = high_risk_fillers + mismatch_targets
    selected = tr._select_hydrogen_phase2_candidates(
        batch_items,
        total_batches=20,
        episode_line_cap=1,
    )
    selected_ids = {it["id"] for it in selected}
    for target_id in (101, 102, 103, 104):
        assert target_id in selected_ids, f"Gender mismatch line #{target_id} failed to bypass batch_cap: {selected_ids}"
    for m_it in mismatch_targets:
        assert m_it["f2_selected"] is True


def test_14x0n_rc4_lowercase_capitalization_after_ellipsis_and_long_pause():
    """14.x-0n (RC-4): Same-speaker capitalization on >=3500 ms pause and 0 ms post-ellipsis uppercase EN start."""
    from translator import MultimodalTranslator, _should_capitalize_after_sentence_end

    # 1. _is_speaker_change_lowercase (Bug A)
    # 5000 ms pause & exact 3500 ms pause for SAME known speaker -> True
    prev_spk = {"style": "Default", "speaker_name": "HeroAlpha", "start_ms": 1000, "end_ms": 2500, "pl": "Dobrze,", "is_internal_monologue": False}
    assert MultimodalTranslator._is_speaker_change_lowercase(
        prev_spk,
        {"style": "Default", "speaker_name": "HeroAlpha", "start_ms": 7500, "end_ms": 9000, "en": "We should leave now.", "pl": "powinniśmy już iść.", "is_internal_monologue": False},
    ) is True
    assert MultimodalTranslator._is_speaker_change_lowercase(
        prev_spk,
        {"style": "Default", "speaker_name": "HeroAlpha", "start_ms": 6000, "end_ms": 7500, "en": "We should leave now.", "pl": "powinniśmy już iść.", "is_internal_monologue": False},
    ) is True

    # 0 ms gap after '...' with uppercase EN discourse/exclamation start ("Oh yes...", "Let's go...", "Coming!") -> True
    prev_ell = {"style": "Default", "speaker_name": "HeroAlpha", "start_ms": 1000, "end_ms": 2500, "pl": "Czekaj...", "is_internal_monologue": False}
    for en_fresh, pl_low in [
        ("Oh yes, I remember...", "och tak, pamiętam..."),
        ("Let's go right now...", "chodźmy od razu..."),
        ("Coming!", "już idę!"),
    ]:
        assert MultimodalTranslator._is_speaker_change_lowercase(
            prev_ell,
            {"style": "Default", "speaker_name": "HeroAlpha", "start_ms": 2500, "end_ms": 4000, "en": en_fresh, "pl": pl_low, "is_internal_monologue": False},
        ) is True, f"Failed to detect post-ellipsis fresh start for EN={en_fresh!r}"

    # Continuation in EN lowercase after '...' with 200 ms pause -> False
    assert MultimodalTranslator._is_speaker_change_lowercase(
        prev_ell,
        {"style": "Default", "speaker_name": "HeroAlpha", "start_ms": 2700, "end_ms": 4000, "en": "and then we stepped outside.", "pl": "a potem wyszliśmy na zewnątrz.", "is_internal_monologue": False},
    ) is False

    # 2. _should_capitalize_after_sentence_end (Bug B — deterministic even when skipped by F2)
    # 5000 ms pause and 3500 ms pause without ellipsis -> True
    for gap_ms in (5000, 3500):
        assert _should_capitalize_after_sentence_end(
            curr_text="ruszajmy natychmiast.",
            curr_speaker="HeroAlpha",
            curr_track="bottom",
            last_ended_by_track={"bottom": False},
            last_ended_by_speaker={"heroalpha": False},
            curr_start_ms=2500 + gap_ms,
            last_end_ms_by_speaker={"heroalpha": 2500},
            last_ended_ellipsis_by_speaker={"heroalpha": False},
            orig_en="Move out right now.",
        ) is True

    # 0 ms post-ellipsis pause with uppercase EN start -> True
    for en_fresh, pl_low in [
        ("Oh yes...", "och tak..."),
        ("Let's go...", "chodźmy..."),
        ("Coming!", "już idę!"),
    ]:
        assert _should_capitalize_after_sentence_end(
            curr_text=pl_low,
            curr_speaker="HeroAlpha",
            curr_track="bottom",
            last_ended_by_track={"bottom": False},
            last_ended_by_speaker={"heroalpha": False},
            curr_start_ms=2500,
            last_end_ms_by_speaker={"heroalpha": 2500},
            last_ended_ellipsis_by_speaker={"heroalpha": True},
            orig_en=en_fresh,
        ) is True, f"Deterministic capitalization failed for EN={en_fresh!r}"

    # Lowercase EN continuation after '...' at 200 ms pause -> False
    assert _should_capitalize_after_sentence_end(
        curr_text="i tak już zostało.",
        curr_speaker="HeroAlpha",
        curr_track="bottom",
        last_ended_by_track={"bottom": False},
        last_ended_by_speaker={"heroalpha": False},
        curr_start_ms=2700,
        last_end_ms_by_speaker={"heroalpha": 2500},
        last_ended_ellipsis_by_speaker={"heroalpha": True},
        orig_en="and that is how it stayed.",
    ) is False


def test_14x0n_rc3_style_matrix_protects_spoken_main_allcaps_and_episode_sentence():
    """14.x-0n (RC-3): Pure dialogue style + spoken character actor avoids false SIGN_OVERLAY on shouts & Episode sentences."""
    from style_matrix import EventRole, StyleMatrixReport

    subs = pysubs2.SSAFile()
    subs.styles["Main"] = pysubs2.SSAStyle(alignment=2)
    subs.styles["Default"] = pysubs2.SSAStyle(alignment=2)
    subs.styles["ep title"] = pysubs2.SSAStyle(alignment=8)

    spoken_dialogue_events = [
        pysubs2.SSAEvent(start=1000, end=2000, style="Main", name="HeroAlpha", text="AKA!"),
        pysubs2.SSAEvent(start=2100, end=3000, style="Main", name="HeroAlpha", text="OK!"),
        pysubs2.SSAEvent(start=3100, end=4000, style="Main", name="HeroAlpha", text="NO!"),
        pysubs2.SSAEvent(start=4100, end=5000, style="Main", name="HeroineBeta", text="WTF?!"),
        pysubs2.SSAEvent(start=5100, end=6000, style="Default", name="Edward", text="HEY!"),
        pysubs2.SSAEvent(start=6100, end=9000, style="Main", name="HeroAlpha", text="Episode 12 will seize the crown of dawn."),
        pysubs2.SSAEvent(start=9100, end=12000, style="Main", name="HeroineBeta", text="Chapter 3 begins now!"),
        pysubs2.SSAEvent(start=12100, end=14000, style="Main", name="HeroAlpha", text="Part 2 continues right after lunch."),
    ]
    genuine_sign_events = [
        pysubs2.SSAEvent(start=15000, end=18000, style="ep title", name="HeroAlpha", text=r"Episode 12\NThe Final Bell"),
        pysubs2.SSAEvent(start=18100, end=21000, style="Main", name="Title", text="Episode 12 will seize the crown."),
        pysubs2.SSAEvent(start=21100, end=24000, style="Main", name="", text=r"Episode 12\NTytuł Odcinka"),
        pysubs2.SSAEvent(start=24100, end=27000, style="Main", name="HeroAlpha", text=r"Episode 12\NTytuł Odcinka"),
        pysubs2.SSAEvent(start=27100, end=30000, style="Main", name="HeroAlpha", text="Episode 12: Tytuł Odcinka"),
        pysubs2.SSAEvent(start=30100, end=33000, style="Main", name="", text="CHAPTER 5"),
        pysubs2.SSAEvent(start=33100, end=36000, style="Main", name="HeroAlpha", text=r"{\an8}AKA!"),
        pysubs2.SSAEvent(start=36100, end=39000, style="Main", name="Sign", text="OK!"),
    ]
    subs.events.extend(spoken_dialogue_events + genuine_sign_events)
    report = StyleMatrixReport(subs)

    for ev in spoken_dialogue_events:
        role, reason = report.classify_single_event(ev)
        assert role == EventRole.DIALOGUE_BOTTOM, (
            f"Spoken dialogue misclassified as {role} ({reason}): style={ev.style!r}, actor={ev.name!r}, text={ev.text!r}"
        )

    for ev in genuine_sign_events:
        role, reason = report.classify_single_event(ev)
        assert role == EventRole.SIGN_OVERLAY, (
            f"Genuine title/sign card lost SIGN_OVERLAY ({role}, {reason}): style={ev.style!r}, actor={ev.name!r}, text={ev.text!r}"
        )


def test_b3_1_is_polish_adjective_foreign_and_romaji_names(tmp_path):
    """B3-1 (S16): Full-domain phonotactic hardening of is_polish_adjective + RAM auto-heal of stale adjectival declensions."""
    import json
    from series_memory import (
        SeriesBible,
        _has_corrupt_declension,
        generate_polish_name_declension,
        is_polish_adjective,
    )

    # 1. ALL-CAPS tags (including homographs of Polish adjectives) must NEVER be classified as Polish adjectives
    for caps_tok in ("NOWA", "TOWA", "ASTA", "MAGNA", "TOKITA", "MORITA", "MATSUSHITA", "TEAMMATE"):
        assert is_polish_adjective(caps_tok) is False, f"ALL-CAPS false positive: {caps_tok}"

    # 2. Japanese romaji full-mora actor names (-ata, -ita, -owa, -te) must return False
    for romaji_tok in ("Katora", "Marata", "Tanata", "Morita", "Tokita", "Shimata", "Towa", "Date", "Guita", "Yorita"):
        assert is_polish_adjective(romaji_tok) is False, f"Romaji false positive: {romaji_tok}"

    # 3. Foreign phonotactics, 4-letter -ska/-sta/-ate/-ite and capitalized -ate/-ite/-ita/-ity/-tiny/-tony/-hony
    for foreign_tok in (
        "Vexna", "Foxidna", "Hazelita", "Yuriarna", "Minna", "Magna",
        "Iska", "Asta", "Kate", "Nate", "Classmate", "Destiny", "Anthony",
        "Infinite", "Security", "Eternity",
    ):
        assert is_polish_adjective(foreign_tok) is False, f"Foreign name false positive: {foreign_tok}"

    # 4. Genuine Polish adjectives MUST remain True
    for pl_adj in (
        "płonący", "śpiąca", "milczące", "malutki", "czyściutka",
        "obronny", "obronna", "obronne", "wojenna", "dzienna", "senna", "cenna",
        "winna", "czynna", "płynna", "skłonna", "wonna", "powinna",
        "czerwony", "czarna", "złoty", "mroczny", "stary", "wielki", "nowa",
        "Czarny", "Czarna", "Złote", "Wielka", "Święty", "Krucza", "Wiejska", "Młoda",
        "bogaty", "bogata", "bogate", "syty", "syta", "syte",
        "bity", "bita", "bite", "kryty", "kryta", "kryte",
        "domowa", "ognisty", "realny", "Kowalska",
    ):
        assert is_polish_adjective(pl_adj) is True, f"Polish adjective broken: {pl_adj}"

    # 5. RAM auto-heal of stale adjectival declensions (-tego / -ej) in SeriesBible.load()
    assert _has_corrupt_declension("Nate Vance", {"M": "Nate Vance", "D": "Natego Vance'a"}, resolved_gender="MALE") is True
    assert _has_corrupt_declension("Marata", {"M": "Marata", "D": "Maratej"}, resolved_gender="FEMALE") is True
    assert _has_corrupt_declension("Krucza Małżonka", {"M": "Krucza Małżonka", "D": "Kruczej Małżonki"}, resolved_gender="FEMALE") is False

    bible_path = tmp_path / "SynthB3One_bible.json"
    bible_payload = {
        "series_name": "SynthB3One",
        "characters": {
            "Nate Vance": {"gender": "MALE", "confidence": 0.95, "has_verified_gender": True, "description": "Uczeń"},
            "Marata": {"gender": "FEMALE", "confidence": 0.95, "has_verified_gender": True, "description": "Uczennica"},
            "Krucza Małżonka": {"gender": "FEMALE", "confidence": 0.95, "has_verified_gender": True, "description": "Tytuł"},
        },
        "declensions": {
            "Nate Vance": {"M": "Nate Vance", "D": "Natego Vance'a", "gender": "MALE"},
            "Marata": {"M": "Marata", "D": "Maratej", "gender": "FEMALE"},
            "Krucza Małżonka": {"M": "Krucza Małżonka", "D": "Kruczej Małżonki", "gender": "FEMALE"},
        },
        "relations": {},
        "glossary": {},
    }
    bible_path.write_text(json.dumps(bible_payload, ensure_ascii=False, indent=2), encoding="utf-8")
    raw_before = bible_path.read_bytes()
    loaded = SeriesBible("SynthB3One", storage_dir=tmp_path)
    assert loaded.data["declensions"]["Nate Vance"]["D"] == generate_polish_name_declension("Nate Vance", "MALE")["D"]
    assert not loaded.data["declensions"]["Nate Vance"]["D"].startswith("Natego")
    assert loaded.data["declensions"]["Marata"]["D"] == "Maraty"
    assert loaded.data["declensions"]["Krucza Małżonka"]["D"] == "Kruczej Małżonki"
    assert bible_path.read_bytes() == raw_before


def test_b3_2_capitalize_after_new_speaker_pause_and_ellipsis():
    """B3-2 (S12): Capitalize lowercase dialogue for first-entry speakers and speaker switches after >=3.5 s pause or ellipsis."""
    from translator import _should_capitalize_after_sentence_end

    # 1. Brand-new named speaker entering after >= 3500 ms pause on the same track
    assert _should_capitalize_after_sentence_end(
        curr_text="o, wróciłeś.",
        curr_speaker="HeroineBeta",
        curr_track="bottom",
        last_ended_by_track={"bottom": False},
        last_ended_by_speaker={"heroalpha": False},
        curr_start_ms=19040,
        last_end_ms_by_speaker={"heroalpha": 3000},
        last_ended_ellipsis_by_speaker={"heroalpha": False},
        orig_en="Oh, you're home.",
        last_end_ms_by_track={"bottom": 3000},
        last_ended_ellipsis_by_track={"bottom": False},
    ) is True

    # 2. Brand-new named speaker entering after another speaker's ellipsis (0 ms gap, uppercase EN)
    assert _should_capitalize_after_sentence_end(
        curr_text="ruszamy do akcji!",
        curr_speaker="HeroineBeta",
        curr_track="bottom",
        last_ended_by_track={"bottom": False},
        last_ended_by_speaker={"heroalpha": False},
        curr_start_ms=5000,
        last_end_ms_by_speaker={"heroalpha": 5000},
        last_ended_ellipsis_by_speaker={"heroalpha": True},
        orig_en="Let's head out!",
        last_end_ms_by_track={"bottom": 5000},
        last_ended_ellipsis_by_track={"bottom": True},
    ) is True

    # 3. Speaker switch back to an earlier speaker after another speaker's ellipsis
    assert _should_capitalize_after_sentence_end(
        curr_text="szefie!",
        curr_speaker="HeroAlpha",
        curr_track="bottom",
        last_ended_by_track={"bottom": False},
        last_ended_by_speaker={"heroalpha": False, "heroinebeta": False},
        curr_start_ms=5200,
        last_end_ms_by_speaker={"heroalpha": 3000, "heroinebeta": 5200},
        last_ended_ellipsis_by_speaker={"heroalpha": False, "heroinebeta": True},
        orig_en="Mr. Manager!",
        last_end_ms_by_track={"bottom": 5200},
        last_ended_ellipsis_by_track={"bottom": True},
        prev_speaker_on_track="HeroineBeta",
    ) is True

    # 4. Negative control: same speaker continuation after comma (< 1000 ms, lowercase EN) MUST stay False (0 FP)
    assert _should_capitalize_after_sentence_end(
        curr_text="że możemy dokończyć plan.",
        curr_speaker="HeroAlpha",
        curr_track="bottom",
        last_ended_by_track={"bottom": False},
        last_ended_by_speaker={"heroalpha": False},
        curr_start_ms=2300,
        last_end_ms_by_speaker={"heroalpha": 2000},
        last_ended_ellipsis_by_speaker={"heroalpha": False},
        orig_en="that we can finish the plan.",
        last_end_ms_by_track={"bottom": 2000},
        last_ended_ellipsis_by_track={"bottom": False},
        prev_speaker_on_track="HeroAlpha",
    ) is False

    # 5. Negative control: speaker switch with lowercase EN continuation after short ellipsis stays False
    assert _should_capitalize_after_sentence_end(
        curr_text="i tak to się skończyło.",
        curr_speaker="HeroAlpha",
        curr_track="bottom",
        last_ended_by_track={"bottom": False},
        last_ended_by_speaker={"heroalpha": False, "heroinebeta": False},
        curr_start_ms=5400,
        last_end_ms_by_speaker={"heroalpha": 3000, "heroinebeta": 5200},
        last_ended_ellipsis_by_speaker={"heroalpha": False, "heroinebeta": True},
        orig_en="and that's how it ended.",
        last_end_ms_by_track={"bottom": 5200},
        last_ended_ellipsis_by_track={"bottom": True},
        prev_speaker_on_track="HeroineBeta",
    ) is False


def test_b3_3_number_omission_pol_boundary_and_compound_numerals():
    """B3-3 (S13): 'pół' must not match geographic/lexical 'północ'/'półwysep', while compound Polish numerals must match."""
    import tools.audit_e1_gate as gate

    # 1. 'północ' / 'półwysep' / 'półkula' / 'półmrok' / 'półcień' must NOT mask dropped EN numbers
    for pl_false_pol in (
        "Żołnierze ruszyli na północ.",
        "Flota minęła skalisty półwysep.",
        "Zbadano całą zachodnią półkulę.",
        "W korytarzu panował gęsty półmrok.",
        "Stali w głębokim półcieniu.",
    ):
        assert gate._find_dropped_dialogue_number("20,000 soldiers marched north.", pl_false_pol) == "20,000", (
            f"False 'pół' prefix masked dropped number in: {pl_false_pol}"
        )

    # 2. Genuine 'pół' / 'półtora' / 'półsetki' / 'półmilionowy' still recognized as numeral words
    for pl_true_pol in (
        "Minęło pół godziny.",
        "To zajęło półtora dnia.",
        "Zebrało się półmilionowe miasto.",
        "To było półtysięczne zgromadzenie.",
    ):
        assert gate._find_dropped_dialogue_number("It took 30 minutes.", pl_true_pol) is None, (
            f"Valid 'pół*' numeral missed in: {pl_true_pol}"
        )

    # 3. Compound Polish numeral adjectives/nouns (stuletnia, dwutysięczna, kilkusetletni, pięciokrotnie, etc.)
    for en_s, pl_s in (
        ("Master and the army of 2,000.", "Mistrz i dwutysięczna armia."),
        ("A 100-year promise.", "Stuletnia obietnica."),
        ("An army of 100,000 soldiers.", "Stutysięczna armia żołnierzy."),
        ("A 10-year journey.", "Dziesięcioletnia podróż."),
        ("It is 500 years old.", "Kilkusetletnia twierdza stoi dalej."),
        ("He is 15 years old.", "To kilkunastoletni uczeń."),
        ("A 40-year wait.", "Kilkudziesięcioletnie oczekiwanie."),
    ):
        assert gate._find_dropped_dialogue_number(en_s, pl_s) is None, (
            f"Compound Polish numeral caused FP: EN={en_s!r} | PL={pl_s!r}"
        )


def test_b3_4_strong_relation_ram_heal_and_courtly_tv_guard(tmp_path):
    """B3-4 (S14): Strong >=2-cue RAM auto-heal for placeholder P0 records + courtly/titular T-V vocative guard."""
    import json
    from series_memory import SeriesBible, infer_relation_addressee_gender_strong
    from translator import _has_formal_tv_drift_in_pl

    # 1. Strong 2-cue inference (Zwrot + -> role agree) vs single-cue inference
    desc_strong_m = (
        "Zwrot: 'Wielki Chanie' (poddana -> monarcha) "
        "[KOBIETA (Adresat) - W 2. os. lp. 'ty' wymóg form żeńskich: byłaś / zrobiłaś / jesteś pewna]"
    )
    assert infer_relation_addressee_gender_strong(desc_strong_m) == ("MALE", 2)

    desc_single_m = (
        "Zwrot: 'ty' (poddana -> monarcha) "
        "[KOBIETA (Adresat) - W 2. os. lp. 'ty' wymóg form żeńskich: byłaś / zrobiłaś / jesteś pewna]"
    )
    assert infer_relation_addressee_gender_strong(desc_single_m) == ("MALE", 1)

    # 2. RAM auto-heal when P0 character has generic placeholder description AND strong_cues >= 2 (0 B disk write)
    bible_path = tmp_path / "SynthB3Four_bible.json"
    bible_payload = {
        "series_name": "SynthB3Four",
        "characters": {
            "SovereignAlpha": {
                "gender": "FEMALE",
                "grammatical_gender": "FEMININE",
                "confidence": 0.95,
                "priority": "P0",
                "has_verified_gender": True,
                "description": "postać (Postać)",
            },
            "VerifiedLady": {
                "gender": "FEMALE",
                "grammatical_gender": "FEMININE",
                "confidence": 0.98,
                "priority": "P0",
                "has_verified_gender": True,
                "description": "Księżniczka i dowódczyni gwardii królewskiej",
            },
        },
        "relations": {
            "ScholarBeta -> SovereignAlpha": desc_strong_m,
            "ScholarBeta -> VerifiedLady": desc_strong_m,
        },
        "declensions": {},
        "glossary": {},
    }
    bible_path.write_text(json.dumps(bible_payload, ensure_ascii=False, indent=2), encoding="utf-8")
    raw_before = bible_path.read_bytes()

    loaded = SeriesBible("SynthB3Four", storage_dir=tmp_path)
    assert "[MĘŻCZYZNA (Adresat)" in loaded.data["relations"]["ScholarBeta -> SovereignAlpha"]
    assert loaded.data["characters"]["SovereignAlpha"]["gender"] == "MALE"
    assert loaded.data["characters"]["SovereignAlpha"]["grammatical_gender"] == "MASCULINE"
    # Rich non-placeholder P0 description MUST NOT be overwritten
    assert loaded.data["characters"]["VerifiedLady"]["gender"] == "FEMALE"
    assert "[KOBIETA (Adresat)" in loaded.data["relations"]["ScholarBeta -> VerifiedLady"]
    assert bible_path.read_bytes() == raw_before

    # 3. _has_formal_tv_drift_in_pl: courtly/titular vocatives and quoted formal phrases must NOT false-trigger,
    #    while true informal drift under [Zwrot T-V: pan/pani] MUST still return True (100% TP recall).
    tv_ctx = "[Zwrot T-V: pan/pani]"
    for ok_courtly in (
        "Odnalazłaś coś ciekawego w tej kałuży, panienko?",
        "Mistrzu, rozumiem, co miałeś na myśli.",
        "Królu, twoja armia czeka pod bramą.",
        "Książę, czy słyszałeś te wieści?",
        "Hrabino, wyglądasz dziś na zmęczoną.",
        "Wasza Miłość, zapomniałeś o pieczęci.",
        "Waszej Królewskiej Mości nie wypada czekać, słyszysz?",
        "Chciałeś powiedzieć „proszę pana”.",
    ):
        assert _has_formal_tv_drift_in_pl(ok_courtly, tv_ctx) is False, f"FP formal drift: {ok_courtly}"

    for true_drift in (
        "Wiesz przecież, że to niemożliwe.",
        "Zrobiłeś to bez mojej zgody!",
        "Chcesz mi coś powiedzieć?",
        "Powinnaś teraz wrócić do domu.",
        "Twoja decyzja zaskoczyła wszystkich.",
    ):
        assert _has_formal_tv_drift_in_pl(true_drift, tv_ctx) is True, f"Missed true drift: {true_drift}"


def test_b3_5_spaced_and_raw_vector_detection_and_empty_braces():
    """B3-5 (S17): Detect spaced \\ p[1-9] and raw ASS coordinate vectors; strip leading empty '{}' prefixes cleanly."""
    from avt_formatter import is_ass_vector_drawing, split_subtitle_syntactically
    from translator import _strip_spurious_positioned_sign_parens, extract_typesetting_tags

    # 1. Spaced \ p[1-9] tags and raw ASS coordinate bodies MUST be detected as vector drawings
    for vec in (
        r"{\p1}m 0 0 l 100 0 100 100{\p0}",
        r"{\ p1}m 0 0 l 100 0 100 100{\p0}",
        r"{\an7\ p4}m 0 0 l 50 50{\p0}",
        r"{\ c & HFEFEFE & \ an7 \ pos (0,0) \ p1\c&HFFFFFF&} m 786 410 l 779 364 899 348 910 395",
        r"{\an7\pos(0,0)}m 0 0 l 100 0 100 50 0 50",
        r"m 0 0 b 10 10 20 20 30 30 c",
        r"m 0 0 l 10 0 10 10 m 2 2 l 8 2 8 8",
    ):
        assert is_ass_vector_drawing(vec) is True, f"Missed vector drawing: {vec}"
        assert split_subtitle_syntactically(vec, max_line_len=24, is_ass=True, is_sign=True) == vec

    # 2. Non-vector signs & dialogues MUST stay False (0 FP)
    for non_vec in (
        r"{\pos(960,540)}Normalny szyld",
        r"{\p0}Reset tylko",
        r"m 10 20 metrów od bramy",
        r"M 12 to oznaczenie sektora",
        r"Zwykłe zdanie dialogowe.",
    ):
        assert is_ass_vector_drawing(non_vec) is False, f"FP vector drawing: {non_vec}"

    # 3. Leading empty brace prefix '{}{\org...}' stripped cleanly while preserving all real ASS tags
    raw_sign = r"{}{\org(1317.4,901.6)\pos(500,300)}Tablica Ogłoszeń"
    ts_pref, clean_body = extract_typesetting_tags(raw_sign)
    assert ts_pref == r"{\org(1317.4,901.6)\pos(500,300)}"
    assert clean_body == "Tablica Ogłoszeń"

    sp_sign = split_subtitle_syntactically(raw_sign, max_line_len=34, is_ass=True, is_sign=True)
    assert sp_sign.startswith(r"{\org(1317.4,901.6)\pos(500,300)}")
    assert not sp_sign.startswith("{}")
    assert split_subtitle_syntactically(sp_sign, max_line_len=34, is_ass=True, is_sign=True) == sp_sign

    assert _strip_spurious_positioned_sign_parens(
        r"{}{\pos(200,150)}(Znak)", orig_en="Sign", ts_prefix=r"{}{\pos(200,150)}"
    ) == r"{}{\pos(200,150)}Znak"


def test_b3_6_plural_2p_non_verb_cie_and_vocative_names():
    """B3-6 (S15 + S11): Extended POLISH_NON_VERB_CIE_SSOT, vocative proper names on -cie, and NTP/OS sign actors."""
    from series_memory import POLISH_NON_VERB_CIE_SSOT
    from style_matrix import EventRole, StyleMatrixReport
    from translator import _is_verified_plural_2p_line

    # 1. All 11 S15 Top-20 non-verb -cie words present in SSOT and rejected by _is_verified_plural_2p_line
    expected_non_verbs = (
        "dwieście", "goście", "niesamowicie", "nieszczęście", "palancie",
        "paznokcie", "przeczucie", "reszcie", "wyśmienicie", "śmiecie", "wzięcie",
    )
    for w in expected_non_verbs:
        assert w in POLISH_NON_VERB_CIE_SSOT, f"Missing from SSOT: {w}"
        assert _is_verified_plural_2p_line(f"To niesłychane {w} dzisiaj.", "That is remarkable today.") is False

    # 2. Vocative proper names on -cie (with EN match or mid-sentence -ercie/-arcie/-orcie) must NOT trigger plural 2P
    for pl_voc, en_voc in (
        ("Uważaj, Albercie!", "Be careful, Albert!"),
        ("Albercie, czy to ty?", "Albert, is that you?"),
        ("Posłuchaj mnie, Robercie.", "Listen to me, Robert."),
        ("Gdzie byłeś, Gilbercie?", "Where were you, Gilbert?"),
        ("Dziękuję ci, Hubercie.", "Thank you, Hubert."),
        ("Zaczekaj, Vincencie!", "Wait, Vincent!"),
        ("Cieszę się, że wróciłeś, Robercie.", ""),
    ):
        assert _is_verified_plural_2p_line(pl_voc, en_voc) is False, f"FP plural 2P on vocative name: {pl_voc}"

    # 3. Genuine 2P plural verbs and pronouns MUST remain True
    for pl_plur in (
        "Wracacie już do domu?",
        "Jesteście gotowi na start?",
        "Możecie wejść pierwsi.",
        "To dla was przygotowałem.",
    ):
        assert _is_verified_plural_2p_line(pl_plur, "Are you ready?") is True, f"Missed true plural 2P: {pl_plur}"

    # 4. S11: Technical fansub sign actors NTP / OS classify NEXT TIME ALL-CAPS cards as SIGN_OVERLAY,
    #    while normal spoken character actors remain protected as DIALOGUE_BOTTOM.
    subs = pysubs2.SSAFile()
    subs.styles["Default"] = pysubs2.SSAStyle(alignment=2)
    ev_ntp = pysubs2.SSAEvent(start=1000, end=4000, style="Default", name="NTP", text=r"NEXT TIME\NTHE FINAL TRIAL")
    ev_os = pysubs2.SSAEvent(start=4100, end=7000, style="Default", name="OS", text=r"WAITING ROOM\NFOR WITNESSES")
    ev_spoken = pysubs2.SSAEvent(start=7100, end=8500, style="Default", name="Oscar", text="HEY!")
    subs.events.extend([ev_ntp, ev_os, ev_spoken])
    report = StyleMatrixReport(subs)
    assert report.classify_single_event(ev_ntp)[0] == EventRole.SIGN_OVERLAY
    assert report.classify_single_event(ev_os)[0] == EventRole.SIGN_OVERLAY
    assert report.classify_single_event(ev_spoken)[0] == EventRole.DIALOGUE_BOTTOM


def test_b3_7_scene_discourse_ssot_plural_dual_voice_and_act_boundary():
    """B3-7 (DEF02-amendment #1): SSOT -cie sync & courtly guard in scene_discourse, strict \\N dual-voice, and Act word boundary."""
    from scene_discourse import DualVoiceTagPreserver, detect_plural_addressee
    from series_memory import POLISH_NON_VERB_CIE_SSOT
    from style_matrix import EventRole, StyleMatrixReport

    # 1. Extended 4 S15 non-verb -cie words in SSOT
    for w in ("asyście", "piętnaście", "postacie", "sierżancie"):
        assert w in POLISH_NON_VERB_CIE_SSOT, f"Missing from POLISH_NON_VERB_CIE_SSOT: {w}"

    # 2. scene_discourse.detect_plural_addressee: courtly singular titles, SSOT nouns, verbal nouns,
    #    prepositional -cie, and mid-sentence vocative proper names on -ercie/-arcie/-orcie MUST return False
    for non_plural in (
        "Wasza Wysokość, proszę usiąść.",
        "Wasza Królewska Mość, raport jest gotowy.",
        "Wasza Cesarska Mość raczy wybaczyć.",
        "Wasza Ekscelencjo, to pilna depesza.",
        "Wasza Miłość zna odpowiedź.",
        "Wasza Eminencjo, zapraszam.",
        "Wasza Świątobliwość prosiła o ciszę.",
        "Na szczęście zdążyłem na czas.",
        "Tak jest, sierżancie!",
        "To kosztuje piętnaście monet.",
        "Widzę dwie znajome postacie.",
        "W asyście straży wszedł na salę.",
        "To było dziwne zaklęcie i nagłe podejście.",
        "Posłuchaj mnie, Robercie.",
        "Dziękuję ci, Albercie.",
    ):
        assert detect_plural_addressee(non_plural) is False, f"FP plural in scene_discourse: {non_plural}"

    for true_plural in (
        "Wy nic nie rozumiecie.",
        "Wasze zadanie jest proste.",
        "Zróbcie to natychmiast!",
        "Widzieliście ten sygnał?",
        "Czy wracacie już do zamku?",
    ):
        assert detect_plural_addressee(true_plural) is True, f"Missed true plural in scene_discourse: {true_plural}"

    # 3. DualVoiceTagPreserver.is_dual_voice requires explicit ASS \N (rejects bare \n)
    assert DualVoiceTagPreserver.is_dual_voice("- A\n- B") is False
    assert DualVoiceTagPreserver.is_dual_voice(r"- A\N- B") is True
    assert DualVoiceTagPreserver.is_dual_voice(r"{\an8}- Ojcze.\N- Słucham?") is True

    # 4. style_matrix m_ep_card word boundary: 'Act like...' / 'act immediately' -> DIALOGUE_BOTTOM;
    #    real Roman/Arabic title cards ('Act IV', 'Act I:', 'Part 1.', 'Episode 12\N...') -> SIGN_OVERLAY
    subs = pysubs2.SSAFile()
    subs.styles["Default"] = pysubs2.SSAStyle(alignment=2)
    ev_act_like = pysubs2.SSAEvent(start=1000, end=3000, style="Default", name="HeroAlpha", text="Act like a human.")
    ev_act_imm = pysubs2.SSAEvent(start=3100, end=5500, style="Default", name="Announcer", text=r"act immediately as per\Nthe emergency evacuation manual")
    ev_act_cool = pysubs2.SSAEvent(start=5600, end=7000, style="Default", name="HeroineBeta", text="Act cool right now.")
    ev_act_iv = pysubs2.SSAEvent(start=8000, end=10000, style="Default", name="", text="Act IV")
    ev_act_ii = pysubs2.SSAEvent(start=10100, end=12000, style="Default", name="HeroAlpha", text="Act II: The Trial")
    ev_part_1 = pysubs2.SSAEvent(start=12100, end=14000, style="Default", name="", text="Part 1.")
    ev_ep_12 = pysubs2.SSAEvent(start=14100, end=16000, style="Default", name="HeroAlpha", text=r"Episode 12\NThe Final Bell")
    subs.events.extend([ev_act_like, ev_act_imm, ev_act_cool, ev_act_iv, ev_act_ii, ev_part_1, ev_ep_12])
    report = StyleMatrixReport(subs)

    assert report.classify_single_event(ev_act_like)[0] == EventRole.DIALOGUE_BOTTOM
    assert report.classify_single_event(ev_act_imm)[0] == EventRole.DIALOGUE_BOTTOM
    assert report.classify_single_event(ev_act_cool)[0] == EventRole.DIALOGUE_BOTTOM
    assert report.classify_single_event(ev_act_iv)[0] == EventRole.SIGN_OVERLAY
    assert report.classify_single_event(ev_act_ii)[0] == EventRole.SIGN_OVERLAY
    assert report.classify_single_event(ev_part_1)[0] == EventRole.SIGN_OVERLAY
    assert report.classify_single_event(ev_ep_12)[0] == EventRole.SIGN_OVERLAY





























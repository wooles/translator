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

from audit_e1_gate import _PL_FORMAL_TV_RE, _PL_INFORMAL_TV_RE, evaluate_episode_e1
from avt_formatter import _is_proper_name_pair_split, split_subtitle_syntactically
from series_memory import EntityCategory, SeriesBible, generate_polish_name_declension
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

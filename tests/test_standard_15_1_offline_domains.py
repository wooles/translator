# -*- coding: utf-8 -*-
"""
Standard 15.1 (DOM-1..DOM-7) — Z1-pure unit & regression tests (0.00 PLN, zero anime literals).
"""
from __future__ import annotations

from types import SimpleNamespace
import pytest


@pytest.mark.unit
def test_15_1_dom1_whisper_register_hard_barriers_and_alias_lookup():
    from whisper_disambiguator import WhisperDisambiguator
    import series_memory as sm
    import translator as tr

    sb = sm.SeriesBible(slug="dom1_synth", db_path=":memory:")
    sb.data["characters"]["Alder Vance"] = {
        "gender": "MALE",
        "has_verified_gender": True,
        "priority": "P0",
        "aliases": ["Vance", "Alder"],
    }
    sb.data["characters"]["Mira Solen"] = {
        "gender": "FEMALE",
        "has_verified_gender": True,
        "priority": "P0",
        "aliases": ["Solen"],
    }
    dossiers = [
        {
            "name": "Alder Vance",
            "gender": "MALE",
            "speech_style_pl": "spokojny styl urzędowy",
            "dialect_category": "brak",
            "age_and_role": "doradca dworski",
        },
        {
            "name": "Mira Solen",
            "gender": "FEMALE",
            "speech_style_pl": "zwykła rozmowna",
            "dialect_category": "standardowa polszczyzna literacka",
            "age_and_role": "uczennica liceum",
        },
    ]

    # Step 0: hard gender barrier (resolved via unique single-token alias lookup!)
    assert (
        WhisperDisambiguator.validate_pragmatic_register_against_speaker(
            register="Rejestr młodzieńczy / chłopięcy (tożsamość podmiotu: rodzaj męski)",
            speaker_name="Solen",
            character_dossiers=dossiers,
            series_bible=sb,
        )
        is None
    )
    assert (
        WhisperDisambiguator.validate_pragmatic_register_against_speaker(
            register="Stylizowany rejestr wojowniczki (-aru/-yaru)",
            speaker_name="Vance",
            character_dossiers=dossiers,
            series_bible=sb,
            audio_jp="頼んでるある",
        )
        is None
    )
    assert (
        WhisperDisambiguator.validate_pragmatic_register_against_speaker(
            register="Arystokratyczny / Ojou-sama (polszczyzna damy)",
            speaker_name="Alder",
            character_dossiers=dossiers,
            series_bible=sb,
            setting_era="Dwór cesarski, fantasy",
        )
        is None
    )

    # Soldier register opt-in blocked on courtly advisor without battle cry
    assert (
        WhisperDisambiguator.validate_pragmatic_register_against_speaker(
            register="Szorstki żołnierski / Bojowy",
            speaker_name="Alder",
            character_dossiers=dossiers,
            series_bible=sb,
            setting_era="Dwór cesarski, historyczne",
            prosody_tags="spokojny ton",
        )
        is None
    )
    assert (
        WhisperDisambiguator.validate_pragmatic_register_against_speaker(
            register="Szorstki żołnierski / Bojowy",
            speaker_name="Alder",
            character_dossiers=dossiers,
            series_bible=sb,
            setting_era="Dwór cesarski, historyczne",
            prosody_tags="krzyk bojowy / silne wzburzenie",
        )
        is not None
    )

    # All dialect registers opt-in: blocked when dialect=brak/standard without strong JP marker
    for d_reg in (
        "Rejestr gwarowy południowy",
        "Rejestr gwarowy zachodni",
        "Rejestr gwarowy północny prowincjonalny",
        "Rejestr gwarowy południowo-zachodni",
        "Rejestr gwarowy wyspiarski",
        "Rejestr gwarowy surowy",
        "Rejestr szorstki półświatka",
    ):
        assert (
            WhisperDisambiguator.validate_pragmatic_register_against_speaker(
                register=d_reg,
                speaker_name="Alder",
                character_dossiers=dossiers,
                series_bible=sb,
                audio_jp="ふつうのことだよ",
            )
            is None
        )
    assert (
        WhisperDisambiguator.validate_pragmatic_register_against_speaker(
            register="Rejestr gwarowy zachodni",
            speaker_name="Alder",
            character_dossiers=dossiers,
            series_bible=sb,
            audio_jp="ほんまにあかん",
        )
        is not None
    )

    # Standard JP substrings must NOT trigger false registers in detect_japanese_pragmatic_register
    assert tr.detect_japanese_pragmatic_register("まさかな新作では [masakana shinsaku deha]") is None
    assert tr.detect_japanese_pragmatic_register("君もそんなみたいな [kimi mo sonna mitaina]") is None
    assert tr.detect_japanese_pragmatic_register("今日はやるよ [kyou wa yaru yo]") is None
    assert tr.detect_japanese_pragmatic_register("それはあるね [sore wa aru ne]") is None
    assert tr.detect_japanese_pragmatic_register("ほんまにすごい [honmani sugoi]") is not None


@pytest.mark.unit
def test_15_1_dom2_declension_east_asian_allcaps_male_a_and_brief_guard():
    import series_memory as sm
    import profiler as prof

    # 1. ALL-CAPS normalized without hybrids (including hyphenated compounds; initialisms stay frozen)
    d_caps = sm.generate_polish_name_declension("MASTER", "MALE")
    assert d_caps["D"] == "Mastera"
    assert d_caps["M"] == "Master"

    d_hyph = sm.generate_polish_name_declension("MID-LEVEL DEVIL 1", "MALE")
    assert d_hyph["M"] == "Mid-Level Devil 1"
    assert d_hyph["D"] == "Mid-Levela Devila 1"

    d_init = sm.generate_polish_name_declension("U-S-A", "MALE")
    assert d_init["M"] == "U-S-A" and d_init["D"] == "U-S-A"

    # 2. East Asian 2-word 'Surname Given' inflects ONLY second token
    d_ea1 = sm.generate_polish_name_declension("WEN YING", "MALE")
    assert d_ea1["M"] == "Wen Ying"
    assert d_ea1["D"] == "Wen Yinga"
    assert d_ea1["N"] == "Wen Yingiem"

    d_ea2 = sm.generate_polish_name_declension("Kang Min", "MALE")
    assert d_ea2["D"] == "Kang Mina"
    assert d_ea2["N"] == "Kang Minem"

    # Short pure acronyms stay untouched
    d_acr = sm.generate_polish_name_declension("SFX", "UNKNOWN")
    assert d_acr["M"] == "SFX" and d_acr["D"] == "SFX"

    # 3. Masculine anthroponyms ending in -a (incl. h/ch/sh stems & ALL-CAPS)
    d_ma1 = sm.generate_polish_name_declension("KORDA", "MALE")
    assert d_ma1["D"] == "Kordy"
    assert d_ma1["B"] == "Kordę"
    assert d_ma1["N"] == "Kordą"
    assert d_ma1["W"] == "Kordo"

    d_ma2 = sm.generate_polish_name_declension("Bacha", "MALE")
    assert d_ma2["D"] == "Bachy"
    assert d_ma2["C"] == "Basze"
    assert d_ma2["W"] == "Bacho"

    d_ma3 = sm.generate_polish_name_declension("Moka", "MALE")
    assert d_ma3["D"] == "Moki"
    assert d_ma3["B"] == "Mokę"
    assert d_ma3["N"] == "Moką"

    # 4. Degraded Bible declension MUST NOT overwrite clean Profiler summary
    clean_sum = "M: Wen Ying, D: Wen Yinga, C: Wen Yingowi, B: Wen Yinga, N: Wen Yingiem, Ms: Wen Yingu, W: Wen Yingu"
    degraded_hybrid = {"Wen Ying": {"M": "WEN YING", "D": "WENa YINGa", "N": "WENem YINGiem"}}
    degraded_frozen = {"Wen Ying": {k: "Wen Ying" for k in ("M", "D", "C", "B", "N", "Ms", "W")}}
    degraded_w1 = {"Wen Ying": {"M": "Wen Ying", "D": "Wena Yinga", "N": "Wenem Yingiem"}}

    for bad_map in (degraded_hybrid, degraded_frozen, degraded_w1):
        out = prof._sanitize_brief_declension_summary("Wen Ying", clean_sum, bible_declensions=bad_map)
        assert out == clean_sum, f"Overwrote clean summary with {out!r}"

    # Clean Bible entry IS preferred
    clean_bible = {
        "Wen Ying": {
            "M": "Wen Ying", "D": "Wen Yinga", "C": "Wen Yingowi",
            "B": "Wen Yinga", "N": "Wen Yingiem", "Ms": "Wen Yingu", "W": "Wen Yingu",
        }
    }
    assert "D: Wen Yinga" in prof._sanitize_brief_declension_summary("Wen Ying", "M: Wen Ying, D: Wena Yinga", bible_declensions=clean_bible)


@pytest.mark.unit
def test_15_1_dom3_catchphrase_priority_over_mouth_pacing():
    import verifier as ver

    f1 = "Nie dam się złamać. Taka już moja droga!"
    dropped = "Nie złamię się."
    en = "I won't break. That's just my path!"

    # Regression guard restores F1 when catchphrase disappears
    guarded = ver._guard_phase2_regressions(
        f1_pl=f1,
        refined_pl=dropped,
        source_en=en,
        locked_catchphrase="Taka już moja droga!",
    )
    assert guarded == f1

    # Preserved catchphrase passes through
    kept = "Nie złamię się. Taka już moja droga!"
    assert (
        ver._guard_phase2_regressions(
            f1_pl=f1,
            refined_pl=kept,
            source_en=en,
            locked_catchphrase="Taka już moja droga!",
        )
        == kept
    )

    # verify_batch prompt suppresses Mouth-Pacing and injects explicit lock directive
    dv = ver.DialogueVerifier(client=None, model="gemini-4-hydrogen")
    prompt = dv.verify_batch(
        batch_items=[
            {
                "id": 1,
                "en": en,
                "pl": f1,
                "speaker_voice": "Mouth-Pacing: skróć o 3 sylaby",
                "condensation_directive": "Skróć agresywnie do 15 znaków",
                "notes": "[💬 KWESTIA-WIZYTÓWKA: 'Taka już moja droga!']",
            }
        ],
        return_prompt=True,
    )
    assert "OCHRONA KWESTII-WIZYTÓWKI" in prompt
    assert "Mouth-Pacing" not in prompt.split("OCHRONA KWESTII-WIZYTÓWKI")[0]
    assert "Skróć agresywnie do 15 znaków" not in prompt


@pytest.mark.unit
def test_15_1_dom4_dworski_tv_drift_and_sticky_memory():
    import translator as tr
    import series_memory as sm

    # Courtly title vocative MUST NOT mask explicit informal 'ty'/'cię'/'ci'/'twój'/'-łeś'
    assert tr._has_formal_tv_drift_in_pl("Przepraszam cię, Wasza Wysokość.", "[Zwrot T-V: dworski (Wasza Wysokość)]") is True
    assert tr._has_formal_tv_drift_in_pl("To twój błąd, Wasza Miłość.", "[Zwrot T-V: dworski (Wasza Miłość)]") is True
    assert tr._has_formal_tv_drift_in_pl("Myliłeś się, Wasza Wysokość.", "[Zwrot T-V: dworski (Wasza Wysokość)]") is True
    # Demonstrative plural 'ci ludzie' must NOT trigger FP
    assert tr._has_formal_tv_drift_in_pl("Wasza Wysokość, ci ludzie czekają.", "[Zwrot T-V: dworski (Wasza Wysokość)]") is False
    # Proper formal courtly address is clean
    assert tr._has_formal_tv_drift_in_pl("Proszę o wybaczenie, Wasza Wysokość.", "[Zwrot T-V: dworski (Wasza Wysokość)]") is False

    # Sticky T-V Path 2 propagates 'dworski' register
    sb = sm.SeriesBible(slug="dom4_synth", db_path=":memory:")
    sb.data["characters"]["Retainer"] = {"gender": "MALE", "has_verified_gender": True, "priority": "P0"}
    sb.data["characters"]["Monarch"] = {"gender": "MALE", "has_verified_gender": True, "priority": "P0"}
    sb.data["relations"]["Retainer -> Monarch"] = "Zwrot: 'Wasza Wysokość' (dworski)"
    inst = tr.MultimodalTranslator.__new__(tr.MultimodalTranslator)
    inst.series_bible = sb
    inst.character_registry = {}
    inst._sticky_tv_by_sequence = {}
    inst._sticky_tv_last_ms = {}

    seq_ctx = {"sequence_name": "audience", "time_range": "00:00-00:10", "characters_present": ["Retainer", "Monarch"]}
    ev1 = SimpleNamespace(name="Retainer", start=1000, end=2000, text="Your Highness, please wait.")
    ev2 = SimpleNamespace(name="Retainer", start=2600, end=3600, text="Do you understand me?")
    r1 = inst._resolve_sticky_tv_directive("Retainer", "Monarch", 0.98, ev1.text, [ev1, ev2], 0, active_seq=seq_ctx, curr_start_ms=1000, curr_end_ms=2000)
    assert r1 and "dworski" in r1[1].lower()
    r2 = inst._resolve_sticky_tv_directive("Retainer", None, 0.0, ev2.text, [ev1, ev2], 1, active_seq=seq_ctx, curr_start_ms=2600, curr_end_ms=3600)
    assert r2 and "dworski" in r2[1].lower()


@pytest.mark.unit
def test_15_1_dom5_en_1p_pl_3p_verb_mismatch_and_verifier_guard():
    import translator as tr
    import verifier as ver

    assert tr._detect_en_1p_pl_3p_verb_mismatch("I shall deliver the letter.", "Dostarczą list.") == "Dostarczą"
    assert tr._detect_en_1p_pl_3p_verb_mismatch("I'll check the gate right away.", "Sprawdzą bramę od razu.") == "Sprawdzą"
    assert tr._detect_en_1p_pl_3p_verb_mismatch("I shall deliver the letter.", "Dostarczę list.") is None
    assert tr._detect_en_1p_pl_3p_verb_mismatch("They will deliver the letter.", "Dostarczą list.") is None
    assert tr._detect_en_1p_pl_3p_verb_mismatch("I know people who care.", "Nową szkołą nikt się nie martwi.") is None

    # F2 risk scorer escalates with +250 and critical_cot
    it = {"en": "I shall deliver the letter.", "pl": "Dostarczą list.", "notes": ""}
    sc, crit, reasons = tr.MultimodalTranslator._score_phase2_editorial_risk_detailed(it)
    assert sc >= 250 and crit is True
    assert any(r.startswith("en_1p_pl_3p_person_mismatch:") for r in reasons)

    # Verifier blocks F2 introducing 3P -ą when F1 was 1P
    assert (
        ver._guard_phase2_regressions("Dostarczę list.", "Dostarczą list.", "I shall deliver the letter.")
        == "Dostarczę list."
    )


@pytest.mark.unit
def test_15_1_dom6_vocalization_pipes_and_cpl42():
    from avt_linter import sanitize_polish_preposition_vocalization, _hard_rebalance_two_lines_cpl42
    from avt_formatter import split_subtitle_syntactically
    import verifier as ver

    cases = [
        ("W włoskiej karczmie", "We włoskiej karczmie"),
        ("w wtorek, w wszystkim i w własnym wnętrzu", "we wtorek, we wszystkim i we własnym wnętrzu"),
        ("w Francji, w flakonie, w śnie, w krwi, w łzach, w mgle, w mnie", "we Francji, we flakonie, we śnie, we krwi, we łzach, we mgle, we mnie"),
        ("z strachu, z szkoły, z świata, z śmiechem, z złości, z zmęczenia", "ze strachu, ze szkoły, ze świata, ze śmiechem, ze złości, ze zmęczenia"),
        ("z sobą, z mną, z wszystkimi, z względu, z względem, z wzruszeniem, z łzami, z dna", "ze sobą, ze mną, ze wszystkimi, ze względu, ze względem, ze wzruszeniem, ze łzami, ze dna"),
        # Untouched valid phrases, foreign digraphs (sh/zh/wh/sci/capitalized Sch) & tags & quotes & acronyms
        ("z szacunkiem, z czasem, z rzeką, z salonu, z zamku, w Warszawie, w WWE, w F1", "z szacunkiem, z czasem, z rzeką, z salonu, z zamku, w Warszawie, w WWE, w F1"),
        ("z show-biznesem, z shogi, z shogunem, z zhangiem, z sci-fi, z Schuberta, w whisky, w whiteboardzie", "z show-biznesem, z shogi, z shogunem, z zhangiem, z sci-fi, z Schuberta, w whisky, w whiteboardzie"),
        ("z człowiekiem, z członkiem, z czterech, z czwartej", "z człowiekiem, z członkiem, z czterech, z czwartej"),
        (r"Ogniu\Nw Mgle", r"Ogniu\Nwe Mgle"),
        (r"Mówiłeś,\Nz wszystkich ludzi", r"Mówiłeś,\Nze wszystkich ludzi"),
        ("z „czegoś” sprawę", "z „czegoś” sprawę"),
        ("z schodów, z schroniska", "ze schodów, ze schroniska"),
        (r"{\i1}z strachu{\i0} „w włoskiej”", r"{\i1}ze strachu{\i0} „w włoskiej”"),
        (r"{\p1}m 0 0 l 10 10 w wtorek{\p0}", r"{\p1}m 0 0 l 10 10 w wtorek{\p0}"),
    ]
    for src, exp in cases:
        out = sanitize_polish_preposition_vocalization(src)
        assert out == exp, f"{src!r} -> {out!r} != {exp!r}"
        assert sanitize_polish_preposition_vocalization(out) == out

    # Phase 7 ordering: DOM-6a runs BEFORE Step 7 line-wrapping so vocalization fires on Pass 1 (not deferred to Pass 2)
    import pysubs2
    from avt_linter import EpisodeQualityGate
    gate = EpisodeQualityGate()
    long_line = (
        r"Reporter z tygodnika ogłosił wiadomość o nowej premierze\N"
        r"w wielkiej sali koncertowej miasta. Gość nie był związany z wszystkimi\N"
        r"wydarzeniami ani z show-biznesem, po czym zniknął."
    )
    ev1 = pysubs2.SSAEvent(start=0, end=4000, style="Main", name="", text=long_line)
    fixes1 = []
    gate._run_phase_7_hygiene(ev1, 0, fixes1, is_sign=False, enforce_line_split=False, report_cps_fixes=False, text_before=long_line, strict_positive_domain=True)
    assert any("Wokalizacja Przyimków PWN" in fx for fx in fixes1)
    assert "ze wszystkimi" in ev1.text
    assert "ze show-biznesem" not in ev1.text
    assert "z show-biznesem" in ev1.text or r"z\Nshow-biznesem" in ev1.text
    ev2 = pysubs2.SSAEvent(start=0, end=4000, style="Main", name="", text=ev1.text)
    fixes2 = []
    gate._run_phase_7_hygiene(ev2, 0, fixes2, is_sign=False, enforce_line_split=False, report_cps_fixes=False, text_before=ev1.text, strict_positive_domain=True)
    assert not any("Wokalizacja Przyimków PWN" in fx for fx in fixes2)

    # Orphan pipe removal on sign split (including 3-chunk idempotence & tag-bridged pipes)
    s_out = split_subtitle_syntactically(r"{\an8}Długi tytuł rozdziału pierwszego | Część druga", max_line_len=38, is_ass=True, is_sign=True)
    assert r"\N|" not in s_out and r"|\N" not in s_out and r"\N" in s_out
    assert split_subtitle_syntactically(s_out, max_line_len=38, is_ass=True, is_sign=True) == s_out

    s_3ch = split_subtitle_syntactically(r"{\an4\pos(-100,200)}Tytuł Pierwszy | Podtytuł Drugi | Część Trzecia", max_line_len=38, is_ass=True, is_sign=True)
    assert split_subtitle_syntactically(s_3ch, max_line_len=38, is_ass=True, is_sign=True) == s_3ch

    s_tag = split_subtitle_syntactically(r"{\i1}Pierwsza\N{\i0}| Druga", max_line_len=38, is_ass=True, is_sign=True)
    assert "|" not in s_tag
    assert split_subtitle_syntactically(s_tag, max_line_len=38, is_ass=True, is_sign=True) == s_tag

    # Hard CPL <= 42 rebalance
    rb = _hard_rebalance_two_lines_cpl42(r"Bardzo długo czekałem na ciebie przy tym wielkim moście,\Nwięc wracajmy już!")
    p = rb.split(r"\N")
    assert len(p) == 2 and max(len(p[0]), len(p[1])) <= 42
    assert _hard_rebalance_two_lines_cpl42(rb) == rb

    # Verifier injects CPL barrier directive
    dv = ver.DialogueVerifier(client=None, model="gemini-4-hydrogen")
    pr = dv.verify_batch(
        batch_items=[
            {
                "id": 1,
                "en": "A very long line.",
                "pl": "To jest zdecydowanie zbyt długa linia dialogowa przekraczająca czterdzieści dwa znaki",
            }
        ],
        return_prompt=True,
    )
    assert "BARIERA CPL (<= 42" in pr


@pytest.mark.unit
def test_15_1_dom7_qa_backward_binding_and_hermetic_bible_lock():
    import series_memory as sm
    import scene_discourse as sd

    # 1. Hermetic CharacterRegistryDict.__setitem__
    cr = sm.CharacterRegistryDict({"Verola": {"gender": "FEMALE", "has_verified_gender": True, "priority": "P0"}})
    for bad_k in ("OP Lyrics", "ED Lyrics", "NA", "Narrator", "EPTITLE", "Text", "Sign", "Credits", "Staff", "SFX"):
        cr[bad_k] = {"gender": "UNKNOWN"}
        assert bad_k not in cr
    cr["Verloa"] = {"gender": "UNKNOWN", "priority": "P1"}
    assert "Verloa" not in cr

    # 2. _sanitize_loaded_bible_in_ram final sweep removes non-persons and 1-edit P0 typos
    sb = sm.SeriesBible(slug="dom7_synth", db_path=":memory:")
    sb.data["characters"] = sm.CharacterRegistryDict({
        "Verola": {"gender": "FEMALE", "has_verified_gender": True, "priority": "P0"},
        "Verloa": {"gender": "UNKNOWN", "priority": "P1", "has_verified_gender": False},
        "OP Lyrics": {"gender": "UNKNOWN"},
    })
    sb._sanitize_loaded_bible_in_ram()
    assert "Verola" in sb.data["characters"]
    assert "Verloa" not in sb.data["characters"]
    assert "OP Lyrics" not in sb.data["characters"]

    # 3. Q&A backward-binding across 2200 ms pause + preceding 600 ms turn
    sb_qa = sm.SeriesBible(slug="dom7_qa", db_path=":memory:")
    sb_qa.data["characters"]["SpeakerA"] = {"gender": "MALE", "has_verified_gender": True, "priority": "P0"}
    sb_qa.data["characters"]["SpeakerB"] = {"gender": "FEMALE", "has_verified_gender": True, "priority": "P0"}
    e0 = SimpleNamespace(name="SpeakerA", text="Are you sure?", start=1000, end=1800, style="Default")
    e1 = SimpleNamespace(name="SpeakerA", text="Do you really mean it?", start=2400, end=3200, style="Default")
    e2 = SimpleNamespace(name="SpeakerB", text="Yes, I am certain.", start=5400, end=6200, style="Default")
    t0, t1, t2 = sd.SpeakerTurn(speaker="SpeakerA", events=[e0]), sd.SpeakerTurn(speaker="SpeakerA", events=[e1]), sd.SpeakerTurn(speaker="SpeakerB", events=[e2])
    sd.resolve_all_speaker_turns([t0, t1, t2], series_bible=sb_qa)
    assert t1.target_speaker == "SpeakerB" and t1.target_gender == "FEMALE" and t1.target_confidence == 0.90
    assert t0.target_speaker == "SpeakerB" and t0.target_gender == "FEMALE" and t0.target_confidence == 0.90
    # Never overrides vocative_lock
    e_lock = SimpleNamespace(name="SpeakerA", text="Do you know?", start=1000, end=1800, style="Default")
    e_rep = SimpleNamespace(name="SpeakerB", text="Yes.", start=3000, end=3500, style="Default")
    tl = sd.SpeakerTurn(speaker="SpeakerA", events=[e_lock], target_speaker="SpeakerA", target_gender="MALE", target_confidence=0.98, vocative_lock=True)
    tr_r = sd.SpeakerTurn(speaker="SpeakerB", events=[e_rep])
    sd.resolve_all_speaker_turns([tl, tr_r], series_bible=sb_qa)
    assert tl.target_speaker == "SpeakerA" and tl.target_confidence == 0.98

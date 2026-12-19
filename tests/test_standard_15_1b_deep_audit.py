# -*- coding: utf-8 -*-
"""
Standard 15.1b (FIX-1..FIX-8) regression test suite (100% Z1-pure, 0.00 PLN).
Verifies every root-cause fix across F1->F2 boundaries, RAM Bible self-healing,
Whisper register word boundaries, FIXED_REPLACEMENTS, toponym/ablative/apostrophe
mutators, dash idempotence, and sign tag preservation.
"""
import re
from types import SimpleNamespace

import pytest


@pytest.mark.unit
def test_15_1b_fix1_cpl_barrier_and_overtruncation_guard():
    import verifier as ver

    dv = ver.DialogueVerifier(client=None, model="gemini-4-hydrogen")

    # 1. Single-line draft <= 78 chars must NOT trigger BARIERA CPL panic
    pr_single_ok = dv.verify_batch(
        batch_items=[
            {
                "id": 1,
                "en": "I promised I would bring the message back before nightfall.",
                "pl": "Obiecałem, że przyniosę wiadomość z powrotem przed zmrokiem.",  # 60 chars, 1 line
                "duration_s": 4.5,
            }
        ],
        return_prompt=True,
    )
    assert "BARIERA CPL" not in pr_single_ok

    # 2. Single-line draft > 78 chars MUST trigger shortening directive <= 76 chars
    pr_single_long = dv.verify_batch(
        batch_items=[
            {
                "id": 2,
                "en": "A very long explanation that truly exceeds two subtitle lines.",
                "pl": "To jest bardzo długie wyjaśnienie, które naprawdę przekracza pojemność dwóch pełnych wierszy napisów.",
                "duration_s": 4.0,
            }
        ],
        return_prompt=True,
    )
    assert "BARIERA CPL" in pr_single_long
    assert "skróć całość do <= 76 znaków" in pr_single_long

    # 3. Multi-line draft <= 78 total with one line > 42 MUST trigger re-wrap, not destructive cut
    pr_multi_wrap = dv.verify_batch(
        batch_items=[
            {
                "id": 3,
                "en": "Wait here until the rain stops falling.",
                "pl": r"Poczekaj tutaj cierpliwie, aż w końcu ten deszcz\Nprzestanie padać.",
                "duration_s": 4.0,
            }
        ],
        return_prompt=True,
    )
    assert "BARIERA CPL" in pr_multi_wrap
    assert "przełam wiersze" in pr_multi_wrap

    # 4. Over-truncation guard keeps F1 when F2 drops > 38% chars AND finite verb at comfortable timing
    f1 = "Powiedziałam mu całą prawdę, ale nie uwierzył w moje słowa."
    f2_cut = "Prawda."
    assert (
        ver._guard_phase2_regressions(
            f1_pl=f1,
            refined_pl=f2_cut,
            source_en="I told him the whole truth, but he didn't believe my words.",
            duration_s=4.5,
            calque_score=0.0,
            is_blind_draft=False,
        )
        == f1
    )
    # Normal concise polish edit keeping finite verb is accepted
    f2_ok = "Powiedziałam prawdę, ale mi nie uwierzył."
    assert (
        ver._guard_phase2_regressions(
            f1_pl=f1,
            refined_pl=f2_ok,
            source_en="I told him the whole truth, but he didn't believe my words.",
            duration_s=4.5,
            calque_score=0.0,
            is_blind_draft=False,
        )
        == f2_ok
    )


@pytest.mark.unit
def test_15_1b_fix2_formal_tv_drift_loop_and_flexible_slash():
    import translator as tr
    import verifier as ver

    # 1. Mixed slash starting with 'ty / ...' is flexible even with legacy [reżim: FORMALNY]
    assert (
        tr._extract_tv_directive_from_desc("Zwrot: 'ty / pani (formalny dystans)' [reżim: FORMALNY]")
        is None
    )
    assert (
        tr._extract_tv_directive_from_desc("Zwrot: 'na ty / pani' [reżim: FORMALNY]")
        is None
    )
    # Pure formal regime remains formal
    assert str(
        tr._extract_tv_directive_from_desc("Zwrot: 'pani' [reżim: FORMALNY]") or ""
    ).startswith("pan/pani")

    # 2. F2 risk scorer injects explicit corrective note for both dworski and pan/pani
    it_court = {
        "en": "This is none of your business.",
        "pl": "To nie twoja sprawa.",
        "tv_directive": "dworski (Wasza Wysokość)",
        "notes": "",
    }
    sc_c, crit_c, r_c = tr.MultimodalTranslator._score_phase2_editorial_risk_detailed(it_court)
    assert sc_c >= 120 and crit_c and "tv_register_drift:+120" in r_c
    assert "Korekta rejestru dworskiego T-V" in it_court["notes"]

    it_form = {
        "en": "Are you okay?",
        "pl": "Nic ci nie jest?",
        "tv_directive": "pan/pani (pani)",
        "notes": "",
    }
    sc_f, crit_f, r_f = tr.MultimodalTranslator._score_phase2_editorial_risk_detailed(it_form)
    assert sc_f >= 120 and crit_f and "tv_register_drift:+120" in r_f
    assert "Korekta rejestru formalnego T-V" in it_form["notes"]

    # 3. verify_batch suppresses conflicting "2. os. lp. żeńska: -łaś" when formal/courtly T-V is active
    dv = ver.DialogueVerifier(client=None, model="gemini-4-hydrogen")
    pr_court = dv.verify_batch(
        batch_items=[
            {
                "id": 1,
                "en": "Are you okay?",
                "pl": "Nic ci nie jest?",
                "addressee": "kobieta",
                "tv_directive": "dworski (Wasza Wysokość)",
                "notes": it_court["notes"],
            }
        ],
        return_prompt=True,
    )
    assert "forma formalna/dworska dla kobiety" in pr_court
    assert "2. os. lp. żeńska: -łaś, jesteś pewna" not in pr_court

    # 4. _guard_phase2_regressions blocks F2 degrading formal/courtly F1 into informal 'ty'
    assert (
        ver._guard_phase2_regressions(
            f1_pl="Nic pani nie jest?",
            refined_pl="Nic ci nie jest?",
            source_en="Are you okay?",
            tv_directive="pan/pani (pani)",
        )
        == "Nic pani nie jest?"
    )


@pytest.mark.unit
def test_15_1b_fix3_whisper_word_boundaries():
    import translator as tr

    # Substrings inside unrelated words must NOT trigger registers
    assert tr.detect_japanese_pragmatic_register("御門の館 [mikadono yakata]") is None
    assert tr.detect_japanese_pragmatic_register("神殿の奥 [shinden no oku]") is None
    assert tr.detect_japanese_pragmatic_register("宮殿の中 [kyuuden no naka]") is None
    assert tr.detect_japanese_pragmatic_register("おやつを食べる [oyatsu wo taberu]") is None
    assert tr.detect_japanese_pragmatic_register("もらった [moratta]") is None
    assert tr.detect_japanese_pragmatic_register("かもし [kamoshi]") is None
    assert tr.detect_japanese_pragmatic_register("問題ない [issue]") is None

    # Genuine standalone markers MUST still trigger
    assert "Feudalny" in (tr.detect_japanese_pragmatic_register("領主殿 [ryoushu dono]") or "")
    assert "Młodzieżowy" in (tr.detect_japanese_pragmatic_register("了解っす！ [ryoukai-ssu!]") or "")
    assert "północny" in (tr.detect_japanese_pragmatic_register("おらは行く [ora wa iku]") or "")


@pytest.mark.unit
def test_15_1b_fix4_and_fix7b_ram_bible_and_ea_declension():
    import series_memory as sm

    # 1. New technical non-person labels blocked
    for lbl in ("Name", "Speaker", "Actor", "Character", "Voice", "Unknown", "Default", "Comment", "Note", "Notes", "OP", "ED", "Dialogue"):
        assert sm.is_technical_non_person_label(lbl) is True

    # 2. RAM Bible self-healing: legacy-P0 1-edit typo dup, degraded declensions, untranslated EN title lock
    sb = sm.SeriesBible(slug="fix4_synth", db_path=":memory:")
    sb.data["characters"] = sm.CharacterRegistryDict({
        "Wei Qing": {
            "gender": "MALE",
            "has_verified_gender": True,
            "priority": "P0",
            "aliases": ["Wei Qing", "Qing"],
            "description": "Główny strateg dworu",
        },
        "WIEI QING": {
            "gender": "MALE",
            "has_verified_gender": False,
            "priority": "P0",
            "aliases": [],
            "description": "Postać",
        },
        "Liu Gaojun": {
            "gender": "MALE",
            "has_verified_gender": True,
            "priority": "P0",
            "aliases": ["Liu Gaojun", "Gaojun"],
            "description": "Cesarz wschodniego królestwa",
        },
        "GOAJUN": {
            "gender": "MALE",
            "has_verified_gender": True,
            "priority": "P0",
            "aliases": ["GOAJUN"],
            "description": "Postać",
        },
        "Name": {"gender": "UNKNOWN"},
    })
    sb.data["declensions"] = {
        "Wei Qing": {"M": "Wei Qing", "D": "Weia Qinga", "C": "Weiowi Qingowi", "B": "Weia Qinga", "N": "Weiem Qingiem", "Ms": "Weiu Qingu", "W": "Weiu Qingu", "gender": "MALE"},
        "KANG LAN": {"M": "KANG LAN", "D": "KANGa LANa", "C": "KANGowi LANowi", "B": "KANGa LANa", "N": "KANGiem LANem", "Ms": "KANGu LANu", "W": "KANGu LANu", "gender": "MALE"},
        "Third Consort": {"M": "Third Consort", "D": "Thirda Consorta", "C": "Thirdowi Consortowi", "B": "Thirda Consorta", "N": "Thirdem Consortem", "Ms": "Thirdzie Consorcie", "W": "Thirdzie Consorcie", "gender": "FEMALE"},
    }
    sb.data["locked_glossary"] = {
        "Lady Mira": "lady Mira",
        "Sir Aldric": "Sir Aldric",
        "Miss Vera": "Miss Vera",
        "Moon Blade": "Ostrze Księżyca",
    }
    sb._sanitize_loaded_bible_in_ram()
    assert "Name" not in sb.data["characters"]
    assert "WIEI QING" not in sb.data["characters"]
    assert "GOAJUN" not in sb.data["characters"]
    assert "Wei Qing" in sb.data["characters"]
    assert "Liu Gaojun" in sb.data["characters"]
    assert sb.data["declensions"]["Wei Qing"]["D"] == "Wei Qinga"
    assert sb.data["declensions"]["KANG LAN"]["D"] == "Kang Lana"
    assert sb.data["declensions"]["Third Consort"]["D"] == "Third Consort"
    assert "Lady Mira" not in sb.data["locked_glossary"]
    assert "Sir Aldric" not in sb.data["locked_glossary"]
    assert "Miss Vera" not in sb.data["locked_glossary"]
    assert sb.data["locked_glossary"]["Moon Blade"] == "Ostrze Księżyca"

    # 3. FIX-7b: Female East Asian 2-word surname invariant + short <=2 -a trailing token
    f_ea = sm.generate_polish_name_declension("Xia Qing", "FEMALE")
    assert f_ea["D"] == "Xia Qing"
    f_short = sm.generate_polish_name_declension("Xin Ya", "FEMALE")
    assert f_short["D"] == "Xin Ya"
    m_short = sm.generate_polish_name_declension("Xin Ya", "MALE")
    assert m_short["D"] == "Xin Ya"

    # 4. FIX-7b: is_polish_adjective rejects capitalized foreign names on -rna/-ista/short -ski
    for foreign in ("Cherna", "Ferna", "Karna", "Seriarna", "Akirna", "Artista", "Telecronista", "Taski"):
        assert sm.is_polish_adjective(foreign) is False, f"{foreign} should be False"
    # Native Polish adjectives remain True
    for native in ("Czarny", "Biała", "Złoty", "Krucza", "Nowy", "Boski", "Czysta", "Pokorna"):
        assert sm.is_polish_adjective(native) is True, f"{native} should be True"


@pytest.mark.unit
def test_15_1b_fix5_fixed_replacements_guards():
    import avt_linter as al

    def run_fx(s: str) -> str:
        out = s
        for pat, repl, *_ in al.AVTLinter.FIXED_REPLACEMENTS:
            out = re.sub(pat, repl, out)
        return out

    cases = [
        ("Wróciłeś do domu.", "Wróciłeś do domu."),
        ("Wróciłem do domu.", "Wróciłem!"),
        (r"Wróciłem do domu\Ni usiadłem.", r"Wróciłem do domu\Ni usiadłem."),
        ("Teraz ja przejmuję stery.", "Teraz ja mówię."),
        ("Przejmuję stery.", "Teraz ja mówię."),
        ("»ja« to", "»ja« to"),
        ("„ dobrze”", "„dobrze”"),
        ("Tutaj masz rację.", "Tutaj masz rację."),
        ("Tutaj masz prawo.", "Tutaj masz prawo."),
        ("Tutaj masz pewność.", "Tutaj masz pewność."),
        ("Tutaj masz menu.", "Trzymaj menu."),
    ]
    for src, exp in cases:
        got = run_fx(src)
        assert got == exp, f"{src!r} -> {got!r} != {exp!r}"
        assert run_fx(got) == got


@pytest.mark.unit
def test_15_1b_fix6_toponyms_ablative_and_apostrophes():
    import series_memory as sm
    import avt_linter as al

    safe_top = [
        "Wystarczy sojusz Krainy z Haidenem.",
        "Może sprawdzimy to z artefaktem kogoś innego?",
        r"Gdyby tamta dziewczyna z\NZabójcą Bohaterów cię nie powstrzymała,",
        r"Festiwal ma też zacieśnić\Nrelacje z Arnoldem,",
        "Masz problemy ze Strikerem, prawda?",
        r"Dziewczyna ze Szkarłatną\NRękawicą zwaną Kres!",
        "Zajmę się tym razem z Olivierem!",
        "Wyszła z towarzyszką.",
        r"Kazano mi was nie ranić,\Nzwłaszcza chłopaka z Pieczęcią,",
        "Stań się jednością ze Strikerem!",
    ]
    for s in safe_top:
        assert sm.sanitize_toponymic_origin_and_companionship(s) == s

    safe_abl = [
        "Pewnie dobrze ci z Partnerem jako towarzyszem,",
        r"Nie ma sensu wracać z Eliksirem.",
        r"Uciekła z Holendrem o imieniu Franz,",
        r"Ludzie z Błogosławieństwem Złoczyńcy",
        "Nie zdołają uciec ze Stołem!",
    ]
    for s in safe_abl:
        out, _ = al.strip_false_ablative_instrumental(s)
        assert out == s
    out_topo, _ = al.strip_false_ablative_instrumental(r"Ale ci z Seitzem\Nokazali się cieńscy, co?")
    assert "z Seitz" in out_topo and "Seitzem" not in out_topo

    ap_cases = [
        ("A co z Wan Sui'em?", "A co z Wan Suiem?"),
        ("Jestem ojcem Wan Xui'a.", "Jestem ojcem Wan Xuia."),
        ("Toujou'ego", "Toujou'ego"),
        ("Tokushirou'a", "Tokushirou'a"),
        ("Genau'a", "Genau'a"),
        ("naszego Unite'a!", "naszego Unite'a!"),
        ("Antoine'a", "Antoine'a"),
        ("Guitane'a", "Guitane'a"),
        ("od Vasmarque'a.", "od Vasmarque'a."),
        ("u Jiji'ego.", "u Jijiego."),
        ("pomocy Tsai'a", "pomocy Tsaia"),
        ("Yui'ego", "Yuiego"),
        ("Raji'ego", "Rajiego"),
        ("Yukkii'ego", "Yukkiego"),
        ("Shuji'ego", "Shujiego"),
        ("Doumeki'ego", "Doumekiego"),
        ("Watanuki'ego", "Watanukiego"),
        ("Kei'a", "Keia"),
    ]
    for src, exp in ap_cases:
        out = sm.clean_fake_name_apostrophes(src)
        assert out == exp, f"{src!r} -> {out!r} != {exp!r}"
        assert sm.clean_fake_name_apostrophes(out) == out


@pytest.mark.unit
def test_15_1b_fix7a_and_fix8_dashes_empty_braces_and_sign_tags():
    import translator as tr
    import avt_linter as al

    # FIX-7a: Multiple leading dashes stripped in 1 pass (100% idempotent)
    for src, exp in [
        ("--spełnia te wymagania.", "spełnia te wymagania."),
        ("--Co ?", "Co ?"),
        ("---Start", "Start"),
    ]:
        out1 = tr.clean_orphaned_dialogue_dashes(src)
        out2 = tr.clean_orphaned_dialogue_dashes(out1)
        assert out1 == exp and out2 == out1

    # FIX-8a: Empty '{}' blocks stripped in sanitize_sub_text and prior to paren stripping
    raw_empty = r"{}{\pos(100,200)}(Napis ekranowy)"
    cleaned_empty = tr.sanitize_sub_text(raw_empty, is_ass=True, preserve_ass_tags=True)
    assert "{}" not in cleaned_empty
    stripped_sign = tr._strip_spurious_positioned_sign_parens(cleaned_empty, "Sign text", r"{\pos(100,200)}")
    assert "{}" not in stripped_sign and stripped_sign == r"{\pos(100,200)}Napis ekranowy"

    # FIX-8b: Conflicting spatial \pos tags across adjacent override blocks preserved on signs
    dual_pos = r"{\blur2\pos(100,200)}{\pos(300,400)\an5}Tytuł"
    n1 = al.EpisodeQualityGate.normalize_ass_tags_and_sign_layout(dual_pos, is_sign=True)
    n2 = al.EpisodeQualityGate.normalize_ass_tags_and_sign_layout(n1, is_sign=True)
    assert r"\pos(100,200)" in n1 and r"\pos(300,400)" in n1 and n1 == n2

    # Unbalanced '{...{' and dangling trailing '{' repaired cleanly
    unbal = r"{\blur1\fnSans{\fs40\pos(10,20)}Tekst{"
    u1 = al.EpisodeQualityGate.normalize_ass_tags_and_sign_layout(unbal, is_sign=True)
    u2 = al.EpisodeQualityGate.normalize_ass_tags_and_sign_layout(u1, is_sign=True)
    assert u1.count("{") == u1.count("}") and u1 == u2

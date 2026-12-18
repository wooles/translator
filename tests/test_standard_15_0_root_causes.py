# -*- coding: utf-8 -*-
"""
Standard 15.0 (Phase U: U-1..U-8) full-domain regression test suite.
100% Z1-pure (zero anime/character literals), 0.00 PLN (strictly offline, zero HTTP/LLM calls).
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
import sys
import threading
from types import SimpleNamespace

import pysubs2
import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
TOOLS_DIR = REPO_ROOT / "tools"
for _p in (str(REPO_ROOT), str(TOOLS_DIR)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import avt_linter
import corpus_telemetry_probes as ctp
import metadata as md
import scene_discourse as sd
import series_memory as sm
import style_matrix
import translator as tr
import verifier


def _make_inmem_bible() -> sm.SeriesBible:
    b = sm.SeriesBible.__new__(sm.SeriesBible)
    b.series_title = "SynthStandard15"
    b.bible_path = Path("SynthStandard15_inmem_bible.json")
    b._lock = threading.RLock()
    b.save = lambda *a, **kw: None
    b.data = {
        "anime_title": "SynthStandard15",
        "characters": {
            "HeroAlpha": {
                "name": "HeroAlpha",
                "gender": "MALE",
                "grammatical_gender": "MASCULINE",
                "priority": "P0",
                "confidence": 1.0,
                "has_verified_gender": True,
                "aliases": ["HeroAlpha", "AliasAlpha"],
                "description": "Główny bohater",
                "entity_category": "ANTHROPONYM",
            },
            "HeroineBeta": {
                "name": "HeroineBeta",
                "gender": "FEMALE",
                "grammatical_gender": "FEMININE",
                "priority": "P0",
                "confidence": 1.0,
                "has_verified_gender": True,
                "aliases": ["HeroineBeta", "Beta"],
                "description": "Bohaterka",
                "entity_category": "ANTHROPONYM",
            },
            "LeaderGamma": {
                "name": "LeaderGamma",
                "gender": "MALE",
                "grammatical_gender": "MASCULINE",
                "priority": "P0",
                "confidence": 1.0,
                "has_verified_gender": True,
                "aliases": ["LeaderGamma"],
                "description": "Dowódca",
                "entity_category": "ANTHROPONYM",
            },
            "PartnerDelta": {
                "name": "PartnerDelta",
                "gender": "FEMALE",
                "grammatical_gender": "FEMININE",
                "priority": "P0",
                "confidence": 1.0,
                "has_verified_gender": True,
                "aliases": ["PartnerDelta", "Delta"],
                "description": "Towarzyszka",
                "entity_category": "ANTHROPONYM",
            },
            "GuardEcho": {
                "name": "GuardEcho",
                "gender": "MALE",
                "grammatical_gender": "MASCULINE",
                "priority": "P0",
                "confidence": 1.0,
                "has_verified_gender": True,
                "aliases": ["GuardEcho"],
                "description": "Strażnik",
                "entity_category": "ANTHROPONYM",
            },
            "ElderZeta": {
                "name": "ElderZeta",
                "gender": "MALE",
                "grammatical_gender": "MASCULINE",
                "priority": "P0",
                "confidence": 1.0,
                "has_verified_gender": True,
                "aliases": ["ElderZeta"],
                "description": "Mentor",
                "entity_category": "ANTHROPONYM",
            },
            "LordKappa": {
                "name": "LordKappa",
                "gender": "MALE",
                "grammatical_gender": "MASCULINE",
                "priority": "P0",
                "confidence": 1.0,
                "has_verified_gender": True,
                "aliases": ["LordKappa"],
                "description": "Arystokrata",
                "entity_category": "ANTHROPONYM",
            },
            "HeroAlpha & HeroineBeta": {
                "name": "HeroAlpha & HeroineBeta",
                "gender": "UNKNOWN",
                "priority": "P2",
                "confidence": 0.5,
                "has_verified_gender": False,
                "aliases": ["HeroAlpha & HeroineBeta"],
                "description": "Rola zbiorowa",
                "entity_category": "ANTHROPONYM",
            },
        },
        "relations": {
            "LeaderGamma -> PartnerDelta": "Zwrot: 'Pani Delto' (przełożony -> podwładna) [reżim: FORMALNY]",
            "LeaderGamma -> HeroAlpha": "Zwrot: 'HeroAlpha / panie HeroAlpha' (partnerzy) [reżim: POUFNY]",
        },
        "declensions": {},
        "hypocorisms": {},
    }
    b._actor_aliases_index = {
        "heroalpha": "HeroAlpha",
        "aliasalpha": "HeroAlpha",
        "heroinebeta": "HeroineBeta",
        "beta": "HeroineBeta",
        "leadergamma": "LeaderGamma",
        "partnerdelta": "PartnerDelta",
        "delta": "PartnerDelta",
        "guardecho": "GuardEcho",
        "elderzeta": "ElderZeta",
        "lordkappa": "LordKappa",
    }
    return b


@pytest.mark.unit
def test_15_0_u1_self_target_alias_guard_and_dual_block():
    bible = _make_inmem_bible()
    # Speaker using alias must never self-target canonical name or dual collective entry
    assert sd._detect_event_vocative("HeroAlpha, calm down.", series_bible=bible, current_speaker="AliasAlpha") == (None, None)
    assert sd._detect_event_vocative("AliasAlpha, focus!", series_bible=bible, current_speaker="HeroAlpha") == (None, None)
    assert sd._detect_event_vocative("Yeah! I'm HeroAlpha!", series_bible=bible, current_speaker="HeroAlpha") == (None, None)

    subs = pysubs2.SSAFile()
    subs.events = [
        pysubs2.SSAEvent(start=1000, end=2500, style="Default", name="AliasAlpha", text="HeroAlpha, stay alert!"),
        pysubs2.SSAEvent(start=2600, end=4000, style="Default", name="HeroAlpha", text="Yeah! I'm HeroAlpha!"),
    ]
    sd.process_scene_discourse(subs, series_bible=bible)
    for ev in subs.events:
        tgt = getattr(ev, "target_speaker", None)
        if tgt:
            assert not sd._is_same_character(ev.name, tgt, series_bible=bible)


@pytest.mark.unit
def test_15_0_u1_jp_honorific_vocatives_and_en_titles():
    bible = _make_inmem_bible()
    cases = [
        ("Therefore, HeroAlpha-kun, what's your answer?", "HeroAlpha", "MALE"),
        ("HeroineBeta-san, you're right.", "HeroineBeta", "FEMALE"),
        ("Thank you, PartnerDelta-chan.", "PartnerDelta", "FEMALE"),
        ("LeaderGamma-sama, please wait!", "LeaderGamma", "MALE"),
        ("GuardEcho-senpai, listen closely.", "GuardEcho", "MALE"),
        ("ElderZeta-sensei, is that true?", "ElderZeta", "MALE"),
        ("LordKappa-dono, forgive me.", "LordKappa", "MALE"),
        ("HeroAlpha-kun. I'd like your opinion.", "HeroAlpha", "MALE"),
    ]
    for text, exp_n, exp_g in cases:
        got_n, got_g = sd._detect_event_vocative(text, series_bible=bible, current_speaker="SpeakerOmega")
        assert (got_n, got_g) == (exp_n, exp_g), f"Failed for {text!r}: got {(got_n, got_g)}"

    # Strict English vocative titles vs 3rd-person mentions
    assert sd._detect_event_vocative("Yes, sir!", series_bible=None, current_speaker="SpeakerOmega")[1] == "MALE"
    assert sd._detect_event_vocative("Thank you, ma'am.", series_bible=None, current_speaker="SpeakerOmega")[1] == "FEMALE"
    assert sd._detect_event_vocative("As you wish, my lady.", series_bible=None, current_speaker="SpeakerOmega")[1] == "FEMALE"
    assert sd._detect_event_vocative("Your orders, my lord?", series_bible=None, current_speaker="SpeakerOmega")[1] == "MALE"
    assert sd._detect_event_vocative("The sir who spoke earlier left.", series_bible=None, current_speaker="SpeakerOmega") == (None, None)
    assert sd._detect_event_vocative("My lord requested more troops.", series_bible=None, current_speaker="SpeakerOmega") == (None, None)


@pytest.mark.unit
def test_15_0_u1_strict_third_person_syntactic_filter():
    bible = _make_inmem_bible()
    third_person_lines = [
        "LeaderGamma requested our immediate assistance.",
        "Prepare supplies for HeroAlpha and HeroineBeta.",
        "I've steeled myself for this, like I promised PartnerDelta I would.",
        "Wait, HeroineBeta wasn't with you?",
        "Who is that boy GuardEcho?",
        "The one you were wondering about, ElderZeta.",
        "You and HeroAlpha should stay behind.",
        "Give GuardEcho the order immediately.",
        "Tell PartnerDelta that we arrived.",
        "Also, don't forget what that token means.",
    ]
    for line in third_person_lines:
        got = sd._detect_event_vocative(line, series_bible=bible, current_speaker="SpeakerOmega")
        assert got == (None, None), f"3rd-person line falsely matched vocative {got}: {line!r}"


@pytest.mark.unit
def test_15_0_u2_subturn_vocative_pivot_split_and_continuation():
    bible = _make_inmem_bible()
    subs = pysubs2.SSAFile()
    subs.events = [
        pysubs2.SSAEvent(start=1000, end=2500, style="Default", name="PartnerDelta", text="Are the preparations complete?"),
        pysubs2.SSAEvent(start=2700, end=4200, style="Default", name="LeaderGamma", text="The council approved the mission."),
        pysubs2.SSAEvent(start=4300, end=5800, style="Default", name="LeaderGamma", text="We will deploy at dawn."),
        pysubs2.SSAEvent(start=6000, end=7300, style="Default", name="LeaderGamma", text="Therefore, HeroAlpha-kun,"),
        pysubs2.SSAEvent(start=7400, end=8900, style="Default", name="LeaderGamma", text="returning to our discussion from last night..."),
        pysubs2.SSAEvent(start=9000, end=10300, style="Default", name="LeaderGamma", text="What's your answer?"),
        pysubs2.SSAEvent(start=10800, end=12400, style="Default", name="HeroAlpha", text="Well, let's see..."),
        pysubs2.SSAEvent(start=12600, end=14200, style="Default", name="HeroAlpha", text="I've steeled myself, like I promised PartnerDelta I would."),
    ]
    sd.process_scene_discourse(subs, series_bible=bible)

    # Lines 3, 4, 5 must belong to the new SubTurn locked onto HeroAlpha (MALE)
    for idx in (3, 4, 5):
        ev = subs.events[idx]
        assert getattr(ev, "target_speaker", None) == "HeroAlpha"
        assert getattr(ev, "target_gender", None) == "MALE"
        assert bool(getattr(ev, "vocative_lock", False)) is True

    # Line 7 ('like I promised PartnerDelta') must NOT lock onto PartnerDelta
    assert getattr(subs.events[7], "target_speaker", None) != "PartnerDelta"
    assert bool(getattr(subs.events[7], "vocative_lock", False)) is False


@pytest.mark.unit
def test_15_0_u3_bible_p0_heuristic_elimination_and_metadata_guard(tmp_path: Path):
    # 1. Relation-derived unknown name ending in -a must NOT become P0/FEMALE/has_verified_gender=True
    b = _make_inmem_bible()
    b.data["characters"]["HeroineBeta"]["priority"] = "P1"
    b.data["characters"]["HeroineBeta"]["confidence"] = 0.75
    b.data["characters"]["HeroineBeta"]["has_verified_gender"] = False
    b.data["relations"]["HeroAlpha -> MysteryValera"] = "Zwrot: 'MysteryValero' (znajomy)"
    b._sanitize_loaded_bible_in_ram()

    mv = b.data["characters"].get("MysteryValera")
    if mv is not None:
        assert mv.get("priority") != "P0"
        assert not bool(mv.get("has_verified_gender"))
        assert str(mv.get("gender", "")).upper() != "FEMALE"

    # 2. local_series_bible sync must NOT promote P1 -> P0
    b.synchronize_from_metadata_and_profile(
        {
            "source": "local_series_bible",
            "characters": [
                {
                    "name": "HeroineBeta",
                    "gender": "FEMALE",
                    "priority": "P1",
                    "confidence": 0.75,
                    "has_verified_gender": False,
                    "description": "Bohaterka",
                }
            ],
        },
        episode_profile=None,
    )
    hb = b.data["characters"]["HeroineBeta"]
    assert hb.get("priority") == "P1"
    assert bool(hb.get("has_verified_gender")) is False

    # 3. metadata.py word-boundary gender matching does not misfire on substrings ('wishes', 'hero')
    fake_bible_file = tmp_path / "SynthMeta_bible.json"
    fake_bible_file.write_text(
        json.dumps(
            {
                "anime_title": "SynthMeta",
                "characters": {
                    "AmbigChar": {
                        "name": "AmbigChar",
                        "gender": "UNKNOWN",
                        "priority": "P2",
                        "confidence": 0.5,
                        "has_verified_gender": False,
                        "description": "A mysterious figure who wishes to become a hero.",
                    },
                    "SoftChar": {
                        "name": "SoftChar",
                        "gender": "FEMALE",
                        "priority": "P1",
                        "confidence": 0.8,
                        "has_verified_gender": False,
                        "aliases": ["Softie"],
                        "description": "Student",
                    },
                },
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    meta = md._load_metadata_from_local_bible_file(fake_bible_file) if hasattr(md, "_load_metadata_from_local_bible_file") else None
    if meta is not None:
        by_name = {c["name"]: c for c in meta.get("characters", [])}
        assert by_name["AmbigChar"]["gender"] == "UNKNOWN"
        assert by_name["SoftChar"]["priority"] == "P1"
        assert by_name["SoftChar"]["has_verified_gender"] is False


@pytest.mark.unit
def test_15_0_u4_linter_zero_gender_injectors_and_semantic_safety():
    out1, _ = avt_linter.AVTLinter.lint_and_fix_line(
        "Zgodnie z oczekiwaniami, plan zadziałał.",
        strict_positive_domain=False,
    )
    assert "myślałem" not in out1.lower()
    assert "Zgodnie z przewidywaniami" in out1

    out2, _ = avt_linter.AVTLinter.lint_and_fix_line(
        "Nie jest tak, że nie potrafię tego zrobić.",
        strict_positive_domain=False,
    )
    assert "dałbym" not in out2.lower()
    assert "W sumie dam radę" in out2

    out3, _ = avt_linter.AVTLinter.lint_and_fix_line(
        "Ale żenada, poważnie.",
        strict_positive_domain=False,
    )
    assert "marudzisz" not in out3.lower()
    assert "Ale żenada" in out3

    # Full FIXED_REPLACEMENTS scan via S19 logic must report 0 gender injectors
    s19 = ctp.ProbeS19DiscourseTelemetryAudit()
    s19.run_synthetic_and_static_checks([])
    assert s19.linter_gender_injectors == 0, f"Found gender injectors: {s19.linter_injector_examples}"


@pytest.mark.unit
def test_15_0_u5_tv_poufny_regime_slash_and_vocative_guard():
    # 1. [reżim: POUFNY/KOLEŻEŃSKI/NIEFORMALNY] overrides pan/pani heuristics
    desc_poufny = (
        "Zwrot: 'Partner / panie Partner' (Partnerzy, bliska więź) "
        "[MĘŻCZYZNA (Adresat) - W 2. os. lp. 'ty'] [reżim: POUFNY]"
    )
    res_p = tr._extract_tv_directive_from_desc(desc_poufny)
    assert res_p is not None and res_p.startswith("na ty (")

    # 2. Mixed slash alternative without [reżim: FORMALNY] returns None (flexible)
    desc_slash_flex = "Zwrot: 'Alpha / panie Alpha' (współpracownicy)"
    assert tr._extract_tv_directive_from_desc(desc_slash_flex) is None

    # 3. Explicit [reżim: FORMALNY] preserves hard pan/pani
    desc_slash_formal = "Zwrot: 'Alpha / panie Alpha' (podwładny -> przełożony) [reżim: FORMALNY]"
    res_f = tr._extract_tv_directive_from_desc(desc_slash_formal)
    assert res_f is not None and res_f.startswith("pan/pani (")

    # 4. Path-1 vocative guard in _resolve_sticky_tv_directive switches target on explicit named vocative
    bible = _make_inmem_bible()
    dummy = SimpleNamespace(series_bible=bible, character_registry={})
    res_tv = tr.TranslatorEngine._resolve_sticky_tv_directive(
        dummy,
        speaker_name="LeaderGamma",
        target_actor_name="PartnerDelta",
        eff_tgt_conf=0.95,
        clean_en="Therefore, HeroAlpha-kun, what's your answer?",
        batch_events=[],
        curr_pos=0,
    )
    assert res_tv is not None
    tgt_resolved, hint_resolved = res_tv
    assert tgt_resolved == "HeroAlpha"
    assert hint_resolved.startswith("na ty (")


@pytest.mark.unit
def test_15_0_u6_verifier_vocative_lock_vs_hypothesis_framing():
    v = verifier.DialogueVerifier(client=None, model="gemini-4-hydrogen")
    items = [
        {
            "id": 1, "en": "HeroAlpha, did you hear that?", "pl": "HeroAlpha, słyszałeś to?",
            "addressee": "mężczyzna", "vocative_lock": True, "target_confidence": 0.98,
            "duration_s": 2.0,
        },
        {
            "id": 2, "en": "Did you see that?", "pl": "Widziałeś to?",
            "addressee": "mężczyzna", "vocative_lock": False, "target_confidence": 0.92,
            "duration_s": 2.0,
        },
    ]
    prompt = v.verify_batch(items, return_prompt=True)
    assert isinstance(prompt, str)
    assert "Adresat (potwierdzony wołaczem): mężczyzna" in prompt
    assert "(hipoteza dyskursywna — zweryfikuj zgodność z wołaczem w kontekście sąsiednim oraz kadrem i audio przed zmianą formy F1)" in prompt


@pytest.mark.unit
def test_15_0_u7_allcaps_stutter_and_mid_sentence_anti_italics():
    subs = pysubs2.SSAFile()
    stutters = [
        "I... I... I...",
        "F... F... F...",
        "I... I-I-I...",
        "D-D-D-D-D-D-D-D...",
        '"A"... "R"...',
        "K... K... K...",
        "A... I... U... E... O.",
    ]
    for s in stutters:
        subs.events.append(pysubs2.SSAEvent(style="Default", name="HeroAlpha", text=s))
    subs.events.append(pysubs2.SSAEvent(style="Default", name="", text="CHAPTER ONE: THE CITADEL"))

    rep = style_matrix.StyleMatrixReport(subs)
    for i in range(len(stutters)):
        assert rep.event_roles[i] == style_matrix.EventRole.DIALOGUE_BOTTOM, f"Stutter misclassified: {stutters[i]!r}"
    assert rep.event_roles[-1] == style_matrix.EventRole.SIGN_OVERLAY

    # Mid-sentence anti-italics preservation vs outer redundant tag stripping
    assert (
        tr._strip_redundant_italic_tags_for_italic_style(
            r"{\i1}A {\i0}to on{\i1} jest tym jedynym{\i0}",
            r"And {\i0}he's{\i1} the one...",
        )
        == r"A {\i0}to on{\i1} jest tym jedynym"
    )
    assert (
        tr._strip_redundant_italic_tags_for_italic_style(
            r"{\i1}Zwykła myśl wewnętrzna.{\i0}",
            "Normal internal thought.",
        )
        == "Zwykła myśl wewnętrzna."
    )


@pytest.mark.unit
def test_15_0_u8_probe_s19_discourse_telemetry_audit_end_to_end(tmp_path: Path, monkeypatch):
    def _forbid_network(*args, **kwargs):
        raise AssertionError("Network must never be called during offline S19 audit!")

    monkeypatch.setattr(md.ExternalGenderResolver, "resolve_character_gender", staticmethod(_forbid_network))

    # Build synthetic bible + production triple + E:\ corpus entry
    bibles_dir = tmp_path / "bibles"
    bibles_dir.mkdir(parents=True, exist_ok=True)
    bible_path = bibles_dir / "SynthS19_bible.json"
    bible_payload = {
        "anime_title": "SynthS19",
        "characters": {
            "Aurelian": {
                "name": "Aurelian", "gender": "MALE", "grammatical_gender": "MASCULINE",
                "priority": "P0", "confidence": 1.0, "has_verified_gender": True,
                "aliases": ["Aurelian", "Aurel"], "description": "Główny bohater",
                "entity_category": "ANTHROPONYM",
            },
            "Cassian": {
                "name": "Cassian", "gender": "MALE", "grammatical_gender": "MASCULINE",
                "priority": "P0", "confidence": 1.0, "has_verified_gender": True,
                "aliases": ["Cassian"], "description": "Dowódca",
                "entity_category": "ANTHROPONYM",
            },
            "Selena": {
                "name": "Selena", "gender": "FEMALE", "grammatical_gender": "FEMININE",
                "priority": "P0", "confidence": 1.0, "has_verified_gender": True,
                "aliases": ["Selena"], "description": "Towarzyszka",
                "entity_category": "ANTHROPONYM",
            },
        },
        "relations": {
            "Cassian -> Aurelian": "Zwrot: 'Aurelian / panie Aurelianie' (partnerzy) [reżim: POUFNY]",
            "Cassian -> Selena": "Zwrot: 'Pani Seleno' (przełożony -> podwładna) [reżim: FORMALNY]",
        },
        "declensions": {},
        "hypocorisms": {},
    }
    bible_path.write_text(json.dumps(bible_payload, ensure_ascii=False, indent=2), encoding="utf-8")

    prod_dir = tmp_path / "prod" / "SynthS19" / "ep01_synth"
    prod_dir.mkdir(parents=True, exist_ok=True)
    en_subs = pysubs2.SSAFile()
    en_subs.events = [
        pysubs2.SSAEvent(start=1000, end=2500, style="Default", name="Selena", text="Are you ready?"),
        pysubs2.SSAEvent(start=2700, end=4200, style="Default", name="Cassian", text="The council approved it."),
        pysubs2.SSAEvent(start=4400, end=5800, style="Default", name="Cassian", text="Therefore, Aurelian-kun,"),
        pysubs2.SSAEvent(start=5900, end=7400, style="Default", name="Cassian", text="what is your answer?"),
        pysubs2.SSAEvent(start=7800, end=9200, style="Default", name="Aurelian", text="I'll keep my word, like I promised Selena."),
    ]
    en_path = prod_dir / "ep01.en.ass"
    pl_path = prod_dir / "ep01.ass"
    en_subs.save(str(en_path))
    en_subs.save(str(pl_path))
    ev_path = prod_dir / "ep01_events.jsonl"
    ev_path.write_text(
        json.dumps({"stage": "cli_init", "payload": {"paths": {"subs_file": str(en_path)}}}) + "\n",
        encoding="utf-8",
    )

    index_path = tmp_path / "corpus_index.jsonl"
    index_path.write_text(
        json.dumps({
            "episode_id": "synth_s19_ep01",
            "series_folder": "SynthS19",
            "ext_pl_path": str(pl_path),
            "ext_en_path": str(en_path),
        }) + "\n",
        encoding="utf-8",
    )

    tracked = [bible_path, en_path, pl_path, ev_path, index_path]
    before_hashes = {p: hashlib.sha256(p.read_bytes()).hexdigest() for p in tracked}

    out_dir = tmp_path / "out"
    rc = ctp.main([
        "--index", str(index_path),
        "--extracted-dir", str(tmp_path / "empty_ext"),
        "--corpus-dir", str(tmp_path / "prod"),
        "--bibles-dir", str(bibles_dir),
        "--out-dir", str(out_dir),
        "--probes", "19",
    ])
    assert rc == 0

    data = json.loads((out_dir / "sondy_9_18_findings.json").read_text(encoding="utf-8"))
    s19 = data["probes"]["S19"]
    assert s19["status"] == "PASS"
    assert s19["self_target_bugs"] == 0
    assert s19["honorific_vocative_misses"] == 0
    assert s19["third_person_false_vocatives"] == 0
    assert s19["unsplit_vocative_pivots"] == 0
    assert s19["poufny_tv_contradictions"] == 0
    assert s19["linter_gender_injectors"] == 0
    assert s19["bible_p0_heuristic_fabrications"] == 0
    assert s19["verified_real_pivots_count"] >= 1
    assert data["summary"]["api_cost_pln"] == 0.0

    md_text = (out_dir / "raport_sond_9_18.md").read_text(encoding="utf-8")
    assert "## S19" in md_text

    # Strict read-only invariant
    for p, h in before_hashes.items():
        assert hashlib.sha256(p.read_bytes()).hexdigest() == h


@pytest.mark.unit
def test_15_0_gemini_helium_resolver_pricing_and_e1_gate(tmp_path: Path):
    from datetime import date
    import audit_e1_gate as e1_gate
    import model_resolver as mr
    import pricing_guard as pg

    # 1. Family recognition & thinking_level compatibility
    assert mr.is_gemini_4_or_hydrogen_model("gemini-4-helium") is True
    assert mr.is_gemini_4_or_hydrogen_model("gemini-helium") is True
    assert mr.is_gemini_4_or_hydrogen_model("models/gemini-4-helium") is True
    assert mr.is_gemini_4_or_hydrogen_model("gemini-4-neon") is True
    assert mr.resolve_best_models(None)["hydrogen"] == "gemini-4-hydrogen"
    assert mr.resolve_best_models(None)["helium"] == "gemini-4-helium"
    th_h = mr.build_thinking_config("gemini-4-hydrogen", 0)
    th_he = mr.build_thinking_config("gemini-4-helium", 0)
    assert str(getattr(th_h, "thinking_level", "")).upper().endswith("LOW")
    assert str(getattr(th_he, "thinking_level", "")).upper().endswith("LOW")

    # 2. resolve_best_models with Helium present vs fallback to Hydrogen
    def _mock_client(model_names: list[str]):
        models = [SimpleNamespace(name=n) for n in model_names]
        return SimpleNamespace(models=SimpleNamespace(list=lambda: models))

    c_with_helium = _mock_client([
        "models/gemini-helium",
        "models/gemini-4-helium",
        "models/gemini-4-hydrogen",
        "models/gemini-3.8-flash",
        "models/gemini-3.5-flash-lite",
        "models/gemini-3.1-pro-preview",
    ])
    res_with = mr.resolve_best_models(c_with_helium)
    assert res_with["helium"] == "gemini-4-helium"
    assert res_with["hydrogen"] == "gemini-4-hydrogen"

    c_no_helium = _mock_client([
        "models/gemini-4-hydrogen",
        "models/gemini-3.8-flash",
        "models/gemini-3.5-flash-lite",
        "models/gemini-3.1-pro-preview",
    ])
    res_fallback = mr.resolve_best_models(c_no_helium)
    assert res_fallback["helium"] == "gemini-4-hydrogen"
    assert res_fallback["hydrogen"] == "gemini-4-hydrogen"

    # 3. PricingGuard: exact $1.50 / $7.50 rate for gemini-4-helium (identical to hydrogen, NOT flash) + ceiling 6.00 PLN
    stats_he = {"model": "gemini-4-helium", "prompt": 1_000_000, "cached": 0, "output": 1_000_000}
    stats_hy = {"model": "gemini-4-hydrogen", "prompt": 1_000_000, "cached": 0, "output": 1_000_000}
    stats_fl = {"model": "gemini-3.8-flash", "prompt": 1_000_000, "cached": 0, "output": 1_000_000}
    bd_he = pg.PricingGuard.calculate_actual_cost_breakdown(stats_he, usd_pln=4.0, as_of_date=date(2026, 12, 18))
    bd_hy = pg.PricingGuard.calculate_actual_cost_breakdown(stats_hy, usd_pln=4.0, as_of_date=date(2026, 12, 18))
    bd_fl = pg.PricingGuard.calculate_actual_cost_breakdown(stats_fl, usd_pln=4.0, as_of_date=date(2026, 12, 18))
    assert bd_he["net_pln"] == bd_hy["net_pln"] == round((1.50 + 7.50) * 4.0, 2)
    assert bd_he["net_pln"] != bd_fl["net_pln"]
    assert pg.PricingGuard.get_cost_governance_ceiling_pln(f1_stats={"model": "gemini-4-helium"}) == 6.00
    assert pg.PricingGuard.estimate_episode_cost_pln("helium", 350) == pg.PricingGuard.estimate_episode_cost_pln("3", 350)

    # Paid cache writes (1.25x) active for gemini-4-helium starting 2027-01-12
    bd_he_2027 = pg.PricingGuard.calculate_actual_cost_breakdown(stats_he, usd_pln=4.0, as_of_date=date(2027, 1, 12))
    assert bd_he_2027["net_pln"] == round((1.50 * 1.25 + 7.50) * 4.0, 2)

    # 4. audit_e1_gate detects RED FLASH_FALLBACK when session initialized on gemini-4-helium drops to flash
    en_subs = pysubs2.SSAFile()
    en_subs.events = [pysubs2.SSAEvent(start=1000, end=3000, style="Default", name="Aurelian", text="Let's go now.")]
    pl_subs = pysubs2.SSAFile()
    pl_subs.events = [pysubs2.SSAEvent(start=1000, end=3000, style="Default", name="Aurelian", text="Chodźmy teraz.")]
    en_p = tmp_path / "ep_he.en.ass"
    pl_p = tmp_path / "ep_he.ass"
    ev_p = tmp_path / "ep_he_events.jsonl"
    en_subs.save(str(en_p))
    pl_subs.save(str(pl_p))
    ev_records = [
        {"stage": "cli_init", "payload": {"paths": {"subs_file": str(en_p)}, "models": {"f1": "gemini-4-helium", "f2": "gemini-4-helium"}}},
        {"stage": "phase1_batch", "payload": {"batch_id": 1, "token_usage": {"model": "gemini-3.8-flash"}}},
    ]
    ev_p.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in ev_records) + "\n", encoding="utf-8")
    e1_res = e1_gate.evaluate_episode_e1(ev_p, pl_p, en_p)
    assert e1_res["status"] == "RED"
    assert any(f.get("code") == "FLASH_FALLBACK" for f in e1_res.get("red_flags", []))


@pytest.mark.unit
def test_15_0a_f2_exception_preserves_f1_translations_zero_loss():
    import re
    from types import SimpleNamespace
    from avt_linter import AVTLinter
    from rules import get_focused_rules_for_batch
    from translator import (
        ContextCacheDiscountError,
        MultimodalTranslator,
        _prepare_long_sign_f2_items,
        _sanitize_items_for_focused_rules,
    )
    from verifier import DialogueVerifier

    # 1. Long sign with duration_s=None after _prepare_long_sign_f2_items must NOT crash get_focused_rules_for_batch
    long_sign_item = {
        "id": 1,
        "orig_idx": 10,
        "en": "When you stare long enough at a quiet harbor, the harbor eventually stares right back.",
        "pl": "Kiedy długo wpatrujesz się w cichy port, port w końcu zaczyna patrzeć prosto na ciebie.",
        "is_sign": True,
        "duration_s": 2.4,
        "cps": 35.0,
    }
    prepared = _prepare_long_sign_f2_items([long_sign_item])
    assert prepared[0]["duration_s"] is None  # Contract preserved for test_b1_5
    sanitized_for_rules = _sanitize_items_for_focused_rules(prepared)
    rules_out = get_focused_rules_for_batch(sanitized_for_rules, max_rules=3)
    assert isinstance(rules_out, str)

    # 2. DialogueVerifier aborts immediately on local programming errors (TypeError/KeyError) without 25x retry spin-lock
    call_counter = {"count": 0}

    class _ExplodingClient:
        class _Models:
            @staticmethod
            def generate_content(**kwargs):
                call_counter["count"] += 1
                raise TypeError("simulated local programming bug")

        models = _Models()

    dv = DialogueVerifier.__new__(DialogueVerifier)
    dv.client = _ExplodingClient()
    dv.client_pool = None
    dv.model = "gemini-4-helium"
    dv.thinking_budget = 0
    dv.system_prompt = "sys"
    dv._episode_knowledge_cached = False
    dv._thread_local = SimpleNamespace()
    with pytest.raises(TypeError, match="simulated local programming bug"):
        dv.verify_batch(
            batch_items=[
                {
                    "id": 1,
                    "en": "Notice board at the main hall entrance for all visiting scholars.",
                    "pl": "Tablica ogłoszeń przy wejściu do głównej sali dla wszystkich gości.",
                    "is_sign": True,
                    # Intentionally omit visual_type and set duration_s=None to verify prompt builder resilience
                    "duration_s": None,
                }
            ]
        )
    assert call_counter["count"] == 1

    # 3. _process_phase2_only preserves 100% of completed F1 translations when verify_batch throws non-fatal error
    recorded_events = []

    class _FakeRecorder:
        def record_event(self, stage, payload, batch_id=None, line_id=None, message=""):
            recorded_events.append((stage, payload, batch_id, message))

        def log_line_evolution(self, **kwargs):
            pass

    class _BrokenVerifier:
        model = "gemini-4-helium"
        system_prompt = "lean"
        thinking_budget = 0
        last_prompt = ""
        _thread_local = SimpleNamespace(last_batch_token_usage={})

        def __init__(self, exc_to_raise):
            self.exc_to_raise = exc_to_raise

        def verify_batch(self, **kwargs):
            raise self.exc_to_raise

    ev_sign = pysubs2.SSAEvent(start=1000, end=4500, style="Default", name="text", text=long_sign_item["en"])
    ev_dlg = pysubs2.SSAEvent(start=5000, end=7000, style="Default", name="Aurelian", text="Let's head inside now.")

    tr = MultimodalTranslator.__new__(MultimodalTranslator)
    tr.enable_verifier = True
    tr.verifier = _BrokenVerifier(RuntimeError("transient verifier failure"))
    tr.model = "gemini-4-helium"
    tr.model_phase2 = "gemini-4-helium"
    tr.concurrent_batches = 1
    tr.keep_honorifics = False
    tr.character_registry = {}
    tr.series_bible = None
    tr.linter = AVTLinter()
    tr.flight_recorder = _FakeRecorder()
    tr._enter_f2_retry_observer = lambda _idx: (None, None)
    tr._exit_f2_retry_observer = lambda _p, _t: None
    tr._audit_batch_context_cache = lambda **kwargs: None

    pass1_items = [
        {
            "id": 1,
            "orig_idx": 10,
            "en": long_sign_item["en"],
            "pl": long_sign_item["pl"],
            "is_sign": True,
            "visual_type": "Napis",
            "duration_s": 3.5,
            "start_ms": 1000,
            "end_ms": 4500,
            "style": "Default",
            "event": ev_sign,
        },
        {
            "id": 2,
            "orig_idx": 11,
            "en": "Let's head inside now.",
            "pl": "Chodźmy teraz do środka.",
            "is_sign": False,
            "duration_s": 2.0,
            "start_ms": 5000,
            "end_ms": 7000,
            "style": "Default",
            "speaker": "Aurelian",
            "speaker_name": "Aurelian",
            "event": ev_dlg,
        },
    ]
    phase1_data = {
        "b_idx": 3,
        "pass1_items": pass1_items,
        "untranslated_in_batch": [(10, ev_sign, ev_sign.text, ""), (11, ev_dlg, ev_dlg.text, "")],
        "total_batches": 6,
        "total_lines": 100,
    }
    _b_idx, batch_res, _batch_regs, _refined_out, _p1_out, _scene_d, _cot = tr._process_phase2_only(phase1_data)
    assert re.sub(r"\s+", " ", batch_res[10].replace(r"\N", " ").replace("\n", " ")).strip() == long_sign_item["pl"]
    assert batch_res[11] == "Chodźmy teraz do środka."
    assert any(st == "phase2_error" and pl.get("fallback") == "f1_preserved" for st, pl, _, _ in recorded_events)

    # 4. Consolidated F2 path also falls back cleanly to {} (preserving F1) on non-fatal error
    cons_mapped = tr._execute_consolidated_phase2_group(
        {
            "consolidated_idx": 0,
            "verifier_items": list(pass1_items),
            "id_map": {1: (3, 1), 2: (3, 2)},
        }
    )
    assert cons_mapped == {}

    # 5. Hard governance/billing errors MUST still propagate (never swallowed)
    tr.verifier = _BrokenVerifier(ContextCacheDiscountError("cache halt"))
    with pytest.raises(ContextCacheDiscountError):
        tr._process_phase2_only(phase1_data)

    tr.verifier = _BrokenVerifier(RuntimeError("Your prepayment credits are depleted."))
    with pytest.raises(RuntimeError, match="prepayment"):
        tr._process_phase2_only(phase1_data)


@pytest.mark.unit
def test_15_0a_linter_preserves_vector_clip_and_strips_positioned_sign_brackets():
    from avt_linter import EpisodeQualityGate
    from translator import _strip_spurious_positioned_sign_parens

    vec_clip_line = r"{\pos(420,180)\clip(m 549 17 l 540 168 358 185 336 17)\fnArial Black}Tablica ogłoszeń"
    linted = EpisodeQualityGate.normalize_ass_tags_and_sign_layout(vec_clip_line, is_sign=True)
    assert r"\clip(m 549 17 l 540 168 358 185 336 17)" in linted
    assert r"\fnArial Black" in linted
    assert r"\pos(420,180)" in linted

    iclip_t_line = r"{\iclip(2, m 10 10 l 20 20 30 10)\t(0, 400, \fscx120)}Komunikat"
    linted_it = EpisodeQualityGate.normalize_ass_tags_and_sign_layout(iclip_t_line, is_sign=True)
    assert r"\iclip(2, m 10 10 l 20 20 30 10)" in linted_it
    assert r"\t(0, 400," in linted_it

    # Invalid template pseudotags with spaces must STILL be removed
    pseudo_line = r"{BLUE TEXT HEADER}Ogłoszenie"
    linted_pseudo = EpisodeQualityGate.normalize_ass_tags_and_sign_layout(pseudo_line, is_sign=True)
    assert "BLUE TEXT HEADER" not in linted_pseudo
    assert "Ogłoszenie" in linted_pseudo

    # Spurious outer [...] on positioned (\pos/\move) sign stripped when EN has no [...]
    assert (
        _strip_spurious_positioned_sign_parens(
            r"[Rozkład jazdy pociągów]",
            orig_en="Train Departure Schedule",
            ts_prefix=r"{\pos(300,120)\clip(m 0 0 l 100 0 100 50 0 50)}",
        )
        == "Rozkład jazdy pociągów"
    )
    assert (
        _strip_spurious_positioned_sign_parens(
            r"{\move(10,20,30,40)}[Strefa zamknięta]",
            orig_en="Restricted Zone",
            ts_prefix="",
        )
        == r"{\move(10,20,30,40)}Strefa zamknięta"
    )
    # Preserved when EN itself is wrapped in [...]
    assert (
        _strip_spurious_positioned_sign_parens(
            r"[Uwaga techniczna]",
            orig_en="[Technical Notice]",
            ts_prefix=r"{\pos(300,120)}",
        )
        == "[Uwaga techniczna]"
    )
    # Preserved when sign is NOT positioned (\pos/\move absent)
    assert (
        _strip_spurious_positioned_sign_parens(
            r"[Szyld bez pozycji]",
            orig_en="Unpositioned Sign",
            ts_prefix=r"{\an8}",
        )
        == "[Szyld bez pozycji]"
    )
    # Preserved for multiple separate bracket groups
    assert (
        _strip_spurious_positioned_sign_parens(
            r"[A] [B]",
            orig_en="A B",
            ts_prefix=r"{\pos(300,120)}",
        )
        == "[A] [B]"
    )


@pytest.mark.unit
def test_15_0a_e1_gate_catches_untranslated_long_sign(tmp_path: Path):
    import audit_e1_gate as e1_gate

    en_subs = pysubs2.SSAFile()
    en_subs.events = [
        pysubs2.SSAEvent(
            start=1000,
            end=5000,
            style="Signs",
            name="text",
            text=r"When You Stare into a Quiet Harbor,\Nthe Quiet Harbor Stares Back into You",
        ),
        pysubs2.SSAEvent(
            start=6000,
            end=9000,
            style="Signs",
            name="text",
            text="Annual Autumn Exhibition at the Municipal Hall",
        ),
        pysubs2.SSAEvent(
            start=10000,
            end=12000,
            style="Signs",
            name="text",
            text="EXIT DOOR",
        ),
        pysubs2.SSAEvent(
            start=13000,
            end=16000,
            style="OP",
            name="OP Lyrics",
            text="Running through the open sky until the morning comes",
        ),
        pysubs2.SSAEvent(
            start=17000,
            end=20000,
            style="Credits",
            name="Credits",
            text="Director of Photography and Sound Design Studio",
        ),
    ]

    pl_subs = pysubs2.SSAFile()
    pl_subs.events = [
        # Untranslated long English sign (spaces vs \N) -> MUST trigger RED UNTRANSLATED_SIGN
        pysubs2.SSAEvent(
            start=1000,
            end=5000,
            style="Signs",
            name="text",
            text=r"{\an8}When You Stare into a Quiet Harbor, the Quiet Harbor Stares Back into You",
        ),
        # Properly translated Polish sign -> clean
        pysubs2.SSAEvent(
            start=6000,
            end=9000,
            style="Signs",
            name="text",
            text="Doroczna Wystawa Jesienna w Ratuszu Miejskim",
        ),
        # Short 2-word sign (< 4 words) -> clean
        pysubs2.SSAEvent(
            start=10000,
            end=12000,
            style="Signs",
            name="text",
            text="EXIT DOOR",
        ),
        # OP song line intentionally untouched -> clean
        pysubs2.SSAEvent(
            start=13000,
            end=16000,
            style="OP",
            name="OP Lyrics",
            text="Running through the open sky until the morning comes",
        ),
        # Credits/staff line intentionally untouched -> clean
        pysubs2.SSAEvent(
            start=17000,
            end=20000,
            style="Credits",
            name="Credits",
            text="Director of Photography and Sound Design Studio",
        ),
    ]

    en_p = tmp_path / "ep_sign.en.ass"
    pl_p = tmp_path / "ep_sign.ass"
    ev_p = tmp_path / "ep_sign_events.jsonl"
    en_subs.save(str(en_p))
    pl_subs.save(str(pl_p))
    ev_records = [
        {"stage": "cli_init", "payload": {"paths": {"subs_file": str(en_p)}, "models": {"f1": "gemini-4-helium"}}},
        {
            "stage": "line_evolution",
            "line_id": 0,
            "payload": {
                "line_id": 0,
                "start_ms": 1000,
                "is_sign": True,
                "is_song": False,
                "en_text": en_subs.events[0].text,
                "linter_pl": pl_subs.events[0].text,
            },
        },
        {
            "stage": "line_evolution",
            "line_id": 1,
            "payload": {
                "line_id": 1,
                "start_ms": 6000,
                "is_sign": True,
                "is_song": False,
                "en_text": en_subs.events[1].text,
                "linter_pl": pl_subs.events[1].text,
            },
        },
        {
            "stage": "line_evolution",
            "line_id": 2,
            "payload": {
                "line_id": 2,
                "start_ms": 10000,
                "is_sign": True,
                "is_song": False,
                "en_text": en_subs.events[2].text,
                "linter_pl": pl_subs.events[2].text,
            },
        },
    ]
    ev_p.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in ev_records) + "\n", encoding="utf-8")

    res = e1_gate.evaluate_episode_e1(ev_p, pl_p, en_p)
    assert res["status"] == "RED"
    untr_flags = [f for f in res.get("red_flags", []) if f.get("code") == "UNTRANSLATED_SIGN"]
    assert len(untr_flags) == 1
    assert untr_flags[0]["ass_idx"] == 1



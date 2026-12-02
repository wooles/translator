"""Non-tautological Z1-pure unit and offline integration tests for Standard 12.3.0."""

import json
import types
from pathlib import Path

import pysubs2
import pytest

from extract import merge_adjacent_duplicate_srt_dialogues, scan_en_quality_warnings
from glossary_manager import GlossaryManager
from scene_discourse import SceneDiscourseGraph, SpeakerTurn
from series_memory import SeriesBible
from tools.audit_e1_gate import evaluate_episode_e1
from tools.import_to_corpus import import_episode_triple
from tools.verify_historical_corpus import main as verify_corpus_main, verify_corpus
from translator import MultimodalTranslator, segment_hybrid_events
from avt_formatter import split_subtitle_syntactically
from typesetting_matcher import TypesettingColorMatcher


class _DummyPbar:
    def write(self, *args, **kwargs):
        pass

    def set_postfix_str(self, *args, **kwargs):
        pass


def _write_ass(path: Path, lines: list[tuple[int, int, str, str, str]]) -> Path:
    subs = pysubs2.SSAFile()
    for start_ms, end_ms, style, actor, text in lines:
        ev = pysubs2.SSAEvent(start=start_ms, end=end_ms, text=text)
        ev.style = style
        ev.name = actor
        subs.events.append(ev)
    subs.save(str(path), encoding="utf-8")
    return path


def _write_srt(path: Path, lines: list[tuple[int, int, str]]) -> Path:
    subs = pysubs2.SSAFile()
    for start_ms, end_ms, text in lines:
        subs.events.append(pysubs2.SSAEvent(start=start_ms, end=end_ms, text=text))
    subs.save(str(path), encoding="utf-8", format_="srt")
    return path


def _write_events(path: Path, events: list[dict]) -> Path:
    with path.open("w", encoding="utf-8") as fh:
        for item in events:
            fh.write(json.dumps(item, ensure_ascii=False) + "\n")
    return path


# ------------------------------------------------------------------------------
# 1. OBS-45 (T13): No substring override in vocative or under longer glossary key
# ------------------------------------------------------------------------------
@pytest.mark.unit
def test_obs45_no_substring_override_in_vocative_or_longer_key():
    locked_glossary = {
        "Lord Starsage": "lord Starsage",
        "Starsage": "Gwiezdny Mędrzec",
    }
    res_voc, fixes_voc = GlossaryManager.apply_deterministic_overrides(
        "Rozumiem pańskie zdanie, lordzie Starsage.",
        locked_glossary,
    )
    assert res_voc == "Rozumiem pańskie zdanie, lordzie Starsage."
    assert fixes_voc == []

    res_voc_nl, _ = GlossaryManager.apply_deterministic_overrides(
        r"Rozumiem pańskie zdanie,\Nlordzie Starsage.",
        locked_glossary,
    )
    assert res_voc_nl == r"Rozumiem pańskie zdanie,\Nlordzie Starsage."

    res_inflected, fixes_inf = GlossaryManager.apply_deterministic_overrides(
        "Rozumiem pańskie zdanie, lordzie Gwiezdny Mędrcze.",
        locked_glossary,
    )
    assert res_inflected == "Rozumiem pańskie zdanie, lordzie Gwiezdny Mędrcze."
    assert "Gwiezdny Mędrzec" not in res_inflected
    assert fixes_inf == []

    res_longer, _ = GlossaryManager.apply_deterministic_overrides(
        "Lord Starsage przybył na salę.",
        locked_glossary,
    )
    assert res_longer == "Lord Starsage przybył na salę."
    assert "Gwiezdny Mędrzec" not in res_longer

    knight_full = {"Grand Starsage": "Arcymędrzec", "Starsage": "Gwiezdny Mędrzec"}
    res_full_key, _ = GlossaryManager.apply_deterministic_overrides(
        "Grand Starsage przybył na salę.",
        knight_full,
    )
    assert res_full_key == "Arcymędrzec przybył na salę."

    res_standalone, fixes_st = GlossaryManager.apply_deterministic_overrides(
        "Starsage przybył na salę.",
        locked_glossary,
    )
    assert res_standalone == "Gwiezdny Mędrzec przybył na salę."
    assert len(fixes_st) == 1

    # Isomorphic genre check
    knight_gloss = {"Grand Knight": "Wielki Rycerz", "Knight": "Rycerz Zakonny"}
    assert (
        GlossaryManager.apply_deterministic_overrides("Wysłuchaj nas, mistrzu Knight.", knight_gloss)[0]
        == "Wysłuchaj nas, mistrzu Knight."
    )
    assert (
        GlossaryManager.apply_deterministic_overrides("Ten Knight zwyciężył.", knight_gloss)[0]
        == "Ten Rycerz Zakonny zwyciężył."
    )


# ------------------------------------------------------------------------------
# 2. D1 (T14, Z16-#19): Top vs Default track isolation in _resolve_line_addressee
# ------------------------------------------------------------------------------
@pytest.mark.unit
def test_d1_resolve_line_addressee_isolates_top_and_default_tracks():
    ev22 = pysubs2.SSAEvent(
        start=182160, end=185500, style="Main - Top", name="Hoshizaki",
        text="It doesn't look like they did any damage.",
    )
    ev23 = pysubs2.SSAEvent(
        start=185500, end=189010, style="Default", name="Sasaki",
        text=r"If I may, had you heard \Nanything about this?",
    )
    ev24 = pysubs2.SSAEvent(
        start=189010, end=191020, style="Default", name="Yoshikawa",
        text="Of course not.",
    )
    evs = [ev22, ev23, ev24]
    SceneDiscourseGraph.build_discourse_topology(evs, series_bible=None)

    tr = MultimodalTranslator.__new__(MultimodalTranslator)
    tr.character_registry = {
        "Hoshizaki": "kobieta",
        "Sasaki": "mężczyzna",
        "Yoshikawa": "mężczyzna",
    }
    tr.series_bible = None
    tr.scene_cuts_ms = []
    batch = [(i, ev, ev.text, "") for i, ev in enumerate(evs)]

    cat, lbl = tr._resolve_line_addressee(
        event=ev23,
        raw_phase1_addressee=None,
        batch_events=batch,
        event_idx=1,
        clean_text=ev23.text,
        orig_idx=1,
    )
    assert cat == "mężczyzna"
    assert lbl is not None and "Yoshikawa" in lbl and "Hoshizaki" not in lbl


# ------------------------------------------------------------------------------
# 3. D2 (T14, Z16-#19): High-confidence scene_discourse target takes precedence
# ------------------------------------------------------------------------------
@pytest.mark.unit
def test_d2_resolve_line_addressee_respects_high_conf_scene_discourse_target():
    ev0 = pysubs2.SSAEvent(start=400210, end=405520, style="Default", name="Hoshizaki", text="First line to partner...")
    ev1 = pysubs2.SSAEvent(start=405520, end=408930, style="Default", name="Hoshizaki", text="Second line!")
    ev2 = pysubs2.SSAEvent(start=409240, end=411890, style="Default", name="Hoshizaki", text="If we stay partners,")
    ev3 = pysubs2.SSAEvent(start=411890, end=414230, style="Default", name="Hoshizaki", text="I need you to be honest with me.")
    ev4 = pysubs2.SSAEvent(start=415620, end=417710, style="Default", name="Shizuka", text="Is that your relationship, now?")

    turn = SpeakerTurn(speaker="Hoshizaki", events=[ev0, ev1, ev2, ev3])
    turn.target_speaker = "Sasaki"
    turn.target_gender = "MALE"
    turn.target_confidence = 0.95
    for ev in turn.events:
        ev.speaker_turn = turn
        ev.target_speaker = "Sasaki"
        ev.target_gender = "MALE"
        ev.target_confidence = 0.95

    evs = [ev0, ev1, ev2, ev3, ev4]
    tr = MultimodalTranslator.__new__(MultimodalTranslator)
    tr.character_registry = {
        "Hoshizaki": "kobieta",
        "Sasaki": "mężczyzna",
        "Shizuka": "kobieta",
    }
    tr.series_bible = None
    tr.scene_cuts_ms = []
    batch = [(i, ev, ev.text, "") for i, ev in enumerate(evs)]

    cat, lbl = tr._resolve_line_addressee(
        event=ev3,
        raw_phase1_addressee=None,
        batch_events=batch,
        event_idx=3,
        clean_text=ev3.text,
        orig_idx=3,
    )
    assert cat == "mężczyzna"
    assert lbl is not None and "Sasaki" in lbl and "Shizuka" not in lbl


# ------------------------------------------------------------------------------
# 4. K9a: CPL > 42 dialogue guaranteed F2 entry above batch_cap
# ------------------------------------------------------------------------------
@pytest.mark.unit
def test_k9_cpl_over_42_guaranteed_f2_selection():
    tr = MultimodalTranslator(api_key="mock_key_z1_test", model="gemini-4-hydrogen", enable_verifier=True)

    # 20 items, total_batches=15 -> per_batch_global_cap=8, batch_cap=8, obs40_max_cap=min(10, 115, 12)=10
    items = []
    for i in range(20):
        if i < 10:
            items.append(
                {
                    "id": i + 1,
                    "orig_idx": i + 1,
                    "start_ms": i * 3000,
                    "end_ms": i * 3000 + 2500,
                    "speaker": f"Spk_{i}",
                    "en": "Let us discuss this matter calmly.",
                    "pl": "Omówmy tę sprawę na spokojnie.",
                    "is_blind_draft": True,
                }
            )
        elif i == 15:
            line43 = r"To zdanie liczy dokładnie czterdzieści trzy\NA to jest krótsze."
            assert len(line43.split(r"\N")[0]) == 43
            items.append(
                {
                    "id": 16,
                    "orig_idx": 16,
                    "start_ms": i * 3000,
                    "end_ms": i * 3000 + 4000,
                    "speaker": "Kenji",
                    "en": "This line has forty-three characters and a second line.",
                    "pl": line43,
                    "is_blind_draft": False,
                    "speaker_confidence": 0.99,
                }
            )
        else:
            items.append(
                {
                    "id": i + 1,
                    "orig_idx": i + 1,
                    "start_ms": i * 3000,
                    "end_ms": i * 3000 + 2500,
                    "speaker": "Kenji",
                    "en": "Agreed.",
                    "pl": "Zgoda.",
                    "is_blind_draft": False,
                }
            )

    selected = tr._select_hydrogen_phase2_candidates(items, total_batches=15, episode_line_cap=115)
    sel_ids = {it["id"] for it in selected}
    assert 16 in sel_ids
    item16 = next(it for it in selected if it["id"] == 16)
    assert any(r.startswith("cpl_over_42:+") for r in item16.get("f2_score_reasons", []))

    sign_item = {
        "id": 99,
        "orig_idx": 99,
        "start_ms": 0,
        "end_ms": 3000,
        "is_sign": True,
        "en": "Grand Palace Archive Main Entrance",
        "pl": "Archiwum Wielkiego Pałacu Wejście Główne Numer Jeden",
    }
    tr._select_hydrogen_phase2_candidates([sign_item], total_batches=15, episode_line_cap=115)
    assert not any(r.startswith("cpl_over_42") for r in sign_item.get("f2_score_reasons", []))


# ------------------------------------------------------------------------------
# 5. K9b: Final line wrap preserves <= 42 CPL splits and avoids > 42 regression
# ------------------------------------------------------------------------------
@pytest.mark.unit
def test_k9_final_line_wrap_preserves_cpl_le_42():
    # Synthetic 40+38 explicit split (ASS#223 analog) must NOT re-wrap into 34+44
    line_40_38 = r"Kiepski poszukiwacz rangi D, który tylko\Nprzeszkadza innym, będzie mi zawadzał."
    res_keep = split_subtitle_syntactically(line_40_38, max_line_len=38, is_ass=True, is_sign=False)
    parts_keep = res_keep.split(r"\N")
    assert len(parts_keep) == 2
    assert max(len(p) for p in parts_keep) <= 42

    # 80-char single line with comma at 35 chars and legal <= 42 split at 42+37
    line_80 = "Więc chciałem ci chociaż powiedzieć, żebyś dołączyła do Błękitnych Kryształów..."
    res_split = split_subtitle_syntactically(line_80, max_line_len=38, is_ass=True, is_sign=False)
    parts_split = res_split.split(r"\N")
    assert len(parts_split) == 2
    assert max(len(p) for p in parts_split) <= 42
    assert parts_split[0].split()[-1].lower() not in {"w", "z", "i", "a", "o", "u"}


# ------------------------------------------------------------------------------
# 6. G1 / B1: whisper_marker male attribution requires 2 independent evidences
# ------------------------------------------------------------------------------
@pytest.mark.unit
def test_g1_whisper_marker_requires_two_evidences_when_anonymous():
    tr = MultimodalTranslator.__new__(MultimodalTranslator)
    tr.character_registry = {}
    tr.series_bible = None
    tr.episode_anonymous_ratio = 1.0

    ev_anon = pysubs2.SSAEvent(start=1000, end=3000, name="", text="The throne awaits.")

    # Hallucinated glued Kanji token without particle boundary & without F0 support -> must NOT assign MALE
    g_hall, alerts_hall = tr._arbitrate_speaker_gender(
        event=ev_anon,
        raw_phase1_gender=None,
        batch_id=1,
        speaker_tags=None,
        whisper_transcriptions={1: "僕ゆくざ"},
        pl_candidate="",
        raw_speaker_name="",
        event_idx=0,
    )
    assert g_hall == "UNKNOWN"
    assert any("anonimowy_mówca=" in a for a in alerts_hall)

    # Clean particle boundary + high contradicting F0 (>240 Hz) -> must NOT override to whisper_marker MALE
    g_contra, alerts_contra = tr._arbitrate_speaker_gender(
        event=ev_anon,
        raw_phase1_gender=None,
        batch_id=1,
        speaker_tags={1: "sopran żeński (~250 Hz)"},
        whisper_transcriptions={1: "僕は大丈夫"},
        pl_candidate="",
        raw_speaker_name="",
        event_idx=0,
    )
    assert g_contra != "mężczyzna"
    assert not any("źródło=whisper_marker" in a for a in alerts_contra)

    # Clean particle boundary + confirming low F0 (125 Hz) -> returns MALE via whisper_marker
    g_ok, alerts_ok = tr._arbitrate_speaker_gender(
        event=ev_anon,
        raw_phase1_gender=None,
        batch_id=1,
        speaker_tags={1: "baryton (~125 Hz)"},
        whisper_transcriptions={1: "僕は大丈夫だ"},
        pl_candidate="",
        raw_speaker_name="",
        event_idx=0,
    )
    assert g_ok == "mężczyzna"
    assert any("źródło=whisper_marker" in a for a in alerts_ok)


# ------------------------------------------------------------------------------
# 7. G2 / B4: SRT duplicate merge & EN quality warnings
# ------------------------------------------------------------------------------
@pytest.mark.unit
def test_g2_srt_duplicate_merge_and_en_quality_warning():
    raw_evs = [
        pysubs2.SSAEvent(start=1000, end=2999, text="09 - NOTHING LEFT"),
        pysubs2.SSAEvent(start=3000, end=5449, text="09 - NOTHING LEFT\nI-It looks like they're all defeated."),
        pysubs2.SSAEvent(start=5450, end=6659, text="I-It looks like they're all defeated."),
        pysubs2.SSAEvent(start=7000, end=8500, text="Look at that,, she is already gone."),
        pysubs2.SSAEvent(start=9000, end=10500, text='"Unclosed warning string'),
        pysubs2.SSAEvent(start=11000, end=12500, text="Everything is ready, pon."),
    ]
    seg_evs = segment_hybrid_events(raw_evs)
    merged_evs, merged_cnt = merge_adjacent_duplicate_srt_dialogues(seg_evs)

    assert merged_cnt == 1
    defeated_evs = [e for e in merged_evs if "defeated" in e.text]
    assert len(defeated_evs) == 1
    assert defeated_evs[0].end == 6659

    warns = scan_en_quality_warnings(merged_evs)
    kinds = {w["kind"] for w in warns}
    assert "double_comma" in kinds
    assert "unpaired_quote" in kinds
    assert "stray_catchphrase_marker" in kinds


# ------------------------------------------------------------------------------
# 8. G2 Gate: audit_e1_gate emits 0 LINE_COUNT_MISMATCH & 0 CPS_OVER_22 on SRT signs
# ------------------------------------------------------------------------------
@pytest.mark.unit
def test_g2_audit_e1_gate_no_false_positives_on_srt_signs(tmp_path):
    en_lines = []
    pl_lines = []
    ev_recs = [
        {"stage": "cli_init", "payload": {"models": {"f1": "gemini-4-hydrogen"}}},
        {"stage": "scene_discourse", "payload": {"episode_scene_genders_summary": {"anonymous_ratio": 0.1}}},
    ]

    t = 0
    lid = 0
    for idx in range(5):
        en_lines.append((t, t + 2000, f"SIGN TITLE {idx}\nDialogue line number {idx}."))
        pl_lines.append((t, t + 2000, "Default", "", f"{{\\an8}}NAPIS {idx}"))
        ev_recs.append({"stage": "line_evolution", "payload": {"line_id": lid, "actor": "", "is_sign": True, "is_song": False}})
        lid += 1
        pl_lines.append((t, t + 2000, "Default", "", f"Linia dialogowa numer {idx}."))
        ev_recs.append({"stage": "line_evolution", "payload": {"line_id": lid, "actor": "", "is_sign": False, "is_song": False}})
        lid += 1
        t += 2200

    # Extra 0.31s positioned ALL-CAPS sign with no line_evolution record (le_entry=None) -> ~83 CPS as sign
    en_lines.append((t, t + 310, "DEMON KING'S CASTLE AREA"))
    pl_lines.append((t, t + 310, "Default", "", r"{\an1}OBSZAR ZAMKU KRÓLA DEMONÓW"))

    en_p = _write_srt(tmp_path / "ep.en.srt", en_lines)
    pl_p = _write_ass(tmp_path / "ep.pl.ass", pl_lines)
    ev_p = _write_events(tmp_path / "ep_events.jsonl", ev_recs)

    res = evaluate_episode_e1(ev_p, pl_p, en_p)
    assert res["status"] == "GREEN", res
    assert not any(f["code"] == "LINE_COUNT_MISMATCH" for f in res["red_flags"])
    assert not any(f["code"] == "CPS_OVER_22" for f in res["amber_flags"])

    # Negative check: dropping one real dialogue line must trigger RED LINE_COUNT_MISMATCH
    pl_missing = _write_ass(tmp_path / "ep_missing.pl.ass", pl_lines[:-2])
    res_miss = evaluate_episode_e1(ev_p, pl_missing, en_p)
    assert any(f["code"] == "LINE_COUNT_MISMATCH" for f in res_miss["red_flags"])


# ------------------------------------------------------------------------------
# 9. OBS-43 / B11: RAM purge removes locational & generic category phantoms cleanly
# ------------------------------------------------------------------------------
@pytest.mark.unit
def test_obs43_ram_purge_removes_locational_and_generic_phantoms(tmp_path):
    bible_file = tmp_path / "synthetic_obs43_1230_bible.json"
    bible_data = {
        "series_title": "Synthetic Fantasy Series",
        "characters": {
            "Zamek Króla Demonów": {"gender": "MALE", "priority": "P0", "has_verified_gender": True},
            "Obszar Zamku": {"gender": "FEMALE", "priority": "P0", "has_verified_gender": True},
            "Pałac Cesarski": {"gender": "MALE", "priority": "P0", "has_verified_gender": True},
            "Sala Tronowa": {"gender": "FEMALE", "priority": "P0", "has_verified_gender": True},
            "Wieża Północy": {"gender": "FEMALE", "priority": "P0", "has_verified_gender": True},
            "Czarodziejki": {"gender": "FEMALE", "priority": "P0", "has_verified_gender": True},
            "Czarodziejka": {"gender": "FEMALE", "priority": "P0", "has_verified_gender": True},
            "Pechka": {"gender": "FEMALE", "priority": "P0", "has_verified_gender": True},
            "Kraina Mroku": {"gender": "FEMALE", "priority": "P0", "has_verified_gender": True, "source": "anilist"},
        },
        "declensions": {
            "Zamek Króla Demonów": {"M": "Zamek Króla Demonów"},
            "Czarodziejki": {"M": "Czarodziejki"},
            "Pechka": {"M": "Pechka"},
        },
        "entity_categories": {
            "Zamek Króla Demonów": "ANTHROPONYM",
            "Czarodziejki": "ANTHROPONYM",
            "Pechka": "ANTHROPONYM",
        },
    }
    bible_file.write_text(json.dumps(bible_data, ensure_ascii=False, indent=2), encoding="utf-8")
    bytes_before = bible_file.read_bytes()

    sb = SeriesBible(bible_path=bible_file, storage_dir=tmp_path)
    sb._sanitize_loaded_bible_in_ram()

    chars = sb.data["characters"]
    for phantom in (
        "Zamek Króla Demonów",
        "Obszar Zamku",
        "Pałac Cesarski",
        "Sala Tronowa",
        "Wieża Północy",
        "Czarodziejki",
        "Czarodziejka",
    ):
        assert phantom not in chars, f"Phantom not purged: {phantom}"
    assert "Zamek Króla Demonów" not in sb.data["declensions"]
    assert "Czarodziejki" not in sb.data["entity_categories"]
    assert "Pechka" in chars
    assert "Kraina Mroku" in chars  # source=anilist preserved
    assert bible_file.read_bytes() == bytes_before


# ------------------------------------------------------------------------------
# 10. OBS-42 B2 + K10 + P1 regression protection
# ------------------------------------------------------------------------------
@pytest.mark.unit
def test_obs42_extended_ellipsis_gap_and_italics_to_default_no_false_flags(tmp_path):
    # Direct _is_speaker_change_lowercase checks:
    # (a) B2: ellipsis + gap > 1000ms + uppercase new EN sentence -> True
    assert MultimodalTranslator._is_speaker_change_lowercase(
        {"speaker_name": "", "style": "Default", "start_ms": 1000, "end_ms": 2000, "pl": "Belciu..."},
        {
            "speaker_name": "",
            "style": "Default",
            "start_ms": 3540,
            "end_ms": 6000,
            "en": "I just need to give this.",
            "pl": "mam to tylko oddać.",
        },
    ) is True

    # Short pause (<1000ms) after ellipsis with lowercase continuation -> False
    assert MultimodalTranslator._is_speaker_change_lowercase(
        {"speaker_name": "Bell", "style": "Default", "start_ms": 1000, "end_ms": 2000, "pl": "Muszę..."},
        {
            "speaker_name": "Bell",
            "style": "Default",
            "start_ms": 2200,
            "end_ms": 4000,
            "en": "still keep moving.",
            "pl": "dalej iść naprzód.",
        },
    ) is False

    # (b) K10: Italics -> Default same speaker with new EN sentence -> True
    assert MultimodalTranslator._is_speaker_change_lowercase(
        {"speaker_name": "Sasaki", "style": "Italics", "is_internal_monologue": True, "start_ms": 1000, "end_ms": 3000, "pl": "Świetnie. W takim razie..."},
        {
            "speaker_name": "Sasaki",
            "style": "Default",
            "is_internal_monologue": False,
            "start_ms": 3000,
            "end_ms": 5000,
            "en": "For various reasons, I cannot stay.",
            "pl": "z różnych powodów nie zostanę.",
        },
    ) is True

    # Italics -> Italics continuation -> False
    assert MultimodalTranslator._is_speaker_change_lowercase(
        {"speaker_name": "Sasaki", "style": "Italics", "is_internal_monologue": True, "start_ms": 1000, "end_ms": 3000, "pl": "W takim razie..."},
        {
            "speaker_name": "Sasaki",
            "style": "Italics",
            "is_internal_monologue": True,
            "start_ms": 3100,
            "end_ms": 5000,
            "en": "it means trouble.",
            "pl": "to oznacza kłopoty.",
        },
    ) is False

    # (c) P1 Gate test: positive detections + zero false flags on Top/Default & Top->Italics
    en_p = _write_ass(
        tmp_path / "ep.en.ass",
        [
            (0, 1500, "Default", "", "Partner..."),
            (3050, 5000, "Default", "", "I just need to talk."),
            (5100, 6500, "Italics", "Agent_A", "Well then..."),
            (6500, 8000, "Default", "Agent_A", "For various reasons, I must leave."),
            (9000, 11000, "Default", "Speaker_M", "We eat soup everyday,"),
            (9200, 10200, "Top", "Speaker_K", "Soup!"),
            (11000, 13000, "Default", "Speaker_T", "They fool around,"),
            (13100, 14500, "Top", "Speaker_K", "Right?"),
            (13100, 15000, "Italics", "Speaker_T", "but those two are geniuses."),
        ],
    )
    pl_p = _write_ass(
        tmp_path / "ep.pl.ass",
        [
            (0, 1500, "Default", "", "Partnerze..."),
            (3050, 5000, "Default", "", "muszę tylko porozmawiać."),
            (5100, 6500, "Italics", "Agent_A", "W takim razie..."),
            (6500, 8000, "Default", "Agent_A", "z różnych powodów muszę iść."),
            (9000, 11000, "Default", "Speaker_M", "Ostatnio jemy zupę,"),
            (9200, 10200, "Top", "Speaker_K", "Zupę!"),
            (11000, 13000, "Default", "Speaker_T", "może i się wygłupiają,"),
            (13100, 14500, "Top", "Speaker_K", "Prawda?"),
            (13100, 15000, "Italics", "Speaker_T", "ale ta dwójka to geniusze."),
        ],
    )
    ev_p = _write_events(
        tmp_path / "ep_events.jsonl",
        [
            {"stage": "cli_init", "payload": {"models": {"f1": "gemini-4-hydrogen"}}},
            {"stage": "scene_discourse", "payload": {"episode_scene_genders_summary": {"anonymous_ratio": 0.1}}},
        ],
    )
    res = evaluate_episode_e1(ev_p, pl_p, en_p)
    flagged_idxs = [f["ass_idx"] for f in res["amber_flags"] if f["code"] == "LOWERCASE_AFTER_SENTENCE_END"]
    assert 2 in flagged_idxs  # B2 triggered cleanly
    assert 4 in flagged_idxs  # K10 triggered cleanly
    assert 7 not in flagged_idxs  # P1 Top exclamation must not trigger main track
    assert 9 not in flagged_idxs  # P1 Top->Italics lowercase EN continuation must not trigger


# ------------------------------------------------------------------------------
# 11. 12.x-6: All 9 Polish screen region normalization variants
# ------------------------------------------------------------------------------
@pytest.mark.unit
def test_12x6_polish_screen_region_normalization_all_variants():
    expected_map = {
        "prawy górny róg": r"{\an9}",
        "dolny środek": r"{\an2}",
        "dolny lewy róg": r"{\an1}",
        "góra-środek": r"{\an8}",
        "dolny prawy": r"{\an3}",
        "prawy dolny róg": r"{\an3}",
        "okładka": r"{\an5}",
        "center": r"{\an5}",
        "top": r"{\an8}",
        "cover": r"{\an5}",
        "plansza dolny środek": r"{\an2}",
    }
    for region_txt, expected_tag in expected_map.items():
        assert TypesettingColorMatcher.calculate_optimal_sign_position("sign", region_txt) == expected_tag


# ------------------------------------------------------------------------------
# 12. G4 (T13) + K3: series_memory_overrides RAM load & UNKNOWN heuristic telemetry
# ------------------------------------------------------------------------------
@pytest.mark.unit
def test_g4_series_memory_overrides_and_k3_unknown_heuristic_tag(tmp_path):
    sm_dir = tmp_path / "series_memory"
    ov_dir = tmp_path / "series_memory_overrides"
    sm_dir.mkdir()
    ov_dir.mkdir()

    bible_p = sm_dir / "Synthetic_Sports_TV_bible.json"
    bible_payload = {
        "anime_title": "Synthetic Sports (TV)",
        "characters": {
            "Riku Hasegawa": {
                "name": "Riku Hasegawa",
                "gender": "FEMALE",
                "grammatical_gender": "FEMININE",
                "priority": "P0",
                "has_verified_gender": True,
                "aliases": ["RIKU", "Riku", "Riku Hasegawa"],
                "description": "Główny bohater (kobieta)",
            }
        },
        "relations": {
            "Partner -> Riku Hasegawa": "Kolega [KOBIETA (Adresat) - W 2. os. lp. 'ty' wymóg form żeńskich: byłaś]"
        },
        "locked_glossary": {},
        "declensions": {},
    }
    bible_p.write_text(json.dumps(bible_payload, ensure_ascii=False, indent=2), encoding="utf-8")
    bytes_before = bible_p.read_bytes()

    ov_p = ov_dir / "Synthetic_Sports_TV.json"
    ov_p.write_text(
        json.dumps(
            {
                "characters": {
                    "Riku Hasegawa": {"gender": "MALE", "grammatical_gender": "MASCULINE"}
                },
                "locked_glossary": {"Ace Pitcher": "As Drużyny"},
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    sb = SeriesBible(anime_title="Synthetic Sports (TV)", storage_dir=sm_dir)
    assert sb.get_character_gender("Riku Hasegawa") == "MALE"
    assert "MĘŻCZYZNA (Adresat)" in sb.data["relations"]["Partner -> Riku Hasegawa"]
    assert sb.data["locked_glossary"]["Ace Pitcher"] == "As Drużyny"
    assert bible_p.read_bytes() == bytes_before  # T6: 0 B disk write on bible

    # Gate verification before vs after writing local override directory
    en_p = _write_ass(tmp_path / "ep.en.ass", [(0, 1500, "Default", "Riku", "Play ball!")])
    pl_p = _write_ass(tmp_path / "ep.pl.ass", [(0, 1500, "Default", "Riku", "Zaczynajmy!")])
    ev_p = _write_events(
        tmp_path / "ep_events.jsonl",
        [
            {"stage": "cli_init", "payload": {"paths": {"subs_file": r"C:\Synthetic Sports (TV)\ep01.ass"}, "models": {"f1": "gemini-4-hydrogen"}}},
            {"stage": "profile_prepass", "payload": {"profile": {"character_dossiers": [{"name": "Riku Hasegawa", "gender": "MALE"}]}}},
            {"stage": "series_bible", "payload": {"character_registry": {"Riku Hasegawa": {"gender": "FEMALE", "priority": "P0", "has_verified_gender": True}}}},
            {"stage": "scene_discourse", "payload": {"episode_scene_genders_summary": {"anonymous_ratio": 0.1}}},
        ],
    )
    ov_p.unlink()
    res_no_ov = evaluate_episode_e1(ev_p, pl_p, en_p)
    assert any(f["code"] == "PROFILER_BIBLE_GENDER_CONTRADICTION" for f in res_no_ov["red_flags"])

    ov_p.write_text(
        json.dumps(
            {
                "characters": {
                    "Riku Hasegawa": {"gender": "MALE", "grammatical_gender": "MASCULINE"}
                },
                "locked_glossary": {"Ace Pitcher": "As Drużyny"},
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    res_with_ov = evaluate_episode_e1(ev_p, pl_p, en_p, overrides_dir=ov_dir)
    assert res_with_ov["status"] == "GREEN"
    assert not any(f["code"] == "PROFILER_BIBLE_GENDER_CONTRADICTION" for f in res_with_ov["red_flags"])

    # (b) K3: speaker_gender_source="heuristic" when UNKNOWN speaker gets mówca_sceny fallback
    tr = MultimodalTranslator(api_key="mock_key_z1_test", model="gemini-4-hydrogen", enable_verifier=False)
    tr.episode_scene_genders = {0: "mężczyzna"}
    tr._batch0_cache_telemetry_reported = True

    ev_k3 = pysubs2.SSAEvent(start=0, end=2000, style="Default", name="", text="Look out!")
    batch_k3 = [(0, ev_k3, "Look out!", "")]
    orig_arb = tr._arbitrate_speaker_gender
    tr._arbitrate_speaker_gender = lambda *a, **k: orig_arb(*a, **{**k, "speaker_tags": None})
    tr._prepare_batch_prompt = lambda *a, **k: "PROMPT"
    tr._call_gemini_with_retry = lambda *a, **k: types.SimpleNamespace(
        translations=[types.SimpleNamespace(id=1, polish_text="Uważaj!", speaker_gender=None, addressee=None, speaker_name="")],
        characters_identified=[],
        scene_diagnosis=None,
        scene_description="",
    )
    tr._audit_batch_context_cache = lambda *a, **k: None

    p1 = tr._process_phase1_only(
        b_idx=1,
        batch=batch_k3,
        untranslated_in_batch=batch_k3,
        batches=[batch_k3],
        video_path=None,
        is_ass=True,
        anime_meta=None,
        episode_profile=None,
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
    assert p1["pass1_items"][0]["speaker_gender_source"] == "heuristic"

    # Also verify baza_wiedzy_scena=żeńska preserves speaker_gender_source="scene_female_only"
    sb_fem = SeriesBible(anime_title="Fem Scene Test", storage_dir=tmp_path)
    sb_fem.data["characters"]["Akane"] = {
        "gender": "FEMALE", "grammatical_gender": "FEMININE", "priority": "P0", "has_verified_gender": True
    }
    sb_fem.infer_scene_cast_from_text = lambda *a, **k: (["Akane"], "FEMALE")
    tr.series_bible = sb_fem
    tr.episode_scene_genders = {}
    tr.character_registry = {}
    p1_fem = tr._process_phase1_only(
        b_idx=1,
        batch=batch_k3,
        untranslated_in_batch=batch_k3,
        batches=[batch_k3],
        video_path=None,
        is_ass=True,
        anime_meta=None,
        episode_profile=None,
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
    assert p1_fem["pass1_items"][0]["speaker_gender_source"] == "scene_female_only"


# ------------------------------------------------------------------------------
# 13. F1a (Commit 6/6): B2 ellipsis+gap skips same known speaker, keeps anonymous/change
# ------------------------------------------------------------------------------
@pytest.mark.unit
def test_f1_b2_skips_same_known_speaker(tmp_path: Path):
    # (a) Positive case matching MGRP ASS#264 -> ASS#265 (known speaker -> anonymous "")
    prev_anon = {
        "style": "Default",
        "speaker_name": "SpeakerAlpha",
        "start_ms": 1091280,
        "end_ms": 1092510,
        "pl": "Drugi czekaj...",
    }
    curr_anon = {
        "style": "Default",
        "speaker_name": "",
        "start_ms": 1094050,
        "end_ms": 1097810,
        "en": "I just need to give this to the girl in blue, huh.",
        "pl": "mam to tylko oddać tej dziewczynie, tak?",
    }
    assert MultimodalTranslator._is_speaker_change_lowercase(prev_anon, curr_anon) is True

    en_pos = _write_ass(
        tmp_path / "b2_pos.en.ass",
        [
            (1091280, 1092510, "Default", "SpeakerAlpha", "Friend..."),
            (1094050, 1097810, "Default", "", "I just need to give this to the girl in blue, huh."),
        ],
    )
    pl_pos = _write_ass(
        tmp_path / "b2_pos.pl.ass",
        [
            (1091280, 1092510, "Default", "SpeakerAlpha", "Przyjacielu..."),
            (1094050, 1097810, "Default", "", "mam to tylko oddać tej dziewczynie, tak?"),
        ],
    )
    ev_pos = _write_events(
        tmp_path / "b2_pos_events.jsonl",
        [
            {"stage": "cli_init", "payload": {"paths": {"subs_file": "b2_pos.en.ass"}, "models": {"f1": "gemini-4-hydrogen"}}},
            {"stage": "line_evolution", "payload": {"line_id": 0, "actor": "SpeakerAlpha", "raw_actor": "SpeakerAlpha", "style": "Default", "en_text": "Friend...", "linter_pl": "Przyjacielu...", "is_internal_monologue": False}},
            {"stage": "line_evolution", "payload": {"line_id": 1, "actor": "", "raw_actor": "", "style": "Default", "en_text": "I just need to give this to the girl in blue, huh.", "linter_pl": "mam to tylko oddać tej dziewczynie, tak?", "is_internal_monologue": False}},
        ],
    )
    res_pos = evaluate_episode_e1(ev_pos, pl_pos, en_pos)
    assert any(f["code"] == "LOWERCASE_AFTER_SENTENCE_END" and f["ass_idx"] == 2 for f in res_pos["amber_flags"])

    # (b) Negative cases: same known speaker after dramatic ellipsis + gap > 1000 ms (Chitose #67, Kusuriya #226, Boukyaku #123/#204, Sasaki #161 equivalents)
    same_speaker_cases = [
        ("Default", "SpeakerOne", False, "So, you know...", "Więc wiesz...", 416890, 418000, "I'm gonna try again.", "ja też znów spróbuję.", 421210, 424590),
        ("Italics", "SpeakerTwo", True, "I watched him grow...", "Patrzyłam, jak dorasta...", 915100, 920190, "I was able to help the young ward.", "mogłam chronić podopieczną.", 926660, 931330),
        ("Italics", "SpeakerThree", True, "But you know...", "Ale wiesz...", 408480, 410210, "You were the ace player.", "byłeś trzecim pałkarzem.", 414660, 419300),
        ("Default", "SpeakerFour", False, "And summer means...", "A lato to...", 624040, 625400, "Last summer I went to the pool.", "w zeszłym roku byłem na basenie.", 626860, 631800),
        ("Italics", "SpeakerFive", True, "If that was part of her plan...", "A jeśli to był jej plan...", 737750, 741110, "What a dangerous person she is.", "to niezwykle niebezpieczna osoba.", 742640, 744830),
    ]
    for idx_case, (st, spk, is_mono, p_en, p_pl, p_s, p_e, c_en, c_pl, c_s, c_e) in enumerate(same_speaker_cases):
        assert (
            MultimodalTranslator._is_speaker_change_lowercase(
                {"style": st, "speaker_name": spk, "start_ms": p_s, "end_ms": p_e, "pl": p_pl, "is_internal_monologue": is_mono},
                {"style": st, "speaker_name": spk, "start_ms": c_s, "end_ms": c_e, "en": c_en, "pl": c_pl, "is_internal_monologue": is_mono},
            )
            is False
        )
        en_neg = _write_ass(tmp_path / f"neg_{idx_case}.en.ass", [(p_s, p_e, st, spk, p_en), (c_s, c_e, st, spk, c_en)])
        pl_neg = _write_ass(tmp_path / f"neg_{idx_case}.pl.ass", [(p_s, p_e, st, spk, p_pl), (c_s, c_e, st, spk, c_pl)])
        ev_neg = _write_events(
            tmp_path / f"neg_{idx_case}_events.jsonl",
            [
                {"stage": "cli_init", "payload": {"paths": {"subs_file": f"neg_{idx_case}.en.ass"}, "models": {"f1": "gemini-4-hydrogen"}}},
                {"stage": "line_evolution", "payload": {"line_id": 0, "actor": spk, "style": st, "en_text": p_en, "linter_pl": p_pl, "is_internal_monologue": is_mono}},
                {"stage": "line_evolution", "payload": {"line_id": 1, "actor": spk, "style": st, "en_text": c_en, "linter_pl": c_pl, "is_internal_monologue": is_mono}},
            ],
        )
        res_neg = evaluate_episode_e1(ev_neg, pl_neg, en_neg)
        assert not any(f["code"] == "LOWERCASE_AFTER_SENTENCE_END" for f in res_neg["amber_flags"])


# ------------------------------------------------------------------------------
# 14. F1b (Commit 6/6): K10 skips conjunction/ellipsis fragments, keeps full EN sentence
# ------------------------------------------------------------------------------
@pytest.mark.unit
def test_f1_k10_skips_single_conjunction_fragment(tmp_path: Path):
    # (a) Full sentence on Italics -> Default (Sasaki #254 pattern) still triggers
    prev_m = {"style": "Italics", "speaker_name": "SpeakerA", "start_ms": 1000, "end_ms": 3000, "pl": "Świetnie. W takim razie...", "is_internal_monologue": True}
    curr_full = {
        "style": "Default",
        "speaker_name": "SpeakerA",
        "start_ms": 3000,
        "end_ms": 6000,
        "en": "For various reasons, I cannot stay here long.",
        "pl": r"z różnych powodów\Nnie mogę tu zostać długo.",
        "is_internal_monologue": False,
    }
    assert MultimodalTranslator._is_speaker_change_lowercase(prev_m, curr_full) is True

    en_f = _write_ass(tmp_path / "k10_full.en.ass", [(1000, 3000, "Italics", "SpeakerA", "Great. In that case..."), (3000, 6000, "Default", "SpeakerA", "For various reasons, I cannot stay here long.")])
    pl_f = _write_ass(tmp_path / "k10_full.pl.ass", [(1000, 3000, "Italics", "SpeakerA", "Świetnie. W takim razie..."), (3000, 6000, "Default", "SpeakerA", r"z różnych powodów\Nnie mogę tu zostać długo.")])
    ev_f = _write_events(
        tmp_path / "k10_full_events.jsonl",
        [
            {"stage": "cli_init", "payload": {"paths": {"subs_file": "k10_full.en.ass"}, "models": {"f1": "gemini-4-hydrogen"}}},
            {"stage": "line_evolution", "payload": {"line_id": 0, "actor": "SpeakerA", "style": "Italics", "en_text": "Great. In that case...", "linter_pl": "Świetnie. W takim razie...", "is_internal_monologue": True}},
            {"stage": "line_evolution", "payload": {"line_id": 1, "actor": "SpeakerA", "style": "Default", "en_text": "For various reasons, I cannot stay here long.", "linter_pl": r"z różnych powodów\Nnie mogę tu zostać długo.", "is_internal_monologue": False}},
        ],
    )
    res_f = evaluate_episode_e1(ev_f, pl_f, en_f)
    assert any(f["code"] == "LOWERCASE_AFTER_SENTENCE_END" and f["ass_idx"] == 2 for f in res_f["amber_flags"])

    # (b) Conjunction/short ellipsis fragments (Kusuriya #13 pattern: And..., But..., Or..., So...) must NOT trigger
    for frag_idx, (en_frag, pl_frag) in enumerate([
        ("And...", r"{\i1}i...{\i0}"),
        ("But...", "ale..."),
        ("Or…", "albo…"),
        ("So...", "więc..."),
        ("And,", "oraz"),
        ("Wait...", "zaraz..."),
    ]):
        curr_frag = {
            "style": "Default",
            "speaker_name": "SpeakerA",
            "start_ms": 3400,
            "end_ms": 4600,
            "en": en_frag,
            "pl": pl_frag,
            "is_internal_monologue": False,
        }
        assert MultimodalTranslator._is_speaker_change_lowercase(prev_m, curr_frag) is False
        en_c = _write_ass(tmp_path / f"k10_frag_{frag_idx}.en.ass", [(1000, 3000, "Italics", "SpeakerA", "The ruler and his friend..."), (3400, 4600, "Default", "SpeakerA", en_frag)])
        pl_c = _write_ass(tmp_path / f"k10_frag_{frag_idx}.pl.ass", [(1000, 3000, "Italics", "SpeakerA", "Władca i jego przyjaciółka..."), (3400, 4600, "Default", "SpeakerA", pl_frag)])
        ev_c = _write_events(
            tmp_path / f"k10_frag_{frag_idx}_events.jsonl",
            [
                {"stage": "cli_init", "payload": {"paths": {"subs_file": f"k10_frag_{frag_idx}.en.ass"}, "models": {"f1": "gemini-4-hydrogen"}}},
                {"stage": "line_evolution", "payload": {"line_id": 0, "actor": "SpeakerA", "style": "Italics", "en_text": "The ruler and his friend...", "linter_pl": "Władca i jego przyjaciółka...", "is_internal_monologue": True}},
                {"stage": "line_evolution", "payload": {"line_id": 1, "actor": "SpeakerA", "style": "Default", "en_text": en_frag, "linter_pl": pl_frag, "is_internal_monologue": False}},
            ],
        )
        res_c = evaluate_episode_e1(ev_c, pl_c, en_c)
        assert not any(f["code"] == "LOWERCASE_AFTER_SENTENCE_END" for f in res_c["amber_flags"])


# ------------------------------------------------------------------------------
# 15. F2 (Commit 6/6, Z16-#19 @ 0.90): Real SeriesBible ASS#78-84 sequence at conf == 0.90
# ------------------------------------------------------------------------------
@pytest.mark.unit
def test_d2_resolve_line_addressee_real_series_bible_at_0_90(monkeypatch):
    from metadata import ExternalGenderResolver

    monkeypatch.setattr(ExternalGenderResolver, "resolve_character_gender", classmethod(lambda cls, *a, **k: None))
    bible_path = Path("series_memory") / "Sasaki_to_Pii_chan_2nd_Season_bible.json"
    bytes_before = bible_path.read_bytes()

    sb = SeriesBible(anime_title="Sasaki to Pii-chan 2nd Season")
    try:
        assert bible_path.read_bytes() == bytes_before  # 0 B write on disk

        # Sequence matching ASS#78-84 where lookback turn gets target_confidence == 0.90
        evs = [
            pysubs2.SSAEvent(start=393500, end=397000, style="Default", name="Hoshizaki", text="So you met them there?"),
            pysubs2.SSAEvent(start=397250, end=400210, style="Default", name="Sasaki", text="Oh, well, it's just..."),
            pysubs2.SSAEvent(start=400210, end=405520, style="Default", name="Hoshizaki", text="The chief told me not to pry into the events at the hotel, too..."),
            pysubs2.SSAEvent(start=405520, end=408930, style="Default", name="Hoshizaki", text="I have so many questions about you!"),
            pysubs2.SSAEvent(start=409240, end=411890, style="Default", name="Hoshizaki", text="If we're going to continue being partners,"),
            pysubs2.SSAEvent(start=411890, end=414230, style="Default", name="Hoshizaki", text=r"I need you to be a little \Nmore honest with me."),
            pysubs2.SSAEvent(start=415620, end=417710, style="Default", name="Shizuka", text="Is that your relationship, now?"),
        ]
        SceneDiscourseGraph.build_discourse_topology(evs, series_bible=sb)
        assert getattr(evs[5], "target_speaker", None) == "Sasaki"
        assert getattr(evs[5], "target_confidence", None) == pytest.approx(0.90, abs=1e-6)

        char_reg = {
            cname: (
                "mężczyzna"
                if str(cdata.get("gender", "")).upper() == "MALE"
                else ("kobieta" if str(cdata.get("gender", "")).upper() == "FEMALE" else "nieznana")
            )
            for cname, cdata in sb.characters.items()
        }
        tr = MultimodalTranslator.__new__(MultimodalTranslator)
        tr.character_registry = char_reg
        tr.series_bible = sb
        tr.scene_cuts_ms = []
        batch = [(i, ev, ev.text, "") for i, ev in enumerate(evs)]

        cat, lbl = tr._resolve_line_addressee(
            event=evs[5],
            raw_phase1_addressee=None,
            batch_events=batch,
            event_idx=5,
            clean_text=evs[5].text,
            orig_idx=5,
        )
        assert cat == "mężczyzna"
        assert lbl == "Sasaki (Mężczyzna)"
    finally:
        assert bible_path.read_bytes() == bytes_before


# ------------------------------------------------------------------------------
# 16. F3 (Commit 6/6): verify_historical_corpus detects CERTIFIED regression (AMBER or RED -> exit != 0)
# ------------------------------------------------------------------------------
@pytest.mark.unit
def test_f3_verify_historical_corpus_detects_certified_regression(tmp_path: Path, capsys):
    corpus_root = tmp_path / "corpus"
    ev_src = _write_events(
        tmp_path / "ep_events.jsonl",
        [
            {"stage": "cli_init", "payload": {"paths": {"subs_file": "ep.en.ass"}, "models": {"f1": "gemini-4-hydrogen"}}},
            {"stage": "line_evolution", "payload": {"line_id": 0, "actor": "SpeakerAlpha", "style": "Default", "en_text": "Hello!", "linter_pl": "Cześć!", "is_internal_monologue": False}},
            {"stage": "line_evolution", "payload": {"line_id": 1, "actor": "SpeakerBeta", "style": "Default", "en_text": "Ready?", "linter_pl": "Gotowy?", "is_internal_monologue": False}},
        ],
    )
    en_src = _write_ass(
        tmp_path / "ep.en.ass",
        [(0, 2000, "Default", "SpeakerAlpha", "Hello!"), (2000, 4000, "Default", "SpeakerBeta", "Ready?")],
    )
    pl_src = _write_ass(
        tmp_path / "ep.pl.ass",
        [(0, 2000, "Default", "SpeakerAlpha", "Cześć!"), (2000, 4000, "Default", "SpeakerBeta", "Gotowy?")],
    )

    manifest = import_episode_triple(
        events_path=ev_src,
        pl_path=pl_src,
        en_path=en_src,
        series="SynthSeries",
        ep="ep01_cert",
        cohort="CERTIFIED",
        corpus_root=corpus_root,
        git_head="cd9cc63",
    )
    assert manifest["gate_verdict"]["status"] == "GREEN"

    # (a) GREEN CERTIFIED passes with exit 0
    rc_ok = verify_corpus_main(["--corpus-root", str(corpus_root)])
    out_ok = capsys.readouterr().out
    assert rc_ok == 0
    assert "1 episodes: 1 GREEN, 0 regressions" in out_ok
    assert "CORPUS VERDICT: PASS" in out_ok

    # (b) Introducing AMBER flag into CERTIFIED episode triggers CERTIFIED_REGRESSION and exit != 0
    ep_pl_dst = Path(manifest["manifest_path"]).parent / "ep.pl.ass"
    _write_ass(
        ep_pl_dst,
        [(0, 2000, "Default", "SpeakerAlpha", "Cześć!"), (2000, 4000, "Default", "SpeakerBeta", "gotowy?")],
    )
    rep_amber = verify_corpus(corpus_root=corpus_root)
    assert rep_amber["exit_code"] == 1
    assert len(rep_amber["certified_regressions"]) == 1
    assert rep_amber["certified_regressions"][0]["certified_regression"] is True
    rc_amber = verify_corpus_main(["--corpus-root", str(corpus_root)])
    out_amber = capsys.readouterr().out
    assert rc_amber != 0
    assert "CERTIFIED_REGRESSION" in out_amber
    assert "CORPUS VERDICT: FAIL" in out_amber

    # (c) Introducing RED flag (HTML tag leak) also triggers exit != 0
    _write_ass(
        ep_pl_dst,
        [(0, 2000, "Default", "SpeakerAlpha", "<i>Cześć!</i>"), (2000, 4000, "Default", "SpeakerBeta", "Gotowy?")],
    )
    rc_red = verify_corpus_main(["--corpus-root", str(corpus_root)])
    out_red = capsys.readouterr().out
    assert rc_red != 0
    assert "CERTIFIED_REGRESSION" in out_red
    assert "HTML_TAG_LEAK" in out_red

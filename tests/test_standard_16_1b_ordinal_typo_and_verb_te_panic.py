# -*- coding: utf-8 -*-
"""
Standard 16.1b: Regression tests covering:
1. find_unique_p0_typo_match ordinal extra suffix guard (uppercase letter suffixes, digits,
   separators, generic role labels, and >=2 indexed prefix families).
2. True P0 proper-name typo matching preservation & SceneDiscourseGraph speaker isolation.
3. AudioProsodyEngine.detect_emotional_breakdown exclusion of benefactive/aspectual -te
   verb constructions while preserving genuine panic pleas.
"""
import pysubs2
import pytest


def _p0_rec(name: str, gender: str = "MALE"):
    return {
        "name": name,
        "gender": gender,
        "has_verified_gender": True,
        "priority": "P0",
        "confidence": 0.98,
        "source": "anilist",
        "aliases": [name],
    }


# =============================================================================
# 1. find_unique_p0_typo_match: ordinal suffix & generic actor guards
# =============================================================================


@pytest.mark.unit
def test_16_1b_typo_match_blocks_uppercase_ordinal_suffixes():
    from series_memory import find_unique_p0_typo_match

    chars = {"CLUBMEMC": _p0_rec("CLUBMEMC", "MALE")}
    assert find_unique_p0_typo_match("CLUBMEMA", chars) is None
    assert find_unique_p0_typo_match("CLUBMEMB", chars) is None
    # Symmetric check: B vs D / F / H
    chars_f = {"MEMBERF": _p0_rec("MEMBERF", "FEMALE")}
    assert find_unique_p0_typo_match("MEMBERA", chars_f) is None
    assert find_unique_p0_typo_match("MEMBERB", chars_f) is None


@pytest.mark.unit
def test_16_1b_typo_match_blocks_generic_digits_separators_and_prefix_families():
    from series_memory import find_unique_p0_typo_match

    # Generic role with space + digit
    assert find_unique_p0_typo_match("GUARD 1", {"GUARD 2": _p0_rec("GUARD 2", "MALE")}) is None
    # Non-generic label with trailing digit
    assert find_unique_p0_typo_match("UNIT1", {"UNIT2": _p0_rec("UNIT2", "MALE")}) is None
    # Separator before single-char suffix (space / underscore / hyphen)
    assert find_unique_p0_typo_match("SQUAD A", {"SQUAD B": _p0_rec("SQUAD B", "MALE")}) is None
    assert find_unique_p0_typo_match("SQUAD_A", {"SQUAD_B": _p0_rec("SQUAD_B", "MALE")}) is None
    assert find_unique_p0_typo_match("SQUAD-1", {"SQUAD-2": _p0_rec("SQUAD-2", "MALE")}) is None
    # Indexed family of >=2 keys sharing prefix (both P0, and mixed P0 + P1/mixed-case)
    family_p0 = {
        "TEAMXA": _p0_rec("TEAMXA", "MALE"),
        "TEAMXB": _p0_rec("TEAMXB", "MALE"),
    }
    assert find_unique_p0_typo_match("TEAMXC", family_p0) is None
    assert find_unique_p0_typo_match("TEAMXA", family_p0) is None

    family_mixed_case = {
        "TeamXA": _p0_rec("TeamXA", "MALE"),
        "TeamXB": {"name": "TeamXB", "gender": "UNKNOWN", "priority": "P2", "has_verified_gender": False},
    }
    assert find_unique_p0_typo_match("TeamXC", family_mixed_case) is None


@pytest.mark.unit
def test_16_1b_typo_match_preserves_genuine_proper_name_typos():
    from series_memory import find_unique_p0_typo_match

    chars = {
        "Alexander": _p0_rec("Alexander", "MALE"),
        "Katarina": _p0_rec("Katarina", "FEMALE"),
        "Marcus": _p0_rec("Marcus", "MALE"),
    }
    m1 = find_unique_p0_typo_match("Alexnder", chars)
    assert m1 is not None and m1[0] == "Alexander"

    m2 = find_unique_p0_typo_match("Katrina", chars)
    assert m2 is not None and m2[0] == "Katarina"

    # Mixed-case proper noun with single-char typo at the end (no family, no digit, not ALL-CAPS)
    m3 = find_unique_p0_typo_match("Marcuz", chars)
    assert m3 is not None and m3[0] == "Marcus"


@pytest.mark.unit
def test_16_1b_scene_discourse_preserves_distinct_ordinal_speaker_name(tmp_path):
    from scene_discourse import SceneDiscourseGraph
    from series_memory import SeriesBible

    sb = SeriesBible(anime_title="SeriaOrdinal161b", storage_dir=tmp_path)
    sb.data["characters"] = {
        "CLUBMEMC": _p0_rec("CLUBMEMC", "MALE"),
    }

    ev = pysubs2.SSAEvent(start=1000, end=2500, style="Default", name="CLUBMEMA", text="Let's go.")
    telem = SceneDiscourseGraph.arbitrate_event_telemetry(
        event=ev,
        series_bible=sb,
        raw_actor="CLUBMEMA",
    )
    assert telem["speaker_name"] == "CLUBMEMA"
    assert telem["speaker_name"] != "CLUBMEMC"
    assert telem["speaker_p0_verified"] is False


# =============================================================================
# 2. AudioProsodyEngine: benefactive/aspectual -te verb guard vs genuine panic
# =============================================================================


@pytest.mark.unit
def test_16_1b_prosody_excludes_benefactive_and_aspectual_verb_te_constructions():
    from prosody_engine import AudioProsodyEngine

    benign_utterances = (
        "だから助けてやりたいって気持ちがないと言ったら嘘になる",
        "助けてあげたい",
        "助けてくれた",
        "助けてもらった",
        "助けてほしいだけなんだ",
        "やめておこう",
        "やめておくよ",
        "やめてしまった",
        "やめているんだ",
        "tasukete yaritai",
        "tasukete agetai",
        "tasukete kureta",
        "tasukete moratta",
        "yamete okou",
        "yamete shimatta",
    )
    for jp in benign_utterances:
        res = AudioProsodyEngine.detect_emotional_breakdown(prosody_tag="", whisper_text=jp)
        assert res is None, f"False panic alert on benefactive/aspectual JP '{jp}': {res}"


@pytest.mark.unit
def test_16_1b_prosody_preserves_genuine_verb_te_panic_pleas():
    from prosody_engine import AudioProsodyEngine

    panic_utterances = (
        "助けて、誰か！",
        "助けて！",
        "たすけて…",
        "タスケテ！",
        "tasukete... kowai...",
        "yamete kudasai",
        "やめて！",
        "ヤメテ！",
    )
    for jp in panic_utterances:
        res = AudioProsodyEngine.detect_emotional_breakdown(prosody_tag="", whisper_text=jp)
        assert res is not None and "PRYMAT AFEKTU" in res, f"Missed genuine panic plea '{jp}'"

# -*- coding: utf-8 -*-
r"""
Deterministyczne testy jednostkowe dla tools/corpus_audit_completeness.py (Faza A1).
100% Z1-pure, 0.00 PLN, całkowicie syntetyczne dane w tmp_path (bez dostępu do E:\).
"""

import json
from pathlib import Path
import sys

TOOLS_DIR = Path(__file__).resolve().parent.parent / "tools"
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

import corpus_audit_completeness as cac


def test_ast_inventory_extracts_module_and_nested_collections_and_lock_status(tmp_path: Path):
    """Weryfikuje ekstrakcję frozenset/set/list/tuple w modułach/klasach/funkcjach oraz lock_status."""
    (tmp_path / "avt_linter.py").write_text(
        "# Wyjątki rzeczownikowe na -łem\n"
        "# Druga linia opisu\n"
        "NON_VERBS_ON_LEM = frozenset({'ciałem', 'kołem', 'masłem', 'dziełem'})\n"
        "TOO_SMALL = ['raz', 'dwa', 'trzy']\n\n"
        "class Helper:\n"
        "    NESTED_TUPLE = ('jeden', 'dwa', 'trzy', 'cztery')\n"
        "    def run(self, tok):\n"
        "        local_set = {'alfa', 'beta', 'gamma', 'delta'}\n"
        "        if tok in ['pięć', 'sześć', 'siedem', 'osiem']:\n"
        "            return local_set\n"
        "        return set()\n",
        encoding="utf-8",
    )
    (tmp_path / "scene_discourse.py").write_text(
        "PL_NON_VERB_CIE_WORDS = {'życie', 'picie', 'bicie', 'mycie'}\n",
        encoding="utf-8",
    )
    (tmp_path / "translator.py").write_text(
        "def process():\n"
        "    flags = ['opcja_a', 'opcja_b', 'opcja_c', 'opcja_d']\n"
        "    return flags\n",
        encoding="utf-8",
    )
    (tmp_path / "tools").mkdir()
    (tmp_path / "tools" / "audit_e1_gate.py").write_text(
        "_CLUTTER_WORDS = frozenset({'och', 'uch', 'aha', 'hmm'})\n",
        encoding="utf-8",
    )

    # Pliki, które MUSZĄ zostać pominięte
    (tmp_path / "tools" / "corpus_ignored.py").write_text(
        "SKIPPED_LIST = ['aaaa', 'bbbb', 'cccc', 'dddd']\n",
        encoding="utf-8",
    )
    (tmp_path / "verify_dummy.py").write_text(
        "VERIFY_LIST = ['aaaa', 'bbbb', 'cccc', 'dddd']\n",
        encoding="utf-8",
    )
    (tmp_path / "test_system.py").write_text(
        "SYS_LIST = ['aaaa', 'bbbb', 'cccc', 'dddd']\n",
        encoding="utf-8",
    )
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "test_unit.py").write_text(
        "TEST_LIST = ['aaaa', 'bbbb', 'cccc', 'dddd']\n",
        encoding="utf-8",
    )
    (tmp_path / "Artefakty").mkdir()
    (tmp_path / "Artefakty" / "report_helper.py").write_text(
        "ART_LIST = ['aaaa', 'bbbb', 'cccc', 'dddd']\n",
        encoding="utf-8",
    )

    inv = cac.build_ast_inventory(tmp_path)
    scanned = set(inv["scanned_files_list"])
    assert scanned == {"avt_linter.py", "scene_discourse.py", "translator.py", "tools/audit_e1_gate.py"}

    by_name = {c["name"]: c for c in inv["collections"]}
    assert "TOO_SMALL" not in by_name
    assert "SKIPPED_LIST" not in by_name
    assert "VERIFY_LIST" not in by_name
    assert "SYS_LIST" not in by_name
    assert "TEST_LIST" not in by_name
    assert "ART_LIST" not in by_name

    lem = by_name["NON_VERBS_ON_LEM"]
    assert lem["file"] == "avt_linter.py"
    assert lem["scope"] == "module"
    assert lem["kind"] == "frozenset"
    assert lem["size"] == 4
    assert lem["lock_status"] == cac.LOCK_Z16
    assert "Wyjątki rzeczownikowe" in lem["comment"]

    nested_tuple = by_name["NESTED_TUPLE"]
    assert nested_tuple["scope"] == "Helper"
    assert nested_tuple["kind"] == "tuple"

    local_set = by_name["local_set"]
    assert local_set["scope"] == "Helper.run"
    assert local_set["kind"] == "set"

    inline_lists = [c for c in inv["collections"] if c["name"].startswith("<inline:list@")]
    assert len(inline_lists) == 1
    assert inline_lists[0]["scope"] == "Helper.run"

    assert by_name["PL_NON_VERB_CIE_WORDS"]["lock_status"] == cac.LOCK_DEF02
    assert by_name["flags"]["lock_status"] == cac.LOCK_EDITABLE
    assert by_name["_CLUTTER_WORDS"]["lock_status"] == cac.LOCK_EDITABLE


def test_domain_classifier_separates_class_a_b_c():
    """Weryfikuje deterministyczną klasyfikację do Klas A, B i C."""
    class_a_samples = [
        {"name": "NON_VERBS_ON_LEM", "items_lower": ["ciałem", "kołem", "masłem", "dziełem"]},
        {"name": "_NA_ACCUSATIVE_AMBIGUOUS_HEADS", "items_lower": ["plac", "zamek", "most", "rynek"]},
        {"name": "_SENTENCE_START_NON_NAME_WORDS", "items_lower": ["nie", "tak", "może", "dlaczego"]},
        {"name": "FEMALE_ROLE_KEYWORDS", "items_lower": ["lekarka", "uczennica", "malarka", "pisarka"]},
    ]
    for sample in class_a_samples:
        cls, _ = cac.classify_collection_domain(sample)
        assert cls == cac.CLASS_A_OPEN_LINGUISTIC, f"Expected Class A for {sample['name']}"

    class_b_samples = [
        {"name": "valid_cmds", "items_lower": ["an", "pos", "move", "clip", "bord"]},
        {"name": "_BRIEF_DECL_CASE_ORDER", "items_lower": ["m", "d", "c", "b", "n", "ms", "w"]},
        {"name": "TIER_1_PILLARS", "items_lower": ["filar_1", "filar_2", "filar_3", "filar_4"]},
        {"name": "_ACTOR_MODE_TOKENS", "items_lower": ["na", "fb", "ff", "offscreen"]},
        {"name": "NO_BREAK_AFTER", "items_lower": ["w", "z", "do", "na", "o", "od"]},
        {"name": "VIDEO_EXTENSIONS", "items_lower": [".mkv", ".mp4", ".avi", ".webm"]},
    ]
    for sample in class_b_samples:
        cls, _ = cac.classify_collection_domain(sample)
        assert cls == cac.CLASS_B_CLOSED_TECHNICAL, f"Expected Class B for {sample['name']}"

    class_c_samples = [
        {"name": "VOCATIVE_OUTWARD_TITLES", "items_lower": ["panie", "pani", "mistrzu", "szefie"]},
        {"name": "_KINSHIP_RELATION_HEADS", "items_lower": ["ojciec", "matka", "brat", "siostra"]},
        {"name": "_CLUTTER_WORDS", "items_lower": ["och", "uch", "aha", "hmm"]},
        {"name": "aizuchi_keys", "items_lower": ["sou", "naruhodo", "tashika", "wakaru"]},
    ]
    for sample in class_c_samples:
        cls, _ = cac.classify_collection_domain(sample)
        assert cls == cac.CLASS_C_SEMI_OPEN_PRAGMATIC, f"Expected Class C for {sample['name']}"


def test_cross_module_divergence_detects_overlapping_fragmented_lists():
    """Wykrywa rozjechane kopie między modułami i wylicza union oraz brakujące tokeny w najmniejszej."""
    collections = [
        {
            "file": "mod_a.py",
            "lineno": 10,
            "scope": "module",
            "name": "NON_VERBS_ON_LEM",
            "kind": "frozenset",
            "size": 8,
            "items_lower": ["ciałem", "działem", "kołem", "masłem", "mydłem", "polem", "słupem", "światłem"],
            "lock_status": cac.LOCK_Z16,
            "domain_class": cac.CLASS_A_OPEN_LINGUISTIC,
        },
        {
            "file": "mod_b.py",
            "lineno": 20,
            "scope": "module",
            "name": "_MASC_NOUN_LEM_EXCEPTIONS",
            "kind": "frozenset",
            "size": 5,
            "items_lower": ["ciałem", "kołem", "masłem", "mydłem", "oknem"],
            "lock_status": cac.LOCK_EDITABLE,
            "domain_class": cac.CLASS_A_OPEN_LINGUISTIC,
        },
        {
            "file": "mod_c.py",
            "lineno": 30,
            "scope": "module",
            "name": "UNRELATED_EXTENSIONS",
            "kind": "set",
            "size": 4,
            "items_lower": [".ass", ".srt", ".mkv", ".mp4"],
            "lock_status": cac.LOCK_EDITABLE,
            "domain_class": cac.CLASS_B_CLOSED_TECHNICAL,
        },
    ]

    groups = cac.detect_cross_module_divergence(collections)
    assert len(groups) == 1
    grp = groups[0]
    assert grp["cross_file"] is True
    assert grp["copy_count"] == 2
    assert grp["union_size"] == 9
    assert grp["min_copy_size"] == 5
    assert grp["missing_in_smallest"] == 4
    assert {"działem", "polem", "słupem", "światłem"}.issubset(set(grp["missing_examples"]))


def _write_ass(path: Path, events: list) -> None:
    lines = [
        "[Script Info]",
        "ScriptType: v4.00+",
        "PlayResX: 1920",
        "PlayResY: 1080",
        "",
        "[V4+ Styles]",
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding",
        "Style: Default,Arial,48,&H00FFFFFF,&H000000FF,&H00000000,&H64000000,0,0,0,0,100,100,0,0,1,2,2,2,10,10,20,1",
        "Style: Sign,Arial,48,&H00FFFFFF,&H000000FF,&H00000000,&H64000000,0,0,0,0,100,100,0,0,1,2,2,8,10,10,20,1",
        "",
        "[Events]",
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
    ]
    for style, actor, text in events:
        lines.append(f"Dialogue: 0,0:00:01.00,0:00:03.00,{style},{actor},0,0,0,,{text}")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def _write_synthetic_repo(repo_dir: Path) -> None:
    (repo_dir / "avt_linter.py").write_text(
        "NON_VERBS_ON_LEM = frozenset({'ciałem', 'kołem', 'masłem', 'szkłem'})\n"
        "EXCLUDED_NOUNS_CIE = frozenset({'świecie', 'mieście', 'życie', 'błocie'})\n"
        "NON_VERBS_ON_ALA = frozenset({'skała', 'chwała', 'mała', 'biała'})\n"
        "NON_VERBS_ON_AL = frozenset({'kanał', 'wał', 'szał', 'kryształ'})\n",
        encoding="utf-8",
    )
    (repo_dir / "scene_discourse.py").write_text(
        "PL_NON_VERB_LEM_WORDS = {'ciałem', 'kołem', 'dziełem', 'piórem'}\n"
        "PL_NON_VERB_CIE_WORDS = {'życie', 'picie', 'bicie', 'mycie'}\n"
        "POLISH_COMMON_NOUN_LOCATIVE_HOMONYMS = {'mieście', 'świecie', 'powiecie', 'lecie'}\n",
        encoding="utf-8",
    )
    (repo_dir / "series_memory.py").write_text(
        "TOPONYMIC_INSTITUTION_HEAD_NOUNS = {'miasto', 'plac', 'zamek', 'pałac', 'las', 'wieża'}\n"
        "_NA_ACCUSATIVE_AMBIGUOUS_HEADS = frozenset({'plac', 'zamek', 'most', 'rynek'})\n"
        "_ACTOR_MODE_TOKENS = frozenset({'fb', 'na', 'off', 'whisper'})\n",
        encoding="utf-8",
    )
    (repo_dir / "style_matrix.py").write_text(
        "_NON_SPEAKER_TOP_ACTORS = frozenset({'sign', 'title', 'credits', 'staff'})\n",
        encoding="utf-8",
    )
    (repo_dir / "avt_formatter.py").write_text(
        "_SENTENCE_START_NON_NAME_WORDS = frozenset({'nie', 'tak', 'może', 'ale'})\n",
        encoding="utf-8",
    )
    (repo_dir / "profiler.py").write_text(
        "NON_VERB_INSTRUMENTALS = {'ciałem', 'kołem', 'strzałem', 'działem'}\n",
        encoding="utf-8",
    )
    (repo_dir / "tools").mkdir(exist_ok=True)
    (repo_dir / "tools" / "audit_e1_gate.py").write_text(
        "_MASC_NOUN_LEM_EXCEPTIONS = frozenset({'ciałem', 'kołem', 'masłem', 'krzesłem'})\n"
        "_PL_2P_CIE_WHITELIST = frozenset({'świecie', 'mieście', 'życie', 'życiem'})\n"
        "_CLUTTER_WORDS = frozenset({'och', 'aha', 'uh', 'hmm'})\n",
        encoding="utf-8",
    )


def test_corpus_probes_detect_uncovered_na_lem_cie_and_sentence_starts(tmp_path: Path):
    """Weryfikuje wszystkie 7 sond (w tym podwójną metrykę 'na', -łem, -cie, wielkie litery, znaki/wektory)."""
    repo_dir = tmp_path / "repo"
    repo_dir.mkdir()
    _write_synthetic_repo(repo_dir)

    sub1 = tmp_path / "ep01.pl.ass"
    events_1 = []
    for _ in range(3):
        events_1.extend([
            ("Default", "SpeakerA/FB", "Idziemy na plac i na pałac."),
            ("Default", "SpeakerA/customtag", "Później pójdziemy na dworzec."),
            ("Default", "SpeakerB (off)", "Z ciałem nie ma problemu, ale z węzłem już tak."),
            ("Default", "SpeakerB (newparen)", "Spotkamy się w mieście oraz w sekrecie."),
            ("Default", "SpeakerA", "Do kanał wpadła mała strzała i pod chmurał stała skała."),
            ("Default", "SpeakerA", "Naprawdę? Nie sądzę."),
            ("Default", "SpeakerA", "och"),
            ("Default", "SpeakerA", "spoko"),
            # Znak i wektor muszą zostać pominięte przez sondy leksykalne
            ("Sign", "Sign", "Z widłem w gruncie na dworzec"),
            ("Default", "SpeakerA", r"{\p1}m 0 0 l 100 0 100 100 z widłem na balkon{\p0}"),
        ])
    # Dodatkowe wystąpienia małą literą w środku zdania (>= 20x niż "Naprawdę?" = 3x => 60+)
    for _ in range(65):
        events_1.append(("Default", "SpeakerA", "To naprawdę działa bardzo dobrze."))
    _write_ass(sub1, events_1)

    # Drugi odcinek wczytany z extracted/extract_state.jsonl (MKV bez ext_pl_path)
    sub2 = tmp_path / "ep02.extracted.ass"
    _write_ass(sub2, [
        ("Default", "SpeakerC/customtag", "Z węzłem i z ciałem w sekrecie na dworzec."),
        ("Default", "SpeakerC", "Idziemy na pałac i na plac."),
        ("Default", "SpeakerC", "spoko"),
        ("Default", "SpeakerC", "och"),
    ])
    ex_dir = tmp_path / "extracted"
    ex_dir.mkdir()
    (ex_dir / "extract_state.jsonl").write_text(
        json.dumps({
            "record_key": "ep02.mkv",
            "status": "ok",
            "pl_path": str(sub2),
        }) + "\n",
        encoding="utf-8",
    )

    index_path = tmp_path / "corpus_index.jsonl"
    index_path.write_text(
        "\n".join([
            json.dumps({"record_key": "ep01.ass", "ext_pl_path": str(sub1)}),
            json.dumps({"record_key": "ep02.mkv", "ext_pl_path": None}),
        ]) + "\n",
        encoding="utf-8",
    )

    inv = cac.build_ast_inventory(repo_dir)
    scan_data = cac.scan_corpus_for_probes(
        index_path=index_path,
        extracted_dir=ex_dir,
        known_actor_tokens={"fb", "na", "off", "whisper", "sign", "title", "credits", "staff"},
    )
    probes = cac.evaluate_probes(scan_data, repo_inventory=inv, fallback_repo_root=repo_dir, min_freq=3)

    # 1. -łem po przyimku narzędnika ('ciałem' pokryte, 'węzłem' niepokryte; 'widłem' ze Sign/\p1 pominięte)
    p_lem = probes["after_inst_prep_lem"]
    lem_missing = {x["word"] for x in p_lem["top_missing"]}
    assert "węzłem" in lem_missing
    assert "widłem" not in lem_missing
    assert p_lem["covered_types"] >= 1

    # 2. -cie po przyimku ('mieście' pokryte, 'sekrecie' niepokryte; 'gruncie' ze Sign pominięte)
    p_cie = probes["after_loc_acc_prep_cie"]
    cie_missing = {x["word"] for x in p_cie["top_missing"]}
    assert "sekrecie" in cie_missing
    assert "gruncie" not in cie_missing

    # 3. -ała / -ał po przyimku
    p_ala = probes["after_prep_ala_al"]
    ala_missing = {x["word"] for x in p_ala["top_missing"]}
    assert "chmurał" in ala_missing

    # 4a & 4b. Podwójna metryka po 'na'
    p_na_topo = probes["after_na_toponymic"]
    assert {x["word"] for x in p_na_topo["top_missing"]} == {"pałac"}
    assert p_na_topo["covered_types"] == 1  # 'plac'

    p_na_corp = probes["after_na_corpus_masc_inanimate"]
    na_corp_missing = {x["word"] for x in p_na_corp["top_missing"]}
    assert {"pałac", "dworzec"}.issubset(na_corp_missing)
    assert "balkon" not in na_corp_missing  # pochodziło z linii wektorowej \p1

    # 5. Wielka litera na początku zdania z >=20x częstością małą literą w środku zdania
    p_sent = probes["sentence_start_cap"]
    sent_missing = {x["word"] for x in p_sent["top_missing"]}
    assert "naprawdę" in sent_missing

    # 6. Izolowane 1-wyrazowe kwestie
    p_iso = probes["isolated_1word_utterances"]
    assert {x["word"] for x in p_iso["top_missing"]} == {"spoko"}
    assert p_iso["covered_types"] >= 1  # 'och'

    # 7. Segmenty kolumny Name ('/' i '(...)')
    p_act = probes["actor_tags_slash_and_paren"]
    act_missing = {x["word"] for x in p_act["top_missing"]}
    assert {"customtag", "newparen"}.issubset(act_missing)
    assert "speakera" not in act_missing


def test_end_to_end_generates_json_and_markdown_report(tmp_path: Path):
    """Weryfikuje pełne wywołanie CLI (main) i wygenerowanie raportów JSON + Markdown."""
    repo_dir = tmp_path / "repo"
    repo_dir.mkdir()
    _write_synthetic_repo(repo_dir)

    sub = tmp_path / "ep01.pl.ass"
    _write_ass(sub, [
        ("Default", "SpeakerA/fb", "Idziemy na plac oraz na pałac z kołem i z węzłem."),
        ("Default", "SpeakerA/custommode", "W mieście oraz w sekrecie było cicho."),
        ("Default", "SpeakerA", "Idziemy na plac oraz na pałac z kołem i z węzłem."),
        ("Default", "SpeakerA/custommode", "W mieście oraz w sekrecie było cicho."),
    ])
    index_path = tmp_path / "corpus_index.jsonl"
    index_path.write_text(json.dumps({"record_key": "ep01", "ext_pl_path": str(sub)}) + "\n", encoding="utf-8")
    out_dir = tmp_path / "out"

    rc = cac.main([
        "--repo-root", str(repo_dir),
        "--index", str(index_path),
        "--out-dir", str(out_dir),
        "--limit-episodes", "10",
        "--min-freq", "2",
    ])
    assert rc == 0

    json_file = out_dir / "completeness_findings.json"
    md_file = out_dir / "raport_kompletnosci_lat.md"
    assert json_file.exists()
    assert md_file.exists()

    payload = json.loads(json_file.read_text(encoding="utf-8"))
    assert payload["schema_version"] == "1.0"
    assert payload["corpus_stats"]["episodes_scanned"] == 1
    assert payload["ast_summary"]["total_collections"] > 0
    assert len(payload["divergence_groups"]) >= 2  # grupy -łem i -cie
    assert len(payload["class_a_catalog"]) > 0
    assert any(item["recommendation"] == "REPLACE_WITH_RULE" for item in payload["class_a_catalog"])

    md_text = md_file.read_text(encoding="utf-8")
    assert "## 1. Podsumowanie skanu AST" in md_text
    assert "## 2. Cross-Module Divergence" in md_text
    assert "## 3. Empiryczne Sondy Korpusowe" in md_text
    assert "## 4. Katalog Kolekcji Klasy A" in md_text
    assert "after_na_toponymic" in md_text
    assert "after_na_corpus_masc_inanimate" in md_text
    assert "węzłem" in md_text
    assert "sekrecie" in md_text


def test_b2_10_completeness_probes_include_ssot_and_report_rule_replaced_after_na(tmp_path: Path):
    """B2-10: Probes include series_memory.py SSOTs for -łem/-cie and report RULE_REPLACED for after_na_toponymic."""
    repo_dir = tmp_path / "repo_ssot"
    repo_dir.mkdir()
    (repo_dir / "series_memory.py").write_text(
        "POLISH_NON_VERB_LEM_SSOT = frozenset({'węzłem', 'ciałem', 'kołem', 'stołem', 'tłem'})\n"
        "POLISH_NON_VERB_CIE_SSOT = frozenset({'sekrecie', 'mieście', 'porcie', 'świecie', 'locie'})\n"
        "TOPONYMIC_INSTITUTION_HEAD_NOUNS = {'plac', 'pałac', 'las', 'port', 'zamek'}\n",
        encoding="utf-8",
    )
    sub = tmp_path / "ep_ssot.pl.ass"
    _write_ass(sub, [
        ("Default", "SpeakerA", "Z węzłem i z ciałem w sekrecie w mieście na plac i na pałac."),
        ("Default", "SpeakerA", "Z węzłem i z ciałem w sekrecie w mieście na plac i na pałac."),
        ("Default", "SpeakerA", "Z węzłem i z ciałem w sekrecie w mieście na plac i na pałac."),
    ])
    idx = tmp_path / "idx_ssot.jsonl"
    idx.write_text(json.dumps({"record_key": "ep_ssot", "ext_pl_path": str(sub)}) + "\n", encoding="utf-8")

    inv = cac.build_ast_inventory(repo_dir)
    scan_data = cac.scan_corpus_for_probes(index_path=idx, extracted_dir=None, known_actor_tokens={"fb"})
    probes = cac.evaluate_probes(scan_data, repo_inventory=inv, fallback_repo_root=repo_dir, min_freq=2)

    p_lem = probes["after_inst_prep_lem"]
    assert "POLISH_NON_VERB_LEM_SSOT" in p_lem["list_name"]
    assert "series_memory.py:POLISH_NON_VERB_LEM_SSOT" in p_lem["variants"]
    assert p_lem["uncovered_types"] == 0

    p_cie = probes["after_loc_acc_prep_cie"]
    assert "POLISH_NON_VERB_CIE_SSOT" in p_cie["list_name"]
    assert "series_memory.py:POLISH_NON_VERB_CIE_SSOT" in p_cie["variants"]
    assert p_cie["uncovered_types"] == 0

    p_na = probes["after_na_toponymic"]
    assert p_na["status"] == "RULE_REPLACED"
    assert "RULE_REPLACED" in p_na["list_name"]
    assert p_na["uncovered_types"] == 0


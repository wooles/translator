# -*- coding: utf-8 -*-
"""
Unit tests for Phase A (A1-A4) offline corpus audit tools:
- tools/corpus_index.py
- tools/corpus_extract.py
- tools/corpus_audit_code.py

100% Z1-pure, synthetic tmp_path fixtures only (zero E:\\ access, zero network calls).
"""

from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace

import pysubs2

_TOOLS_DIR = str(Path(__file__).resolve().parent.parent / "tools")
if _TOOLS_DIR not in sys.path:
    sys.path.insert(0, _TOOLS_DIR)

import avt_formatter
import corpus_audit_code
import corpus_extract
import corpus_index


def _make_ass(path: Path, lines: list[tuple[int, int, str, str, str]], extra_styles: dict | None = None) -> Path:
    subs = pysubs2.SSAFile()
    if extra_styles:
        for st_name, st_obj in extra_styles.items():
            subs.styles[st_name] = st_obj
    for st, en, style, actor, text in lines:
        subs.append(pysubs2.SSAEvent(start=st, end=en, style=style, name=actor, text=text))
    path.parent.mkdir(parents=True, exist_ok=True)
    subs.save(str(path), encoding="utf-8")
    return path


def test_corpus_index_detects_pl_en_and_matches_external_subs(tmp_path, monkeypatch):
    root = tmp_path / "corpus"
    out_dir = tmp_path / "out"

    # Series A: MKV + adjacent Polish external .ass -> EXT_PL_PLUS_MKV_ENG (forced ENG must be skipped!)
    s_a = root / "SeriesAlpha"
    s_a.mkdir(parents=True)
    mkv_a = s_a / "SeriesAlpha_01.mkv"
    mkv_a.write_bytes(b"fake-mkv-a")
    _make_ass(
        s_a / "SeriesAlpha_01.ass",
        [
            (1000, 3000, "Default", "SpeakerA", "Nie wiem, dlaczego tutaj przyszłaś, ale dziękuję."),
            (3500, 6000, "Default", "SpeakerB", "Wszystko będzie dobrze, jeśli teraz wrócisz do domu."),
        ],
    )

    # Series B: MKV without external sub, dual full ENG + POL inside container -> MKV_DUAL_ENG_POL
    s_b = root / "SeriesBeta"
    s_b.mkdir(parents=True)
    mkv_b = s_b / "SeriesBeta_01.mkv"
    mkv_b.write_bytes(b"fake-mkv-b")

    # Series C: Standalone English external .ass + forced-only MKV -> OTHER (must not pair forced as full)
    s_c = root / "SeriesGamma"
    s_c.mkdir(parents=True)
    mkv_c = s_c / "SeriesGamma_01.mkv"
    mkv_c.write_bytes(b"fake-mkv-c")
    _make_ass(
        s_c / "SeriesGamma_01.en.ass",
        [
            (1000, 3000, "Default", "SpeakerA", "I don't know what you are going to do about this."),
            (3500, 6000, "Default", "SpeakerB", "We should really check where they went yesterday."),
        ],
    )

    def _fake_probe(mkv_path: Path, ffprobe_bin=None, timeout_s=20):
        name = mkv_path.name
        if name == "SeriesAlpha_01.mkv":
            return [
                {"index": 2, "sub_order": 0, "codec_name": "ass", "language": "eng", "title": "English (Forced)", "forced": 1},
                {"index": 3, "sub_order": 1, "codec_name": "ass", "language": "eng", "title": "English", "forced": 0},
                {"index": 4, "sub_order": 2, "codec_name": "hdmv_pgs_subtitle", "language": "pol", "title": "Polish PGS", "forced": 0},
            ], None
        if name == "SeriesBeta_01.mkv":
            return [
                {"index": 2, "sub_order": 0, "codec_name": "ass", "language": "eng", "title": "English Signs/Songs", "forced": 0},
                {"index": 3, "sub_order": 1, "codec_name": "subrip", "language": "eng", "title": "English", "forced": 0},
                {"index": 4, "sub_order": 2, "codec_name": "ass", "language": "pol", "title": "Polish", "forced": 0},
            ], None
        return [
            {"index": 2, "sub_order": 0, "codec_name": "ass", "language": "eng", "title": "English (Forced)", "forced": 1},
        ], None

    monkeypatch.setattr(corpus_index, "probe_mkv_subtitle_tracks", _fake_probe)

    summary = corpus_index.build_corpus_index(
        root_dir=root,
        out_dir=out_dir,
        probe_mkv=True,
        workers=2,
        ffprobe_bin="fake_ffprobe",
    )
    assert summary["total_records"] == 3
    assert summary["pattern_counts"]["EXT_PL_PLUS_MKV_ENG"] == 1
    assert summary["pattern_counts"]["MKV_DUAL_ENG_POL"] == 1
    assert summary["pattern_counts"]["OTHER"] == 1
    assert summary["ext_sub_language_counts"]["PL"] == 1
    assert summary["ext_sub_language_counts"]["EN"] == 1

    records = [json.loads(l) for l in (out_dir / "corpus_index.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
    by_series = {r["series_folder"]: r for r in records}
    assert by_series["SeriesAlpha"]["mkv_eng_track"]["index"] == 3
    assert by_series["SeriesAlpha"]["mkv_pol_track"] is None
    assert by_series["SeriesBeta"]["mkv_eng_track"]["index"] == 3
    assert by_series["SeriesBeta"]["mkv_pol_track"]["index"] == 4
    assert by_series["SeriesGamma"]["mkv_eng_track"] is None
    assert by_series["SeriesGamma"]["is_forced_only_eng"] is True


def test_corpus_index_resume_skips_unchanged_files(tmp_path, monkeypatch):
    root = tmp_path / "corpus"
    out_dir = tmp_path / "out"
    s_dir = root / "SeriesResume"
    s_dir.mkdir(parents=True)
    mkv = s_dir / "Ep01.mkv"
    mkv.write_bytes(b"fake-mkv-resume")
    _make_ass(
        s_dir / "Ep01.ass",
        [(1000, 3000, "Default", "SpeakerA", "Nie martw się, wszystko będzie dzisiaj w porządku.")],
    )

    probe_calls = []

    def _counting_probe(mkv_path: Path, ffprobe_bin=None, timeout_s=20):
        probe_calls.append(mkv_path.name)
        return [{"index": 2, "sub_order": 0, "codec_name": "ass", "language": "eng", "title": "English", "forced": 0}], None

    monkeypatch.setattr(corpus_index, "probe_mkv_subtitle_tracks", _counting_probe)

    sum1 = corpus_index.build_corpus_index(root_dir=root, out_dir=out_dir, probe_mkv=True, workers=1, resume=False)
    assert sum1["processed_new"] == 1
    assert sum1["skipped_resume"] == 0
    assert len(probe_calls) == 1

    # Second run with --resume must skip unchanged (size, mtime_ns) without re-probing
    sum2 = corpus_index.build_corpus_index(root_dir=root, out_dir=out_dir, probe_mkv=True, workers=1, resume=True)
    assert sum2["processed_new"] == 0
    assert sum2["skipped_resume"] == 1
    assert len(probe_calls) == 1


def test_corpus_extract_builds_track_plan_and_resumes(tmp_path, monkeypatch):
    idx_path = tmp_path / "corpus_index.jsonl"
    out_dir = tmp_path / "extracted"
    mkv1 = tmp_path / "ep1.mkv"
    mkv2 = tmp_path / "ep2.mkv"
    ext_pl1 = tmp_path / "ep1.ass"
    mkv1.write_bytes(b"mkv1")
    mkv2.write_bytes(b"mkv2")
    ext_pl1.write_text("[Script Info]\n", encoding="utf-8")

    records = [
        {
            "record_key": str(mkv1).lower(),
            "episode_id": "ep1id0000001",
            "series_id": "ser1id000001",
            "series_folder": "SeriesOne",
            "video_path": str(mkv1),
            "video_ext": ".mkv",
            "ext_pl_path": str(ext_pl1),
            "ext_en_path": None,
            "pattern": "EXT_PL_PLUS_MKV_ENG",
            "mkv_eng_track": {"index": 2, "sub_order": 0, "codec_name": "ass", "language": "eng", "title": "English", "forced": 0},
            "mkv_pol_track": None,
        },
        {
            "record_key": str(mkv2).lower(),
            "episode_id": "ep2id0000002",
            "series_id": "ser2id000002",
            "series_folder": "SeriesTwo",
            "video_path": str(mkv2),
            "video_ext": ".mkv",
            "ext_pl_path": None,
            "ext_en_path": None,
            "pattern": "MKV_DUAL_ENG_POL",
            "mkv_eng_track": {"index": 2, "sub_order": 0, "codec_name": "ass", "language": "eng", "title": "English", "forced": 0},
            "mkv_pol_track": {"index": 3, "sub_order": 1, "codec_name": "subrip", "language": "pol", "title": "Polish", "forced": 0},
        },
    ]
    idx_path.write_text("\n".join(json.dumps(r) for r in records) + "\n", encoding="utf-8")

    # Verify track plans directly
    p1 = corpus_extract.build_extraction_plan(records[0], out_dir, mode="pairs")
    assert p1 is not None and [t["lang_key"] for t in p1["tracks"]] == ["en"]
    p2 = corpus_extract.build_extraction_plan(records[1], out_dir, mode="pairs")
    assert p2 is not None and [t["lang_key"] for t in p2["tracks"]] == ["en", "pl"]
    assert p2["tracks"][0]["out_path"].endswith(".en.ass")
    assert p2["tracks"][1]["out_path"].endswith(".pl.srt")

    extract_cmds = []

    def _fake_run(cmd, **kwargs):
        exe = str(cmd[0])
        if "mkvmerge" in exe:
            mkv_name = Path(cmd[2]).name
            if mkv_name == "ep1.mkv":
                payload = {
                    "tracks": [
                        {"id": 2, "type": "subtitles", "codec": "SubStationAlpha", "properties": {"codec_id": "S_TEXT/ASS", "language": "eng", "track_name": "English", "forced_track": False}},
                    ]
                }
            else:
                payload = {
                    "tracks": [
                        {"id": 4, "type": "subtitles", "codec": "SubStationAlpha", "properties": {"codec_id": "S_TEXT/ASS", "language": "eng", "track_name": "English", "forced_track": False}},
                        {"id": 9, "type": "subtitles", "codec": "SubRip/SRT", "properties": {"codec_id": "S_TEXT/UTF8", "language": "pol", "track_name": "Polish", "forced_track": False}},
                    ]
                }
            return SimpleNamespace(returncode=0, stdout=json.dumps(payload), stderr="")
        if "mkvextract" in exe:
            extract_cmds.append(cmd)
            # Create extracted outputs on disk
            for spec in cmd[3:]:
                _, target = spec.split(":", 1)
                tp = Path(target)
                tp.parent.mkdir(parents=True, exist_ok=True)
                tp.write_text("extracted-subtitle-content\n", encoding="utf-8")
            return SimpleNamespace(returncode=0, stdout="", stderr="")
        raise AssertionError(f"Unexpected command: {cmd}")

    monkeypatch.setattr(subprocess, "run", _fake_run)

    st1 = corpus_extract.run_corpus_extraction(
        index_path=idx_path,
        out_dir=out_dir,
        mode="pairs",
        workers=1,
        resume=False,
        mkvmerge_bin="fake_mkvmerge",
        mkvextract_bin="fake_mkvextract",
        ffmpeg_bin=None,
    )
    assert st1["extracted_ok"] == 2
    assert st1["errors"] == 0
    # Dual MKV extracted both tracks in a single mkvextract invocation!
    assert len(extract_cmds) == 2
    assert len(extract_cmds[0][3:]) == 1
    assert len(extract_cmds[1][3:]) == 2

    # Second run with --resume must skip both without invoking mkvextract again
    st2 = corpus_extract.run_corpus_extraction(
        index_path=idx_path,
        out_dir=out_dir,
        mode="pairs",
        workers=1,
        resume=True,
        mkvmerge_bin="fake_mkvmerge",
        mkvextract_bin="fake_mkvextract",
        ffmpeg_bin=None,
    )
    assert st2["extracted_ok"] == 0
    assert st2["skipped_resume"] == 2
    assert len(extract_cmds) == 2


def test_corpus_audit_formatter_catches_text_mutation_and_passes_clean_lines(monkeypatch):
    clean_bucket = corpus_audit_code._FindingBucket(max_examples=10)
    clean_lines = [
        "Długie milczenie Nady Lian było karą dla Króla Lata.",
        "Długie zdanie wprowadzające do wątku, Nieprawda jest trudna do ukrycia.",
        "Dzisiaj wieczorem przyjdzie do nas Marek Nowak z nową wiadomością.",
        "{\\i1}To jest krótka myśl zapisana kursywą bez żadnych usterek.{\\i0}",
    ]
    for i, line in enumerate(clean_lines):
        corpus_audit_code._audit_single_ass_formatter_line(line, "SeriesClean", "ep01", i, clean_bucket)
    assert clean_bucket.counts.get("FORMATTER_TEXT_MUTATION", 0) == 0
    assert clean_bucket.counts.get("FORMATTER_DOUBLE_NN_CORRUPTION", 0) == 0
    assert clean_bucket.counts.get("FORMATTER_SPACE_BEFORE_N", 0) == 0
    assert clean_bucket.counts.get("FORMATTER_TAG_CORRUPTION", 0) == 0

    # Mock a buggy formatter that eats capital 'N' (P15 regression) -> must be caught as FORMATTER_TEXT_MUTATION
    buggy_bucket = corpus_audit_code._FindingBucket(max_examples=10)
    monkeypatch.setattr(
        avt_formatter,
        "split_subtitle_syntactically",
        lambda txt, **kw: txt.replace(" Nady", r"\Nady"),
    )
    corpus_audit_code._audit_single_ass_formatter_line(
        "Długie milczenie Nady Lian było karą dla Króla Lata.",
        "SeriesBuggy",
        "ep02",
        0,
        buggy_bucket,
    )
    assert buggy_bucket.counts["FORMATTER_TEXT_MUTATION"] == 1


def test_corpus_audit_style_matrix_and_actor_tags(tmp_path):
    bucket = corpus_audit_code._FindingBucket(max_examples=10)

    # 1. File with >= 30 events where all styles are Sign -> STYLE_MATRIX_ZERO_DIALOGUE
    subs_zero = pysubs2.SSAFile()
    subs_zero.styles["Sign"] = pysubs2.SSAStyle(alignment=pysubs2.Alignment.TOP_CENTER)
    for idx in range(32):
        subs_zero.append(pysubs2.SSAEvent(start=idx * 1000, end=idx * 1000 + 800, style="Sign", name="Sign", text=f"Napis {idx}"))
    corpus_audit_code._audit_style_matrix_file(subs_zero, "SeriesZeroDlg", "ep01", "PL", bucket)
    assert bucket.counts["STYLE_MATRIX_ZERO_DIALOGUE"] == 1

    # 2. Song marker ('Romaji') currently missed by style_matrix -> caught as STYLE_MATRIX_SONG_AS_DIALOGUE
    subs_song = pysubs2.SSAFile()
    subs_song.styles["Romaji"] = pysubs2.SSAStyle()
    subs_song.append(pysubs2.SSAEvent(start=1000, end=3000, style="Romaji", name="Romaji", text="Śpiewamy razem pod niebem"))
    corpus_audit_code._audit_style_matrix_file(subs_song, "SeriesSong", "ep02", "PL", bucket)
    assert bucket.counts["STYLE_MATRIX_SONG_AS_DIALOGUE"] == 1

    # 3. Unhandled multi-speaker actor tags vs handled ones (B6 + B7)
    assert corpus_audit_code._is_unhandled_multi_speaker_actor("OsobaA / OsobaB") is False  # Handled by B6
    assert corpus_audit_code._is_unhandled_multi_speaker_actor("OsobaA and OsobaB") is True
    assert corpus_audit_code._is_unhandled_multi_speaker_actor("OsobaA; OsobaB") is False  # Handled by 14.x-0f-2
    assert corpus_audit_code._is_unhandled_multi_speaker_actor("OsobaA/I") is False  # Single-speaker mode suffix
    assert corpus_audit_code._is_unhandled_multi_speaker_actor("FF/OsobaA") is False  # Single-speaker mode prefix (B6)
    assert corpus_audit_code._is_unhandled_multi_speaker_actor("OsobaA/Internal") is False  # Mode suffix (B6)
    assert corpus_audit_code._is_unhandled_multi_speaker_actor("OsobaA/Telepathy") is False  # Mode suffix (B6)


def test_corpus_audit_e1_regex_stress_and_markdown_report_generation(tmp_path):
    out_dir = tmp_path / "audit_out"
    pl_ass = _make_ass(
        tmp_path / "SeriesDelta" / "Ep01.ass",
        [
            (1000, 3500, "Default", "SpeakerA", "Czy możesz tutaj zaczekać, skoro już przyszłaś?"),
            (4000, 7000, "Default", "SpeakerA and SpeakerB", "Słyszeliście, co powiedziałyśmy na tym spotkaniu?"),
            (7500, 10000, "Default", "SpeakerC (phone)", "Wtedy Marek-san zapytał o drogę na dworzec."),
            (10500, 13000, "Default", "SpeakerA", "Długie milczenie Nady Lian było karą dla Króla Lata."),
        ],
    )
    index_path = tmp_path / "corpus_index.jsonl"
    rec = {
        "record_key": str(pl_ass).lower(),
        "episode_id": "ep_delta_01",
        "series_id": "ser_delta_01",
        "series_folder": "SeriesDelta",
        "video_path": None,
        "video_ext": None,
        "ext_pl_path": str(pl_ass),
        "ext_en_path": None,
        "pattern": "EXT_PL_ONLY",
    }
    index_path.write_text(json.dumps(rec, ensure_ascii=False) + "\n", encoding="utf-8")

    findings = corpus_audit_code.run_corpus_code_audit(
        index_path=index_path,
        out_dir=out_dir,
        mode="pl-only",
        limit_episodes=0,
        max_examples=10,
    )
    assert findings["summary"]["episodes_audited_pl"] == 1
    assert findings["summary"]["dialogue_lines_audited_pl"] == 4
    assert findings["counts"]["ACTOR_TAG_UNHANDLED_MULTI"] == 1
    assert findings["actor_audit"]["unique_actor_tags"] == 3

    hist = findings["e1_regex_histograms"]
    assert any(tok == "słyszeliście" for tok, _ in hist["matched_2p_pl_top50"])
    assert any(tok == "możesz" for tok, _ in hist["informal_tv_top50"])
    assert any(tok == "przyszłaś" for tok, _ in hist["gendered_2p_sg_top50"])
    assert any(tok == "powiedziałyśmy" for tok, _ in hist["non_virile_1p_top30"])
    assert any("marek-san" in tok for tok, _ in hist["honorific_leak_top50"])

    findings_json = out_dir / "audit_findings.json"
    report_md = out_dir / "raport_klas_bledow.md"
    assert findings_json.exists()
    assert report_md.exists()
    md_text = report_md.read_text(encoding="utf-8")
    assert "# Raport Audytu Kodu Potoku AVT na Korpusie" in md_text
    assert "ACTOR_TAG_UNHANDLED_MULTI" in md_text


def test_corpus_extract_timeout_logs_status_timeout_cleans_partial_and_continues(tmp_path, monkeypatch):
    idx_path = tmp_path / "corpus_index.jsonl"
    out_dir = tmp_path / "extracted"
    mkv1 = tmp_path / "slow_ep1.mkv"
    mkv2 = tmp_path / "fast_ep2.mkv"
    ext_pl1 = tmp_path / "slow_ep1.ass"
    ext_pl2 = tmp_path / "fast_ep2.ass"
    mkv1.write_bytes(b"mkv1")
    mkv2.write_bytes(b"mkv2")
    ext_pl1.write_text("[Script Info]\n", encoding="utf-8")
    ext_pl2.write_text("[Script Info]\n", encoding="utf-8")

    records = [
        {
            "record_key": str(mkv1).lower(),
            "episode_id": "slow00000001",
            "series_id": "ser_t0000001",
            "series_folder": "SeriesTimeout",
            "video_path": str(mkv1),
            "video_ext": ".mkv",
            "ext_pl_path": str(ext_pl1),
            "ext_en_path": None,
            "pattern": "EXT_PL_PLUS_MKV_ENG",
            "mkv_eng_track": {"index": 2, "sub_order": 0, "codec_name": "ass", "language": "eng", "title": "English", "forced": 0},
            "mkv_pol_track": None,
        },
        {
            "record_key": str(mkv2).lower(),
            "episode_id": "fast00000002",
            "series_id": "ser_t0000001",
            "series_folder": "SeriesTimeout",
            "video_path": str(mkv2),
            "video_ext": ".mkv",
            "ext_pl_path": str(ext_pl2),
            "ext_en_path": None,
            "pattern": "EXT_PL_PLUS_MKV_ENG",
            "mkv_eng_track": {"index": 2, "sub_order": 0, "codec_name": "ass", "language": "eng", "title": "English", "forced": 0},
            "mkv_pol_track": None,
        },
    ]
    idx_path.write_text("\n".join(json.dumps(r) for r in records) + "\n", encoding="utf-8")

    partial_file_ref = {}

    def _fake_run(cmd, **kwargs):
        exe = str(cmd[0])
        if "mkvmerge" in exe:
            payload = {
                "tracks": [
                    {"id": 5, "type": "subtitles", "codec": "SubStationAlpha", "properties": {"codec_id": "S_TEXT/ASS", "language": "eng", "language_ietf": "und", "track_name": "English", "forced_track": False}},
                ]
            }
            return SimpleNamespace(returncode=0, stdout=json.dumps(payload), stderr="")
        if "mkvextract" in exe:
            mkv_name = Path(cmd[2]).name
            _, target = cmd[3].split(":", 1)
            tp = Path(target)
            tp.parent.mkdir(parents=True, exist_ok=True)
            if mkv_name == "slow_ep1.mkv":
                # Simulate empty 0 B partial file left behind on timeout
                tp.write_bytes(b"")
                partial_file_ref["slow"] = tp
                raise subprocess.TimeoutExpired(cmd=cmd, timeout=300)
            tp.write_text("[Script Info]\nDialogue: ok\n", encoding="utf-8")
            return SimpleNamespace(returncode=0, stdout="", stderr="")
        raise AssertionError(f"Unexpected cmd: {cmd}")

    monkeypatch.setattr(subprocess, "run", _fake_run)

    st = corpus_extract.run_corpus_extraction(
        index_path=idx_path,
        out_dir=out_dir,
        mode="pairs",
        workers=1,
        resume=False,
        mkvmerge_bin="fake_mkvmerge",
        mkvextract_bin="fake_mkvextract",
        ffmpeg_bin="fake_ffmpeg",
    )
    assert st["timeouts"] == 1
    assert st["errors"] == 1
    assert st["extracted_ok"] == 1
    assert not partial_file_ref["slow"].exists()

    state_rows = [json.loads(l) for l in (out_dir / "extract_state.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
    assert [r["status"] for r in state_rows] == ["timeout", "ok"]


def test_14x0i_b7_corpus_audit_dash_normalization_and_b5_en_leak_sync(tmp_path):
    # 1. Legal initial dialogue-dash normalization ('-Tekst' -> '- Tekst') must yield 0 FORMATTER_TEXT_MUTATION
    bucket = corpus_audit_code._FindingBucket(max_examples=10)
    corpus_audit_code._audit_single_ass_formatter_line(
        r"-Pierwsza kwestia.\N-Druga kwestia.",
        "SeriesDash",
        "ep01",
        0,
        bucket,
    )
    corpus_audit_code._audit_single_ass_formatter_line(
        r"–Zaczekaj chwilę.\N–Już idę.",
        "SeriesDash",
        "ep01",
        1,
        bucket,
    )
    assert bucket.counts.get("FORMATTER_TEXT_MUTATION", 0) == 0

    # 2. Audit 4 EN_LEAK_FP_CANDIDATE in --mode full synced with B5 (skips vocalizations/foreign/stutter, keeps real EN)
    out_dir = tmp_path / "b7_out"
    pl_ass = _make_ass(
        tmp_path / "SeriesSync" / "Ep01.pl.ass",
        [
            (1000, 3000, "Default", "SpeakerA", "La la la la la la..."),
            (3500, 5500, "Default", "SpeakerA", "Eins, zwei, drei!"),
            (6000, 8000, "Default", "SpeakerA", "A-Akira Takahashi."),
            (8500, 11000, "Default", "SpeakerA", "I cannot believe you did that right now."),
        ],
    )
    en_ass = _make_ass(
        tmp_path / "SeriesSync" / "Ep01.en.ass",
        [
            (1000, 3000, "Default", "SpeakerA", "La la la la la la..."),
            (3500, 5500, "Default", "SpeakerA", "Eins, zwei, drei!"),
            (6000, 8000, "Default", "SpeakerA", "A-Akira Takahashi."),
            (8500, 11000, "Default", "SpeakerA", "I cannot believe you did that right now."),
        ],
    )
    index_path = tmp_path / "b7_index.jsonl"
    rec = {
        "record_key": str(pl_ass).lower(),
        "episode_id": "ep_sync_01",
        "series_id": "ser_sync_01",
        "series_folder": "SeriesSync",
        "video_path": None,
        "video_ext": None,
        "ext_pl_path": str(pl_ass),
        "ext_en_path": str(en_ass),
        "pattern": "EXT_PL_PLUS_EXT_EN",
    }
    index_path.write_text(json.dumps(rec, ensure_ascii=False) + "\n", encoding="utf-8")

    findings = corpus_audit_code.run_corpus_code_audit(
        index_path=index_path,
        out_dir=out_dir,
        mode="full",
        limit_episodes=0,
        max_examples=10,
    )
    assert findings["counts"].get("E1_EN_LEAK_FP_CANDIDATE", 0) == 1
    assert "cannot believe" in findings["examples"]["E1_EN_LEAK_FP_CANDIDATE"][0]["text"]

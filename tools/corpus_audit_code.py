# -*- coding: utf-8 -*-
"""
Offline Production-Code Auditor over Large Subtitle Corpora (Phase A / A3+A4, 0.00 PLN, Z1-pure).

Stress-tests our own deterministic pipeline modules on real subtitle corpora without any LLM calls:
1. avt_formatter.py: split_subtitle_syntactically() text-integrity & CPL/name-pair invariants.
2. style_matrix.py: analyze_subtitles() role classification anomaly detection.
3. series_memory.py: actor tag multi-speaker & parenthetical variant coverage audit.
4. tools/audit_e1_gate.py: lexical false-positive stress tests across all E1 regex/heuristic detectors,
   plus EN_LEAK and long-turn gap telemetry in --mode full.
5. Emits <out-dir>/audit_findings.json and <out-dir>/raport_klas_bledow.md.
"""

from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path
import re
import sys
import time
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple

import pysubs2

_REPO_ROOT = Path(__file__).resolve().parent.parent
_TOOLS_DIR = Path(__file__).resolve().parent
for _p in (str(_REPO_ROOT), str(_TOOLS_DIR)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import avt_formatter
from avt_formatter import (
    NO_BREAK_AFTER,
    _is_proper_name_pair_split,
    clean_text_for_len,
    is_ass_vector_drawing,
)
from corpus_index import load_subtitles_with_fallback
import series_memory
from series_memory import _ACTOR_MODE_TOKENS, _is_multi_speaker_delimited_tag, normalize_actor_tag
import style_matrix
from style_matrix import EventRole, analyze_subtitles
import audit_e1_gate as e1_gate

if sys.stdout and hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
if sys.stderr and hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8")

_ASS_TAG_RE = re.compile(r"\{[^}]*\}")
_PREFIX_TAGS_RE = re.compile(r"^((?:\{[^}]+\})+)")
_SPACE_BEFORE_N_RE = re.compile(r"[ \t]\\N")
_MID_DOUBLE_N_WORD_RE = re.compile(r"(?<=[A-Za-zĄĆĘŁŃÓŚŹŻąćęłńóśźż,])\\N(N[a-ząćęłńóśźż]+)")
_SONG_MARKER_RE = re.compile(
    r"(?:^|[_\-\s])(?:op|ed|opening|ending|lyrics?|karaoke|romaji|kanji|insert[\s_]*song)(?:$|[_\-\s\d])",
    re.IGNORECASE,
)
_TECH_SLASH_SUFFIXES = frozenset({
    "i", "o", "os", "off", "offscreen", "phone", "radio", "tv", "flashback",
    "fb", "mono", "monologue", "thought", "thinking", "v", "vo", "narration",
    "narrator", "m", "f", "t", "top", "overlap", "whisper", "echo", "screen",
})
_ACTOR_PAREN_RE = re.compile(r"\(([^)]{1,40})\)")
_MULTI_JOINER_WORD_RE = re.compile(r"\s+(?:and|i|vs\.?|x)\s+", re.IGNORECASE)

_FINDING_META: Dict[str, Tuple[str, str]] = {
    "FORMATTER_EXCEPTION": ("P0", "avt_formatter.py:split_subtitle_syntactically"),
    "FORMATTER_TEXT_MUTATION": ("P0", "avt_formatter.py:split_subtitle_syntactically"),
    "FORMATTER_TAG_CORRUPTION": ("P0", "avt_formatter.py:split_subtitle_syntactically"),
    "FORMATTER_DOUBLE_NN_CORRUPTION": ("P0", "avt_formatter.py:_finalize_split"),
    "STYLE_MATRIX_EXCEPTION": ("P0", "style_matrix.py:analyze_subtitles"),
    "STYLE_MATRIX_ZERO_DIALOGUE": ("P0", "style_matrix.py:StyleMatrixReport"),
    "FORMATTER_SPACE_BEFORE_N": ("P1", "avt_formatter.py:_finalize_split"),
    "FORMATTER_CPL_OVERFLOW": ("P1", "avt_formatter.py:split_subtitle_syntactically"),
    "FORMATTER_PROPER_SPLIT": ("P1", "avt_formatter.py:_is_proper_name_pair_split"),
    "STYLE_MATRIX_SONG_AS_DIALOGUE": ("P1", "style_matrix.py:classify_single_event"),
    "STYLE_MATRIX_POS_AS_DIALOGUE": ("P1", "style_matrix.py:classify_single_event"),
    "ACTOR_TAG_UNHANDLED_MULTI": ("P1", "series_memory.py:_is_multi_speaker_delimited_tag"),
    "E1_CORRUPTED_N_PREFIX_FP": ("P1", "tools/audit_e1_gate.py:_find_corrupted_n_prefix_token"),
    "E1_DOUBLE_NN_STRAY_FP": ("P1", "tools/audit_e1_gate.py:_has_corrupted_double_backslash_n"),
    "E1_EN_LEAK_FP_CANDIDATE": ("P1", "tools/audit_e1_gate.py:EN_LEAK"),
    "ACTOR_TAG_PAREN_VARIANT": ("P2", "series_memory.py:normalize_actor_tag"),
}


class _FindingBucket:
    def __init__(self, max_examples: int = 20):
        self.max_examples = max(1, int(max_examples))
        self.counts: Counter = Counter()
        self.series_by_class: Dict[str, Set[str]] = defaultdict(set)
        self.examples_by_class: Dict[str, List[Dict[str, Any]]] = defaultdict(list)

    def add(self, cls: str, series_folder: str, example: Dict[str, Any]) -> None:
        self.counts[cls] += 1
        self.series_by_class[cls].add(series_folder)
        ex_list = self.examples_by_class[cls]
        if len(ex_list) < self.max_examples:
            ex_list.append(example)


def _strip_ass_for_integrity(text: str) -> str:
    no_tags = _ASS_TAG_RE.sub("", text or "")
    flat = no_tags.replace(r"\N", " ").replace(r"\n", " ").replace(r"\h", " ").replace("\n", " ")
    return re.sub(r"\s+", " ", flat).strip()


def _has_unbalanced_ass_braces(text: str) -> bool:
    depth = 0
    for ch in text:
        if ch == "{":
            depth += 1
            if depth > 1:
                return True
        elif ch == "}":
            depth -= 1
            if depth < 0:
                return True
    return depth != 0


def _exists_legal_non_proper_split(plain_line: str, max_cpl: int = 42) -> bool:
    words = plain_line.split()
    if len(words) < 2:
        return False
    for i in range(1, len(words)):
        lw = words[:i]
        rw = words[i:]
        if len(" ".join(lw)) > max_cpl or len(" ".join(rw)) > max_cpl:
            continue
        last_w = re.sub(r"[^\w]", "", lw[-1].lower())
        if last_w in NO_BREAK_AFTER:
            continue
        if _is_proper_name_pair_split(lw, rw):
            continue
        return True
    return False


def _is_unhandled_multi_speaker_actor(tag: str) -> bool:
    if not tag or _is_multi_speaker_delimited_tag(tag):
        return False
    s = tag.strip()
    if "/" in s:
        parts = [p.strip() for p in s.split("/") if p.strip()]
        if len(parts) >= 2:
            # Exclude single-speaker tags with mode prefix/suffix handled by extract_clean_speaker_name (B6)
            non_mode_parts = [
                p for p in parts
                if p.lower() not in _TECH_SLASH_SUFFIXES and p.lower() not in _ACTOR_MODE_TOKENS
            ]
            if len(non_mode_parts) <= 1:
                return False
            alpha_long = [p for p in non_mode_parts if len(re.findall(r"[A-Za-zĄĆĘŁŃÓŚŹŻąćęłńóśźż]", p)) >= 2]
            if len(alpha_long) >= 2:
                return True
    if _MULTI_JOINER_WORD_RE.search(s):
        parts = [p.strip() for p in _MULTI_JOINER_WORD_RE.split(s) if p.strip()]
        if len([p for p in parts if any(c.isalpha() for c in p)]) >= 2:
            return True
    if ", " in s:
        parts = [p.strip() for p in s.split(", ") if p.strip()]
        if len(parts) >= 3 and all(any(c.isalpha() for c in p) for p in parts):
            return True
    for pm in _ACTOR_PAREN_RE.finditer(s):
        inside = pm.group(1).strip()
        if any(sep in inside for sep in (";", "&", "+", "/", ", ")):
            sub_p = [p.strip() for p in re.split(r"\s*(?:[;&+/]|,\s*)\s*", inside) if p.strip()]
            if len([p for p in sub_p if len(re.findall(r"[A-Za-zĄĆĘŁŃÓŚŹŻąćęłńóśźż]", p)) >= 2]) >= 2:
                return True
    return False


def _audit_single_ass_formatter_line(
    raw_text: str,
    series_folder: str,
    episode_id: str,
    ev_idx: int,
    bucket: _FindingBucket,
) -> None:
    if not raw_text or is_ass_vector_drawing(raw_text):
        return
    m_pref = _PREFIX_TAGS_RE.match(raw_text)
    ts_prefix = m_pref.group(1) if m_pref else ""
    body = raw_text[len(ts_prefix):]
    body_flat = re.sub(r"\\N|\\n|\n", " ", body)
    body_flat = re.sub(r"[ \t]+", " ", body_flat).strip()
    if not body_flat:
        return
    line_in = f"{ts_prefix}{body_flat}"
    in_plain = _strip_ass_for_integrity(line_in)
    if not in_plain:
        return

    try:
        out_str = avt_formatter.split_subtitle_syntactically(
            line_in,
            max_line_len=42,
            is_ass=True,
            is_sign=False,
        )
    except Exception as exc:
        bucket.add("FORMATTER_EXCEPTION", series_folder, {
            "episode_id": episode_id,
            "ev_idx": ev_idx,
            "input": line_in[:120],
            "error": f"{type(exc).__name__}: {exc}",
        })
        return

    out_plain = _strip_ass_for_integrity(out_str)
    # Standard 14.x-0i (B7): distinguish legitimate dialogue-dash spacing ('-X' -> '- X') from true text mutation
    in_cmp = re.sub(r"\s+", " ", re.sub(r"(^|\s)[-–—]\s*", r"\1- ", in_plain)).strip()
    out_cmp = re.sub(r"\s+", " ", re.sub(r"(^|\s)[-–—]\s*", r"\1- ", out_plain)).strip()
    # Allow intentional dual-speaker turn dash normalization ("A. - B." -> "- A.\N- B.")
    is_dual_norm = (
        out_plain.startswith("- ")
        and not in_plain.startswith(("-", "–", "—"))
        and re.sub(r"\s*[-–—]\s*", " ", in_plain).strip() == re.sub(r"\s*[-–—]\s*", " ", out_plain).strip()
    )
    if out_cmp != in_cmp and not is_dual_norm:
        bucket.add("FORMATTER_TEXT_MUTATION", series_folder, {
            "episode_id": episode_id,
            "ev_idx": ev_idx,
            "input": line_in[:120],
            "output": out_str[:120],
        })

    # Tag corruption check
    if not _has_unbalanced_ass_braces(line_in):
        in_tag_count = len(_ASS_TAG_RE.findall(line_in))
        out_tag_count = len(_ASS_TAG_RE.findall(out_str))
        if _has_unbalanced_ass_braces(out_str) or out_tag_count != in_tag_count:
            bucket.add("FORMATTER_TAG_CORRUPTION", series_folder, {
                "episode_id": episode_id,
                "ev_idx": ev_idx,
                "input": line_in[:120],
                "output": out_str[:120],
            })

    # Outside-tag checks
    out_no_tags = _ASS_TAG_RE.sub("", out_str)
    if _SPACE_BEFORE_N_RE.search(out_no_tags):
        bucket.add("FORMATTER_SPACE_BEFORE_N", series_folder, {
            "episode_id": episode_id,
            "ev_idx": ev_idx,
            "output": out_str[:120],
        })

    in_no_tags = _ASS_TAG_RE.sub("", line_in)
    if r"\NN" not in in_no_tags and r"\NN" in out_no_tags:
        in_cap_n_words = set(re.findall(r"\bN[a-ząćęłńóśźż]+\b", in_no_tags))
        for m_nn in _MID_DOUBLE_N_WORD_RE.finditer(out_no_tags):
            if m_nn.group(1) not in in_cap_n_words:
                bucket.add("FORMATTER_DOUBLE_NN_CORRUPTION", series_folder, {
                    "episode_id": episode_id,
                    "ev_idx": ev_idx,
                    "input": line_in[:120],
                    "output": out_str[:120],
                })
                break

    # CPL overflow check (when line <= 84 chars and contains spaces and no single word > 42)
    clean_len_in = len(clean_text_for_len(line_in))
    if clean_len_in <= 84 and " " in in_plain:
        max_word_len = max((len(w) for w in in_plain.split()), default=0)
        if max_word_len <= 42:
            parts = out_str.split(r"\N")
            max_part_len = max((len(clean_text_for_len(p)) for p in parts), default=0)
            if max_part_len > 42:
                bucket.add("FORMATTER_CPL_OVERFLOW", series_folder, {
                    "episode_id": episode_id,
                    "ev_idx": ev_idx,
                    "max_part_len": max_part_len,
                    "output": out_str[:120],
                })

    # Proper name pair split check
    if r"\N" in out_no_tags:
        parts_nt = out_no_tags.split(r"\N")
        if len(parts_nt) == 2:
            lw = parts_nt[0].strip().split()
            rw = parts_nt[1].strip().split()
            if _is_proper_name_pair_split(lw, rw) and _exists_legal_non_proper_split(in_plain, max_cpl=42):
                bucket.add("FORMATTER_PROPER_SPLIT", series_folder, {
                    "episode_id": episode_id,
                    "ev_idx": ev_idx,
                    "output": out_str[:120],
                })


def _audit_style_matrix_file(
    subs: pysubs2.SSAFile,
    series_folder: str,
    episode_id: str,
    track_label: str,
    bucket: _FindingBucket,
) -> Optional[style_matrix.StyleMatrixReport]:
    try:
        report = analyze_subtitles(subs)
    except Exception as exc:
        bucket.add("STYLE_MATRIX_EXCEPTION", series_folder, {
            "episode_id": episode_id,
            "track": track_label,
            "error": f"{type(exc).__name__}: {exc}",
        })
        return None

    non_comment = [(i, ev, report.event_roles[i]) for i, ev in enumerate(subs.events) if not ev.is_comment]
    dlg_count = sum(1 for _, _, r in non_comment if r in (EventRole.DIALOGUE_BOTTOM, EventRole.DIALOGUE_TOP))
    if len(non_comment) >= 30 and dlg_count == 0:
        styles_sample = sorted({str(ev.style or "") for _, ev, _ in non_comment})[:8]
        bucket.add("STYLE_MATRIX_ZERO_DIALOGUE", series_folder, {
            "episode_id": episode_id,
            "track": track_label,
            "events": len(non_comment),
            "styles": styles_sample,
        })

    for ev_idx, ev, role in non_comment:
        style_s = str(ev.style or "")
        actor_s = str(ev.name or "")
        text_s = str(ev.text or "")
        if role in (EventRole.DIALOGUE_BOTTOM, EventRole.DIALOGUE_TOP):
            if _SONG_MARKER_RE.search(style_s) or _SONG_MARKER_RE.search(actor_s):
                bucket.add("STYLE_MATRIX_SONG_AS_DIALOGUE", series_folder, {
                    "episode_id": episode_id,
                    "track": track_label,
                    "ev_idx": ev_idx,
                    "style": style_s,
                    "actor": actor_s,
                    "text": text_s[:80],
                })
        if role == EventRole.DIALOGUE_BOTTOM and (r"\pos(" in text_s or r"\move(" in text_s):
            bucket.add("STYLE_MATRIX_POS_AS_DIALOGUE", series_folder, {
                "episode_id": episode_id,
                "track": track_label,
                "ev_idx": ev_idx,
                "style": style_s,
                "text": text_s[:80],
            })
    return report


def _align_en_pl_dialogues(
    pl_events: Sequence[pysubs2.SSAEvent],
    en_events: Sequence[pysubs2.SSAEvent],
    tol_ms: int = 500,
) -> List[Tuple[pysubs2.SSAEvent, pysubs2.SSAEvent]]:
    """Fast two-pointer time alignment of PL and EN dialogue events within ±tol_ms."""
    if not pl_events or not en_events:
        return []
    pl_sorted = sorted(pl_events, key=lambda e: (int(e.start), int(e.end)))
    en_sorted = sorted(en_events, key=lambda e: (int(e.start), int(e.end)))
    pairs: List[Tuple[pysubs2.SSAEvent, pysubs2.SSAEvent]] = []
    j = 0
    n_en = len(en_sorted)
    for pev in pl_sorted:
        ps, pe = int(pev.start), int(pev.end)
        while j < n_en and int(en_sorted[j].end) < ps - tol_ms:
            j += 1
        best_ev = None
        best_diff = tol_ms + 1
        k = j
        while k < n_en and int(en_sorted[k].start) <= pe + tol_ms:
            es, ee = int(en_sorted[k].start), int(en_sorted[k].end)
            diff = abs(es - ps)
            if diff <= tol_ms and abs(ee - pe) <= max(tol_ms * 3, 1500) and diff < best_diff:
                best_diff = diff
                best_ev = en_sorted[k]
            k += 1
        if best_ev is not None:
            pairs.append((pev, best_ev))
    return pairs


def _load_extracted_map(extracted_dir: Path) -> Dict[str, Dict[str, Any]]:
    state_path = extracted_dir / "extract_state.jsonl"
    out: Dict[str, Dict[str, Any]] = {}
    if not state_path.exists():
        return out
    with state_path.open("r", encoding="utf-8", errors="replace") as fh:
        for line in fh:
            s = line.strip()
            if not s:
                continue
            try:
                rec = json.loads(s)
            except json.JSONDecodeError:
                continue
            if rec.get("status") in ("ok", "skipped") and rec.get("record_key"):
                out[str(rec["record_key"])] = rec
    return out


def _render_markdown_report(findings: Dict[str, Any]) -> str:
    meta = findings["summary"]
    rows = findings["class_summary"]
    lines: List[str] = [
        "# Raport Audytu Kodu Potoku AVT na Korpusie (Faza A / A3+A4)",
        "",
        f"- **Tryb audytu:** `{meta['mode']}`",
        f"- **Indeks:** `{meta['index_path']}`",
        f"- **Przeaudytowane odcinki PL:** `{meta['episodes_audited_pl']}` (z `{meta['unique_series_audited']}` serii)",
        f"- **Przeaudytowane pary EN↔PL:** `{meta['episodes_audited_pairs']}`",
        f"- **Przeaudytowane linie dialogowe PL:** `{meta['dialogue_lines_audited_pl']}`",
        f"- **Czas wykonania:** `{meta['elapsed_seconds']} s` (koszt API: `0,00 PLN`)",
        "",
        "## 1. Tabela Klas Błędów i Anomalii Kodu (wg wpływu)",
        "",
        "| Klasa błędu | Priorytet | Liczba linii / zdarzeń | Dotknięte serie | Moduł docelowy (Faza B) |",
        "|---|---|---:|---:|---|",
    ]
    if rows:
        for row in rows:
            lines.append(
                f"| `{row['class']}` | **{row['priority']}** | {row['count']} | {row['affected_series']} | `{row['target_module']}` |"
            )
    else:
        lines.append("| *(brak wykrytych klas błędów)* | — | 0 | 0 | — |")

    lines.extend([
        "",
        "## 2. Stress-test Regexów Bramki E1 (`tools/audit_e1_gate.py`)",
        "",
    ])
    hist = findings.get("e1_regex_histograms") or {}
    for label, key in (
        ("Top trafienia `_find_matched_2p_pl_token` (2P PL / `-cie`)", "matched_2p_pl_top50"),
        ("Top trafienia `_PL_INFORMAL_TV_RE` (rejestr `ty`)", "informal_tv_top50"),
        ("Top trafienia `_detect_2p_sg_gendered_form` (czasowniki 2. os. lp.)", "gendered_2p_sg_top50"),
        ("Top trafienia `_HONORIFIC_LEAK_RE`", "honorific_leak_top50"),
        ("Top trafienia `_NON_VIRILE_1P_PL_VERB_RE`", "non_virile_1p_top30"),
        ("Top trafienia `_NON_VIRILE_2P_PL_VERB_RE`", "non_virile_2p_top30"),
    ):
        top_items = hist.get(key) or []
        preview = ", ".join(f"`{tok}` ({cnt})" for tok, cnt in top_items[:15]) if top_items else "*(brak)*"
        lines.append(f"- **{label}:** {preview}")

    paren_top = (findings.get("actor_audit") or {}).get("paren_variants_top30") or []
    paren_preview = ", ".join(f"`({k})` ({cnt})" for k, cnt in paren_top[:15]) if paren_top else "*(brak)*"
    lines.extend([
        "",
        "## 3. Higiena Etykiet Aktorskich (`series_memory.py`)",
        "",
        f"- **Unikalne etykiety aktorskie:** `{(findings.get('actor_audit') or {}).get('unique_actor_tags', 0)}`",
        f"- **Top warianty w nawiasach `( ... )`:** {paren_preview}",
    ])

    turn_stats = findings.get("long_turn_gap_stats") or {}
    if turn_stats.get("turns_checked", 0) > 0:
        lines.extend([
            "",
            "## 4. Walidacja Progów `14.x-0h` (długie wypowiedzi jednego mówcy)",
            "",
            f"- **Sprawdzone wypowiedzi mówców:** `{turn_stats['turns_checked']}`",
            f"- **Wypowiedzi z dystansem do innego mówcy `> 15 s`:** `{turn_stats['turns_gt_15s']}`",
            f"- **Wypowiedzi z dystansem do innego mówcy `> 35 s`:** `{turn_stats['turns_gt_35s']}`",
        ])

    lines.extend([
        "",
        "## 5. Przykłady Wykrytych Klas (max na klasę wg `--max-examples`)",
        "",
    ])
    examples_map = findings.get("examples") or {}
    for row in rows:
        cls = row["class"]
        exs = examples_map.get(cls) or []
        if not exs:
            continue
        lines.append(f"### `{cls}` ({row['priority']}, łącznie: {row['count']})")
        for ex in exs[:5]:
            lines.append(f"- `{json.dumps(ex, ensure_ascii=False)}`")
        lines.append("")

    return "\n".join(lines).rstrip() + "\n"


def run_corpus_code_audit(
    index_path: Path,
    out_dir: Path,
    mode: str = "pl-only",
    limit_episodes: int = 0,
    max_examples: int = 20,
    extracted_dir: Optional[Path] = None,
) -> Dict[str, Any]:
    """
    Executes all 5 deterministic code audits over indexed corpus episodes and writes
    audit_findings.json + raport_klas_bledow.md into out_dir.
    """
    t0 = time.monotonic()
    out_resolved = out_dir.resolve()
    out_resolved.mkdir(parents=True, exist_ok=True)
    eff_extracted_dir = (extracted_dir or (out_resolved / "extracted")).resolve()
    extracted_map = _load_extracted_map(eff_extracted_dir) if mode == "full" else {}

    bucket = _FindingBucket(max_examples=max_examples)

    # Audit 3 accumulators
    actor_counts: Counter = Counter()
    actor_series: Dict[str, Set[str]] = defaultdict(set)
    paren_variant_counts: Counter = Counter()

    # Audit 4 regex stress histograms
    matched_2p_pl_counts: Counter = Counter()
    informal_tv_counts: Counter = Counter()
    gendered_2p_sg_counts: Counter = Counter()
    honorific_leak_counts: Counter = Counter()
    non_virile_1p_counts: Counter = Counter()
    non_virile_2p_counts: Counter = Counter()

    # Long-turn duration telemetry (--mode full)
    long_turns_checked = 0
    long_turns_gt_15s = 0
    long_turns_gt_35s = 0

    episodes_audited_pl = 0
    episodes_audited_pairs = 0
    dialogue_lines_audited_pl = 0
    parse_failures = 0
    audited_series: Set[str] = set()

    with index_path.open("r", encoding="utf-8", errors="replace") as fh:
        for line in fh:
            if limit_episodes and limit_episodes > 0 and episodes_audited_pl >= limit_episodes:
                break
            s = line.strip()
            if not s:
                continue
            try:
                rec = json.loads(s)
            except json.JSONDecodeError:
                continue

            rec_key = str(rec.get("record_key") or "")
            series_folder = str(rec.get("series_folder") or "_unknown")
            episode_id = str(rec.get("episode_id") or "ep")

            pl_path_str = rec.get("ext_pl_path")
            en_path_str = rec.get("ext_en_path")
            if mode == "full" and rec_key in extracted_map:
                ex_rec = extracted_map[rec_key]
                pl_path_str = pl_path_str or ex_rec.get("pl_path")
                en_path_str = en_path_str or ex_rec.get("en_path")

            if not pl_path_str:
                continue
            pl_path = Path(pl_path_str)
            if not pl_path.exists():
                continue

            subs_pl, _, pl_err = load_subtitles_with_fallback(pl_path)
            if subs_pl is None or pl_err:
                parse_failures += 1
                continue

            episodes_audited_pl += 1
            audited_series.add(series_folder)

            # Audit 2 on PL (.ass files)
            report_pl: Optional[style_matrix.StyleMatrixReport] = None
            if pl_path.suffix.lower() == ".ass":
                report_pl = _audit_style_matrix_file(subs_pl, series_folder, episode_id, "PL", bucket)

            # Pre-collect episode-level bare capitalized N-words for B4 consistency
            ep_cap_n_counts: Counter = Counter()
            ep_bare_cap_n_words: Set[str] = set()
            for _ev_n in subs_pl.events:
                if _ev_n.is_comment:
                    continue
                _nt_n = _ASS_TAG_RE.sub("", _ev_n.text or "")
                for _mn in re.finditer(r"(?<!\\N)(?<!\\n)\b(N[a-ząćęłńóśźż]{2,})\b", _nt_n):
                    _w_n = _mn.group(1)
                    ep_cap_n_counts[_w_n] += 1
                    ep_bare_cap_n_words.add(_w_n)

            pl_dialogue_events: List[pysubs2.SSAEvent] = []
            for ev_idx, ev in enumerate(subs_pl.events):
                if ev.is_comment:
                    continue
                if report_pl is not None:
                    role = report_pl.event_roles[ev_idx]
                    is_dlg = role in (EventRole.DIALOGUE_BOTTOM, EventRole.DIALOGUE_TOP)
                else:
                    is_dlg = not e1_gate._is_sign_or_song_event(ev, None) and not e1_gate._is_credits_or_staff_event(ev, None)
                if not is_dlg:
                    continue

                raw_text = ev.text or ""
                if is_ass_vector_drawing(raw_text):
                    continue

                pl_dialogue_events.append(ev)
                dialogue_lines_audited_pl += 1

                # Audit 1: avt_formatter
                _audit_single_ass_formatter_line(raw_text, series_folder, episode_id, ev_idx, bucket)

                # Audit 3: Actor tags
                actor_raw = str(ev.name or "").strip()
                if actor_raw:
                    actor_counts[actor_raw] += 1
                    actor_series[actor_raw].add(series_folder)

                # Audit 4: E1 regex stress tests
                no_tags = _ASS_TAG_RE.sub("", raw_text)
                pl_clean_no_quotes = e1_gate._pure_onscreen_text(e1_gate._QUOTE_MASK_RE.sub(" ", no_tags))
                if pl_clean_no_quotes:
                    m2p = e1_gate._find_matched_2p_pl_token(pl_clean_no_quotes)
                    if m2p:
                        matched_2p_pl_counts[m2p.lower()] += 1
                    for m_inf in e1_gate._PL_INFORMAL_TV_RE.finditer(pl_clean_no_quotes):
                        informal_tv_counts[m_inf.group(0).lower()] += 1
                    hit_2p_sg = e1_gate._detect_2p_sg_gendered_form(pl_clean_no_quotes)
                    if hit_2p_sg:
                        gendered_2p_sg_counts[hit_2p_sg[0].lower()] += 1
                    for m_nv1 in e1_gate._NON_VIRILE_1P_PL_VERB_RE.finditer(pl_clean_no_quotes):
                        non_virile_1p_counts[m_nv1.group(0).lower()] += 1
                    for m_nv2 in e1_gate._NON_VIRILE_2P_PL_VERB_RE.finditer(pl_clean_no_quotes):
                        non_virile_2p_counts[m_nv2.group(0).lower()] += 1

                hon_space = no_tags.replace(r"\N", " ").replace(r"\n", " ").replace(r"\h", " ")
                for m_hon in e1_gate._HONORIFIC_LEAK_RE.finditer(hon_space):
                    honorific_leak_counts[m_hon.group(1).lower()] += 1

                corrupted_n_tok = e1_gate._find_corrupted_n_prefix_token(
                    no_tags,
                    le_entry=None,
                    known_names_lower=None,
                    en_ref="",
                    episode_cap_n_counts=ep_cap_n_counts,
                )
                if corrupted_n_tok:
                    bucket.add("E1_CORRUPTED_N_PREFIX_FP", series_folder, {
                        "episode_id": episode_id,
                        "ev_idx": ev_idx,
                        "token": corrupted_n_tok,
                        "text": no_tags[:100],
                    })

                if e1_gate._has_corrupted_double_backslash_n(
                    no_tags,
                    known_names_lower=None,
                    en_ref="",
                    le_entry=None,
                    episode_bare_cap_n_words=ep_bare_cap_n_words,
                ):
                    bucket.add("E1_DOUBLE_NN_STRAY_FP", series_folder, {
                        "episode_id": episode_id,
                        "ev_idx": ev_idx,
                        "text": no_tags[:100],
                    })

            # Audit 2 & 4 extensions in --mode full (EN + aligned EN↔PL pairs)
            if mode == "full" and en_path_str:
                en_path = Path(en_path_str)
                if en_path.exists():
                    subs_en, _, en_err = load_subtitles_with_fallback(en_path)
                    if subs_en is not None and not en_err:
                        episodes_audited_pairs += 1
                        report_en: Optional[style_matrix.StyleMatrixReport] = None
                        if en_path.suffix.lower() == ".ass":
                            report_en = _audit_style_matrix_file(subs_en, series_folder, episode_id, "EN", bucket)
                        en_dialogue_events: List[pysubs2.SSAEvent] = []
                        for e_idx, eev in enumerate(subs_en.events):
                            if eev.is_comment or is_ass_vector_drawing(eev.text or ""):
                                continue
                            if report_en is not None:
                                if report_en.event_roles[e_idx] not in (EventRole.DIALOGUE_BOTTOM, EventRole.DIALOGUE_TOP):
                                    continue
                            en_dialogue_events.append(eev)

                        for pev, eev in _align_en_pl_dialogues(pl_dialogue_events, en_dialogue_events, tol_ms=500):
                            pl_pure = e1_gate._pure_onscreen_text(pev.text or "")
                            en_pure = e1_gate._pure_onscreen_text(eev.text or "")
                            if e1_gate._is_en_leak_candidate(pl_pure, en_pure):
                                bucket.add("E1_EN_LEAK_FP_CANDIDATE", series_folder, {
                                    "episode_id": episode_id,
                                    "text": pl_pure[:100],
                                })

                        # Long-turn neighbor gap validation on named EN dialogue events (14.x-0h thresholds)
                        named_en = [e for e in en_dialogue_events if (e.name or "").strip()]
                        for idx_e, cur_e in enumerate(named_en):
                            cur_act = (cur_e.name or "").strip().lower()
                            long_turns_checked += 1
                            nearest_gap_ms: Optional[int] = None
                            for prev_i in range(idx_e - 1, -1, -1):
                                if (named_en[prev_i].name or "").strip().lower() != cur_act:
                                    g = max(0, int(cur_e.start) - int(named_en[prev_i].end))
                                    nearest_gap_ms = g if nearest_gap_ms is None else min(nearest_gap_ms, g)
                                    break
                            for next_i in range(idx_e + 1, len(named_en)):
                                if (named_en[next_i].name or "").strip().lower() != cur_act:
                                    g = max(0, int(named_en[next_i].start) - int(cur_e.end))
                                    nearest_gap_ms = g if nearest_gap_ms is None else min(nearest_gap_ms, g)
                                    break
                            if nearest_gap_ms is not None:
                                if nearest_gap_ms > 15000:
                                    long_turns_gt_15s += 1
                                if nearest_gap_ms > 35000:
                                    long_turns_gt_35s += 1

    # Finalize Audit 3 over unique actor tags
    for actor_tag, occ_cnt in actor_counts.most_common():
        sample_series = next(iter(actor_series[actor_tag]))
        if _is_unhandled_multi_speaker_actor(actor_tag):
            for s_name in actor_series[actor_tag]:
                bucket.series_by_class["ACTOR_TAG_UNHANDLED_MULTI"].add(s_name)
            bucket.counts["ACTOR_TAG_UNHANDLED_MULTI"] += occ_cnt
            if len(bucket.examples_by_class["ACTOR_TAG_UNHANDLED_MULTI"]) < bucket.max_examples:
                bucket.examples_by_class["ACTOR_TAG_UNHANDLED_MULTI"].append({
                    "actor": actor_tag,
                    "occurrences": occ_cnt,
                    "series_count": len(actor_series[actor_tag]),
                })
        paren_matches = _ACTOR_PAREN_RE.findall(actor_tag)
        if paren_matches:
            norm_tag, exp_g = normalize_actor_tag(actor_tag)
            for pm in paren_matches:
                paren_variant_counts[pm.strip().lower()] += occ_cnt
            # Flag parenthetical variant when normalize_actor_tag leaves parentheses intact
            if "(" in norm_tag and ")" in norm_tag and exp_g is None:
                for s_name in actor_series[actor_tag]:
                    bucket.series_by_class["ACTOR_TAG_PAREN_VARIANT"].add(s_name)
                bucket.counts["ACTOR_TAG_PAREN_VARIANT"] += occ_cnt
                if len(bucket.examples_by_class["ACTOR_TAG_PAREN_VARIANT"]) < bucket.max_examples:
                    bucket.examples_by_class["ACTOR_TAG_PAREN_VARIANT"].append({
                        "actor": actor_tag,
                        "normalized": norm_tag,
                        "occurrences": occ_cnt,
                        "series_sample": sample_series,
                    })

    # Build impact-sorted summary table
    priority_rank = {"P0": 0, "P1": 1, "P2": 2}
    class_summary: List[Dict[str, Any]] = []
    for cls_name, cnt in bucket.counts.items():
        prio, mod = _FINDING_META.get(cls_name, ("P2", "unknown"))
        class_summary.append({
            "class": cls_name,
            "priority": prio,
            "count": int(cnt),
            "affected_series": len(bucket.series_by_class[cls_name]),
            "target_module": mod,
        })
    class_summary.sort(key=lambda r: (priority_rank.get(r["priority"], 9), -r["affected_series"], -r["count"], r["class"]))

    elapsed_s = round(time.monotonic() - t0, 2)
    findings: Dict[str, Any] = {
        "summary": {
            "mode": mode,
            "index_path": str(index_path),
            "out_dir": str(out_resolved),
            "episodes_audited_pl": episodes_audited_pl,
            "episodes_audited_pairs": episodes_audited_pairs,
            "unique_series_audited": len(audited_series),
            "dialogue_lines_audited_pl": dialogue_lines_audited_pl,
            "parse_failures": parse_failures,
            "elapsed_seconds": elapsed_s,
        },
        "class_summary": class_summary,
        "counts": dict(bucket.counts),
        "affected_series_counts": {k: len(v) for k, v in bucket.series_by_class.items()},
        "examples": dict(bucket.examples_by_class),
        "actor_audit": {
            "unique_actor_tags": len(actor_counts),
            "paren_variants_top30": paren_variant_counts.most_common(30),
        },
        "e1_regex_histograms": {
            "matched_2p_pl_top50": matched_2p_pl_counts.most_common(50),
            "informal_tv_top50": informal_tv_counts.most_common(50),
            "gendered_2p_sg_top50": gendered_2p_sg_counts.most_common(50),
            "honorific_leak_top50": honorific_leak_counts.most_common(50),
            "non_virile_1p_top30": non_virile_1p_counts.most_common(30),
            "non_virile_2p_top30": non_virile_2p_counts.most_common(30),
        },
        "long_turn_gap_stats": {
            "turns_checked": long_turns_checked,
            "turns_gt_15s": long_turns_gt_15s,
            "turns_gt_35s": long_turns_gt_35s,
        },
    }

    findings_path = out_resolved / "audit_findings.json"
    report_path = out_resolved / "raport_klas_bledow.md"
    findings_path.write_text(json.dumps(findings, ensure_ascii=False, indent=2), encoding="utf-8")
    report_path.write_text(_render_markdown_report(findings), encoding="utf-8")
    return findings


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Deterministic production-code auditor over subtitle corpora (0.00 PLN).")
    parser.add_argument("--index", required=True, help="Path to corpus_index.jsonl")
    parser.add_argument("--out-dir", default=r"E:\corpus_analysis", help="Output directory outside repo")
    parser.add_argument("--extracted-dir", default=None, help="Optional extracted dir (default: <out-dir>/extracted)")
    parser.add_argument("--mode", choices=("pl-only", "full"), default="pl-only", help="Audit scope")
    parser.add_argument("--limit-episodes", type=int, default=0, help="Max episodes to audit (0 = all)")
    parser.add_argument("--max-examples", type=int, default=20, help="Max stored examples per finding class")
    args = parser.parse_args(argv)

    findings = run_corpus_code_audit(
        index_path=Path(args.index),
        out_dir=Path(args.out_dir),
        mode=args.mode,
        limit_episodes=args.limit_episodes,
        max_examples=args.max_examples,
        extracted_dir=Path(args.extracted_dir) if args.extracted_dir else None,
    )
    sm = findings["summary"]
    print(
        f"CORPUS CODE AUDIT DONE: mode={sm['mode']} | episodes_pl={sm['episodes_audited_pl']} | "
        f"pairs={sm['episodes_audited_pairs']} | lines_pl={sm['dialogue_lines_audited_pl']} | "
        f"classes={len(findings['class_summary'])} | elapsed={sm['elapsed_seconds']}s"
    )
    print(f"  findings: {sm['out_dir']}\\audit_findings.json")
    print(f"  report:   {sm['out_dir']}\\raport_klas_bledow.md")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

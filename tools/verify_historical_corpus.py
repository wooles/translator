"""
tools/verify_historical_corpus.py — Standard 12.3.0 (W2–W3 + G4):
Runs deterministic offline replay via evaluate_episode_e1 across historical corpus triples,
reporting CERTIFIED and LEGACY cohorts separately, failing on CERTIFIED regressions,
and auditing cross-episode terminology consistency for multi-episode series.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from tools.audit_e1_gate import evaluate_episode_e1


def _find_triple_in_dir(ep_dir: Path) -> Optional[Tuple[Path, Path, Path]]:
    """Finds (events_jsonl, pl_sub, en_sub) in an episode folder if complete."""
    if not ep_dir.is_dir():
        return None
    manifest_p = ep_dir / "manifest.json"
    if manifest_p.exists():
        try:
            m = json.loads(manifest_p.read_text(encoding="utf-8"))
            files = m.get("files") or {}
            ev_n, pl_n, en_n = files.get("events"), files.get("pl"), files.get("en")
            if ev_n and pl_n and en_n:
                ev_p, pl_p, en_p = ep_dir / ev_n, ep_dir / pl_n, ep_dir / en_n
                if ev_p.is_file() and pl_p.is_file() and en_p.is_file():
                    return ev_p, pl_p, en_p
        except Exception:
            pass

    jsonls = sorted(ep_dir.glob("*_events.jsonl")) or sorted(ep_dir.glob("*.jsonl"))
    en_cands = sorted(ep_dir.glob("*.en.ass")) or sorted(ep_dir.glob("*.en.srt")) or sorted(ep_dir.glob("*.extracted.ass"))
    en_set = {p.resolve() for p in en_cands}
    pl_cands = [
        p
        for p in sorted(ep_dir.glob("*.ass"))
        if p.resolve() not in en_set and not p.name.lower().endswith((".en.ass", ".extracted.ass"))
    ]
    if not pl_cands:
        pl_cands = [
            p
            for p in sorted(ep_dir.glob("*.srt"))
            if p.resolve() not in en_set and not p.name.lower().endswith((".en.srt", ".extracted.srt"))
        ]
    if not jsonls or not pl_cands or not en_cands:
        return None
    return jsonls[0], pl_cands[0], en_cands[0]


def _discover_episode_dirs(corpus_root: Path, extra_dirs: Optional[List[Path]] = None) -> List[Tuple[str, str, Path]]:
    """Discovers (series_slug, ep_tag, dir_path) entries across corpus root and optional extra_dirs."""
    found: List[Tuple[str, str, Path]] = []
    seen_resolved: set = set()

    if corpus_root.exists() and corpus_root.is_dir():
        for series_dir in sorted(p for p in corpus_root.iterdir() if p.is_dir()):
            if _find_triple_in_dir(series_dir) is not None:
                res = series_dir.resolve()
                if res not in seen_resolved:
                    seen_resolved.add(res)
                    found.append((series_dir.name, series_dir.name, series_dir))
                continue
            for ep_dir in sorted(p for p in series_dir.iterdir() if p.is_dir()):
                if _find_triple_in_dir(ep_dir) is not None:
                    res = ep_dir.resolve()
                    if res not in seen_resolved:
                        seen_resolved.add(res)
                        found.append((series_dir.name, ep_dir.name, ep_dir))

    for ex in (extra_dirs or []):
        ex_p = Path(ex)
        if not ex_p.exists() or not ex_p.is_dir():
            continue
        if _find_triple_in_dir(ex_p) is not None:
            res = ex_p.resolve()
            if res not in seen_resolved:
                seen_resolved.add(res)
                s_name = ex_p.parent.name if ex_p.parent and ex_p.parent != ex_p else ex_p.name
                found.append((s_name, ex_p.name, ex_p))
        else:
            for sub in sorted(p for p in ex_p.rglob("*") if p.is_dir()):
                if _find_triple_in_dir(sub) is not None:
                    res = sub.resolve()
                    if res not in seen_resolved:
                        seen_resolved.add(res)
                        found.append((sub.parent.name, sub.name, sub))

    return found


def _extract_glossary_and_capital_pairs(events_path: Path) -> Dict[str, Counter]:
    """
    Extracts locked_glossary / glossary mappings observed across episodes for drift detection.
    Returns {en_term_lower: Counter({pl_surface: count})}.
    """
    term_map: Dict[str, Counter] = defaultdict(Counter)
    en_lines: List[Tuple[str, str]] = []
    gloss_keys: Dict[str, str] = {}

    with events_path.open("r", encoding="utf-8") as fh:
        for raw_line in fh:
            s = raw_line.strip()
            if not s:
                continue
            rec = json.loads(s)
            st = rec.get("stage")
            pl = rec.get("payload") or {}
            if st == "series_bible":
                lg = pl.get("locked_glossary") or {}
                if isinstance(lg, dict):
                    for k, v in lg.items():
                        if k and v:
                            gloss_keys[str(k).strip()] = str(v).strip()
                            term_map[str(k).strip().lower()][str(v).strip()] += 1
            elif st == "line_evolution":
                en_t = str(pl.get("en_text") or "").strip()
                pl_t = str(pl.get("linter_pl") or pl.get("phase2_pl") or pl.get("phase1_pl") or "").strip()
                if en_t and pl_t:
                    en_lines.append((en_t, pl_t))

    for en_k in gloss_keys:
        if len(en_k) < 4:
            continue
        re_k = re.compile(rf"\b{re.escape(en_k)}\b", re.IGNORECASE)
        for en_t, pl_t in en_lines:
            if re_k.search(en_t):
                pl_clean = re.sub(r"\{[^}]*\}", "", pl_t).replace(r"\N", " ").strip()
                if gloss_keys[en_k].lower() in pl_clean.lower():
                    term_map[en_k.lower()][gloss_keys[en_k]] += 1
                elif re_k.search(pl_clean):
                    term_map[en_k.lower()][f"[UNTRANSLATED:{en_k}]"] += 1

    return term_map


def check_series_terminology_consistency(
    episode_entries: List[Tuple[str, str, Path, Path]]
) -> List[Dict[str, Any]]:
    """
    G4 cross-episode consistency audit: compares EN -> PL mappings for terms
    occurring in >= 2 episodes of the same series and reports any terminology drift.
    """
    by_series: Dict[str, List[Tuple[str, Path]]] = defaultdict(list)
    for series_slug, ep_tag, _ep_dir, ev_path in episode_entries:
        by_series[series_slug].append((ep_tag, ev_path))

    drifts: List[Dict[str, Any]] = []
    for series_slug, eps in sorted(by_series.items()):
        if len(eps) < 2:
            continue
        term_per_ep: Dict[str, Dict[str, Counter]] = defaultdict(dict)
        for ep_tag, ev_path in eps:
            t_map = _extract_glossary_and_capital_pairs(ev_path)
            for term_k, cnt in t_map.items():
                term_per_ep[term_k][ep_tag] = cnt
        for term_k, ep_dict in sorted(term_per_ep.items()):
            if len(ep_dict) < 2:
                continue
            top_by_ep = {
                ep_tag: cnt.most_common(1)[0][0]
                for ep_tag, cnt in sorted(ep_dict.items())
                if cnt
            }
            unique_vals = {v.lower() for v in top_by_ep.values()}
            if len(unique_vals) > 1:
                drifts.append(
                    {
                        "series": series_slug,
                        "term": term_k,
                        "per_episode": top_by_ep,
                    }
                )
    return drifts


def verify_corpus(
    corpus_root: Path,
    check_series: Optional[str] = None,
    extra_dirs: Optional[List[Path]] = None,
    overrides_dir: Optional[Path] = None,
) -> Dict[str, Any]:
    """Runs offline verification over historical corpus and returns structured summary + exit_code."""
    discovered = _discover_episode_dirs(corpus_root, extra_dirs=extra_dirs)
    if check_series:
        cs_low = check_series.strip().lower()
        discovered = [
            item for item in discovered
            if cs_low in item[0].lower() or item[0].lower() == cs_low
        ]

    certified_results: List[Dict[str, Any]] = []
    legacy_results: List[Dict[str, Any]] = []
    consistency_inputs: List[Tuple[str, str, Path, Path]] = []
    certified_regressions: List[Dict[str, Any]] = []

    for series_slug, ep_tag, ep_dir in discovered:
        triple = _find_triple_in_dir(ep_dir)
        if triple is None:
            continue
        ev_p, pl_p, en_p = triple
        manifest_p = ep_dir / "manifest.json"
        manifest: Dict[str, Any] = {}
        if manifest_p.exists():
            try:
                manifest = json.loads(manifest_p.read_text(encoding="utf-8"))
            except Exception:
                manifest = {}

        cohort = str(manifest.get("cohort") or "LEGACY").strip().upper()
        if cohort not in ("CERTIFIED", "LEGACY"):
            cohort = "LEGACY"

        res = evaluate_episode_e1(ev_p, pl_p, en_p, overrides_dir=overrides_dir)
        prev_verdict = (manifest.get("gate_verdict") or {})
        prev_red = prev_verdict.get("red_count")
        prev_amber = prev_verdict.get("amber_count")
        cur_red = len(res.get("red_flags") or [])
        cur_amber = len(res.get("amber_flags") or [])

        is_certified_regression = bool(
            cohort == "CERTIFIED" and (res["status"] != "GREEN" or cur_red > 0 or cur_amber > 0)
        )
        entry = {
            "series": series_slug,
            "episode": ep_tag,
            "dir": str(ep_dir),
            "cohort": cohort,
            "status": res["status"],
            "exit_code": res["exit_code"],
            "certified_regression": is_certified_regression,
            "red_count": cur_red,
            "amber_count": cur_amber,
            "delta_red": (cur_red - prev_red) if isinstance(prev_red, int) else None,
            "delta_amber": (cur_amber - prev_amber) if isinstance(prev_amber, int) else None,
            "red_flags": res["red_flags"],
            "amber_flags": res["amber_flags"],
            "metrics": res["metrics"],
        }
        if cohort == "CERTIFIED":
            certified_results.append(entry)
            if is_certified_regression:
                certified_regressions.append(entry)
        else:
            legacy_results.append(entry)

        consistency_inputs.append((series_slug, ep_tag, ep_dir, ev_p))

    drifts = check_series_terminology_consistency(consistency_inputs)
    exit_code = 1 if certified_regressions else 0
    return {
        "corpus_root": str(corpus_root),
        "total_episodes": len(certified_results) + len(legacy_results),
        "certified_count": len(certified_results),
        "certified_green_count": len(certified_results) - len(certified_regressions),
        "legacy_count": len(legacy_results),
        "certified": certified_results,
        "legacy": legacy_results,
        "certified_regressions": certified_regressions,
        "terminology_drifts": drifts,
        "exit_code": exit_code,
    }


def _build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Verify historical corpus offline via E1 gate (Standard 12.3.0)")
    p.add_argument("--corpus-root", default="Artefakty/Tłumaczenia", help="Historical corpus root directory")
    p.add_argument("--check-series", default=None, help="Filter series slug & audit cross-episode terminology consistency")
    p.add_argument("--extra-dir", action="append", default=[], help="Additional episode directory (repeatable)")
    p.add_argument("--overrides-dir", default=None, help="Optional series_memory_overrides directory")
    p.add_argument("--json", action="store_true", help="Output raw JSON summary")
    return p


def main(argv: Optional[List[str]] = None) -> int:
    args = _build_parser().parse_args(argv)
    report = verify_corpus(
        corpus_root=Path(args.corpus_root),
        check_series=args.check_series,
        extra_dirs=[Path(d) for d in (args.extra_dir or [])],
        overrides_dir=(Path(args.overrides_dir) if args.overrides_dir else None),
    )

    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return report["exit_code"]

    cert_green = report.get("certified_green_count", len(report["certified"]) - len(report["certified_regressions"]))
    print(f"=== HISTORICAL CORPUS REPLAY (root={report['corpus_root']}, total={report['total_episodes']}) ===")
    print(f"\n[COHORT: CERTIFIED] ({len(report['certified'])} episodes: {cert_green} GREEN, {len(report['certified_regressions'])} regressions)")
    if not report["certified"]:
        print("  (none)")
    for item in report["certified"]:
        ov = item["metrics"].get("applied_override_file")
        ov_str = f" [override={Path(ov).name}]" if ov else ""
        reg_tag = " [CERTIFIED_REGRESSION]" if item.get("certified_regression") else ""
        print(
            f"  - {item['series']}/{item['episode']}: {item['status']}{reg_tag} "
            f"(RED={item['red_count']}, AMBER={item['amber_count']}, "
            f"max_CPS={item['metrics'].get('max_cps')}, max_CPL={item['metrics'].get('max_cpl')}){ov_str}"
        )
        for rf in item["red_flags"]:
            print(f"      RED: {rf['code']} -> {rf['snippet']}")
        for af in item["amber_flags"]:
            print(f"      AMBER: {af['code']} -> {af['snippet']}")

    print(f"\n[COHORT: LEGACY] ({len(report['legacy'])} episodes)")
    if not report["legacy"]:
        print("  (none)")
    for item in report["legacy"]:
        delta_s = ""
        if item["delta_red"] is not None or item["delta_amber"] is not None:
            delta_s = f", delta=({item['delta_red']:+d}R/{item['delta_amber']:+d}A)"
        ov = item["metrics"].get("applied_override_file")
        ov_str = f" [override={Path(ov).name}]" if ov else ""
        print(
            f"  - {item['series']}/{item['episode']}: {item['status']} "
            f"(RED={item['red_count']}, AMBER={item['amber_count']}{delta_s}, "
            f"max_CPS={item['metrics'].get('max_cps')}, max_CPL={item['metrics'].get('max_cpl')}){ov_str}"
        )
        for rf in item["red_flags"]:
            print(f"      RED: {rf['code']} -> {rf['snippet']}")
        for af in item["amber_flags"]:
            print(f"      AMBER: {af['code']} -> {af['snippet']}")

    print(f"\n[TERMINOLOGY CONSISTENCY (G4)] (drifts={len(report['terminology_drifts'])})")
    for d in report["terminology_drifts"]:
        print(f"  - {d['series']} term={d['term']!r}: {d['per_episode']}")

    if report["certified_regressions"]:
        reg_names = ", ".join(f"{r['series']}/{r['episode']}" for r in report["certified_regressions"])
        print(f"\n[CERTIFIED_REGRESSION] Detected {len(report['certified_regressions'])} regression(s) on CERTIFIED cohort: {reg_names}")

    verdict = "PASS" if report["exit_code"] == 0 else f"FAIL ({len(report['certified_regressions'])} CERTIFIED_REGRESSION)"
    print(f"\nCORPUS VERDICT: {verdict}")
    return report["exit_code"]


if __name__ == "__main__":
    sys.exit(main())

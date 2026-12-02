"""
tools/import_to_corpus.py — Standard 12.3.0 (W1–W3):
Imports a complete verified episode triple (events.jsonl, pl.ass, en.ass/.srt) into the
local historical corpus directory (<corpus-root>/<series>/<ep>/) with manifest.json.
"""

from __future__ import annotations

import argparse
import datetime
import json
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

import pysubs2

from tools.audit_e1_gate import evaluate_episode_e1


def _detect_git_head(repo_root: Path) -> str:
    try:
        res = subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"],
            cwd=str(repo_root),
            capture_output=True,
            text=True,
            check=True,
        )
        return res.stdout.strip() or "UNKNOWN"
    except Exception:
        return "UNKNOWN"


def validate_triple_completeness(events_path: Path, pl_path: Path, en_path: Path) -> List[str]:
    """W1: Verifies that all three episode files exist, are non-empty, and parse cleanly."""
    errors: List[str] = []
    for label, p in (("events", events_path), ("pl", pl_path), ("en", en_path)):
        if not p.exists() or not p.is_file():
            errors.append(f"Missing {label} file: {p}")
        elif p.stat().st_size == 0:
            errors.append(f"Empty {label} file: {p}")
    if errors:
        return errors

    try:
        valid_json_lines = 0
        with events_path.open("r", encoding="utf-8") as fh:
            for line in fh:
                s = line.strip()
                if not s:
                    continue
                json.loads(s)
                valid_json_lines += 1
        if valid_json_lines == 0:
            errors.append(f"Events file contains zero JSONL records: {events_path}")
    except Exception as exc:
        errors.append(f"Invalid JSONL events file {events_path}: {exc}")

    for label, sp in (("pl", pl_path), ("en", en_path)):
        try:
            subs = pysubs2.load(str(sp), encoding="utf-8")
            if not any(not ev.is_comment for ev in subs):
                errors.append(f"Subtitle file {label} contains zero dialogue events: {sp}")
        except Exception as exc:
            errors.append(f"Invalid subtitle file ({label}) {sp}: {exc}")

    return errors


def import_episode_triple(
    events_path: Path,
    pl_path: Path,
    en_path: Path,
    series: str,
    ep: str,
    cohort: str = "CERTIFIED",
    corpus_root: Path = Path("Artefakty/Tłumaczenia"),
    git_head: Optional[str] = None,
) -> Dict[str, Any]:
    """Validates and copies a complete episode triple into <corpus-root>/<series>/<ep>/ with manifest.json."""
    ev_p = Path(events_path)
    pl_p = Path(pl_path)
    en_p = Path(en_path)
    errors = validate_triple_completeness(ev_p, pl_p, en_p)
    if errors:
        raise ValueError("; ".join(errors))

    cohort_norm = str(cohort or "CERTIFIED").strip().upper()
    if cohort_norm not in ("CERTIFIED", "LEGACY"):
        raise ValueError(f"Unsupported cohort '{cohort}'. Expected CERTIFIED or LEGACY.")

    dest_dir = Path(corpus_root) / str(series).strip() / str(ep).strip()
    dest_dir.mkdir(parents=True, exist_ok=True)

    dst_ev = dest_dir / ev_p.name
    dst_pl = dest_dir / pl_p.name
    dst_en = dest_dir / en_p.name

    for src, dst in ((ev_p, dst_ev), (pl_p, dst_pl), (en_p, dst_en)):
        if src.resolve() != dst.resolve():
            shutil.copy2(str(src), str(dst))

    gate_res = evaluate_episode_e1(dst_ev, dst_pl, dst_en)
    resolved_head = git_head or _detect_git_head(REPO_ROOT)

    manifest: Dict[str, Any] = {
        "series": str(series).strip(),
        "episode": str(ep).strip(),
        "git_head": resolved_head,
        "cohort": cohort_norm,
        "imported_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "files": {
            "events": dst_ev.name,
            "pl": dst_pl.name,
            "en": dst_en.name,
        },
        "gate_verdict": {
            "status": gate_res.get("status"),
            "exit_code": gate_res.get("exit_code"),
            "red_count": len(gate_res.get("red_flags") or []),
            "amber_count": len(gate_res.get("amber_flags") or []),
            "red_flags": gate_res.get("red_flags") or [],
            "amber_flags": gate_res.get("amber_flags") or [],
            "metrics": gate_res.get("metrics") or {},
        },
    }
    manifest_path = dest_dir / "manifest.json"
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    manifest["manifest_path"] = str(manifest_path)
    return manifest


def _build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Import verified episode triple into historical corpus (Standard 12.3.0)")
    p.add_argument("--events", required=True, help="Path to *_events.jsonl")
    p.add_argument("--pl", required=True, help="Path to translated .ass")
    p.add_argument("--en", required=True, help="Path to source .en.ass / .en.srt")
    p.add_argument("--series", required=True, help="Canonical series directory slug")
    p.add_argument("--ep", required=True, help="Episode directory tag (e.g. ep09_1234abc)")
    p.add_argument("--cohort", choices=["CERTIFIED", "LEGACY"], default="CERTIFIED", help="Corpus cohort classification")
    p.add_argument("--corpus-root", default="Artefakty/Tłumaczenia", help="Corpus root directory")
    p.add_argument("--git-head", default=None, help="Explicit git HEAD short SHA override")
    return p


def main(argv: Optional[List[str]] = None) -> int:
    args = _build_parser().parse_args(argv)
    try:
        manifest = import_episode_triple(
            events_path=Path(args.events),
            pl_path=Path(args.pl),
            en_path=Path(args.en),
            series=args.series,
            ep=args.ep,
            cohort=args.cohort,
            corpus_root=Path(args.corpus_root),
            git_head=args.git_head,
        )
    except Exception as exc:
        print(f"[IMPORT ERROR] {exc}", file=sys.stderr)
        return 1

    gv = manifest["gate_verdict"]
    print(
        f"[IMPORTED {manifest['cohort']}] {manifest['series']}/{manifest['episode']} "
        f"(git={manifest['git_head']}) -> E1={gv['status']} (RED={gv['red_count']}, AMBER={gv['amber_count']})"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())

"""Command line entry point."""
from __future__ import annotations

import argparse
import json
import sys
from datetime import date
from pathlib import Path

from . import __version__
from .extract import extract
from .llm import CommandLLM
from .report import to_csv, to_json, to_text
from .risk import SEVERITY_ORDER, Policy, review
from .text import ContractError, load_text


def _inputs(paths: list[str]) -> list[Path]:
    out: list[Path] = []
    for p in map(Path, paths):
        if p.is_dir():
            out += sorted(x for x in p.iterdir() if x.suffix.lower() in (".txt", ".md", ".pdf"))
        else:
            out.append(p)
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="clausewatch", description="Extract and review key terms in contracts.")
    ap.add_argument("paths", nargs="+", help="contract files (.txt, .md, .pdf) or folders")
    ap.add_argument("--side", choices=["customer", "supplier"], help="whose side you are on (overrides the policy)")
    ap.add_argument("--policy", help="JSON policy with thresholds")
    ap.add_argument("--format", choices=["text", "json"], default="text")
    ap.add_argument("--csv", help="write one row per contract to this CSV")
    ap.add_argument("--out", help="write the report here instead of stdout")
    ap.add_argument("--llm-cmd", help="command that reads a prompt on stdin and prints JSON (fallback only)")
    ap.add_argument("--as-of", help="date for --due-within (YYYY-MM-DD, default today)")
    ap.add_argument("--due-within", type=int, help="list contracts whose opt-out deadline falls within N days")
    ap.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    a = ap.parse_args(argv)
    try:
        raw = json.loads(Path(a.policy).read_text(encoding="utf-8")) if a.policy else {}
        if a.side:
            raw["side"] = a.side
        policy = Policy.from_dict(raw)
        as_of = date.fromisoformat(a.as_of) if a.as_of else date.today()
        files = _inputs(a.paths)
        if not files:
            raise ContractError("no contract files found")
        llm = CommandLLM(a.llm_cmd) if a.llm_cmd else None
        reviews = [review(extract(f.name, load_text(f), llm), policy, as_of) for f in files]
    except (ContractError, ValueError, OSError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    deadlines = None
    if a.due_within is not None:
        deadlines = sorted(((r, (r.opt_out_deadline - as_of).days) for r in reviews
                            if r.opt_out_deadline and 0 <= (r.opt_out_deadline - as_of).days <= a.due_within),
                           key=lambda x: x[1])
    text = to_json(reviews, deadlines) if a.format == "json" else to_text(reviews, deadlines)
    if a.out:
        Path(a.out).write_text(text, encoding="utf-8")
    else:
        sys.stdout.write(text)
    if a.csv:
        Path(a.csv).write_text(to_csv(reviews), encoding="utf-8")
    return 1 if any(SEVERITY_ORDER.get(r.worst, -1) >= SEVERITY_ORDER["high"] for r in reviews) else 0

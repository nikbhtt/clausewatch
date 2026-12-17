"""Text, JSON and CSV output for one or many contracts."""
from __future__ import annotations

import csv
import io
import json
from datetime import date

from .risk import Review

COLUMNS = ["contract", "effective_date", "initial_term_months", "renewal_date", "auto_renews",
           "renewal_term_months", "non_renewal_notice_days", "opt_out_deadline", "convenience_party",
           "convenience_notice_days", "cure_period_days", "cap_type", "cap_months", "cap_amount",
           "payment_days", "late_interest_pct_month", "worst_flag", "flags", "llm_fields"]


def _fmt(v) -> str:
    if v is None:
        return ""
    if isinstance(v, date):
        return v.isoformat()
    if isinstance(v, bool):
        return "yes" if v else "no"
    return str(v)


def row(r: Review) -> dict:
    ex = r.extraction
    out = {c: _fmt(ex.get(c)) for c in COLUMNS}
    out.update(contract=ex.name, renewal_date=_fmt(r.renewal_date), opt_out_deadline=_fmt(r.opt_out_deadline),
               worst_flag=r.worst, flags=str(len(r.flags)),
               llm_fields=" ".join(f.name for f in ex.facts if f.source == "llm"))
    return out


def to_csv(reviews: list[Review]) -> str:
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=COLUMNS, lineterminator="\n")
    w.writeheader()
    for r in reviews:
        w.writerow(row(r))
    return buf.getvalue()


def to_json(reviews: list[Review], deadlines: list[tuple[Review, int]] | None = None) -> str:
    return json.dumps({
        "contracts": [{
            "contract": r.extraction.name,
            "renewal_date": _fmt(r.renewal_date) or None,
            "opt_out_deadline": _fmt(r.opt_out_deadline) or None,
            "worst_flag": r.worst,
            "facts": [f.to_dict() for f in r.extraction.facts],
            "flags": [f.to_dict() for f in r.flags],
            "llm_rejected": r.extraction.llm_rejected,
        } for r in reviews],
        "upcoming_deadlines": [{"contract": r.extraction.name, "opt_out_deadline": r.opt_out_deadline.isoformat(),
                                "days_left": d} for r, d in (deadlines or [])],
    }, indent=2)


def _short(q: str, n: int = 140) -> str:
    return q if len(q) <= n else q[: n - 3] + "..."


def to_text(reviews: list[Review], deadlines: list[tuple[Review, int]] | None = None) -> str:
    lines = []
    if deadlines:
        lines.append("Opt-out deadlines coming up")
        for r, d in deadlines:
            lines.append(f"  {r.opt_out_deadline.isoformat()}  ({d} days)  {r.extraction.name}")
        lines.append("")
    for r in reviews:
        ex = r.extraction
        lines.append(f"== {ex.name}  [{r.worst}]")
        if r.opt_out_deadline:
            lines.append(f"   next renewal you can still stop: {r.renewal_date.isoformat()}, "
                         f"give notice by {r.opt_out_deadline.isoformat()}")
        elif r.renewal_date:
            lines.append(f"   initial term ends {r.renewal_date.isoformat()}")
        for f in ex.facts:
            src = " (LLM)" if f.source == "llm" else ""
            lines.append(f"   {f.name:<26} {_fmt(f.value):<20} {f.clause}{src}")
        for fl in r.flags:
            lines.append(f"   ! {fl.severity:<6} {fl.message}")
            if fl.quote:
                lines.append(f"            \"{_short(fl.quote)}\"")
        for rej in ex.llm_rejected:
            lines.append(f"   ? LLM answer for {rej['topic']} in {rej['clause']} rejected: {rej['reason']}")
        lines.append("")
    return "\n".join(lines)

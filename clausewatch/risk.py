"""Turn extracted terms into key dates and review flags for a human."""
from __future__ import annotations

import calendar
from dataclasses import dataclass, field, fields
from datetime import date, timedelta

from .extract import Extraction

SEVERITY_ORDER = {"info": 0, "low": 1, "medium": 2, "high": 3}
CUSTOMER_PARTIES = {"customer", "client", "buyer", "licensee"}
SUPPLIER_PARTIES = {"supplier", "provider", "vendor", "licensor", "company", "contractor"}


@dataclass
class Policy:
    side: str = "customer"
    max_renewal_notice_days: int = 30
    min_cap_months: int = 12
    min_payment_days: int = 30
    max_payment_days: int = 45
    max_late_interest_pct_month: float = 1.5
    max_convenience_notice_days: int = 90
    min_convenience_notice_days: int = 30

    @classmethod
    def from_dict(cls, raw: dict) -> "Policy":
        known = {f.name for f in fields(cls)}
        unknown = set(raw) - known
        if unknown:
            raise ValueError(f"unknown policy keys: {', '.join(sorted(unknown))}")
        p = cls(**raw)
        if p.side not in ("customer", "supplier"):
            raise ValueError("side must be 'customer' or 'supplier'")
        return p


@dataclass
class Flag:
    severity: str
    topic: str
    message: str
    clause: str = ""
    quote: str = ""

    def to_dict(self) -> dict:
        return {"severity": self.severity, "topic": self.topic, "message": self.message,
                "clause": self.clause, "quote": self.quote}


@dataclass
class Review:
    extraction: Extraction
    flags: list[Flag] = field(default_factory=list)
    renewal_date: date | None = None
    opt_out_deadline: date | None = None

    @property
    def worst(self) -> str:
        return max((f.severity for f in self.flags), key=SEVERITY_ORDER.get, default="none")


def add_months(d: date, months: int) -> date:
    y, m = divmod(d.month - 1 + months, 12)
    year, month = d.year + y, m + 1
    return date(year, month, min(d.day, calendar.monthrange(year, month)[1]))


def _flag(review: Review, severity: str, topic: str, message: str, fact_name: str | None = None):
    f = review.extraction.fact(fact_name) if fact_name else None
    review.flags.append(Flag(severity, topic, message, f.clause if f else "", f.quote if f else ""))


def next_renewal(first: date, every_months: int | None, notice_days: int | None, as_of: date | None):
    """The next renewal whose opt-out deadline has not passed yet, and that deadline.

    Without ``as_of`` the first renewal is returned. Without a renewal term the
    contract cannot be rolled forward, so the first renewal is returned too.
    """
    notice = timedelta(days=notice_days or 0)
    renewal, step = first, 0
    while as_of and every_months and renewal - notice < as_of and step < 600:
        step += 1
        renewal = add_months(first, every_months * step)
    return renewal, (renewal - notice if notice_days is not None else None)


def review(ex: Extraction, policy: Policy | None = None, as_of: date | None = None) -> Review:
    p = policy or Policy()
    r = Review(ex)
    customer = p.side == "customer"

    eff, months = ex.get("effective_date"), ex.get("initial_term_months")
    auto, notice = ex.get("auto_renews"), ex.get("non_renewal_notice_days")
    if eff and months:
        r.renewal_date = add_months(eff, months)
        if auto:
            r.renewal_date, r.opt_out_deadline = next_renewal(
                r.renewal_date, ex.get("renewal_term_months") or months, notice, as_of)

    # Renewal
    if auto:
        if notice is None:
            _flag(r, "medium", "renewal", "Auto-renews, but no non-renewal notice period was found.", "auto_renews")
        elif customer and notice > p.max_renewal_notice_days:
            when = f" Opt-out deadline: {r.opt_out_deadline.isoformat()}." if r.opt_out_deadline else ""
            _flag(r, "medium", "renewal", f"Auto-renews and needs {notice} days' notice to stop it (policy: {p.max_renewal_notice_days}).{when}", "non_renewal_notice_days")
    elif auto is None:
        _flag(r, "low", "renewal", "No renewal terms found; check whether the contract simply expires.")

    # Termination for convenience
    party, cnotice = ex.get("convenience_party"), ex.get("convenience_notice_days")
    if party is None:
        _flag(r, "medium" if customer else "low", "termination", "No termination-for-convenience right found for either party.")
    else:
        we_can = party == "either party" or (party in CUSTOMER_PARTIES if customer else party in SUPPLIER_PARTIES)
        they_can = party == "either party" or (party in SUPPLIER_PARTIES if customer else party in CUSTOMER_PARTIES)
        if not we_can:
            _flag(r, "medium", "termination", f"Only the {party} can terminate for convenience; we cannot.", "convenience_party")
        if they_can and cnotice is not None and cnotice < p.min_convenience_notice_days:
            _flag(r, "medium", "termination", f"The other side can terminate for convenience on {cnotice} days' notice (policy minimum {p.min_convenience_notice_days}).", "convenience_notice_days")
        if we_can and cnotice is not None and cnotice > p.max_convenience_notice_days:
            _flag(r, "low", "termination", f"Terminating for convenience needs {cnotice} days' notice (policy maximum {p.max_convenience_notice_days}).", "convenience_notice_days")

    # Limitation of liability
    cap = ex.get("cap_type")
    if cap is None:
        _flag(r, "high", "liability", "No limitation of liability found.")
    elif cap == "unlimited":
        _flag(r, "high", "liability", "Liability is unlimited.", "cap_type")
    elif cap == "fees_period" and customer and ex.get("cap_months", 0) < p.min_cap_months:
        _flag(r, "medium", "liability", f"Supplier liability is capped at {ex.get('cap_months')} months of fees (policy: at least {p.min_cap_months}).", "cap_months")
    elif cap == "fixed_amount":
        _flag(r, "low", "liability", f"Liability is capped at a fixed {ex.get('cap_amount')}; compare it with the contract value.", "cap_amount")

    # Payment
    days, interest = ex.get("payment_days"), ex.get("late_interest_pct_month")
    if days is None:
        _flag(r, "low", "payment", "No payment due period found.")
    elif customer and days < p.min_payment_days:
        _flag(r, "low", "payment", f"Invoices are due in {days} days (policy: at least {p.min_payment_days}).", "payment_days")
    elif not customer and days > p.max_payment_days:
        _flag(r, "medium", "payment", f"Customer has {days} days to pay (policy: at most {p.max_payment_days}).", "payment_days")
    if interest is not None and customer and interest > p.max_late_interest_pct_month:
        _flag(r, "medium", "payment", f"Late-payment interest is {interest}% per month (policy: at most {p.max_late_interest_pct_month}%).", "late_interest_pct_month")

    r.flags.sort(key=lambda f: -SEVERITY_ORDER[f.severity])
    return r

"""Rule-based extraction of key commercial terms, with an optional LLM fallback."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date

from .text import DATE, NUMBER, Clause, duration_days, parse_date, sentences, split_clauses, to_int

TOPICS = ("term", "renewal", "termination", "liability", "payment")
TOPIC_HINTS = {
    "term": re.compile(r"\b(term|effective date)\b", re.I),
    "renewal": re.compile(r"\brenew", re.I),
    "termination": re.compile(r"\bterminat", re.I),
    "liability": re.compile(r"\bliabilit", re.I),
    "payment": re.compile(r"\b(invoice|payment|payable)\b", re.I),
}


@dataclass
class Fact:
    topic: str
    name: str
    value: object
    clause: str
    quote: str
    source: str = "rule"

    def to_dict(self) -> dict:
        v = self.value.isoformat() if isinstance(self.value, date) else self.value
        return {"topic": self.topic, "name": self.name, "value": v, "clause": self.clause,
                "quote": self.quote, "source": self.source}


@dataclass
class Extraction:
    name: str
    facts: list[Fact] = field(default_factory=list)
    llm_rejected: list[dict] = field(default_factory=list)

    def get(self, name: str, default=None):
        for f in self.facts:
            if f.name == name:
                return f.value
        return default

    def fact(self, name: str) -> Fact | None:
        return next((f for f in self.facts if f.name == name), None)

    def has_topic(self, topic: str) -> bool:
        return any(f.topic == topic for f in self.facts)


_PARTY = r"(either party|each party|both parties|customer|client|buyer|licensee|supplier|provider|vendor|licensor|company|contractor)"
_UNIT = r"(business days?|days?|weeks?|months?|years?)"


def _add(ex: Extraction, topic, name, value, clause: Clause, quote: str):
    if ex.fact(name) is None:
        ex.facts.append(Fact(topic, name, value, clause.label, quote.strip()))


def _months(n: int, unit: str) -> int:
    unit = unit.lower()
    return n * 12 if unit.startswith("year") else n


def _rules_term(ex: Extraction, c: Clause, s: str):
    m = re.search(r"(?:effective (?:as of|on)|dated(?: as of)?|effective date[^.]{0,40}?(?:is|means|shall be|:))\s*(" + DATE + ")", s, re.I)
    if m and parse_date(m.group(1)):
        _add(ex, "term", "effective_date", parse_date(m.group(1)), c, s)
    m = re.search(r"initial (?:term|period)[^.]{0,40}?(" + NUMBER + r")\s*(months?|years?)", s, re.I)
    if m:
        _add(ex, "term", "initial_term_months", _months(to_int(m.group(1)), m.group(2)), c, s)


def _rules_renewal(ex: Extraction, c: Clause, s: str):
    if not re.search(r"renew", s, re.I):
        return
    if re.search(r"automatically renew|renew automatically|auto-?renew|shall renew for|will renew for", s, re.I):
        _add(ex, "renewal", "auto_renews", True, c, s)
    elif re.search(r"(may|can) (?:be )?renew(?:ed)? (?:only )?(?:by|upon|on) (?:mutual|written)", s, re.I):
        _add(ex, "renewal", "auto_renews", False, c, s)
    m = re.search(r"(?:successive|additional|further)\s+(?:periods? of\s+)?(" + NUMBER + r")[\s-]*(months?|years?)", s, re.I)
    if m:
        _add(ex, "renewal", "renewal_term_months", _months(to_int(m.group(1)), m.group(2)), c, s)
    m = re.search(r"(?:at least|not less than|no later than|minimum of)?\s*(" + NUMBER + r")\s*" + _UNIT + r"['’]?\s*(?:prior|before|advance|written notice|notice)", s, re.I)
    if m and re.search(r"notice", s, re.I):
        _add(ex, "renewal", "non_renewal_notice_days", duration_days(to_int(m.group(1)), m.group(2)), c, s)


def _rules_termination(ex: Extraction, c: Clause, s: str):
    m = re.search(r"(?:cure|remedy)[^.]{0,60}?within\s+(" + NUMBER + r")\s*" + _UNIT, s, re.I)
    if m and (re.search(r"terminat|breach", s, re.I) or re.search(r"terminat", c.heading, re.I)):
        _add(ex, "termination", "cure_period_days", duration_days(to_int(m.group(1)), m.group(2)), c, s)
    if not re.search(r"terminat", s, re.I):
        return
    conv = re.search(r"for convenience|for any reason|without cause|at any time for no reason", s, re.I)
    if conv:
        who = re.search(_PARTY + r"[^.]{0,40}?may[^.]{0,30}?terminat", s, re.I)
        party = who.group(1).lower() if who else "unspecified"
        if party in ("each party", "both parties"):
            party = "either party"
        _add(ex, "termination", "convenience_party", party, c, s)
        m = re.search(r"(" + NUMBER + r")\s*" + _UNIT + r"['’]?\s*(?:prior )?(?:written )?(?:notice|prior)", s, re.I)
        if m:
            _add(ex, "termination", "convenience_notice_days", duration_days(to_int(m.group(1)), m.group(2)), c, s)


_MONEY = r"(?:USD|INR|EUR|GBP|US\$|\$|₹|€|£|Rs\.?)\s?[\d,]+(?:\.\d+)?(?:\s?(?:lakh|crore|million))?"


def _rules_liability(ex: Extraction, c: Clause, s: str):
    if not re.search(r"liabilit", s, re.I):
        return
    if re.search(r"unlimited liability|liability[^.]{0,40}shall be unlimited|shall not be limited", s, re.I) and not re.search(r"except|exclud", s[:40], re.I):
        _add(ex, "liability", "cap_type", "unlimited", c, s)
        return
    if not re.search(r"exceed|limited to|capped|cap |maximum|in no event", s, re.I):
        return
    m = re.search(r"(?:fees|amounts|charges)[^.]{0,60}?(?:in|during|for) the\s+(" + NUMBER + r")\s*(months?|years?)", s, re.I)
    if m:
        _add(ex, "liability", "cap_type", "fees_period", c, s)
        _add(ex, "liability", "cap_months", _months(to_int(m.group(1)), m.group(2)), c, s)
        return
    m = re.search(_MONEY, s)
    if m:
        _add(ex, "liability", "cap_type", "fixed_amount", c, s)
        _add(ex, "liability", "cap_amount", m.group(0).strip(), c, s)
        return
    if re.search(r"total (?:fees|amounts|contract value)|fees paid", s, re.I):
        _add(ex, "liability", "cap_type", "total_fees", c, s)


def _rules_payment(ex: Extraction, c: Clause, s: str):
    m = re.search(r"\bnet[\s-]*(" + NUMBER + r")\b", s, re.I)
    if m and re.search(r"invoice|payment|payable|paid", s, re.I):
        _add(ex, "payment", "payment_days", to_int(m.group(1)), c, s)
    m = re.search(r"within\s+(" + NUMBER + r")\s*" + _UNIT + r"\s+(?:of|after|from|following)\s+(?:the\s+)?(?:receipt of\s+)?(?:the\s+|an?\s+|each\s+|a valid\s+|valid\s+)?(?:date of\s+)?invoice", s, re.I)
    if m:
        _add(ex, "payment", "payment_days", duration_days(to_int(m.group(1)), m.group(2)), c, s)
    m = re.search(r"(\d+(?:\.\d+)?)\s?%\s*(?:per|a|each)\s*(month|annum|year)", s, re.I)
    if m and re.search(r"late|overdue|interest|unpaid", s, re.I):
        rate = float(m.group(1))
        per_month = rate if m.group(2).lower() == "month" else round(rate / 12, 3)
        _add(ex, "payment", "late_interest_pct_month", per_month, c, s)


RULES = [_rules_term, _rules_renewal, _rules_termination, _rules_liability, _rules_payment]

# The key value each topic must have before the LLM fallback is skipped.
KEY_FIELD = {"renewal": "auto_renews", "termination": "convenience_party",
             "liability": "cap_type", "payment": "payment_days"}
FIELD_TYPES = {
    "auto_renews": bool, "renewal_term_months": int, "non_renewal_notice_days": int,
    "convenience_party": str, "convenience_notice_days": int, "cure_period_days": int,
    "cap_type": str, "cap_months": int, "cap_amount": str,
    "payment_days": int, "late_interest_pct_month": float,
}
FIELD_TOPIC = {
    "auto_renews": "renewal", "renewal_term_months": "renewal", "non_renewal_notice_days": "renewal",
    "convenience_party": "termination", "convenience_notice_days": "termination", "cure_period_days": "termination",
    "cap_type": "liability", "cap_months": "liability", "cap_amount": "liability",
    "payment_days": "payment", "late_interest_pct_month": "payment",
}
CAP_TYPES = {"unlimited", "fees_period", "fixed_amount", "total_fees"}


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", s).strip().lower()


def _accept_llm(ex: Extraction, topic: str, clause: Clause, answer: dict) -> None:
    """Keep an LLM answer only if its quote is really in the clause and its values are well-typed."""
    if not isinstance(answer, dict) or not answer:
        return
    quote = str(answer.get("quote", ""))
    reason = None
    if not quote or _norm(quote) not in _norm(clause.text):
        reason = "quote not found in clause"
    values = {k: v for k, v in answer.items() if k != "quote"}
    for k, v in values.items():
        if reason:
            break
        if FIELD_TOPIC.get(k) != topic:
            reason = f"field {k!r} not allowed for {topic}"
        elif FIELD_TYPES[k] is float and isinstance(v, int) and not isinstance(v, bool):
            continue
        elif not isinstance(v, FIELD_TYPES[k]) or (FIELD_TYPES[k] is int and isinstance(v, bool)):
            reason = f"field {k!r} has the wrong type"
        elif k == "cap_type" and v not in CAP_TYPES:
            reason = f"unknown cap_type {v!r}"
        elif FIELD_TYPES[k] is int and not 0 <= v <= 3650:
            reason = f"field {k!r} out of range"
    if reason:
        ex.llm_rejected.append({"topic": topic, "clause": clause.label, "reason": reason})
        return
    for k, v in values.items():
        if ex.fact(k) is None:
            ex.facts.append(Fact(topic, k, float(v) if FIELD_TYPES[k] is float else v, clause.label, quote, "llm"))


def extract(name: str, text: str, llm=None) -> Extraction:
    clauses = split_clauses(text)
    ex = Extraction(name)
    for c in clauses:
        for s in sentences(c.text):
            for rule in RULES:
                rule(ex, c, s)
    if llm is not None:
        for topic, key in KEY_FIELD.items():
            if ex.fact(key) is not None:
                continue
            for c in clauses:
                if TOPIC_HINTS[topic].search(c.text) or TOPIC_HINTS[topic].search(c.heading):
                    _accept_llm(ex, topic, c, llm(topic, c.text))
                    if ex.fact(key) is not None:
                        break
    return ex

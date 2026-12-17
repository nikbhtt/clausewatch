"""Loading contract text, splitting it into clauses and reading numbers."""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path


class ContractError(ValueError):
    """Raised when a contract cannot be read."""


@dataclass(frozen=True)
class Clause:
    number: str
    heading: str
    text: str
    line: int

    @property
    def label(self) -> str:
        return f"{self.number} {self.heading}".strip()


def load_text(path: str | Path) -> str:
    p = Path(path)
    if not p.exists():
        raise ContractError(f"{p}: file not found")
    if p.suffix.lower() == ".pdf":
        try:
            import pdfplumber  # optional dependency
        except ImportError as exc:
            raise ContractError("reading PDFs needs the optional extra: pip install clausewatch[pdf]") from exc
        with pdfplumber.open(p) as pdf:
            text = "\n".join(page.extract_text() or "" for page in pdf.pages)
    else:
        text = p.read_text(encoding="utf-8-sig")
    if not text.strip():
        raise ContractError(f"{p}: no text found (a scanned PDF needs OCR first)")
    return text


# "12.", "12.1", "Section 4", "ARTICLE IV", "4) Term" at the start of a line.
_HEADING = re.compile(
    r"^\s*(?:(?:[Ss]ection|SECTION|[Cc]lause|CLAUSE|[Aa]rticle|ARTICLE)\s+)?"
    r"(?P<num>\d+(?:\.\d+)*[.)]?|[IVXLC]+[.)])\s+(?P<title>[A-Z][^\n]*)$"
)


def split_clauses(text: str) -> list[Clause]:
    clauses: list[Clause] = []
    current: dict | None = None
    preamble: list[str] = []
    for i, line in enumerate(text.splitlines(), 1):
        m = _HEADING.match(line)
        if m and _is_heading(m.group("title")):
            if current:
                clauses.append(_finish(current))
            title = m.group("title").strip()
            # "5. Term. This Agreement..." keeps the sentence in the body.
            head, _, rest = title.partition(". ")
            if rest and len(head.split()) <= 5:
                current = {"number": m.group("num").rstrip(".)"), "heading": head.strip(" ."), "lines": [rest], "line": i}
            else:
                current = {"number": m.group("num").rstrip(".)"), "heading": title.strip(" ."), "lines": [], "line": i}
        elif m and re.fullmatch(r"\d+\.\d+(?:\.\d+)*\.?", m.group("num")):
            # "4.1 Supplier may terminate ..." is a numbered sub-clause with no heading.
            if current:
                clauses.append(_finish(current))
            current = {"number": m.group("num").rstrip("."), "heading": "", "lines": [m.group("title")], "line": i}
        elif current:
            current["lines"].append(line)
        else:
            preamble.append(line)
    if current:
        clauses.append(_finish(current))
    if any(s.strip() for s in preamble):
        clauses.insert(0, Clause("0", "Preamble", _clean(preamble), 1))
    if not clauses:
        clauses = [Clause("1", "", _clean(text.splitlines()), 1)]
    return clauses


def _is_heading(title: str) -> bool:
    words = len(title.split())
    head, _, rest = title.partition(". ")
    if rest and len(head.split()) <= 5:
        return True  # "5. Term. This Agreement ..."
    return words <= 12 and not (title.rstrip().endswith(".") and words > 5)


def _finish(cur: dict) -> Clause:
    return Clause(cur["number"], cur["heading"], _clean(cur["lines"]), cur["line"])


def _clean(lines: list[str]) -> str:
    return re.sub(r"\s+", " ", " ".join(lines)).strip()


def sentences(text: str) -> list[str]:
    parts = re.split(r"(?<=[.;])\s+(?=[A-Z(])", text)
    return [p.strip() for p in parts if p.strip()]


_WORDS = {
    "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8,
    "nine": 9, "ten": 10, "eleven": 11, "twelve": 12, "fourteen": 14, "fifteen": 15,
    "eighteen": 18, "twenty": 20, "twenty-four": 24, "thirty": 30, "forty": 40,
    "forty-five": 45, "sixty": 60, "seventy-five": 75, "ninety": 90, "one hundred twenty": 120,
    "one hundred eighty": 180,
}
NUMBER = r"(?:\d+|" + "|".join(sorted((re.escape(w) for w in _WORDS), key=len, reverse=True)) + r")(?:\s*\(\d+\))?"


def to_int(token: str) -> int:
    token = token.strip().lower()
    m = re.search(r"\((\d+)\)", token)
    if m:
        return int(m.group(1))
    if token.isdigit():
        return int(token)
    if token in _WORDS:
        return _WORDS[token]
    raise ValueError(f"not a number: {token!r}")


_UNIT_DAYS = {"day": 1, "business day": 1, "week": 7, "month": 30, "year": 365}


def duration_days(n: int, unit: str) -> int:
    unit = unit.lower().rstrip("s")
    return n * _UNIT_DAYS[unit]


_DATE_FORMATS = ("%B %d, %Y", "%d %B %Y", "%Y-%m-%d", "%b %d, %Y", "%d %b %Y")


def parse_date(text: str) -> date | None:
    text = re.sub(r"(\d)(st|nd|rd|th)\b", r"\1", text.strip().rstrip(".,"))
    for fmt in _DATE_FORMATS:
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    return None


DATE = r"(?:[A-Z][a-z]+ \d{1,2}(?:st|nd|rd|th)?, \d{4}|\d{1,2}(?:st|nd|rd|th)? [A-Z][a-z]+ \d{4}|\d{4}-\d{2}-\d{2})"

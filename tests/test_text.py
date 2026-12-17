from datetime import date

import pytest

from clausewatch.text import duration_days, parse_date, split_clauses, to_int


def test_split_clauses_handles_common_heading_styles():
    text = """SERVICES AGREEMENT
This Agreement is effective as of March 1, 2026.
1. Term. The initial term is twelve (12) months.
Section 2 Renewal
It renews automatically.
I agree that this line is prose, not a heading.
4.1 Supplier may terminate this Agreement for convenience on thirty (30) days notice.
ARTICLE V. Liability
Liability is limited.
"""
    clauses = split_clauses(text)
    assert [(c.number, c.heading) for c in clauses] == [
        ("0", "Preamble"), ("1", "Term"), ("2", "Renewal"), ("4.1", ""), ("V", "Liability")]
    assert clauses[1].text == "The initial term is twelve (12) months."
    assert "prose, not a heading" in clauses[2].text
    assert clauses[3].text.startswith("Supplier may terminate")


def test_numbers_durations_and_dates():
    assert to_int("sixty (60)") == 60 and to_int("forty-five") == 45 and to_int("30") == 30
    with pytest.raises(ValueError):
        to_int("several")
    assert duration_days(2, "months") == 60 and duration_days(1, "year") == 365 and duration_days(10, "business days") == 10
    assert parse_date("1st April 2026") == date(2026, 4, 1)
    assert parse_date("January 15, 2026") == date(2026, 1, 15)
    assert parse_date("2026-06-15") == date(2026, 6, 15)
    assert parse_date("next Tuesday") is None

from datetime import date

import pytest

from clausewatch.extract import extract
from clausewatch.risk import Policy, add_months, next_renewal, review

CONTRACT = """This Agreement is effective as of January 31, 2026.
1. Term
The initial term is twelve (12) months. This Agreement will automatically renew for successive twelve (12) month terms unless either party gives at least sixty (60) days notice of non-renewal.
2. Payment
Invoices are payable net 60.
3. Termination
Supplier may terminate this Agreement for convenience on fifteen (15) days notice.
4. Liability
Supplier's liability shall not exceed the fees paid in the three (3) months preceding the claim.
"""


def test_add_months_and_rolling_renewals():
    assert add_months(date(2026, 1, 31), 1) == date(2026, 2, 28)
    first = date(2027, 1, 31)
    assert next_renewal(first, 12, 60, None) == (first, date(2026, 12, 2))
    # On 1 Dec 2026 the deadline for the 2027 renewal has not passed yet.
    assert next_renewal(first, 12, 60, date(2026, 12, 1)) == (first, date(2026, 12, 2))
    # A week later it has, so the next stoppable renewal is 2028.
    assert next_renewal(first, 12, 60, date(2026, 12, 9)) == (date(2028, 1, 31), date(2027, 12, 2))


def test_customer_view_flags():
    r = review(extract("c", CONTRACT), Policy(side="customer"), as_of=date(2026, 6, 1))
    messages = " | ".join(f"{f.severity}:{f.message}" for f in r.flags)
    assert r.opt_out_deadline == date(2026, 12, 2)
    assert "medium:Auto-renews and needs 60 days" in messages
    assert "Only the supplier can terminate" in messages
    assert "other side can terminate for convenience on 15 days" in messages
    assert "capped at 3 months of fees" in messages
    assert "payment" not in {f.topic for f in r.flags}  # net 60 is fine for a customer
    assert r.worst == "medium"


def test_supplier_view_flags_differ():
    r = review(extract("c", CONTRACT), Policy(side="supplier"))
    topics = {(f.topic, f.severity) for f in r.flags}
    assert ("payment", "medium") in topics          # 60 days is too slow for a supplier
    assert not any(f.topic == "liability" for f in r.flags)  # a low cap protects the supplier
    assert not any(f.topic == "renewal" for f in r.flags)


def test_missing_liability_is_high_and_policy_is_validated():
    r = review(extract("c", "1. Payment\nInvoices are payable net 30."))
    assert r.worst == "high" and r.flags[0].message == "No limitation of liability found."
    with pytest.raises(ValueError, match="unknown policy keys"):
        Policy.from_dict({"max_notice": 30})
    with pytest.raises(ValueError, match="side"):
        Policy.from_dict({"side": "both"})

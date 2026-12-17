from clausewatch.extract import extract


def _x(text):
    return extract("t", text)


def test_term_and_renewal():
    ex = _x("This Agreement is effective as of May 5, 2026.\n1. Term\nThe initial term is two (2) years. "
            "It shall automatically renew for successive one (1) year terms unless a party gives at least "
            "sixty (60) days written notice before expiry.")
    assert ex.get("effective_date").isoformat() == "2026-05-05"
    assert ex.get("initial_term_months") == 24
    assert ex.get("auto_renews") is True
    assert ex.get("renewal_term_months") == 12
    assert ex.get("non_renewal_notice_days") == 60
    mutual = _x("1. Term\nThe Agreement may be renewed only by mutual written agreement.")
    assert mutual.get("auto_renews") is False


def test_termination_party_notice_and_cure():
    ex = _x("7. Termination\nEach party may terminate this Agreement for convenience on three (3) months' "
            "written notice. A party in breach must cure the breach within 10 business days of notice.")
    assert ex.get("convenience_party") == "either party"
    assert ex.get("convenience_notice_days") == 90
    assert ex.get("cure_period_days") == 10
    for_cause_only = _x("7. Termination\nCustomer may terminate this Agreement for material breach.")
    assert for_cause_only.get("convenience_party") is None


def test_liability_cap_kinds():
    months = _x("9. Liability\nSupplier's liability shall not exceed the fees paid in the 12 months before the claim.")
    assert (months.get("cap_type"), months.get("cap_months")) == ("fees_period", 12)
    fixed = _x("9. Liability\nIn no event shall total liability exceed USD 50,000.")
    assert (fixed.get("cap_type"), fixed.get("cap_amount")) == ("fixed_amount", "USD 50,000")
    unlimited = _x("9. Liability\nThe Supplier shall have unlimited liability for data breaches.")
    assert unlimited.get("cap_type") == "unlimited"
    total = _x("9. Liability\nLiability is limited to the total fees paid under this Agreement.")
    assert total.get("cap_type") == "total_fees"
    assert _x("9. Indemnity\nSupplier will indemnify Customer.").get("cap_type") is None


def test_payment_terms():
    a = _x("3. Payment\nInvoices are payable Net-30. Late amounts carry interest at 18% per annum.")
    assert a.get("payment_days") == 30 and a.get("late_interest_pct_month") == 1.5
    b = _x("3. Payment\nCustomer shall pay within forty-five (45) days of receipt of a valid invoice.")
    assert b.get("payment_days") == 45
    # A number next to "net" in unrelated text is not a payment term.
    c = _x("3. Scope\nThe network has net 40 switches.")
    assert c.get("payment_days") is None

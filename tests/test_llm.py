from clausewatch.extract import extract
from clausewatch.llm import build_prompt, parse_reply, StubLLM

CLAUSE = ("1. Subscription\nUnless cancelled, the subscription is renewed each year; "
          "cancellations must arrive thirty days ahead.\n2. Payment\nInvoices are payable net 30.")
QUOTE = "Unless cancelled, the subscription is renewed each year; cancellations must arrive thirty days ahead."


def test_fallback_fills_gap_with_verified_quote():
    llm = StubLLM({"renewal": {"auto_renews": True, "non_renewal_notice_days": 30, "quote": QUOTE}})
    ex = extract("c", CLAUSE, llm)
    assert ex.get("auto_renews") is True and ex.get("non_renewal_notice_days") == 30
    assert ex.fact("auto_renews").source == "llm"
    # Payment was found by the rules, so the LLM is never asked about it.
    assert "payment" not in llm.calls and ex.fact("payment_days").source == "rule"


def test_fallback_rejects_invented_quotes_bad_types_and_wrong_fields():
    cases = [
        ({"auto_renews": False, "quote": "This Agreement shall not renew."}, "quote not found"),
        ({"auto_renews": "yes", "quote": QUOTE}, "wrong type"),
        ({"payment_days": 10, "quote": QUOTE}, "not allowed"),
        ({"non_renewal_notice_days": 99999, "quote": QUOTE}, "out of range"),
    ]
    for answer, reason in cases:
        ex = extract("c", CLAUSE, StubLLM({"renewal": answer}))
        assert ex.get("auto_renews") is None and ex.get("non_renewal_notice_days") is None
        assert reason in ex.llm_rejected[0]["reason"]


def test_prompt_and_reply_parsing():
    prompt = build_prompt("liability", "Liability is limited.")
    assert "cap_type (str)" in prompt and "payment_days" not in prompt
    assert parse_reply('```json\n{"cap_type": "unlimited", "quote": "x"}\n```') == {"cap_type": "unlimited", "quote": "x"}
    assert parse_reply("I cannot help with that") == {}
    assert parse_reply("[1, 2]") == {}

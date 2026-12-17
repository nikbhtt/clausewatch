# clausewatch

Pull the terms that cost money out of contracts (auto-renewal, termination rights, the liability cap and payment terms), flag the risky ones for a person to review, and list the opt-out deadlines coming up across a folder of contracts.

Small companies sign dozens of SaaS, hosting, agency and vendor contracts and rarely have a lawyer reading each one. The usual surprises are an auto-renewal that needed 90 days' notice, a supplier that can walk away on 30 days while you cannot, a liability cap worth a few months of fees, and 2% a month late interest. clausewatch finds those terms, quotes the sentence each one came from, and checks them against a policy you set.

It is a review aid, not legal advice. Every flag carries the exact quote so a person can check it in seconds.

## What it extracts

| Topic | Fields |
|---|---|
| Term | `effective_date`, `initial_term_months` |
| Renewal | `auto_renews`, `renewal_term_months`, `non_renewal_notice_days` |
| Termination | `convenience_party` (who may terminate for convenience), `convenience_notice_days`, `cure_period_days` |
| Liability | `cap_type` (`fees_period`, `fixed_amount`, `total_fees`, `unlimited`), `cap_months`, `cap_amount` |
| Payment | `payment_days` (Net 30, "within 45 days of invoice"), `late_interest_pct_month` (per-annum rates are converted) |

From these it works out the **next renewal you can still stop and the date notice must be given by**, rolling forward through renewal terms when a deadline has already passed.

## Example

`examples/contracts/` holds four short synthetic contracts in different styles: numbered clauses, `Section 1`, Roman-numeral articles and Markdown.

```
$ clausewatch examples/contracts --as-of 2026-09-01 --due-within 90
Opt-out deadlines coming up
  2026-10-17  (46 days)  saas_subscription.txt
  2026-11-15  (75 days)  data_annotation_sow.txt

== saas_subscription.txt  [medium]
   next renewal you can still stop: 2027-01-15, give notice by 2026-10-17
   auto_renews                yes                  2 Renewal
   non_renewal_notice_days    90                   2 Renewal
   convenience_party          supplier             4.1
   cap_type                   fees_period          5 Limitation of Liability
   cap_months                 6                    5 Limitation of Liability
   ...
   ! medium Auto-renews and needs 90 days' notice to stop it (policy: 30). Opt-out deadline: 2026-10-17.
            "This Agreement will automatically renew for successive twelve (12) month terms unless ..."
   ! medium Only the supplier can terminate for convenience; we cannot.
   ! medium Supplier liability is capped at 6 months of fees (policy: at least 12).
   ! medium Late-payment interest is 2.0% per month (policy: at most 1.5%).

== marketing_agency.txt  [high]
   ! high   No limitation of liability found.
```

`--csv contracts.csv` writes one row per contract (dates, terms, worst flag), ready for a spreadsheet or a contract register.

## Accuracy on the examples

`examples/truth.json` labels 38 fields by hand. `python examples/evaluate.py` scores the rules alone: **36 of 38 correct, no spurious fields**. The two misses are deliberate. The marketing contract says the subscription "is renewed each year on the anniversary date; cancellations must reach the Agency forty-five days ahead", which the rules do not read, so it is the test case for the LLM fallback below. The contracts are synthetic and short, so this checks the pipeline, not real-world accuracy.

## LLM fallback, with a quote check

Rules come first. Only when a topic is still missing and a clause mentions it is a model asked, and only about that clause. The model must reply with JSON values plus an exact quote. An answer is **rejected** if the quote is not in the clause, a field belongs to another topic, a value has the wrong type, or a number is out of range. Rejections are listed in the report, and accepted values are marked `(LLM)`.

The fallback is provider-neutral: `--llm-cmd` runs any command that reads the prompt on stdin and prints JSON, for example a short script that calls your model provider.

```
clausewatch contracts/ --llm-cmd "python call_my_model.py"
```

`examples/fake_llm.py` stands in for a model in the tests: in normal mode it fills the marketing contract's renewal terms, and with `--lie` it invents a quote, which is rejected.

## Policy and side

```json
{
  "side": "customer",
  "max_renewal_notice_days": 30,
  "min_cap_months": 12,
  "min_payment_days": 30,
  "max_payment_days": 45,
  "max_late_interest_pct_month": 1.5,
  "max_convenience_notice_days": 90,
  "min_convenience_notice_days": 30
}
```

`--side supplier` flips the view. A low liability cap protects a supplier, and Net 60 hurts one, so the flags change with the side. Unknown policy keys are rejected.

## Install and run

```
pip install -e .[dev]            # add [pdf] to read text PDFs with pdfplumber
clausewatch contracts/ --csv register.csv
clausewatch contract.pdf --side supplier --format json --out review.json
clausewatch contracts/ --due-within 60          # deadlines in the next 60 days
```

Exit codes: `0` no high flags, `1` at least one high flag (for example no liability cap), `2` input or policy error. Scanned PDFs need OCR first.

## Tests

```
pytest -q
```

17 tests cover heading styles and sub-clauses, number words such as "sixty (60)", dates, each extractor, LLM answers that fill a gap or are rejected, rolling renewal dates, customer and supplier flags, the CSV and deadline report, the evaluation score, and input errors. CI runs them on Python 3.10 and 3.12.

## Limits

- English contracts only. Clause numbering must start lines (as almost all contracts do).
- It reads the liability cap, not its carve-outs; a carve-out such as "does not apply to confidentiality" stays in the quote for the reviewer.
- It does not replace a lawyer's review.

MIT licensed. Demo / open-source project; the example contracts and company names are made up.

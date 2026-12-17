import csv
import json
import subprocess
import sys
from pathlib import Path

from clausewatch.cli import main

ROOT = Path(__file__).resolve().parents[1]
CONTRACTS = str(ROOT / "examples" / "contracts")


def test_portfolio_report_csv_and_deadlines(tmp_path):
    out, table = tmp_path / "r.json", tmp_path / "t.csv"
    code = main([CONTRACTS, "--format", "json", "--out", str(out), "--csv", str(table),
                 "--as-of", "2026-09-01", "--due-within", "90"])
    assert code == 1  # marketing_agency.txt has no limitation of liability
    report = json.loads(out.read_text())
    worst = {c["contract"]: c["worst_flag"] for c in report["contracts"]}
    assert worst == {"cloud_hosting_msa.md": "none", "data_annotation_sow.txt": "low",
                     "marketing_agency.txt": "high", "saas_subscription.txt": "medium"}
    assert [(d["contract"], d["opt_out_deadline"]) for d in report["upcoming_deadlines"]] == [
        ("saas_subscription.txt", "2026-10-17"), ("data_annotation_sow.txt", "2026-11-15")]
    rows = {r["contract"]: r for r in csv.DictReader(table.open())}
    assert rows["data_annotation_sow.txt"]["cap_amount"] == "INR 25,00,000"
    assert rows["cloud_hosting_msa.md"]["auto_renews"] == "no"


def test_rules_score_on_labelled_examples():
    out = subprocess.run([sys.executable, str(ROOT / "examples" / "evaluate.py")], capture_output=True, text=True, check=True)
    result = json.loads(out.stdout)
    assert (result["correct"], result["fields"], result["spurious_fields"]) == (36, 38, 0)
    # The only misses are the renewal clause written so that only the LLM fallback can read it.
    assert all(m.startswith("marketing_agency.txt: ") for m in result["misses"])


def test_llm_command_fills_the_gap_and_a_lying_model_is_rejected(tmp_path):
    fake = f"{sys.executable} {ROOT / 'examples' / 'fake_llm.py'}"
    target = str(ROOT / "examples" / "contracts" / "marketing_agency.txt")
    good, bad = tmp_path / "g.json", tmp_path / "b.json"
    main([target, "--format", "json", "--out", str(good), "--llm-cmd", fake])
    main([target, "--format", "json", "--out", str(bad), "--llm-cmd", fake + " --lie"])
    g = json.loads(good.read_text())["contracts"][0]
    facts = {f["name"]: f for f in g["facts"]}
    assert facts["auto_renews"]["value"] is True and facts["auto_renews"]["source"] == "llm"
    assert facts["non_renewal_notice_days"]["value"] == 45
    b = json.loads(bad.read_text())["contracts"][0]
    assert "auto_renews" not in {f["name"] for f in b["facts"]}
    assert b["llm_rejected"][0]["reason"] == "quote not found in clause"


def test_input_errors_exit_2(tmp_path, capsys):
    policy = tmp_path / "p.json"
    policy.write_text('{"side": "customer", "max_notice": 10}', encoding="utf-8")
    assert main([CONTRACTS, "--policy", str(policy)]) == 2
    assert "unknown policy keys" in capsys.readouterr().err
    assert main([str(tmp_path / "missing.txt")]) == 2
    empty = tmp_path / "empty.txt"
    empty.write_text("   \n", encoding="utf-8")
    assert main([str(empty)]) == 2

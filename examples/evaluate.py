"""Score rule extraction against the hand-labelled truth file.

Run without an LLM, so it measures the rules alone. The contracts are
synthetic and short, so this checks the pipeline rather than real-world
accuracy.
"""
from __future__ import annotations

import json
import sys
from datetime import date
from pathlib import Path

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE.parent))

from clausewatch.extract import extract  # noqa: E402
from clausewatch.text import load_text  # noqa: E402


def score() -> dict:
    truth = json.loads((HERE / "truth.json").read_text(encoding="utf-8"))
    correct = total = spurious = 0
    misses = []
    for name, expected in truth.items():
        ex = extract(name, load_text(HERE / "contracts" / name))
        got = {f.name: (f.value.isoformat() if isinstance(f.value, date) else f.value) for f in ex.facts}
        for field, value in expected.items():
            total += 1
            if got.get(field) == value:
                correct += 1
            else:
                misses.append(f"{name}: {field} expected {value!r}, got {got.get(field)!r}")
        spurious += len(set(got) - set(expected))
    return {"fields": total, "correct": correct, "accuracy": round(correct / total, 3),
            "spurious_fields": spurious, "misses": misses}


if __name__ == "__main__":
    result = score()
    print(json.dumps(result, indent=2))

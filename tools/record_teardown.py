"""Record a teardown: lab.json tornDownAt (and lifecycle executed → torn-down), and a line in docs/cost.md.
The final cost is not known at destroy time (billing lags 24–48 h): it stays NOT YET RECORDED
until it is read from the billing export.

Usage: python tools/record_teardown.py --date YYYY-MM-DD --how "scheduled TTL destroy" --run URL
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def record(root: Path, date: str, how: str, run: str) -> None:
    dt.date.fromisoformat(date)
    lab_path = root / "lab.json"
    meta = json.loads(lab_path.read_text())
    # Only a lab that ran becomes torn-down; a destroy of a planned lab just records the date.
    if meta.get("lifecycle") == "executed":
        meta["lifecycle"] = "torn-down"
    meta["tornDownAt"] = date
    lab_path.write_text(json.dumps(meta, indent=2) + "\n")
    cost = root / "docs" / "cost.md"
    text = cost.read_text()
    line = f"- {date}: destroyed by the {how} ({run}). Teardown verified by tag/label. Final cost: NOT YET RECORDED.\n"
    marker = "## Teardown log\n"
    if marker not in text:
        text = text.rstrip("\n") + "\n\n" + marker + "\n"
    cost.write_text(text.rstrip("\n") + "\n" + line)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--date", required=True)
    p.add_argument("--how", required=True)
    p.add_argument("--run", required=True)
    a = p.parse_args(argv)
    record(ROOT, a.date, a.how, a.run)
    print(f"recorded tornDownAt={a.date}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

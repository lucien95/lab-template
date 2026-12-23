"""TTL decision for destroy.yml's scheduled run, from lab.json.

`ttl` is the lab's last day (UTC). From 00:00 UTC on that day (24 h before it ends) the run warns;
from 00:00 UTC the day after, it destroys. A torn-down lab is left alone.

Prints GitHub Actions outputs: action=none|warn|destroy, slug=..., ttl=..., destroy_at=...
Usage: python tools/ttl.py [--now 2027-01-31T12:00:00Z] [--lab lab.json]
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
from pathlib import Path

UTC = dt.timezone.utc


def destroy_at(ttl: str) -> dt.datetime:
    return dt.datetime.combine(dt.date.fromisoformat(ttl) + dt.timedelta(days=1), dt.time(), UTC)


def decide(ttl: str, lifecycle: str, now: dt.datetime) -> str:
    if lifecycle == "torn-down":
        return "none"
    end = destroy_at(ttl)
    if now >= end:
        return "destroy"
    if now >= end - dt.timedelta(hours=24):
        return "warn"
    return "none"


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--now", help="ISO time, default: now (UTC)")
    p.add_argument("--lab", default=str(Path(__file__).resolve().parent.parent / "lab.json"))
    a = p.parse_args(argv)
    meta = json.loads(Path(a.lab).read_text())
    now = dt.datetime.fromisoformat(a.now.replace("Z", "+00:00")) if a.now else dt.datetime.now(UTC)
    print(f"action={decide(meta['ttl'], meta['lifecycle'], now)}")
    print(f"slug={meta['slug']}")
    print(f"ttl={meta['ttl']}")
    print(f"destroy_at={destroy_at(meta['ttl']).strftime('%Y-%m-%dT%H:%MZ')}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

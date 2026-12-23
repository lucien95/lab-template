"""Validate lab.json. The vocabulary mirrors cloudwithlucien src/lib/projects.ts (never add values here
first). The ttl may be at most 14 days after createdAt: labs are short-lived by design, and an extension
past the cap means a new lab.

Usage: python tools/lab_meta.py [lab.json]   exit 1 with the problems listed
"""

from __future__ import annotations

import datetime as dt
import json
import re
import sys
from pathlib import Path

CATEGORIES = ("DevSecOps", "CI/CD", "Kubernetes", "Reliability", "Infrastructure", "Serverless & events", "AI & LLMOps")
CLOUDS = ("AWS", "GCP", "Multi-Cloud")
PROJECT_TYPES = ("Real-World Problem", "New Service/AI Showcase", "Core IaC Pattern")
TIERS = ("compact", "full")
LIFECYCLES = ("planned", "executed", "torn-down")
MAX_TTL_DAYS = 14
SLUG = re.compile(r"^[a-z0-9][a-z0-9-]{1,38}[a-z0-9]$")
REQUIRED = ("slug", "title", "cloud", "category", "projectType", "tier", "owner", "createdAt", "ttl", "lifecycle")


def _date(v):
    try:
        return dt.date.fromisoformat(v) if isinstance(v, str) and re.fullmatch(r"\d{4}-\d{2}-\d{2}", v) else None
    except ValueError:
        return None


def validate(meta: dict) -> list[str]:
    problems = [f"missing {k}" for k in REQUIRED if not meta.get(k)]
    if meta.get("slug") and not SLUG.match(meta["slug"]):
        problems.append("slug must be 3-40 lowercase letters, digits or dashes")
    for key, allowed in (("cloud", CLOUDS), ("category", CATEGORIES), ("projectType", PROJECT_TYPES),
                         ("tier", TIERS), ("lifecycle", LIFECYCLES)):
        if meta.get(key) and meta[key] not in allowed:
            problems.append(f"{key} must be one of: {', '.join(allowed)}")
    if meta.get("owner") and meta["owner"] != "lucien":
        problems.append("owner must be lucien")
    created, ttl = _date(meta.get("createdAt")), _date(meta.get("ttl"))
    for key, value in (("createdAt", created), ("ttl", ttl)):
        if meta.get(key) and value is None:
            problems.append(f"{key} must be a YYYY-MM-DD date")
    if created and ttl:
        if ttl < created:
            problems.append("ttl must not be before createdAt")
        elif (ttl - created).days > MAX_TTL_DAYS:
            problems.append(f"ttl must be at most {MAX_TTL_DAYS} days after createdAt ({created + dt.timedelta(days=MAX_TTL_DAYS)})")
    for key in ("executedAt", "tornDownAt"):
        if meta.get(key) and _date(meta[key]) is None:
            problems.append(f"{key} must be a YYYY-MM-DD date")
    if meta.get("lifecycle") in ("executed", "torn-down") and not meta.get("executedAt"):
        problems.append("executedAt is required once executed")
    if meta.get("lifecycle") == "torn-down" and not meta.get("tornDownAt"):
        problems.append("tornDownAt is required once torn down")
    return problems


def main(argv: list[str] | None = None) -> int:
    path = Path((argv or sys.argv[1:] or [Path(__file__).resolve().parent.parent / "lab.json"])[0])
    problems = validate(json.loads(Path(path).read_text()))
    for prob in problems:
        print(f"::error::lab.json: {prob}")
    if not problems:
        print("lab.json is valid")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())

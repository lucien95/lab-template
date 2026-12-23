"""lab.json validation, including the 14-day ttl cap."""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from tools.lab_meta import MAX_TTL_DAYS, validate

ROOT = Path(__file__).resolve().parent.parent
BASE = {
    "slug": "cost-guardrails", "title": "Cost guardrails", "cloud": "AWS", "category": "DevSecOps",
    "projectType": "Core IaC Pattern", "tier": "compact", "owner": "lucien",
    "createdAt": "2027-01-01", "ttl": "2027-01-15", "lifecycle": "planned",
}


def lab(**over):
    return {**BASE, **over}


class TtlCap(unittest.TestCase):
    def test_exactly_14_days_is_allowed(self):
        self.assertEqual(MAX_TTL_DAYS, 14)
        self.assertEqual(validate(lab(ttl="2027-01-15")), [])
        self.assertEqual(validate(lab(ttl="2027-01-01")), [])  # same day

    def test_more_than_14_days_is_rejected(self):
        for ttl in ("2027-01-16", "2027-03-01", "2099-12-31"):
            problems = validate(lab(ttl=ttl))
            self.assertTrue(any("at most 14 days after createdAt" in p for p in problems), ttl)

    def test_ttl_before_creation_is_rejected(self):
        self.assertIn("ttl must not be before createdAt", validate(lab(ttl="2026-12-31")))

    def test_created_at_is_required(self):
        self.assertIn("missing createdAt", validate({k: v for k, v in BASE.items() if k != "createdAt"}))

    def test_cli_rejects_an_over_cap_lab(self):
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as fh:
            json.dump(lab(ttl="2027-01-16"), fh)
        r = subprocess.run([sys.executable, "tools/lab_meta.py", fh.name], cwd=ROOT, capture_output=True, text=True)
        Path(fh.name).unlink()
        self.assertEqual(r.returncode, 1)
        self.assertIn("at most 14 days", r.stdout)


class Vocabulary(unittest.TestCase):
    def test_values_follow_the_site(self):
        self.assertTrue(validate(lab(category="Security")))
        self.assertTrue(validate(lab(cloud="Azure")))
        self.assertTrue(validate(lab(owner="someone")))
        self.assertTrue(validate(lab(slug="Bad Slug")))

    def test_lifecycle_dates(self):
        self.assertIn("executedAt is required once executed", validate(lab(lifecycle="executed")))
        self.assertIn("tornDownAt is required once torn down", validate(lab(lifecycle="torn-down", executedAt="2027-01-02")))
        self.assertEqual(validate(lab(lifecycle="torn-down", executedAt="2027-01-02", tornDownAt="2027-01-10")), [])


if __name__ == "__main__":
    unittest.main()

"""lab.json and the repository layout follow the site's vocabulary and the lab rules."""

import json
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
# Mirrors cloudwithlucien src/lib/projects.ts. Keep in sync; never add values here first.
CATEGORIES = ["DevSecOps", "CI/CD", "Kubernetes", "Reliability", "Infrastructure", "Serverless & events", "AI & LLMOps"]
CLOUDS = ["AWS", "GCP", "Multi-Cloud"]
PROJECT_TYPES = ["Real-World Problem", "New Service/AI Showcase", "Core IaC Pattern"]
TIERS = ["compact", "full"]
LIFECYCLES = ["planned", "executed", "torn-down"]
DIRS = {"AWS": {"aws"}, "GCP": {"gcp"}, "Multi-Cloud": {"aws", "gcp"}}


class Lab(unittest.TestCase):
    def setUp(self):
        self.lab = json.loads((ROOT / "lab.json").read_text())

    def test_lab_json(self):
        lab = self.lab
        self.assertRegex(lab["slug"], r"^[a-z0-9][a-z0-9-]{1,38}[a-z0-9]$")
        self.assertIn(lab["category"], CATEGORIES)
        self.assertIn(lab["cloud"], CLOUDS)
        self.assertIn(lab["projectType"], PROJECT_TYPES)
        self.assertIn(lab["tier"], TIERS)
        self.assertIn(lab["lifecycle"], LIFECYCLES)
        self.assertEqual(lab["owner"], "lucien")
        self.assertRegex(lab["ttl"], r"^\d{4}-\d{2}-\d{2}$")
        if lab["lifecycle"] == "torn-down":
            self.assertIn("tornDownAt", lab)

    def test_infra_dirs_match_the_cloud(self):
        present = {p.parent.name for p in ROOT.glob("infra/*/versions.tf")}
        self.assertEqual(present, DIRS[self.lab["cloud"]])

    def test_metadata_and_tags_are_identical_across_clouds(self):
        files = [p.read_text() for p in ROOT.glob("infra/*/lab.tf")]
        self.assertTrue(all(f == files[0] for f in files))
        aws = ROOT / "infra/aws/providers.tf"
        gcp = ROOT / "infra/gcp/providers.tf"
        if aws.exists():
            self.assertRegex(aws.read_text(), r"default_tags\s*\{\s*tags\s*=\s*local\.common_tags")
            self.assertIn("allowed_account_ids = [var.aws_account_id]", aws.read_text())
        if gcp.exists():
            self.assertRegex(gcp.read_text(), r"default_labels\s*=\s*local\.common_tags")

    def test_docs_exist_and_say_what_has_not_run(self):
        for name in ("problem.md", "failure-test.md", "cost.md", "runbook.md", "interview.md", "medium.md"):
            self.assertTrue((ROOT / "docs" / name).is_file(), name)
        if self.lab["lifecycle"] == "planned":
            for name in ("failure-test.md", "cost.md", "interview.md"):
                self.assertIn("NOT YET EXECUTED", (ROOT / "docs" / name).read_text(), name)

    def test_adrs_have_the_five_parts_and_meet_the_tier_once_run(self):
        adrs = sorted((ROOT / "docs/adr").glob("[0-9][0-9][0-9][0-9]-*.md"))
        for p in adrs:
            text = p.read_text()
            for h in ("## Context", "## Options considered", "## Decision", "## Trade-offs accepted", "## Consequences"):
                self.assertIn(h, text, f"{p.name}: {h}")
        if self.lab["lifecycle"] != "planned":
            real = [p for p in adrs if p.name != "0001-template.md"]
            self.assertGreaterEqual(len(real), {"compact": 1, "full": 3}[self.lab["tier"]])

    def test_diagram_follows_the_standard_canvas(self):
        svg = (ROOT / "diagrams/architecture.svg").read_text()
        box = re.search(r'viewBox="0 0 ([\d.]+) ([\d.]+)"', svg)
        self.assertIsNotNone(box, "architecture.svg needs a viewBox")
        ratio = float(box.group(1)) / float(box.group(2))
        self.assertAlmostEqual(ratio, 1.6, delta=0.05)
        self.assertTrue((ROOT / "diagrams/lucid-link.txt").is_file())

    def test_claude_md_has_the_seven_rules(self):
        rules = re.findall(r"(?m)^(\d)\. \*\*", (ROOT / "CLAUDE.md").read_text())
        self.assertEqual(rules, [str(i) for i in range(1, 8)])


if __name__ == "__main__":
    unittest.main()

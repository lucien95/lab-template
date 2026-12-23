"""portfolio/<slug>.mdx carries every field of cloudwithlucien's project template and agrees with
lab.json."""

import json
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
# Every field of cloudwithlucien src/content/projects/_template/index.mdx (set or commented).
TEMPLATE_FIELDS = [
    "title", "slug", "summary", "category", "cloud", "projectType", "tier", "kind", "lifecycle",
    "executedAt", "tornDownAt", "labCostUsd", "services", "problems", "stack", "skills", "githubUrl",
    "mediumUrl", "lucidUrl", "demo", "publishedAt", "featured", "note", "problem", "constraints",
    "architecture", "decisions", "results", "failureTest", "differently", "interview",
]


def frontmatter(text: str) -> str:
    return text.split("---\n", 2)[1]


class Portfolio(unittest.TestCase):
    def setUp(self):
        files = sorted((ROOT / "portfolio").glob("*.mdx"))
        self.assertEqual(len(files), 1, "exactly one portfolio/<slug>.mdx")
        self.path = files[0]
        self.fm = frontmatter(self.path.read_text())
        self.lab = json.loads((ROOT / "lab.json").read_text())

    def field(self, key):
        m = re.search(rf"(?m)^{key}: ([^#\n]*?)\s*(#.*)?$", self.fm)
        return m and m.group(1)

    def test_every_template_field_is_present(self):
        for key in TEMPLATE_FIELDS:
            self.assertRegex(self.fm, rf"(?m)^(# )?{key}:", key)

    def test_it_agrees_with_lab_json(self):
        self.assertEqual(self.path.stem, self.lab["slug"])
        for key in ("slug", "category", "cloud", "projectType", "tier", "lifecycle"):
            self.assertEqual(self.field(key), self.lab[key], key)
        self.assertEqual(self.field("kind"), "lab")
        self.assertRegex(self.field("githubUrl"), r"^https://github\.com/lucien95/")


if __name__ == "__main__":
    unittest.main()

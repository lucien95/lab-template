"""Pinned tool images: parsing and update detection (registries and GitHub faked; no network)."""

import unittest
from pathlib import Path

from tools.image_updates import RELEASES, check, next_tag, pins, report

ROOT = Path(__file__).resolve().parent.parent
D1, D2, D3 = "sha256:" + "1" * 64, "sha256:" + "2" * 64, "sha256:" + "3" * 64


class Pins(unittest.TestCase):
    def test_every_makefile_image_is_pinned_and_checkable(self):
        found = pins((ROOT / "Makefile").read_text())
        image_vars = [ln.split(":=")[0].strip() for ln in (ROOT / "Makefile").read_text().splitlines()
                      if "_IMAGE" in ln.split(":=")[0] and ":=" in ln]
        self.assertEqual(sorted(p.var for p in found), sorted(image_vars))  # nothing unpinned
        for p in found:
            self.assertTrue(p.ref in RELEASES or p.ref == "python", p.ref)

    def test_next_tag_keeps_the_v_prefix_style(self):
        self.assertEqual(next_tag("v0.66.0", "v0.67.0"), "v0.67.0")
        self.assertEqual(next_tag("1.17.3", "v1.18.0"), "1.18.0")
        self.assertEqual(next_tag("3.4.15", "3.4.16"), "3.4.16")


class Check(unittest.TestCase):
    def test_new_release_new_digest_and_current(self):
        text = (
            f"TRIVY_IMAGE := aquasec/trivy:0.77.0@{D1}\n"
            f"PYTHON_IMAGE := python:3.13-slim@{D1}\n"
            f"ACTIONLINT_IMAGE := rhysd/actionlint:1.7.12@{D1}\n"
        )
        releases = {"aquasecurity/trivy": "v0.78.0", "rhysd/actionlint": "v1.7.12"}
        digests = {("aquasec/trivy", "0.78.0"): D2, ("python", "3.13-slim"): D3, ("rhysd/actionlint", "1.7.12"): D1}
        updates, errors = check(pins(text), digest_of=lambda r, t: digests[(r, t)], release_of=releases.__getitem__)
        self.assertEqual(errors, [])
        self.assertEqual([(u["var"], u["to"]) for u in updates],
                         [("TRIVY_IMAGE", f"0.78.0@{D2}"), ("PYTHON_IMAGE", f"3.13-slim@{D3}")])
        self.assertIn("new release 0.78.0", report(updates, errors))

    def test_a_failing_lookup_is_reported_not_fatal(self):
        def boom(*_):
            raise OSError("registry down")
        updates, errors = check(pins(f"PYTHON_IMAGE := python:3.13-slim@{D1}\n"), digest_of=boom, release_of=boom)
        self.assertEqual(updates, [])
        self.assertIn("registry down", errors[0])
        self.assertIn("Could not check", report(updates, errors))


if __name__ == "__main__":
    unittest.main()

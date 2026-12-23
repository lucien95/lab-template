"""TTL: warn during the last day, destroy after it, never touch a torn-down lab."""

import datetime as dt
import json
import tempfile
import unittest
from pathlib import Path

from tools.record_teardown import record
from tools.ttl import decide

UTC = dt.timezone.utc


def at(s):
    return dt.datetime.fromisoformat(s).replace(tzinfo=UTC)


class Ttl(unittest.TestCase):
    def test_none_before_the_last_day(self):
        self.assertEqual(decide("2027-01-31", "executed", at("2027-01-30T23:59:59")), "none")

    def test_warn_24h_before_the_end(self):
        self.assertEqual(decide("2027-01-31", "executed", at("2027-01-31T00:00:00")), "warn")
        self.assertEqual(decide("2027-01-31", "executed", at("2027-01-31T23:59:59")), "warn")

    def test_destroy_after_the_last_day(self):
        self.assertEqual(decide("2027-01-31", "executed", at("2027-02-01T00:00:00")), "destroy")
        self.assertEqual(decide("2027-01-31", "planned", at("2027-03-01T00:00:00")), "destroy")

    def test_torn_down_is_left_alone(self):
        self.assertEqual(decide("2027-01-31", "torn-down", at("2027-03-01T00:00:00")), "none")

    def test_record_teardown(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root / "docs").mkdir()
            (root / "lab.json").write_text(json.dumps({"slug": "x", "lifecycle": "executed", "executedAt": "2027-01-20"}))
            (root / "docs/cost.md").write_text("# Cost\n\n## Teardown log\n")
            record(root, "2027-02-01", "scheduled TTL destroy", "https://example.com/run/1")
            meta = json.loads((root / "lab.json").read_text())
            self.assertEqual((meta["lifecycle"], meta["tornDownAt"]), ("torn-down", "2027-02-01"))
            self.assertIn("NOT YET RECORDED", (root / "docs/cost.md").read_text())


if __name__ == "__main__":
    unittest.main()


class RecordPlanned(unittest.TestCase):
    def test_a_planned_lab_keeps_its_lifecycle(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root / "docs").mkdir()
            (root / "lab.json").write_text(json.dumps({"slug": "x", "lifecycle": "planned"}))
            (root / "docs/cost.md").write_text("# Cost\n")
            record(root, "2027-02-01", "scheduled TTL destroy", "https://example.com/run/1")
            meta = json.loads((root / "lab.json").read_text())
            self.assertEqual((meta["lifecycle"], meta["tornDownAt"]), ("planned", "2027-02-01"))

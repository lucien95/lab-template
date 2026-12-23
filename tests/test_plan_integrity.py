"""The PR sees a summary only; apply applies the approved file only."""

import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from tools.plan_integrity import BOT, changes, resolve, summary

ROOT = Path(__file__).resolve().parent.parent
HEAD = "a" * 40
SHOW = {
    "resource_changes": [
        {"address": "aws_s3_bucket.logs", "mode": "managed", "change": {"actions": ["create"],
         "after": {"bucket": "cwl-logs-123456789012", "tags": {"lab": "x"}}}},
        {"address": "aws_iam_role.app", "mode": "managed", "change": {"actions": ["delete", "create"],
         "before": {"arn": "arn:aws:iam::123456789012:role/app"}, "after": {"name": "app"}}},
        {"address": "aws_ssm_parameter.secret", "mode": "managed", "change": {"actions": ["update"],
         "before": {"value": "hunter2"}, "after": {"value": "correct-horse"}}},
        {"address": "aws_sqs_queue.old", "mode": "managed", "change": {"actions": ["delete"]}},
        {"address": "data.aws_caller_identity.me", "mode": "data", "change": {"actions": ["read"],
         "after": {"account_id": "123456789012"}}},
        {"address": "aws_s3_bucket.same", "mode": "managed", "change": {"actions": ["no-op"]}},
    ]
}


class Summary(unittest.TestCase):
    def setUp(self):
        self.text = summary(SHOW, "aws", "42", "b" * 64, HEAD)

    def test_counts_and_addresses(self):
        self.assertIn("1 to add, 1 to change, 1 to destroy, 1 to replace", self.text)
        for addr in ("aws_s3_bucket.logs", "aws_iam_role.app", "aws_ssm_parameter.secret", "aws_sqs_queue.old"):
            self.assertIn(f"`{addr}`", self.text)
        self.assertNotIn("aws_s3_bucket.same", self.text)
        self.assertNotIn("data.aws_caller_identity", self.text)

    def test_no_values_account_ids_or_plan_text(self):
        for leak in ("123456789012", "hunter2", "correct-horse", "cwl-logs", "arn:aws", '"after"', "bucket ="):
            self.assertNotIn(leak, self.text)

    def test_marker_carries_run_and_hash(self):
        self.assertTrue(self.text.startswith(
            f"<!-- lab-plan cloud=aws run=42 sha256={'b' * 64} head={HEAD} changes=4 -->"))
        self.assertEqual(len(changes({"resource_changes": []})), 0)


class Resolve(unittest.TestCase):
    def comment(self, body, login=BOT):
        return {"user": {"login": login}, "body": body}

    def test_takes_the_bot_marker_for_the_merged_head(self):
        body = summary(SHOW, "aws", "42", "b" * 64, HEAD)
        found, problems = resolve([self.comment(body)], ["aws"], HEAD)
        self.assertEqual(problems, [])
        self.assertEqual(found["aws"], {"run": "42", "sha256": "b" * 64, "changes": 4})

    def test_ignores_other_users_and_stale_heads(self):
        forged = summary(SHOW, "aws", "666", "c" * 64, HEAD)
        stale = summary(SHOW, "aws", "41", "d" * 64, "e" * 40)
        found, problems = resolve([self.comment(forged, login="mallory"), self.comment(stale)], ["aws"], HEAD)
        self.assertEqual(found, {})
        self.assertEqual(len(problems), 1)

    def test_every_cloud_needs_a_plan(self):
        body = summary(SHOW, "aws", "42", "b" * 64, HEAD)
        _, problems = resolve([self.comment(body)], ["aws", "gcp"], HEAD)
        self.assertEqual(len(problems), 1)
        self.assertIn("gcp", problems[0])


class Verify(unittest.TestCase):
    def run_verify(self, path, digest):
        return subprocess.run([sys.executable, "tools/plan_integrity.py", "verify", "--file", str(path), "--sha256", digest],
                              cwd=ROOT, capture_output=True, text=True)

    def test_the_approved_file_passes_and_a_tampered_one_fails(self):
        with tempfile.TemporaryDirectory() as d:
            plan = Path(d, "tfplan")
            plan.write_bytes(b"PK\x03\x04 saved plan bytes")
            approved = hashlib.sha256(plan.read_bytes()).hexdigest()
            self.assertEqual(self.run_verify(plan, approved).returncode, 0)
            plan.write_bytes(b"PK\x03\x04 saved plan bytes, tampered")
            r = self.run_verify(plan, approved)
            self.assertEqual(r.returncode, 1)
            self.assertIn("SHA-256 mismatch", r.stdout)
            self.assertIn("Not applying", r.stdout)


if __name__ == "__main__":
    unittest.main()

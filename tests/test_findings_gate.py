"""Exceptions are scoped and expire, as in cloudwithlucien's audit gate."""

import datetime as dt
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from tools.findings_gate import Finding, checkov_findings, evaluate, trivy_findings, validate_exception

ROOT = Path(__file__).resolve().parent.parent
TODAY = dt.date(2027, 1, 10)
F = Finding("checkov", "CKV_AWS_18", ("aws_s3_bucket.logs", "infra/aws/main.tf"), "S3 access logging")


def exception(**over):
    base = {
        "id": "CKV_AWS_18",
        "tool": "checkov",
        "scope": "aws_s3_bucket.logs",
        "reason": "log bucket of the log bucket",
        "owner": "lucien",
        "accepted": "2027-01-01",
        "expires": "2027-01-31",
        "issue": "#3",
    }
    return {**base, **over}


class Gate(unittest.TestCase):
    def test_a_finding_without_exception_fails(self):
        failures, _, _ = evaluate([F], [], TODAY)
        self.assertEqual(len(failures), 1)

    def test_a_scoped_exception_accepts_only_its_resource(self):
        other = Finding("checkov", "CKV_AWS_18", ("aws_s3_bucket.data", "infra/aws/data.tf"), "")
        failures, _, accepted = evaluate([F, other], [exception()], TODAY)
        self.assertEqual(accepted, 1)
        self.assertEqual(len(failures), 1)
        self.assertIn("aws_s3_bucket.data", failures[0])

    def test_tool_and_id_must_match(self):
        self.assertEqual(len(evaluate([F], [exception(id="CKV_AWS_19")], TODAY)[0]), 1)
        self.assertEqual(len(evaluate([F], [exception(tool="trivy")], TODAY)[0]), 1)

    def test_an_expired_exception_fails_on_and_after_its_date(self):
        for today in (dt.date(2027, 1, 31), dt.date(2027, 3, 1)):
            failures, _, _ = evaluate([F], [exception()], today)
            self.assertTrue(any("expired on 2027-01-31" in f for f in failures), today)
        self.assertEqual(evaluate([F], [exception()], dt.date(2027, 1, 30))[0], [])

    def test_an_expired_exception_fails_even_when_unused(self):
        failures, _, _ = evaluate([], [exception()], dt.date(2027, 2, 1))
        self.assertEqual(len(failures), 1)

    def test_an_unused_exception_only_warns(self):
        failures, warnings, _ = evaluate([], [exception()], TODAY)
        self.assertEqual(failures, [])
        self.assertIn("matches nothing", warnings[0])

    def test_malformed_exceptions_fail(self):
        self.assertIn("missing reason", validate_exception(exception(reason="")))
        self.assertIn("missing owner", validate_exception(exception(owner="")))
        self.assertTrue(validate_exception(exception(scope="*")))
        self.assertTrue(validate_exception(exception(expires="2027-02-15")))  # 45 days
        self.assertTrue(validate_exception(exception(expires="2026-12-01")))
        self.assertTrue(validate_exception(exception(issue="later")))
        self.assertTrue(validate_exception(exception(tool="tfsec")))
        self.assertEqual(validate_exception(exception()), [])

    def test_checkov_and_trivy_parsing(self):
        ck = [{"check_type": "terraform", "results": {"failed_checks": [
            {"check_id": "CKV_AWS_18", "resource": "aws_s3_bucket.logs", "file_path": "/infra/aws/main.tf"}]}},
            {"passed": 0, "failed": 0}]
        self.assertEqual(checkov_findings(ck)[0].scopes, ("aws_s3_bucket.logs", "infra/aws/main.tf"))
        tv = {"Results": [{"Target": "infra/aws", "Misconfigurations": [
            {"ID": "AVD-AWS-0086", "Severity": "HIGH", "Status": "FAIL", "CauseMetadata": {"Resource": "aws_s3_bucket.logs"}},
            {"ID": "AVD-AWS-0090", "Severity": "LOW", "Status": "FAIL"}],
            "Vulnerabilities": [{"VulnerabilityID": "CVE-1", "Severity": "CRITICAL", "PkgName": "x"},
                                {"VulnerabilityID": "CVE-2", "Severity": "MEDIUM", "PkgName": "y"}]}]}
        self.assertEqual([f.id for f in trivy_findings(tv)], ["AVD-AWS-0086", "CVE-1"])

    def test_committed_exceptions_are_valid_and_current(self):
        data = json.loads((ROOT / "security/exceptions.json").read_text())
        today = dt.datetime.now(dt.timezone.utc).date()
        for ex in data["exceptions"]:
            self.assertEqual(validate_exception(ex), [], ex)
            self.assertLess(today, dt.date.fromisoformat(ex["expires"]), ex)

    def test_cli_exit_codes(self):
        with tempfile.TemporaryDirectory() as d:
            ck = Path(d, "ck.json")
            ck.write_text(json.dumps({"results": {"failed_checks": [
                {"check_id": "CKV_AWS_18", "resource": "aws_s3_bucket.logs", "file_path": "/infra/aws/main.tf"}]}}))
            ex = Path(d, "ex.json")
            ex.write_text(json.dumps({"exceptions": [exception()]}))
            run = lambda today: subprocess.run(
                [sys.executable, "tools/findings_gate.py", "--checkov", str(ck), "--exceptions", str(ex), "--today", today],
                cwd=ROOT, capture_output=True, text=True)
            self.assertEqual(run("2027-01-10").returncode, 0)
            expired = run("2027-01-31")
            self.assertEqual(expired.returncode, 1)
            self.assertIn("expired", expired.stdout)


if __name__ == "__main__":
    unittest.main()

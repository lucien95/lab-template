"""Exceptions are scoped and end: temporary ones expire (≤ 30 days), design ones need an ADR and a review (≤ 12 months)."""

import datetime as dt
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from tools.findings_gate import Finding, checkov_findings, deadline, evaluate, trivy_findings, validate_exception

ROOT = Path(__file__).resolve().parent.parent
TODAY = dt.date(2027, 1, 10)
F = Finding("checkov", "CKV_AWS_18", ("aws_s3_bucket.logs", "infra/aws/main.tf"), "S3 access logging")


def exception(**over):
    base = {
        "kind": "temporary",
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


def design(**over):
    base = {
        "kind": "design",
        "id": "CKV_AWS_144",
        "tool": "checkov",
        "scope": "aws_s3_bucket.logs",
        "reason": "no replication for disposable state",
        "owner": "lucien",
        "accepted": "2027-01-01",
        "review_by": "2028-01-01",
        "adr": "docs/adr/0002-x.md",
    }
    return {k: v for k, v in {**base, **over}.items() if v is not None}


ADR_SECTIONS = ("## Context", "## Options considered", "## Decision", "## Trade-offs accepted", "## Consequences")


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

    def test_kind_is_required_and_known(self):
        self.assertIn("missing kind", validate_exception(exception(kind=""))[0])
        self.assertIn("kind must be one of", validate_exception(exception(kind="forever"))[0])

    def test_temporary_may_not_borrow_design_fields(self):
        self.assertIn("a temporary exception must not have review_by", validate_exception(exception(review_by="2027-06-01")))


class DesignKind(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        (self.root / "docs/adr").mkdir(parents=True)
        (self.root / "docs/adr/0002-x.md").write_text("# ADR\n")
        self.f = Finding("checkov", "CKV_AWS_144", ("aws_s3_bucket.logs", "infra/aws/logs.tf"), "replication")

    def tearDown(self):
        self.tmp.cleanup()

    def problems(self, **over):
        return validate_exception(design(**over), self.root)

    def test_a_valid_design_exception_accepts_its_finding(self):
        self.assertEqual(self.problems(), [])
        failures, _, accepted = evaluate([self.f], [design()], TODAY, self.root)
        self.assertEqual((failures, accepted), ([], 1))

    def test_design_needs_an_existing_adr_under_docs_adr(self):
        self.assertIn("missing adr", self.problems(adr=None))
        self.assertIn("adr docs/adr/0009-missing.md does not exist", self.problems(adr="docs/adr/0009-missing.md"))
        self.assertIn("adr must be a docs/adr/NNNN-title.md path", self.problems(adr="README.md"))
        self.assertIn("adr must be a docs/adr/NNNN-title.md path", self.problems(adr="docs/adr/../../etc/passwd"))

    def test_design_needs_a_review_within_12_months(self):
        self.assertIn("missing review_by", self.problems(review_by=None))
        self.assertEqual(self.problems(review_by="2028-01-01"), [])
        self.assertIn("review_by must be at most 12 months after accepted", self.problems(review_by="2028-01-02"))
        self.assertIn("review_by must be after accepted", self.problems(review_by="2026-12-31"))

    def test_design_has_no_expiry(self):
        self.assertIn("a design exception must not have expires", self.problems(expires="2027-01-20"))

    def test_a_review_that_is_due_fails_even_when_unused(self):
        for today in (dt.date(2028, 1, 1), dt.date(2028, 6, 1)):
            failures, _, _ = evaluate([], [design()], today, self.root)
            self.assertTrue(any("due for review on 2028-01-01" in f for f in failures), today)
        self.assertEqual(evaluate([self.f], [design()], dt.date(2027, 12, 31), self.root)[0], [])

    def test_an_unmatched_design_exception_fails(self):
        failures, warnings, _ = evaluate([], [design()], TODAY, self.root)
        self.assertTrue(any("matches nothing" in f and "scanner" in f for f in failures))
        self.assertEqual(warnings, [])

    def test_leap_day_review_window(self):
        self.assertEqual(self.problems(accepted="2028-02-29", review_by="2029-02-28"), [])
        self.assertTrue(self.problems(accepted="2028-02-29", review_by="2029-03-01"))


class Committed(unittest.TestCase):
    def test_committed_adrs_have_every_section(self):
        adrs = sorted((ROOT / "docs/adr").glob("[0-9][0-9][0-9][0-9]-*.md"))
        self.assertTrue(adrs)
        for adr in adrs:
            text = adr.read_text()
            for section in ADR_SECTIONS:
                self.assertIn(section, text, f"{adr.name} lacks {section}")

    def test_every_design_exception_cites_an_adr_that_names_its_check(self):
        for ex in json.loads((ROOT / "security/exceptions.json").read_text())["exceptions"]:
            if ex["kind"] == "design":
                self.assertIn(ex["id"], (ROOT / ex["adr"]).read_text(), ex)


class Parsing(unittest.TestCase):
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
            self.assertLess(today, dt.date.fromisoformat(deadline(ex)[1]), ex)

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

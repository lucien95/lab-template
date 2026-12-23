"""Security findings gate: the same expiring, scoped exception pattern as cloudwithlucien's
scripts/ci/audit-gate.mjs, applied to Checkov and Trivy.

Fails when:
  1. a gated finding has no matching, unexpired exception in security/exceptions.json
     (same tool, same id, scope equal to the finding's resource address or file path);
  2. any exception has expired (today >= expires), whether or not it still matches anything;
  3. an exception is malformed: missing id/tool/scope/reason/owner/accepted/expires/issue,
     a wildcard-only scope, or an expiry more than 30 days after `accepted`.
An exception that matches nothing only warns.

Gated: every failed Checkov check (Checkov has no severities offline); Trivy misconfigurations
at MEDIUM or above; Trivy vulnerabilities at HIGH or CRITICAL. Secrets are not gated here:
Gitleaks runs separately and allows no exceptions.

Usage: python tools/findings_gate.py --checkov out/checkov.json --trivy-config out/trivy-config.json
       --trivy-fs out/trivy-fs.json [--exceptions security/exceptions.json] [--today YYYY-MM-DD]
"""

from __future__ import annotations

import argparse
import datetime as dt
import fnmatch
import json
import re
import sys
from dataclasses import dataclass
from pathlib import Path

REQUIRED = ("id", "tool", "scope", "reason", "owner", "accepted", "expires", "issue")
TOOLS = ("checkov", "trivy")
MAX_DAYS = 30
MISCONFIG_GATED = {"MEDIUM", "HIGH", "CRITICAL"}
VULN_GATED = {"HIGH", "CRITICAL"}
DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
ISSUE = re.compile(r"^(#\d+|https://github\.com/[\w.-]+/[\w.-]+/issues/\d+)$")


@dataclass(frozen=True)
class Finding:
    tool: str
    id: str
    scopes: tuple[str, ...]  # resource address and/or file path
    title: str

    def label(self) -> str:
        return f"{self.tool} {self.id} at {' / '.join(s for s in self.scopes if s) or '?'}: {self.title}"


def _date(value: str) -> dt.date | None:
    if not isinstance(value, str) or not DATE.match(value):
        return None
    try:
        return dt.date.fromisoformat(value)
    except ValueError:
        return None


def validate_exception(ex: dict) -> list[str]:
    problems = [f"missing {k}" for k in REQUIRED if not ex.get(k)]
    if ex.get("tool") and ex["tool"] not in TOOLS:
        problems.append(f"tool must be one of {', '.join(TOOLS)}")
    scope = str(ex.get("scope", ""))
    if scope and not scope.strip("*/. "):
        problems.append("scope must name a resource or file, not only wildcards")
    accepted, expires = _date(ex.get("accepted", "")), _date(ex.get("expires", ""))
    if ex.get("accepted") and not accepted:
        problems.append("accepted must be YYYY-MM-DD")
    if ex.get("expires") and not expires:
        problems.append("expires must be YYYY-MM-DD")
    if accepted and expires:
        if expires <= accepted:
            problems.append("expires must be after accepted")
        elif (expires - accepted).days > MAX_DAYS:
            problems.append(f"expires must be at most {MAX_DAYS} days after accepted")
    if ex.get("issue") and not ISSUE.match(str(ex["issue"])):
        problems.append("issue must be #123 or a GitHub issue URL")
    return problems


def checkov_findings(data) -> list[Finding]:
    reports = data if isinstance(data, list) else [data]
    found = []
    for report in reports:
        if not isinstance(report, dict):
            continue
        for check in (report.get("results") or {}).get("failed_checks") or []:
            found.append(
                Finding(
                    "checkov",
                    check.get("check_id", "?"),
                    (check.get("resource", ""), (check.get("file_path") or "").lstrip("/")),
                    check.get("check_name", ""),
                )
            )
    return found


def trivy_findings(data) -> list[Finding]:
    found = []
    for result in (data or {}).get("Results") or []:
        target = result.get("Target", "")
        for m in result.get("Misconfigurations") or []:
            if m.get("Status", "FAIL") == "FAIL" and m.get("Severity") in MISCONFIG_GATED:
                resource = (m.get("CauseMetadata") or {}).get("Resource", "")
                found.append(Finding("trivy", m.get("ID") or m.get("AVDID", "?"), (resource, target), m.get("Title", "")))
        for v in result.get("Vulnerabilities") or []:
            if v.get("Severity") in VULN_GATED:
                found.append(
                    Finding("trivy", v.get("VulnerabilityID", "?"), (v.get("PkgName", ""), target), v.get("Title", ""))
                )
    return found


def _matches(ex: dict, f: Finding) -> bool:
    return ex["tool"] == f.tool and ex["id"] == f.id and any(
        s and fnmatch.fnmatchcase(s, ex["scope"]) for s in f.scopes
    )


def evaluate(findings: list[Finding], exceptions: list[dict], today: dt.date):
    failures, warnings, valid = [], [], []
    for ex in exceptions:
        label = f"{ex.get('tool', '?')} {ex.get('id', '(no id)')} @ {ex.get('scope', '?')}"
        problems = validate_exception(ex)
        if problems:
            failures.append(f"exception {label} is invalid: {'; '.join(problems)}")
        elif today >= _date(ex["expires"]):
            failures.append(f"exception {label} expired on {ex['expires']} ({ex['issue']}): remove or renew it")
        else:
            valid.append(ex)
    used, accepted = set(), 0
    for f in findings:
        match = next((i for i, ex in enumerate(valid) if _matches(ex, f)), None)
        if match is None:
            failures.append(f"not accepted: {f.label()}")
        else:
            used.add(match)
            accepted += 1
    for i, ex in enumerate(valid):
        if i not in used:
            warnings.append(f"exception {ex['tool']} {ex['id']} @ {ex['scope']} matches nothing: remove it")
    return failures, warnings, accepted


def _load(path: str | None):
    if not path:
        return None
    text = Path(path).read_text()
    return json.loads(text) if text.strip() else None


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("--checkov")
    p.add_argument("--trivy-config")
    p.add_argument("--trivy-fs")
    p.add_argument("--exceptions", default="security/exceptions.json")
    p.add_argument("--today", default=dt.datetime.now(dt.timezone.utc).date().isoformat())
    a = p.parse_args(argv)
    try:
        findings = checkov_findings(_load(a.checkov)) if a.checkov else []
        findings += trivy_findings(_load(a.trivy_config)) if a.trivy_config else []
        findings += trivy_findings(_load(a.trivy_fs)) if a.trivy_fs else []
        exceptions = json.loads(Path(a.exceptions).read_text())["exceptions"]
    except (OSError, ValueError, KeyError) as e:
        print(f"findings-gate: cannot read scanner output or exceptions: {e}")
        return 1
    failures, warnings, accepted = evaluate(findings, exceptions, dt.date.fromisoformat(a.today))
    print(f"findings-gate ({a.today}): {len(findings)} gated findings, {accepted} accepted, {len(failures)} failures")
    for w in warnings:
        print(f"::warning::{w}")
    for f in failures:
        print(f"::error::{f}")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())

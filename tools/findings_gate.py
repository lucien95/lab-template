"""Security findings gate: the same expiring, scoped exception pattern as cloudwithlucien's
scripts/ci/audit-gate.mjs, applied to Checkov and Trivy.

Every exception has a kind:
  temporary  a finding to fix: `expires` at most 30 days after `accepted`, and an `issue`.
  design     a deliberate choice: `adr` (an existing docs/adr/NNNN-*.md) and `review_by` at most
             12 months after `accepted`. No `expires`; `issue` optional.

Fails when:
  1. a gated finding has no matching, current exception in security/exceptions.json
     (same tool, same id, scope equal to the finding's resource address or file path);
  2. a temporary exception has expired (today >= expires), or a design exception is due for review
     (today >= review_by), whether or not it still matches anything;
  3. an exception is malformed: missing or unknown kind, a missing field for its kind, a
     wildcard-only scope, an expiry beyond 30 days, a review beyond 12 months, or an adr that is not
     an existing docs/adr/NNNN-*.md file.
  4. a design exception matches nothing: either the finding is gone (remove the exception) or the
     scanner can no longer render the resource (a blind spot to fix).
A temporary exception that matches nothing only warns.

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

COMMON = ("id", "tool", "scope", "reason", "owner", "accepted")
REQUIRED = {
    "temporary": COMMON + ("expires", "issue"),
    "design": COMMON + ("adr", "review_by"),
}
FORBIDDEN = {"temporary": ("adr", "review_by"), "design": ("expires",)}
KINDS = tuple(REQUIRED)
TOOLS = ("checkov", "trivy")
MAX_DAYS = 30
MAX_REVIEW_MONTHS = 12
ADR = re.compile(r"^docs/adr/\d{4}-[a-z0-9-]+\.md$")
ROOT = Path(__file__).resolve().parent.parent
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


def _add_months(d: dt.date, months: int) -> dt.date:
    y, m = divmod(d.month - 1 + months, 12)
    year, month = d.year + y, m + 1
    for day in (d.day, 30, 29, 28):
        try:
            return dt.date(year, month, day)
        except ValueError:
            continue
    raise ValueError(d)


def deadline(ex: dict) -> tuple[str, str]:
    """The date that ends an exception, and what it is called."""
    return ("review_by", ex["review_by"]) if ex.get("kind") == "design" else ("expires", ex["expires"])


def validate_exception(ex: dict, root: Path = ROOT) -> list[str]:
    kind = ex.get("kind")
    if not kind:
        return ["missing kind (temporary or design)"]
    if kind not in KINDS:
        return [f"kind must be one of {', '.join(KINDS)}"]
    problems = [f"missing {k}" for k in REQUIRED[kind] if not ex.get(k)]
    problems += [f"a {kind} exception must not have {k}" for k in FORBIDDEN[kind] if k in ex]
    if ex.get("tool") and ex["tool"] not in TOOLS:
        problems.append(f"tool must be one of {', '.join(TOOLS)}")
    scope = str(ex.get("scope", ""))
    if scope and not scope.strip("*/. "):
        problems.append("scope must name a resource or file, not only wildcards")
    accepted = _date(ex.get("accepted", ""))
    if ex.get("accepted") and not accepted:
        problems.append("accepted must be YYYY-MM-DD")
    field = "review_by" if kind == "design" else "expires"
    end = _date(ex.get(field, ""))
    if ex.get(field) and not end:
        problems.append(f"{field} must be YYYY-MM-DD")
    if accepted and end:
        if end <= accepted:
            problems.append(f"{field} must be after accepted")
        elif kind == "temporary" and (end - accepted).days > MAX_DAYS:
            problems.append(f"expires must be at most {MAX_DAYS} days after accepted")
        elif kind == "design" and end > _add_months(accepted, MAX_REVIEW_MONTHS):
            problems.append(f"review_by must be at most {MAX_REVIEW_MONTHS} months after accepted")
    if kind == "design" and ex.get("adr"):
        adr = str(ex["adr"])
        if not ADR.match(adr):
            problems.append("adr must be a docs/adr/NNNN-title.md path")
        elif not (root / adr).is_file():
            problems.append(f"adr {adr} does not exist")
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


def evaluate(findings: list[Finding], exceptions: list[dict], today: dt.date, root: Path = ROOT):
    failures, warnings, valid = [], [], []
    for ex in exceptions:
        label = f"{ex.get('kind', '?')} {ex.get('tool', '?')} {ex.get('id', '(no id)')} @ {ex.get('scope', '?')}"
        problems = validate_exception(ex, root)
        if problems:
            failures.append(f"exception {label} is invalid: {'; '.join(problems)}")
            continue
        field, end = deadline(ex)
        if today >= _date(end):
            if field == "expires":
                failures.append(f"exception {label} expired on {end} ({ex['issue']}): fix the finding, or renew deliberately")
            else:
                failures.append(f"exception {label} was due for review on {end}: revisit {ex['adr']}, then set a new review_by")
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
        if i in used:
            continue
        if ex["kind"] == "design":
            failures.append(
                f"design exception {ex['tool']} {ex['id']} @ {ex['scope']} matches nothing: remove it if the finding "
                f"is fixed, or find out why the scanner no longer reports it"
            )
        else:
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
    kinds = ", ".join(f"{sum(1 for e in exceptions if e.get('kind') == k)} {k}" for k in KINDS)
    print(f"findings-gate ({a.today}): {len(findings)} gated findings, {accepted} accepted, {len(failures)} failures; exceptions: {kinds}")
    for w in warnings:
        print(f"::warning::{w}")
    for f in failures:
        print(f"::error::{f}")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())

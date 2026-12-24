# Lab title

> **lab · reference implementation** · status: NOT YET EXECUTED · [case study](https://www.cloudwithlucien.com/work) (after publishing)

**Summary for recruiters:** NOT YET EXECUTED. Two or three sentences: the problem, what was built, and
the measured result.

![Architecture](diagrams/architecture.svg)

## How it was built

NOT YET EXECUTED.

## Evidence

NOT YET EXECUTED. Links to `docs/evidence/`, workflow runs and the failure test.

## Teardown

Destroyed at ttl (`lab.json`) by destroy.yml, after checking that nothing tagged `lab=<slug>` remains.
Final cost: see [docs/cost.md](docs/cost.md).

## Accepted scanner findings

Checkov and Trivy findings fail `make ci` unless `security/exceptions.json` accepts them, one scoped
entry per finding and resource. Each entry is one of two kinds:
- **temporary:** a finding to fix. It expires at most 30 days after it is accepted and points at an
  issue. On its expiry date the gate fails.
- **design:** a deliberate choice. It cites an ADR in `docs/adr/` that names the check, and has a
  review date at most 12 months out. Once that date passes the gate fails, and it also fails if the entry
  no longer matches any finding (the finding is gone, or the scanner can no longer read the resource).

Gitleaks findings can't be accepted.

## Keeping the tools current

Every check runs in a container pinned by tag **and** digest in the `Makefile`.
- **Images:** `.github/workflows/tool-updates.yml` runs on the 1st of each month (and on demand). For each
  pinned image (Terraform, tflint, Checkov, Trivy, Gitleaks, actionlint, zizmor, Python) it looks for a
  newer upstream release, or for a new digest behind the same tag. It then opens or updates one issue,
  "Tool image updates: N available", with the new `tag@digest` lines, and closes it once everything is
  current. Nothing is bumped automatically: update the `Makefile` in a PR, read the scanner release notes,
  and run `make ci`.
- **Actions:** Dependabot updates the GitHub Actions weekly (`.github/dependabot.yml`).
- **Locally:** `python3 tools/image_updates.py` runs the same check.

---

Created from [lab-template](https://github.com/lucien95/lab-template). Checks: `make ci` (Docker only, no
cloud calls). Rules: [CLAUDE.md](CLAUDE.md).

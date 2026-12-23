"""Saved-plan integrity for plan.yml and apply.yml.

The full saved plan never appears in a PR comment, a log or a workflow artifact (public repo). plan.yml
uploads it to the private state bucket at plans/<slug>/<run-id>.tfplan and posts only a summary: the
action counts, the resource addresses, and the plan's SHA-256 in a marker line. apply.yml finds the merged
PR's marker, downloads that exact object, and applies it only if the SHA-256 matches.

  summary  --show plan.json --cloud aws --run ID --sha256 HEX --head SHA   PR comment (markdown) to stdout
  sha256   FILE                                                           print the SHA-256
  verify   --file FILE --sha256 HEX                                       exit 1 on mismatch
  resolve  --comments comments.jsonl --clouds '["aws"]' --head SHA        GitHub outputs for apply.yml
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

BOT = "github-actions[bot]"
MARKER = re.compile(
    r"^<!-- lab-plan cloud=(?P<cloud>aws|gcp) run=(?P<run>\d+) sha256=(?P<sha256>[0-9a-f]{64}) "
    r"head=(?P<head>[0-9a-f]{40}) changes=(?P<changes>\d+) -->"
)
MAX_ROWS = 200
ACTION_ORDER = ("create", "update", "replace", "delete", "forget")


def sha256(path: str | Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def classify(actions: list[str]) -> str | None:
    """Terraform's change.actions → one label; None for no-op and data-source reads."""
    a = list(actions)
    if a in (["delete", "create"], ["create", "delete"]):
        return "replace"
    if a == ["create"]:
        return "create"
    if a == ["update"]:
        return "update"
    if a == ["delete"]:
        return "delete"
    if a == ["forget"]:
        return "forget"
    return None


def changes(show: dict) -> list[tuple[str, str]]:
    """(action, address) pairs. Only addresses: never `before`/`after` values."""
    out = []
    for rc in show.get("resource_changes") or []:
        if rc.get("mode") == "data":
            continue
        label = classify((rc.get("change") or {}).get("actions") or [])
        if label:
            out.append((label, rc["address"]))
    return sorted(out, key=lambda x: (ACTION_ORDER.index(x[0]), x[1]))


def summary(show: dict, cloud: str, run: str, digest: str, head: str) -> str:
    rows = changes(show)
    count = {a: sum(1 for x, _ in rows if x == a) for a in ACTION_ORDER}
    lines = [
        f"<!-- lab-plan cloud={cloud} run={run} sha256={digest} head={head} changes={len(rows)} -->",
        f"### terraform plan · {cloud} · `{head[:7]}`",
        "",
        f"**Plan:** {count['create']} to add, {count['update']} to change, {count['delete']} to destroy, "
        f"{count['replace']} to replace" + (f", {count['forget']} to forget" if count["forget"] else "") + ".",
        "",
    ]
    if rows:
        lines += ["| Action | Resource |", "| --- | --- |"]
        lines += [f"| {a} | `{addr}` |" for a, addr in rows[:MAX_ROWS]]
        if len(rows) > MAX_ROWS:
            lines.append(f"| … | {len(rows) - MAX_ROWS} more |")
    else:
        lines.append("No changes.")
    lines += [
        "",
        f"Saved plan: `plans/<slug>/{run}.tfplan` in the private state bucket · SHA-256 `{digest}`.",
        "apply.yml applies this exact file after approval in `sandbox`, and only if its SHA-256 still matches.",
        "Attribute values are never posted: read the run's plan with the plan identity if you need them.",
    ]
    return "\n".join(lines) + "\n"


def resolve(comments: list[dict], clouds: list[str], head: str) -> tuple[dict, list[str]]:
    """Latest bot marker per cloud whose head is the merged PR's head commit."""
    found, problems = {}, []
    for c in comments:
        if (c.get("user") or {}).get("login") != BOT:
            continue  # only plan.yml's own comments count
        m = MARKER.match(c.get("body") or "")
        if m and m["head"] == head and m["cloud"] in clouds:
            found[m["cloud"]] = {"run": m["run"], "sha256": m["sha256"], "changes": int(m["changes"])}
    for cloud in clouds:
        if cloud not in found:
            problems.append(
                f"no plan for {cloud} at the PR's head commit {head[:7]}: push to the PR (or re-run plan.yml) "
                "so the plan matches what is merged"
            )
    return found, problems


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Saved-plan integrity.")
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("summary")
    for k in ("--show", "--cloud", "--run", "--sha256", "--head"):
        s.add_argument(k, required=True)
    h = sub.add_parser("sha256")
    h.add_argument("file")
    v = sub.add_parser("verify")
    v.add_argument("--file", required=True)
    v.add_argument("--sha256", required=True)
    r = sub.add_parser("resolve")
    r.add_argument("--comments", required=True, help="JSON lines, one issue comment per line")
    r.add_argument("--clouds", required=True, help='JSON list, e.g. ["aws"]')
    r.add_argument("--head", required=True)
    a = p.parse_args(argv)

    if a.cmd == "summary":
        show = json.loads(Path(a.show).read_text())
        sys.stdout.write(summary(show, a.cloud, a.run, a.sha256, a.head))
        return 0
    if a.cmd == "sha256":
        print(sha256(a.file))
        return 0
    if a.cmd == "verify":
        actual = sha256(a.file)
        if actual != a.sha256.lower():
            print(f"::error::saved plan SHA-256 mismatch: approved {a.sha256}, downloaded {actual}. Not applying.")
            return 1
        print(f"saved plan verified: SHA-256 {actual}")
        return 0
    if a.cmd == "resolve":
        lines = [ln for ln in Path(a.comments).read_text().splitlines() if ln.strip()]
        found, problems = resolve([json.loads(ln) for ln in lines], json.loads(a.clouds), a.head)
        for prob in problems:
            print(f"::error::{prob}", file=sys.stderr)
        print(f"plans={json.dumps(found, separators=(',', ':'))}")
        print(f"changes={'true' if any(f['changes'] for f in found.values()) else 'false'}")
        return 1 if problems else 0
    return 2


if __name__ == "__main__":
    sys.exit(main())

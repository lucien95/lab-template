"""Read the sandbox settings that lab-bootstrap publishes (docs/lab-settings.md is the contract).

Source, in order: --settings PATH, $LAB_SETTINGS, ~/projects/labs/lab-bootstrap/docs/LAB-SETTINGS.md.
In CI the same values arrive as LAB_* repository variables (`--env`). Missing values and
placeholders (<...>, TODO, PLACEHOLDER, all-zero IDs) count as pending: nothing may touch a
cloud until every value a step needs is real.

  check   [--clouds aws,gcp] [--roles plan,apply,destroy]   exit 0 ready, 3 pending
  backend aws|gcp                                           print backend.hcl for that cloud
  gh-vars [--repo OWNER/REPO]                               print `gh variable set` commands
  detect  --roles plan[,apply|,destroy]                     CI: write ready/clouds/slug outputs
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_PATH = "~/projects/labs/lab-bootstrap/docs/LAB-SETTINGS.md"
PENDING_MESSAGE = "Cloud setup pending — plan/apply after lab-bootstrap is applied."

BASE = {
    "aws": ("aws_account_id", "aws_region", "aws_state_bucket"),
    "gcp": ("gcp_project_id", "gcp_region", "gcp_state_bucket", "gcp_wif_provider"),
}
ROLES = {
    "plan": {"aws": "aws_plan_role_arn", "gcp": "gcp_plan_sa"},
    "apply": {"aws": "aws_apply_role_arn", "gcp": "gcp_apply_sa"},
    "destroy": {"aws": "aws_destroy_role_arn", "gcp": "gcp_destroy_sa"},
}
ALL_KEYS = tuple(k for c in ("aws", "gcp") for k in BASE[c] + tuple(ROLES[r][c] for r in ROLES))
CLOUD_DIRS = {"AWS": ["aws"], "GCP": ["gcp"], "Multi-Cloud": ["aws", "gcp"]}
BLOCK = re.compile(r"^```lab-settings[ \t]*\n(.*?)^```", re.M | re.S)


def parse(text: str) -> dict[str, str]:
    m = BLOCK.search(text)
    if not m:
        return {}
    out = {}
    for line in m.group(1).splitlines():
        line = line.split(" #", 1)[0].strip()
        if not line or line.startswith("#") or ":" not in line:
            continue
        key, value = line.split(":", 1)
        out[key.strip()] = value.strip().strip("'\"")
    return out


def is_placeholder(value: str | None) -> bool:
    v = (value or "").strip()
    return (
        not v
        or "<" in v
        or ">" in v
        or "TODO" in v.upper()
        or "PLACEHOLDER" in v.upper()
        or "CHANGE_ME" in v.upper()
        or bool(re.fullmatch(r"0{6,}", v))
        or "000000000000" in v
    )


def from_file(path: Path) -> dict[str, str]:
    return parse(path.read_text()) if path.is_file() else {}


def from_env(env=os.environ) -> dict[str, str]:
    return {k: env.get(f"LAB_{k.upper()}", "") for k in ALL_KEYS}


def lab() -> dict:
    return json.loads((ROOT / "lab.json").read_text())


def lab_clouds(meta: dict) -> list[str]:
    return [c for c in CLOUD_DIRS.get(meta.get("cloud", ""), []) if (ROOT / "infra" / c / "versions.tf").is_file()]


def pending(settings: dict[str, str], clouds: list[str], roles: list[str]) -> list[str]:
    need = [k for c in clouds for k in BASE[c] + tuple(ROLES[r][c] for r in roles)]
    return [k for k in need if is_placeholder(settings.get(k))]


def backend_hcl(settings: dict[str, str], cloud: str, slug: str) -> str:
    missing = pending(settings, [cloud], [])
    if missing:
        raise SystemExit(f"{PENDING_MESSAGE} Missing: {', '.join(missing)}")
    if cloud == "aws":
        return (
            f'bucket       = "{settings["aws_state_bucket"]}"\n'
            f'key          = "labs/{slug}/aws/terraform.tfstate"\n'
            f'region       = "{settings["aws_region"]}"\n'
            "encrypt      = true\n"
            "use_lockfile = true\n"
        )
    return f'bucket = "{settings["gcp_state_bucket"]}"\nprefix = "labs/{slug}/gcp"\n'


def _settings(a) -> dict[str, str]:
    if getattr(a, "env", False):
        return from_env()
    return from_file(Path(os.path.expanduser(a.settings or os.environ.get("LAB_SETTINGS") or DEFAULT_PATH)))


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Sandbox settings for this lab.")
    p.add_argument("--settings", help="path to LAB-SETTINGS.md")
    p.add_argument("--env", action="store_true", help="read LAB_* environment variables (CI)")
    sub = p.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("check")
    c.add_argument("--clouds")
    c.add_argument("--roles", default="plan,apply")
    b = sub.add_parser("backend")
    b.add_argument("cloud", choices=("aws", "gcp"))
    g = sub.add_parser("gh-vars")
    g.add_argument("--repo", default="lucien95/<lab-repo>")
    d = sub.add_parser("detect")
    d.add_argument("--roles", default="plan")
    a = p.parse_args(argv)
    meta = lab()

    if a.cmd == "detect":  # CI only: values come from LAB_* repository variables
        clouds = lab_clouds(meta)
        missing = pending(from_env(), clouds, a.roles.split(","))
        ready = bool(clouds) and not missing
        print(f"ready={'true' if ready else 'false'}")
        print(f"clouds={json.dumps(clouds)}")
        print(f"slug={meta['slug']}")
        if not ready:
            note = f"{PENDING_MESSAGE}\n\nMissing repository variables: " + ", ".join(
                f"LAB_{k.upper()}" for k in missing
            )
            summary = os.environ.get("GITHUB_STEP_SUMMARY")
            if summary:
                with open(summary, "a") as fh:
                    fh.write(f"### {note}\n")
            print(note, file=sys.stderr)
        return 0

    settings = _settings(a)
    if a.cmd == "check":
        clouds = a.clouds.split(",") if a.clouds else lab_clouds(meta)
        missing = pending(settings, clouds, a.roles.split(","))
        if missing:
            print(f"{PENDING_MESSAGE}\nPending: {', '.join(missing)}")
            return 3
        print(f"Settings ready for {', '.join(clouds)}.")
        return 0
    if a.cmd == "backend":
        sys.stdout.write(backend_hcl(settings, a.cloud, meta["slug"]))
        return 0
    if a.cmd == "gh-vars":
        for k in ALL_KEYS:
            v = settings.get(k)
            if v and not is_placeholder(v):
                print(f"gh variable set LAB_{k.upper()} --repo {a.repo} --body '{v}'")
            else:
                print(f"# LAB_{k.upper()}: pending in LAB-SETTINGS.md")
        return 0
    return 2


if __name__ == "__main__":
    sys.exit(main())

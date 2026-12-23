"""Check every tool image pinned in the Makefile (NAME_IMAGE := repo:tag@sha256:digest) for
  - a newer upstream release (GitHub releases/latest of the tool's repository), and
  - a new digest behind the same tag (rebuilt images, e.g. python:3.13-slim security patches).
Writes a markdown report and prints GitHub outputs: updates=<count>. It only reads public registries and
the GitHub API. It changes nothing: a human bumps the Makefile in a PR, then `make ci`.

Usage: python tools/image_updates.py [--makefile Makefile] [--report report.md]
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import urllib.request
from dataclasses import dataclass
from pathlib import Path

LINE = re.compile(r"^(?P<var>[A-Z_]+_IMAGE)\s*:=\s*(?P<ref>\S+?):(?P<tag>[^@\s]+)@(?P<digest>sha256:[0-9a-f]{64})\s*$", re.M)
# Image repository → GitHub repository whose latest release names the next tag.
RELEASES = {
    "hashicorp/terraform": "hashicorp/terraform",
    "ghcr.io/terraform-linters/tflint": "terraform-linters/tflint",
    "bridgecrew/checkov": "bridgecrewio/checkov",
    "aquasec/trivy": "aquasecurity/trivy",
    "ghcr.io/gitleaks/gitleaks": "gitleaks/gitleaks",
    "rhysd/actionlint": "rhysd/actionlint",
    "ghcr.io/zizmorcore/zizmor": "zizmorcore/zizmor",
}
ACCEPT = ", ".join((
    "application/vnd.oci.image.index.v1+json",
    "application/vnd.docker.distribution.manifest.list.v2+json",
    "application/vnd.oci.image.manifest.v1+json",
    "application/vnd.docker.distribution.manifest.v2+json",
))


@dataclass(frozen=True)
class Pin:
    var: str
    ref: str
    tag: str
    digest: str


def pins(makefile_text: str) -> list[Pin]:
    return [Pin(m["var"], m["ref"], m["tag"], m["digest"]) for m in LINE.finditer(makefile_text)]


def _get(url: str, headers: dict | None = None, method: str = "GET"):
    req = urllib.request.Request(url, headers={"User-Agent": "lab-template-image-updates", **(headers or {})}, method=method)
    with urllib.request.urlopen(req, timeout=30) as r:  # noqa: S310 (fixed https registries)
        return r.headers, r.read()


def registry_digest(ref: str, tag: str) -> str:
    """Digest of ref:tag (index digest for multi-arch images), anonymous pull token."""
    if ref.startswith("ghcr.io/"):
        repo, registry = ref.removeprefix("ghcr.io/"), "https://ghcr.io"
        token_url = f"https://ghcr.io/token?scope=repository:{repo}:pull"
    else:
        repo = ref if "/" in ref else f"library/{ref}"
        registry = "https://registry-1.docker.io"
        token_url = f"https://auth.docker.io/token?service=registry.docker.io&scope=repository:{repo}:pull"
    token = json.loads(_get(token_url)[1])["token"]
    headers, _ = _get(f"{registry}/v2/{repo}/manifests/{tag}", {"Authorization": f"Bearer {token}", "Accept": ACCEPT}, "HEAD")
    return headers["Docker-Content-Digest"]


def latest_release(gh_repo: str) -> str:
    headers = {"Accept": "application/vnd.github+json"}
    if os.environ.get("GITHUB_TOKEN"):
        headers["Authorization"] = f"Bearer {os.environ['GITHUB_TOKEN']}"
    return json.loads(_get(f"https://api.github.com/repos/{gh_repo}/releases/latest", headers)[1])["tag_name"]


def next_tag(current: str, release: str) -> str:
    bare = release.removeprefix("v")
    return f"v{bare}" if current.startswith("v") else bare


def check(pin_list: list[Pin], digest_of=registry_digest, release_of=latest_release) -> tuple[list[dict], list[str]]:
    updates, errors = [], []
    for p in pin_list:
        try:
            gh = RELEASES.get(p.ref)
            if gh:
                tag = next_tag(p.tag, release_of(gh))
                if tag.removeprefix("v") != p.tag.removeprefix("v"):
                    updates.append({"var": p.var, "ref": p.ref, "from": f"{p.tag}@{p.digest}",
                                    "to": f"{tag}@{digest_of(p.ref, tag)}", "why": f"new release {tag}"})
                    continue
            current = digest_of(p.ref, p.tag)
            if current != p.digest:
                updates.append({"var": p.var, "ref": p.ref, "from": f"{p.tag}@{p.digest}",
                                "to": f"{p.tag}@{current}", "why": "same tag, new digest (rebuilt image)"})
        except Exception as e:  # report and carry on: one registry hiccup must not hide the rest
            errors.append(f"{p.var} ({p.ref}:{p.tag}): {e}")
    return updates, errors


def report(updates: list[dict], errors: list[str]) -> str:
    lines = ["<!-- tool-image-updates -->", "Pinned tool images in the `Makefile` with updates:", ""]
    if updates:
        lines += ["| Variable | Image | Why | New pin |", "| --- | --- | --- | --- |"]
        lines += [f"| `{u['var']}` | `{u['ref']}` | {u['why']} | `{u['ref']}:{u['to']}` |" for u in updates]
        lines += ["", "Bump the line in the `Makefile` in a PR (tag **and** digest), run `make ci`, and read the release notes "
                  "first for scanners: a new Checkov/Trivy release can add findings."]
    else:
        lines.append("None: every pin is current.")
    if errors:
        lines += ["", "Could not check:", *[f"- {e}" for e in errors]]
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--makefile", default="Makefile")
    p.add_argument("--report", default="image-updates.md")
    a = p.parse_args(argv)
    pin_list = pins(Path(a.makefile).read_text())
    updates, errors = check(pin_list)
    Path(a.report).write_text(report(updates, errors))
    print(f"pins={len(pin_list)}")
    print(f"updates={len(updates)}")
    print(f"errors={len(errors)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

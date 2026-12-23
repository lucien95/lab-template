#!/usr/bin/env bash
# Sets or checks this lab repository's GitHub OIDC subject template (lab-bootstrap docs/IDENTITY.md).
#
# lab-bootstrap's AWS roles trust subjects that include the branch, even for environment jobs:
#   repo:lucien95/<repo>:environment:sandbox:ref:refs/heads/main      (apply, manual destroy)
#   repo:lucien95/<repo>:environment:sandbox-ttl:ref:refs/heads/main  (scheduled destroy)
#   repo:lucien95/<repo>:pull_request:ref:refs/pull/<n>/merge         (plan)
# GitHub's default subject omits the ref when a job uses an environment, so every lab repo must use
# the template below. `check` fails unless the template is exactly that and the repo does not use
# immutable (ID-based) subjects, which the trust policies would not match.
#
# Usage: tools/oidc_subject.sh set|check <owner>/<repo>   (needs gh, signed in as the repo admin)
set -euo pipefail

cmd=${1:-}
repo=${2:-}
if [[ ! "$cmd" =~ ^(set|check)$ ]] || [[ ! "$repo" =~ ^[A-Za-z0-9-]+/[A-Za-z0-9._-]+$ ]]; then
  echo "usage: $0 set|check <owner>/<repo>" >&2
  exit 2
fi

endpoint="repos/$repo/actions/oidc/customization/sub"
expected='{"use_default":false,"include_claim_keys":["repo","context","ref"]}'

if [ "$cmd" = set ]; then
  gh api -X PUT "$endpoint" --input - <<< "$expected" > /dev/null
  echo "set: $repo OIDC subject = repo, context, ref"
fi

ok=$(gh api "$endpoint" --jq \
  '(.use_default == false) and (.include_claim_keys == ["repo","context","ref"]) and ((.use_immutable_subject // false) == false)')
if [ "$ok" != "true" ]; then
  echo "::error::$repo OIDC subject is not repo,context,ref (or uses immutable subjects): lab-bootstrap's AWS roles will refuse it. Run: $0 set $repo" >&2
  exit 1
fi
echo "check: $repo OIDC subject is repo,context,ref"

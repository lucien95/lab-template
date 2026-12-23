# Runbook

Status: **NOT YET EXECUTED**

## One-time repository setup (print these, then Lucien runs them)

Replace `<repo>` with the lab repository name. `120702469` is the GitHub user id of `lucien95`.

```sh
# Repository variables from LAB-SETTINGS.md (identifiers, not secrets)
python3 tools/lab_settings.py gh-vars --repo lucien95/<repo>

# "sandbox": apply and manual destroy wait for Lucien's approval; main branch only
gh api -X PUT repos/lucien95/<repo>/environments/sandbox --input - <<'JSON'
{"reviewers":[{"type":"User","id":120702469}],"prevent_self_review":false,
 "deployment_branch_policy":{"protected_branches":false,"custom_branch_policies":true}}
JSON
gh api -X POST repos/lucien95/<repo>/environments/sandbox/deployment-branch-policies -f name=main -f type=branch

# "sandbox-ttl": no reviewers, main only; usable only by the scheduled destroy (destroy-only identity)
gh api -X PUT repos/lucien95/<repo>/environments/sandbox-ttl --input - <<'JSON'
{"deployment_branch_policy":{"protected_branches":false,"custom_branch_policies":true}}
JSON
gh api -X POST repos/lucien95/<repo>/environments/sandbox-ttl/deployment-branch-policies -f name=main -f type=branch

# Let the teardown job open its PR
gh api -X PUT repos/lucien95/<repo>/actions/permissions/workflow \
  -f default_workflow_permissions=read -F can_approve_pull_request_reviews=true
```

## Operate

- **Plan:** open a PR. plan.yml posts the plan as a comment, one per cloud. The plan output is public on a
  public repo: keep secrets out of outputs and mark sensitive values `sensitive = true`.
- **Apply:** merge to main, then approve the `sandbox` deployment in the Actions run. The approved
  saved plan is applied; a stale plan fails, and then you re-run.
- **Extend:** change `ttl` in `lab.json` in a PR.
- **Destroy now:** Actions → destroy → Run workflow, then approve `sandbox`.
- **Automatic destroy:** the warning issue opens 24 h before `ttl` ends. After that, the hourly run
  destroys through `sandbox-ttl`, checks that nothing tagged `lab=<slug>` remains, and opens a PR
  recording `tornDownAt`. GitHub disables schedules in public repos after 60 days without
  activity, so a lab must not outlive that.

## Lab-specific procedures

NOT YET EXECUTED: how to check it works, where the dashboards are, and how to recover from the failure test.

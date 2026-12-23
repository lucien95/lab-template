"""Workflow guardrails: no static keys, SHA-pinned actions, least privilege, the right identity
behind the right environment."""

import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WORKFLOWS = sorted((ROOT / ".github/workflows").glob("*.yml"))
FORBIDDEN = re.compile(
    r"aws-access-key-id|aws-secret-access-key|AWS_SECRET_ACCESS_KEY|AWS_ACCESS_KEY_ID|credentials_json|"
    r"GOOGLE_CREDENTIALS|GOOGLE_APPLICATION_CREDENTIALS|secrets\.",
)


def jobs(text: str) -> dict[str, str]:
    body = text.split("\njobs:\n", 1)[1]
    parts = re.split(r"^  ([a-z][a-z-]*):\n", body, flags=re.M)
    return dict(zip(parts[1::2], parts[2::2]))


def wf(name: str) -> str:
    return (ROOT / ".github/workflows" / name).read_text()


class Workflows(unittest.TestCase):
    def test_all_five_exist(self):
        self.assertEqual([p.name for p in WORKFLOWS], ["apply.yml", "ci.yml", "destroy.yml", "plan.yml", "tool-updates.yml"])

    def test_top_level_permissions_are_empty_and_every_job_declares_its_own(self):
        for p in WORKFLOWS:
            text = p.read_text()
            self.assertRegex(text, r"(?m)^permissions: \{\}$", p.name)
            for job, block in jobs(text).items():
                self.assertRegex(block, r"(?m)^    permissions:", f"{p.name}:{job}")

    def test_actions_are_pinned_to_full_commit_shas(self):
        for p in WORKFLOWS:
            for line in re.findall(r"uses:\s*(\S+.*)", p.read_text()):
                self.assertRegex(line, r"^[\w.-]+/[\w.-]+(/[\w.-]+)*@[0-9a-f]{40} # v\d", f"{p.name}: {line}")

    def test_no_static_keys_or_secrets(self):
        for p in [*WORKFLOWS, *ROOT.glob("infra/**/*.tf"), *ROOT.glob("tools/*.py"), *ROOT.glob("tools/*.sh")]:
            self.assertIsNone(FORBIDDEN.search(p.read_text()), p)

    def test_id_token_only_where_a_job_signs_in(self):
        for p in WORKFLOWS:
            for job, block in jobs(p.read_text()).items():
                signs_in = "configure-aws-credentials@" in block or "google-github-actions/auth@" in block
                self.assertEqual("id-token: write" in block, signs_in, f"{p.name}:{job}")

    def test_ci_needs_no_credentials(self):
        text = wf("ci.yml")
        self.assertNotIn("id-token", text)
        self.assertNotIn("vars.", text)

    def test_identities_and_environments(self):
        plan = jobs(wf("plan.yml"))["plan"]
        self.assertIn("LAB_AWS_PLAN_ROLE_ARN", plan)
        self.assertIn("LAB_GCP_PLAN_SA", plan)
        self.assertNotRegex(plan, r"APPLY|DESTROY")
        self.assertNotIn("environment:", wf("plan.yml"))

        apply = jobs(wf("apply.yml"))
        self.assertEqual(sorted(apply), ["apply", "detect", "resolve"])
        self.assertIn("environment: sandbox ", apply["apply"])
        self.assertIn("LAB_AWS_APPLY_ROLE_ARN", apply["apply"])
        self.assertIn("LAB_GCP_APPLY_SA", apply["apply"])
        self.assertNotRegex(apply["apply"], r"PLAN_ROLE|PLAN_SA|DESTROY")
        self.assertNotIn("terraform -chdir=\"infra/$CLOUD\" plan", apply["apply"])

        destroy = jobs(wf("destroy.yml"))
        ttl, manual = destroy["destroy-ttl"], destroy["destroy-manual"]
        self.assertIn("environment: sandbox-ttl", ttl)
        self.assertIn("LAB_AWS_DESTROY_ROLE_ARN", ttl)
        self.assertIn("LAB_GCP_DESTROY_SA", ttl)
        self.assertNotRegex(ttl, r"APPLY_ROLE|APPLY_SA")
        self.assertIn("github.event_name == 'schedule'", ttl)
        self.assertIn("action == 'destroy'", ttl)
        self.assertIn("environment: sandbox ", manual)
        self.assertIn("github.event_name == 'workflow_dispatch'", manual)
        for block in (ttl, manual):
            self.assertIn("tools/verify_teardown.sh", block)

    def test_the_pr_never_sees_plan_values(self):
        plan = jobs(wf("plan.yml"))["plan"]
        self.assertIn("> /dev/null 2> plan.err", plan)  # plan text never reaches the log
        self.assertIn("plan_integrity.py summary", plan)
        self.assertIn("plans/${{ needs.detect.outputs.slug }}/${{ github.run_id }}.tfplan", plan)
        self.assertNotRegex(plan, r"upload-artifact|cat plan\.txt|tail -c")
        for p in WORKFLOWS:
            self.assertNotIn("upload-artifact@", p.read_text(), p.name)

    def test_apply_verifies_the_hash_before_applying_that_file(self):
        block = jobs(wf("apply.yml"))["apply"]
        download = block.index("plans/$SLUG/$run.tfplan")
        verify = block.index("plan_integrity.py verify")
        apply = block.index('apply -input=false -no-color -lock-timeout=5m tfplan')
        self.assertLess(download, verify)
        self.assertLess(verify, apply)
        resolve = jobs(wf("apply.yml"))["resolve"]
        self.assertIn("merged_tree", resolve)
        self.assertIn("plan_integrity.py resolve", resolve)

    def test_cloud_jobs_wait_for_settings(self):
        for name in ("plan.yml", "apply.yml", "destroy.yml"):
            for job, block in jobs(wf(name)).items():
                if "id-token: write" in block:
                    self.assertIn("needs.detect.outputs.ready == 'true'", block, f"{name}:{job}")

    def test_runbook_sets_and_checks_the_oidc_subject_before_the_environments(self):
        runbook = (ROOT / "docs/runbook.md").read_text()
        set_at = runbook.index("bash tools/oidc_subject.sh set lucien95/<repo>")
        check_at = runbook.index("bash tools/oidc_subject.sh check lucien95/<repo>")
        env_at = runbook.index("environments/sandbox ")
        self.assertLess(set_at, check_at)
        self.assertLess(check_at, env_at)

    def test_oidc_subject_template_is_repo_context_ref(self):
        script = (ROOT / "tools/oidc_subject.sh").read_text()
        self.assertIn('{"use_default":false,"include_claim_keys":["repo","context","ref"]}', script)
        self.assertIn('.include_claim_keys == ["repo","context","ref"]', script)
        self.assertIn("use_immutable_subject // false) == false", script)

    def test_sandbox_ttl_is_used_only_by_the_scheduled_destroy(self):
        for p in WORKFLOWS:
            for job, block in jobs(p.read_text()).items():
                if "environment: sandbox-ttl" in block:
                    self.assertEqual((p.name, job), ("destroy.yml", "destroy-ttl"))

    def test_scheduled_destroy_skips_the_template_itself(self):
        self.assertIn("!endsWith(github.repository, '/lab-template')", jobs(wf("destroy.yml"))["detect"])


if __name__ == "__main__":
    unittest.main()

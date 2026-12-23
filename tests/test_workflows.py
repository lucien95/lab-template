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
    def test_all_four_exist(self):
        self.assertEqual([p.name for p in WORKFLOWS], ["apply.yml", "ci.yml", "destroy.yml", "plan.yml"])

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
        self.assertIn("environment: sandbox ", apply["apply"])
        self.assertIn("LAB_AWS_APPLY_ROLE_ARN", apply["apply"])
        self.assertIn("LAB_GCP_APPLY_SA", apply["apply"])
        self.assertIn("apply -input=false -no-color -lock-timeout=5m tfplan", apply["apply"])
        self.assertNotIn("environment:", apply["plan"])
        self.assertNotRegex(apply["plan"], r"APPLY_ROLE|APPLY_SA")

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

    def test_cloud_jobs_wait_for_settings(self):
        for name in ("plan.yml", "apply.yml", "destroy.yml"):
            for job, block in jobs(wf(name)).items():
                if "id-token: write" in block:
                    self.assertIn("needs.detect.outputs.ready == 'true'", block, f"{name}:{job}")

    def test_scheduled_destroy_skips_the_template_itself(self):
        self.assertIn("!endsWith(github.repository, '/lab-template')", jobs(wf("destroy.yml"))["detect"])


if __name__ == "__main__":
    unittest.main()

"""LAB-SETTINGS parsing: placeholders mean pending, and pending means no cloud call."""

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from tools.lab_settings import ALL_KEYS, backend_hcl, from_env, is_placeholder, parse, pending

ROOT = Path(__file__).resolve().parent.parent
REAL = {
    "aws_account_id": "123456789012", "aws_region": "eu-west-2", "aws_state_bucket": "cwl-tfstate",
    "aws_plan_role_arn": "arn:aws:iam::123456789012:role/lab-plan",
    "aws_apply_role_arn": "arn:aws:iam::123456789012:role/lab-apply",
    "aws_destroy_role_arn": "arn:aws:iam::123456789012:role/lab-destroy",
    "gcp_project_id": "cwl-sandbox", "gcp_region": "europe-west2", "gcp_state_bucket": "cwl-tfstate-gcp",
    "gcp_wif_provider": "projects/1/locations/global/workloadIdentityPools/gh/providers/gh",
    "gcp_plan_sa": "plan@cwl-sandbox.iam.gserviceaccount.com",
    "gcp_apply_sa": "apply@cwl-sandbox.iam.gserviceaccount.com",
    "gcp_destroy_sa": "destroy@cwl-sandbox.iam.gserviceaccount.com",
}


def doc(values):
    body = "\n".join(f"{k}: {v}" for k, v in values.items())
    return f"# LAB-SETTINGS\n\nprose\n\n```lab-settings\n{body}\n```\n"


class Settings(unittest.TestCase):
    def test_parse_reads_only_the_fenced_block(self):
        self.assertEqual(parse(doc(REAL)), REAL)
        self.assertEqual(parse("aws_region: eu-west-2"), {})

    def test_placeholders(self):
        for v in ("", "<12-digit>", "TODO", "placeholder", "000000000000", "arn:aws:iam::000000000000:role/x", "CHANGE_ME"):
            self.assertTrue(is_placeholder(v), v)
        self.assertFalse(is_placeholder("123456789012"))

    def test_pending_depends_on_cloud_and_roles(self):
        aws_only = {k: v for k, v in REAL.items() if k.startswith("aws")}
        self.assertEqual(pending(aws_only, ["aws"], ["plan", "apply", "destroy"]), [])
        self.assertEqual(pending(aws_only, ["gcp"], ["plan"])[0], "gcp_project_id")
        no_destroy = {**REAL, "aws_destroy_role_arn": "<later>"}
        self.assertEqual(pending(no_destroy, ["aws"], ["plan", "apply"]), [])
        self.assertEqual(pending(no_destroy, ["aws"], ["destroy"]), ["aws_destroy_role_arn"])

    def test_env_uses_lab_prefixed_variables(self):
        env = {f"LAB_{k.upper()}": v for k, v in REAL.items()}
        self.assertEqual(from_env(env), REAL)
        self.assertEqual(len(ALL_KEYS), 13)

    def test_backend_per_lab_key(self):
        self.assertIn('key          = "labs/x/aws/terraform.tfstate"', backend_hcl(REAL, "aws", "x"))
        self.assertIn("use_lockfile = true", backend_hcl(REAL, "aws", "x"))
        self.assertIn('prefix = "labs/x/gcp"', backend_hcl(REAL, "gcp", "x"))
        with self.assertRaises(SystemExit):
            backend_hcl({}, "aws", "x")

    def run_cli(self, *args, env=None):
        return subprocess.run([sys.executable, "tools/lab_settings.py", *args], cwd=ROOT,
                              capture_output=True, text=True, env=env)

    def test_check_exits_3_without_a_settings_file(self):
        r = self.run_cli("--settings", "/nonexistent/LAB-SETTINGS.md", "check")
        self.assertEqual(r.returncode, 3)
        self.assertIn("Cloud setup pending", r.stdout)

    def test_check_passes_with_real_values(self):
        with tempfile.NamedTemporaryFile("w", suffix=".md", delete=False) as fh:
            fh.write(doc(REAL))
        self.assertEqual(self.run_cli("--settings", fh.name, "check", "--roles", "plan,apply,destroy").returncode, 0)
        Path(fh.name).unlink()

    def test_detect_without_variables_is_not_ready(self):
        r = self.run_cli("detect", "--roles", "plan", env={"PATH": "/usr/bin:/bin"})
        self.assertEqual(r.returncode, 0)
        self.assertIn("ready=false", r.stdout)
        self.assertIn("Cloud setup pending", r.stderr)


if __name__ == "__main__":
    unittest.main()

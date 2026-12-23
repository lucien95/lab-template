# LAB-SETTINGS contract

lab-bootstrap (S2) publishes the sandbox settings in
`~/projects/labs/lab-bootstrap/docs/LAB-SETTINGS.md`. Every lab reads them through
`tools/lab_settings.py`. Locally the tool reads that file; in CI it reads the same values from
`LAB_*` repository variables. These are identifiers, not credentials, and there are no static keys
anywhere.

## Format

The file may contain any prose. The values must be in one fenced block tagged `lab-settings`,
written as flat `key: value` lines:

````md
```lab-settings
aws_account_id: <12-digit sandbox account>
aws_region: <e.g. eu-west-2>
aws_state_bucket: <S3 bucket for Terraform state>
aws_plan_role_arn: <arn:aws:iam::…:role/…-plan>
aws_apply_role_arn: <arn:aws:iam::…:role/…-apply>
aws_destroy_role_arn: <arn:aws:iam::…:role/…-destroy>
gcp_project_id: <sandbox project id>
gcp_region: <e.g. europe-west2>
gcp_state_bucket: <GCS bucket for Terraform state>
gcp_wif_provider: <projects/…/locations/global/workloadIdentityPools/…/providers/…>
gcp_plan_sa: <…-plan@….iam.gserviceaccount.com>
gcp_apply_sa: <…-apply@….iam.gserviceaccount.com>
gcp_destroy_sa: <…-destroy@….iam.gserviceaccount.com>
```
````

A value that is empty, contains `<…>`, `TODO`, `PLACEHOLDER` or `CHANGE_ME`, or is an all-zero ID,
counts as **pending**. While anything a step needs is pending, nothing touches a cloud:
`check` exits 3, and plan.yml, apply.yml and destroy.yml skip their cloud jobs with
"Cloud setup pending — plan/apply after lab-bootstrap is applied."

| Command                                                | Does                                            |
| ------------------------------------------------------ | ----------------------------------------------- |
| `python3 tools/lab_settings.py check`                  | exit 0 when ready, 3 when pending (lists keys)  |
| `python3 tools/lab_settings.py backend aws\|gcp`       | prints `backend.hcl` (state key `labs/<slug>/…`) |
| `python3 tools/lab_settings.py gh-vars --repo O/R`     | prints the `gh variable set LAB_…` commands     |

## What lab-bootstrap must create

Each identity can reach the sandbox account or project only. The OIDC/WIF trust is bound to the
lab repositories (`repo:lucien95/<lab>`), the event, and, where shown, to a GitHub environment on
`main`. For AWS this needs each lab repo's OIDC subject to include the ref
(`tools/oidc_subject.sh`, run from `docs/runbook.md`).

| Identity                        | Trusted for                                      | Can                                                                                                                                 |
| ------------------------------- | ------------------------------------------------ | ----------------------------------------------------------------------------------------------------------------------------------- |
| plan (role / SA)                | pull requests                                    | read-only on the sandbox, plus state read and lock                                                                                  |
| apply (role / SA)               | environment `sandbox` only                       | create, change and delete lab resources in the sandbox, plus state read/write                                                       |
| **destroy-only** (role / SA)    | environment `sandbox-ttl` only                   | **only** read and delete resources tagged/labelled `lab=<slug>`; create or modify nothing. Plus state read/write, and the tag/asset search used by `tools/verify_teardown.sh` |
| state buckets (S3 / GCS)        | n/a                                              | versioning on, public access blocked, encryption at rest; state at `labs/<slug>/<cloud>`                                            |

### `plans/` prefix in each state bucket (saved plans)

plan.yml writes `plans/<slug>/<run-id>.tfplan`; apply.yml reads that exact object and checks its SHA-256
against the approved PR before applying it.

| Identity     | `plans/*` in the S3 bucket (AWS)        | `plans/*` in the GCS bucket (GCP)                                                |
| ------------ | --------------------------------------- | -------------------------------------------------------------------------------- |
| plan         | `s3:PutObject` only (no read, no delete) | `storage.objects.create` only (IAM condition on the `plans/` prefix)            |
| apply        | `s3:GetObject` only (no write)          | `storage.objects.get` only (IAM condition on the `plans/` prefix)                |
| destroy-only | none                                    | none                                                                             |

**Lifecycle rule:** both buckets expire objects under `plans/` 1 day after creation (S3 lifecycle
`Expiration: Days 1` with a `plans/` prefix filter, plus noncurrent versions after 1 day; a GCS lifecycle
`Delete` with `age: 1` and `matchesPrefix: ["plans/"]`). State objects are not affected.

## What labs must do to fit inside it

lab-bootstrap's guardrails (its `docs/IDENTITY.md`) put a few rules on lab code:

- **AWS IAM:** roles, policies and instance profiles a lab creates use `path = "/lab/"`, and every
  role sets `permissions_boundary` to the `lab-boundary` policy
  (`arn:aws:iam::<account>:policy/lab-bootstrap/lab-boundary`). lab-apply cannot create anything else.
- **AWS regions:** the lab's region plus `us-east-1` only.
- **Destroy-only identity:** it can delete but not modify, so resources that Terraform scales down
  before deleting need the force option (for example `force_delete = true` on `aws_ecs_service`).
- **GCP IAM:** no IAM bindings on service accounts (lab identities are denied
  `serviceAccounts.setIamPolicy`), and project-level grants only for the workload roles in
  lab-bootstrap's `grantable_roles`.

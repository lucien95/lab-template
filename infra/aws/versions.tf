terraform {
  required_version = ">= 1.17.0, < 2.0.0"

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 6.75"
    }
  }

  # Partial configuration: bucket, key, region and use_lockfile come from backend.hcl, which
  # `tools/lab_settings.py backend aws` writes from LAB-SETTINGS.md (locally) or the LAB_* repo
  # variables (CI). Checks run with `init -backend=false`.
  backend "s3" {}
}

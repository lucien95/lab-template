terraform {
  required_version = ">= 1.17.0, < 2.0.0"

  required_providers {
    google = {
      source  = "hashicorp/google"
      version = "~> 8.12"
    }
  }

  # Partial configuration: bucket and prefix come from backend.hcl, which
  # `tools/lab_settings.py backend gcp` writes from LAB-SETTINGS.md (locally) or the LAB_* repo
  # variables (CI). Checks run with `init -backend=false`.
  backend "gcs" {}
}

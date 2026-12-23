# Lab metadata from ../../lab.json (the single source). Identical in infra/aws and infra/gcp
# (tests/test_lab.py checks). Every resource gets these as tags (AWS) or labels (GCP).
locals {
  lab = jsondecode(file("${path.module}/../../lab.json"))

  common_tags = {
    lab   = local.lab.slug
    owner = local.lab.owner
    ttl   = local.lab.ttl
  }
}

resource "terraform_data" "lab_metadata" {
  input = local.common_tags

  lifecycle {
    precondition {
      condition     = can(regex("^[a-z0-9][a-z0-9-]{1,38}[a-z0-9]$", local.lab.slug))
      error_message = "lab.json slug must be 3-40 lowercase letters, digits or dashes."
    }
    precondition {
      condition     = local.lab.owner == "lucien"
      error_message = "lab.json owner must be lucien."
    }
    precondition {
      condition     = can(regex("^\\d{4}-\\d{2}-\\d{2}$", local.lab.ttl)) && can(formatdate("YYYY-MM-DD", "${local.lab.ttl}T00:00:00Z"))
      error_message = "lab.json ttl must be a YYYY-MM-DD date (the lab's last day, UTC)."
    }
    precondition {
      # Labs are short-lived: at most 14 days from creation (tools/lab_meta.py enforces the same in CI).
      condition = (
        timecmp("${local.lab.ttl}T00:00:00Z", "${local.lab.createdAt}T00:00:00Z") >= 0 &&
        timecmp("${local.lab.ttl}T00:00:00Z", timeadd("${local.lab.createdAt}T00:00:00Z", "336h")) <= 0
      )
      error_message = "lab.json ttl must be between createdAt and 14 days after it."
    }
  }
}

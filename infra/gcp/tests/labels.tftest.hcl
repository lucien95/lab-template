# Runs with a mock provider: no credentials, no API calls.
mock_provider "google" {}

variables {
  gcp_project_id = "cwl-sandbox-0000"
  gcp_region     = "europe-west2"
}

run "every_resource_is_labelled_lab_owner_ttl" {
  command = plan

  assert {
    condition     = join(",", sort(keys(output.common_labels))) == "lab,owner,ttl"
    error_message = "default_labels must be exactly lab, owner and ttl."
  }
  assert {
    condition     = output.common_labels.owner == "lucien"
    error_message = "owner label must be lucien."
  }
  assert {
    condition     = alltrue([for v in values(output.common_labels) : can(regex("^[a-z0-9_-]{1,63}$", v))])
    error_message = "GCP label values must be lowercase letters, digits, dashes or underscores."
  }
}

run "an_invalid_project_id_is_rejected" {
  command = plan

  variables {
    gcp_project_id = "Not A Project"
  }

  expect_failures = [var.gcp_project_id]
}

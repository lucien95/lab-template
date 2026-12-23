# Runs with a mock provider: no credentials, no API calls.
mock_provider "aws" {}

variables {
  aws_account_id = "111111111111"
  aws_region     = "eu-west-1"
}

run "every_resource_is_tagged_lab_owner_ttl" {
  command = plan

  assert {
    condition     = join(",", sort(keys(output.common_tags))) == "lab,owner,ttl"
    error_message = "default_tags must be exactly lab, owner and ttl."
  }
  assert {
    condition     = output.common_tags.owner == "lucien"
    error_message = "owner tag must be lucien."
  }
  assert {
    condition     = can(regex("^\\d{4}-\\d{2}-\\d{2}$", output.common_tags.ttl))
    error_message = "ttl tag must be a YYYY-MM-DD date."
  }
  assert {
    condition     = jsondecode(aws_resourcegroups_group.lab.resource_query[0].query).TagFilters[0].Values[0] == output.common_tags.lab
    error_message = "The resource group must select this lab's tag."
  }
}

run "a_non_sandbox_account_id_is_rejected" {
  command = plan

  variables {
    aws_account_id = "not-an-account"
  }

  expect_failures = [var.aws_account_id]
}

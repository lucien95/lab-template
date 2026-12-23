provider "aws" {
  region = var.aws_region

  # Rule 1: sandbox account only. Any other account fails before a single API call is made.
  allowed_account_ids = [var.aws_account_id]

  default_tags {
    tags = local.common_tags
  }
}

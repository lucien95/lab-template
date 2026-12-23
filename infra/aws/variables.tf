variable "aws_account_id" {
  description = "Sandbox account ID (LAB-SETTINGS.md aws_account_id)."
  type        = string

  validation {
    condition     = can(regex("^\\d{12}$", var.aws_account_id))
    error_message = "aws_account_id must be a 12-digit AWS account ID."
  }
}

variable "aws_region" {
  description = "Sandbox region (LAB-SETTINGS.md aws_region)."
  type        = string
}

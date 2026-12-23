variable "gcp_project_id" {
  description = "Sandbox project ID (LAB-SETTINGS.md gcp_project_id)."
  type        = string

  validation {
    condition     = can(regex("^[a-z][a-z0-9-]{4,28}[a-z0-9]$", var.gcp_project_id))
    error_message = "gcp_project_id must be a valid GCP project ID."
  }
}

variable "gcp_region" {
  description = "Sandbox region (LAB-SETTINGS.md gcp_region)."
  type        = string
}

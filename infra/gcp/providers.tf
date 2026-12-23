provider "google" {
  # Rule 1: sandbox project only. The plan/apply/destroy service accounts hold roles in this
  # project and nowhere else (lab-bootstrap).
  project = var.gcp_project_id
  region  = var.gcp_region

  default_labels = local.common_tags
}

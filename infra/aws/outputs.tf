output "common_tags" {
  description = "Tags applied to every resource through default_tags."
  value       = local.common_tags
}

output "resource_group" {
  description = "Resource group listing everything tagged with this lab."
  value       = aws_resourcegroups_group.lab.name
}

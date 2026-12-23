# Lab resources go here. Keep them in the sandbox account and let default_tags label them.

# A resource group of everything tagged lab=<slug>: free, and a quick view of what the lab owns
# (tools/verify_teardown.sh checks the same tag after destroy).
resource "aws_resourcegroups_group" "lab" {
  name        = "lab-${local.lab.slug}"
  description = "Everything tagged lab=${local.lab.slug}"

  resource_query {
    query = jsonencode({
      ResourceTypeFilters = ["AWS::AllSupported"]
      TagFilters          = [{ Key = "lab", Values = [local.lab.slug] }]
    })
  }
}

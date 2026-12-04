resource "random_string" "suffix" {
  length  = 4
  lower   = true
  upper   = false
  numeric = true
  special = false
}

data "azuread_client_config" "current" {}

locals {
  suffix            = random_string.suffix.result
  subscription_path = "/subscriptions/${var.subscription_id}"
  deployer_oid      = data.azuread_client_config.current.object_id

  tags = {
    project = "mcp-architecture-lab"
    managed = "terraform"
    layer   = "foundation"
  }

  role_ids = {
    acr_pull                   = "${local.subscription_path}/providers/Microsoft.Authorization/roleDefinitions/7f951dda-4ed3-4680-a7ca-43fe172d538d"
    foundry_user               = "${local.subscription_path}/providers/Microsoft.Authorization/roleDefinitions/53ca6127-db72-4b80-b1b0-d745d6d5456d"
    sandbox_group_data_owner   = "${local.subscription_path}/providers/Microsoft.Authorization/roleDefinitions/c24cf47c-5077-412d-a19c-45202126392c"
    connector_ns_contributor   = "${local.subscription_path}/providers/Microsoft.Authorization/roleDefinitions/e7560e73-ee25-4ed7-94f9-666cca24b501"
    ai_gateway_tools_user      = "${local.subscription_path}/providers/Microsoft.Authorization/roleDefinitions/dce03f8d-857f-4e40-a90d-67770fa6ecd2"
  }
}

resource "azapi_resource" "ai_gateway" {
  type      = "Microsoft.ApiManagement/aigateways@2026-11-01"
  name      = "${var.prefix}-aigw-${local.suffix}"
  parent_id = azapi_resource.rg.id
  location  = var.location
  tags      = local.tags

  identity {
    type         = "SystemAssigned, UserAssigned"
    identity_ids = [azapi_resource.uami["aigw"].id]
  }

  body = {
    properties = {
      publicNetworkAccess = "Enabled"
      backend = {
        subnet = {
          id = azapi_resource.subnet_aigw.id
        }
      }
    }
  }

  response_export_values = [
    "identity.principalId",
    "properties.frontend.defaultHostname",
    "properties.provisioningState",
  ]
  schema_validation_enabled = false

  depends_on = [azapi_resource.subnet_aigw]
}

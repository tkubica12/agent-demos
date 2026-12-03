locals {
  reuse_connector_namespace = var.existing_connector_namespace_id != ""
}

data "azapi_resource" "existing_connector_namespace" {
  count                  = local.reuse_connector_namespace ? 1 : 0
  type                   = "Microsoft.Web/connectorGateways@2026-05-01-preview"
  resource_id            = var.existing_connector_namespace_id
  response_export_values = ["identity.principalId", "properties.connectorGatewayId", "properties.provisioningState"]
}

resource "azapi_resource" "connector_namespace" {
  count     = local.reuse_connector_namespace ? 0 : 1
  type      = "Microsoft.Web/connectorGateways@2026-05-01-preview"
  name      = "${var.prefix}-conn-${local.suffix}"
  parent_id = azapi_resource.rg.id
  location  = var.location
  tags      = local.tags

  identity {
    type         = "SystemAssigned, UserAssigned"
    identity_ids = [azapi_resource.uami["acrpull"].id]
  }

  body = {
    properties = {}
  }

  response_export_values    = ["identity.principalId", "properties.connectorGatewayId", "properties.provisioningState"]
  schema_validation_enabled = false
}

locals {
  connector_namespace_id = local.reuse_connector_namespace ? data.azapi_resource.existing_connector_namespace[0].id : azapi_resource.connector_namespace[0].id
  connector_namespace_name = local.reuse_connector_namespace ? data.azapi_resource.existing_connector_namespace[0].name : azapi_resource.connector_namespace[0].name
  connector_namespace_gateway_id = local.reuse_connector_namespace ? try(data.azapi_resource.existing_connector_namespace[0].output.properties.connectorGatewayId, "") : try(azapi_resource.connector_namespace[0].output.properties.connectorGatewayId, "")
  connector_namespace_principal_id = local.reuse_connector_namespace ? try(data.azapi_resource.existing_connector_namespace[0].output.identity.principalId, "") : try(azapi_resource.connector_namespace[0].output.identity.principalId, "")
}

resource "azapi_resource" "connector_ns_deployer" {
  count     = local.reuse_connector_namespace ? 0 : 1
  type      = "Microsoft.Authorization/roleAssignments@2022-04-01"
  name      = uuidv5("url", "${local.connector_namespace_id}/${local.deployer_oid}/contrib")
  parent_id = local.connector_namespace_id

  body = {
    properties = {
      principalId      = local.deployer_oid
      principalType    = "User"
      roleDefinitionId = local.role_ids.connector_ns_contributor
    }
  }
}

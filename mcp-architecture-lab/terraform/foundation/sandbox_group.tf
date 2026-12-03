resource "azapi_resource" "sandbox_group" {
  type      = "Microsoft.App/sandboxGroups@2026-02-01-preview"
  name      = "${var.prefix}-sbg-${local.suffix}"
  parent_id = azapi_resource.rg.id
  location  = var.location
  tags      = local.tags

  identity {
    type = "SystemAssigned, UserAssigned"
    identity_ids = [
      azapi_resource.uami["readonly"].id,
      azapi_resource.uami["operator"].id,
    ]
  }

  body = {
    properties = {}
  }

  response_export_values = [
    "identity.principalId",
    "properties.managementEndpoint",
    "properties.defaultDomain",
  ]
  schema_validation_enabled = false
}

resource "azapi_resource" "sandbox_vnet_connection" {
  type      = "Microsoft.App/sandboxGroups/vnetConnections@2026-02-01-preview"
  name      = "${var.prefix}-vnet"
  parent_id = azapi_resource.sandbox_group.id
  location  = var.location

  body = {
    properties = {
      subnetId = lower(azapi_resource.subnet_sandbox.id)
    }
  }

  schema_validation_enabled = false
  locks                     = [azapi_resource.subnet_sandbox.id]
  retry = {
    error_message_regex = ["ServiceAssociationLinkLease"]
    interval_seconds    = 10
  }
}

resource "azapi_resource" "sandbox_group_deployer_owner" {
  type      = "Microsoft.Authorization/roleAssignments@2022-04-01"
  name      = uuidv5("url", "${azapi_resource.sandbox_group.id}/${local.deployer_oid}/data-owner")
  parent_id = azapi_resource.sandbox_group.id

  body = {
    properties = {
      principalId      = local.deployer_oid
      principalType    = "User"
      roleDefinitionId = local.role_ids.sandbox_group_data_owner
    }
  }
}

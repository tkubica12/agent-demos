resource "azapi_resource" "foundry" {
  type      = "Microsoft.CognitiveServices/accounts@2025-06-01"
  name      = "${var.prefix}-ai-${local.suffix}"
  parent_id = azapi_resource.rg.id
  location  = var.location
  tags      = local.tags

  identity {
    type = "SystemAssigned"
  }

  body = {
    kind = "AIServices"
    sku = {
      name = "S0"
    }
    properties = {
      allowProjectManagement        = true
      customSubDomainName           = "${var.prefix}-ai-${local.suffix}"
      disableLocalAuth              = true
      dynamicThrottlingEnabled      = false
      publicNetworkAccess           = "Enabled"
      restrictOutboundNetworkAccess = false
    }
  }

  response_export_values = ["properties.endpoint", "identity.principalId"]
}

resource "azapi_resource" "foundry_project" {
  type      = "Microsoft.CognitiveServices/accounts/projects@2025-06-01"
  name      = "${var.prefix}-project"
  parent_id = azapi_resource.foundry.id
  location  = var.location
  tags      = local.tags

  identity {
    type = "SystemAssigned"
  }

  body = {
    properties = {
      displayName = "MCP Architecture Lab"
      description = "Foundry Toolbox evaluation project for MCP Architecture Lab."
    }
  }

  response_export_values = ["identity.principalId"]
}

resource "azapi_resource" "foundry_user_deployer" {
  type      = "Microsoft.Authorization/roleAssignments@2022-04-01"
  name      = uuidv5("url", "${azapi_resource.foundry.id}/${local.deployer_oid}/foundry-user")
  parent_id = azapi_resource.foundry.id

  body = {
    properties = {
      principalId      = local.deployer_oid
      principalType    = "User"
      roleDefinitionId = local.role_ids.foundry_user
    }
  }
}

resource "azapi_resource" "foundry_user_uamis" {
  for_each  = toset(["readonly", "operator", "aigw"])
  type      = "Microsoft.Authorization/roleAssignments@2022-04-01"
  name      = uuidv5("url", "${azapi_resource.foundry.id}/${each.key}/foundry-user")
  parent_id = azapi_resource.foundry.id

  body = {
    properties = {
      principalId      = azapi_resource.uami[each.key].output.properties.principalId
      principalType    = "ServicePrincipal"
      roleDefinitionId = local.role_ids.foundry_user
    }
  }
}

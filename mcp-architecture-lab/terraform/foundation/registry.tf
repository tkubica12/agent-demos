resource "azapi_resource" "acr" {
  type      = "Microsoft.ContainerRegistry/registries@2023-07-01"
  name      = "${var.prefix}acr${local.suffix}"
  parent_id = azapi_resource.rg.id
  location  = var.location
  tags      = local.tags

  body = {
    sku = {
      name = "Standard"
    }
    properties = {
      adminUserEnabled     = false
      anonymousPullEnabled = true
      publicNetworkAccess  = "Enabled"
    }
  }

  response_export_values    = ["properties.loginServer"]
  schema_validation_enabled = false
}

resource "azapi_resource" "acr_pull_uami" {
  type      = "Microsoft.Authorization/roleAssignments@2022-04-01"
  name      = uuidv5("url", "${azapi_resource.acr.id}/${azapi_resource.uami["acrpull"].id}/acrpull")
  parent_id = azapi_resource.acr.id

  body = {
    properties = {
      principalId      = azapi_resource.uami["acrpull"].output.properties.principalId
      principalType    = "ServicePrincipal"
      roleDefinitionId = local.role_ids.acr_pull
    }
  }
}

resource "azapi_resource" "acr_pull_connector_ns" {
  count     = local.connector_namespace_principal_id != "" ? 1 : 0
  type      = "Microsoft.Authorization/roleAssignments@2022-04-01"
  name      = uuidv5("url", "${azapi_resource.acr.id}/${local.connector_namespace_id}/acrpull")
  parent_id = azapi_resource.acr.id

  body = {
    properties = {
      principalId      = local.connector_namespace_principal_id
      principalType    = "ServicePrincipal"
      roleDefinitionId = local.role_ids.acr_pull
    }
  }
}

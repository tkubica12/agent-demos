output "suffix" {
  value = local.suffix
}

output "subscription_id" {
  value = var.subscription_id
}

output "tenant_id" {
  value = var.tenant_id
}

output "location" {
  value = var.location
}

output "resource_group_name" {
  value = azapi_resource.rg.name
}

output "resource_group_id" {
  value = azapi_resource.rg.id
}

output "deployer_oid" {
  value = local.deployer_oid
}

output "vnet_id" {
  value = azapi_resource.vnet.id
}

output "private_aca_env_id" {
  value = azapi_resource.private_aca_env.id
}

output "private_aca_env_domain" {
  value = azapi_resource.private_aca_env.output.properties.defaultDomain
}

output "public_aca_env_id" {
  value = azapi_resource.public_aca_env.id
}

output "public_aca_env_domain" {
  value = azapi_resource.public_aca_env.output.properties.defaultDomain
}

output "acr_id" {
  value = azapi_resource.acr.id
}

output "acr_name" {
  value = azapi_resource.acr.name
}

output "acr_login_server" {
  value = azapi_resource.acr.output.properties.loginServer
}

output "uamis" {
  value = {
    for role, res in azapi_resource.uami : role => {
      id           = res.id
      name         = res.name
      client_id    = res.output.properties.clientId
      principal_id = res.output.properties.principalId
    }
  }
}

output "mcp_backend_app" {
  value = {
    client_id      = azuread_application.mcp_backend.client_id
    object_id      = azuread_application.mcp_backend.object_id
    identifier_uri = "api://${azuread_application.mcp_backend.client_id}"
    scope          = "api://${azuread_application.mcp_backend.client_id}/user_impersonation"
  }
}

output "token_exchange_app" {
  value = {
    client_id      = azuread_application.token_exchange.client_id
    object_id      = azuread_application.token_exchange.object_id
    identifier_uri = "api://${azuread_application.token_exchange.client_id}"
  }
}

output "foundry" {
  value = {
    account_id       = azapi_resource.foundry.id
    account_name     = azapi_resource.foundry.name
    project_name     = azapi_resource.foundry_project.name
    project_id       = azapi_resource.foundry_project.id
    project_endpoint = "https://${azapi_resource.foundry.name}.services.ai.azure.com/api/projects/${azapi_resource.foundry_project.name}"
    host             = "${azapi_resource.foundry.name}.services.ai.azure.com"
  }
}

output "connector_namespace" {
  value = {
    id           = local.connector_namespace_id
    name         = local.connector_namespace_name
    gateway_id   = local.connector_namespace_gateway_id
    principal_id = local.connector_namespace_principal_id
    reused       = local.reuse_connector_namespace
  }
}

output "ai_gateway" {
  value = {
    id               = azapi_resource.ai_gateway.id
    name             = azapi_resource.ai_gateway.name
    default_hostname = try(azapi_resource.ai_gateway.output.properties.frontend.defaultHostname, "")
    runtime_url      = "https://${try(azapi_resource.ai_gateway.output.properties.frontend.defaultHostname, "")}"
    principal_id     = try(azapi_resource.ai_gateway.output.identity.principalId, "")
  }
}

output "sandbox_group" {
  value = {
    id                  = azapi_resource.sandbox_group.id
    name                = azapi_resource.sandbox_group.name
    vnet_connection     = azapi_resource.sandbox_vnet_connection.name
    management_endpoint = try(azapi_resource.sandbox_group.output.properties.managementEndpoint, "")
  }
}

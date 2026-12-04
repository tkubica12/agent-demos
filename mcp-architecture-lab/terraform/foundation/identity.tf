locals {
  uami_roles = toset([
    "readonly",
    "operator",
    "aigw",
    "webhook",
    "acrpull",
  ])

  ai_gateway_app_id = "18550318-e177-4205-a743-6816d6fcdc3f"
  backend_scope_id  = uuidv5("url", "${var.tenant_id}/${var.prefix}-${local.suffix}-mcp-backend/user_impersonation")
  backend_role_id   = uuidv5("url", "${var.tenant_id}/${var.prefix}-${local.suffix}-mcp-backend/Tickets.ReadWrite")
  exchange_scope_id = uuidv5("url", "${var.tenant_id}/${var.prefix}-${local.suffix}-token-exchange/FederationApp.Access")
}

resource "azapi_resource" "uami" {
  for_each  = local.uami_roles
  type      = "Microsoft.ManagedIdentity/userAssignedIdentities@2023-01-31"
  name      = "id-${var.prefix}-${each.key}-${local.suffix}"
  parent_id = azapi_resource.rg.id
  location  = var.location
  tags      = merge(local.tags, { role = each.key })

  response_export_values = ["properties.clientId", "properties.principalId"]
}

data "azuread_service_principal" "ai_gateway" {
  client_id = local.ai_gateway_app_id
}

resource "azuread_application" "mcp_backend" {
  display_name     = "${var.prefix}-${local.suffix}-mcp-backend"
  sign_in_audience = "AzureADMyOrg"
  owners           = [local.deployer_oid]

  api {
    requested_access_token_version = 2

    oauth2_permission_scope {
      id                         = local.backend_scope_id
      value                      = "user_impersonation"
      type                       = "User"
      enabled                    = true
      admin_consent_display_name = "Call MCP Architecture Lab backends as the signed-in user"
      admin_consent_description  = "Allows delegated user calls to MCP Architecture Lab backends."
      user_consent_display_name  = "Call MCP Architecture Lab backends as you"
      user_consent_description   = "Allows calling MCP Architecture Lab backends on your behalf."
    }
  }

  app_role {
    allowed_member_types = ["Application"]
    description          = "Allows managed identities and service principals to invoke MCP lab tools."
    display_name         = "Tickets ReadWrite"
    enabled              = true
    id                   = local.backend_role_id
    value                = "Tickets.ReadWrite"
  }

  lifecycle {
    ignore_changes = [identifier_uris]
  }
}

resource "azuread_application_identifier_uri" "mcp_backend" {
  application_id = azuread_application.mcp_backend.id
  identifier_uri = "api://${azuread_application.mcp_backend.client_id}"
}

resource "azuread_service_principal" "mcp_backend" {
  client_id = azuread_application.mcp_backend.client_id
  owners    = [local.deployer_oid]
}

resource "azuread_application" "token_exchange" {
  display_name     = "${var.prefix}-${local.suffix}-token-exchange"
  sign_in_audience = "AzureADMyOrg"
  owners           = [local.deployer_oid]

  api {
    requested_access_token_version = 2

    oauth2_permission_scope {
      id                         = local.exchange_scope_id
      value                      = "FederationApp.Access"
      type                       = "User"
      enabled                    = true
      admin_consent_display_name = "Exchange user tokens through Azure AI Gateway"
      admin_consent_description  = "Allows Azure AI Gateway to exchange the signed-in user's token for MCP lab backends."
      user_consent_display_name  = "Let Azure AI Gateway act on your behalf"
      user_consent_description   = "Allows Azure AI Gateway to call MCP lab backends on your behalf."
    }
  }

  required_resource_access {
    resource_app_id = azuread_application.mcp_backend.client_id

    resource_access {
      id   = local.backend_scope_id
      type = "Scope"
    }
  }

  lifecycle {
    ignore_changes = [identifier_uris]
  }
}

resource "azuread_application_identifier_uri" "token_exchange" {
  application_id = azuread_application.token_exchange.id
  identifier_uri = "api://${azuread_application.token_exchange.client_id}"
}

resource "azuread_service_principal" "token_exchange" {
  client_id = azuread_application.token_exchange.client_id
  owners    = [local.deployer_oid]
}

resource "azuread_application_federated_identity_credential" "aigw_obo" {
  application_id = azuread_application.token_exchange.id
  display_name   = "ai-gateway-uami"
  description    = "Azure AI Gateway user-assigned managed identity for OBO token exchange"
  audiences      = ["api://AzureADTokenExchange"]
  issuer         = "https://login.microsoftonline.com/${var.tenant_id}/v2.0"
  subject        = azapi_resource.uami["aigw"].output.properties.principalId
}

resource "time_sleep" "entra_replication" {
  create_duration = "30s"

  depends_on = [
    azuread_service_principal.mcp_backend,
    azuread_service_principal.token_exchange,
  ]
}

resource "azuread_application_pre_authorized" "ai_gateway" {
  application_id       = azuread_application.token_exchange.id
  authorized_client_id = data.azuread_service_principal.ai_gateway.client_id
  permission_ids       = [local.exchange_scope_id]

  depends_on = [time_sleep.entra_replication]
}

resource "azuread_service_principal_delegated_permission_grant" "token_exchange_to_backend" {
  service_principal_object_id          = azuread_service_principal.token_exchange.object_id
  resource_service_principal_object_id = azuread_service_principal.mcp_backend.object_id
  claim_values                         = ["user_impersonation"]

  depends_on = [time_sleep.entra_replication]
}

# Pre-authorize Azure CLI (04b07795-8ddb-461a-bbee-02f9e1bf7b46) on mcp_backend for direct user OBO testing
resource "azuread_application_pre_authorized" "az_cli_backend" {
  application_id       = azuread_application.mcp_backend.id
  authorized_client_id = "04b07795-8ddb-461a-bbee-02f9e1bf7b46"
  permission_ids       = [local.backend_scope_id]

  depends_on = [time_sleep.entra_replication]
}

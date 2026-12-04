resource "azapi_resource" "b1_private_mcp" {
  type      = "Microsoft.App/containerApps@2025-10-02-preview"
  name      = "ca-mcplab-b1-priv-${local.suffix}"
  parent_id = local.f.resource_group_id
  location  = local.f.location
  tags      = merge(local.tags, { backend = "b1-private-vnet" })

  identity {
    type         = "UserAssigned"
    identity_ids = [local.f.uamis.acrpull.id]
  }

  body = {
    properties = {
      environmentId = local.f.private_aca_env_id
      configuration = {
        activeRevisionsMode = "Single"
        ingress = {
          external   = true
          targetPort = 8000
          transport  = "http"
        }
        registries = [
          {
            server   = local.f.acr_login_server
            identity = local.f.uamis.acrpull.id
          }
        ]
      }
      template = {
        containers = [
          {
            name  = "mcp-server"
            image = local.mcp_image
            env = [
              { name = "MCP_SERVER_LABEL", value = "b1-private-vnet" },
              { name = "MCP_AUTH_MODE", value = "entra" },
              { name = "AZURE_TENANT_ID", value = local.f.tenant_id },
              { name = "BACKEND_CLIENT_ID", value = local.f.mcp_backend_app.client_id },
            ]
            resources = {
              cpu    = 0.5
              memory = "1Gi"
            }
            probes = [
              {
                type = "Readiness"
                httpGet = {
                  path = "/healthz"
                  port = 8000
                }
                initialDelaySeconds = 3
                periodSeconds       = 10
              }
            ]
          }
        ]
        scale = {
          minReplicas = 1
          maxReplicas = 2
        }
      }
    }
  }

  response_export_values    = ["properties.configuration.ingress.fqdn"]
  schema_validation_enabled = false
}

resource "azapi_resource" "b2_public_mcp" {
  type      = "Microsoft.App/containerApps@2025-10-02-preview"
  name      = "ca-mcplab-b2-pub-${local.suffix}"
  parent_id = local.f.resource_group_id
  location  = local.f.location
  tags      = merge(local.tags, { backend = "b2-public-express" })

  identity {
    type         = "UserAssigned"
    identity_ids = [local.f.uamis.acrpull.id]
  }

  body = {
    properties = {
      environmentId = local.f.public_aca_env_id
      configuration = {
        activeRevisionsMode = "Single"
        ingress = {
          external   = true
          targetPort = 8000
          transport  = "http"
        }
        registries = [
          {
            server   = local.f.acr_login_server
            identity = local.f.uamis.acrpull.id
          }
        ]
      }
      template = {
        containers = [
          {
            name  = "mcp-server"
            image = local.mcp_image
            env = [
              { name = "MCP_SERVER_LABEL", value = "b2-public-express" },
              { name = "MCP_AUTH_MODE", value = "entra" },
              { name = "AZURE_TENANT_ID", value = local.f.tenant_id },
              { name = "BACKEND_CLIENT_ID", value = local.f.mcp_backend_app.client_id },
            ]
            resources = {
              cpu    = 0.5
              memory = "1Gi"
            }
            probes = [
              {
                type = "Readiness"
                httpGet = {
                  path = "/healthz"
                  port = 8000
                }
                initialDelaySeconds = 3
                periodSeconds       = 10
              }
            ]
          }
        ]
        scale = {
          minReplicas = 1
          maxReplicas = 2
        }
      }
    }
  }

  response_export_values    = ["properties.configuration.ingress.fqdn"]
  schema_validation_enabled = false
}

resource "azapi_resource" "egress_webhook" {
  type      = "Microsoft.App/containerApps@2025-10-02-preview"
  name      = "ca-mcplab-hook-${local.suffix}"
  parent_id = local.f.resource_group_id
  location  = local.f.location
  tags      = merge(local.tags, { component = "egress-webhook" })

  identity {
    type = "UserAssigned"
    identity_ids = [
      local.f.uamis.acrpull.id,
      local.f.uamis.webhook.id,
    ]
  }

  body = {
    properties = {
      environmentId = local.f.public_aca_env_id
      configuration = {
        activeRevisionsMode = "Single"
        ingress = {
          external   = true
          targetPort = 8000
          transport  = "http"
        }
        registries = [
          {
            server   = local.f.acr_login_server
            identity = local.f.uamis.acrpull.id
          }
        ]
      }
      template = {
        containers = [
          {
            name  = "egress-webhook"
            image = local.webhook_image
            env = [
              { name = "AZURE_TENANT_ID", value = local.f.tenant_id },
              { name = "HOOK_UAMI_CLIENT_ID", value = local.f.uamis.webhook.client_id },
              { name = "HOOK_TARGET_SCOPE", value = "${local.f.mcp_backend_app.identifier_uri}/.default" },
              { name = "HOOK_CACHE_TTL_SECONDS", value = "60" },
              { name = "AGENT_BLUEPRINT_CLIENT_ID", value = var.agent_blueprint_client_id },
              { name = "AGENT_IDENTITY_CLIENT_ID", value = var.agent_identity_client_id },
            ]
            resources = {
              cpu    = 0.5
              memory = "1Gi"
            }
            probes = [
              {
                type = "Readiness"
                httpGet = {
                  path = "/healthz"
                  port = 8000
                }
                initialDelaySeconds = 3
                periodSeconds       = 10
              }
            ]
          }
        ]
        scale = {
          minReplicas = 1
          maxReplicas = 2
        }
      }
    }
  }

  response_export_values    = ["properties.configuration.ingress.fqdn"]
  schema_validation_enabled = false
}

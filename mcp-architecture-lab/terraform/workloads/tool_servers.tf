locals {
  b1_url = "https://${azapi_resource.b1_private_mcp.output.properties.configuration.ingress.fqdn}/mcp"
  b2_url = "https://${azapi_resource.b2_public_mcp.output.properties.configuration.ingress.fqdn}/mcp"

  federated_base_endpoints = concat(
    [
      {
        id        = "b1-private"
        namespace = "b1"
        kind      = "mcp"
        mode      = "failClosed"
        mcp = {
          endpoint  = { url = local.b1_url }
          transport = "streamableHttp"
        }
        authentication = {
          managedIdentity = {
            clientId = local.f.uamis.aigw.client_id
            resource = local.f.mcp_backend_app.identifier_uri
          }
        }
      },
      {
        id        = "b2-public"
        namespace = "b2"
        kind      = "mcp"
        mode      = "failClosed"
        mcp = {
          endpoint  = { url = local.b2_url }
          transport = "streamableHttp"
        }
        authentication = {
          managedIdentity = {
            clientId = local.f.uamis.aigw.client_id
            resource = local.f.mcp_backend_app.identifier_uri
          }
        }
      },
      {
        id        = "ms-learn"
        namespace = "learn"
        kind      = "mcp"
        mode      = "failOpen"
        mcp = {
          endpoint  = { url = "https://learn.microsoft.com/api/mcp" }
          transport = "streamableHttp"
        }
      },
    ],
    var.b3_hosted_mcp_url != "" ? [
      {
        id        = "b3-hosted"
        namespace = "b3"
        kind      = "mcp"
        mode      = "failOpen"
        mcp = {
          endpoint  = { url = var.b3_hosted_mcp_url }
          transport = "streamableHttp"
        }
        authentication = {
          managedIdentity = {
            clientId = local.f.uamis.aigw.client_id
            resource = "https://apihub.azure.com"
          }
        }
      }
    ] : []
  )

  readonly_allow_list = concat(
    [
      "b1_whoami",
      "b1_list_tickets",
      "b1_get_ticket",
      "b2_whoami",
      "b2_list_tickets",
      "b2_get_ticket",
      "learn_microsoft_docs_search",
    ],
    var.b3_hosted_mcp_url != "" ? ["b3_whoami", "b3_list_tickets", "b3_get_ticket"] : []
  )

  operator_allow_list = concat(
    [
      "b1_whoami",
      "b1_list_tickets",
      "b1_get_ticket",
      "b1_create_ticket",
      "b2_whoami",
      "b2_list_tickets",
      "b2_get_ticket",
      "b2_create_ticket",
      "learn_microsoft_docs_search",
    ],
    var.b3_hosted_mcp_url != "" ? ["b3_whoami", "b3_list_tickets", "b3_get_ticket", "b3_create_ticket"] : []
  )
}

resource "azapi_resource" "ts_readonly" {
  type      = "Microsoft.ApiManagement/aigateways/workspaces/toolServers@2026-11-01"
  name      = "mcplab-readonly"
  parent_id = "${local.f.ai_gateway.id}/workspaces/default"

  body = {
    properties = {
      displayName    = "MCP Lab Read-Only Federated"
      description    = "Read-only federated MCP combining private VNet B1, public B2, optional hosted B3, and MS Learn."
      toolServerType = "mcp"
      accessState    = "active"
      allowList      = local.readonly_allow_list
      blockList      = ["b1_create_ticket", "b2_create_ticket", "b3_create_ticket"]
      endpoints      = local.federated_base_endpoints
      policies       = []
    }
  }

  schema_validation_enabled = false
}

resource "azapi_resource" "ts_operator" {
  type      = "Microsoft.ApiManagement/aigateways/workspaces/toolServers@2026-11-01"
  name      = "mcplab-operator"
  parent_id = "${local.f.ai_gateway.id}/workspaces/default"

  body = {
    properties = {
      displayName    = "MCP Lab Operator Federated"
      description    = "Read/write operator federated MCP combining private VNet B1, public B2, optional hosted B3, and MS Learn."
      toolServerType = "mcp"
      accessState    = "active"
      allowList      = local.operator_allow_list
      blockList      = []
      endpoints      = local.federated_base_endpoints
      policies       = []
    }
  }

  schema_validation_enabled = false
}

resource "azapi_resource" "ts_obo" {
  type      = "Microsoft.ApiManagement/aigateways/workspaces/toolServers@2026-11-01"
  name      = "mcplab-obo"
  parent_id = "${local.f.ai_gateway.id}/workspaces/default"

  body = {
    properties = {
      displayName    = "MCP Lab Delegated OBO"
      description    = "Entra On-Behalf-Of (OBO) federated MCP forwarding real signed-in user identity to B1 (VNet) and B2 (public)."
      toolServerType = "mcp"
      accessState    = "active"
      versions       = ["2025-11-25", "2025-06-18", "2025-03-26"]
      endpoints = [
        {
          id        = "b1-obo"
          namespace = "b1obo"
          kind      = "mcp"
          mode      = "failClosed"
          mcp = {
            endpoint  = { url = local.b1_url }
            transport = "streamableHttp"
          }
          authentication = {
            oauth2 = {
              grantType = "tokenExchange"
              tokenExchange = {
                profile = "entraOnBehalfOf"
                federatedClientApplication = {
                  applicationId = local.f.token_exchange_app.client_id
                  appCredential = {
                    type     = "userAssignedManagedIdentity"
                    clientId = local.f.uamis.aigw.client_id
                  }
                }
                scopes = [local.f.mcp_backend_app.scope]
              }
            }
          }
        },
        {
          id        = "b2-obo"
          namespace = "b2obo"
          kind      = "mcp"
          mode      = "failClosed"
          mcp = {
            endpoint  = { url = local.b2_url }
            transport = "streamableHttp"
          }
          authentication = {
            oauth2 = {
              grantType = "tokenExchange"
              tokenExchange = {
                profile = "entraOnBehalfOf"
                federatedClientApplication = {
                  applicationId = local.f.token_exchange_app.client_id
                  appCredential = {
                    type     = "userAssignedManagedIdentity"
                    clientId = local.f.uamis.aigw.client_id
                  }
                }
                scopes = [local.f.mcp_backend_app.scope]
              }
            }
          }
        },
      ]
      policies = []
    }
  }

  schema_validation_enabled = false
}

resource "azapi_resource" "ts_failopen" {
  type      = "Microsoft.ApiManagement/aigateways/workspaces/toolServers@2026-11-01"
  name      = "mcplab-failopen"
  parent_id = "${local.f.ai_gateway.id}/workspaces/default"

  body = {
    properties = {
      displayName    = "MCP Lab Fail-Open Resilience"
      description    = "Demonstrates AI Gateway partial-availability resilience when an optional backend is unreachable."
      toolServerType = "mcp"
      accessState    = "active"
      endpoints = [
        {
          id        = "b2-healthy"
          namespace = "b2"
          kind      = "mcp"
          mode      = "failClosed"
          mcp = {
            endpoint  = { url = local.b2_url }
            transport = "streamableHttp"
          }
          authentication = {
            managedIdentity = {
              clientId = local.f.uamis.aigw.client_id
              resource = local.f.mcp_backend_app.identifier_uri
            }
          }
        },
        {
          id        = "broken-optional"
          namespace = "broken"
          kind      = "mcp"
          mode      = "failOpen"
          mcp = {
            endpoint  = { url = "https://unreachable-backend.invalid/mcp" }
            transport = "streamableHttp"
          }
        },
      ]
      policies = []
    }
  }

  schema_validation_enabled = false
}

resource "azapi_resource" "ts_hybrid_toolbox" {
  count     = var.s3_foundry_toolbox_url != "" ? 1 : 0
  type      = "Microsoft.ApiManagement/aigateways/workspaces/toolServers@2026-11-01"
  name      = "mcplab-hybrid-toolbox"
  parent_id = "${local.f.ai_gateway.id}/workspaces/default"

  body = {
    properties = {
      displayName    = "MCP Lab Hybrid AI Gateway -> Foundry Toolbox"
      description    = "S5 Hybrid: places Foundry Toolbox (with server-side tool_search) behind AI Gateway governance."
      toolServerType = "mcp"
      accessState    = "active"
      endpoints = [
        {
          id   = "foundry-toolbox"
          kind = "mcp"
          mode = "failClosed"
          mcp = {
            endpoint  = { url = var.s3_foundry_toolbox_url }
            transport = "streamableHttp"
          }
          authentication = {
            managedIdentity = {
              clientId = local.f.uamis.aigw.client_id
              resource = "https://ai.azure.com"
            }
          }
        }
      ]
      policies = []
    }
  }

  schema_validation_enabled = false
}

# Scoped RBAC proving strict role-based isolation between readonly and operator identities.
resource "azapi_resource" "rbac_readonly_on_readonly" {
  type      = "Microsoft.Authorization/roleAssignments@2022-04-01"
  name      = uuidv5("url", "${azapi_resource.ts_readonly.id}/${local.f.uamis.readonly.principal_id}/tools-user")
  parent_id = azapi_resource.ts_readonly.id

  body = {
    properties = {
      principalId      = local.f.uamis.readonly.principal_id
      principalType    = "ServicePrincipal"
      roleDefinitionId = local.ai_gateway_tools_id
    }
  }
}

resource "azapi_resource" "rbac_readonly_on_failopen" {
  type      = "Microsoft.Authorization/roleAssignments@2022-04-01"
  name      = uuidv5("url", "${azapi_resource.ts_failopen.id}/${local.f.uamis.readonly.principal_id}/tools-user")
  parent_id = azapi_resource.ts_failopen.id

  body = {
    properties = {
      principalId      = local.f.uamis.readonly.principal_id
      principalType    = "ServicePrincipal"
      roleDefinitionId = local.ai_gateway_tools_id
    }
  }
}

resource "azapi_resource" "rbac_operator_on_operator" {
  type      = "Microsoft.Authorization/roleAssignments@2022-04-01"
  name      = uuidv5("url", "${azapi_resource.ts_operator.id}/${local.f.uamis.operator.principal_id}/tools-user")
  parent_id = azapi_resource.ts_operator.id

  body = {
    properties = {
      principalId      = local.f.uamis.operator.principal_id
      principalType    = "ServicePrincipal"
      roleDefinitionId = local.ai_gateway_tools_id
    }
  }
}

resource "azapi_resource" "rbac_readonly_on_hybrid" {
  count     = length(azapi_resource.ts_hybrid_toolbox)
  type      = "Microsoft.Authorization/roleAssignments@2022-04-01"
  name      = uuidv5("url", "${azapi_resource.ts_hybrid_toolbox[0].id}/${local.f.uamis.readonly.principal_id}/tools-user")
  parent_id = azapi_resource.ts_hybrid_toolbox[0].id

  body = {
    properties = {
      principalId      = local.f.uamis.readonly.principal_id
      principalType    = "ServicePrincipal"
      roleDefinitionId = local.ai_gateway_tools_id
    }
  }
}

resource "azapi_resource" "rbac_deployer_all" {
  for_each = {
    readonly = azapi_resource.ts_readonly.id
    operator = azapi_resource.ts_operator.id
    obo      = azapi_resource.ts_obo.id
    failopen = azapi_resource.ts_failopen.id
  }
  type      = "Microsoft.Authorization/roleAssignments@2022-04-01"
  name      = uuidv5("url", "${each.value}/${local.f.deployer_oid}/tools-user")
  parent_id = each.value

  body = {
    properties = {
      principalId      = local.f.deployer_oid
      principalType    = "User"
      roleDefinitionId = local.ai_gateway_tools_id
    }
  }
}

resource "azapi_resource" "rbac_deployer_hybrid" {
  count     = length(azapi_resource.ts_hybrid_toolbox)
  type      = "Microsoft.Authorization/roleAssignments@2022-04-01"
  name      = uuidv5("url", "${azapi_resource.ts_hybrid_toolbox[0].id}/${local.f.deployer_oid}/tools-user")
  parent_id = azapi_resource.ts_hybrid_toolbox[0].id

  body = {
    properties = {
      principalId      = local.f.deployer_oid
      principalType    = "User"
      roleDefinitionId = local.ai_gateway_tools_id
    }
  }
}

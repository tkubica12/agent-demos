output "b1_private_mcp_url" {
  value = local.b1_url
}

output "b2_public_mcp_url" {
  value = local.b2_url
}

output "egress_webhook_url" {
  value = "https://${azapi_resource.egress_webhook.output.properties.configuration.ingress.fqdn}/egressWebHook"
}

output "egress_webhook_health_url" {
  value = "https://${azapi_resource.egress_webhook.output.properties.configuration.ingress.fqdn}/healthz"
}

output "aigw_endpoints" {
  value = {
    readonly = "${local.f.ai_gateway.runtime_url}/default/toolservers/mcplab-readonly/mcp"
    operator = "${local.f.ai_gateway.runtime_url}/default/toolservers/mcplab-operator/mcp"
    obo      = "${local.f.ai_gateway.runtime_url}/default/toolservers/mcplab-obo/mcp"
    failopen = "${local.f.ai_gateway.runtime_url}/default/toolservers/mcplab-failopen/mcp"
    hybrid   = var.s3_foundry_toolbox_url != "" ? "${local.f.ai_gateway.runtime_url}/default/toolservers/mcplab-hybrid-toolbox/mcp" : ""
  }
}

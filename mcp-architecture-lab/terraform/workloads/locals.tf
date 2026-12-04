data "terraform_remote_state" "foundation" {
  backend = "local"
  config = {
    path = "../foundation/terraform.tfstate"
  }
}

locals {
  f                   = data.terraform_remote_state.foundation.outputs
  suffix              = local.f.suffix
  mcp_image           = "${local.f.acr_login_server}/mcp-server:${var.image_tag}"
  webhook_image       = "${local.f.acr_login_server}/egress-webhook:${var.image_tag}"
  ai_gateway_tools_id = "/subscriptions/${local.f.subscription_id}/providers/Microsoft.Authorization/roleDefinitions/dce03f8d-857f-4e40-a90d-67770fa6ecd2"

  tags = {
    project = "mcp-architecture-lab"
    managed = "terraform"
    layer   = "workloads"
  }
}

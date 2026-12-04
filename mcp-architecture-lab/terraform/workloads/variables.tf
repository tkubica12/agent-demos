variable "image_tag" {
  type        = string
  description = "Container image tag built in ACR."
  default     = "latest"
}

variable "b3_hosted_mcp_url" {
  type        = string
  description = "Optional B3 Hosted BYO Container MCP endpoint URL in Connector Namespace to federate into AI Gateway."
  default     = ""
}

variable "s3_foundry_toolbox_url" {
  type        = string
  description = "Optional S3 Foundry Toolbox MCP endpoint URL to front behind AI Gateway (S5 Hybrid)."
  default     = ""
}

variable "agent_blueprint_client_id" {
  type        = string
  description = "Optional existing Entra Agent Identity Blueprint client ID for the egress webhook."
  default     = ""
}

variable "agent_identity_client_id" {
  type        = string
  description = "Optional existing Entra Agent Identity client ID for the egress webhook."
  default     = ""
}

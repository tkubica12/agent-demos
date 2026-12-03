variable "subscription_id" {
  type        = string
  description = "Azure subscription ID (tokubica)."
  default     = "673af34d-6b28-41dc-bc7b-f507418045e6"
}

variable "tenant_id" {
  type        = string
  description = "Microsoft Entra tenant ID."
  default     = "6ce4f237-667f-43f5-aafd-cbef954adf97"
}

variable "location" {
  type        = string
  description = "Azure region for all lab resources."
  default     = "swedencentral"
}

variable "resource_group_name" {
  type        = string
  description = "Resource group name for MCP Architecture Lab."
  default     = "rg-mcp-arch-lab"
}

variable "prefix" {
  type        = string
  description = "Short resource naming prefix."
  default     = "mcplab"
}

variable "existing_connector_namespace_id" {
  type        = string
  description = "Optional existing Microsoft.Web/connectorGateways ARM resource ID to reuse when the subscription's 5-namespace quota is already reached."
  default     = "/subscriptions/673af34d-6b28-41dc-bc7b-f507418045e6/resourceGroups/rg-foundry-showcase-si4ons/providers/Microsoft.Web/connectorGateways/fshow-aigw-si4ons"
}

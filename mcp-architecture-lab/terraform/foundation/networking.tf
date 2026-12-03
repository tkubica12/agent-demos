resource "azapi_resource" "rg" {
  type      = "Microsoft.Resources/resourceGroups@2024-03-01"
  name      = var.resource_group_name
  parent_id = local.subscription_path
  location  = var.location
  tags      = local.tags
}

resource "azapi_resource" "vnet" {
  type      = "Microsoft.Network/virtualNetworks@2024-05-01"
  name      = "vnet-${var.prefix}-${local.suffix}"
  parent_id = azapi_resource.rg.id
  location  = var.location
  tags      = local.tags

  body = {
    properties = {
      addressSpace = {
        addressPrefixes = ["10.55.0.0/16"]
      }
    }
  }

  ignore_missing_property = true
}

resource "azapi_resource" "subnet_sandbox" {
  type      = "Microsoft.Network/virtualNetworks/subnets@2024-05-01"
  name      = "snet-sandbox"
  parent_id = azapi_resource.vnet.id

  body = {
    properties = {
      addressPrefix = "10.55.1.0/24"
      delegations = [
        {
          name = "container-apps-sandbox"
          properties = {
            serviceName = "Microsoft.App/environments"
          }
        }
      ]
    }
  }

  locks                   = [azapi_resource.vnet.id]
  ignore_missing_property = true
}

resource "azapi_resource" "subnet_aigw" {
  type      = "Microsoft.Network/virtualNetworks/subnets@2024-05-01"
  name      = "snet-aigw"
  parent_id = azapi_resource.vnet.id

  body = {
    properties = {
      addressPrefix = "10.55.2.0/24"
      delegations = [
        {
          name = "aigw-backend"
          properties = {
            serviceName = "Microsoft.App/environments"
          }
        }
      ]
    }
  }

  locks                   = [azapi_resource.vnet.id]
  ignore_missing_property = true
  depends_on              = [azapi_resource.subnet_sandbox]
}

resource "azapi_resource" "subnet_pe" {
  type      = "Microsoft.Network/virtualNetworks/subnets@2024-05-01"
  name      = "snet-pe"
  parent_id = azapi_resource.vnet.id

  body = {
    properties = {
      addressPrefix                  = "10.55.3.0/24"
      privateEndpointNetworkPolicies = "Disabled"
    }
  }

  locks                   = [azapi_resource.vnet.id]
  ignore_missing_property = true
  depends_on              = [azapi_resource.subnet_aigw]
}

resource "azapi_resource" "private_aca_env" {
  type      = "Microsoft.App/managedEnvironments@2025-10-02-preview"
  name      = "${var.prefix}-priv-${local.suffix}"
  parent_id = azapi_resource.rg.id
  location  = var.location
  tags      = merge(local.tags, { visibility = "private" })

  body = {
    properties = {
      environmentMode     = "Express"
      publicNetworkAccess = "Disabled"
    }
  }

  response_export_values    = ["properties.defaultDomain", "properties.environmentMode", "properties.publicNetworkAccess"]
  schema_validation_enabled = false
}

resource "azapi_resource" "public_aca_env" {
  type      = "Microsoft.App/managedEnvironments@2025-10-02-preview"
  name      = "${var.prefix}-pub-${local.suffix}"
  parent_id = azapi_resource.rg.id
  location  = var.location
  tags      = merge(local.tags, { visibility = "public" })

  body = {
    properties = {
      environmentMode     = "Express"
      publicNetworkAccess = "Enabled"
    }
  }

  response_export_values    = ["properties.defaultDomain", "properties.environmentMode", "properties.publicNetworkAccess"]
  schema_validation_enabled = false
}

resource "azapi_resource" "aca_private_dns_zone" {
  type      = "Microsoft.Network/privateDnsZones@2024-06-01"
  name      = "privatelink.${var.location}.azurecontainerapps.io"
  parent_id = azapi_resource.rg.id
  location  = "global"
  tags      = local.tags

  body = {
    properties = {}
  }
}

resource "azapi_resource" "aca_private_dns_vnet_link" {
  type      = "Microsoft.Network/privateDnsZones/virtualNetworkLinks@2024-06-01"
  name      = "link-${var.prefix}-vnet"
  parent_id = azapi_resource.aca_private_dns_zone.id
  location  = "global"
  tags      = local.tags

  body = {
    properties = {
      registrationEnabled = false
      virtualNetwork = {
        id = azapi_resource.vnet.id
      }
    }
  }
}

resource "azapi_resource" "private_aca_pe" {
  type      = "Microsoft.Network/privateEndpoints@2024-05-01"
  name      = "pe-${var.prefix}-priv-aca-${local.suffix}"
  parent_id = azapi_resource.rg.id
  location  = var.location
  tags      = local.tags

  body = {
    properties = {
      subnet = {
        id = azapi_resource.subnet_pe.id
      }
      privateLinkServiceConnections = [
        {
          name = "private-aca-ingress"
          properties = {
            privateLinkServiceId = azapi_resource.private_aca_env.id
            groupIds             = ["managedEnvironments"]
          }
        }
      ]
    }
  }

  depends_on = [azapi_resource.aca_private_dns_vnet_link]
}

resource "azapi_resource" "private_aca_pe_dns_group" {
  type      = "Microsoft.Network/privateEndpoints/privateDnsZoneGroups@2024-05-01"
  name      = "private-aca-dns"
  parent_id = azapi_resource.private_aca_pe.id

  body = {
    properties = {
      privateDnsZoneConfigs = [
        {
          name = "privatelink-aca"
          properties = {
            privateDnsZoneId = azapi_resource.aca_private_dns_zone.id
          }
        }
      ]
    }
  }
}

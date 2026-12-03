# Private endpoints + private DNS for PaaS dependencies when private_networking = true (prod).
locals {
  private_targets = var.private_networking ? merge(
    {
      kv      = { id = azurerm_key_vault.main.id, sub = "vault", zone = "privatelink.vaultcore.azure.net" }
      blob    = { id = azurerm_storage_account.docs.id, sub = "blob", zone = "privatelink.blob.core.windows.net" }
      acr     = { id = azurerm_container_registry.main.id, sub = "registry", zone = "privatelink.azurecr.io" }
      openai  = { id = azurerm_cognitive_account.openai.id, sub = "account", zone = "privatelink.openai.azure.com" }
      safety  = { id = azurerm_cognitive_account.content_safety.id, sub = "account", zone = "privatelink.cognitiveservices.azure.com" }
    },
    var.event_driver == "servicebus" && var.servicebus_sku == "Premium" ? {
      sb = { id = azurerm_servicebus_namespace.main[0].id, sub = "namespace", zone = "privatelink.servicebus.windows.net" }
    } : {}
  ) : {}
  private_zones = toset(concat([for k, v in local.private_targets : v.zone], ["privatelink.redis.cache.windows.net"]))
}

resource "azurerm_private_dns_zone" "pl" {
  for_each            = local.private_zones
  name                = each.key
  resource_group_name = azurerm_resource_group.main.name
  tags                = local.tags
}

resource "azurerm_private_dns_zone_virtual_network_link" "pl" {
  for_each              = local.private_zones
  name                  = "link-${replace(each.key, ".", "-")}"
  resource_group_name   = azurerm_resource_group.main.name
  private_dns_zone_name = azurerm_private_dns_zone.pl[each.key].name
  virtual_network_id    = azurerm_virtual_network.main.id
}

resource "azurerm_private_endpoint" "pl" {
  for_each            = local.private_targets
  name                = "pe-${each.key}-${local.name}"
  location            = azurerm_resource_group.main.location
  resource_group_name = azurerm_resource_group.main.name
  subnet_id           = azurerm_subnet.private_endpoints.id
  private_service_connection {
    name                           = each.key
    private_connection_resource_id = each.value.id
    subresource_names              = [each.value.sub]
    is_manual_connection           = false
  }
  private_dns_zone_group {
    name                 = "default"
    private_dns_zone_ids = [azurerm_private_dns_zone.pl[each.value.zone].id]
  }
  tags = local.tags
}

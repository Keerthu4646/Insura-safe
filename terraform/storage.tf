resource "azurerm_storage_account" "docs" {
  name                            = "st${local.compact}"
  resource_group_name             = azurerm_resource_group.main.name
  location                        = azurerm_resource_group.main.location
  account_tier                    = "Standard"
  account_replication_type        = var.env == "prod" ? "GZRS" : "ZRS"
  min_tls_version                 = "TLS1_2"
  https_traffic_only_enabled      = true
  allow_nested_items_to_be_public = false
  shared_access_key_enabled       = false # Entra only; services use user-delegation SAS
  public_network_access_enabled   = !var.private_networking
  infrastructure_encryption_enabled = true

  blob_properties {
    versioning_enabled            = true # every generated document is versioned (REQ-DOC-*)
    change_feed_enabled           = true
    last_access_time_enabled      = true
    delete_retention_policy { days = 30 }
    container_delete_retention_policy { days = 30 }
    restore_policy { days = 29 }
  }
  tags = local.tags
}

resource "azurerm_storage_container" "c" {
  for_each              = toset(local.blob_containers)
  name                  = each.key
  storage_account_id    = azurerm_storage_account.docs.id
  container_access_type = "private"
}

# WORM for audit evidence
resource "azurerm_storage_container_immutability_policy" "audit" {
  storage_container_resource_manager_id = azurerm_storage_container.c["audit-files"].id
  immutability_period_in_days           = var.audit_retention_days
  protected_append_writes_all_enabled   = true
  locked                                = var.env == "prod"
}

resource "azurerm_storage_management_policy" "lifecycle" {
  storage_account_id = azurerm_storage_account.docs.id
  rule {
    name    = "tier-old-versions"
    enabled = true
    filters { blob_types = ["blockBlob"] }
    actions {
      version {
        change_tier_to_cool_after_days_since_creation = 30
        change_tier_to_archive_after_days_since_creation = 180
      }
      base_blob { tier_to_cool_after_days_since_modification_greater_than = 90 }
    }
  }
}

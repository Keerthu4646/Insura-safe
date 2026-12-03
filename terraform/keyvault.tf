resource "azurerm_key_vault" "main" {
  name                          = "kv-${local.compact}"
  location                      = azurerm_resource_group.main.location
  resource_group_name           = azurerm_resource_group.main.name
  tenant_id                     = data.azurerm_client_config.current.tenant_id
  sku_name                      = "standard"
  enable_rbac_authorization     = true
  purge_protection_enabled      = true
  soft_delete_retention_days    = 90
  public_network_access_enabled = !var.private_networking
  network_acls {
    default_action = var.private_networking ? "Deny" : "Allow"
    bypass         = "AzureServices"
  }
  tags = local.tags
}

resource "azurerm_role_assignment" "kv_deployer" {
  scope                = azurerm_key_vault.main.id
  role_definition_name = "Key Vault Secrets Officer"
  principal_id         = data.azurerm_client_config.current.object_id
}

# JWT signing key for identity-service (RS256). Rotated by identity-service admin endpoint.
resource "azurerm_key_vault_key" "jwt" {
  name         = "jwt-signing"
  key_vault_id = azurerm_key_vault.main.id
  key_type     = "RSA"
  key_size     = 3072
  key_opts     = ["sign", "verify"]
  rotation_policy {
    automatic { time_before_expiry = "P30D" }
    expire_after         = "P180D"
    notify_before_expiry = "P29D"
  }
  depends_on = [azurerm_role_assignment.kv_deployer]
}

locals {
  pg_host = var.database_engine == "postgres" ? azurerm_postgresql_flexible_server.main[0].fqdn : ""
  # Secrets mounted into pods through the Key Vault CSI SecretProviderClass (see helm/values/*.yaml)
  secrets = merge(
    { for svc, db in local.databases :
      "${trimsuffix(db, "_db")}-database-url" => "postgresql+asyncpg://insurasafe_admin:${random_password.pg_admin.result}@${local.pg_host}:5432/${db}?ssl=require"
    if var.database_engine == "postgres" },
    {
      "redis-url"            = "rediss://:${azurerm_redis_cache.main.primary_access_key}@${azurerm_redis_cache.main.hostname}:6380/0"
      "postgres-admin-password" = random_password.pg_admin.result
      "appinsights-connection-string" = azurerm_application_insights.main.connection_string
      "field-encryption-key"     = random_id.field_key.b64_std
      "payment-webhook-secret"   = random_password.webhook.result
    },
    { for k, v in { "kafka-sasl-connection-string" = one(azurerm_eventhub_namespace_authorization_rule.apps[*].primary_connection_string) } : k => v if v != null }
  )
}

resource "azurerm_key_vault_secret" "s" {
  for_each     = nonsensitive(toset(keys(local.secrets)))
  name         = each.key
  value        = local.secrets[each.key]
  key_vault_id = azurerm_key_vault.main.id
  content_type = "text/plain"
  expiration_date = timeadd(timestamp(), "8760h")
  lifecycle { ignore_changes = [expiration_date] }
  depends_on   = [azurerm_role_assignment.kv_deployer]
}

resource "random_id" "field_key" { byte_length = 32 } # AES-256 key for PII field encryption
resource "random_password" "webhook" {
  length  = 48
  special = false
}

# Set out-of-band (Azure Communication Services SMTP credentials); Terraform creates the slot only.
resource "azurerm_key_vault_secret" "manual" {
  for_each     = toset(["acs-smtp-username", "acs-smtp-password"])
  name         = each.key
  value        = "set-me-in-key-vault"
  key_vault_id = azurerm_key_vault.main.id
  content_type = "text/plain"
  expiration_date = timeadd(timestamp(), "8760h")
  lifecycle { ignore_changes = [value, expiration_date] }
  depends_on   = [azurerm_role_assignment.kv_deployer]
}

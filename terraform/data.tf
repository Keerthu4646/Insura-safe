resource "random_password" "pg_admin" {
  length           = 32
  special          = true
  override_special = "-_"
}

resource "azurerm_postgresql_flexible_server" "main" {
  count                         = var.database_engine == "postgres" ? 1 : 0
  name                          = "psql-${local.name}-${random_string.suffix.result}"
  resource_group_name           = azurerm_resource_group.main.name
  location                      = azurerm_resource_group.main.location
  version                       = "16"
  sku_name                      = var.postgres_sku
  storage_mb                    = var.postgres_storage_mb
  backup_retention_days         = var.env == "prod" ? 35 : 7
  geo_redundant_backup_enabled  = var.env == "prod"
  delegated_subnet_id           = azurerm_subnet.postgres.id
  private_dns_zone_id           = azurerm_private_dns_zone.postgres.id
  public_network_access_enabled = false
  administrator_login           = "insurasafe_admin"
  administrator_password        = random_password.pg_admin.result
  zone                          = "1"

  authentication {
    active_directory_auth_enabled = true
    password_auth_enabled         = true
    tenant_id                     = data.azurerm_client_config.current.tenant_id
  }

  dynamic "high_availability" {
    for_each = var.postgres_ha ? [1] : []
    content { mode = "ZoneRedundant" }
  }

  tags       = local.tags
  depends_on = [azurerm_private_dns_zone_virtual_network_link.postgres]
  lifecycle { ignore_changes = [zone, high_availability[0].standby_availability_zone] }
}

# pgvector (rag_db) + pgcrypto/citext/pg_trgm used by migrations
resource "azurerm_postgresql_flexible_server_configuration" "extensions" {
  count     = var.database_engine == "postgres" ? 1 : 0
  name      = "azure.extensions"
  server_id = azurerm_postgresql_flexible_server.main[0].id
  value     = "VECTOR,PGCRYPTO,CITEXT,PG_TRGM,UUID-OSSP"
}

resource "azurerm_postgresql_flexible_server_configuration" "require_tls" {
  count     = var.database_engine == "postgres" ? 1 : 0
  name      = "require_secure_transport"
  server_id = azurerm_postgresql_flexible_server.main[0].id
  value     = "on"
}

resource "azurerm_postgresql_flexible_server_database" "db" {
  for_each  = var.database_engine == "postgres" ? local.databases : {}
  name      = each.value
  server_id = azurerm_postgresql_flexible_server.main[0].id
  charset   = "UTF8"
  collation = "en_US.utf8"
  lifecycle { prevent_destroy = false } # set true in prod via a separate override if desired
}

# ---------------- Azure SQL option (see docs/AZURE-SQL-OPTION.md) ----------------
# Provisioned when database_engine = "azuresql". The RAG service still needs PostgreSQL+pgvector
# (or Azure AI Search) — this option exists for organisations whose standard is Azure SQL for OLTP.
resource "azurerm_mssql_server" "main" {
  count                         = var.database_engine == "azuresql" ? 1 : 0
  name                          = "sql-${local.name}-${random_string.suffix.result}"
  resource_group_name           = azurerm_resource_group.main.name
  location                      = azurerm_resource_group.main.location
  version                       = "12.0"
  minimum_tls_version           = "1.2"
  public_network_access_enabled = false
  azuread_administrator {
    login_username              = "insurasafe-sql-admins"
    object_id                   = data.azurerm_client_config.current.object_id
    azuread_authentication_only = true
  }
  tags = local.tags
}

resource "azurerm_mssql_database" "db" {
  for_each    = var.database_engine == "azuresql" ? local.databases : {}
  name        = each.value
  server_id   = azurerm_mssql_server.main[0].id
  sku_name    = var.env == "prod" ? "GP_S_Gen5_2" : "GP_S_Gen5_1"
  max_size_gb = 32
  tags        = local.tags
}

# ------------------------------------------------------------------ redis
resource "azurerm_redis_cache" "main" {
  name                          = "redis-${local.name}-${random_string.suffix.result}"
  location                      = azurerm_resource_group.main.location
  resource_group_name           = azurerm_resource_group.main.name
  capacity                      = 1
  family                        = var.redis_sku == "Premium" ? "P" : "C"
  sku_name                      = var.redis_sku
  minimum_tls_version           = "1.2"
  non_ssl_port_enabled          = false
  public_network_access_enabled = false
  redis_configuration {}
  tags = local.tags
}

resource "azurerm_private_endpoint" "redis" {
  name                = "pe-redis-${local.name}"
  location            = azurerm_resource_group.main.location
  resource_group_name = azurerm_resource_group.main.name
  subnet_id           = azurerm_subnet.private_endpoints.id
  private_service_connection {
    name                           = "redis"
    private_connection_resource_id = azurerm_redis_cache.main.id
    subresource_names              = ["redisCache"]
    is_manual_connection           = false
  }
  private_dns_zone_group {
    name                 = "default"
    private_dns_zone_ids = [azurerm_private_dns_zone.pl["privatelink.redis.cache.windows.net"].id]
  }
  tags = local.tags
}

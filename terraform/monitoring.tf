resource "azurerm_log_analytics_workspace" "main" {
  name                = "log-${local.name}"
  location            = azurerm_resource_group.main.location
  resource_group_name = azurerm_resource_group.main.name
  sku                 = "PerGB2018"
  retention_in_days   = var.env == "prod" ? 90 : 30
  tags                = local.tags
}

resource "azurerm_application_insights" "main" {
  name                = "appi-${local.name}"
  location            = azurerm_resource_group.main.location
  resource_group_name = azurerm_resource_group.main.name
  workspace_id        = azurerm_log_analytics_workspace.main.id
  application_type    = "web"
  tags                = local.tags
}

# Azure Monitor managed Prometheus + Managed Grafana (dashboards in kubernetes/observability/dashboards)
resource "azurerm_monitor_workspace" "prom" {
  name                = "amw-${local.name}"
  location            = azurerm_resource_group.main.location
  resource_group_name = azurerm_resource_group.main.name
  tags                = local.tags
}

resource "azurerm_monitor_data_collection_endpoint" "prom" {
  name                = "dce-${local.name}"
  location            = azurerm_resource_group.main.location
  resource_group_name = azurerm_resource_group.main.name
  kind                = "Linux"
  tags                = local.tags
}

resource "azurerm_monitor_data_collection_rule" "prom" {
  name                        = "dcr-${local.name}-prom"
  location                    = azurerm_resource_group.main.location
  resource_group_name         = azurerm_resource_group.main.name
  data_collection_endpoint_id = azurerm_monitor_data_collection_endpoint.prom.id
  kind                        = "Linux"
  destinations {
    monitor_account {
      monitor_account_id = azurerm_monitor_workspace.prom.id
      name               = "MonitoringAccount1"
    }
  }
  data_flow {
    streams      = ["Microsoft-PrometheusMetrics"]
    destinations = ["MonitoringAccount1"]
  }
  data_sources {
    prometheus_forwarder {
      streams = ["Microsoft-PrometheusMetrics"]
      name    = "PrometheusDataSource"
    }
  }
  tags = local.tags
}

resource "azurerm_monitor_data_collection_rule_association" "prom" {
  name                    = "dcra-${local.name}-prom"
  target_resource_id      = azurerm_kubernetes_cluster.main.id
  data_collection_rule_id = azurerm_monitor_data_collection_rule.prom.id
}

resource "azurerm_dashboard_grafana" "main" {
  name                              = "graf-${var.env}-${random_string.suffix.result}"
  location                          = azurerm_resource_group.main.location
  resource_group_name               = azurerm_resource_group.main.name
  grafana_major_version             = 11
  api_key_enabled                   = false
  public_network_access_enabled     = true
  identity { type = "SystemAssigned" }
  azure_monitor_workspace_integrations { resource_id = azurerm_monitor_workspace.prom.id }
  tags = local.tags
}

resource "azurerm_role_assignment" "grafana_reader" {
  scope                = azurerm_monitor_workspace.prom.id
  role_definition_name = "Monitoring Data Reader"
  principal_id         = azurerm_dashboard_grafana.main.identity[0].principal_id
}

# ---------------- alerts (mirrors kubernetes/observability/alerts.yaml) ----------------
resource "azurerm_monitor_action_group" "oncall" {
  name                = "ag-${local.name}-oncall"
  resource_group_name = azurerm_resource_group.main.name
  short_name          = "insoncall"
  email_receiver {
    name          = "platform"
    email_address = var.apim_publisher_email
  }
  tags = local.tags
}

resource "azurerm_monitor_diagnostic_setting" "kv" {
  name                       = "kv-to-law"
  target_resource_id         = azurerm_key_vault.main.id
  log_analytics_workspace_id = azurerm_log_analytics_workspace.main.id
  enabled_log { category = "AuditEvent" }
  metric { category = "AllMetrics" }
}

resource "azurerm_monitor_diagnostic_setting" "blob" {
  name                       = "blob-to-law"
  target_resource_id         = "${azurerm_storage_account.docs.id}/blobServices/default"
  log_analytics_workspace_id = azurerm_log_analytics_workspace.main.id
  enabled_log { category = "StorageRead" }
  enabled_log { category = "StorageWrite" }
  enabled_log { category = "StorageDelete" }
  metric { category = "Transaction" }
}

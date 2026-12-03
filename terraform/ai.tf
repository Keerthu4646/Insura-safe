# Azure AI Foundry: Azure OpenAI account (chat + embeddings) and AI Content Safety (Prompt Shields).
resource "azurerm_cognitive_account" "openai" {
  name                          = "aif-${local.name}-${random_string.suffix.result}"
  location                      = var.openai_location
  resource_group_name           = azurerm_resource_group.main.name
  kind                          = "OpenAI"
  sku_name                      = "S0"
  custom_subdomain_name         = "aif-${local.name}-${random_string.suffix.result}"
  local_auth_enabled            = false # Entra / Workload Identity only
  public_network_access_enabled = !var.private_networking
  identity { type = "SystemAssigned" }
  tags = local.tags
}

resource "azurerm_cognitive_deployment" "chat" {
  name                 = "chat"
  cognitive_account_id = azurerm_cognitive_account.openai.id
  model {
    format  = "OpenAI"
    name    = var.chat_model.name
    version = var.chat_model.version
  }
  sku {
    name     = "GlobalStandard"
    capacity = var.chat_model.capacity
  }
  rai_policy_name = "Microsoft.DefaultV2"
}

resource "azurerm_cognitive_deployment" "embeddings" {
  name                 = "embeddings"
  cognitive_account_id = azurerm_cognitive_account.openai.id
  model {
    format  = "OpenAI"
    name    = var.embedding_model.name
    version = var.embedding_model.version
  }
  sku {
    name     = "Standard"
    capacity = var.embedding_model.capacity
  }
  depends_on = [azurerm_cognitive_deployment.chat] # deployments on one account must be serialised
}

resource "azurerm_cognitive_account" "content_safety" {
  name                  = "cs-${local.name}-${random_string.suffix.result}"
  location              = var.location
  resource_group_name   = azurerm_resource_group.main.name
  kind                  = "ContentSafety"
  sku_name              = "S0"
  custom_subdomain_name = "cs-${local.name}-${random_string.suffix.result}"
  local_auth_enabled    = false
  public_network_access_enabled = !var.private_networking
  identity { type = "SystemAssigned" }
  tags                  = local.tags
}

resource "azurerm_monitor_diagnostic_setting" "openai" {
  name                       = "aoai-to-law"
  target_resource_id         = azurerm_cognitive_account.openai.id
  log_analytics_workspace_id = azurerm_log_analytics_workspace.main.id
  enabled_log { category = "Audit" }
  enabled_log { category = "RequestResponse" }
  metric { category = "AllMetrics" }
}

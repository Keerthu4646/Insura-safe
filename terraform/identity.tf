# One user-assigned managed identity per service, federated with its Kubernetes ServiceAccount
# (AKS Workload Identity). No connection strings with keys anywhere: data-plane RBAC only.
locals {
  k8s_namespace = "insurasafe"
  blob_writers  = ["policy-service", "quote-service", "claims-service", "document-service", "notification-service", "rag-service", "analytics-service", "audit-service"]
  ai_users      = ["ai-assistant-service", "rag-service"]
  publishers    = [for s in local.services : s if s != "api-gateway"]
  receivers     = distinct([for k, v in local.subscription_pairs : v.svc])
}

resource "azurerm_user_assigned_identity" "svc" {
  for_each            = toset(local.services)
  name                = "id-${local.name}-${each.key}"
  location            = azurerm_resource_group.main.location
  resource_group_name = azurerm_resource_group.main.name
  tags                = local.tags
}

resource "azurerm_federated_identity_credential" "svc" {
  for_each            = toset(local.services)
  name                = "fic-${each.key}"
  resource_group_name = azurerm_resource_group.main.name
  parent_id           = azurerm_user_assigned_identity.svc[each.key].id
  issuer              = azurerm_kubernetes_cluster.main.oidc_issuer_url
  subject             = "system:serviceaccount:${local.k8s_namespace}:${each.key}"
  audience            = ["api://AzureADTokenExchange"]
}

resource "azurerm_role_assignment" "kv_secrets" {
  for_each             = toset(local.services)
  scope                = azurerm_key_vault.main.id
  role_definition_name = "Key Vault Secrets User"
  principal_id         = azurerm_user_assigned_identity.svc[each.key].principal_id
}

resource "azurerm_role_assignment" "kv_crypto_identity" {
  scope                = azurerm_key_vault_key.jwt.resource_versionless_id
  role_definition_name = "Key Vault Crypto User"
  principal_id         = azurerm_user_assigned_identity.svc["identity-service"].principal_id
}

resource "azurerm_role_assignment" "blob" {
  for_each             = toset(local.blob_writers)
  scope                = azurerm_storage_account.docs.id
  role_definition_name = "Storage Blob Data Contributor"
  principal_id         = azurerm_user_assigned_identity.svc[each.key].principal_id
}

resource "azurerm_role_assignment" "blob_delegator" { # user-delegation SAS for downloads
  for_each             = toset(local.blob_writers)
  scope                = azurerm_storage_account.docs.id
  role_definition_name = "Storage Blob Delegator"
  principal_id         = azurerm_user_assigned_identity.svc[each.key].principal_id
}

resource "azurerm_role_assignment" "openai" {
  for_each             = toset(local.ai_users)
  scope                = azurerm_cognitive_account.openai.id
  role_definition_name = "Cognitive Services OpenAI User"
  principal_id         = azurerm_user_assigned_identity.svc[each.key].principal_id
}

resource "azurerm_role_assignment" "content_safety" {
  scope                = azurerm_cognitive_account.content_safety.id
  role_definition_name = "Cognitive Services User"
  principal_id         = azurerm_user_assigned_identity.svc["ai-assistant-service"].principal_id
}

resource "azurerm_role_assignment" "sb_send" {
  for_each             = var.event_driver == "servicebus" ? toset(local.publishers) : toset([])
  scope                = azurerm_servicebus_namespace.main[0].id
  role_definition_name = "Azure Service Bus Data Sender"
  principal_id         = azurerm_user_assigned_identity.svc[each.key].principal_id
}

resource "azurerm_role_assignment" "sb_receive" {
  for_each             = var.event_driver == "servicebus" ? toset(local.receivers) : toset([])
  scope                = azurerm_servicebus_namespace.main[0].id
  role_definition_name = "Azure Service Bus Data Receiver"
  principal_id         = azurerm_user_assigned_identity.svc[each.key].principal_id
}

resource "azurerm_role_assignment" "eh_send" {
  for_each             = var.event_driver == "kafka" ? toset(local.publishers) : toset([])
  scope                = azurerm_eventhub_namespace.kafka[0].id
  role_definition_name = "Azure Event Hubs Data Sender"
  principal_id         = azurerm_user_assigned_identity.svc[each.key].principal_id
}

resource "azurerm_role_assignment" "eh_receive" {
  for_each             = var.event_driver == "kafka" ? toset(local.receivers) : toset([])
  scope                = azurerm_eventhub_namespace.kafka[0].id
  role_definition_name = "Azure Event Hubs Data Receiver"
  principal_id         = azurerm_user_assigned_identity.svc[each.key].principal_id
}

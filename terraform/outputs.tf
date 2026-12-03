output "resource_group" { value = azurerm_resource_group.main.name }
output "aks_name" { value = azurerm_kubernetes_cluster.main.name }
output "aks_oidc_issuer_url" { value = azurerm_kubernetes_cluster.main.oidc_issuer_url }
output "acr_login_server" { value = azurerm_container_registry.main.login_server }
output "key_vault_name" { value = azurerm_key_vault.main.name }
output "key_vault_uri" { value = azurerm_key_vault.main.vault_uri }
output "storage_account_url" { value = azurerm_storage_account.docs.primary_blob_endpoint }
output "servicebus_fqdn" {
  value = var.event_driver == "servicebus" ? "${azurerm_servicebus_namespace.main[0].name}.servicebus.windows.net" : ""
}
output "kafka_bootstrap" {
  value = var.event_driver == "kafka" ? "${azurerm_eventhub_namespace.kafka[0].name}.servicebus.windows.net:9093" : ""
}
output "postgres_fqdn" {
  value = var.database_engine == "postgres" ? azurerm_postgresql_flexible_server.main[0].fqdn : ""
}
output "ai_foundry_endpoint" { value = azurerm_cognitive_account.openai.endpoint }
output "content_safety_endpoint" { value = azurerm_cognitive_account.content_safety.endpoint }
output "apim_gateway_url" { value = azurerm_api_management.main.gateway_url }
output "grafana_url" { value = azurerm_dashboard_grafana.main.endpoint }
output "appinsights_connection_string" {
  value     = azurerm_application_insights.main.connection_string
  sensitive = true
}
output "tenant_id" { value = data.azurerm_client_config.current.tenant_id }
# Consumed by infrastructure/scripts/deploy.sh to fill ${<SERVICE>_CLIENT_ID} placeholders in Helm values.
output "workload_identity_client_ids" {
  value = { for s, id in azurerm_user_assigned_identity.svc : s => id.client_id }
}

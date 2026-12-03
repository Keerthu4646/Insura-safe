# Kept in its own file: the `for` argument is valid Terraform but python-hcl2/checkov cannot parse it.
resource "azurerm_monitor_alert_prometheus_rule_group" "slo" {
  name                = "prg-${local.name}-slo"
  location            = azurerm_resource_group.main.location
  resource_group_name = azurerm_resource_group.main.name
  cluster_name        = azurerm_kubernetes_cluster.main.name
  scopes              = [azurerm_monitor_workspace.prom.id, azurerm_kubernetes_cluster.main.id]
  interval            = "PT1M"
  rule {
    alert      = "HighErrorRate"
    enabled    = true
    expression = "sum by (service) (rate(insurasafe_http_requests_total{status=~\"5..\"}[5m])) / sum by (service) (rate(insurasafe_http_requests_total[5m])) > 0.01"
    for        = "PT10M"
    severity   = 1
    action { action_group_id = azurerm_monitor_action_group.oncall.id }
    annotations = { summary = "5xx rate above 1%" }
  }
  rule {
    alert      = "HighLatencyP95"
    enabled    = true
    expression = "histogram_quantile(0.95, sum by (le, service) (rate(insurasafe_http_request_duration_seconds_bucket{service!=\"ai-assistant-service\"}[5m]))) > 0.3"
    for        = "PT15M"
    severity   = 2
    action { action_group_id = azurerm_monitor_action_group.oncall.id }
    annotations = { summary = "p95 latency above 300 ms" }
  }
  tags = local.tags
}


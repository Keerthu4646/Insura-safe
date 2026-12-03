resource "azurerm_kubernetes_cluster" "main" {
  name                              = "aks-${local.name}"
  location                          = azurerm_resource_group.main.location
  resource_group_name               = azurerm_resource_group.main.name
  dns_prefix                        = local.name
  kubernetes_version                = var.kubernetes_version
  sku_tier                          = var.env == "prod" ? "Standard" : "Free"
  oidc_issuer_enabled               = true # Workload Identity
  workload_identity_enabled         = true
  role_based_access_control_enabled = true
  local_account_disabled            = true
  automatic_upgrade_channel         = "patch"
  azure_policy_enabled              = true

  dynamic "api_server_access_profile" {
    for_each = length(var.aks_authorized_ip_ranges) > 0 ? [1] : []
    content { authorized_ip_ranges = var.aks_authorized_ip_ranges }
  }

  azure_active_directory_role_based_access_control {
    azure_rbac_enabled     = true
    tenant_id              = data.azurerm_client_config.current.tenant_id
    admin_group_object_ids = var.aks_admin_group_object_ids
  }

  default_node_pool {
    name                         = "system"
    vm_size                      = var.system_node_size
    node_count                   = 2
    vnet_subnet_id               = azurerm_subnet.aks.id
    only_critical_addons_enabled = true
    max_pods                     = 110
    os_disk_type                 = "Ephemeral"
    host_encryption_enabled      = var.env == "prod"
    zones                        = var.env == "prod" ? ["1", "2", "3"] : null
    upgrade_settings { max_surge = "33%" }
  }

  identity { type = "SystemAssigned" }

  network_profile {
    network_plugin      = "azure"
    network_plugin_mode = "overlay"
    network_policy      = "cilium"
    network_data_plane  = "cilium"
    load_balancer_sku   = "standard"
  }

  key_vault_secrets_provider {
    secret_rotation_enabled  = true
    secret_rotation_interval = "5m"
  }

  oms_agent {
    log_analytics_workspace_id      = azurerm_log_analytics_workspace.main.id
    msi_auth_for_monitoring_enabled = true
  }

  monitor_metrics {} # Azure Monitor managed Prometheus

  web_app_routing { dns_zone_ids = [] } # managed NGINX ingress controller

  tags = local.tags
}

resource "azurerm_kubernetes_cluster_node_pool" "user" {
  name                  = "apps"
  kubernetes_cluster_id = azurerm_kubernetes_cluster.main.id
  vm_size               = var.user_node_size
  vnet_subnet_id        = azurerm_subnet.aks.id
  auto_scaling_enabled  = true
  min_count             = var.user_node_min
  max_count             = var.user_node_max
  zones                 = var.env == "prod" ? ["1", "2", "3"] : null
  max_pods              = 110
  os_disk_type          = "Ephemeral"
  host_encryption_enabled = var.env == "prod"
  node_labels           = { workload = "insurasafe" }
  upgrade_settings { max_surge = "33%" }
  tags = local.tags
}

resource "azurerm_role_assignment" "aks_acr_pull" {
  scope                            = azurerm_container_registry.main.id
  role_definition_name             = "AcrPull"
  principal_id                     = azurerm_kubernetes_cluster.main.kubelet_identity[0].object_id
  skip_service_principal_aad_check = true
}

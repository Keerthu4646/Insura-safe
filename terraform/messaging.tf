# ----------------------------------------------------------- Service Bus (default event bus)
resource "azurerm_servicebus_namespace" "main" {
  count                         = var.event_driver == "servicebus" ? 1 : 0
  name                          = "sb-${local.name}-${random_string.suffix.result}"
  location                      = azurerm_resource_group.main.location
  resource_group_name           = azurerm_resource_group.main.name
  sku                           = var.servicebus_sku
  local_auth_enabled            = false # Entra / Workload Identity only
  minimum_tls_version           = "1.2"
  public_network_access_enabled = !(var.private_networking && var.servicebus_sku == "Premium")
  identity { type = "SystemAssigned" }
  tags                          = local.tags
}

resource "azurerm_servicebus_topic" "domain" {
  for_each                = var.event_driver == "servicebus" ? toset(local.topics) : toset([])
  name                    = each.key
  namespace_id            = azurerm_servicebus_namespace.main[0].id
  default_message_ttl     = "P14D"
  max_size_in_megabytes   = 1024
  requires_duplicate_detection = true # CloudEvents id used as MessageId
  duplicate_detection_history_time_window = "PT10M"
  support_ordering        = true
}

resource "azurerm_servicebus_subscription" "consumer" {
  for_each                             = var.event_driver == "servicebus" ? local.subscription_pairs : {}
  name                                 = each.value.svc
  topic_id                             = azurerm_servicebus_topic.domain[each.value.topic].id
  max_delivery_count                   = 10
  lock_duration                        = "PT1M"
  dead_lettering_on_message_expiration = true
  requires_session                     = false
}

# ----------------------------------------------------------- Event Hubs (Kafka option)
resource "azurerm_eventhub_namespace" "kafka" {
  count                         = var.event_driver == "kafka" ? 1 : 0
  name                          = "evh-${local.name}-${random_string.suffix.result}"
  location                      = azurerm_resource_group.main.location
  resource_group_name           = azurerm_resource_group.main.name
  sku                           = "Standard" # Kafka endpoint requires Standard+
  capacity                      = var.env == "prod" ? 2 : 1
  # The KafkaBus driver authenticates with SASL PLAIN + connection string (stored in Key Vault, mounted via CSI).
  local_authentication_enabled  = true
  minimum_tls_version           = "1.2"
  tags                          = local.tags
}

resource "azurerm_eventhub" "domain" {
  for_each          = var.event_driver == "kafka" ? toset(local.topics) : toset([])
  name              = each.key # topic = domain (events.topics_for)
  namespace_id      = azurerm_eventhub_namespace.kafka[0].id
  partition_count   = 4
  message_retention = 7
}

resource "azurerm_eventhub_consumer_group" "consumer" {
  for_each            = var.event_driver == "kafka" ? local.subscription_pairs : {}
  name                = each.value.svc
  namespace_name      = azurerm_eventhub_namespace.kafka[0].name
  eventhub_name       = azurerm_eventhub.domain[each.value.topic].name
  resource_group_name = azurerm_resource_group.main.name
}

resource "azurerm_eventhub_namespace_authorization_rule" "apps" {
  count               = var.event_driver == "kafka" ? 1 : 0
  name                = "insurasafe-apps"
  namespace_name      = azurerm_eventhub_namespace.kafka[0].name
  resource_group_name = azurerm_resource_group.main.name
  listen              = true
  send                = true
  manage              = false
}

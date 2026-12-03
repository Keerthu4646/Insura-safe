env                 = "dev"
location            = "centralindia"
database_engine     = "postgres"
postgres_sku        = "B_Standard_B2ms"
postgres_storage_mb = 32768
postgres_ha         = false
redis_sku           = "Basic"
event_driver        = "servicebus"
servicebus_sku      = "Standard"
user_node_min       = 1
user_node_max       = 3
apim_sku            = "Developer_1"
public_api_host     = "api.dev.insurasafe.example"
audit_retention_days = 30
tags                = { owner = "platform-team" }
# subscription_id is passed with -var or TF_VAR_subscription_id from CI

env                  = "prod"
location             = "centralindia"
database_engine      = "postgres"
postgres_sku         = "GP_Standard_D4ds_v5"
postgres_storage_mb  = 262144
postgres_ha          = true
redis_sku            = "Premium"
event_driver         = "servicebus"
servicebus_sku       = "Premium"
system_node_size     = "Standard_D4ds_v5"
user_node_size       = "Standard_D8ds_v5"
user_node_min        = 3
user_node_max        = 12
apim_sku             = "Premium_1"
public_api_host      = "api.insurasafe.example"
audit_retention_days = 2555 # 7 years (IRDAI record retention)
chat_model           = { name = "gpt-4o", version = "2024-11-20", capacity = 150 }
embedding_model      = { name = "text-embedding-3-small", version = "1", capacity = 350 }
tags                 = { owner = "platform-team", criticality = "high" }
aks_authorized_ip_ranges = ["203.0.113.0/24"] # replace with CI runner / VPN egress CIDRs
private_networking       = true

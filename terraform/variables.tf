variable "subscription_id" { type = string }
variable "env" {
  type = string
  validation {
    condition     = contains(["dev", "test", "prod"], var.env)
    error_message = "env must be dev, test or prod."
  }
}
variable "location" {
  type    = string
  default = "centralindia"
}
variable "prefix" {
  type    = string
  default = "insurasafe"
}
variable "tags" {
  type    = map(string)
  default = {}
}

# --- network -------------------------------------------------------------
variable "vnet_cidr" {
  type    = string
  default = "10.40.0.0/16"
}

# --- AKS -----------------------------------------------------------------
variable "kubernetes_version" {
  type    = string
  default = "1.31"
}
variable "system_node_size" {
  type    = string
  default = "Standard_D4ds_v5"
}
variable "user_node_size" {
  type    = string
  default = "Standard_D4ds_v5"
}
variable "user_node_min" {
  type    = number
  default = 2
}
variable "user_node_max" {
  type    = number
  default = 6
}
variable "aks_authorized_ip_ranges" {
  description = "CIDRs allowed to reach the AKS API server (CI runners, VPN). Empty = unrestricted (dev only)."
  type        = list(string)
  default     = []
}
variable "aks_admin_group_object_ids" {
  description = "Entra groups that get cluster-admin through Azure RBAC."
  type        = list(string)
  default     = []
}

# --- data ----------------------------------------------------------------
variable "database_engine" {
  description = "postgres (default; required for pgvector RAG + JSONB) or azuresql (documented option for non-RAG services; see docs/AZURE-SQL-OPTION.md)."
  type        = string
  default     = "postgres"
  validation {
    condition     = contains(["postgres", "azuresql"], var.database_engine)
    error_message = "database_engine must be postgres or azuresql."
  }
}
variable "postgres_sku" {
  type    = string
  default = "GP_Standard_D2ds_v5"
}
variable "postgres_storage_mb" {
  type    = number
  default = 131072
}
variable "postgres_ha" {
  type    = bool
  default = false
}
variable "redis_sku" {
  type    = string
  default = "Standard"
}

# --- messaging -----------------------------------------------------------
variable "event_driver" {
  description = "servicebus (default) or kafka (Event Hubs Kafka endpoint)."
  type        = string
  default     = "servicebus"
  validation {
    condition     = contains(["servicebus", "kafka"], var.event_driver)
    error_message = "event_driver must be servicebus or kafka."
  }
}
variable "servicebus_sku" {
  type    = string
  default = "Standard"
}

# --- AI ------------------------------------------------------------------
variable "openai_location" {
  type    = string
  default = "swedencentral"
}
variable "chat_model" {
  type = object({ name = string, version = string, capacity = number })
  default = { name = "gpt-4o-mini", version = "2024-07-18", capacity = 50 }
}
variable "embedding_model" {
  type = object({ name = string, version = string, capacity = number })
  default = { name = "text-embedding-3-small", version = "1", capacity = 120 }
}

# --- APIM ----------------------------------------------------------------
variable "apim_sku" {
  type    = string
  default = "Developer_1"
}
variable "apim_publisher_email" {
  type    = string
  default = "platform@insurasafe.example"
}
variable "public_api_host" {
  description = "Host of the AKS ingress (api gateway) that APIM forwards to."
  type        = string
  default     = "api.dev.insurasafe.example"
}
variable "entra_tenant_id" {
  type    = string
  default = ""
}
variable "entra_api_audience" {
  description = "App ID URI / client id of the InsuraSafe API app registration (validate-jwt audience)."
  type        = string
  default     = ""
}

# --- storage -------------------------------------------------------------
variable "audit_retention_days" {
  description = "WORM retention for audit-files (REQ-AUD-*)."
  type        = number
  default     = 2555
}

variable "private_networking" {
  description = "Disable public endpoints on Key Vault, Storage, ACR, AI and Service Bus and reach them through private endpoints (prod)."
  type        = bool
  default     = false
}

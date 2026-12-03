locals {
  name = "${var.prefix}-${var.env}"
  # Storage / KV / ACR names: lowercase alnum, globally unique.
  compact = substr(replace("${var.prefix}${var.env}${random_string.suffix.result}", "-", ""), 0, 22)
  tags = merge({
    app         = "insura-safe"
    env         = var.env
    managed_by  = "terraform"
    cost_center = "insurance-platform"
  }, var.tags)

  services = [
    "api-gateway", "identity-service", "customer-service", "quote-service",
    "premium-service", "policy-service", "claims-service", "payment-service", "document-service",
    "notification-service", "rag-service", "ai-assistant-service", "analytics-service", "audit-service", "admin-service",
  ]
  # services that own a database (api-gateway is stateless)
  databases = {
    identity-service     = "identity_db"
    customer-service     = "customer_db"
    quote-service        = "quote_db"
    premium-service      = "premium_db"
    policy-service       = "policy_db"
    claims-service       = "claims_db"
    payment-service      = "payment_db"
    document-service     = "document_db"
    notification-service = "notification_db"
    rag-service          = "rag_db"
    ai-assistant-service = "assistant_db"
    analytics-service    = "analytics_db"
    audit-service        = "audit_db"
    admin-service        = "admin_db"
  }
  # one topic per publishing domain
  topics = ["identity", "customer", "quote", "premium", "policy", "claims", "payment", "document",
  "notification", "rag", "ai", "analytics", "audit", "admin"]

  # consumer service -> topics it subscribes to (mirrors each service's event_handlers)
  subscriptions = {
    customer-service     = ["identity"]
    identity-service     = ["admin"]
    quote-service        = ["premium"]
    policy-service       = ["customer", "identity", "payment", "quote"]
    claims-service       = ["document", "payment", "policy"]
    payment-service      = ["claims", "policy"]
    document-service     = ["claims", "payment", "policy", "quote", "rag"]
    notification-service = ["analytics", "claims", "customer", "identity", "payment", "policy", "quote"]
    rag-service          = ["document"]
    analytics-service    = ["ai", "claims", "payment", "policy", "quote"]
    audit-service        = local.topics
    admin-service        = ["ai", "claims", "policy", "premium"]
  }
  subscription_pairs = merge([
    for svc, topics in local.subscriptions : { for t in topics : "${svc}.${t}" => { svc = svc, topic = t } }
  ]...)

  blob_containers = ["policies", "quotes", "claims", "reports", "notifications", "generated-documents", "audit-files", "rag-sources"]
}

resource "random_string" "suffix" {
  length  = 5
  upper   = false
  special = false
}

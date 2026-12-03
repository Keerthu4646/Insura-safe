# Azure API Management in front of the AKS ingress (api-gateway service).
# Edge concerns (Entra JWT pre-validation, rate limits, CORS, request size) live in APIM;
# fine-grained RBAC, idempotency and ETags stay in the services. See apim-policies/*.xml.
resource "azurerm_api_management" "main" {
  name                 = "apim-${local.name}-${random_string.suffix.result}"
  location             = azurerm_resource_group.main.location
  resource_group_name  = azurerm_resource_group.main.name
  publisher_name       = "InsuraSafe"
  publisher_email      = var.apim_publisher_email
  sku_name             = var.apim_sku
  min_api_version      = "2021-08-01"
  identity { type = "SystemAssigned" }
  protocols { http2_enabled = true }
  security {
    tls_rsa_with_aes128_cbc_sha_ciphers_enabled = false
    tls_rsa_with_aes256_cbc_sha_ciphers_enabled = false
  }
  tags = local.tags
}

resource "azurerm_api_management_logger" "appi" {
  name                = "appi"
  api_management_name = azurerm_api_management.main.name
  resource_group_name = azurerm_resource_group.main.name
  resource_id         = azurerm_application_insights.main.id
  application_insights { connection_string = azurerm_application_insights.main.connection_string }
}

resource "azurerm_api_management_named_value" "tenant" {
  name                = "entra-tenant-id"
  api_management_name = azurerm_api_management.main.name
  resource_group_name = azurerm_resource_group.main.name
  display_name        = "entra-tenant-id"
  value               = var.entra_tenant_id != "" ? var.entra_tenant_id : data.azurerm_client_config.current.tenant_id
}

resource "azurerm_api_management_named_value" "audience" {
  name                = "entra-api-audience"
  api_management_name = azurerm_api_management.main.name
  resource_group_name = azurerm_resource_group.main.name
  display_name        = "entra-api-audience"
  value               = var.entra_api_audience != "" ? var.entra_api_audience : "api://insurasafe-${var.env}"
}

resource "azurerm_api_management_named_value" "jwks" {
  name                = "insurasafe-oidc-url"
  api_management_name = azurerm_api_management.main.name
  resource_group_name = azurerm_resource_group.main.name
  display_name        = "insurasafe-oidc-url"
  value               = "https://${var.public_api_host}/.well-known/openid-configuration"
}

resource "azurerm_api_management_product" "public" {
  product_id            = "insurasafe-public"
  api_management_name   = azurerm_api_management.main.name
  resource_group_name   = azurerm_resource_group.main.name
  display_name          = "InsuraSafe Public API"
  subscription_required = false
  published             = true
}

resource "azurerm_api_management_product" "partners" {
  product_id            = "insurasafe-partners"
  api_management_name   = azurerm_api_management.main.name
  resource_group_name   = azurerm_resource_group.main.name
  display_name          = "InsuraSafe Partner API (brokers/agents)"
  subscription_required = true
  approval_required     = true
  subscriptions_limit   = 5
  published             = true
}

resource "azurerm_api_management_api" "insurasafe" {
  name                  = "insurasafe-v1"
  api_management_name   = azurerm_api_management.main.name
  resource_group_name   = azurerm_resource_group.main.name
  revision              = "1"
  display_name          = "InsuraSafe API v1"
  path                  = ""
  protocols             = ["https"]
  service_url           = "https://${var.public_api_host}"
  subscription_required = false
  import {
    content_format = "openapi"
    content_value  = file("${path.module}/../docs/api/openapi/public-api.yaml") # tools/merge_openapi.py
  }
}

resource "azurerm_api_management_api_policy" "insurasafe" {
  api_name            = azurerm_api_management_api.insurasafe.name
  api_management_name = azurerm_api_management.main.name
  resource_group_name = azurerm_resource_group.main.name
  xml_content         = file("${path.module}/apim-policies/api-policy.xml")
}

resource "azurerm_api_management_product_api" "public" {
  for_each            = { public = azurerm_api_management_product.public.product_id, partners = azurerm_api_management_product.partners.product_id }
  api_name            = azurerm_api_management_api.insurasafe.name
  product_id          = each.value
  api_management_name = azurerm_api_management.main.name
  resource_group_name = azurerm_resource_group.main.name
}

resource "azurerm_api_management_product_policy" "partners" {
  product_id          = azurerm_api_management_product.partners.product_id
  api_management_name = azurerm_api_management.main.name
  resource_group_name = azurerm_resource_group.main.name
  xml_content         = file("${path.module}/apim-policies/partner-product-policy.xml")
}

resource "azurerm_api_management_api_diagnostic" "appi" {
  identifier               = "applicationinsights"
  api_name                 = azurerm_api_management_api.insurasafe.name
  api_management_name      = azurerm_api_management.main.name
  resource_group_name      = azurerm_resource_group.main.name
  api_management_logger_id = azurerm_api_management_logger.appi.id
  sampling_percentage      = var.env == "prod" ? 20 : 100
  always_log_errors        = true
  log_client_ip            = false # PII minimisation
  verbosity                = "information"
  http_correlation_protocol = "W3C"
}

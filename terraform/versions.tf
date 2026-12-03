terraform {
  required_version = ">= 1.7"
  required_providers {
    azurerm = { source = "hashicorp/azurerm", version = "~> 4.14" }
    azuread = { source = "hashicorp/azuread", version = "~> 3.0" }
    random  = { source = "hashicorp/random", version = "~> 3.6" }
  }
  # State in Azure Storage, authenticated with OIDC from CI (no keys).
  backend "azurerm" {
    use_oidc         = true
    use_azuread_auth = true
    # resource_group_name / storage_account_name / container_name / key supplied with -backend-config
  }
}

provider "azurerm" {
  features {
    key_vault { purge_soft_delete_on_destroy = false }
    resource_group { prevent_deletion_if_contains_resources = true }
  }
  use_oidc        = true
  subscription_id = var.subscription_id
}

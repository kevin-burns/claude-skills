variable "location" { type = string }
variable "subnet_id" { type = string }
variable "key_vault_id" { type = string }
variable "log_analytics_workspace_id" { type = string }
resource "azurerm_resource_group" "aks" {
  name     = "rg-app1-aks"
  location = var.location
}
resource "azurerm_user_assigned_identity" "aks" {
  name                = "id-aks-app1"
  location            = var.location
  resource_group_name = azurerm_resource_group.aks.name
}
resource "azurerm_kubernetes_cluster" "this" {
  name                = "aks-app1"
  location            = var.location
  resource_group_name = azurerm_resource_group.aks.name
  dns_prefix          = "app1"
  default_node_pool {
    name           = "system"
    vm_size        = "Standard_D4s_v5"
    node_count     = 3
    vnet_subnet_id = var.subnet_id
  }
  identity {
    type         = "UserAssigned"
    identity_ids = [azurerm_user_assigned_identity.aks.id]
  }
  oms_agent {
    log_analytics_workspace_id = var.log_analytics_workspace_id
  }
}
resource "azurerm_role_assignment" "kv_secrets" {
  scope                = var.key_vault_id
  role_definition_name = "Key Vault Secrets User"
  principal_id         = azurerm_user_assigned_identity.aks.principal_id
}

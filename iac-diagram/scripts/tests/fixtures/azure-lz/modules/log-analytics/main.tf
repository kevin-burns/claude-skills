variable "location" { type = string }
resource "azurerm_resource_group" "mgmt" {
  name     = "rg-management"
  location = var.location
}
resource "azurerm_log_analytics_workspace" "this" {
  name                = "law-platform"
  location            = var.location
  resource_group_name = azurerm_resource_group.mgmt.name
}
output "workspace_id" { value = azurerm_log_analytics_workspace.this.id }

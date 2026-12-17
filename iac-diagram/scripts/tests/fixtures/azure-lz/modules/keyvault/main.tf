variable "location" { type = string }
variable "private_endpoint_subnet_id" { type = string }
data "azurerm_client_config" "current" {}
resource "azurerm_resource_group" "kv" {
  name     = "rg-app1-kv"
  location = var.location
}
resource "azurerm_key_vault" "this" {
  name                = "kv-app1"
  location            = var.location
  resource_group_name = azurerm_resource_group.kv.name
  tenant_id           = data.azurerm_client_config.current.tenant_id
  sku_name            = "standard"
}
resource "azurerm_private_endpoint" "kv" {
  name                = "pe-kv-app1"
  location            = var.location
  resource_group_name = azurerm_resource_group.kv.name
  subnet_id           = var.private_endpoint_subnet_id
  private_service_connection {
    name                           = "kv"
    private_connection_resource_id = azurerm_key_vault.this.id
    is_manual_connection           = false
    subresource_names              = ["vault"]
  }
}
output "key_vault_id" { value = azurerm_key_vault.this.id }

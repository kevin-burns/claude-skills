resource "azurerm_management_group" "root" {
  display_name = "Contoso"
}
resource "azurerm_management_group" "platform" {
  display_name               = "Platform"
  parent_management_group_id = azurerm_management_group.root.id
}
resource "azurerm_management_group" "landing_zones" {
  display_name               = "Landing zones"
  parent_management_group_id = azurerm_management_group.root.id
}
output "landing_zones_id" { value = azurerm_management_group.landing_zones.id }

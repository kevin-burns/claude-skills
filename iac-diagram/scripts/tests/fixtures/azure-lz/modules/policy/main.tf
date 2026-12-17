variable "landing_zones_mg_id" { type = string }
resource "azurerm_policy_definition" "allowed_locations" {
  name         = "allowed-locations"
  policy_type  = "Custom"
  mode         = "Indexed"
  display_name = "Allowed locations"
}
resource "azurerm_management_group_policy_assignment" "allowed_locations" {
  name                 = "allowed-locations"
  management_group_id  = var.landing_zones_mg_id
  policy_definition_id = azurerm_policy_definition.allowed_locations.id
}

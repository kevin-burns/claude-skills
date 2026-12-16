variable "location" { type = string }
variable "hub_vnet_id" { type = string }
variable "firewall_private_ip" { type = string }
resource "azurerm_resource_group" "spoke" {
  name     = "rg-app1-network"
  location = var.location
}
resource "azurerm_virtual_network" "spoke" {
  name                = "vnet-app1"
  location            = var.location
  resource_group_name = azurerm_resource_group.spoke.name
  address_space       = ["10.1.0.0/16"]
}
resource "azurerm_subnet" "aks" {
  name                 = "snet-aks"
  resource_group_name  = azurerm_resource_group.spoke.name
  virtual_network_name = azurerm_virtual_network.spoke.name
  address_prefixes     = ["10.1.0.0/22"]
}
resource "azurerm_subnet" "pe" {
  name                 = "snet-pe"
  resource_group_name  = azurerm_resource_group.spoke.name
  virtual_network_name = azurerm_virtual_network.spoke.name
  address_prefixes     = ["10.1.4.0/24"]
}
resource "azurerm_virtual_network_peering" "to_hub" {
  name                      = "app1-to-hub"
  resource_group_name       = azurerm_resource_group.spoke.name
  virtual_network_name      = azurerm_virtual_network.spoke.name
  remote_virtual_network_id = var.hub_vnet_id
}
resource "azurerm_route_table" "spoke" {
  name                = "rt-app1"
  location            = var.location
  resource_group_name = azurerm_resource_group.spoke.name
  route {
    name                   = "default"
    address_prefix         = "0.0.0.0/0"
    next_hop_type          = "VirtualAppliance"
    next_hop_in_ip_address = var.firewall_private_ip
  }
}
resource "azurerm_subnet_route_table_association" "aks" {
  subnet_id      = azurerm_subnet.aks.id
  route_table_id = azurerm_route_table.spoke.id
}
output "aks_subnet_id" { value = azurerm_subnet.aks.id }
output "pe_subnet_id" { value = azurerm_subnet.pe.id }

include "root" {
  path = find_in_parent_folders("root.hcl")
}

terraform { source = "Azure/avm-res-network-privatednszone/azurerm" }
dependency "hub" { config_path = "../hub-network" }
inputs = { virtual_network_id = dependency.hub.outputs.vnet_id }

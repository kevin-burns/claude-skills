include "root" {
  path = find_in_parent_folders("root.hcl")
}

terraform { source = "../../../../modules/spoke-network" }
dependency "hub" { config_path = "../../../connectivity/hub-network" }
inputs = {
  hub_vnet_id       = dependency.hub.outputs.vnet_id
  firewall_private_ip = dependency.hub.outputs.firewall_private_ip
}

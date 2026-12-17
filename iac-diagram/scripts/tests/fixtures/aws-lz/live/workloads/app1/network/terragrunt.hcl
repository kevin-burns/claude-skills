include "root" {
  path = find_in_parent_folders("root.hcl")
}

terraform { source = "../../../../modules/spoke" }
dependency "tgw" { config_path = "../../../network/transit" }
inputs = { transit_gateway_id = dependency.tgw.outputs.transit_gateway_id }

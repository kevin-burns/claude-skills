include "root" {
  path = find_in_parent_folders("root.hcl")
}

terraform { source = "../../../../modules/keyvault" }
dependency "net" { config_path = "../network" }
dependencies { paths = ["../../../platform/policy"] }
inputs = { private_endpoint_subnet_id = dependency.net.outputs.pe_subnet_id }

include "root" {
  path = find_in_parent_folders("root.hcl")
}

terraform { source = "../../../modules/policy" }
dependency "mg" { config_path = "../management-groups" }
inputs = { landing_zones_mg_id = dependency.mg.outputs.landing_zones_id }

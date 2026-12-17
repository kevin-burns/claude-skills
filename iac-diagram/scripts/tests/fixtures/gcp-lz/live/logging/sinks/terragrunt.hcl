include "root" {
  path = find_in_parent_folders("root.hcl")
}

terraform { source = "../../../modules/sinks" }
dependency "kms" { config_path = "../../security/kms" }
inputs = { kms_key_id = dependency.kms.outputs.key_id }

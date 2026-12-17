include "root" {
  path = find_in_parent_folders("root.hcl")
}

terraform { source = "../../../../modules/data" }
dependency "vpc" { config_path = "../../../network/shared-vpc" }
dependency "kms" { config_path = "../../../security/kms" }
inputs = {
  network    = dependency.vpc.outputs.network_id
  kms_key_id = dependency.kms.outputs.key_id
}

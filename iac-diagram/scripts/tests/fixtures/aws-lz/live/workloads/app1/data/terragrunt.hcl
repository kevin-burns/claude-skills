include "root" {
  path = find_in_parent_folders("root.hcl")
}

terraform { source = "../../../../modules/data" }
dependency "net" { config_path = "../network" }
dependency "logs" { config_path = "../../../security/log-archive" }
inputs = {
  subnet_ids  = dependency.net.outputs.private_subnet_ids
  kms_key_arn = dependency.logs.outputs.kms_key_arn
}

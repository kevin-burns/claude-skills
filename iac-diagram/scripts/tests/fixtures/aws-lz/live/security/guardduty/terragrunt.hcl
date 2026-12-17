include "root" {
  path = find_in_parent_folders("root.hcl")
}

terraform { source = "../../../modules/guardduty" }
dependency "logs" { config_path = "../log-archive" }
inputs = { log_bucket_arn = dependency.logs.outputs.bucket_arn }

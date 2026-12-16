include "root" {
  path = find_in_parent_folders("root.hcl")
}

terraform { source = "../../../modules/hub-network" }
dependency "law" { config_path = "../../management/log-analytics" }
inputs = { log_analytics_workspace_id = dependency.law.outputs.workspace_id }

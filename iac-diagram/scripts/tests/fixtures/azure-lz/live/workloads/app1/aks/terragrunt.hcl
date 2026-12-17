include "root" {
  path = find_in_parent_folders("root.hcl")
}

terraform { source = "../../../../modules/aks" }
dependency "net" { config_path = "../network" }
dependency "kv" { config_path = "../keyvault" }
dependency "law" { config_path = "../../../management/log-analytics" }
inputs = {
  subnet_id                  = dependency.net.outputs.aks_subnet_id
  key_vault_id               = dependency.kv.outputs.key_vault_id
  log_analytics_workspace_id = dependency.law.outputs.workspace_id
}

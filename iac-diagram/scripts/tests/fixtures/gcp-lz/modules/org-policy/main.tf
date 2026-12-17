variable "region" { type = string }
resource "google_folder" "workloads" {
  display_name = "Workloads"
  parent       = "organizations/000000000000"
}
resource "google_org_policy_policy" "no_external_ip" {
  name   = "${google_folder.workloads.name}/policies/compute.vmExternalIpAccess"
  parent = google_folder.workloads.name
  spec {
    rules {
      deny_all = "TRUE"
    }
  }
}
resource "google_folder_iam_member" "viewer" {
  folder = google_folder.workloads.name
  role   = "roles/viewer"
  member = "group:platform@example.com"
}

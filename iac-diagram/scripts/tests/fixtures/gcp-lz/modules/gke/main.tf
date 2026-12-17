variable "region" { type = string }
variable "network" { type = string }
variable "subnetwork" { type = string }
variable "kms_key_id" { type = string }
resource "google_service_account" "nodes" {
  account_id = "gke-nodes"
}
resource "google_container_cluster" "this" {
  name                     = "app1"
  location                 = var.region
  network                  = var.network
  subnetwork               = var.subnetwork
  remove_default_node_pool = true
  initial_node_count       = 1
  database_encryption {
    state    = "ENCRYPTED"
    key_name = var.kms_key_id
  }
}
resource "google_container_node_pool" "system" {
  name     = "system"
  cluster  = google_container_cluster.this.id
  location = var.region
  node_config {
    service_account = google_service_account.nodes.email
  }
}

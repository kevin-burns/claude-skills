variable "region" { type = string }
resource "google_compute_network" "shared" {
  name                    = "shared"
  auto_create_subnetworks = false
}
resource "google_compute_subnetwork" "gke" {
  name          = "gke"
  region        = var.region
  network       = google_compute_network.shared.id
  ip_cidr_range = "10.30.0.0/20"
}
resource "google_compute_subnetwork" "data" {
  name          = "data"
  region        = var.region
  network       = google_compute_network.shared.id
  ip_cidr_range = "10.30.16.0/20"
}
resource "google_compute_router" "edge" {
  name    = "edge"
  region  = var.region
  network = google_compute_network.shared.id
}
resource "google_compute_router_nat" "edge" {
  name                               = "edge"
  router                             = google_compute_router.edge.name
  region                             = var.region
  nat_ip_allocate_option             = "AUTO_ONLY"
  source_subnetwork_ip_ranges_to_nat = "ALL_SUBNETWORKS_ALL_IP_RANGES"
}
output "network_id" { value = google_compute_network.shared.id }
output "subnetwork_id" { value = google_compute_subnetwork.gke.id }

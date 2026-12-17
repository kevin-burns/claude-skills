variable "region" { type = string }
resource "google_kms_key_ring" "platform" {
  name     = "platform"
  location = var.region
}
resource "google_kms_crypto_key" "data" {
  name     = "data"
  key_ring = google_kms_key_ring.platform.id
}
output "key_id" { value = google_kms_crypto_key.data.id }

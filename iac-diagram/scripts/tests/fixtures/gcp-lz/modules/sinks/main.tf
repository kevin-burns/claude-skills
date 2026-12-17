variable "region" { type = string }
variable "kms_key_id" { type = string }
resource "google_storage_bucket" "audit" {
  name     = "example-org-audit-logs"
  location = var.region
  encryption {
    default_kms_key_name = var.kms_key_id
  }
}
resource "google_logging_organization_sink" "audit" {
  name        = "audit"
  org_id      = "000000000000"
  destination = "storage.googleapis.com/${google_storage_bucket.audit.name}"
}
resource "google_monitoring_notification_channel" "ops" {
  display_name = "ops"
  type         = "email"
  labels       = { email_address = "ops@example.com" }
}

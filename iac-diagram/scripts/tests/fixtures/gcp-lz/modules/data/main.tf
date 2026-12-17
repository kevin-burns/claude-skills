variable "region" { type = string }
variable "network" { type = string }
variable "kms_key_id" { type = string }
resource "google_sql_database_instance" "this" {
  name                = "app1"
  region              = var.region
  database_version    = "POSTGRES_16"
  encryption_key_name = var.kms_key_id
  settings {
    tier = "db-custom-2-7680"
    ip_configuration {
      private_network = var.network
    }
  }
}
resource "google_bigquery_dataset" "analytics" {
  dataset_id = "app1_analytics"
  location   = var.region
}
resource "google_pubsub_topic" "events" {
  name = "app1-events"
}

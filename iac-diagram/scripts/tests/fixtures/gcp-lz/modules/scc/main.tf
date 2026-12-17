variable "region" { type = string }
resource "google_scc_notification_config" "findings" {
  config_id    = "findings"
  organization = "000000000000"
  pubsub_topic = "projects/example-sec/topics/scc"
  streaming_config {
    filter = "state = \"ACTIVE\""
  }
}

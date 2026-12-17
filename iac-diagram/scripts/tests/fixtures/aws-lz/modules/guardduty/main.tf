variable "region" { type = string }
variable "log_bucket_arn" { type = string }
resource "aws_guardduty_detector" "this" {
  enable = true
}
resource "aws_guardduty_publishing_destination" "logs" {
  detector_id     = aws_guardduty_detector.this.id
  destination_arn = var.log_bucket_arn
  kms_key_arn     = "arn:aws:kms:eu-central-1:111111111111:key/example"
}
resource "aws_securityhub_account" "this" {}

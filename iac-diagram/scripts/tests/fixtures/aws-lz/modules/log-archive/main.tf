variable "region" { type = string }
resource "aws_kms_key" "logs" {
  description         = "log archive key"
  enable_key_rotation = true
}
resource "aws_kms_alias" "logs" {
  name          = "alias/log-archive"
  target_key_id = aws_kms_key.logs.key_id
}
resource "aws_s3_bucket" "trail" {
  bucket = "example-org-cloudtrail"
}
resource "aws_s3_bucket_server_side_encryption_configuration" "trail" {
  bucket = aws_s3_bucket.trail.id
  rule {
    apply_server_side_encryption_by_default {
      sse_algorithm     = "aws:kms"
      kms_master_key_id = aws_kms_key.logs.arn
    }
  }
}
resource "aws_cloudtrail" "org" {
  name                  = "org-trail"
  s3_bucket_name        = aws_s3_bucket.trail.id
  kms_key_id            = aws_kms_key.logs.arn
  is_organization_trail = true
}
output "bucket_arn" { value = aws_s3_bucket.trail.arn }
output "kms_key_arn" { value = aws_kms_key.logs.arn }

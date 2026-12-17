variable "region" { type = string }
variable "subnet_ids" { type = list(string) }
variable "kms_key_arn" { type = string }
resource "aws_db_subnet_group" "this" {
  name       = "app1"
  subnet_ids = var.subnet_ids
}
resource "aws_db_instance" "this" {
  identifier           = "app1"
  engine               = "postgres"
  instance_class       = "db.m6g.large"
  allocated_storage    = 50
  db_subnet_group_name = aws_db_subnet_group.this.name
  kms_key_id           = var.kms_key_arn
  storage_encrypted    = true
}
resource "aws_dynamodb_table" "sessions" {
  name         = "app1-sessions"
  billing_mode = "PAY_PER_REQUEST"
  hash_key     = "id"
  server_side_encryption {
    enabled     = true
    kms_key_arn = var.kms_key_arn
  }
}
resource "aws_s3_bucket" "assets" {
  bucket = "example-app1-assets"
}

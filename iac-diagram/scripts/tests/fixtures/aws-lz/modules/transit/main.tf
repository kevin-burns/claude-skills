variable "region" { type = string }
resource "aws_ec2_transit_gateway" "this" {
  description = "shared transit gateway"
}
output "transit_gateway_id" { value = aws_ec2_transit_gateway.this.id }

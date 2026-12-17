variable "region" { type = string }
variable "transit_gateway_id" { type = string }
resource "aws_vpc" "spoke" {
  cidr_block = "10.20.0.0/16"
}
resource "aws_subnet" "private_a" {
  vpc_id     = aws_vpc.spoke.id
  cidr_block = "10.20.1.0/24"
}
resource "aws_subnet" "private_b" {
  vpc_id     = aws_vpc.spoke.id
  cidr_block = "10.20.2.0/24"
}
resource "aws_ec2_transit_gateway_vpc_attachment" "spoke" {
  transit_gateway_id = var.transit_gateway_id
  vpc_id             = aws_vpc.spoke.id
  subnet_ids         = [aws_subnet.private_a.id, aws_subnet.private_b.id]
}
resource "aws_route_table" "private" {
  vpc_id = aws_vpc.spoke.id
}
resource "aws_route_table_association" "a" {
  subnet_id      = aws_subnet.private_a.id
  route_table_id = aws_route_table.private.id
}
output "private_subnet_ids" { value = [aws_subnet.private_a.id, aws_subnet.private_b.id] }

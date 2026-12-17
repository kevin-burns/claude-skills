variable "region" { type = string }
variable "subnet_ids" { type = list(string) }
variable "kms_key_arn" { type = string }
resource "aws_iam_role" "cluster" {
  name               = "eks-cluster"
  assume_role_policy = jsonencode({ Version = "2012-10-17", Statement = [] })
}
resource "aws_iam_role_policy_attachment" "cluster" {
  role       = aws_iam_role.cluster.name
  policy_arn = "arn:aws:iam::aws:policy/AmazonEKSClusterPolicy"
}
resource "aws_eks_cluster" "this" {
  name     = "app1"
  role_arn = aws_iam_role.cluster.arn
  vpc_config {
    subnet_ids = var.subnet_ids
  }
  encryption_config {
    resources = ["secrets"]
    provider {
      key_arn = var.kms_key_arn
    }
  }
}
resource "aws_eks_node_group" "system" {
  cluster_name  = aws_eks_cluster.this.name
  node_role_arn = aws_iam_role.cluster.arn
  subnet_ids    = var.subnet_ids
  scaling_config {
    desired_size = 3
    max_size     = 4
    min_size     = 2
  }
}

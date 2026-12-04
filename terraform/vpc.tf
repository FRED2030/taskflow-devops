locals {
  name = "taskflow-${var.environment}"
  azs  = slice(data.aws_availability_zones.available.names, 0, 3)
}

data "aws_availability_zones" "available" {
  state = "available"
}

data "aws_caller_identity" "current" {}

# 3 AZs: public subnets for the ALB, private subnets for nodes, isolated subnets for RDS
module "vpc" {
  source  = "terraform-aws-modules/vpc/aws"
  version = "~> 6.9"

  name = local.name
  cidr = var.vpc_cidr
  azs  = local.azs

  private_subnets  = [for i, _ in local.azs : cidrsubnet(var.vpc_cidr, 4, i)]      # 10.20.0.0/20 ...
  public_subnets   = [for i, _ in local.azs : cidrsubnet(var.vpc_cidr, 8, i + 48)] # 10.20.48.0/24 ...
  database_subnets = [for i, _ in local.azs : cidrsubnet(var.vpc_cidr, 8, i + 56)] # 10.20.56.0/24 ...

  create_database_subnet_group = true

  enable_nat_gateway   = true
  single_nat_gateway   = var.environment != "prod" # one NAT saves cost outside prod
  enable_dns_hostnames = true

  public_subnet_tags = {
    "kubernetes.io/role/elb" = 1
  }
  private_subnet_tags = {
    "kubernetes.io/role/internal-elb" = 1
  }
}

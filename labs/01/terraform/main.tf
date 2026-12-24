terraform {
  required_version = ">= 1.7, < 2.0"
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 6.0"
    }
  }
}

provider "aws" {
  region = var.region
  default_tags {
    tags = {
      Project   = "nt548-labs"
      ManagedBy = "Terraform"
    }
  }
}

data "aws_availability_zones" "current" {
  state = "available"
}

data "aws_ssm_parameter" "al2023" {
  name = "/aws/service/ami-amazon-linux-latest/al2023-ami-kernel-default-x86_64"
}

module "network" {
  source = "./modules/network"
  name   = var.name
  az     = data.aws_availability_zones.current.names[0]
}

module "security" {
  source        = "./modules/security"
  name          = var.name
  vpc_id        = module.network.vpc_id
  operator_cidr = var.operator_cidr
}

module "compute" {
  source                = "./modules/compute"
  name                  = var.name
  ami_id                = nonsensitive(data.aws_ssm_parameter.al2023.value)
  instance_type         = var.instance_type
  operator_public_key   = var.operator_public_key
  instance_profile_name = var.instance_profile_name
  subnets               = module.network.subnets
  security_groups       = module.security.security_groups
  depends_on            = [module.network]
}

output "vpc_id" {
  value = module.network.vpc_id
}

output "public_subnet_id" {
  value = module.network.subnets.public
}

output "private_subnet_id" {
  value = module.network.subnets.private
}

output "public_route_table_id" {
  value = module.network.route_tables.public
}

output "private_route_table_id" {
  value = module.network.route_tables.private
}

output "internet_gateway_id" {
  value = module.network.internet_gateway_id
}

output "nat_gateway_id" {
  value = module.network.nat_gateway_id
}

output "default_security_group_id" {
  value = module.security.default_security_group_id
}

output "public_security_group_id" {
  value = module.security.security_groups.public
}

output "private_security_group_id" {
  value = module.security.security_groups.private
}

output "public_instance_id" {
  value = module.compute.instances.public
}

output "private_instance_id" {
  value = module.compute.instances.private
}

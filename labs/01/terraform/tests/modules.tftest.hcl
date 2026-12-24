# Check the wiring of each module with a mock provider. No AWS account is needed.
mock_provider "aws" {}

run "network" {
  command = apply
  module {
    source = "./modules/network"
  }
  variables {
    name = "test"
    az   = "us-east-1a"
  }
  assert {
    condition     = aws_vpc.lab.cidr_block == "10.54.0.0/16" && aws_subnet.lab["public"].cidr_block == "10.54.1.0/24" && aws_subnet.lab["private"].cidr_block == "10.54.2.0/24"
    error_message = "Wrong CIDR."
  }
  assert {
    condition     = aws_route.internet.gateway_id == aws_internet_gateway.public.id && aws_route.internet.route_table_id == aws_route_table_association.lab["public"].route_table_id
    error_message = "Public subnet must use the IGW."
  }
  assert {
    condition     = aws_route.nat.nat_gateway_id == aws_nat_gateway.public.id && aws_route.nat.route_table_id == aws_route_table_association.lab["private"].route_table_id
    error_message = "Private subnet must use the NAT gateway."
  }
  assert {
    condition     = aws_nat_gateway.public.subnet_id == aws_subnet.lab["public"].id
    error_message = "NAT must be in the public subnet."
  }
}

run "security" {
  command = apply
  module {
    source = "./modules/security"
  }
  variables {
    name          = "test"
    vpc_id        = "vpc-12345678"
    operator_cidr = "203.0.113.20/32"
  }
  assert {
    condition     = length(aws_default_security_group.lab.ingress) == 0 && length(aws_default_security_group.lab.egress) == 0
    error_message = "Default SG must be empty."
  }
  assert {
    condition     = aws_security_group_rule.operator.cidr_blocks == tolist(["203.0.113.20/32"]) && aws_security_group_rule.operator.from_port == 22 && aws_security_group_rule.operator.to_port == 22
    error_message = "Public SSH must accept only the operator /32."
  }
  assert {
    condition     = aws_security_group_rule.bastion.source_security_group_id == aws_security_group.ec2["public"].id && aws_security_group_rule.bastion.cidr_blocks == null
    error_message = "Private SSH must come only from the public SG."
  }
}

run "compute" {
  command = plan
  module {
    source = "./modules/compute"
  }
  variables {
    name                  = "test"
    ami_id                = "ami-0123456789abcdef0"
    instance_type         = "t3.micro"
    operator_public_key   = "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIK8VlMi1skV5uj0A+j/oG83XzXjOnqoXZRcjvTSLJspS lab-static-test"
    instance_profile_name = "LabInstanceProfile"
    subnets               = { public = "subnet-11111111", private = "subnet-22222222" }
    security_groups       = { public = "sg-11111111", private = "sg-22222222" }
  }
  assert {
    condition     = aws_instance.ec2["public"].associate_public_ip_address && !aws_instance.ec2["private"].associate_public_ip_address
    error_message = "Only the public instance may have a public IPv4."
  }
  assert {
    condition     = alltrue([for i in aws_instance.ec2 : i.metadata_options[0].http_tokens == "required" && i.root_block_device[0].encrypted])
    error_message = "IMDSv2 and EBS encryption are required."
  }
}

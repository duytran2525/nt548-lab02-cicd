mock_provider "aws" {
  mock_data "aws_availability_zones" {
    defaults = { names = ["us-east-1a"] }
  }

  mock_data "aws_ssm_parameter" {
    defaults = { value = "ami-0123456789abcdef0" }
  }
}

variables {
  operator_cidr       = "203.0.113.20/32"
  operator_public_key = "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIK8VlMi1skV5uj0A+j/oG83XzXjOnqoXZRcjvTSLJspS lab-static-test"
}

run "secure_topology" {
  command = plan

  assert {
    condition     = var.region == "us-east-1"
    error_message = "The lab defaults to the Academy region."
  }
}

run "reject_public_ssh_from_world" {
  command = plan

  variables {
    operator_cidr = "0.0.0.0/0"
  }

  expect_failures = [var.operator_cidr]
}

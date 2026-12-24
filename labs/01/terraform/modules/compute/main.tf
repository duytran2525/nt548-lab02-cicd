variable "name" {
  type = string
}

variable "ami_id" {
  type = string
}

variable "instance_type" {
  type = string
}

variable "operator_public_key" {
  type = string
}

variable "instance_profile_name" {
  type = string
}

variable "subnets" {
  type = map(string)
}

variable "security_groups" {
  type = map(string)
}

resource "aws_key_pair" "operator" {
  key_name   = var.name
  public_key = trimspace(var.operator_public_key)
  tags       = { Name = var.name }
}

resource "aws_instance" "ec2" {
  for_each                    = toset(["public", "private"])
  ami                         = var.ami_id
  instance_type               = var.instance_type
  key_name                    = aws_key_pair.operator.key_name
  subnet_id                   = var.subnets[each.key]
  vpc_security_group_ids      = [var.security_groups[each.key]]
  iam_instance_profile        = var.instance_profile_name
  associate_public_ip_address = each.key == "public"

  metadata_options {
    http_tokens                 = "required"
    http_put_response_hop_limit = 1
  }

  root_block_device {
    encrypted             = true
    volume_type           = "gp3"
    volume_size           = 8
    delete_on_termination = true
  }

  credit_specification {
    cpu_credits = "standard"
  }

  tags = { Name = "${var.name}-${each.key}" }
}

output "instances" {
  value = { for key, instance in aws_instance.ec2 : key => instance.id }
}

variable "name" {
  type = string
}

variable "az" {
  type = string
}

resource "aws_vpc" "lab" {
  cidr_block           = "10.54.0.0/16"
  enable_dns_support   = true
  enable_dns_hostnames = true
  tags                 = { Name = var.name }
}

resource "aws_subnet" "lab" {
  for_each                = { public = "10.54.1.0/24", private = "10.54.2.0/24" }
  vpc_id                  = aws_vpc.lab.id
  availability_zone       = var.az
  cidr_block              = each.value
  map_public_ip_on_launch = false
  tags                    = { Name = "${var.name}-${each.key}" }
}

resource "aws_internet_gateway" "public" {
  vpc_id = aws_vpc.lab.id
  tags   = { Name = "${var.name}-igw" }
}

resource "aws_eip" "nat" {
  domain = "vpc"
  tags   = { Name = "${var.name}-nat-eip" }
}

resource "aws_nat_gateway" "public" {
  allocation_id = aws_eip.nat.id
  subnet_id     = aws_subnet.lab["public"].id
  depends_on    = [aws_internet_gateway.public]
  tags          = { Name = "${var.name}-nat" }
}

resource "aws_route_table" "lab" {
  for_each = aws_subnet.lab
  vpc_id   = aws_vpc.lab.id
  tags     = { Name = "${var.name}-${each.key}" }
}

resource "aws_route" "internet" {
  route_table_id         = aws_route_table.lab["public"].id
  destination_cidr_block = "0.0.0.0/0"
  gateway_id             = aws_internet_gateway.public.id
}

resource "aws_route" "nat" {
  route_table_id         = aws_route_table.lab["private"].id
  destination_cidr_block = "0.0.0.0/0"
  nat_gateway_id         = aws_nat_gateway.public.id
}

resource "aws_route_table_association" "lab" {
  for_each       = aws_subnet.lab
  subnet_id      = each.value.id
  route_table_id = aws_route_table.lab[each.key].id
}

output "vpc_id" {
  value = aws_vpc.lab.id
}

output "subnets" {
  value = { for key, subnet in aws_subnet.lab : key => subnet.id }
}

output "route_tables" {
  value = { for key, table in aws_route_table.lab : key => table.id }
}

output "internet_gateway_id" {
  value = aws_internet_gateway.public.id
}

output "nat_gateway_id" {
  value = aws_nat_gateway.public.id
}

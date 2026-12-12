data "aws_availability_zones" "available" {
  state = "available"
}

locals {
  azs = slice(data.aws_availability_zones.available.names, 0, min(2, length(data.aws_availability_zones.available.names)))
}

resource "aws_vpc" "sandbox" {
  cidr_block           = "10.42.0.0/16"
  enable_dns_hostnames = true
  enable_dns_support   = true

  tags = {
    Name = "${var.name_prefix}-vpc"
  }
}

resource "aws_internet_gateway" "sandbox" {
  vpc_id = aws_vpc.sandbox.id

  tags = {
    Name = "${var.name_prefix}-igw"
  }
}

# Public subnets avoid NAT Gateway hourly charges (~$32/mo) while keeping zero inbound ports open.
resource "aws_subnet" "public" {
  count                   = length(local.azs)
  vpc_id                  = aws_vpc.sandbox.id
  cidr_block              = cidrsubnet(aws_vpc.sandbox.cidr_block, 8, count.index + 1)
  availability_zone       = local.azs[count.index]
  map_public_ip_on_launch = true

  tags = {
    Name = "${var.name_prefix}-public-${count.index + 1}"
  }
}

resource "aws_route_table" "public" {
  vpc_id = aws_vpc.sandbox.id

  route {
    cidr_block = "0.0.0.0/0"
    gateway_id = aws_internet_gateway.sandbox.id
  }

  tags = {
    Name = "${var.name_prefix}-public-rt"
  }
}

resource "aws_route_table_association" "public" {
  count          = length(aws_subnet.public)
  subnet_id      = aws_subnet.public[count.index].id
  route_table_id = aws_route_table.public.id
}

# Zero-ingress security group: no SSH or HTTP ports exposed; access instances via SSM Session Manager.
resource "aws_security_group" "targets" {
  name        = "${var.name_prefix}-targets-sg"
  description = "Zero-ingress security group for Chaos Monkey sandbox EC2 instances and ECS tasks"
  vpc_id      = aws_vpc.sandbox.id

  egress {
    description = "Allow outbound traffic for SSM, CloudWatch Agent, AL2023 repos, and Public ECR"
    from_port   = 0
    to_port     = 0
    protocol    = "-1"
    cidr_blocks = ["0.0.0.0/0"]
  }

  tags = {
    Name = "${var.name_prefix}-targets-sg"
  }
}

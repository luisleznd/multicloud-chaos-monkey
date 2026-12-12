data "aws_ssm_parameter" "al2023_ami" {
  name = "/aws/service/ami-amazon-linux-latest/al2023-ami-kernel-default-x86_64"
}

resource "aws_iam_role" "ec2_role" {
  name = "${var.name_prefix}-ec2-role"

  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Principal = { Service = "ec2.amazonaws.com" }
      Action    = "sts:AssumeRole"
    }]
  })
}

resource "aws_iam_role_policy_attachment" "ec2_ssm" {
  role       = aws_iam_role.ec2_role.name
  policy_arn = "arn:aws:iam::aws:policy/AmazonSSMManagedInstanceCore"
}

resource "aws_iam_role_policy_attachment" "ec2_cw_agent" {
  role       = aws_iam_role.ec2_role.name
  policy_arn = "arn:aws:iam::aws:policy/CloudWatchAgentServerPolicy"
}

resource "aws_iam_instance_profile" "ec2_profile" {
  name = "${var.name_prefix}-ec2-profile"
  role = aws_iam_role.ec2_role.name
}

resource "aws_launch_template" "sandbox" {
  name_prefix            = "${var.name_prefix}-lt-"
  image_id               = data.aws_ssm_parameter.al2023_ami.value
  instance_type          = var.ec2_instance_type
  vpc_security_group_ids = [aws_security_group.targets.id]
  update_default_version = true

  iam_instance_profile {
    arn = aws_iam_instance_profile.ec2_profile.arn
  }

  metadata_options {
    http_endpoint               = "enabled"
    http_tokens                 = "required"
    http_put_response_hop_limit = 1
  }

  block_device_mappings {
    device_name = "/dev/xvda"

    ebs {
      volume_size           = 8
      volume_type           = "gp3"
      encrypted             = true
      delete_on_termination = true
    }
  }

  user_data = base64encode(templatefile("${path.module}/user_data.sh.tftpl", {
    name_prefix = var.name_prefix
  }))

  tag_specifications {
    resource_type = "instance"
    tags = {
      Name          = "${var.name_prefix}-ec2"
      chaos-enabled = "true"
      Environment   = "chaos-sandbox"
    }
  }

  tag_specifications {
    resource_type = "volume"
    tags = {
      Name        = "${var.name_prefix}-ec2-root"
      Environment = "chaos-sandbox"
    }
  }
}

resource "aws_autoscaling_group" "sandbox" {
  name                      = "${var.name_prefix}-asg"
  desired_capacity          = var.asg_desired_capacity
  min_size                  = var.asg_min_size
  max_size                  = var.asg_max_size
  vpc_zone_identifier       = aws_subnet.public[*].id
  health_check_type         = "EC2"
  health_check_grace_period = 120
  force_delete              = true

  launch_template {
    id      = aws_launch_template.sandbox.id
    version = "$Latest"
  }

  tag {
    key                 = "Name"
    value               = "${var.name_prefix}-ec2"
    propagate_at_launch = true
  }

  tag {
    key                 = "chaos-enabled"
    value               = "true"
    propagate_at_launch = true
  }

  tag {
    key                 = "Environment"
    value               = "chaos-sandbox"
    propagate_at_launch = true
  }

  lifecycle {
    create_before_destroy = true
  }
}

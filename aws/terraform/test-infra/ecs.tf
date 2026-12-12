resource "aws_ecs_cluster" "sandbox" {
  count = var.enable_ecs ? 1 : 0
  name  = "${var.name_prefix}-cluster"

  setting {
    name  = "containerInsights"
    value = "disabled"
  }
}

resource "aws_cloudwatch_log_group" "ecs_worker" {
  count             = var.enable_ecs ? 1 : 0
  name              = "/ecs/${var.name_prefix}-worker"
  retention_in_days = 7
}

resource "aws_iam_role" "ecs_execution" {
  count = var.enable_ecs ? 1 : 0
  name  = "${var.name_prefix}-ecs-execution-role"

  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Principal = { Service = "ecs-tasks.amazonaws.com" }
      Action    = "sts:AssumeRole"
    }]
  })
}

resource "aws_iam_role_policy_attachment" "ecs_execution_policy" {
  count      = var.enable_ecs ? 1 : 0
  role       = aws_iam_role.ecs_execution[0].name
  policy_arn = "arn:aws:iam::aws:policy/service-role/AmazonECSTaskExecutionRolePolicy"
}

resource "aws_ecs_task_definition" "worker" {
  count                    = var.enable_ecs ? 1 : 0
  family                   = "${var.name_prefix}-worker"
  network_mode             = "awsvpc"
  requires_compatibilities = ["FARGATE"]
  cpu                      = "256"
  memory                   = "512"
  execution_role_arn       = aws_iam_role.ecs_execution[0].arn

  container_definitions = jsonencode([{
    name      = "worker"
    image     = "public.ecr.aws/nginx/nginx:alpine"
    essential = true
    logConfiguration = {
      logDriver = "awslogs"
      options = {
        "awslogs-group"         = aws_cloudwatch_log_group.ecs_worker[0].name
        "awslogs-region"        = var.aws_region
        "awslogs-stream-prefix" = "worker"
      }
    }
  }])
}

resource "aws_ecs_service" "worker" {
  count           = var.enable_ecs ? 1 : 0
  name            = "${var.name_prefix}-worker"
  cluster         = aws_ecs_cluster.sandbox[0].id
  task_definition = aws_ecs_task_definition.worker[0].arn
  desired_count   = var.ecs_desired_count
  launch_type     = "FARGATE"
  # Required so ecs:DescribeTasks(..., include=["TAGS"]) sees chaos-enabled=true on every Fargate task.
  propagate_tags = "SERVICE"

  network_configuration {
    subnets          = aws_subnet.public[*].id
    security_groups  = [aws_security_group.targets.id]
    assign_public_ip = true
  }

  tags = {
    "chaos-enabled" = "true"
    Environment     = "chaos-sandbox"
  }

  depends_on = [aws_iam_role_policy_attachment.ecs_execution_policy]
}

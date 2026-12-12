data "archive_file" "lambda_zip" {
  count       = var.deploy_chaos_monkey ? 1 : 0
  type        = "zip"
  source_file = "${path.module}/../../lambda_function.py"
  output_path = "${path.module}/chaos_monkey.zip"
}

resource "aws_cloudwatch_log_group" "chaos_lambda" {
  count             = var.deploy_chaos_monkey ? 1 : 0
  name              = "/aws/lambda/${var.lambda_function_name}"
  retention_in_days = 7
}

resource "aws_iam_role" "chaos_lambda_role" {
  count = var.deploy_chaos_monkey ? 1 : 0
  name  = "${var.name_prefix}-lambda-role"

  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Action    = "sts:AssumeRole"
      Effect    = "Allow"
      Principal = { Service = "lambda.amazonaws.com" }
    }]
  })
}

resource "aws_iam_role_policy_attachment" "chaos_basic_logs" {
  count      = var.deploy_chaos_monkey ? 1 : 0
  role       = aws_iam_role.chaos_lambda_role[0].name
  policy_arn = "arn:aws:iam::aws:policy/service-role/AWSLambdaBasicExecutionRole"
}

resource "aws_iam_role_policy" "chaos_guardrails" {
  count = var.deploy_chaos_monkey ? 1 : 0
  name  = "${var.name_prefix}-tag-enforced-policy"
  role  = aws_iam_role.chaos_lambda_role[0].id

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Effect = "Allow"
        Action = [
          "ec2:DescribeInstances",
          "autoscaling:DescribeAutoScalingGroups",
          "ecs:ListClusters",
          "ecs:ListTasks",
          "ecs:DescribeTasks",
          "ecs:DescribeServices"
        ]
        Resource = "*"
      },
      {
        Effect    = "Allow"
        Action    = ["ec2:TerminateInstances"]
        Resource  = "arn:aws:ec2:${var.aws_region}:${data.aws_caller_identity.current.account_id}:instance/*"
        Condition = { StringEquals = { "aws:ResourceTag/chaos-enabled" = "true" } }
      },
      {
        Effect    = "Allow"
        Action    = ["ecs:StopTask"]
        Resource  = "arn:aws:ecs:${var.aws_region}:${data.aws_caller_identity.current.account_id}:task/*"
        Condition = { StringEquals = { "aws:ResourceTag/chaos-enabled" = "true" } }
      },
      {
        Effect   = "Allow"
        Action   = ["ssm:SendCommand"]
        Resource = "arn:aws:ssm:${var.aws_region}::document/AWS-RunShellScript"
      },
      {
        Effect    = "Allow"
        Action    = ["ssm:SendCommand"]
        Resource  = "arn:aws:ec2:${var.aws_region}:${data.aws_caller_identity.current.account_id}:instance/*"
        Condition = { StringEquals = { "aws:ResourceTag/chaos-enabled" = "true" } }
      },
      {
        Effect   = "Allow"
        Action   = ["iam:CreateUser", "iam:DeleteUser", "iam:TagUser"]
        Resource = "arn:aws:iam::${data.aws_caller_identity.current.account_id}:user/chaos-canary-audit-user"
      }
    ]
  })
}

resource "aws_lambda_function" "chaos_monkey" {
  count            = var.deploy_chaos_monkey ? 1 : 0
  filename         = data.archive_file.lambda_zip[0].output_path
  function_name    = var.lambda_function_name
  role             = aws_iam_role.chaos_lambda_role[0].arn
  handler          = "lambda_function.lambda_handler"
  runtime          = "python3.12"
  timeout          = 30
  source_code_hash = data.archive_file.lambda_zip[0].output_base64sha256

  environment {
    variables = {
      LEASHED               = var.leashed
      OPERATOR_TIMEZONE     = var.operator_timezone
      WINDOW_START          = var.window_start
      WINDOW_END            = var.window_end
      ALLOW_WEEKENDS        = var.allow_weekends
      MIN_HEALTHY_INSTANCES = var.min_healthy_instances
      MAX_BLAST_PERCENT     = var.max_blast_percent
      STRESS_LEVEL          = "1"
      STEALTH_MODE          = "false"
      ECS_CLUSTER           = var.enable_ecs ? aws_ecs_cluster.sandbox[0].name : ""
      SLACK_WEBHOOK_URL     = var.slack_webhook_url
      TEAMS_WEBHOOK_URL     = var.teams_webhook_url
      PAGERDUTY_ROUTING_KEY = var.pagerduty_routing_key
    }
  }

  depends_on = [
    aws_cloudwatch_log_group.chaos_lambda,
    aws_iam_role_policy_attachment.chaos_basic_logs,
  ]
}

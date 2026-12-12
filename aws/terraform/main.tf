terraform {
  required_version = ">= 1.5.0"
  required_providers {
    aws     = { source = "hashicorp/aws", version = "~> 5.0" }
    archive = { source = "hashicorp/archive", version = "~> 2.4" }
  }
}

variable "aws_region" { default = "us-east-1" }
variable "operator_timezone" { default = "America/Cancun" }
variable "window_start" { default = "09:00" }
variable "window_end" { default = "16:00" }
variable "allow_weekends" { default = "false" }
variable "leashed" { default = "true" }
variable "slack_webhook_url" { default = "" }
variable "teams_webhook_url" { default = "" }
variable "pagerduty_routing_key" { default = "" }
variable "ecs_cluster" { default = "" }

provider "aws" { region = var.aws_region }
data "aws_caller_identity" "current" {}

data "archive_file" "lambda_zip" {
  type        = "zip"
  source_file = "${path.module}/../lambda_function.py"
  output_path = "${path.module}/chaos_monkey.zip"
}

resource "aws_iam_role" "chaos_lambda_role" {
  name = "aws-chaos-monkey-lambda-role"
  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{ Action = "sts:AssumeRole", Effect = "Allow", Principal = { Service = "lambda.amazonaws.com" } }]
  })
}

resource "aws_iam_role_policy_attachment" "basic_logs" {
  role       = aws_iam_role.chaos_lambda_role.name
  policy_arn = "arn:aws:iam::aws:policy/service-role/AWSLambdaBasicExecutionRole"
}

resource "aws_iam_role_policy" "chaos_guardrails" {
  name = "chaos-monkey-tag-enforced-policy"
  role = aws_iam_role.chaos_lambda_role.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      { Effect = "Allow", Action = ["ec2:DescribeInstances", "autoscaling:DescribeAutoScalingGroups", "ecs:ListClusters", "ecs:ListTasks", "ecs:DescribeTasks", "ecs:DescribeServices"], Resource = "*" },
      {
        Effect = "Allow", Action = ["ec2:TerminateInstances"],
        Resource = "arn:aws:ec2:${var.aws_region}:${data.aws_caller_identity.current.account_id}:instance/*",
        Condition = { StringEquals = { "aws:ResourceTag/chaos-enabled" = "true" } }
      },
      {
        Effect = "Allow", Action = ["ecs:StopTask"],
        Resource = "arn:aws:ecs:${var.aws_region}:${data.aws_caller_identity.current.account_id}:task/*",
        Condition = { StringEquals = { "aws:ResourceTag/chaos-enabled" = "true" } }
      },
      { Effect = "Allow", Action = ["ssm:SendCommand"], Resource = "arn:aws:ssm:${var.aws_region}::document/AWS-RunShellScript" },
      {
        Effect = "Allow", Action = ["ssm:SendCommand"],
        Resource = "arn:aws:ec2:${var.aws_region}:${data.aws_caller_identity.current.account_id}:instance/*",
        Condition = { StringEquals = { "aws:ResourceTag/chaos-enabled" = "true" } }
      },
      {
        Effect = "Allow", Action = ["iam:CreateUser", "iam:DeleteUser", "iam:TagUser"],
        Resource = "arn:aws:iam::${data.aws_caller_identity.current.account_id}:user/chaos-canary-audit-user"
      }
    ]
  })
}

resource "aws_lambda_function" "chaos_monkey" {
  filename         = data.archive_file.lambda_zip.output_path
  function_name    = "aws-chaos-monkey"
  role             = aws_iam_role.chaos_lambda_role.arn
  handler          = "lambda_function.lambda_handler"
  runtime          = "python3.12"
  timeout          = 30
  source_code_hash = data.archive_file.lambda_zip.output_base64sha256

  environment {
    variables = {
      LEASHED               = var.leashed
      OPERATOR_TIMEZONE     = var.operator_timezone
      WINDOW_START          = var.window_start
      WINDOW_END            = var.window_end
      ALLOW_WEEKENDS        = var.allow_weekends
      MIN_HEALTHY_INSTANCES = "2"
      MAX_BLAST_PERCENT     = "25"
      STRESS_LEVEL          = "1"
      STEALTH_MODE          = "false"
      ECS_CLUSTER           = var.ecs_cluster
      SLACK_WEBHOOK_URL     = var.slack_webhook_url
      TEAMS_WEBHOOK_URL     = var.teams_webhook_url
      PAGERDUTY_ROUTING_KEY = var.pagerduty_routing_key
    }
  }
}

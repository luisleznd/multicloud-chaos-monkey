variable "aws_region" {
  type        = string
  description = "Your AWS project's selected Region (confirm in AWS Settings > View all projects > Overview > Additional Info > Region)."

  validation {
    condition     = can(regex("^[a-z]{2}-[a-z-]+-[0-9]$", var.aws_region))
    error_message = "aws_region must be a valid AWS Region identifier such as us-east-1 or eu-north-1."
  }
}

variable "name_prefix" {
  type        = string
  default     = "chaos-sandbox"
  description = "Prefix applied to sandbox network, EC2, ECS, and IAM resources."
}

variable "ec2_instance_type" {
  type        = string
  default     = "t3.micro"
  description = "EC2 instance type for the chaos target Auto Scaling Group."
}

variable "asg_desired_capacity" {
  type        = number
  default     = 3
  description = "Desired EC2 instances in the sandbox ASG (3 allows 1 termination while enforcing MIN_HEALTHY_INSTANCES=2)."
}

variable "asg_min_size" {
  type        = number
  default     = 3
  description = "Minimum EC2 instances in the sandbox ASG so terminated instances are automatically replaced."
}

variable "asg_max_size" {
  type        = number
  default     = 4
  description = "Maximum EC2 instances in the sandbox ASG."
}

variable "enable_ecs" {
  type        = bool
  default     = true
  description = "Provision an ECS Fargate cluster and service tagged chaos-enabled=true for ecs_kill drills."
}

variable "ecs_desired_count" {
  type        = number
  default     = 3
  description = "Desired Fargate tasks in the sandbox ECS service (3 allows 1 stop while enforcing MIN_HEALTHY_INSTANCES=2)."
}

variable "deploy_chaos_monkey" {
  type        = bool
  default     = true
  description = "Deploy the aws-chaos-monkey Lambda pre-wired to this sandbox. Set to false if deployed separately via aws/terraform."
}

variable "lambda_function_name" {
  type        = string
  default     = "aws-chaos-monkey"
  description = "Lambda function name (defaults to aws-chaos-monkey to match chaos-cli)."
}

variable "leashed" {
  type        = string
  default     = "true"
  description = "Keep dry-run safety leash enabled on initial deploy (true = dry-run, false = live)."

  validation {
    condition     = contains(["true", "false"], var.leashed)
    error_message = "leashed must be \"true\" or \"false\"."
  }
}

variable "operator_timezone" {
  type        = string
  default     = "America/Cancun"
  description = "IANA operator timezone used by the Lambda business-hours gate."
}

variable "window_start" {
  type        = string
  default     = "09:00"
  description = "Business-hours window start (HH:MM in operator_timezone)."
}

variable "window_end" {
  type        = string
  default     = "16:00"
  description = "Business-hours window end (HH:MM in operator_timezone)."
}

variable "allow_weekends" {
  type        = string
  default     = "false"
  description = "Opt-in flag to allow drills on Saturday/Sunday (\"true\" or \"false\"). Keep \"false\" outside sandbox testing."

  validation {
    condition     = contains(["true", "false"], var.allow_weekends)
    error_message = "allow_weekends must be \"true\" or \"false\"."
  }
}

variable "min_healthy_instances" {
  type        = string
  default     = "2"
  description = "Minimum healthy EC2 instances / ECS tasks preserved per group."
}

variable "max_blast_percent" {
  type        = string
  default     = "25"
  description = "Maximum percentage of eligible targets affected per drill."
}

variable "slack_webhook_url" {
  type        = string
  default     = ""
  sensitive   = true
  description = "Optional Slack incoming webhook URL for drill notifications."
}

variable "teams_webhook_url" {
  type        = string
  default     = ""
  sensitive   = true
  description = "Optional Microsoft Teams webhook URL for drill notifications."
}

variable "pagerduty_routing_key" {
  type        = string
  default     = ""
  sensitive   = true
  description = "Optional PagerDuty Events API v2 routing key."
}

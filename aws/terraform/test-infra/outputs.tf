output "aws_region" {
  value       = var.aws_region
  description = "AWS Region where the chaos sandbox was deployed."
}

output "asg_name" {
  value       = aws_autoscaling_group.sandbox.name
  description = "Chaos-enabled EC2 Auto Scaling Group name."
}

output "ecs_cluster_name" {
  value       = var.enable_ecs ? aws_ecs_cluster.sandbox[0].name : null
  description = "Chaos-enabled ECS cluster name (null if enable_ecs = false)."
}

output "ecs_service_name" {
  value       = var.enable_ecs ? aws_ecs_service.worker[0].name : null
  description = "Chaos-enabled ECS Fargate service name (null if enable_ecs = false)."
}

output "lambda_function_name" {
  value       = var.deploy_chaos_monkey ? aws_lambda_function.chaos_monkey[0].function_name : null
  description = "Deployed Chaos Monkey Lambda function name."
}

output "quick_start_commands" {
  description = "Commands to verify targets, run dry-run and live drills, and tear down the sandbox."
  value       = <<-EOT
    export AWS_REGION=${var.aws_region}
    ${var.enable_ecs ? "export ECS_CLUSTER=${aws_ecs_cluster.sandbox[0].name}" : ""}

    # 1. Verify EC2, SSM, ECS, and dry-run drills (safe while LEASHED=true)
    ./aws/terraform/test-infra/verify-live.sh

    # 2. Disarm the leash when ready for live fault injection
    ./chaos-cli leash aws false --function-name ${var.lambda_function_name}

    # 3. Run live drills
    ./chaos-cli drill aws --fault latency --level 1 --function-name ${var.lambda_function_name}
    ./chaos-cli drill aws --fault stress --level 1 --function-name ${var.lambda_function_name}
    ./chaos-cli drill aws --fault observability --level 1 --function-name ${var.lambda_function_name}
    ./chaos-cli drill aws --fault termination --function-name ${var.lambda_function_name}
    ${var.enable_ecs ? "./chaos-cli drill aws --fault ecs_kill --level 1 --cluster ${aws_ecs_cluster.sandbox[0].name} --function-name ${var.lambda_function_name}" : ""}

    # 4. Tear down everything when finished to stop charges
    terraform -chdir=aws/terraform/test-infra destroy
  EOT
}

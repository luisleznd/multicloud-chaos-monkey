#!/usr/bin/env bash
set -euo pipefail
ACTION="${1:-}"; shift || true; REGION="${AWS_REGION:-us-east-1}"
case "$ACTION" in
  enable)      aws ec2 create-tags --region "$REGION" --resources "$@" --tags Key=chaos-enabled,Value=true ;;
  disable)     aws ec2 delete-tags --region "$REGION" --resources "$@" --tags Key=chaos-enabled ;;
  list)        aws ec2 describe-instances --region "$REGION" --filters "Name=tag:chaos-enabled,Values=true" "Name=instance-state-name,Values=running" --query "Reservations[].Instances[].[InstanceId,InstanceType]" --output table ;;
  ecs-enable)  for arn in "$@"; do aws ecs tag-resource --region "$REGION" --resource-arn "$arn" --tags key=chaos-enabled,value=true; done ;;
  ecs-disable) for arn in "$@"; do aws ecs untag-resource --region "$REGION" --resource-arn "$arn" --tag-keys chaos-enabled; done ;;
  ecs-list)
    CLUSTER="${1:-${ECS_CLUSTER:?Pass cluster name/ARN or set ECS_CLUSTER}}"
    TASKS=$(aws ecs list-tasks --region "$REGION" --cluster "$CLUSTER" --desired-status RUNNING --query "taskArns[]" --output text)
    if [ -n "$TASKS" ]; then
      aws ecs describe-tasks --region "$REGION" --cluster "$CLUSTER" --tasks $TASKS --include TAGS \
        --query "tasks[?tags[?key=='chaos-enabled' && value=='true']].[taskArn,group,launchType,lastStatus]" --output table
    else
      echo "No running tasks found in cluster: $CLUSTER"
    fi
    ;;
  *)           echo "Usage: $0 {enable|disable|list|ecs-enable|ecs-disable|ecs-list} [target ...]"; exit 1 ;;
esac

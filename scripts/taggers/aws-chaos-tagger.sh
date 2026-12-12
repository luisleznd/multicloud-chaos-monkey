#!/usr/bin/env bash
set -euo pipefail
ACTION="${1:-}"; shift || true; REGION="${AWS_REGION:-us-east-1}"
case "$ACTION" in
  enable)  aws ec2 create-tags --region "$REGION" --resources "$@" --tags Key=chaos-enabled,Value=true ;;
  disable) aws ec2 delete-tags --region "$REGION" --resources "$@" --tags Key=chaos-enabled ;;
  list)    aws ec2 describe-instances --region "$REGION" --filters "Name=tag:chaos-enabled,Values=true" "Name=instance-state-name,Values=running" --query "Reservations[].Instances[].[InstanceId,InstanceType]" --output table ;;
  *)       echo "Usage: $0 {enable|disable|list} [instance-id ...]"; exit 1 ;;
esac

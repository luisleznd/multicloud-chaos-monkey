#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../.." && pwd)"
REGION="${AWS_REGION:-${AWS_DEFAULT_REGION:-}}"
FUNCTION_NAME="${LAMBDA_FUNCTION_NAME:-aws-chaos-monkey}"
CLUSTER="${ECS_CLUSTER:-chaos-sandbox-cluster}"
RUN_SECURITY="${RUN_SECURITY:-false}"

if [ -z "$REGION" ]; then
  echo "Error: Set AWS_REGION to your project's selected Region (confirm in AWS Settings > View all projects > Overview > Additional Info > Region)." >&2
  exit 2
fi

export AWS_REGION="$REGION"

echo "=== 1. Verifying AWS identity & Region ==="
aws sts get-caller-identity --region "$REGION" --no-cli-pager
echo "Selected Region: $REGION"

echo ""
echo "=== 2. Checking enrolled EC2 targets (chaos-enabled=true) ==="
"$ROOT_DIR/chaos-cli" tag aws list

echo ""
echo "=== 3. Checking SSM managed node connectivity ==="
aws ssm describe-instance-information \
  --region "$REGION" \
  --query "InstanceInformationList[].[InstanceId,PingStatus,PlatformName,PlatformVersion]" \
  --output table \
  --no-cli-pager

echo ""
echo "=== 4. Checking enrolled ECS Fargate tasks (cluster: $CLUSTER) ==="
if aws ecs describe-clusters --region "$REGION" --clusters "$CLUSTER" --query "clusters[?status=='ACTIVE'].clusterName" --output text --no-cli-pager | grep -q .; then
  "$ROOT_DIR/chaos-cli" tag aws ecs-list "$CLUSTER"
  HAS_ECS=true
else
  echo "ECS cluster '$CLUSTER' not active (skipping ecs_kill check)."
  HAS_ECS=false
fi

echo ""
echo "=== 5. Checking Chaos Monkey Lambda leash state ==="
LEASH_STATE=$(aws lambda get-function-configuration \
  --region "$REGION" \
  --function-name "$FUNCTION_NAME" \
  --query "Environment.Variables.LEASHED" \
  --output text \
  --no-cli-pager)
echo "Function: $FUNCTION_NAME | LEASHED=$LEASH_STATE"

echo ""
echo "=== 6. Running smoke-test drills ==="
for fault in latency stress observability termination; do
  echo ""
  echo "--- Drill: $fault (level 1) ---"
  "$ROOT_DIR/chaos-cli" drill aws --fault "$fault" --level 1 --function-name "$FUNCTION_NAME"
  echo ""
done

if [ "$HAS_ECS" = "true" ]; then
  echo "--- Drill: ecs_kill (cluster: $CLUSTER, level 1) ---"
  "$ROOT_DIR/chaos-cli" drill aws --fault ecs_kill --level 1 --cluster "$CLUSTER" --function-name "$FUNCTION_NAME"
  echo ""
fi

if [ "$RUN_SECURITY" = "true" ]; then
  echo "--- Drill: security (IAM canary) ---"
  "$ROOT_DIR/chaos-cli" drill aws --fault security --level 1 --function-name "$FUNCTION_NAME"
  echo ""
else
  echo "Skipped 'security' drill (set RUN_SECURITY=true to test; note managed project SCPs may restrict iam:CreateUser)."
fi

echo "Done. If you are finished testing, run 'terraform -chdir=aws/terraform/test-infra destroy' to avoid ongoing charges."

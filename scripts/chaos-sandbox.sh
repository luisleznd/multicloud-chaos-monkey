#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
TF_DIR="$ROOT_DIR/aws/terraform/test-infra"
TFVARS="$TF_DIR/terraform.tfvars"
PATH="$HOME/.local/bin:$PATH"

ACTION="${1:-}"
shift || true

REGION_FLAG=""
EC2_ONLY="false"
ALLOW_WEEKENDS="false"
WAIT_READY="true"
AUTO_APPROVE="true"

while [[ $# -gt 0 ]]; do
  case "$1" in
    --region)
      REGION_FLAG="${2:?--region requires a value}"
      shift 2
      ;;
    --ec2-only)
      EC2_ONLY="true"
      shift
      ;;
    --allow-weekends)
      ALLOW_WEEKENDS="true"
      shift
      ;;
    --no-wait)
      WAIT_READY="false"
      shift
      ;;
    --interactive)
      AUTO_APPROVE="false"
      shift
      ;;
    -h|--help)
      ACTION="help"
      shift
      ;;
    *)
      echo "Unknown option: $1" >&2
      exit 2
      ;;
  esac
done

usage() {
  cat <<'EOF'
Usage: chaos-sandbox.sh <up|status|verify|down> [options]

Commands:
  up       Provision the AWS Chaos Monkey sandbox and wait for SSM/ECS readiness
  status   Show sandbox EC2 instances, SSM connectivity, ECS tasks, and Lambda leash state
  verify   Run dry-run/smoke verification against the deployed sandbox
  down     Destroy all sandbox AWS resources to stop charges

Options:
  --region <region>   AWS Region (defaults to AWS_REGION, ~/.aws/config, or terraform.tfvars)
  --ec2-only          Deploy EC2 ASG + Lambda only (sets enable_ecs = false)
  --allow-weekends    Enable weekend drills & 00:00-23:59 window for off-hours sandbox runs
  --no-wait           Skip waiting for SSM and ECS readiness after terraform apply
  --interactive       Prompt for Terraform approval instead of -auto-approve
EOF
}

if [[ -z "$ACTION" || "$ACTION" == "help" ]]; then
  usage
  exit 0
fi

# Prevent stale partial env credentials from overriding aws login profiles.
if [[ -n "${AWS_ACCESS_KEY_ID:-}" && -z "${AWS_SECRET_ACCESS_KEY:-}" ]]; then
  unset AWS_ACCESS_KEY_ID AWS_SECRET_ACCESS_KEY AWS_SESSION_TOKEN
fi

resolve_region() {
  if [[ -n "$REGION_FLAG" ]]; then
    echo "$REGION_FLAG"
    return
  fi
  if [[ -n "${AWS_REGION:-}" ]]; then
    echo "$AWS_REGION"
    return
  fi
  local cfg_region
  cfg_region="$(aws configure get region 2>/dev/null || true)"
  if [[ -n "$cfg_region" ]]; then
    echo "$cfg_region"
    return
  fi
  if [[ -f "$TFVARS" ]]; then
    local tf_region
    tf_region="$(awk -F'"' '/^[[:space:]]*aws_region[[:space:]]*=/ {print $2; exit}' "$TFVARS" || true)"
    if [[ -n "$tf_region" ]]; then
      echo "$tf_region"
      return
    fi
  fi
  echo "Error: Could not determine AWS Region." >&2
  echo "Pass --region <region> or run 'aws configure set region <region>' using your project's selected Region" >&2
  echo "(confirm in AWS Settings > View all projects > Overview > Additional Info > Region)." >&2
  exit 2
}

ensure_aws_auth() {
  if ! aws sts get-caller-identity --no-cli-pager >/dev/null 2>&1; then
    echo "Error: AWS CLI is not authenticated or your session expired." >&2
    echo "Run 'aws login' (or 'aws login --remote' on headless hosts) and try again." >&2
    exit 1
  fi
  # Bridge aws login sessions into Terraform provider env vars cleanly.
  if [[ -z "${AWS_SECRET_ACCESS_KEY:-}" ]]; then
    eval "$(aws configure export-credentials --format env)"
  fi
}

write_tfvars_if_needed() {
  local region="$1"
  if [[ ! -f "$TFVARS" || -n "$REGION_FLAG" || "$EC2_ONLY" == "true" || "$ALLOW_WEEKENDS" == "true" ]]; then
    local enable_ecs="true"
    [[ "$EC2_ONLY" == "true" ]] && enable_ecs="false"
    local win_start="09:00"
    local win_end="16:00"
    if [[ "$ALLOW_WEEKENDS" == "true" ]]; then
      win_start="00:00"
      win_end="23:59"
    fi
    cat > "$TFVARS" <<EOF
aws_region          = "$region"
enable_ecs          = $enable_ecs
deploy_chaos_monkey = true
leashed             = "true"
operator_timezone   = "America/Cancun"
window_start        = "$win_start"
window_end          = "$win_end"
allow_weekends      = "$ALLOW_WEEKENDS"
EOF
    echo "-> Wrote $TFVARS (region=$region, enable_ecs=$enable_ecs, allow_weekends=$ALLOW_WEEKENDS, leashed=true)"
  fi
}

wait_for_readiness() {
  local region="$1"
  local cluster="$2"
  echo "-> Waiting for EC2 instances to register Online in SSM (up to 4 minutes)..."
  for attempt in $(seq 1 24); do
    local ec2_ids
    ec2_ids="$(aws ec2 describe-instances --region "$region" \
      --filters "Name=tag:chaos-enabled,Values=true" "Name=tag:Environment,Values=chaos-sandbox" "Name=instance-state-name,Values=running" \
      --query "Reservations[].Instances[].InstanceId" --output text --no-cli-pager)"
    local ec2_count=0
    local ssm_online=0
    if [[ -n "$ec2_ids" ]]; then
      ec2_count="$(wc -w <<< "$ec2_ids")"
      local ec2_csv
      ec2_csv="$(tr -s '[:space:]' ',' <<< "$ec2_ids" | sed 's/^,//;s/,$//')"
      ssm_online="$(aws ssm describe-instance-information --region "$region" \
        --filters "Key=InstanceIds,Values=${ec2_csv}" \
        --query "length(InstanceInformationList[?PingStatus=='Online'])" --output text --no-cli-pager 2>/dev/null || echo 0)"
    fi
    local ecs_running="n/a"
    local ecs_ready="true"
    if [[ -n "$cluster" && "$cluster" != "null" ]]; then
      ecs_running="$(aws ecs describe-services --region "$region" --cluster "$cluster" --services chaos-sandbox-worker \
        --query "services[0].runningCount" --output text --no-cli-pager 2>/dev/null || echo 0)"
      [[ "$ecs_running" -ge 3 ]] || ecs_ready="false"
    fi
    echo "   [$attempt/24] EC2 running: $ec2_count | SSM Online: $ssm_online | ECS running: $ecs_running"
    if [[ "$ec2_count" -ge 3 && "$ssm_online" -ge 3 && "$ecs_ready" == "true" ]]; then
      echo "-> Sandbox is READY!"
      return 0
    fi
    sleep 10
  done
  echo "Warning: Timed out waiting for all targets; check './chaos-cli sandbox status'." >&2
}

show_status() {
  local region="$1"
  echo "=== AWS Sandbox Status ($region) ==="
  echo "-- EC2 chaos-enabled instances --"
  AWS_REGION="$region" "$ROOT_DIR/chaos-cli" tag aws list
  echo "-- SSM managed nodes --"
  aws ssm describe-instance-information --region "$region" \
    --query "InstanceInformationList[].[InstanceId,PingStatus,PlatformName]" --output table --no-cli-pager
  echo "-- ECS cluster & service --"
  if aws ecs describe-clusters --region "$region" --clusters chaos-sandbox-cluster \
      --query "clusters[?status=='ACTIVE'].clusterName" --output text --no-cli-pager | grep -q .; then
    aws ecs describe-services --region "$region" --cluster chaos-sandbox-cluster --services chaos-sandbox-worker \
      --query "services[].[serviceName,status,runningCount,desiredCount]" --output table --no-cli-pager
  else
    echo "ECS cluster 'chaos-sandbox-cluster' not active."
  fi
  echo "-- Chaos Monkey Lambda --"
  aws lambda get-function-configuration --region "$region" --function-name aws-chaos-monkey \
    --query "{Function:FunctionName,State:State,LEASHED:Environment.Variables.LEASHED,ALLOW_WEEKENDS:Environment.Variables.ALLOW_WEEKENDS,WINDOW:join('-', [Environment.Variables.WINDOW_START, Environment.Variables.WINDOW_END]),ECS_CLUSTER:Environment.Variables.ECS_CLUSTER}" \
    --output table --no-cli-pager 2>/dev/null || echo "Lambda 'aws-chaos-monkey' not deployed."
}

REGION="$(resolve_region)"
export AWS_REGION="$REGION"

case "$ACTION" in
  up)
    ensure_aws_auth
    write_tfvars_if_needed "$REGION"
    terraform -chdir="$TF_DIR" init -input=false
    if [[ "$AUTO_APPROVE" == "true" ]]; then
      terraform -chdir="$TF_DIR" apply -input=false -auto-approve
    else
      terraform -chdir="$TF_DIR" apply
    fi
    CLUSTER="$(terraform -chdir="$TF_DIR" output -raw ecs_cluster_name 2>/dev/null || echo "")"
    if [[ "$WAIT_READY" == "true" ]]; then
      wait_for_readiness "$REGION" "$CLUSTER"
    fi
    echo ""
    echo "Next steps:"
    echo "  export AWS_REGION=$REGION"
    echo "  ./chaos-cli sandbox verify"
    echo "  ./chaos-cli leash aws false"
    echo "  ./chaos-cli drill aws --fault latency --level 1"
    echo "  ./chaos-cli sandbox down   # tear down when finished"
    ;;
  status)
    ensure_aws_auth
    show_status "$REGION"
    ;;
  verify)
    ensure_aws_auth
    AWS_REGION="$REGION" "$TF_DIR/verify-live.sh"
    ;;
  down)
    ensure_aws_auth
    if [[ ! -f "$TF_DIR/terraform.tfstate" ]]; then
      echo "No local terraform.tfstate found in $TF_DIR — nothing to destroy."
      exit 0
    fi
    terraform -chdir="$TF_DIR" init -input=false >/dev/null
    if [[ "$AUTO_APPROVE" == "true" ]]; then
      terraform -chdir="$TF_DIR" destroy -input=false -auto-approve
    else
      terraform -chdir="$TF_DIR" destroy
    fi
    rm -f "$TF_DIR"/tfplan*
    echo "-> Sandbox destroyed cleanly ($REGION)."
    ;;
  *)
    echo "Error: Unknown sandbox command '$ACTION'." >&2
    usage
    exit 2
    ;;
esac

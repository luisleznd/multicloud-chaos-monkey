# AWS Live Test Infrastructure (Chaos Sandbox)

This Terraform stack provisions a minimal, isolated, low-cost sandbox in your AWS project's **selected Region** so you can test every AWS Chaos Monkey drill live (`termination`, `ecs_kill`, `latency`, `stress`, `observability`, and `security`).

## What Gets Provisioned

| Component | Purpose | Cost-Saving & Security Notes |
| :--- | :--- | :--- |
| **VPC + 2 Public Subnets + IGW** | Isolated `10.42.0.0/16` network | Zero NAT Gateways, zero Load Balancers, **zero inbound security-group rules** (no SSH exposure). |
| **EC2 Auto Scaling Group (`3 × t3.micro`)** | Targets for `termination`, `latency`, `stress`, `observability` | Amazon Linux 2023 with IMDSv2 enforced, encrypted 8 GB `gp3` root volumes, `chaos-enabled=true`, SSM Agent, `iproute-tc` + `sch_netem`, and `amazon-cloudwatch-agent`. Desired/Min = 3 lets 1 termination run while enforcing `MIN_HEALTHY_INSTANCES=2`, then auto-heals back to 3. |
| **ECS Fargate Cluster & Service (`3 × 0.25 vCPU / 0.5 GB`)** | Targets for `ecs_kill` (optional via `enable_ecs = false`) | Runs `public.ecr.aws/nginx/nginx:alpine` with `propagate_tags = "SERVICE"` and `chaos-enabled=true`. Desired = 3 lets 1 task stop while enforcing `MIN_HEALTHY_INSTANCES=2`, then ECS replaces it automatically. |
| **Chaos Monkey Lambda (`aws-chaos-monkey`)** | Runs [`aws/lambda_function.py`](../../lambda_function.py) (optional via `deploy_chaos_monkey = false`) | Pre-wired to the sandbox `ECS_CLUSTER`, least-privilege tag-enforced IAM role, 7-day CloudWatch Log retention, and `LEASHED=true` by default. |

## Prerequisites

1. **Confirm your selected Region** in **AWS Settings > View all projects > Overview > Additional Info > Region** (or check `~/.aws/config`). All resources in your project must be created in that single Region.
2. **Verify your plan's supported services** (`aws freetier get-account-plan-state`). If you only want to test EC2 faults (lowest cost), set `enable_ecs = false`.
3. Install [Terraform](https://developer.hashicorp.com/terraform/install) (`>= 1.5.0`) and AWS CLI v2, authenticated to your AWS project.

## Quick Launch (Recommended: One-Command CLI)

After signing in with `aws login` (or `aws login --remote`), spin up, verify, and tear down the entire sandbox with single commands:

```bash
# 1. Provision VPC, 3x EC2 ASG, 3x ECS Fargate tasks, and Lambda (waits until SSM + ECS are ready)
./chaos-cli sandbox up --region <your-selected-region> --allow-weekends

# 2. Check live target health & run dry-run smoke tests (LEASHED=true)
./chaos-cli sandbox status
./chaos-cli sandbox verify

# 3. Disarm leash and run live drills, then re-arm
./chaos-cli leash aws false
./chaos-cli drill aws --fault latency --level 1
./chaos-cli drill aws --fault ecs_kill --level 1 --cluster chaos-sandbox-cluster
./chaos-cli leash aws true

# 4. Tear down all 25 AWS resources back to $0/hr
./chaos-cli sandbox down
```

Use `--ec2-only` with `sandbox up` to skip ECS Fargate, or omit `--allow-weekends` to keep the Mon–Fri 09:00–16:00 gate active.

## Manual Terraform Deployment

```bash
cd aws/terraform/test-infra
cp terraform.tfvars.example terraform.tfvars
# Edit terraform.tfvars and set aws_region to your project's selected Region
terraform init
terraform apply
```

Wait ~2–3 minutes after `terraform apply` finishes so the EC2 instances complete `user_data` (SSM Agent online, `tc netem` + CloudWatch Agent installed) and the 3 ECS Fargate tasks reach `RUNNING`.

## 2. Verify Targets & Dry-Run Drills (`LEASHED=true`)

From the repository root:

```bash
export AWS_REGION=<your-selected-region>
./aws/terraform/test-infra/verify-live.sh
```

> **Business-Hours Gate Note:** [`aws/lambda_function.py`](../../lambda_function.py) skips drills on weekends (Sat/Sun) or outside `WINDOW_START`–`WINDOW_END` (default `09:00`–`16:00` in `OPERATOR_TIMEZONE`). For off-hours or weekend sandbox runs, set `allow_weekends = "true"` (and optionally `window_start = "00:00"` / `window_end = "23:59"`) in `terraform.tfvars`.
>
> **Managed IAM / `security` Fault Note:** The `security` fault calls `iam:CreateUser` / `iam:DeleteUser` for `chaos-canary-audit-user`. In projects governed by managed SCPs where human access uses team members rather than IAM users, that API call may be denied by SCP.

## 3. Run Live Drills (`LEASHED=false`)

Once dry-run verification looks good:

```bash
# Disarm the safety leash
./chaos-cli leash aws false

# Trigger live drills
./chaos-cli drill aws --fault latency --level 1
./chaos-cli drill aws --fault stress --level 1
./chaos-cli drill aws --fault observability --level 1
./chaos-cli drill aws --fault termination
./chaos-cli drill aws --fault ecs_kill --level 1 --cluster chaos-sandbox-cluster

# Re-arm the safety leash immediately after testing
./chaos-cli leash aws true
```

You can also run the interactive web dashboard in live mode against the sandbox:

```bash
export AWS_REGION=<your-selected-region>
./chaos-cli dashboard --mode live --port 8080
```

## 4. Clean Up Resources

Always destroy the sandbox when finished to stop EC2 and Fargate charges:

```bash
terraform -chdir=aws/terraform/test-infra destroy
```

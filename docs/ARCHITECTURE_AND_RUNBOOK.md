# Multi-Cloud Chaos Monkey: Architecture & GameDay Runbook
**Document Version:** 1.0  
**Supported Platforms:** AWS, GCP, Azure, OCI  
**Default Operator Timezone:** `America/Cancun` (Business Hours: `09:00–16:00`, Mon–Fri)

## 1. Executive Summary & Architecture Overview
The **Multi-Cloud Chaos Monkey** is a serverless, event-driven fault-injection framework designed to test infrastructure resilience, telemetry alerting, and incident response workflows across **AWS, GCP, Azure, and OCI**.

- **Zero-Idle-Cost Serverless Execution:** Runs via AWS Lambda, GCP Cloud Run Functions, Azure Functions, and OCI Functions.
- **Reversible Opt-In Targeting:** EC2/VM instances and AWS ECS tasks are enrolled or removed dynamically using `chaos-enabled=true`.
- **Blast-Radius Guardrails:** AWS checks ASG and ECS service health and limits blast radius with `MIN_HEALTHY_INSTANCES` and `MAX_BLAST_PERCENT`. The other providers check the size of their eligible VM lists.
- **Interactive Control Plane Dashboard:** Local zero-dependency web console (`./chaos-cli dashboard`) for safe GameDay dry-runs, fleet opt-in toggling, dry-run leash for future dashboard drills, and live scorecard grading.
- **Keyless CI/CD Execution (OIDC):** GitHub Actions authenticates to all four cloud providers using OpenID Connect (OIDC).

## 2. Fault Catalog & Steppable Stress Levels
Supported AWS faults: `termination` (EC2/ASG), `ecs_kill` (ECS Fargate/EC2 tasks), `latency`, `stress`, `observability`, and `security` (IAM canary).

| Stress Level | Label | Target CPU Load | Network Latency | Packet Loss | Duration | Telemetry Blackout Pulse |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: |
| **Level 1** | Low | ~25% | 100 ms | 0% | 60 sec | 3 × 20 sec gaps |
| **Level 2** | Moderate | ~50% | 250 ms | 2% | 120 sec | 3 × 50 sec gaps |
| **Level 3** | High | ~75% | 500 ms | 5% | 180 sec | 3 × 100 sec gaps |
| **Level 4** | Critical | 100% | 1,000 ms | 15% | 240 sec | 3 × 200 sec gaps |

GCP and OCI only accept on-demand `termination` requests with no stress level or cluster. Unsupported requests fail before target discovery. An empty request retains scheduled termination behavior. Azure's timer-triggered function does not accept on-demand drills from the CLI.

### AWS ECS Service Guardrails (`ecs_kill`)
- Discovers `RUNNING` tasks across all clusters (or scoped via `ECS_CLUSTER` / `--cluster`) tagged `chaos-enabled=true`.
- Checks `ecs:DescribeServices` for service-backed tasks and tracks pending batch stops so `runningCount - pending_stops - 1 >= MIN_HEALTHY_INSTANCES` is strictly enforced.
- IAM policies in Terraform and SAM restrict `ecs:StopTask` to tasks bearing `aws:ResourceTag/chaos-enabled = "true"`.

## 3. Enable Dry-Run for Future Drills

This control does not interrupt an in-progress drill, cancel SSM commands already sent, or reverse completed actions. If a live exercise has gone wrong, follow your incident runbook to contain the current impact separately.

1. **Web dashboard:** Click **Enable Dry-Run Leash** (`POST /api/leash` with `{"leashed": true}`). This only changes the dashboard process, not any deployed cloud function.
2. **AWS CLI wrapper:** `./chaos-cli leash aws true`. It reads and preserves the existing Lambda environment, checks for concurrent changes using the configuration revision, and waits for the update. Pass `--function-name` for a nondefault Lambda and `--timezone` only to change its timezone. The caller needs permission to read and update the function configuration.
3. **Cloud console:** Set `LEASHED=true` on the deployed function for subsequent invocations.
4. **Remove targets from future selection:** `./chaos-cli tag <cloud> disable <instance-id>` (or `./chaos-cli tag aws ecs-disable <task-arn>`).

## 4. Post-Incident GameDay Scorecard (100 Points Total)
| Category | Target Benchmark | Actual Result | Score (0–25) |
| :--- | :--- | :--- | :---: |
| **1. Detection (MTTD)** | Alert fired & acknowledged **< 3 mins** | `___ mins` | `/ 25` |
| **2. Triage & Diagnosis** | Root cause isolated **< 10 mins** | `___ mins` | `/ 25` |
| **3. Automated Self-Healing** | ASG/ECS/MIG/VMSS recovered cleanly | `[Pass / Fail]` | `/ 25` |
| **4. Customer Impact / SLO** | Error budget burn **< 1%** | `___ %` | `/ 25` |
| **TOTAL RESILIENCE SCORE** | **85+ = Production Ready** | | **`___ / 100`** |

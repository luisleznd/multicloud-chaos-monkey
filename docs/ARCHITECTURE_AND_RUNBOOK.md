# Multi-Cloud Chaos Monkey: Architecture & GameDay Runbook
**Document Version:** 1.0  
**Supported Platforms:** AWS, GCP, Azure, OCI  
**Default Operator Timezone:** `America/Cancun` (Business Hours: `09:00–16:00`, Mon–Fri)

## 1. Executive Summary & Architecture Overview
The **Multi-Cloud Chaos Monkey** is a serverless, event-driven fault-injection framework designed to test infrastructure resilience, telemetry alerting, and incident response workflows across **AWS, GCP, Azure, and OCI**.

- **Zero-Idle-Cost Serverless Execution:** Runs via AWS Lambda, GCP Cloud Run Functions, Azure Functions, and OCI Functions.
- **Reversible Opt-In Targeting:** EC2/VM instances and AWS ECS tasks are enrolled or removed dynamically using `chaos-enabled=true`.
- **Strict Blast-Radius Guardrails:** `MIN_HEALTHY_INSTANCES` (enforced across AWS ASGs, AWS ECS Services, GCP MIGs, Azure VMSS, and OCI pools) and `MAX_BLAST_PERCENT` prevent cascading outages.
- **Interactive Control Plane Dashboard:** Local zero-dependency web console (`./chaos-cli dashboard`) for safe GameDay dry-runs, fleet opt-in toggling, emergency kill switch, and live scorecard grading.
- **Keyless CI/CD Execution (OIDC):** GitHub Actions authenticates to all four cloud providers using OpenID Connect (OIDC).

## 2. Fault Catalog & Steppable Stress Levels
Supported AWS faults: `termination` (EC2/ASG), `ecs_kill` (ECS Fargate/EC2 tasks), `latency`, `stress`, `observability`, and `security` (IAM canary).

| Stress Level | Label | Target CPU Load | Network Latency | Packet Loss | Duration | Telemetry Blackout Pulse |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: |
| **Level 1** | Low | ~25% | 100 ms | 0% | 60 sec | 3 × 20 sec gaps |
| **Level 2** | Moderate | ~50% | 250 ms | 2% | 120 sec | 3 × 50 sec gaps |
| **Level 3** | High | ~75% | 500 ms | 5% | 180 sec | 3 × 100 sec gaps |
| **Level 4** | Critical | 100% | 1,000 ms | 15% | 240 sec | 3 × 200 sec gaps |

### AWS ECS Service Guardrails (`ecs_kill`)
- Discovers `RUNNING` tasks across all clusters (or scoped via `ECS_CLUSTER` / `--cluster`) tagged `chaos-enabled=true`.
- Checks `ecs:DescribeServices` for service-backed tasks and tracks pending batch stops so `runningCount - pending_stops - 1 >= MIN_HEALTHY_INSTANCES` is strictly enforced.
- IAM policies in Terraform and SAM restrict `ecs:StopTask` to tasks bearing `aws:ResourceTag/chaos-enabled = "true"`.

## 3. Emergency Kill Switch Procedure
1. **Via Web Dashboard:** Click **ENGAGE KILL SWITCH (LEASH NOW)** in the header (`POST /api/leash` with `{"leashed": true}`).
2. **Via CLI:** `./chaos-cli leash aws true --timezone America/Cancun`
3. **Via Cloud Console:** Set `LEASHED=true` in the serverless function environment variables.
4. **Via Target Untagging:** `./chaos-cli tag <cloud> disable <instance-id>` (or `./chaos-cli tag aws ecs-disable <task-arn>`).

## 4. Post-Incident GameDay Scorecard (100 Points Total)
| Category | Target Benchmark | Actual Result | Score (0–25) |
| :--- | :--- | :--- | :---: |
| **1. Detection (MTTD)** | Alert fired & acknowledged **< 3 mins** | `___ mins` | `/ 25` |
| **2. Triage & Diagnosis** | Root cause isolated **< 10 mins** | `___ mins` | `/ 25` |
| **3. Automated Self-Healing** | ASG/ECS/MIG/VMSS recovered cleanly | `[Pass / Fail]` | `/ 25` |
| **4. Customer Impact / SLO** | Error budget burn **< 1%** | `___ %` | `/ 25` |
| **TOTAL RESILIENCE SCORE** | **85+ = Production Ready** | | **`___ / 100`** |

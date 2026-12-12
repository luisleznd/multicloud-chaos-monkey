# Multi-Cloud Chaos Monkey: Architecture & GameDay Runbook
**Document Version:** 1.0  
**Supported Platforms:** AWS, GCP, Azure, OCI  
**Default Operator Timezone:** `America/Cancun` (Business Hours: `09:00–16:00`, Mon–Fri)

## 1. Executive Summary & Architecture Overview
The **Multi-Cloud Chaos Monkey** is a serverless, event-driven fault-injection framework designed to test infrastructure resilience, telemetry alerting, and incident response workflows across **AWS, GCP, Azure, and OCI**.

- **Zero-Idle-Cost Serverless Execution:** Runs via AWS Lambda, GCP Cloud Run Functions, Azure Functions, and OCI Functions.
- **Reversible Opt-In Targeting:** Resources are enrolled or removed dynamically using `chaos-enabled=true`.
- **Strict Blast-Radius Guardrails:** `MIN_HEALTHY_INSTANCES` and `MAX_BLAST_PERCENT` prevent cascading outages.
- **Keyless CI/CD Execution (OIDC):** GitHub Actions authenticates to all four cloud providers using OpenID Connect (OIDC).

## 2. Fault Catalog & Steppable Stress Levels
| Stress Level | Label | Target CPU Load | Network Latency | Packet Loss | Duration | Telemetry Blackout Pulse |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: |
| **Level 1** | Low | ~25% | 100 ms | 0% | 60 sec | 3 × 20 sec gaps |
| **Level 2** | Moderate | ~50% | 250 ms | 2% | 120 sec | 3 × 50 sec gaps |
| **Level 3** | High | ~75% | 500 ms | 5% | 180 sec | 3 × 100 sec gaps |
| **Level 4** | Critical | 100% | 1,000 ms | 15% | 240 sec | 3 × 200 sec gaps |

## 3. Emergency Kill Switch Procedure
1. **Via CLI:** `./chaos-cli leash aws true --timezone America/Cancun`
2. **Via Cloud Console:** Set `LEASHED=true` in the serverless function environment variables.
3. **Via Target Untagging:** `./chaos-cli tag <cloud> disable <instance-id>`

## 4. Post-Incident GameDay Scorecard (100 Points Total)
| Category | Target Benchmark | Actual Result | Score (0–25) |
| :--- | :--- | :--- | :---: |
| **1. Detection (MTTD)** | Alert fired & acknowledged **< 3 mins** | `___ mins` | `/ 25` |
| **2. Triage & Diagnosis** | Root cause isolated **< 10 mins** | `___ mins` | `/ 25` |
| **3. Automated Self-Healing** | ASG/MIG/VMSS recovered cleanly | `[Pass / Fail]` | `/ 25` |
| **4. Customer Impact / SLO** | Error budget burn **< 1%** | `___ %` | `/ 25` |
| **TOTAL RESILIENCE SCORE** | **85+ = Production Ready** | | **`___ / 100`** |

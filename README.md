# Multi-Cloud Chaos Monkey & GameDay Suite

Multi-Cloud Chaos Monkey is a serverless chaos engineering suite for planned GameDays on AWS, GCP, Azure, and OCI. It lets teams rehearse incident detection, triage, and recovery against opted-in resources. The CLI manages drills and the dashboard visualizes targets, guardrails, and results.

demo mode only so far, not yet run against a live account.

## Features
- **Reversible Tagging:** Opt EC2/VM instances and ECS tasks in/out safely (`chaos-enabled=true`).
- **AWS Blast Radius Guardrails:** `MIN_HEALTHY_INSTANCES` and `MAX_BLAST_PERCENT` enforcement.
- **AWS ECS Chaos (`ecs_kill`):** Service-aware Fargate/EC2 task termination with least-privilege tag-enforced IAM policies and cluster filtering.
- **Interactive Web Dashboard:** Zero-dependency control plane with live blast-radius visualization, dry-run leash for future dashboard drills, fleet toggles, audit log, and GameDay scorecard.
- **Steppable Stress (Levels 1–4):** Gradual CPU, latency, and packet-loss escalation.
- **Intermittent Observability (Stealth Mode):** Telemetry agent blackouts & suppressed chat alerts.
- **Business Hours Enforcement:** Operator timezone gatekeeping.
- **Multi-Channel Webhooks:** Slack, Microsoft Teams, and PagerDuty integration.

## Quick Start with `chaos-cli`
```bash
chmod +x chaos-cli scripts/taggers/*.sh scripts/gamedays/*.sh

# Enroll an EC2 instance or ECS task
./chaos-cli tag aws enable i-0123456789abcdef0
./chaos-cli tag aws ecs-enable arn:aws:ecs:us-east-1:123456789012:task/prod-microservices/abc123

# Run a Level 2 network latency drill or ECS task kill (dry-run while LEASHED=true)
./chaos-cli drill aws --fault latency --level 2
./chaos-cli drill aws --fault ecs_kill --level 2 --cluster prod-microservices

# Disarm leash for live GameDay execution
./chaos-cli leash aws false --timezone America/Cancun

# Launch the interactive web dashboard (safe demo mode by default)
./chaos-cli dashboard --port 8080 --mode demo

# Spin up, verify, and tear down an isolated AWS live test sandbox
./chaos-cli sandbox up --region us-east-2 --allow-weekends
./chaos-cli sandbox verify
./chaos-cli sandbox down
```

### Provider support and leash behavior

AWS supports the full fault catalog. GCP and OCI support only `--fault termination`; omit `--level` and `--cluster`. In the GameDay workflow, leave stress level at its default (1) on non-AWS providers. The workflow leash setting only changes AWS configuration; configure `LEASHED` on your function separately for other providers. Azure is timer-triggered only; the CLI rejects on-demand Azure drills.

`chaos-cli leash aws` updates the selected Lambda's dry-run setting and leaves other settings alone unless you pass `--timezone`. The dashboard leash only applies to drills launched from that dashboard. Neither leash cancels already-running commands or reverses completed changes.

## Running Tests & Coverage
```bash
pip install pytest pytest-cov boto3
pytest -v --cov=aws --cov=dashboard --cov-report=term-missing tests/
```

## License

[MIT](LICENSE)

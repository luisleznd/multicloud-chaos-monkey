# Multi-Cloud Chaos Monkey & GameDay Suite

Are you part of SRE or Infra and it's your job to make people join triage calls? Are you sadistic and enjoy making engineers cry over an incident late on Friday or add them to oncall on their birthday weekend?

This is for you, or not... Test the teams capability and response by fabricating incidents on production infra to jump scsare the team. No better way to improve than with reps.

I made this tool as a secure way to test my teams on their skill at coordinating and resolving a prod outage as quickly as possible. This lets us practice for when the real thing happens.

Serverless chaos engineering suite for **AWS (EC2, ASG & ECS), GCP, Azure, and OCI** featuring:
- **Reversible Tagging:** Opt EC2/VM instances and ECS tasks in/out safely (`chaos-enabled=true`).
- **Blast Radius Guardrails:** `MIN_HEALTHY_INSTANCES` (for ASG & ECS Services) and `MAX_BLAST_PERCENT` enforcement.
- **AWS ECS Chaos (`ecs_kill`):** Service-aware Fargate/EC2 task termination with least-privilege tag-enforced IAM policies and cluster filtering.
- **Interactive Web Dashboard:** Zero-dependency control plane with live blast-radius visualization, emergency kill switch, fleet toggles, audit log, and GameDay scorecard.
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
```

## Running Tests & Coverage
```bash
pip install pytest pytest-cov boto3
pytest -v --cov=aws --cov=dashboard --cov-report=term-missing tests/
```

# Multi-Cloud Chaos Monkey & GameDay Suite

Serverless chaos engineering suite for **AWS, GCP, Azure, and OCI** featuring:
- **Reversible Tagging:** Opt resources in/out safely (`chaos-enabled=true`).
- **Blast Radius Guardrails:** `MIN_HEALTHY_INSTANCES` and `MAX_BLAST_PERCENT` enforcement.
- **Steppable Stress (Levels 1–4):** Gradual CPU, latency, and packet-loss escalation.
- **Intermittent Observability (Stealth Mode):** Telemetry agent blackouts & suppressed chat alerts.
- **Business Hours Enforcement:** Operator timezone gatekeeping.
- **Multi-Channel Webhooks:** Slack, Microsoft Teams, and PagerDuty integration.

## Quick Start with `chaos-cli`
```bash
chmod +x chaos-cli scripts/taggers/*.sh scripts/gamedays/*.sh

# Enroll an EC2 instance
./chaos-cli tag aws enable i-0123456789abcdef0

# Run a Level 2 network latency drill (dry-run while LEASHED=true)
./chaos-cli drill aws --fault latency --level 2

# Disarm leash for live GameDay execution
./chaos-cli leash aws false --timezone America/Cancun
```

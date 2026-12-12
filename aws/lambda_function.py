import json
import math
import os
import random
import urllib.request
from datetime import datetime, time
from zoneinfo import ZoneInfo
import boto3

_region = os.environ.get("AWS_REGION") or os.environ.get("AWS_DEFAULT_REGION") or "us-east-1"

ec2 = boto3.client("ec2", region_name=_region)
autoscaling = boto3.client("autoscaling", region_name=_region)
ssm = boto3.client("ssm", region_name=_region)
iam = boto3.client("iam", region_name=_region)

STRESS_PROFILES = {
    1: {"cpu_pct": 25, "delay_ms": 100, "loss_pct": 0, "duration": 60, "label": "Level 1 (Low)"},
    2: {"cpu_pct": 50, "delay_ms": 250, "loss_pct": 2, "duration": 120, "label": "Level 2 (Moderate)"},
    3: {"cpu_pct": 75, "delay_ms": 500, "loss_pct": 5, "duration": 180, "label": "Level 3 (High)"},
    4: {"cpu_pct": 100, "delay_ms": 1000, "loss_pct": 15, "duration": 240, "label": "Level 4 (Critical)"},
}

def is_within_business_hours() -> tuple[bool, str]:
    tz_name = os.environ.get("OPERATOR_TIMEZONE", "America/Cancun")
    start_str = os.environ.get("WINDOW_START", "09:00")
    end_str = os.environ.get("WINDOW_END", "16:00")

    now = datetime.now(ZoneInfo(tz_name))
    if now.weekday() >= 5:
        return False, f"Weekend in {tz_name} ({now.strftime('%A %H:%M')})"

    start_h, start_m = map(int, start_str.split(":"))
    end_h, end_m = map(int, end_str.split(":"))
    in_window = time(start_h, start_m) <= now.time() <= time(end_h, end_m)
    return in_window, f"{now.strftime('%Y-%m-%d %H:%M %Z')} (Window: {start_str}-{end_str})"

def send_notifications(title: str, details: str, stealth_mode: bool, severity: str = "warning"):
    if not stealth_mode:
        if slack_url := os.environ.get("SLACK_WEBHOOK_URL"):
            _post_json(slack_url, {"text": f"*{title}*\n{details}"})
        if teams_url := os.environ.get("TEAMS_WEBHOOK_URL"):
            _post_json(teams_url, {
                "@type": "MessageCard",
                "@context": "http://schema.org/extensions",
                "themeColor": "D9534F",
                "summary": title,
                "title": title,
                "text": details,
            })
    if pd_routing_key := os.environ.get("PAGERDUTY_ROUTING_KEY"):
        _post_json("https://events.pagerduty.com/v2/enqueue", {
            "routing_key": pd_routing_key,
            "event_action": "trigger",
            "payload": {
                "summary": f"{title}: {details}",
                "source": "aws-chaos-monkey",
                "severity": "info" if stealth_mode else severity,
            },
        })

def _post_json(url: str, data: dict):
    req = urllib.request.Request(
        url, data=json.dumps(data).encode("utf-8"),
        headers={"Content-Type": "application/json"}, method="POST"
    )
    with urllib.request.urlopen(req, timeout=5) as resp:
        resp.read()

def get_chaos_targets() -> list[dict]:
    resp = ec2.describe_instances(Filters=[
        {"Name": "tag:chaos-enabled", "Values": ["true"]},
        {"Name": "instance-state-name", "Values": ["running"]},
    ])
    return [
        {"id": inst["InstanceId"], "asg": {t["Key"]: t["Value"] for t in inst.get("Tags", [])}.get("aws:autoscaling:groupName")}
        for res in resp.get("Reservations", [])
        for inst in res.get("Instances", [])
    ]

def is_safe_to_terminate(target: dict, min_healthy: int) -> tuple[bool, str]:
    asg_name = target.get("asg")
    if not asg_name:
        return True, "Standalone tagged instance"
    groups = autoscaling.describe_auto_scaling_groups(AutoScalingGroupNames=[asg_name]).get("AutoScalingGroups", [])
    if not groups:
        return True, "ASG not found"
    healthy = sum(1 for i in groups[0].get("Instances", []) if i["LifecycleState"] == "InService" and i["HealthStatus"] == "Healthy")
    if healthy - 1 < min_healthy:
        return False, f"Blast radius guard: ASG `{asg_name}` has {healthy} healthy instances (min={min_healthy})"
    return True, f"ASG `{asg_name}` healthy count {healthy} -> {healthy - 1}"

def inject_termination(targets: list[dict], leashed: bool, min_healthy: int) -> str:
    random.shuffle(targets)
    for target in targets:
        safe, reason = is_safe_to_terminate(target, min_healthy)
        if safe:
            if not leashed:
                ec2.terminate_instances(InstanceIds=[target["id"]])
            return f"Terminated `{target['id']}` ({reason}, leashed={leashed})"
    return f"Skipped termination: all targets protected by MIN_HEALTHY_INSTANCES={min_healthy}"

def inject_latency(instance_ids: list[str], profile: dict, leashed: bool) -> str:
    loss_clause = f"loss {profile['loss_pct']}%" if profile["loss_pct"] > 0 else ""
    cmd = (
        "IFACE=$(ip route | awk '/default/ {print $5; exit}'); "
        f"tc qdisc add dev $IFACE root netem delay {profile['delay_ms']}ms 25ms {loss_clause}; "
        f"sleep {profile['duration']}; tc qdisc del dev $IFACE root"
    )
    if not leashed:
        ssm.send_command(InstanceIds=instance_ids, DocumentName="AWS-RunShellScript", Parameters={"commands": [cmd]})
    return f"{profile['label']} latency ({profile['delay_ms']}ms) on `{', '.join(instance_ids)}` (leashed={leashed})"

def inject_stress(instance_ids: list[str], profile: dict, leashed: bool) -> str:
    off_sec = round(1.0 - (profile["cpu_pct"] / 100.0), 2)
    cmd = (
        f"timeout {profile['duration']}s bash -c '"
        "for i in $(seq $(nproc)); do "
        f"  (while true; do end=$((SECONDS+1)); while [ $SECONDS -lt $end ]; do :; done; sleep {off_sec}; done) & "
        "done; wait'"
    )
    if not leashed:
        ssm.send_command(InstanceIds=instance_ids, DocumentName="AWS-RunShellScript", Parameters={"commands": [cmd]})
    return f"{profile['label']} CPU stress (~{profile['cpu_pct']}%) on `{', '.join(instance_ids)}` (leashed={leashed})"

def inject_intermittent_observability(instance_ids: list[str], profile: dict, leashed: bool) -> str:
    blind_sec = 20 * profile["delay_ms"] // 100
    cmd = (
        "for cycle in 1 2 3; do "
        "  systemctl stop amazon-cloudwatch-agent || true; "
        f"  sleep {blind_sec}; systemctl start amazon-cloudwatch-agent || true; sleep 15; "
        "done"
    )
    if not leashed:
        ssm.send_command(InstanceIds=instance_ids, DocumentName="AWS-RunShellScript", Parameters={"commands": [cmd]})
    return f"{profile['label']} intermittent telemetry (3x {blind_sec}s gaps) on `{', '.join(instance_ids)}` (leashed={leashed})"

def inject_security_notification(leashed: bool) -> str:
    canary = "chaos-canary-audit-user"
    if not leashed:
        try:
            iam.create_user(UserName=canary, Tags=[{"Key": "chaos-drill", "Value": "true"}])
        finally:
            iam.delete_user(UserName=canary)
    return f"Triggered IAM canary audit trail (`{canary}`, leashed={leashed})"

def lambda_handler(event, context):
    allowed, time_msg = is_within_business_hours()
    if not allowed:
        return {"status": "skipped", "reason": f"Outside business hours: {time_msg}"}

    leashed = os.environ.get("LEASHED", "true").lower() == "true"
    stealth = os.environ.get("STEALTH_MODE", "false").lower() == "true"
    min_healthy = int(os.environ.get("MIN_HEALTHY_INSTANCES", "2"))
    max_blast = int(os.environ.get("MAX_BLAST_PERCENT", "25"))
    level = max(1, min(4, int(event.get("stress_level", os.environ.get("STRESS_LEVEL", "1")))))
    profile = STRESS_PROFILES[level]
    fault = event.get("fault") or random.choice(["termination", "latency", "stress", "observability", "security"])

    targets = get_chaos_targets()
    if fault != "security" and not targets:
        return {"status": "skipped", "reason": "No running instances tagged chaos-enabled=true"}

    cap = max(1, math.floor(len(targets) * (max_blast / 100.0)))
    selected_ids = [t["id"] for t in (random.sample(targets, min(cap, len(targets))) if targets else [])]

    if fault == "termination":
        summary = inject_termination(targets, leashed, min_healthy)
    elif fault == "latency":
        summary = inject_latency(selected_ids, profile, leashed)
    elif fault == "stress":
        summary = inject_stress(selected_ids, profile, leashed)
    elif fault == "observability":
        summary = inject_intermittent_observability(selected_ids, profile, leashed)
    elif fault == "security":
        summary = inject_security_notification(leashed)
    else:
        return {"status": "error", "reason": f"Unknown fault: {fault}"}

    send_notifications(f"AWS Chaos Monkey ({fault.upper()} - {profile['label']})", f"• {summary}\n• Time: {time_msg}", stealth)
    return {"status": "executed", "fault": fault, "stress_level": level, "summary": summary}

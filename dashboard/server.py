#!/usr/bin/env python3
"""Multi-Cloud Chaos Monkey Web Dashboard & REST API Server.

Runs using only the Python 3.12 standard library (zero extra dependencies)
and reuses guardrail definitions from aws/lambda_function.py.
"""
from __future__ import annotations

import argparse
from copy import deepcopy
from datetime import datetime, time, timezone
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import math
import mimetypes
import os
from pathlib import Path
import random
import sys
import threading
from urllib.parse import parse_qs, urlparse
from zoneinfo import ZoneInfo

ROOT_DIR = Path(__file__).resolve().parent.parent
STATIC_DIR = Path(__file__).resolve().parent / "static"
AWS_DIR = ROOT_DIR / "aws"

if str(AWS_DIR) not in sys.path:
    sys.path.insert(0, str(AWS_DIR))

SUPPORTED_FAULTS = ("termination", "ecs_kill", "latency", "stress", "observability", "security")
SUPPORTED_CLOUDS = ("aws", "gcp", "azure", "oci")

STRESS_PROFILES = {
    1: {"cpu_pct": 25, "delay_ms": 100, "loss_pct": 0, "duration": 60, "label": "Level 1 (Low)"},
    2: {"cpu_pct": 50, "delay_ms": 250, "loss_pct": 2, "duration": 120, "label": "Level 2 (Moderate)"},
    3: {"cpu_pct": 75, "delay_ms": 500, "loss_pct": 5, "duration": 180, "label": "Level 3 (High)"},
    4: {"cpu_pct": 100, "delay_ms": 1000, "loss_pct": 15, "duration": 240, "label": "Level 4 (Critical)"},
}


def default_demo_targets() -> list[dict]:
    """Return a realistic multi-cloud fleet including AWS EC2/ASG and ECS services."""
    return [
        # AWS EC2 - prod-web-asg (4 healthy: eligible with min_healthy=2)
        {"id": "i-0a1b2c3d4e5f0001", "name": "web-prod-1a", "cloud": "aws", "kind": "ec2", "region": "us-east-1a", "group": "prod-web-asg", "cluster": None, "launch_type": "EC2", "status": "running", "chaos_enabled": True},
        {"id": "i-0a1b2c3d4e5f0002", "name": "web-prod-1b", "cloud": "aws", "kind": "ec2", "region": "us-east-1b", "group": "prod-web-asg", "cluster": None, "launch_type": "EC2", "status": "running", "chaos_enabled": True},
        {"id": "i-0a1b2c3d4e5f0003", "name": "web-prod-1c", "cloud": "aws", "kind": "ec2", "region": "us-east-1c", "group": "prod-web-asg", "cluster": None, "launch_type": "EC2", "status": "running", "chaos_enabled": True},
        {"id": "i-0a1b2c3d4e5f0004", "name": "web-prod-1d", "cloud": "aws", "kind": "ec2", "region": "us-east-1a", "group": "prod-web-asg", "cluster": None, "launch_type": "EC2", "status": "running", "chaos_enabled": False},
        # AWS EC2 - payments-core-asg (2 healthy: protected when min_healthy=2)
        {"id": "i-0f9e8d7c6b5a0010", "name": "payments-core-1a", "cloud": "aws", "kind": "ec2", "region": "us-east-1a", "group": "payments-core-asg", "cluster": None, "launch_type": "EC2", "status": "running", "chaos_enabled": True},
        {"id": "i-0f9e8d7c6b5a0011", "name": "payments-core-1b", "cloud": "aws", "kind": "ec2", "region": "us-east-1b", "group": "payments-core-asg", "cluster": None, "launch_type": "EC2", "status": "running", "chaos_enabled": True},
        # AWS ECS - orders-worker on prod-microservices (4 running Fargate tasks: eligible)
        {"id": "ecs-task-91a0f1", "name": "orders-worker-01", "cloud": "aws", "kind": "ecs_task", "region": "us-east-1", "group": "orders-worker", "cluster": "prod-microservices", "launch_type": "FARGATE", "status": "running", "chaos_enabled": True},
        {"id": "ecs-task-91a0f2", "name": "orders-worker-02", "cloud": "aws", "kind": "ecs_task", "region": "us-east-1", "group": "orders-worker", "cluster": "prod-microservices", "launch_type": "FARGATE", "status": "running", "chaos_enabled": True},
        {"id": "ecs-task-91a0f3", "name": "orders-worker-03", "cloud": "aws", "kind": "ecs_task", "region": "us-east-1", "group": "orders-worker", "cluster": "prod-microservices", "launch_type": "FARGATE", "status": "running", "chaos_enabled": True},
        {"id": "ecs-task-91a0f4", "name": "orders-worker-04", "cloud": "aws", "kind": "ecs_task", "region": "us-east-1", "group": "orders-worker", "cluster": "prod-microservices", "launch_type": "FARGATE", "status": "running", "chaos_enabled": True},
        # AWS ECS - checkout-api on prod-microservices (2 running tasks: protected when min_healthy=2)
        {"id": "ecs-task-77c3b1", "name": "checkout-api-01", "cloud": "aws", "kind": "ecs_task", "region": "us-east-1", "group": "checkout-api", "cluster": "prod-microservices", "launch_type": "FARGATE", "status": "running", "chaos_enabled": True},
        {"id": "ecs-task-77c3b2", "name": "checkout-api-02", "cloud": "aws", "kind": "ecs_task", "region": "us-east-1", "group": "checkout-api", "cluster": "prod-microservices", "launch_type": "FARGATE", "status": "running", "chaos_enabled": True},
        # AWS ECS - standalone batch task on analytics-cluster
        {"id": "ecs-task-55d9e0", "name": "nightly-etl-runner", "cloud": "aws", "kind": "ecs_task", "region": "us-east-1", "group": None, "cluster": "analytics-cluster", "launch_type": "EC2", "status": "running", "chaos_enabled": True},
        # GCP Compute Engine
        {"id": "gcp-api-node-1", "name": "gcp-api-node-1", "cloud": "gcp", "kind": "gce_vm", "region": "us-central1-a", "group": "gcp-api-mig", "cluster": None, "launch_type": "GCE", "status": "running", "chaos_enabled": True},
        {"id": "gcp-api-node-2", "name": "gcp-api-node-2", "cloud": "gcp", "kind": "gce_vm", "region": "us-central1-a", "group": "gcp-api-mig", "cluster": None, "launch_type": "GCE", "status": "running", "chaos_enabled": True},
        {"id": "gcp-api-node-3", "name": "gcp-api-node-3", "cloud": "gcp", "kind": "gce_vm", "region": "us-central1-a", "group": "gcp-api-mig", "cluster": None, "launch_type": "GCE", "status": "running", "chaos_enabled": True},
        # Azure Virtual Machines
        {"id": "az-edge-vm-01", "name": "az-edge-vm-01", "cloud": "azure", "kind": "azure_vm", "region": "eastus", "group": "edge-vmss", "cluster": None, "launch_type": "Azure VM", "status": "running", "chaos_enabled": True},
        {"id": "az-edge-vm-02", "name": "az-edge-vm-02", "cloud": "azure", "kind": "azure_vm", "region": "eastus", "group": "edge-vmss", "cluster": None, "launch_type": "Azure VM", "status": "running", "chaos_enabled": True},
        {"id": "az-edge-vm-03", "name": "az-edge-vm-03", "cloud": "azure", "kind": "azure_vm", "region": "eastus", "group": "edge-vmss", "cluster": None, "launch_type": "Azure VM", "status": "running", "chaos_enabled": False},
        # OCI Compute
        {"id": "ocid1.instance.oc1.iad.a1", "name": "oci-ledger-01", "cloud": "oci", "kind": "oci_vm", "region": "us-ashburn-1", "group": "ledger-pool", "cluster": None, "launch_type": "OCI VM", "status": "running", "chaos_enabled": True},
        {"id": "ocid1.instance.oc1.iad.a2", "name": "oci-ledger-02", "cloud": "oci", "kind": "oci_vm", "region": "us-ashburn-1", "group": "ledger-pool", "cluster": None, "launch_type": "OCI VM", "status": "running", "chaos_enabled": True},
        {"id": "ocid1.instance.oc1.iad.a3", "name": "oci-ledger-03", "cloud": "oci", "kind": "oci_vm", "region": "us-ashburn-1", "group": "ledger-pool", "cluster": None, "launch_type": "OCI VM", "status": "running", "chaos_enabled": True},
    ]


class ChaosDashboardState:
    """Thread-safe state store and drill execution engine for the Chaos Dashboard."""

    def __init__(self, mode: str = "demo"):
        self.lock = threading.Lock()
        self.mode = mode if mode in ("demo", "live") else "demo"
        self.leashed: bool = True
        self.stealth_mode: bool = False
        self.enforce_business_hours: bool = False if self.mode == "demo" else True
        self.min_healthy_instances: int = int(os.environ.get("MIN_HEALTHY_INSTANCES", "2"))
        self.max_blast_percent: int = int(os.environ.get("MAX_BLAST_PERCENT", "25"))
        self.operator_timezone: str = os.environ.get("OPERATOR_TIMEZONE", "America/Cancun")
        self.window_start: str = os.environ.get("WINDOW_START", "09:00")
        self.window_end: str = os.environ.get("WINDOW_END", "16:00")
        self.targets: list[dict] = default_demo_targets()
        self.history: list[dict] = []

    def check_business_hours(self, now: datetime | None = None) -> tuple[bool, str]:
        tz = ZoneInfo(self.operator_timezone)
        current = now.astimezone(tz) if now else datetime.now(tz)
        if current.weekday() >= 5:
            return False, f"Weekend in {self.operator_timezone} ({current.strftime('%A %H:%M')})"
        s_h, s_m = map(int, self.window_start.split(":"))
        e_h, e_m = map(int, self.window_end.split(":"))
        in_window = time(s_h, s_m) <= current.time() <= time(e_h, e_m)
        return in_window, f"{current.strftime('%Y-%m-%d %H:%M %Z')} (Window: {self.window_start}-{self.window_end})"

    def _group_running_counts(self) -> dict[tuple[str, str, str], int]:
        counts: dict[tuple[str, str, str], int] = {}
        for t in self.targets:
            if t["status"] == "running" and t.get("group"):
                key = (t["cloud"], t["kind"], t["group"])
                counts[key] = counts.get(key, 0) + 1
        return counts

    def _annotate_targets(self, items: list[dict]) -> list[dict]:
        counts = self._group_running_counts()
        annotated = []
        for t in items:
            copy = deepcopy(t)
            group = t.get("group")
            running_in_group = counts.get((t["cloud"], t["kind"], group), 1) if group else 1
            protected = bool(group) and (running_in_group - 1 < self.min_healthy_instances)
            copy["group_running"] = running_in_group if group else None
            copy["protected"] = protected
            annotated.append(copy)
        return annotated

    def get_status(self) -> dict:
        with self.lock:
            bh_allowed, bh_msg = self.check_business_hours()
            annotated = self._annotate_targets(self.targets)
            enabled = [t for t in annotated if t["chaos_enabled"] and t["status"] == "running"]
            ecs_tasks = [t for t in annotated if t["kind"] == "ecs_task"]
            ecs_clusters = sorted({t["cluster"] for t in ecs_tasks if t.get("cluster")})
            protected_count = sum(1 for t in enabled if t["protected"])
            return {
                "mode": self.mode,
                "leashed": self.leashed,
                "stealth_mode": self.stealth_mode,
                "enforce_business_hours": self.enforce_business_hours,
                "min_healthy_instances": self.min_healthy_instances,
                "max_blast_percent": self.max_blast_percent,
                "operator_timezone": self.operator_timezone,
                "window_start": self.window_start,
                "window_end": self.window_end,
                "business_hours_allowed": bh_allowed,
                "business_hours_message": bh_msg,
                "stress_profiles": STRESS_PROFILES,
                "ecs_clusters": ecs_clusters,
                "metrics": {
                    "total_targets": len(annotated),
                    "chaos_enabled_running": len(enabled),
                    "ecs_tasks_running": sum(1 for t in ecs_tasks if t["status"] == "running"),
                    "protected_targets": protected_count,
                    "drills_executed": len(self.history),
                },
            }

    def get_targets(self, cloud: str | None = None, kind: str | None = None) -> list[dict]:
        with self.lock:
            items = self._annotate_targets(self.targets)
            if cloud and cloud != "all":
                items = [t for t in items if t["cloud"] == cloud]
            if kind and kind != "all":
                items = [t for t in items if t["kind"] == kind]
            return items

    def toggle_target(self, target_id: str) -> dict | None:
        with self.lock:
            for t in self.targets:
                if t["id"] == target_id:
                    t["chaos_enabled"] = not t["chaos_enabled"]
                    return self._annotate_targets([t])[0]
            return None

    def update_config(self, payload: dict) -> dict:
        with self.lock:
            if "leashed" in payload:
                if not isinstance(payload["leashed"], bool):
                    raise ValueError("'leashed' must be a boolean")
                self.leashed = payload["leashed"]
            if "stealth_mode" in payload:
                if not isinstance(payload["stealth_mode"], bool):
                    raise ValueError("'stealth_mode' must be a boolean")
                self.stealth_mode = payload["stealth_mode"]
            if "enforce_business_hours" in payload:
                if not isinstance(payload["enforce_business_hours"], bool):
                    raise ValueError("'enforce_business_hours' must be a boolean")
                self.enforce_business_hours = payload["enforce_business_hours"]
            if "min_healthy_instances" in payload:
                val = int(payload["min_healthy_instances"])
                if val < 0 or val > 100:
                    raise ValueError("'min_healthy_instances' must be between 0 and 100")
                self.min_healthy_instances = val
            if "max_blast_percent" in payload:
                val = int(payload["max_blast_percent"])
                if val < 1 or val > 100:
                    raise ValueError("'max_blast_percent' must be between 1 and 100")
                self.max_blast_percent = val
            if "operator_timezone" in payload:
                tz_name = str(payload["operator_timezone"])
                ZoneInfo(tz_name)  # raises ZoneInfoNotFoundError if invalid
                self.operator_timezone = tz_name
            if "window_start" in payload:
                _validate_hhmm(str(payload["window_start"]))
                self.window_start = str(payload["window_start"])
            if "window_end" in payload:
                _validate_hhmm(str(payload["window_end"]))
                self.window_end = str(payload["window_end"])
        return self.get_status()

    def reset_demo_fleet(self) -> dict:
        with self.lock:
            self.targets = default_demo_targets()
        return {"status": "reset", "targets": len(self.targets)}

    def execute_drill(self, payload: dict) -> dict:
        cloud = str(payload.get("cloud", "aws")).lower()
        fault = str(payload.get("fault", "latency")).lower()
        cluster = payload.get("cluster") or None
        try:
            level = max(1, min(4, int(payload.get("stress_level", 1))))
        except (TypeError, ValueError) as exc:
            raise ValueError("'stress_level' must be an integer between 1 and 4") from exc

        if cloud not in SUPPORTED_CLOUDS:
            raise ValueError(f"Unsupported cloud: {cloud}")
        if fault not in SUPPORTED_FAULTS:
            raise ValueError(f"Unknown fault: {fault}")
        if fault == "ecs_kill" and cloud != "aws":
            raise ValueError("Fault 'ecs_kill' is only supported on cloud 'aws'")

        with self.lock:
            bh_allowed, bh_msg = self.check_business_hours()
            profile = STRESS_PROFILES[level]
            timestamp = datetime.now(timezone.utc).isoformat()

            if self.enforce_business_hours and not bh_allowed:
                record = {
                    "id": f"drill-{len(self.history) + 1:04d}",
                    "timestamp": timestamp,
                    "cloud": cloud,
                    "fault": fault,
                    "stress_level": level,
                    "leashed": self.leashed,
                    "stealth_mode": self.stealth_mode,
                    "status": "skipped",
                    "impacted": [],
                    "summary": f"Outside business hours: {bh_msg}",
                }
                self.history.insert(0, record)
                return record

            if self.mode == "live" and cloud == "aws":
                return self._execute_live_aws_drill(fault, level, cluster, timestamp)

            record = self._execute_demo_drill(cloud, fault, level, profile, cluster, timestamp)
            self.history.insert(0, record)
            return record

    def _execute_live_aws_drill(self, fault: str, level: int, cluster: str | None, timestamp: str) -> dict:
        import lambda_function  # imported lazily to avoid requiring boto3 in zero-dep demo mode

        os.environ["LEASHED"] = "true" if self.leashed else "false"
        os.environ["STEALTH_MODE"] = "true" if self.stealth_mode else "false"
        os.environ["MIN_HEALTHY_INSTANCES"] = str(self.min_healthy_instances)
        os.environ["MAX_BLAST_PERCENT"] = str(self.max_blast_percent)
        os.environ["OPERATOR_TIMEZONE"] = self.operator_timezone
        os.environ["WINDOW_START"] = self.window_start
        os.environ["WINDOW_END"] = self.window_end

        event = {"fault": fault, "stress_level": level}
        if cluster:
            event["ecs_cluster"] = cluster
        res = lambda_function.lambda_handler(event, None)
        record = {
            "id": f"drill-{len(self.history) + 1:04d}",
            "timestamp": timestamp,
            "cloud": "aws",
            "fault": fault,
            "stress_level": level,
            "leashed": self.leashed,
            "stealth_mode": self.stealth_mode,
            "status": res.get("status", "executed"),
            "impacted": [],
            "summary": res.get("summary") or res.get("reason", ""),
        }
        self.history.insert(0, record)
        return record

    def _execute_demo_drill(
        self,
        cloud: str,
        fault: str,
        level: int,
        profile: dict,
        cluster: str | None,
        timestamp: str,
    ) -> dict:
        if fault == "security":
            return {
                "id": f"drill-{len(self.history) + 1:04d}",
                "timestamp": timestamp,
                "cloud": cloud,
                "fault": fault,
                "stress_level": level,
                "leashed": self.leashed,
                "stealth_mode": self.stealth_mode,
                "status": "executed",
                "impacted": ["chaos-canary-audit-user"],
                "summary": f"Triggered IAM canary audit trail (`chaos-canary-audit-user`, leashed={self.leashed})",
            }

        if fault == "ecs_kill":
            pool = [
                t for t in self.targets
                if t["cloud"] == "aws"
                and t["kind"] == "ecs_task"
                and t["status"] == "running"
                and t["chaos_enabled"]
                and (not cluster or t["cluster"] == cluster)
            ]
        else:
            pool = [
                t for t in self.targets
                if t["cloud"] == cloud
                and t["kind"] != "ecs_task"
                and t["status"] == "running"
                and t["chaos_enabled"]
            ]

        if not pool:
            target_label = "ECS tasks" if fault == "ecs_kill" else f"{cloud.upper()} instances"
            return {
                "id": f"drill-{len(self.history) + 1:04d}",
                "timestamp": timestamp,
                "cloud": cloud,
                "fault": fault,
                "stress_level": level,
                "leashed": self.leashed,
                "stealth_mode": self.stealth_mode,
                "status": "skipped",
                "impacted": [],
                "summary": f"No running {target_label} tagged chaos-enabled=true",
            }

        cap = max(1, math.floor(len(pool) * (self.max_blast_percent / 100.0)))
        counts = self._group_running_counts()

        if fault in ("termination", "ecs_kill"):
            candidates = list(pool)
            random.shuffle(candidates)
            selected: list[dict] = []
            reasons: list[str] = []
            max_kills = 1 if fault == "termination" else cap

            for candidate in candidates:
                if len(selected) >= max_kills:
                    break
                group = candidate.get("group")
                if group:
                    key = (candidate["cloud"], candidate["kind"], group)
                    running = counts.get(key, 0)
                    if running - 1 < self.min_healthy_instances:
                        continue
                    counts[key] = running - 1
                    reasons.append(f"{group} {running} -> {running - 1}")
                else:
                    reasons.append("standalone")
                selected.append(candidate)
                if not self.leashed:
                    candidate["status"] = "recovering"

            if not selected:
                return {
                    "id": f"drill-{len(self.history) + 1:04d}",
                    "timestamp": timestamp,
                    "cloud": cloud,
                    "fault": fault,
                    "stress_level": level,
                    "leashed": self.leashed,
                    "stealth_mode": self.stealth_mode,
                    "status": "skipped",
                    "impacted": [],
                    "summary": f"Skipped {fault}: all targets protected by MIN_HEALTHY_INSTANCES={self.min_healthy_instances}",
                }

            ids = [t["id"] for t in selected]
            verb = "Stopped ECS task(s)" if fault == "ecs_kill" else "Terminated"
            return {
                "id": f"drill-{len(self.history) + 1:04d}",
                "timestamp": timestamp,
                "cloud": cloud,
                "fault": fault,
                "stress_level": level,
                "leashed": self.leashed,
                "stealth_mode": self.stealth_mode,
                "status": "executed",
                "impacted": ids,
                "summary": f"{verb} `{', '.join(ids)}` ({'; '.join(reasons)}, leashed={self.leashed})",
            }

        chosen = random.sample(pool, min(cap, len(pool)))
        ids = [t["id"] for t in chosen]
        if fault == "latency":
            summary = f"{profile['label']} latency ({profile['delay_ms']}ms, {profile['loss_pct']}% loss) on `{', '.join(ids)}` (leashed={self.leashed})"
        elif fault == "stress":
            summary = f"{profile['label']} CPU stress (~{profile['cpu_pct']}%, {profile['duration']}s) on `{', '.join(ids)}` (leashed={self.leashed})"
        else:
            blind_sec = 20 * profile["delay_ms"] // 100
            summary = f"{profile['label']} intermittent telemetry (3x {blind_sec}s gaps) on `{', '.join(ids)}` (leashed={self.leashed})"

        return {
            "id": f"drill-{len(self.history) + 1:04d}",
            "timestamp": timestamp,
            "cloud": cloud,
            "fault": fault,
            "stress_level": level,
            "leashed": self.leashed,
            "stealth_mode": self.stealth_mode,
            "status": "executed",
            "impacted": ids,
            "summary": summary,
        }

    def get_history(self, limit: int = 50) -> list[dict]:
        with self.lock:
            return deepcopy(self.history[:limit])


def _validate_hhmm(value: str):
    parts = value.split(":")
    if len(parts) != 2:
        raise ValueError(f"Invalid HH:MM time format: {value}")
    hour, minute = int(parts[0]), int(parts[1])
    time(hour, minute)


def _make_handler(state: ChaosDashboardState):
    class DashboardHandler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args):
            if os.environ.get("CHAOS_DASHBOARD_QUIET") != "1":
                super().log_message(format, *args)

        def _send_json(self, data: dict | list, status: int = HTTPStatus.OK):
            body = json.dumps(data).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def _send_file(self, file_path: Path):
            if not file_path.is_file():
                self._send_json({"error": "Not found"}, HTTPStatus.NOT_FOUND)
                return
            mime_type, _ = mimetypes.guess_type(str(file_path))
            data = file_path.read_bytes()
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", f"{mime_type or 'application/octet-stream'}; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def _read_json_body(self) -> dict:
            length = int(self.headers.get("Content-Length", "0"))
            if length == 0:
                return {}
            raw = self.rfile.read(length)
            return json.loads(raw.decode("utf-8"))

        def do_GET(self):
            parsed = urlparse(self.path)
            path = parsed.path
            params = parse_qs(parsed.query)

            if path == "/" or path == "/index.html":
                self._send_file(STATIC_DIR / "index.html")
                return
            if path == "/favicon.ico":
                self.send_response(HTTPStatus.NO_CONTENT)
                self.end_headers()
                return
            if path.startswith("/static/"):
                rel = path.removeprefix("/static/")
                candidate = (STATIC_DIR / rel).resolve()
                if STATIC_DIR.resolve() not in candidate.parents:
                    self._send_json({"error": "Forbidden"}, HTTPStatus.FORBIDDEN)
                    return
                self._send_file(candidate)
                return
            if path == "/api/status":
                self._send_json(state.get_status())
                return
            if path == "/api/targets":
                cloud = params.get("cloud", [None])[0]
                kind = params.get("kind", [None])[0]
                self._send_json({"targets": state.get_targets(cloud=cloud, kind=kind)})
                return
            if path == "/api/history":
                self._send_json({"history": state.get_history()})
                return
            self._send_json({"error": "Not found"}, HTTPStatus.NOT_FOUND)

        def do_POST(self):
            parsed = urlparse(self.path)
            path = parsed.path
            try:
                body = self._read_json_body()
            except json.JSONDecodeError:
                self._send_json({"error": "Invalid JSON body"}, HTTPStatus.BAD_REQUEST)
                return

            try:
                if path == "/api/leash":
                    self._send_json(state.update_config(body))
                    return
                if path == "/api/targets/toggle":
                    target_id = body.get("id")
                    if not target_id:
                        self._send_json({"error": "Missing target 'id'"}, HTTPStatus.BAD_REQUEST)
                        return
                    updated = state.toggle_target(str(target_id))
                    if not updated:
                        self._send_json({"error": f"Unknown target: {target_id}"}, HTTPStatus.NOT_FOUND)
                        return
                    self._send_json({"target": updated, "status": state.get_status()})
                    return
                if path == "/api/drill":
                    record = state.execute_drill(body)
                    self._send_json({"drill": record, "status": state.get_status()})
                    return
                if path == "/api/reset":
                    result = state.reset_demo_fleet()
                    self._send_json({"result": result, "status": state.get_status()})
                    return
            except Exception as exc:
                self._send_json({"error": str(exc)}, HTTPStatus.BAD_REQUEST)
                return

            self._send_json({"error": "Not found"}, HTTPStatus.NOT_FOUND)

    return DashboardHandler


def create_server(host: str = "127.0.0.1", port: int = 8080, state: ChaosDashboardState | None = None) -> ThreadingHTTPServer:
    dashboard_state = state or ChaosDashboardState(mode=os.environ.get("CHAOS_DASHBOARD_MODE", "demo"))
    server = ThreadingHTTPServer((host, port), _make_handler(dashboard_state))
    server.dashboard_state = dashboard_state  # type: ignore[attr-defined]
    return server


def main(argv: list[str] | None = None):
    parser = argparse.ArgumentParser(description="Multi-Cloud Chaos Monkey Web Dashboard")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8080)
    parser.add_argument("--mode", choices=["demo", "live"], default=os.environ.get("CHAOS_DASHBOARD_MODE", "demo"))
    args = parser.parse_args(argv)

    state = ChaosDashboardState(mode=args.mode)
    server = create_server(args.host, args.port, state=state)
    print(f"Multi-Cloud Chaos Monkey Dashboard ({args.mode} mode) listening on http://{args.host}:{args.port}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down dashboard server.")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()

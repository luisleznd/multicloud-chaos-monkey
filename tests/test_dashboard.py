import json
import os
import sys
import threading
import urllib.error
import urllib.request
from unittest.mock import patch

import pytest

ROOT_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)

from dashboard.server import ChaosDashboardState, create_server


@pytest.fixture
def live_server(monkeypatch):
    monkeypatch.setenv("CHAOS_DASHBOARD_QUIET", "1")
    state = ChaosDashboardState(mode="demo")
    server = create_server("127.0.0.1", 0, state=state)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{port}", state
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def _request(base_url: str, path: str, method: str = "GET", payload: dict | str | None = None):
    data = None
    headers = {}
    if payload is not None:
        headers["Content-Type"] = "application/json"
        data = payload.encode("utf-8") if isinstance(payload, str) else json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(f"{base_url}{path}", data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=5) as resp:
            body = resp.read().decode("utf-8")
            ctype = resp.headers.get("Content-Type", "")
            return resp.status, json.loads(body) if "application/json" in ctype else body
    except urllib.error.HTTPError as err:
        body = err.read().decode("utf-8")
        return err.code, json.loads(body)


def test_static_assets_and_security(live_server):
    base_url, _ = live_server
    code, html = _request(base_url, "/")
    assert code == 200
    assert "Multi-Cloud Chaos Monkey" in html

    code_css, css = _request(base_url, "/static/styles.css")
    assert code_css == 200
    assert "--bg-canvas" in css

    code_js, js = _request(base_url, "/static/app.js")
    assert code_js == 200
    assert "/api/drill" in js

    code_fav, _ = _request(base_url, "/favicon.ico")
    assert code_fav == 204

    code_404, _ = _request(base_url, "/api/does-not-exist")
    assert code_404 == 404

    code_missing_static, _ = _request(base_url, "/static/nonexistent.txt")
    assert code_missing_static == 404

    code_traversal, _ = _request(base_url, "/static/../server.py")
    assert code_traversal in (403, 404)


def test_status_targets_and_toggle(live_server):
    base_url, _ = live_server
    code, status = _request(base_url, "/api/status")
    assert code == 200
    assert status["mode"] == "demo"
    assert status["leashed"] is True
    assert "prod-microservices" in status["ecs_clusters"]
    assert status["metrics"]["ecs_tasks_running"] >= 6

    code_all, all_targets = _request(base_url, "/api/targets")
    assert code_all == 200
    assert len(all_targets["targets"]) >= 20

    code_ecs, ecs_targets = _request(base_url, "/api/targets?cloud=aws&kind=ecs_task")
    assert code_ecs == 200
    assert all(t["kind"] == "ecs_task" for t in ecs_targets["targets"])

    # Toggle chaos-enabled on an ECS task
    first_id = ecs_targets["targets"][0]["id"]
    initial = ecs_targets["targets"][0]["chaos_enabled"]
    code_toggle, toggled = _request(base_url, "/api/targets/toggle", method="POST", payload={"id": first_id})
    assert code_toggle == 200
    assert toggled["target"]["chaos_enabled"] is (not initial)

    # Error cases for toggle
    code_bad, _ = _request(base_url, "/api/targets/toggle", method="POST", payload={})
    assert code_bad == 400
    code_unknown, _ = _request(base_url, "/api/targets/toggle", method="POST", payload={"id": "missing-id"})
    assert code_unknown == 404


def test_leash_and_guardrail_config_validation(live_server):
    base_url, _ = live_server
    code, updated = _request(
        base_url,
        "/api/leash",
        method="POST",
        payload={
            "leashed": False,
            "stealth_mode": True,
            "enforce_business_hours": False,
            "min_healthy_instances": 3,
            "max_blast_percent": 50,
            "operator_timezone": "UTC",
            "window_start": "08:30",
            "window_end": "17:30",
        },
    )
    assert code == 200
    assert updated["leashed"] is False
    assert updated["stealth_mode"] is True
    assert updated["min_healthy_instances"] == 3
    assert updated["max_blast_percent"] == 50
    assert updated["operator_timezone"] == "UTC"

    for invalid_payload in (
        {"leashed": "not-a-bool"},
        {"stealth_mode": 123},
        {"enforce_business_hours": "yes"},
        {"min_healthy_instances": -1},
        {"max_blast_percent": 0},
        {"operator_timezone": "Not/A_Zone"},
        {"window_start": "99:99"},
        {"window_end": "bad"},
    ):
        err_code, _ = _request(base_url, "/api/leash", method="POST", payload=invalid_payload)
        assert err_code == 400

    bad_json_code, _ = _request(base_url, "/api/leash", method="POST", payload="{not-json")
    assert bad_json_code == 400


def test_drills_ecs_ec2_history_and_reset(live_server):
    base_url, state = live_server

    # Dry-run ECS kill on prod-microservices
    code, res = _request(
        base_url,
        "/api/drill",
        method="POST",
        payload={"cloud": "aws", "fault": "ecs_kill", "stress_level": 2, "cluster": "prod-microservices"},
    )
    assert code == 200
    assert res["drill"]["status"] == "executed"
    assert res["drill"]["leashed"] is True
    assert "Stopped ECS task(s)" in res["drill"]["summary"]

    # Disarm leash and run LIVE ECS kill -> marks impacted task recovering, then reset restores it
    _request(base_url, "/api/leash", method="POST", payload={"leashed": False})
    code_live, res_live = _request(
        base_url,
        "/api/drill",
        method="POST",
        payload={"cloud": "aws", "fault": "ecs_kill", "stress_level": 3, "cluster": "prod-microservices"},
    )
    assert code_live == 200
    assert res_live["drill"]["status"] == "executed"
    assert res_live["drill"]["leashed"] is False
    assert len(res_live["drill"]["impacted"]) >= 1

    # Reset demo fleet restores all tasks to running
    code_reset, reset_res = _request(base_url, "/api/reset", method="POST", payload={})
    assert code_reset == 200
    assert reset_res["result"]["status"] == "reset"
    assert all(t["status"] == "running" for t in state.targets)

    # Exercise all other fault types
    for fault in ("termination", "latency", "stress", "observability", "security"):
        c, r = _request(base_url, "/api/drill", method="POST", payload={"cloud": "aws", "fault": fault, "stress_level": 2})
        assert c == 200
        assert r["drill"]["status"] == "executed"

    # High min_healthy protects all targets from termination / ecs_kill
    _request(base_url, "/api/leash", method="POST", payload={"min_healthy_instances": 10})
    code_prot, prot_res = _request(
        base_url,
        "/api/drill",
        method="POST",
        payload={"cloud": "aws", "fault": "ecs_kill", "cluster": "prod-microservices"},
    )
    assert code_prot == 200
    assert prot_res["drill"]["status"] == "skipped"
    assert "protected by MIN_HEALTHY_INSTANCES" in prot_res["drill"]["summary"]

    # Business hours gate blocks drill when enabled and outside window
    _request(base_url, "/api/leash", method="POST", payload={"enforce_business_hours": True})
    with patch.object(state, "check_business_hours", return_value=(False, "Weekend")):
        code_bh, bh_res = _request(base_url, "/api/drill", method="POST", payload={"cloud": "aws", "fault": "latency"})
        assert code_bh == 200
        assert bh_res["drill"]["status"] == "skipped"
        assert "Outside business hours" in bh_res["drill"]["summary"]

    # Validation errors on drill
    for bad_drill in (
        {"cloud": "digitalocean", "fault": "latency"},
        {"cloud": "aws", "fault": "invalid_fault"},
        {"cloud": "gcp", "fault": "ecs_kill"},
        {"cloud": "aws", "fault": "latency", "stress_level": "high"},
    ):
        err_c, _ = _request(base_url, "/api/drill", method="POST", payload=bad_drill)
        assert err_c == 400

    # Audit history captured drills
    code_hist, hist = _request(base_url, "/api/history")
    assert code_hist == 200
    assert len(hist["history"]) >= 8


def test_live_mode_delegates_to_aws_lambda():
    state = ChaosDashboardState(mode="live")
    state.enforce_business_hours = False
    fake_lambda_res = {"status": "executed", "summary": "Live ECS stop"}
    with patch("lambda_function.lambda_handler", return_value=fake_lambda_res) as mock_handler:
        record = state.execute_drill({"cloud": "aws", "fault": "ecs_kill", "stress_level": 2, "cluster": "prod-cluster"})
    assert record["status"] == "executed"
    assert record["summary"] == "Live ECS stop"
    mock_handler.assert_called_once_with({"fault": "ecs_kill", "stress_level": 2, "ecs_cluster": "prod-cluster"}, None)

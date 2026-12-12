import os
import sys
from datetime import datetime
from unittest.mock import MagicMock, patch
from zoneinfo import ZoneInfo

import pytest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "../aws")))
import lambda_function


@pytest.fixture(autouse=True)
def reset_env(monkeypatch):
    monkeypatch.setenv("OPERATOR_TIMEZONE", "America/Cancun")
    monkeypatch.setenv("WINDOW_START", "09:00")
    monkeypatch.setenv("WINDOW_END", "16:00")
    monkeypatch.delenv("ALLOW_WEEKENDS", raising=False)
    monkeypatch.setenv("LEASHED", "true")
    monkeypatch.setenv("STEALTH_MODE", "false")
    monkeypatch.setenv("MIN_HEALTHY_INSTANCES", "2")
    monkeypatch.setenv("MAX_BLAST_PERCENT", "25")
    monkeypatch.delenv("ECS_CLUSTER", raising=False)
    monkeypatch.delenv("SLACK_WEBHOOK_URL", raising=False)
    monkeypatch.delenv("TEAMS_WEBHOOK_URL", raising=False)
    monkeypatch.delenv("PAGERDUTY_ROUTING_KEY", raising=False)


# ---------------------------------------------------------------------------
# Business Hours Gatekeeping
# ---------------------------------------------------------------------------

def test_business_hours_allowed():
    mock_now = datetime(2026, 12, 9, 11, 30, tzinfo=ZoneInfo("America/Cancun"))
    with patch("lambda_function.datetime") as mock_dt:
        mock_dt.now.return_value = mock_now
        allowed, msg = lambda_function.is_within_business_hours()
        assert allowed is True
        assert "09:00-16:00" in msg


def test_business_hours_exact_boundaries():
    for hour, minute in ((9, 0), (16, 0)):
        mock_now = datetime(2026, 12, 9, hour, minute, tzinfo=ZoneInfo("America/Cancun"))
        with patch("lambda_function.datetime") as mock_dt:
            mock_dt.now.return_value = mock_now
            allowed, _ = lambda_function.is_within_business_hours()
            assert allowed is True


def test_business_hours_blocked_before_and_after_window():
    for hour, minute in ((8, 59), (16, 1)):
        mock_now = datetime(2026, 12, 9, hour, minute, tzinfo=ZoneInfo("America/Cancun"))
        with patch("lambda_function.datetime") as mock_dt:
            mock_dt.now.return_value = mock_now
            allowed, _ = lambda_function.is_within_business_hours()
            assert allowed is False


def test_business_hours_blocked_weekend():
    for day in (12, 13):  # Saturday, Sunday Dec 2026
        mock_now = datetime(2026, 12, day, 12, 0, tzinfo=ZoneInfo("America/Cancun"))
        with patch("lambda_function.datetime") as mock_dt:
            mock_dt.now.return_value = mock_now
            allowed, msg = lambda_function.is_within_business_hours()
            assert allowed is False
            assert "Weekend" in msg


def test_business_hours_weekend_opt_in(monkeypatch):
    monkeypatch.setenv("ALLOW_WEEKENDS", "true")
    sat_in_window = datetime(2026, 12, 12, 12, 0, tzinfo=ZoneInfo("America/Cancun"))
    with patch("lambda_function.datetime") as mock_dt:
        mock_dt.now.return_value = sat_in_window
        allowed, msg = lambda_function.is_within_business_hours()
        assert allowed is True
        assert "09:00-16:00" in msg

    sat_after_window = datetime(2026, 12, 12, 18, 0, tzinfo=ZoneInfo("America/Cancun"))
    with patch("lambda_function.datetime") as mock_dt:
        mock_dt.now.return_value = sat_after_window
        allowed, _ = lambda_function.is_within_business_hours()
        assert allowed is False


# ---------------------------------------------------------------------------
# EC2 Discovery & ASG Blast-Radius Guardrails
# ---------------------------------------------------------------------------

def test_get_chaos_targets_paginates_reservations():
    page1 = {
        "Reservations": [{"Instances": [
            {"InstanceId": "i-1", "Tags": [{"Key": "aws:autoscaling:groupName", "Value": "web-asg"}]},
        ]}],
        "NextToken": "tok-2",
    }
    page2 = {
        "Reservations": [{"Instances": [
            {"InstanceId": "i-2", "Tags": []},
        ]}],
    }
    with patch.object(lambda_function.ec2, "describe_instances", side_effect=[page1, page2]) as mock_desc:
        targets = lambda_function.get_chaos_targets()
    assert targets == [{"id": "i-1", "asg": "web-asg"}, {"id": "i-2", "asg": None}]
    assert mock_desc.call_count == 2


def test_blast_radius_protects_minimum_healthy_asg():
    target = {"id": "i-0123456789abcdef0", "asg": "prod-web-asg"}
    mock_asg = {"AutoScalingGroups": [{"Instances": [
        {"LifecycleState": "InService", "HealthStatus": "Healthy"},
        {"LifecycleState": "InService", "HealthStatus": "Healthy"},
        {"LifecycleState": "InService", "HealthStatus": "Unhealthy"},
    ]}]}
    with patch.object(lambda_function.autoscaling, "describe_auto_scaling_groups", return_value=mock_asg):
        safe, reason = lambda_function.is_safe_to_terminate(target, min_healthy=2)
        assert safe is False
        assert "Blast radius guard" in reason


def test_blast_radius_allows_termination_above_floor_and_standalone():
    standalone_safe, _ = lambda_function.is_safe_to_terminate({"id": "i-standalone", "asg": None}, min_healthy=2)
    assert standalone_safe is True

    mock_asg = {"AutoScalingGroups": [{"Instances": [
        {"LifecycleState": "InService", "HealthStatus": "Healthy"},
        {"LifecycleState": "InService", "HealthStatus": "Healthy"},
        {"LifecycleState": "InService", "HealthStatus": "Healthy"},
    ]}]}
    with patch.object(lambda_function.autoscaling, "describe_auto_scaling_groups", return_value=mock_asg):
        safe, reason = lambda_function.is_safe_to_terminate({"id": "i-1", "asg": "prod-web-asg"}, min_healthy=2)
        assert safe is True
        assert "3 -> 2" in reason

    with patch.object(lambda_function.autoscaling, "describe_auto_scaling_groups", return_value={"AutoScalingGroups": []}):
        missing_safe, reason = lambda_function.is_safe_to_terminate({"id": "i-2", "asg": "ghost-asg"}, min_healthy=2)
        assert missing_safe is True
        assert "ASG not found" in reason


def test_blast_radius_cross_checks_live_ec2_running_state():
    target = {"id": "i-2", "asg": "chaos-sandbox-asg"}
    # ASG still reports 3 InService/Healthy due to ~15-60s lag after i-1 was terminated.
    stale_asg = {"AutoScalingGroups": [{"Instances": [
        {"InstanceId": "i-1", "LifecycleState": "InService", "HealthStatus": "Healthy"},
        {"InstanceId": "i-2", "LifecycleState": "InService", "HealthStatus": "Healthy"},
        {"InstanceId": "i-3", "LifecycleState": "InService", "HealthStatus": "Healthy"},
    ]}]}

    # Live EC2 state shows only 2 running (i-1 is shutting-down) -> must block!
    ec2_two_running = {"Reservations": [{"Instances": [{"InstanceId": "i-2"}, {"InstanceId": "i-3"}]}]}
    with (
        patch.object(lambda_function.autoscaling, "describe_auto_scaling_groups", return_value=stale_asg),
        patch.object(lambda_function.ec2, "describe_instances", return_value=ec2_two_running) as mock_desc,
    ):
        safe, reason = lambda_function.is_safe_to_terminate(target, min_healthy=2)
        assert safe is False
        assert "2 healthy running instances" in reason
        filters = mock_desc.call_args.kwargs["Filters"]
        assert {"Name": "instance-state-name", "Values": ["running"]} in filters

    # When all 3 are genuinely running (across paginated EC2 responses) -> allowed (3 -> 2).
    page1 = {"Reservations": [{"Instances": [{"InstanceId": "i-1"}, {"InstanceId": "i-2"}]}], "NextToken": "p2"}
    page2 = {"Reservations": [{"Instances": [{"InstanceId": "i-3"}]}]}
    with (
        patch.object(lambda_function.autoscaling, "describe_auto_scaling_groups", return_value=stale_asg),
        patch.object(lambda_function.ec2, "describe_instances", side_effect=[page1, page2]) as mock_desc_paged,
    ):
        safe_ok, reason_ok = lambda_function.is_safe_to_terminate(target, min_healthy=2)
        assert safe_ok is True
        assert "3 -> 2" in reason_ok
        assert mock_desc_paged.call_count == 2


def test_inject_termination_leashed_live_and_all_protected():
    targets = [{"id": "i-safe", "asg": None}]
    with patch.object(lambda_function.ec2, "terminate_instances") as mock_term:
        summary = lambda_function.inject_termination(targets, leashed=True, min_healthy=2)
        assert "leashed=True" in summary
        mock_term.assert_not_called()

        summary_live = lambda_function.inject_termination(targets, leashed=False, min_healthy=2)
        assert "leashed=False" in summary_live
        mock_term.assert_called_once_with(InstanceIds=["i-safe"])

    protected = [{"id": "i-guarded", "asg": "tight-asg"}]
    with patch("lambda_function.is_safe_to_terminate", return_value=(False, "guarded")):
        skipped = lambda_function.inject_termination(protected, leashed=False, min_healthy=2)
        assert "Skipped termination" in skipped


# ---------------------------------------------------------------------------
# AWS ECS Discovery, Guardrails & Task Kill
# ---------------------------------------------------------------------------

def test_get_ecs_targets_discovers_and_filters_tagged_tasks():
    cluster_arn = "arn:aws:ecs:us-east-1:123456789012:cluster/prod-microservices"
    task_tagged_svc = {
        "taskArn": "arn:aws:ecs:us-east-1:123456789012:task/prod-microservices/abc111",
        "group": "service:orders-worker",
        "launchType": "FARGATE",
        "tags": [{"key": "chaos-enabled", "value": "true"}],
    }
    task_untagged = {
        "taskArn": "arn:aws:ecs:us-east-1:123456789012:task/prod-microservices/abc222",
        "group": "service:orders-worker",
        "launchType": "FARGATE",
        "tags": [{"key": "chaos-enabled", "value": "false"}],
    }
    task_standalone = {
        "taskArn": "arn:aws:ecs:us-east-1:123456789012:task/prod-microservices/abc333",
        "group": "family:nightly-etl",
        "launchType": "EC2",
        "tags": [{"key": "chaos-enabled", "value": "TRUE"}],
    }
    with (
        patch.object(lambda_function.ecs, "list_clusters", return_value={"clusterArns": [cluster_arn]}),
        patch.object(
            lambda_function.ecs,
            "list_tasks",
            side_effect=[
                {"taskArns": [task_tagged_svc["taskArn"], task_untagged["taskArn"]], "nextToken": "p2"},
                {"taskArns": [task_standalone["taskArn"]]},
            ],
        ),
        patch.object(
            lambda_function.ecs,
            "describe_tasks",
            return_value={"tasks": [task_tagged_svc, task_untagged, task_standalone]},
        ),
    ):
        found = lambda_function.get_ecs_targets()

    assert len(found) == 2
    assert found[0]["task_id"] == "abc111"
    assert found[0]["service"] == "orders-worker"
    assert found[0]["cluster_name"] == "prod-microservices"
    assert found[1]["task_id"] == "abc333"
    assert found[1]["service"] is None


def test_get_ecs_targets_with_explicit_cluster_filter():
    with (
        patch.object(lambda_function.ecs, "list_clusters") as mock_clusters,
        patch.object(lambda_function.ecs, "list_tasks", return_value={"taskArns": []}) as mock_tasks,
    ):
        found = lambda_function.get_ecs_targets(cluster_filter="prod-a, prod-b")
    assert found == []
    mock_clusters.assert_not_called()
    assert mock_tasks.call_count == 2


def test_is_safe_to_stop_ecs_task_guardrails():
    standalone = {"cluster": "c1", "service": None}
    safe, reason = lambda_function.is_safe_to_stop_ecs_task(standalone, min_healthy=2)
    assert safe is True
    assert "Standalone" in reason

    svc_target = {"cluster": "c1", "service": "checkout-api"}
    with patch.object(
        lambda_function.ecs,
        "describe_services",
        return_value={"services": [{"runningCount": 2, "desiredCount": 2}]},
    ):
        safe_blocked, reason_blocked = lambda_function.is_safe_to_stop_ecs_task(svc_target, min_healthy=2)
        assert safe_blocked is False
        assert "Blast radius guard" in reason_blocked

    with patch.object(
        lambda_function.ecs,
        "describe_services",
        return_value={"services": [{"runningCount": 4, "desiredCount": 4}]},
    ):
        safe_ok, reason_ok = lambda_function.is_safe_to_stop_ecs_task(svc_target, min_healthy=2, pending_stops=1)
        assert safe_ok is True
        assert "3 -> 2" in reason_ok
        safe_second_blocked, _ = lambda_function.is_safe_to_stop_ecs_task(svc_target, min_healthy=2, pending_stops=2)
        assert safe_second_blocked is False

    with patch.object(lambda_function.ecs, "describe_services", return_value={"services": []}):
        safe_missing, _ = lambda_function.is_safe_to_stop_ecs_task(svc_target, min_healthy=2)
        assert safe_missing is True


def test_inject_ecs_task_kill_respects_blast_cap_and_service_floor():
    assert "no eligible tasks" in lambda_function.inject_ecs_task_kill([], leashed=True, min_healthy=2)

    tasks = [
        {
            "task_arn": f"arn:aws:ecs:us-east-1:123:task/prod/t{i}",
            "task_id": f"t{i}",
            "cluster": "arn:aws:ecs:us-east-1:123:cluster/prod",
            "cluster_name": "prod",
            "service": "orders-worker",
            "launch_type": "FARGATE",
        }
        for i in range(4)
    ]
    # runningCount=3, min_healthy=2, max_blast=100% -> cap=4, but only 1 stop is safe before hitting floor 2!
    with (
        patch.object(
            lambda_function.ecs,
            "describe_services",
            return_value={"services": [{"runningCount": 3, "desiredCount": 4}]},
        ),
        patch.object(lambda_function.ecs, "stop_task") as mock_stop,
    ):
        summary = lambda_function.inject_ecs_task_kill(tasks, leashed=False, min_healthy=2, max_blast=100)
        assert mock_stop.call_count == 1
        assert "Stopped ECS task(s)" in summary
        assert "leashed=False" in summary

    # Leashed mode must never call ecs.stop_task
    with (
        patch.object(
            lambda_function.ecs,
            "describe_services",
            return_value={"services": [{"runningCount": 4, "desiredCount": 4}]},
        ),
        patch.object(lambda_function.ecs, "stop_task") as mock_stop_leashed,
    ):
        summary_leashed = lambda_function.inject_ecs_task_kill(tasks, leashed=True, min_healthy=2, max_blast=50)
        mock_stop_leashed.assert_not_called()
        assert "leashed=True" in summary_leashed

    # All tasks protected
    with patch.object(
        lambda_function.ecs,
        "describe_services",
        return_value={"services": [{"runningCount": 2, "desiredCount": 2}]},
    ):
        skipped = lambda_function.inject_ecs_task_kill(tasks, leashed=False, min_healthy=2, max_blast=50)
        assert "Skipped ECS task kill" in skipped


# ---------------------------------------------------------------------------
# SSM & Security Fault Injectors
# ---------------------------------------------------------------------------

def test_inject_latency_stress_and_observability():
    p1 = lambda_function.STRESS_PROFILES[1]
    p3 = lambda_function.STRESS_PROFILES[3]

    with patch.object(lambda_function.ssm, "send_command") as mock_ssm:
        lambda_function.inject_latency(["i-1"], p1, leashed=True)
        mock_ssm.assert_not_called()

        lambda_function.inject_latency(["i-1"], p1, leashed=False)
        cmd_l1 = mock_ssm.call_args.kwargs["Parameters"]["commands"][0]
        assert "delay 100ms" in cmd_l1
        assert "loss" not in cmd_l1

        lambda_function.inject_latency(["i-1"], p3, leashed=False)
        cmd_l3 = mock_ssm.call_args.kwargs["Parameters"]["commands"][0]
        assert "loss 5%" in cmd_l3

        lambda_function.inject_stress(["i-1"], p3, leashed=False)
        cmd_stress = mock_ssm.call_args.kwargs["Parameters"]["commands"][0]
        assert "timeout 180s" in cmd_stress
        assert "sleep 0.25" in cmd_stress

        obs_summary = lambda_function.inject_intermittent_observability(["i-1"], p3, leashed=False)
        assert "3x 100s gaps" in obs_summary
        cmd_obs = mock_ssm.call_args.kwargs["Parameters"]["commands"][0]
        assert "amazon-cloudwatch-agent" in cmd_obs


def test_inject_security_notification_cleans_up_canary():
    with (
        patch.object(lambda_function.iam, "create_user") as mock_create,
        patch.object(lambda_function.iam, "delete_user") as mock_delete,
    ):
        summary = lambda_function.inject_security_notification(leashed=True)
        assert "leashed=True" in summary
        mock_create.assert_not_called()
        mock_delete.assert_not_called()

        lambda_function.inject_security_notification(leashed=False)
        mock_create.assert_called_once()
        mock_delete.assert_called_once_with(UserName="chaos-canary-audit-user")

    # Even if create_user raises, delete_user must run in finally
    with (
        patch.object(lambda_function.iam, "create_user", side_effect=RuntimeError("boom")),
        patch.object(lambda_function.iam, "delete_user") as mock_delete_err,
    ):
        with pytest.raises(RuntimeError):
            lambda_function.inject_security_notification(leashed=False)
        mock_delete_err.assert_called_once_with(UserName="chaos-canary-audit-user")


# ---------------------------------------------------------------------------
# Notifications & End-to-End Handler
# ---------------------------------------------------------------------------

def test_send_notifications_normal_and_stealth(monkeypatch):
    monkeypatch.setenv("SLACK_WEBHOOK_URL", "https://hooks.slack.test/abc")
    monkeypatch.setenv("TEAMS_WEBHOOK_URL", "https://teams.test/xyz")
    monkeypatch.setenv("PAGERDUTY_ROUTING_KEY", "pd-key-123")

    with patch("lambda_function._post_json") as mock_post:
        lambda_function.send_notifications("Chaos Drill", "Details", stealth_mode=False)
        assert mock_post.call_count == 3
        pd_payload = mock_post.call_args_list[2].args[1]
        assert pd_payload["payload"]["severity"] == "warning"

    with patch("lambda_function._post_json") as mock_post_stealth:
        lambda_function.send_notifications("Chaos Drill", "Details", stealth_mode=True)
        assert mock_post_stealth.call_count == 1
        pd_payload = mock_post_stealth.call_args.args[1]
        assert pd_payload["payload"]["severity"] == "info"


def test_post_json_uses_urllib_request():
    fake_resp = MagicMock()
    fake_resp.__enter__.return_value = fake_resp
    fake_resp.read.return_value = b"ok"
    with patch("lambda_function.urllib.request.urlopen", return_value=fake_resp) as mock_open:
        lambda_function._post_json("https://example.test/hook", {"hello": "world"})
        req = mock_open.call_args.args[0]
        assert req.full_url == "https://example.test/hook"
        assert req.get_method() == "POST"
        assert req.headers["Content-type"] == "application/json"


def test_lambda_handler_end_to_end_paths():
    with patch("lambda_function.is_within_business_hours", return_value=(False, "Weekend")):
        res = lambda_function.lambda_handler({"fault": "latency"}, None)
        assert res["status"] == "skipped"
        assert "Outside business hours" in res["reason"]

    with patch("lambda_function.is_within_business_hours", return_value=(True, "Wed 11:00")):
        err = lambda_function.lambda_handler({"fault": "not-a-fault"}, None)
        assert err["status"] == "error"

        with patch("lambda_function.get_chaos_targets", return_value=[]):
            skip_ec2 = lambda_function.lambda_handler({"fault": "latency"}, None)
            assert skip_ec2["status"] == "skipped"

        with patch("lambda_function.get_ecs_targets", return_value=[]):
            skip_ecs = lambda_function.lambda_handler({"fault": "ecs_kill"}, None)
            assert skip_ecs["status"] == "skipped"

        # Security drill works even with zero EC2 targets and clamps stress_level
        with patch("lambda_function.send_notifications") as mock_notify:
            sec = lambda_function.lambda_handler({"fault": "security", "stress_level": 99}, None)
            assert sec["status"] == "executed"
            assert sec["stress_level"] == 4
            mock_notify.assert_called_once()

        # ECS drill executes end-to-end with cluster filter
        fake_ecs_target = [{
            "task_arn": "arn:aws:ecs:us-east-1:123:task/prod/t1",
            "task_id": "t1",
            "cluster": "arn:aws:ecs:us-east-1:123:cluster/prod",
            "cluster_name": "prod",
            "service": None,
            "launch_type": "FARGATE",
        }]
        with (
            patch("lambda_function.get_ecs_targets", return_value=fake_ecs_target) as mock_get_ecs,
            patch("lambda_function.send_notifications"),
        ):
            ecs_res = lambda_function.lambda_handler({"fault": "ecs_kill", "ecs_cluster": "prod", "stress_level": 0}, None)
            assert ecs_res["status"] == "executed"
            assert ecs_res["stress_level"] == 1
            mock_get_ecs.assert_called_once_with(cluster_filter="prod")

        # EC2 faults execute cleanly
        fake_ec2 = [{"id": "i-1", "asg": None}, {"id": "i-2", "asg": None}]
        for fault_name in ("termination", "latency", "stress", "observability"):
            with (
                patch("lambda_function.get_chaos_targets", return_value=fake_ec2),
                patch("lambda_function.send_notifications"),
            ):
                out = lambda_function.lambda_handler({"fault": fault_name, "stress_level": 2}, None)
                assert out["status"] == "executed"
                assert out["fault"] == fault_name

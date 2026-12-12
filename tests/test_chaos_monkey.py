import os, sys
from datetime import datetime
from unittest.mock import patch
from zoneinfo import ZoneInfo
import pytest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "../aws")))
import lambda_function

@pytest.fixture(autouse=True)
def reset_env(monkeypatch):
    monkeypatch.setenv("OPERATOR_TIMEZONE", "America/Cancun")
    monkeypatch.setenv("WINDOW_START", "09:00")
    monkeypatch.setenv("WINDOW_END", "16:00")
    monkeypatch.setenv("LEASHED", "true")
    monkeypatch.setenv("MIN_HEALTHY_INSTANCES", "2")
    monkeypatch.setenv("MAX_BLAST_PERCENT", "25")

def test_business_hours_allowed():
    mock_now = datetime(2026, 12, 9, 11, 30, tzinfo=ZoneInfo("America/Cancun"))
    with patch("lambda_function.datetime") as mock_dt:
        mock_dt.now.return_value = mock_now
        allowed, _ = lambda_function.is_within_business_hours()
        assert allowed is True

def test_business_hours_blocked_weekend():
    mock_now = datetime(2026, 12, 12, 12, 0, tzinfo=ZoneInfo("America/Cancun"))
    with patch("lambda_function.datetime") as mock_dt:
        mock_dt.now.return_value = mock_now
        allowed, _ = lambda_function.is_within_business_hours()
        assert allowed is False

def test_blast_radius_protects_minimum_healthy_asg():
    target = {"id": "i-0123456789abcdef0", "asg": "prod-web-asg"}
    mock_asg = {"AutoScalingGroups": [{"Instances": [
        {"LifecycleState": "InService", "HealthStatus": "Healthy"},
        {"LifecycleState": "InService", "HealthStatus": "Healthy"},
    ]}]}
    with patch.object(lambda_function.autoscaling, "describe_auto_scaling_groups", return_value=mock_asg):
        safe, _ = lambda_function.is_safe_to_terminate(target, min_healthy=2)
        assert safe is False

import importlib.machinery
import importlib.util
import json
import os
import sys
import types
from datetime import datetime
from unittest.mock import MagicMock, patch
from zoneinfo import ZoneInfo

import pytest

ROOT_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))


def _load_module_from_path(name: str, rel_path: str):
    full_path = os.path.join(ROOT_DIR, rel_path)
    loader = importlib.machinery.SourceFileLoader(name, full_path)
    spec = importlib.util.spec_from_loader(name, loader)
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    return mod


# ---------------------------------------------------------------------------
# chaos-cli Tests
# ---------------------------------------------------------------------------

def test_cli_tag_and_ecs_guard():
    cli = _load_module_from_path("chaos_cli_mod", "chaos-cli")
    with patch.object(cli, "run_cmd") as mock_run:
        cli.main(["tag", "aws", "ecs-enable", "arn:aws:ecs:us-east-1:123:task/c/t1"])
        cmd = mock_run.call_args.args[0]
        assert cmd[0].endswith("scripts/taggers/aws-chaos-tagger.sh")
        assert cmd[1:] == ["ecs-enable", "arn:aws:ecs:us-east-1:123:task/c/t1"]

    with pytest.raises(SystemExit) as exc:
        cli.main(["tag", "gcp", "ecs-enable", "some-vm"])
    assert exc.value.code == 2


def test_cli_drill_all_clouds_and_ecs_cluster():
    cli = _load_module_from_path("chaos_cli_mod", "chaos-cli")
    with patch.object(cli, "run_cmd") as mock_run:
        cli.main(["drill", "aws", "--fault", "ecs_kill", "--level", "3", "--cluster", "prod-ecs"])
        cmd = mock_run.call_args.args[0]
        assert cmd[:3] == ["aws", "lambda", "invoke"]
        payload = json.loads(cmd[cmd.index("--payload") + 1])
        assert payload == {"fault": "ecs_kill", "stress_level": 3, "ecs_cluster": "prod-ecs"}

        cli.main(["drill", "gcp", "--fault", "termination", "--level", "2"])
        assert mock_run.call_args.args[0][:3] == ["gcloud", "functions", "call"]

        cli.main(["drill", "azure", "--fault", "termination", "--resource-group", "rg-test"])
        assert mock_run.call_args.args[0][:4] == ["az", "functionapp", "function", "invoke"]

        cli.main(["drill", "oci", "--fault", "termination", "--function-name", "ocid1.fn.test"])
        assert mock_run.call_args.args[0][:4] == ["oci", "fn", "function", "invoke"]


def test_cli_leash_dashboard_and_nonzero_exit(capsys):
    cli = _load_module_from_path("chaos_cli_mod", "chaos-cli")
    with patch.object(cli, "run_cmd") as mock_run:
        cli.main(["leash", "aws", "false", "--timezone", "UTC"])
        assert "LEASHED=false" in " ".join(mock_run.call_args.args[0])

        cli.main(["dashboard", "--host", "0.0.0.0", "--port", "9090", "--mode", "demo"])
        dash_cmd = mock_run.call_args.args[0]
        assert dash_cmd[1].endswith("dashboard/server.py")
        assert "--port" in dash_cmd and "9090" in dash_cmd

    cli.main(["leash", "gcp", "true"])
    assert "Update LEASHED=true" in capsys.readouterr().out

    with patch("subprocess.run", return_value=MagicMock(returncode=7)):
        with pytest.raises(SystemExit) as exc:
            cli.run_cmd(["false"])
        assert exc.value.code == 7


# ---------------------------------------------------------------------------
# Multi-Cloud Handlers (GCP, Azure, OCI) with Stubbed SDKs
# ---------------------------------------------------------------------------

def test_gcp_handler_guardrails(monkeypatch):
    fake_ff = types.ModuleType("functions_framework")
    fake_ff.http = lambda fn: fn

    fake_compute = MagicMock()
    fake_google = types.ModuleType("google")
    fake_cloud = types.ModuleType("google.cloud")
    fake_cloud.compute_v1 = fake_compute
    fake_google.cloud = fake_cloud

    monkeypatch.setitem(sys.modules, "functions_framework", fake_ff)
    monkeypatch.setitem(sys.modules, "google", fake_google)
    monkeypatch.setitem(sys.modules, "google.cloud", fake_cloud)
    monkeypatch.setenv("GCP_PROJECT", "demo-proj")
    monkeypatch.setenv("MIN_HEALTHY_INSTANCES", "2")
    monkeypatch.setenv("LEASHED", "false")

    gcp_mod = _load_module_from_path("gcp_main_test", "gcp/main.py")

    # Weekend -> skipped
    with patch.object(gcp_mod, "datetime") as mock_dt:
        mock_dt.now.return_value = datetime(2026, 12, 12, 12, 0, tzinfo=ZoneInfo("America/Cancun"))
        assert gcp_mod.gcp_chaos_monkey(None)["status"] == "skipped"

    # Weekday with <= min_healthy -> skipped
    client_inst = fake_compute.InstancesClient.return_value
    client_inst.list.return_value = [MagicMock(name="vm1"), MagicMock(name="vm2")]
    with patch.object(gcp_mod, "datetime") as mock_dt:
        mock_dt.now.return_value = datetime(2026, 12, 9, 11, 0, tzinfo=ZoneInfo("America/Cancun"))
        res = gcp_mod.gcp_chaos_monkey(None)
        assert res["status"] == "skipped"
        client_inst.delete.assert_not_called()

    # Weekday with 3 running instances -> deletes 1
    vm1, vm2, vm3 = MagicMock(), MagicMock(), MagicMock()
    vm1.name, vm2.name, vm3.name = "vm-1", "vm-2", "vm-3"
    client_inst.list.return_value = [vm1, vm2, vm3]
    with patch.object(gcp_mod, "datetime") as mock_dt:
        mock_dt.now.return_value = datetime(2026, 12, 9, 11, 0, tzinfo=ZoneInfo("America/Cancun"))
        res_ok = gcp_mod.gcp_chaos_monkey(None)
        assert res_ok["status"] == "executed"
        client_inst.delete.assert_called_once()


def test_azure_handler_guardrails(monkeypatch):
    fake_azure = types.ModuleType("azure")
    fake_funcs = types.ModuleType("azure.functions")
    fake_identity = types.ModuleType("azure.identity")
    fake_mgmt = types.ModuleType("azure.mgmt")
    fake_compute = types.ModuleType("azure.mgmt.compute")

    class _FakeApp:
        def timer_trigger(self, **kwargs):
            return lambda fn: fn

    fake_funcs.FunctionApp = _FakeApp
    fake_funcs.TimerRequest = object
    fake_identity.DefaultAzureCredential = MagicMock()
    mock_client_cls = MagicMock()
    fake_compute.ComputeManagementClient = mock_client_cls

    monkeypatch.setitem(sys.modules, "azure", fake_azure)
    monkeypatch.setitem(sys.modules, "azure.functions", fake_funcs)
    monkeypatch.setitem(sys.modules, "azure.identity", fake_identity)
    monkeypatch.setitem(sys.modules, "azure.mgmt", fake_mgmt)
    monkeypatch.setitem(sys.modules, "azure.mgmt.compute", fake_compute)
    monkeypatch.setenv("AZURE_SUBSCRIPTION_ID", "sub-123")
    monkeypatch.setenv("AZURE_RESOURCE_GROUP", "rg-chaos")
    monkeypatch.setenv("MIN_HEALTHY_INSTANCES", "2")
    monkeypatch.setenv("LEASHED", "false")

    az_mod = _load_module_from_path("azure_func_test", "azure/function_app.py")

    vms = [MagicMock(tags={"chaos-enabled": "true"}) for _ in range(3)]
    for idx, vm in enumerate(vms):
        vm.name = f"az-vm-{idx}"
    mock_client_cls.return_value.virtual_machines.list.return_value = vms

    with patch.object(az_mod, "datetime") as mock_dt:
        mock_dt.now.return_value = datetime(2026, 12, 9, 11, 0, tzinfo=ZoneInfo("America/Cancun"))
        az_mod.azure_chaos_monkey(None)
        mock_client_cls.return_value.virtual_machines.begin_delete.assert_called_once()


def test_oci_handler_guardrails(monkeypatch):
    fake_oci = types.ModuleType("oci")
    fake_oci.auth = types.SimpleNamespace(signers=types.SimpleNamespace(get_resource_principals_signer=MagicMock()))
    mock_compute_cls = MagicMock()
    fake_oci.core = types.SimpleNamespace(ComputeClient=mock_compute_cls)

    fake_fdk = types.ModuleType("fdk")
    fake_fdk.response = types.SimpleNamespace(Response=lambda ctx, response_data="": json.loads(response_data))

    monkeypatch.setitem(sys.modules, "oci", fake_oci)
    monkeypatch.setitem(sys.modules, "fdk", fake_fdk)
    monkeypatch.setenv("OCI_COMPARTMENT_ID", "ocid1.compartment.test")
    monkeypatch.setenv("MIN_HEALTHY_INSTANCES", "2")
    monkeypatch.setenv("LEASHED", "false")

    oci_mod = _load_module_from_path("oci_func_test", "oci/func.py")

    instances = [MagicMock(id=f"ocid1.inst.{i}", freeform_tags={"chaos-enabled": "true"}) for i in range(3)]
    mock_compute_cls.return_value.list_instances.return_value = MagicMock(data=instances)

    with patch.object(oci_mod, "datetime") as mock_dt:
        mock_dt.now.return_value = datetime(2026, 12, 9, 11, 0, tzinfo=ZoneInfo("America/Cancun"))
        out = oci_mod.handler(None)
        assert out["status"] == "executed"
        mock_compute_cls.return_value.terminate_instance.assert_called_once()

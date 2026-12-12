import os, random
from datetime import datetime, time
from zoneinfo import ZoneInfo
import azure.functions as func
from azure.identity import DefaultAzureCredential
from azure.mgmt.compute import ComputeManagementClient

app = func.FunctionApp()

@app.timer_trigger(schedule="0 */30 * * * 1-5", arg_name="mytimer", run_on_startup=False)
def azure_chaos_monkey(mytimer: func.TimerRequest) -> None:
    tz = os.environ.get("OPERATOR_TIMEZONE", "America/Cancun")
    now = datetime.now(ZoneInfo(tz))
    s_h, s_m = map(int, os.environ.get("WINDOW_START", "09:00").split(":"))
    e_h, e_m = map(int, os.environ.get("WINDOW_END", "16:00").split(":"))
    if now.weekday() >= 5 or not (time(s_h, s_m) <= now.time() <= time(e_h, e_m)):
        return

    compute = ComputeManagementClient(DefaultAzureCredential(), os.environ["AZURE_SUBSCRIPTION_ID"])
    rg = os.environ["AZURE_RESOURCE_GROUP"]
    targets = [vm.name for vm in compute.virtual_machines.list(rg) if (vm.tags or {}).get("chaos-enabled") == "true"]
    if len(targets) > int(os.environ.get("MIN_HEALTHY_INSTANCES", "2")) and os.environ.get("LEASHED", "true").lower() == "false":
        compute.virtual_machines.begin_delete(rg, random.choice(targets))

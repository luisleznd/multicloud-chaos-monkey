import json, os, random
from datetime import datetime, time
from zoneinfo import ZoneInfo
import functions_framework
from google.cloud import compute_v1

@functions_framework.http
def gcp_chaos_monkey(request):
    raw = request.get_data() if request is not None else b""
    if raw:
        try:
            payload = json.loads(raw)
        except ValueError:
            payload = None
        if not isinstance(payload, dict) or set(payload) - {"fault"} or payload.get("fault", "termination") != "termination":
            return {"status": "rejected", "reason": "GCP accepts only a termination request, without level or cluster options"}, 400

    tz = os.environ.get("OPERATOR_TIMEZONE", "America/Cancun")
    now = datetime.now(ZoneInfo(tz))
    s_h, s_m = map(int, os.environ.get("WINDOW_START", "09:00").split(":"))
    e_h, e_m = map(int, os.environ.get("WINDOW_END", "16:00").split(":"))
    if now.weekday() >= 5 or not (time(s_h, s_m) <= now.time() <= time(e_h, e_m)):
        return {"status": "skipped", "reason": "Outside business hours"}

    project, zone = os.environ["GCP_PROJECT"], os.environ.get("GCP_ZONE", "us-central1-a")
    leashed = os.environ.get("LEASHED", "true").lower() == "true"
    min_healthy = int(os.environ.get("MIN_HEALTHY_INSTANCES", "2"))

    client = compute_v1.InstancesClient()
    req = compute_v1.ListInstancesRequest(project=project, zone=zone, filter="labels.chaos-enabled=true AND status=RUNNING")
    targets = [i.name for i in client.list(request=req)]
    if len(targets) <= min_healthy:
        return {"status": "skipped", "reason": "Protected by MIN_HEALTHY_INSTANCES"}

    victim = random.choice(targets)
    if not leashed:
        client.delete(project=project, zone=zone, instance=victim)
    return {"status": "executed", "victim": victim, "leashed": leashed}

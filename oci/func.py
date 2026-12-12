import io, json, os, random
from datetime import datetime, time
from zoneinfo import ZoneInfo
import oci
from fdk import response

def handler(ctx, data: io.BytesIO = None):
    raw = data.getvalue() if data is not None else b""
    if raw:
        try:
            payload = json.loads(raw)
        except ValueError:
            payload = None
        if not isinstance(payload, dict) or set(payload) - {"fault"} or payload.get("fault", "termination") != "termination":
            body = {"status": "rejected", "reason": "OCI accepts only a termination request, without level or cluster options"}
            return response.Response(ctx, response_data=json.dumps(body), status_code=400)

    tz = os.environ.get("OPERATOR_TIMEZONE", "America/Cancun")
    now = datetime.now(ZoneInfo(tz))
    s_h, s_m = map(int, os.environ.get("WINDOW_START", "09:00").split(":"))
    e_h, e_m = map(int, os.environ.get("WINDOW_END", "16:00").split(":"))
    if now.weekday() >= 5 or not (time(s_h, s_m) <= now.time() <= time(e_h, e_m)):
        return response.Response(ctx, response_data=json.dumps({"status": "skipped"}))

    signer = oci.auth.signers.get_resource_principals_signer()
    compute = oci.core.ComputeClient(config={}, signer=signer)
    targets = [
        i for i in compute.list_instances(compartment_id=os.environ["OCI_COMPARTMENT_ID"], lifecycle_state="RUNNING").data
        if (i.freeform_tags or {}).get("chaos-enabled") == "true"
    ]
    if len(targets) > int(os.environ.get("MIN_HEALTHY_INSTANCES", "2")) and os.environ.get("LEASHED", "true").lower() == "false":
        compute.terminate_instance(instance_id=random.choice(targets).id)
    return response.Response(ctx, response_data=json.dumps({"status": "executed"}))

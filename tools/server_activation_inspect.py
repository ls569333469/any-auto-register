"""查看新账号的激活步骤记录，并做实时状态审计。"""
import json
import sys

sys.path.insert(0, "/opt/muse")

import requests  # noqa: E402
from sqlmodel import Session, select  # noqa: E402

from core.db import MuseAttempt, engine  # noqa: E402
from platforms.muse import app_storage  # noqa: E402
from platforms.muse.app_transport import build_device_identity  # noqa: E402

MODULE = "http://127.0.0.1:18081"
BASE = "https://hatch-api.meta.ai"
EMAIL = "sbcsrof6ciwq@portfolink.vps.cd"


def get(path, token, identity, query=""):
    url = BASE + path + query
    headers = {"Accept": "application/json", "X-API-Version": "1.0.0",
               "Authorization": "Bearer " + token, **identity}
    resp = requests.post(MODULE + "/forward",
                         json={"url": url, "method": "GET", "headers": headers, "body": ""},
                         timeout=40, proxies={"http": None, "https": None})
    result = resp.json().get("result", "")
    if "|" not in result:
        return None
    try:
        return json.loads(result.split("|", 1)[1])
    except Exception:  # noqa: BLE001
        return None


with Session(engine) as session:
    rows = session.exec(select(MuseAttempt)).all()

row = [r for r in rows if r.email == EMAIL][0]
public = json.loads(row.public_json or "{}")
print("=== 激活记录 ===")
activation = public.get("activation") or {}
print("accepted:", activation.get("accepted"), "skipped:", activation.get("skipped"))
for step in activation.get("steps", []):
    print(" ", json.dumps(step, ensure_ascii=False)[:170])
print("after:", json.dumps(activation.get("after"), ensure_ascii=False))
print()
print("id_for_aymh:", (public.get("id_for_aymh") or "")[:48])
print("identity 已存:", bool(public.get("device_identity")))
print()

credentials = app_storage.recoverable_credentials(row)
device_id = public.get("device_id") or row.device_id
identity = build_device_identity(device_id)
token = credentials["abra_access_token"]
print("=== 实时状态 ===")
age = get("/hatch/age_verification/status", token, identity) or {}
tos = get("/hatch/tos_status", token, identity) or {}
act = get("/hatch/activation_statuses", token, identity, f"?device_id={device_id}") or {}
print("age  :", age.get("state"))
print("tos  :", tos.get("has_accepted_tos"), "meta_ai:", tos.get("has_accepted_meta_ai_tos"))
for key in ("ccv_status", "waitlist_status", "is_tos_accepted", "has_completed_activation",
            "has_hatch_access", "has_provisioned_vm"):
    print(f"{key:26}:", act.get(key))

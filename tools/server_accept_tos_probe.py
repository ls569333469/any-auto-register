"""打印 tos_status 完整响应，并按响应里的真实字段重试 accept_tos。"""
import base64
import json
import sys

sys.path.insert(0, "/opt/muse")

import requests  # noqa: E402
from sqlmodel import Session, select  # noqa: E402

from core.db import MuseAttempt, engine  # noqa: E402
from platforms.muse import app_storage  # noqa: E402

MODULE = "http://127.0.0.1:18081"
BASE = "https://hatch-api.meta.ai"
TARGET = sys.argv[1] if len(sys.argv) > 1 else "sbcsrof6ciwq@portfolink.vps.cd"


def call(method, path, token, identity, payload=None):
    headers = {"Accept": "application/json", "X-API-Version": "1.0.0",
               "Authorization": "Bearer " + token, **identity}
    body = json.dumps(payload) if payload is not None else ""
    resp = requests.post(MODULE + "/forward",
                         json={"url": BASE + path, "method": method,
                               "headers": headers, "body": body},
                         timeout=40, proxies={"http": None, "https": None})
    result = resp.json().get("result", "")
    if "|" not in result:
        return None, result[:100]
    status, text = result.split("|", 1)
    try:
        return int(status), json.loads(text)
    except Exception:  # noqa: BLE001
        return int(status), text[:140]


with Session(engine) as session:
    rows = session.exec(select(MuseAttempt)).all()
row = [r for r in rows if r.email == TARGET][0]
public = json.loads(row.public_json or "{}")
credentials = app_storage.recoverable_credentials(row) or {}
identity = public.get("device_identity") or {}
device_id = public.get("device_id") or ""
token = credentials.get("abra_access_token") or ""

status, tos = call("GET", "/hatch/tos_status", token, identity)
print("=== tos_status 完整响应 ===")
print(json.dumps(tos, ensure_ascii=False, indent=2)[:1200])
print()

version = tos.get("disclosure_version") if isinstance(tos, dict) else ""
entity = tos.get("disclosure_entity") if isinstance(tos, dict) else ""

variants = [
    {"disclosure_version": version, "disclosure_entity": entity},
    {"disclosure_version": version, "disclosure_entity": entity or "META"},
    {"disclosure_version": version, "disclosure_entity": ""},
    {"disclosure_version": version},
    {"disclosure_version_id": version, "disclosure_entity_id": entity},
    {"disclosure_version": version, "disclosure_entity": entity, "is_accepted": True},
]

print("=== accept_tos 重试 ===")
for payload in variants:
    status, body = call("POST", "/hatch/accept_tos", token, identity, payload)
    print(f"{str(payload)[:96]:98} -> {status} {str(body)[:90]}")

status, tos2 = call("GET", "/hatch/tos_status", token, identity)
print()
print("重试后 has_accepted_tos =", tos2.get("has_accepted_tos") if isinstance(tos2, dict) else tos2)

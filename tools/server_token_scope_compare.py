"""对照三种 token 读取同一账号的状态，定位「200 但回读不变」的作用域问题。

token 来源：
  1) abra_access_token  —— 开户响应里的凭证（_read_status 用它）
  2) start 会话 token   —— start 响应里的 access_token（raw_post 用它）
  3) frl_access_token   —— FRL 独立存储
"""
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


def get(path, token, identity, query=""):
    headers = {"Accept": "application/json", "X-API-Version": "1.0.0",
               "Authorization": "Bearer " + token, **identity}
    resp = requests.post(MODULE + "/forward",
                         json={"url": BASE + path + query, "method": "GET",
                               "headers": headers, "body": ""},
                         timeout=40, proxies={"http": None, "https": None})
    result = resp.json().get("result", "")
    if "|" not in result:
        return None, result[:80]
    status, text = result.split("|", 1)
    try:
        return int(status), json.loads(text)
    except Exception:  # noqa: BLE001
        return int(status), text[:120]


with Session(engine) as session:
    rows = session.exec(select(MuseAttempt)).all()

row = [r for r in rows if r.email == TARGET][0]
public = json.loads(row.public_json or "{}")
credentials = app_storage.recoverable_credentials(row) or {}
identity = public.get("device_identity") or {}
device_id = public.get("device_id") or row.device_id or ""

# 从证据里找 start 阶段的响应体，取出会话 access_token
session_token = ""
evidence = []
if row.evidence_cipher:
    try:
        evidence = app_storage.secret_box.decrypt_json(row.evidence_cipher) or []
    except Exception as exc:  # noqa: BLE001
        print("证据解密失败:", type(exc).__name__)
for record in evidence:
    if record.get("stage") != "start":
        continue
    try:
        data = json.loads(base64.b64decode(record.get("response_body_base64") or ""))
    except Exception:  # noqa: BLE001
        continue
    token = data.get("access_token") or ""
    if token:
        session_token = token
        break

print("账号:", row.email)
print("device_id:", device_id)
print("identity 字段:", sorted(identity) if identity else "未存")
print("abra token:", bool(credentials.get("abra_access_token")))
print("会话 token:", bool(session_token))
print("frl token:", bool(credentials.get("frl_access_token")))
print("证据记录数:", len(evidence))
print()

tokens = {
    "abra": credentials.get("abra_access_token") or "",
    "session": session_token,
    "frl": credentials.get("frl_access_token") or "",
}
for label, token in tokens.items():
    if not token:
        print(f"--- {label}: 无 token ---\n")
        continue
    print(f"--- {label} ---")
    status, tos = get("/hatch/tos_status", token, identity)
    print(f"  tos        {status} accepted={tos.get('has_accepted_tos') if isinstance(tos, dict) else tos}")
    status, act = get("/hatch/activation_statuses", token, identity,
                      f"?device_id={device_id}" if device_id else "")
    if isinstance(act, dict):
        print(f"  activation {status} waitlist={act.get('waitlist_status')} "
              f"tos={act.get('is_tos_accepted')} hatch={act.get('has_hatch_access')} "
              f"vm={act.get('has_provisioned_vm')} completed={act.get('has_completed_activation')}")
    else:
        print(f"  activation {status} {str(act)[:100]}")
    status, prof = get("/hatch/viewer/profile", token, identity)
    print(f"  profile    {status} {str(prof)[:90]}")
    print()

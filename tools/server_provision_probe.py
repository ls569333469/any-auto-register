"""探测 /hatch/auth/save_account 与 /hatch/auth/dbl_provision 的可用参数组合。

老账号没有存 id_for_aymh（它来自 start 响应），这里尝试几种替代值。
"""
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


def call(path, token, identity, payload):
    headers = {"Accept": "application/json", "X-API-Version": "1.0.0",
               "Authorization": "Bearer " + token, **identity}
    request = {"url": BASE + path, "method": "POST", "headers": headers,
               "body": json.dumps(payload)}
    resp = requests.post(MODULE + "/forward", json=request, timeout=45,
                         proxies={"http": None, "https": None})
    return resp.json().get("result", "")[:220]


with Session(engine) as session:
    rows = session.exec(select(MuseAttempt)).all()

row = rows[0]
credentials = app_storage.recoverable_credentials(row)
public = json.loads(row.public_json or "{}") if row.public_json else {}
device_id = public.get("device_id") or row.device_id or ""
identity = build_device_identity(device_id)
token = credentials["abra_access_token"]
frl = credentials.get("frl_access_token") or ""
machine = identity["X-FB-Integrity-Machine-Id"]

print("账号:", row.email)
print("device_id:", device_id)
print("frl 存在:", bool(frl))
print("machine_id:", machine)
print()

variants = [
    {"frl_access_token": frl, "aymh_device_id": device_id},
    {"frl_access_token": frl, "aymh_device_id": machine},
    {"frl_access_token": frl, "aymh_device_id": device_id.lower()},
    {"frl_access_token": frl},
    {"frl_access_token": frl, "device_id": device_id},
]

for path in ("/hatch/auth/save_account", "/hatch/auth/dbl_provision"):
    print(f"--- {path} ---")
    for payload in variants:
        label = {k: (str(v)[:16] + "…" if len(str(v)) > 16 else v) for k, v in payload.items()}
        print(f"  {str(sorted(payload)):52} -> {call(path, token, identity, payload)}")
    print()

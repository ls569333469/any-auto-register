"""用账号自身 device_id + 完整设备身份头，测试状态接口是否可读。"""
import json
import sys

sys.path.insert(0, "/opt/muse")

import requests  # noqa: E402
from sqlmodel import Session, select  # noqa: E402

from core.db import MuseAttempt, engine  # noqa: E402
from platforms.muse import app_storage  # noqa: E402
from platforms.muse.app_transport import build_device_identity  # noqa: E402

MODULE = "http://127.0.0.1:18081"


def call(url, token, identity):
    headers = {"Accept": "application/json", "X-API-Version": "1.0.0",
               "Authorization": "Bearer " + token, **identity}
    payload = {"url": url, "method": "GET", "headers": headers, "body": ""}
    resp = requests.post(MODULE + "/forward", json=payload, timeout=40,
                         proxies={"http": None, "https": None})
    return resp.json().get("result", "")[:260]


with Session(engine) as session:
    rows = session.exec(select(MuseAttempt)).all()

row = rows[-1]
credentials = app_storage.recoverable_credentials(row)
public = json.loads(row.public_json or "{}")
device_id = public.get("device_id") or row.device_id
print("账号:", row.email)
print("device_id:", device_id)
identity = build_device_identity(device_id)
print("身份头:", {k: (v[:18] + "…" if len(v) > 18 else v) for k, v in identity.items()})
print()

for label, path in (("profile", "/hatch/viewer/profile"),
                    ("age", "/hatch/age_verification/status"),
                    ("tos", "/hatch/tos_status")):
    result = call("https://hatch-api.meta.ai" + path, credentials["abra_access_token"], identity)
    print(f"{label:8} {result}")

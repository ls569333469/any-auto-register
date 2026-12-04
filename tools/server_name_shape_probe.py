"""探测 /hatch/viewer/name 的正确 payload 形状（400 无副作用）。"""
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
NAME = "Kenji"


def call(path, token, identity, payload):
    headers = {"Accept": "application/json", "X-API-Version": "1.0.0",
               "Authorization": "Bearer " + token, **identity}
    request = {"url": BASE + path, "method": "POST", "headers": headers,
               "body": json.dumps(payload)}
    resp = requests.post(MODULE + "/forward", json=request, timeout=40,
                         proxies={"http": None, "https": None})
    result = resp.json().get("result", "")
    return result[:210]


with Session(engine) as session:
    rows = session.exec(select(MuseAttempt)).all()

row = rows[0]
credentials = app_storage.recoverable_credentials(row)
public = json.loads(row.public_json or "{}") if row.public_json else {}
device_id = public.get("device_id") or row.device_id or ""
identity = build_device_identity(device_id)
token = credentials["abra_access_token"]

variants = [
    {"name": NAME},
    {"assistant_name": NAME},
    {"first_name": NAME},
    {"display_name": NAME},
    {"username": NAME},
    {"name": {"first_name": NAME, "last_name": "Sato"}},
    {"first_name": NAME, "last_name": "Sato"},
    {"viewer_name": NAME},
    {"full_name": NAME},
]

print(f"账号: {row.email}\n")
for payload in variants:
    print(f"{str(payload):58} -> {call('/hatch/viewer/name', token, identity, payload)}")

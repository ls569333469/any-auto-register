"""按创建时间排列全部账号 + 实时年龄核验状态，判断是否为「时间点的策略变化」。"""
import json
import sys

sys.path.insert(0, "/opt/muse")

import requests  # noqa: E402
from sqlmodel import Session, select  # noqa: E402

from core.db import MuseAttempt, engine  # noqa: E402
from platforms.muse import app_storage  # noqa: E402

MODULE = "http://127.0.0.1:18081"
BASE = "https://hatch-api.meta.ai"


def age_state(token, identity):
    headers = {"Accept": "application/json", "X-API-Version": "1.0.0",
               "Authorization": "Bearer " + token, **identity}
    try:
        resp = requests.post(MODULE + "/forward",
                             json={"url": BASE + "/hatch/age_verification/status",
                                   "method": "GET", "headers": headers, "body": ""},
                             timeout=40, proxies={"http": None, "https": None})
        result = resp.json().get("result", "")
        body = json.loads(result.split("|", 1)[1])
        return body.get("state", "?")
    except Exception:  # noqa: BLE001
        return "读取失败"


with Session(engine) as session:
    rows = session.exec(select(MuseAttempt)).all()

rows.sort(key=lambda r: r.created_at)
print(f"{'创建时间(UTC)':22}{'邮箱':42}{'device_id 前缀':18}{'年龄核验'}")
print("-" * 104)
for row in rows:
    credentials = app_storage.recoverable_credentials(row)
    if not credentials:
        continue
    public = json.loads(row.public_json or "{}") if row.public_json else {}
    identity = public.get("device_identity") or {}
    device = (public.get("device_id") or row.device_id or "")[:16]
    state = age_state(credentials.get("abra_access_token") or "", identity)
    created = row.created_at.strftime("%m-%d %H:%M:%S") if row.created_at else "?"
    print(f"{created:22}{row.email:42}{device:18}{state}")

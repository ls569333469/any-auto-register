"""对指定账号打印 age_verification 完整响应（看要求哪种验证方式）。"""
import json
import sys

sys.path.insert(0, "/opt/muse")

import requests  # noqa: E402
from sqlmodel import Session, select  # noqa: E402

from core.db import MuseAttempt, engine  # noqa: E402
from platforms.muse import app_storage  # noqa: E402

MODULE = "http://127.0.0.1:18081"
BASE = "https://hatch-api.meta.ai"


def get(path, token, identity):
    headers = {"Accept": "application/json", "X-API-Version": "1.0.0",
               "Authorization": "Bearer " + token, **identity}
    resp = requests.post(MODULE + "/forward",
                         json={"url": BASE + path, "method": "GET",
                               "headers": headers, "body": ""},
                         timeout=40, proxies={"http": None, "https": None})
    result = resp.json().get("result", "")
    return result[:400]


with Session(engine) as session:
    rows = session.exec(select(MuseAttempt)).all()

print(f"{'邮箱':44}{'age_verification/status 原始响应'}")
print("-" * 110)
for row in rows:
    credentials = app_storage.recoverable_credentials(row)
    if not credentials:
        continue
    public = json.loads(row.public_json or "{}") if row.public_json else {}
    identity = public.get("device_identity") or {}
    token = credentials.get("abra_access_token") or ""
    print(f"{row.email:44}{get('/hatch/age_verification/status', token, identity)}")

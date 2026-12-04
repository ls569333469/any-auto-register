"""用真实 App UA + 存好的 abra token 单点测试 /hatch/viewer/profile，定位 401 原因。"""
import json
import sys

sys.path.insert(0, "/opt/muse")

import requests  # noqa: E402
from sqlmodel import Session, select  # noqa: E402

from core.db import MuseAttempt, engine  # noqa: E402
from platforms.muse import app_storage  # noqa: E402
from platforms.muse.app_transport import APP_USER_AGENT  # noqa: E402

MODULE = "http://127.0.0.1:18081"


def call(url, token, ua, extra=None):
    headers = {"Accept": "application/json", "X-API-Version": "1.0.0",
               "User-Agent": ua, "Authorization": "Bearer " + token}
    if extra:
        headers.update(extra)
    payload = {"url": url, "method": "GET", "headers": headers, "body": ""}
    resp = requests.post(MODULE + "/forward", json=payload, timeout=40,
                         proxies={"http": None, "https": None})
    return resp.json().get("result", "")[:220]


with Session(engine) as session:
    row = session.exec(select(MuseAttempt)).all()[-1]

credentials = app_storage.recoverable_credentials(row)
print("账号:", row.email)
print("UA(真实):", APP_USER_AGENT[:70])
print()
print("1) 真实 UA + abra:")
print("   ", call("https://hatch-api.meta.ai/hatch/viewer/profile",
                   credentials["abra_access_token"], APP_USER_AGENT))
print()
print("2) 真实 UA + frl:")
print("   ", call("https://hatch-api.meta.ai/hatch/viewer/profile",
                   credentials["frl_access_token"], APP_USER_AGENT))
print()
print("3) 模块当前设备身份:")
print("   ", requests.get(MODULE + "/device", timeout=20,
                          proxies={"http": None, "https": None}).text[:260])

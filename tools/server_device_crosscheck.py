"""用「当前服务器设备身份」查询昨晚干净的账号，判断判定是否跟着设备身份走。

对照：同一账号用「它自己建号时的身份」查询 = 已知 NOT_REQUIRED。
"""
import json
import sys

sys.path.insert(0, "/opt/muse")

import requests  # noqa: E402
from sqlmodel import Session, select  # noqa: E402

from core.db import MuseAttempt, engine  # noqa: E402
from platforms.muse import app_storage  # noqa: E402

MODULE = "http://127.0.0.1:18081"
BASE = "https://hatch-api.meta.ai"
CLEAN_ACCOUNTS = [
    "7v9f4y8j9@yyds.mcmdo.com",
    "iku0ydavmuom3@rdevmail.tokenized.name",
    "lzkul5m@mail.sowwhy.de5.net",
]
CLEAN_ACCOUNTS = [a for a in CLEAN_ACCOUNTS if a]


def current_device():
    resp = requests.get(MODULE + "/device", timeout=15, proxies={"http": None, "https": None})
    return resp.json()


def query(token, device_id, ua, android_id, family_id, machine_id):
    headers = {"Accept": "application/json", "X-API-Version": "1.0.0",
               "Authorization": "Bearer " + token, "User-Agent": ua,
               "X-FB-Device-ID": device_id, "X-ANDROID-ID": android_id,
               "X-FB-Family-Device-Id": family_id,
               "X-FB-Integrity-Machine-Id": machine_id,
               "X-Meta-USDID": "", "X-Meta-USDID-Missing": "1"}
    resp = requests.post(MODULE + "/forward",
                         json={"url": BASE + "/hatch/age_verification/status", "method": "GET",
                               "headers": headers, "body": ""},
                         timeout=45, proxies={"http": None, "https": None})
    result = resp.json().get("result", "")
    if "|" not in result:
        return result[:80]
    try:
        data = json.loads(result.split("|", 1)[1])
        return f'{data.get("state")} methods={data.get("methods")}'
    except Exception:  # noqa: BLE001
        return result[-120:]


def main() -> int:
    device = current_device()
    current = device.get("headers") or {}
    print("当前服务器设备:")
    print("  device_id :", device.get("device_id"))
    print("  UA        :", (device.get("user_agent") or "")[:110])
    print()

    with Session(engine) as session:
        rows = session.exec(select(MuseAttempt)).all()

    for email in CLEAN_ACCOUNTS:
        row = next((r for r in rows if r.email == email), None)
        if row is None:
            print(f"{email}: 找不到")
            continue
        credentials = app_storage.recoverable_credentials(row) or {}
        public = json.loads(row.public_json or "{}") if row.public_json else {}
        own = public.get("device_identity") or {}
        token = credentials.get("abra_access_token") or ""

        print(f"=== {email} ===")
        print("  自身身份查询 ->", query(
            token,
            public.get("device_id") or row.device_id or "",
            own.get("User-Agent", ""),
            own.get("X-ANDROID-ID", ""),
            own.get("X-FB-Family-Device-Id", ""),
            own.get("X-FB-Integrity-Machine-Id", "")))
        print("  当前服务器设备身份查询 ->", query(
            token,
            device.get("device_id") or "",
            device.get("user_agent") or "",
            current.get("X-ANDROID-ID", ""),
            current.get("X-FB-Family-Device-Id", ""),
            current.get("X-FB-Integrity-Machine-Id", "")))
        print()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

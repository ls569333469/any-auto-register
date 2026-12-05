"""探测年龄验证三条路径的入口要求（state machine 允许的 AGE_VERIFICATION 动作）。"""
import json
import sys
from pathlib import Path

PROJECT = Path(r"D:/Axiangmu/Snow Auto Register")
sys.path.insert(0, str(PROJECT))

import requests  # noqa: E402
from sqlmodel import Session, select  # noqa: E402

from core.db import MuseAttempt, engine  # noqa: E402
from platforms.muse import app_storage  # noqa: E402

MODULE = "http://127.0.0.1:18081"
BASE = "https://hatch-api.meta.ai"
NO_PROXY = {"http": None, "https": None}
EMAIL = sys.argv[1] if len(sys.argv) > 1 else "f70pdaz1p8"


def call(headers, method, path, payload=None, query=""):
    resp = requests.post(MODULE + "/forward",
                         json={"url": BASE + path + query, "method": method,
                               "headers": headers,
                               "body": json.dumps(payload or {}, ensure_ascii=False)},
                         timeout=60, proxies=NO_PROXY)
    result = resp.json().get("result", "")
    if "|" not in result:
        return -1, {}
    code, text = result.split("|", 1)
    try:
        return int(code.strip()), json.loads(text)
    except Exception:  # noqa: BLE001
        return int(code.strip()), {"_raw": text[:150]}


def main() -> int:
    with Session(engine) as session:
        rows = session.exec(select(MuseAttempt)).all()
    row = next(r for r in rows if EMAIL in (r.email or ""))
    credentials = app_storage.recoverable_credentials(row) or {}
    public = json.loads(row.public_json or "{}")
    identity = public.get("device_identity") or {}
    device_id = public.get("device_id") or row.device_id or ""
    headers = {"Accept": "application/json", "X-API-Version": "1.0.0",
               "Authorization": "Bearer " + credentials.get("abra_access_token", ""), **identity}
    query = f"?device_id={device_id}" if device_id else ""

    print("账号:", row.email)
    _, age = call(headers, "GET", "/hatch/age_verification/status")
    print("  当前 age:", json.dumps(age, ensure_ascii=False)[:200])

    for method in ("FACEBOOK", "INSTAGRAM", "CREDIT_CARD", ""):
        payload = {"method": method} if method else {}
        code, body = call(headers, "POST", "/hatch/age_verification/start", payload)
        print(f"\n  start method={method or '(空)'} → {code}")
        print("  ", json.dumps(body, ensure_ascii=False)[:220])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

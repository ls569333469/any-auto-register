"""测试账号能否登录：分别用「当前设备身份」与「该账号建号时的设备身份」发 send_otp。"""
import json
import sys
import uuid
from pathlib import Path

PROJECT = Path(r"D:/Axiangmu/Snow Auto Register")
sys.path.insert(0, str(PROJECT))

import requests  # noqa: E402
from sqlmodel import Session, select  # noqa: E402

from core.db import MuseAttempt, engine  # noqa: E402

MODULE = "http://127.0.0.1:18081"
BASE = "https://hatch-api.meta.ai"
NO_PROXY = {"http": None, "https": None}
EMAIL = sys.argv[1]


def post(headers, path, payload, bearer=""):
    hh = dict(headers)
    if bearer:
        hh["Authorization"] = "Bearer " + bearer
    resp = requests.post(MODULE + "/forward",
                         json={"url": BASE + path, "method": "POST", "headers": hh,
                               "body": json.dumps(payload, ensure_ascii=False)},
                         timeout=45, proxies=NO_PROXY)
    result = resp.json().get("result", "")
    if "|" not in result:
        return -1, {}
    try:
        return int(result.split("|", 1)[0].strip()), json.loads(result.split("|", 1)[1])
    except Exception:  # noqa: BLE001
        return int(result.split("|", 1)[0].strip()), {"_raw": result[:160]}


def try_flow(tag: str, headers: dict, device_id: str) -> None:
    waterfall = str(uuid.uuid4())
    machine = headers.get("X-FB-Integrity-Machine-Id", "")
    print(f"\n[{tag}] device_id={device_id[:12]}… machine={machine[:12]}…")
    code, body = post(headers, "/hatch/auth/start",
                      {"device_id": device_id, "waterfall_id": waterfall, "id_for_aymh": machine})
    print(f"  start   → {code} {json.dumps(body, ensure_ascii=False)[:90]}")
    token = body.get("access_token", "") if isinstance(body, dict) else ""
    code, body = post(headers, "/hatch/auth/send_otp",
                      {"device_id": device_id, "waterfall_id": waterfall,
                       "contact_point": EMAIL,
                       "supported_landing_presentations": ["neutral"],
                       "supports_meta_two_factor": True,
                       "supports_ntp_upsell_account_choice": True,
                       "supports_xapp_two_factor_ntp_upsell": True}, bearer=token)
    print(f"  send_otp→ {code} {json.dumps(body, ensure_ascii=False)[:140]}")


def main() -> int:
    dev = requests.get(MODULE + "/device", timeout=10, proxies=NO_PROXY).json()
    current = dict(dev.get("headers") or {})
    current["User-Agent"] = dev.get("user_agent", "")
    current["Accept"] = "application/json"
    current["Content-Type"] = "application/json; charset=utf-8"
    current["X-API-Version"] = "1.0.0"

    with Session(engine) as session:
        rows = session.exec(select(MuseAttempt)).all()
    row = next(r for r in rows if EMAIL in (r.email or ""))
    public = json.loads(row.public_json or "{}")
    stored = dict(public.get("device_identity") or {})
    stored_headers = dict(current)
    stored_headers.update(stored)

    try_flow("当前设备(新)", current, str(dev.get("device_id", "")))
    try_flow("建号时设备(旧)", stored_headers,
             str(public.get("device_id") or row.device_id or ""))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

"""打印账号全部激活字段，并尝试邀请码变体。"""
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
EMAIL = sys.argv[1]
CODES = sys.argv[2:]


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
        return int(code.strip()), {"_raw": text[:120]}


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

    _, act = call(headers, "GET", "/hatch/activation_statuses", query=query)
    _, age = call(headers, "GET", "/hatch/age_verification/status")
    print("账号:", row.email)
    for key in ("waitlist_status", "waitlist_available", "has_cleared_acquisition",
                "invite_code_entry_available", "has_redeemed_invite_code",
                "ccv_status", "age_verification_methods", "has_provisioned_vm",
                "has_hatch_access", "is_in_geoblocked_region"):
        print(f"  {key:30} = {act.get(key)}")
    print(f"  age_verification.state         = {age.get('state')} methods={age.get('methods')}")

    for code in CODES:
        status, body = call(headers, "POST", "/hatch/invite_code/redeem", {"code": code})
        print(f"\n兑换 {code!r} → {status} {json.dumps(body, ensure_ascii=False)[:120]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

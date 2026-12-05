"""对单个账号执行推进并打印每一步结果，定位为何迟迟不放行。"""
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
EMAIL = sys.argv[1] if len(sys.argv) > 1 else ""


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
        return int(code.strip()), {"_raw": text[:100]}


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

    print("账号:", row.email, "| device:", device_id[:36])
    _, act = call(headers, "GET", "/hatch/activation_statuses", query=query)
    for key in ("waitlist_status", "waitlist_available", "has_cleared_acquisition",
                "invite_code_entry_available", "has_hatch_access", "has_provisioned_vm",
                "ccv_status", "hatch_wearables_linked", "requires_name", "is_nda_required",
                "has_redeemed_invite_code"):
        print(f"  {key:32} = {act.get(key)}")

    code, body = call(headers, "POST", "/hatch/waitlist/join", {})
    print("waitlist/join →", code, json.dumps(body, ensure_ascii=False)[:100])
    code, body = call(headers, "POST", "/hatch/lease_vm", {"hatchling_vm_type": 0})
    print("lease_vm     →", code, json.dumps(body, ensure_ascii=False)[:120])
    _, act2 = call(headers, "GET", "/hatch/activation_statuses", query=query)
    print("之后 waitlist:", act2.get("waitlist_status"), "| vm:", act2.get("has_provisioned_vm"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

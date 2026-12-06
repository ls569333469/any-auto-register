"""对比「已放行账号」与「受限(候补)账号」的 activation_statuses 全部字段真值。

用法：python tools/compare_groups.py [每组取样数]
"""
import json
import sys
from pathlib import Path

PROJECT = Path(r"D:/Axiangmu/Snow Auto Register")
sys.path.insert(0, str(PROJECT))

import requests  # noqa: E402
from sqlmodel import Session, select  # noqa: E402

from core.db import MuseAttempt, engine  # noqa: E402
from platforms.muse import app_storage  # noqa: E402

LIMIT = int(sys.argv[1]) if len(sys.argv) > 1 else 3
MODULE = "http://127.0.0.1:18081"
BASE = "https://hatch-api.meta.ai"
NO_PROXY = {"http": None, "https": None}


def fetch(row) -> dict:
    credentials = app_storage.recoverable_credentials(row) or {}
    public = json.loads(row.public_json or "{}")
    identity = public.get("device_identity") or {}
    device_id = public.get("device_id") or row.device_id or ""
    token = credentials.get("abra_access_token") or ""
    if not token:
        return {}
    headers = {"Accept": "application/json", "X-API-Version": "1.0.0",
               "Authorization": "Bearer " + token, **identity}
    query = f"?device_id={device_id}"
    try:
        resp = requests.post(MODULE + "/forward",
                             json={"url": BASE + "/hatch/activation_statuses" + query,
                                   "method": "GET", "headers": headers, "body": ""},
                             timeout=45, proxies=NO_PROXY)
        result = resp.json().get("result", "")
        if "|" not in result:
            return {}
        return json.loads(result.split("|", 1)[1])
    except Exception:  # noqa: BLE001
        return {}


def main() -> int:
    with Session(engine) as session:
        rows = session.exec(select(MuseAttempt)).all()
    rows = sorted([r for r in rows if r.created_at], key=lambda r: r.created_at, reverse=True)

    admitted, waitlisted = [], []
    for row in rows:
        body = fetch(row)
        if not body:
            continue
        if body.get("has_provisioned_vm") is True:
            admitted.append((row, body))
        elif str(body.get("waitlist_status")).lower() == "waitlisted":
            waitlisted.append((row, body))
        if len(admitted) >= LIMIT and len(waitlisted) >= LIMIT:
            break

    print(f"已放行样本 {len(admitted)} 个 / 候补样本 {len(waitlisted)} 个\n")
    for tag, group in (("已放行", admitted), ("候补", waitlisted)):
        print(f"== {tag}")
        for row, _ in group:
            print("   ", row.email[:34])
        print()

    keys = sorted({k for _, body in admitted + waitlisted for k in body})
    print(f"{'字段':34} {'已放行值':26} {'候保值':26} 差异")
    for key in keys:
        a_vals = {json.dumps(body.get(key), ensure_ascii=False) for _, body in admitted}
        w_vals = {json.dumps(body.get(key), ensure_ascii=False) for _, body in waitlisted}
        a_show = " / ".join(sorted(a_vals))[:26]
        w_show = " / ".join(sorted(w_vals))[:26]
        mark = "★" if a_vals != w_vals else ""
        print(f"{key:34} {a_show:26} {w_show:26} {mark}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

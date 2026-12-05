"""监控账号放量推进：按固定间隔复查 admitted / vm / tos，输出变化。

后台运行：cd /opt/muse && nohup ./.venv/bin/python /root/monitor.py > /root/monitor.log 2>&1 &
"""
import json
import sys
import time

sys.path.insert(0, "/opt/muse")

import requests  # noqa: E402
from sqlmodel import Session, select  # noqa: E402

from core.db import MuseAttempt, engine  # noqa: E402
from platforms.muse import app_storage  # noqa: E402

MODULE = "http://127.0.0.1:18081"
BASE = "https://hatch-api.meta.ai"
ROUNDS = 20
SLEEP = 180


def get(path, token, identity, query=""):
    headers = {"Accept": "application/json", "X-API-Version": "1.0.0",
               "Authorization": "Bearer " + token, **identity}
    try:
        resp = requests.post(MODULE + "/forward",
                             json={"url": BASE + path + query, "method": "GET",
                                   "headers": headers, "body": ""},
                             timeout=40, proxies={"http": None, "https": None})
        result = resp.json().get("result", "")
        if "|" not in result:
            return None
        return json.loads(result.split("|", 1)[1])
    except Exception:  # noqa: BLE001
        return None


def snapshot():
    rows = []
    with Session(engine) as session:
        attempts = session.exec(select(MuseAttempt)).all()
    for row in attempts:
        credentials = app_storage.recoverable_credentials(row)
        if not credentials:
            continue
        public = json.loads(row.public_json or "{}") if row.public_json else {}
        identity = public.get("device_identity") or {}
        device_id = public.get("device_id") or row.device_id or ""
        token = credentials.get("abra_access_token") or ""
        act = get("/hatch/activation_statuses", token, identity,
                  f"?device_id={device_id}" if device_id else "") or {}
        tos = get("/hatch/tos_status", token, identity) or {}
        rows.append({"email": row.email,
                     "waitlist": act.get("waitlist_status"),
                     "tos": tos.get("has_accepted_tos"),
                     "hatch": act.get("has_hatch_access"),
                     "vm": act.get("has_provisioned_vm"),
                     "completed": act.get("has_completed_activation")})
    return rows


def main() -> int:
    previous = {}
    for round_index in range(1, ROUNDS + 1):
        stamp = time.strftime("%H:%M:%S")
        rows = snapshot()
        admitted = sum(1 for r in rows if str(r["waitlist"]) == "admitted")
        vm = sum(1 for r in rows if r["vm"])
        print(f"[{stamp}] 轮次 {round_index}: 账号 {len(rows)} | admitted {admitted} | vm {vm}", flush=True)
        for r in rows:
            key = (r["waitlist"], r["tos"], r["vm"])
            if previous.get(r["email"]) != key:
                print(f"    {r['email']:44} waitlist={r['waitlist']} tos={r['tos']} "
                      f"hatch={r['hatch']} vm={r['vm']}", flush=True)
                previous[r["email"]] = key
        time.sleep(SLEEP)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

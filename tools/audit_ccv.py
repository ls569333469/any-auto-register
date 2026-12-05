"""核查 ccv_status 与 age_verification 的相关性（用各账号自身身份，实时读）。"""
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


def call(headers: dict, path: str, query: str = "") -> dict:
    try:
        resp = requests.post(MODULE + "/forward",
                             json={"url": BASE + path + query, "method": "GET",
                                   "headers": headers, "body": ""},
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
    rows = sorted(rows, key=lambda r: r.created_at, reverse=True)[:10]

    print(f"{'账号':34} {'age_state':16} {'ccv_status':14} {'methods':16} waitlist")
    for row in rows:
        credentials = app_storage.recoverable_credentials(row) or {}
        public = json.loads(row.public_json or "{}")
        identity = public.get("device_identity") or {}
        device_id = public.get("device_id") or row.device_id or ""
        token = credentials.get("abra_access_token") or ""
        if not token:
            continue
        headers = {"Accept": "application/json", "X-API-Version": "1.0.0",
                   "Authorization": "Bearer " + token, **identity}
        age = call(headers, "/hatch/age_verification/status")
        act = call(headers, "/hatch/activation_statuses",
                   f"?device_id={device_id}" if device_id else "")
        print(f"{row.email[:34]:34} {str(age.get('state'))[:16]:16} "
              f"{str(act.get('ccv_status'))[:14]:14} "
              f"{str(act.get('age_verification_methods'))[:16]:16} {act.get('waitlist_status')}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

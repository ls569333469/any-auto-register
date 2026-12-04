"""完整状态审计：逐账号拉 5 个状态接口并做判定（App 端真实数据）。

运行：cd /opt/muse && ./.venv/bin/python /root/audit2.py
"""
import json
import sys

sys.path.insert(0, "/opt/muse")

import requests  # noqa: E402
from sqlmodel import Session, select  # noqa: E402

from core.db import MuseAttempt, engine  # noqa: E402
from platforms.muse import app_storage  # noqa: E402
from platforms.muse.app_transport import build_device_identity  # noqa: E402

MODULE = "http://127.0.0.1:18081"
BASE = "https://hatch-api.meta.ai"

AGE_MAP = {"NOT_REQUIRED": "not_required", "REQUIRED": "required", "PENDING": "pending",
           "CONFIRMED": "confirmed", "FAILED_RETRYABLE": "failed_retryable",
           "FAILED_FINAL": "failed_final", "NOT_SUPPORTED": "not_supported"}


def call(path, token, identity, params=None):
    url = BASE + path
    if params:
        url += "?" + "&".join(f"{k}={v}" for k, v in params.items())
    headers = {"Accept": "application/json", "X-API-Version": "1.0.0",
               "Authorization": "Bearer " + token, **identity}
    payload = {"url": url, "method": "GET", "headers": headers, "body": ""}
    resp = requests.post(MODULE + "/forward", json=payload, timeout=45,
                         proxies={"http": None, "https": None})
    result = resp.json().get("result", "")
    if "|" not in result:
        return None, result[:120]
    status, body = result.split("|", 1)
    try:
        return int(status), json.loads(body)
    except Exception:  # noqa: BLE001
        return int(status), body[:160]


def main() -> int:
    with Session(engine) as session:
        rows = session.exec(select(MuseAttempt)).all()

    print(f"审计 {len(rows)} 个账号\n")
    for row in rows:
        credentials = app_storage.recoverable_credentials(row)
        if not credentials:
            print(f"{row.email}: 无凭据\n")
            continue
        public = {}
        try:
            public = json.loads(row.public_json or "{}")
        except Exception:  # noqa: BLE001
            pass
        device_id = public.get("device_id") or row.device_id or ""
        identity = build_device_identity(device_id)
        token = credentials["abra_access_token"]

        print(f"=== {row.email} ===")
        status, profile = call("/hatch/viewer/profile", token, identity)
        name = profile.get("name") if isinstance(profile, dict) else None
        print(f"  profile    : {status} name={name}")

        status, age = call("/hatch/age_verification/status", token, identity)
        age_state = AGE_MAP.get(age.get("state"), "unknown") if isinstance(age, dict) else "unknown"
        print(f"  age        : {status} state={age.get('state') if isinstance(age, dict) else age} -> {age_state}"
              f" retries={age.get('retries_left') if isinstance(age, dict) else ''}")

        status, tos = call("/hatch/tos_status", token, identity)
        if isinstance(tos, dict):
            print(f"  tos        : {status} accepted={tos.get('has_accepted_tos')} "
                  f"meta_ai_tos={tos.get('has_accepted_meta_ai_tos')} "
                  f"version={tos.get('disclosure_version')}")

        status, act = call("/hatch/activation_statuses", token, identity,
                           params={"device_id": device_id} if device_id else None)
        if isinstance(act, dict):
            keys = ("ccv_status", "enable_native_ccv", "is_geo_gated", "geo_gated",
                    "waitlist_status", "waitlist_joined", "is_tos_accepted",
                    "has_completed_activation", "has_hatch_access",
                    "has_provisioned_vm", "region", "country")
            picked = {k: act[k] for k in keys if k in act}
            print(f"  activation : {status} {json.dumps(picked, ensure_ascii=False)[:300]}")
            if not picked:
                print(f"               字段: {', '.join(list(act.keys())[:14])}")
        else:
            print(f"  activation : {status} {str(act)[:120]}")

        status, cp = call("/hatch/checkpoint/status", token, identity)
        if isinstance(cp, dict):
            print(f"  checkpoint : {status} {json.dumps(cp, ensure_ascii=False)[:150]}")
        print()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

"""实测年龄确认的两条官方链路：
1) GET  /hatch/age_confirmation/linking_options      （FB/IG 关联，链路 B）
2) POST /hatch/checkout/init                          （信用卡 CCV，链路 A）
3) GET  /hatch/age_verification/status                （自拍/证件，链路 C）
用一个 ccv_status=CCV_REQUIRED 的账号。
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
from platforms.muse.module_endpoint import module_base_url  # noqa: E402

BASE = "https://hatch-api.meta.ai"
NO_PROXY = {"http": None, "https": None}
EMAIL = sys.argv[1] if len(sys.argv) > 1 else "znmwnjc6n"


def call(headers, method, path, payload=None):
    url = module_base_url() + "/forward"
    body = json.dumps(payload or {}, ensure_ascii=False) if method == "POST" else ""
    resp = requests.post(url, json={"url": BASE + path, "method": method,
                                    "headers": headers, "body": body},
                         timeout=45, proxies=NO_PROXY)
    result = resp.json().get("result", "")
    if "|" not in result:
        return -1, {"_raw": result[:200]}
    code, text = result.split("|", 1)
    try:
        return int(code.strip()), json.loads(text)
    except Exception:  # noqa: BLE001
        return int(code.strip()), {"_raw": text[:300]}


def main() -> int:
    with Session(engine) as session:
        rows = session.exec(select(MuseAttempt)).all()
    row = next((r for r in rows if EMAIL in (r.email or "")), None)
    if row is None:
        print("未找到账号", EMAIL)
        return 1

    credentials = app_storage.recoverable_credentials(row) or {}
    public = json.loads(row.public_json or "{}")
    device_id = public.get("device_id") or row.device_id or ""
    headers = {"Accept": "application/json", "X-API-Version": "1.0.0",
               "Authorization": "Bearer " + (credentials.get("abra_access_token") or ""),
               **(public.get("device_identity") or {})}

    print(f"账号: {row.email}")
    print(f"模块: {module_base_url()}\n")

    code, body = call(headers, "GET", "/hatch/age_verification/status")
    print(f"[C 自拍/证件] GET age_verification/status → {code}")
    print("   ", json.dumps(body, ensure_ascii=False)[:300])

    code, body = call(headers, "GET", "/hatch/age_confirmation/linking_options")
    print(f"\n[B FB/IG 关联] GET age_confirmation/linking_options → {code}")
    print("   ", json.dumps(body, ensure_ascii=False)[:500])

    code, body = call(headers, "POST", "/hatch/checkout/init", {})
    print(f"\n[A 信用卡 CCV] POST checkout/init → {code}")
    print("   ", json.dumps(body, ensure_ascii=False)[:500])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

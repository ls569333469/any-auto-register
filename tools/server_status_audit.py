"""对每个已注册账号，用真实 token 拉取 5 个状态接口，输出原始响应与判定。

在服务器 /opt/muse 下运行：
    ./.venv/bin/python status_audit.py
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
UA = ("Dalvik/2.1.0 (Linux; U; Android 12; SM-G988B Build/SP1A.210812.016) "
      "[FBAN/AuraForAndroid;FBAV/18.0.0.8.161;FBPN/com.facebook.aura;"
      "FBLC/ja_JP;FBSV/12;FBDM/{density=2.0,width=1080,height=2400};"
      "FB_FW/1;FBRV/0]")

PATHS = [
    ("profile", "/hatch/viewer/profile", False),
    ("activation", "/hatch/activation_statuses", True),
    ("tos", "/hatch/tos_status", False),
    ("age", "/hatch/age_verification/status", False),
    ("checkpoint", "/hatch/checkpoint/status", False),
]


def forward(url, token, no_proxy=None):
    headers = {
        "Accept": "application/json",
        "X-API-Version": "1.0.0",
        "User-Agent": UA,
        "Authorization": "Bearer " + token,
    }
    payload = {"url": url, "method": "GET", "headers": headers, "body": ""}
    resp = requests.post(MODULE + "/forward", json=payload, timeout=40,
                         proxies={"http": None, "https": None})
    data = resp.json()
    result = data.get("result") or ""
    if "|" not in result:
        return None, result[:160]
    status, body = result.split("|", 1)
    return status, body


def pick(data, keys):
    out = {}
    for key in keys:
        if isinstance(data, dict) and key in data:
            out[key] = data[key]
    return out


with Session(engine) as session:
    rows = session.exec(select(MuseAttempt)).all()

print(f"审计账号数: {len(rows)}\n")
for row in rows:
    credentials = app_storage.recoverable_credentials(row)
    if not credentials:
        print(f"=== {row.email} === 无可用凭据，跳过\n")
        continue
    token = credentials.get("abra_access_token")
    payload_public = {}
    try:
        payload_public = json.loads(row.public_json or "{}")
    except Exception:  # noqa: BLE001
        pass
    device_id = payload_public.get("device_id") or row.device_id or ""

    print(f"=== {row.email} ===")
    for label, path, with_device in PATHS:
        url = BASE + path
        if with_device and device_id:
            url += f"?device_id={device_id}"
        try:
            status, body = forward(url, token)
        except Exception as exc:  # noqa: BLE001
            print(f"  {label:11} 请求异常: {type(exc).__name__}: {str(exc)[:80]}")
            continue
        try:
            parsed = json.loads(body)
        except Exception:  # noqa: BLE001
            parsed = None
        print(f"  {label:11} HTTP {status}")
        if parsed is None:
            print(f"              body={str(body)[:140]}")
            continue
        if label == "activation":
            keys = ("ccv_status", "enable_native_ccv", "is_geo_gated", "geo_gated",
                    "waitlist_status", "is_tos_accepted", "has_completed_activation",
                    "has_hatch_access", "has_provisioned_vm", "region")
            picked = pick(parsed, keys)
            print("              " + json.dumps(picked, ensure_ascii=False)[:320])
            if not picked:
                print("              字段: " + ", ".join(list(parsed.keys())[:12]))
        elif label == "age":
            print("              " + json.dumps(parsed, ensure_ascii=False)[:220])
        elif label == "tos":
            print("              " + json.dumps(parsed, ensure_ascii=False)[:220])
        else:
            print("              字段: " + ", ".join(list(parsed.keys())[:12]))
    print()

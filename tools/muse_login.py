"""协议级登录：对已注册账号执行 start → send_otp → confirm_otp，然后复读状态。

用途：验证「重新登录」是否就是服务端放行的触发条件；若成立，可并入自动化。
用法：python tools/muse_login.py <email>
"""
import json
import re
import sys
import time
from pathlib import Path
from uuid import uuid4

PROJECT = Path(r"D:/Axiangmu/Snow Auto Register")
sys.path.insert(0, str(PROJECT))

import requests  # noqa: E402
from sqlmodel import Session, select  # noqa: E402

from core.config_store import config_store  # noqa: E402
from core.db import MuseAttempt, engine  # noqa: E402

MODULE = "http://127.0.0.1:18081"
BASE = "https://hatch-api.meta.ai"
NO_PROXY = {"http": None, "https": None}
EMAIL = sys.argv[1]


def device() -> dict:
    data = requests.get(MODULE + "/device", timeout=10, proxies=NO_PROXY).json()
    headers = dict(data.get("headers") or {})
    headers["User-Agent"] = data.get("user_agent") or headers.get("User-Agent", "")
    headers["Accept"] = "application/json"
    headers["Content-Type"] = "application/json; charset=utf-8"
    headers["X-API-Version"] = "1.0.0"
    return {"device_id": data.get("device_id", ""), "headers": headers,
            "machine": headers.get("X-FB-Integrity-Machine-Id", "")}


def post(headers, path, payload, bearer="") -> tuple[int, dict]:
    h = dict(headers)
    if bearer:
        h["Authorization"] = "Bearer " + bearer
    resp = requests.post(MODULE + "/forward",
                         json={"url": BASE + path, "method": "POST", "headers": h,
                               "body": json.dumps(payload, ensure_ascii=False)},
                         timeout=60, proxies=NO_PROXY)
    result = resp.json().get("result", "")
    if "|" not in result:
        return -1, {}
    code, text = result.split("|", 1)
    try:
        return int(code.strip()), json.loads(text)
    except Exception:  # noqa: BLE001
        return int(code.strip()), {"_raw": text[:200]}


def get(headers, path, bearer="", query="") -> tuple[int, dict]:
    h = dict(headers)
    if bearer:
        h["Authorization"] = "Bearer " + bearer
    resp = requests.post(MODULE + "/forward",
                         json={"url": BASE + path + query, "method": "GET", "headers": h, "body": ""},
                         timeout=60, proxies=NO_PROXY)
    result = resp.json().get("result", "")
    if "|" not in result:
        return -1, {}
    code, text = result.split("|", 1)
    try:
        return int(code.strip()), json.loads(text)
    except Exception:  # noqa: BLE001
        return int(code.strip()), {"_raw": text[:200]}


def fetch_code(email: str, timeout: int = 180) -> str:
    config = config_store.get_all()
    api = config["maliapi_base_url"].rstrip("/")
    key = config["maliapi_api_key"]
    started = time.time()
    while time.time() - started < timeout:
        resp = requests.get(api + "/messages", params={"address": email},
                            headers={"accept": "application/json", "X-API-Key": key},
                            timeout=30)
        if resp.status_code == 200:
            messages = (resp.json().get("data") or {}).get("messages") or []
            for message in messages[:3]:
                text = json.dumps(message, ensure_ascii=False)
                codes = re.findall(r"\b\d{6}\b", text)
                if codes:
                    return codes[0]
        time.sleep(5)
    return ""


def main() -> int:
    info = device()
    headers = info["headers"]
    waterfall = str(uuid4())
    body_common = {"device_id": info["device_id"], "waterfall_id": waterfall}

    print("开始: ", end="", flush=True)
    code, body = post(headers, "/hatch/auth/start",
                      {**body_common, "id_for_aymh": info["machine"]})
    print(code)
    if code >= 400:
        print("  ", json.dumps(body, ensure_ascii=False)[:200])
        return 1
    session_token = (body or {}).get("access_token") or ""
    print("  start 令牌:", "有" if session_token else "无")

    print("发码: ", end="", flush=True)
    code, body = post(headers, "/hatch/auth/send_otp",
                      {**body_common, "contact_point": EMAIL,
                       "supported_landing_presentations": ["neutral"],
                       "supports_meta_two_factor": True,
                       "supports_ntp_upsell_account_choice": True,
                       "supports_xapp_two_factor_ntp_upsell": True},
                      bearer=session_token)
    print(code, "| has_muse_account =", body.get("has_muse_account") if isinstance(body, dict) else "")

    otp = fetch_code(EMAIL)
    print("取到验证码:", otp or "（未取到）")
    if not otp:
        return 1

    print("确认: ", end="", flush=True)
    code, body = post(headers, "/hatch/auth/confirm_otp",
                      {**body_common, "otp_code": otp,
                       "supports_account_selection": False,
                       "supports_muse_link_transparency": False,
                       "supports_reactivation": False,
                       "supports_inactive_account_labels": False},
                      bearer=session_token)
    print(code)
    token = ""
    if isinstance(body, dict):
        token = body.get("access_token") or ""
        print("  access_token:", "有" if token else "无",
              "| registration_state:", body.get("registration_state") or body.get("login_state"))
    if not token:
        return 1

    _, act = get(headers, "/hatch/activation_statuses", bearer=token,
                 query=f"?device_id={info['device_id']}")
    print("\n登录后状态:")
    for key in ("waitlist_status", "has_cleared_acquisition", "has_provisioned_vm",
                "has_redeemed_invite_code", "invite_code_entry_available"):
        print(f"  {key:32} = {act.get(key)}")

    code, body = post(headers, "/hatch/lease_vm", {"hatchling_vm_type": 0}, bearer=token)
    vms = body.get("vm_list") if isinstance(body, dict) else None
    print("lease_vm:", code, f"vm_count={len(vms) if isinstance(vms, list) else 0}",
          (body.get("error_title") if isinstance(body, dict) else "") or "")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

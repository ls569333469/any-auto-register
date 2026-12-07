"""完整登录 lvc9q8@end.tw（按 HAR 实证的契约）。

步骤：
  1. POST /hatch/auth/start     {device_id, waterfall_id, id_for_aymh}  → access_token
  2. POST /hatch/auth/send_otp  (Bearer access_token)
  3. 读 mail.td 拿验证码
  4. POST /hatch/auth/confirm_otp
  5. GET  /hatch/activation_statuses → 真实激活状态
"""
import json
import re
import sys
import time
import uuid
from pathlib import Path

PROJECT = Path(r"D:/Axiangmu/Snow Auto Register")
sys.path.insert(0, str(PROJECT))

import requests  # noqa: E402

from core.config_store import config_store  # noqa: E402
from platforms.muse.module_endpoint import module_base_url  # noqa: E402

BASE = "https://hatch-api.meta.ai"
NO_PROXY = {"http": None, "https": None}
EMAIL = "lvc9q8@end.tw"
MAIL_ID = "dba655d5-eddf-47af-94bd-b4ad4d603b41"


def forward(method, path, headers, body=None):
    payload = json.dumps(body) if body is not None else ""
    try:
        resp = requests.post(module_base_url() + "/forward", json={
            "url": BASE + path, "method": method, "headers": headers, "body": payload,
        }, timeout=45, proxies=NO_PROXY)
        raw = str(resp.json().get("result", ""))
        if "|" not in raw:
            return -1, {"_raw": raw[:200]}
        code, text = raw.split("|", 1)
        try:
            return int(code), json.loads(text)
        except Exception:  # noqa: BLE001
            return int(code), {"_raw": text[:400]}
    except Exception as exc:  # noqa: BLE001
        return -1, {"_err": f"{type(exc).__name__}: {exc}"}


def device() -> dict:
    info = requests.post(module_base_url() + "/device", json={},
                         timeout=15, proxies=NO_PROXY).json()
    h = dict(info.get("headers") or {})
    h["Accept"] = "application/json"
    h["Content-Type"] = "application/json; charset=utf-8"
    h["X-API-Version"] = "1.0.0"                     # HAR 实证：缺这个头 send_otp 直接 401
    if info.get("user_agent"):
        h["User-Agent"] = info["user_agent"]
    return h


def mail_list() -> list:
    token = config_store.get_all().get("mailtd_api_token") or ""
    r = requests.get(f"https://mail.td/api/accounts/{MAIL_ID}/messages?page=1",
                     headers={"Authorization": "Bearer " + token}, timeout=25,
                     proxies=NO_PROXY)
    if r.status_code != 200:
        return []
    d = r.json()
    return d if isinstance(d, list) else (
        d.get("messages") or d.get("data") or d.get("items") or [])


def mail_code(message_id: str) -> str:
    token = config_store.get_all().get("mailtd_api_token") or ""
    r = requests.get(f"https://mail.td/api/accounts/{MAIL_ID}/messages/{message_id}",
                     headers={"Authorization": "Bearer " + token}, timeout=25,
                     proxies=NO_PROXY)
    if r.status_code != 200:
        return ""
    d = r.json()
    text = " ".join(str(d.get(k) or "") for k in ("html_body", "text_body", "subject"))
    text = re.sub(r"<[^>]+>", " ", text)
    codes = re.findall(r"\b(\d{6})\b", text)
    return codes[0] if codes else ""


def main() -> int:
    headers = device()
    device_id = headers.get("X-FB-Device-ID", "")
    machine = headers.get("X-FB-Integrity-Machine-Id", "")
    print(f"模块      : {module_base_url()}")
    print(f"device_id : {device_id}")
    print(f"machine   : {machine}\n")

    # 1) start
    waterfall = str(uuid.uuid4())
    code, data = forward("POST", "/hatch/auth/start", headers, {
        "device_id": device_id.upper(),
        "waterfall_id": waterfall,
        "id_for_aymh": machine,
    })
    print(f"1) start → {code}")
    token = ""
    if isinstance(data, dict):
        token = data.get("access_token") or ""
        print(f"   access_token: {'有（%d 字符）' % len(token) if token else '❌ 无'}")
        if data.get("password_encryption"):
            pe = data["password_encryption"]
            print(f"   password_encryption: key_id={pe.get('key_id')} 需要 RSA 加密")
    if not token:
        print(f"   {json.dumps(data, ensure_ascii=False)[:300]}")
        return 0

    auth_headers = dict(headers)
    auth_headers["Authorization"] = "Bearer " + token

    # 2) send_otp
    before = {m.get("id") for m in mail_list() if isinstance(m, dict)}
    print(f"\n2) send_otp（发码前邮箱 {len(before)} 封）")
    code, data = forward("POST", "/hatch/auth/send_otp", auth_headers, {
        "device_id": device_id.upper(),
        "waterfall_id": str(uuid.uuid4()),
        "contact_point": EMAIL,
        "supported_landing_presentations": ["neutral"],
        "supports_meta_two_factor": True,
        "supports_ntp_upsell_account_choice": True,
        "supports_xapp_two_factor_ntp_upsell": True,
        "region": "JP",
    })
    print(f"   → {code}  {json.dumps(data, ensure_ascii=False)[:320]}")
    if code not in (200, 201):
        return 0
    auth_state = (data or {}).get("auth_state") or ""
    flow = (data or {}).get("flow")
    has_account = (data or {}).get("has_muse_account")
    print(f"   flow={flow}  has_muse_account={has_account}")

    # 3) 等码
    print("\n3) 等待验证码…")
    otp = ""
    for i in range(20):
        time.sleep(6)
        for msg in mail_list():
            mid = msg.get("id")
            if not mid or mid in before:
                continue
            subject = str(msg.get("subject") or "")
            print(f"   新邮件: {subject[:60]}")
            got = mail_code(mid)
            if got:
                otp = got
                break
        if otp:
            break
        print(f"   第 {i + 1} 次未见码")
    if not otp:
        print("   → 没收到码")
        return 0
    print(f"   验证码: {otp}")

    # 4) confirm_otp
    print("\n4) confirm_otp")
    payload = {
        "otp_code": otp,
        "device_id": device_id.upper(),
        "waterfall_id": str(uuid.uuid4()),
        "remember_device": True,
        "supports_muse_link_transparency": True,
        "security_key_related_origins": True,
    }
    if auth_state:
        payload["auth_state"] = auth_state
    code, data = forward("POST", "/hatch/auth/confirm_otp", auth_headers, payload)
    print(f"   → {code}  {json.dumps(data, ensure_ascii=False)[:400]}")
    new_token = ""
    if isinstance(data, dict):
        new_token = (data.get("abra_access_token")
                     or (data.get("auth_meta_session") or {}).get("access_token") or "")
    use = new_token or token

    # 5) 查状态
    print("\n5) activation_statuses（真实激活状态）")
    h2 = dict(headers)
    h2["Authorization"] = "Bearer " + use
    code, data = forward("GET", "/hatch/activation_statuses", h2)
    print(f"   → {code}")
    print(json.dumps(data, ensure_ascii=False, indent=2)[:1200])
    if code == 200 and isinstance(data, dict):
        print("\n=== 判定 ===")
        for key in ("ccv_status", "waitlist_status", "has_provisioned_vm",
                    "has_cleared_acquisition", "has_completed_hatch_activation",
                    "is_tos_accepted", "is_in_geoblocked_region"):
            print(f"  {key:32} {data.get(key)}")
        usable = (data.get("ccv_status") == "not_required"
                  and data.get("waitlist_status") == "admitted")
        print(f"\n  → {'✅ 可用（应能进 agent）' if usable else '❌ 不满足可用条件'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

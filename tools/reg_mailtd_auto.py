"""mail.td 全自动注册一次，只看结果（是否有 VM）。

自建邮箱 → 发码 → 自动读码 → 验码 → 建号 → 查状态。
不需要人工介入。
"""
import json
import random
import string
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
MAIL_API = "https://mail.td"


def mail_token() -> str:
    return config_store.get_all().get("mailtd_api_token") or ""


def make_mailbox(domain: str) -> dict | None:
    name = "".join(random.choices(string.ascii_lowercase + string.digits, k=10))
    addr = f"{name}@{domain}"
    r = requests.post(MAIL_API + "/api/accounts",
                      headers={"Authorization": "Bearer " + mail_token(),
                               "content-type": "application/json"},
                      json={"address": addr, "password": "Pw" + name + "1!"},
                      timeout=30, proxies=NO_PROXY)
    if r.status_code not in (200, 201):
        print(f"  建箱失败 {r.status_code}: {r.text[:120]}")
        return None
    d = r.json()
    print(f"  邮箱: {addr}  id={d.get('id')}")
    return {"address": addr, "id": d.get("id")}


def messages(account_id: str) -> list:
    r = requests.get(f"{MAIL_API}/api/accounts/{account_id}/messages?page=1",
                     headers={"Authorization": "Bearer " + mail_token()},
                     timeout=25, proxies=NO_PROXY)
    if r.status_code != 200:
        return []
    d = r.json()
    return d if isinstance(d, list) else (
        d.get("messages") or d.get("data") or d.get("items") or [])


def read_code(account_id: str, msg_id: str) -> str:
    import re
    r = requests.get(f"{MAIL_API}/api/accounts/{account_id}/messages/{msg_id}",
                     headers={"Authorization": "Bearer " + mail_token()},
                     timeout=25, proxies=NO_PROXY)
    if r.status_code != 200:
        return ""
    d = r.json()
    text = " ".join(str(d.get(k) or "") for k in ("html_body", "text_body", "subject"))
    text = re.sub(r"<[^>]+>", " ", text)
    codes = re.findall(r"\b(\d{6})\b", text)
    return codes[0] if codes else ""


def device() -> dict:
    info = requests.post(module_base_url() + "/device", json={},
                         timeout=15, proxies=NO_PROXY).json()
    h = dict(info.get("headers") or {})
    h["Accept"] = "application/json"
    h["Content-Type"] = "application/json; charset=utf-8"
    h["X-API-Version"] = "1.0.0"
    if info.get("user_agent"):
        h["User-Agent"] = info["user_agent"]
    return h


def fw(method: str, path: str, headers: dict, body: dict | None = None) -> tuple:
    payload = json.dumps(body) if body is not None else ""
    try:
        r = requests.post(module_base_url() + "/forward", json={
            "url": BASE + path, "method": method,
            "headers": headers, "body": payload,
        }, timeout=45, proxies=NO_PROXY)
        raw = str(r.json().get("result", ""))
        code, _, text = raw.partition("|")
        cc = int(code) if code.lstrip("-").isdigit() else -1
        try:
            return cc, json.loads(text)
        except Exception:  # noqa: BLE001
            return cc, {"_raw": text[:300]}
    except Exception as exc:  # noqa: BLE001
        return -1, {"_err": f"{type(exc).__name__}"}


def attestation(headers: dict) -> dict | None:
    try:
        r = requests.post(module_base_url() + "/attest",
                          json={"device_id": headers.get("X-FB-Device-ID", "")},
                          timeout=30, proxies=NO_PROXY)
        d = r.json()
        if isinstance(d, dict) and d.get("evidence"):
            return {"evidence": d["evidence"], "proof": d.get("proof") or "",
                    "request_id": d.get("request_id") or str(uuid.uuid4())}
    except Exception:  # noqa: BLE001
        pass
    return None


def main() -> int:
    domain = sys.argv[1] if len(sys.argv) > 1 else "uuf.me"
    print(f"使用域名: {domain}\n")

    box = make_mailbox(domain)
    if not box:
        return 1
    email, aid = box["address"], box["id"]

    h = device()
    dev = str(h.get("X-FB-Device-ID") or "")
    mach = str(h.get("X-FB-Integrity-Machine-Id") or "")
    print(f"  device_id: {dev}")

    code, data = fw("POST", "/hatch/auth/start", h, {
        "device_id": dev.upper(), "waterfall_id": str(uuid.uuid4()),
        "id_for_aymh": mach})
    token = (data or {}).get("access_token") or ""
    print(f"1) start → {code}  token={len(token)}")
    if not token:
        print(f"   {json.dumps(data, ensure_ascii=False)[:200]}")
        return 1
    h2 = dict(h)
    h2["Authorization"] = "Bearer " + token

    code, data = fw("POST", "/hatch/auth/send_otp", h2, {
        "device_id": dev.upper(), "waterfall_id": str(uuid.uuid4()),
        "contact_point": email,
        "supported_landing_presentations": ["neutral"],
        "supports_meta_two_factor": True,
        "supports_ntp_upsell_account_choice": True,
        "supports_xapp_two_factor_ntp_upsell": True,
        "region": "JP"})
    print(f"2) send_otp → {code}")
    if code not in (200, 201):
        print(f"   {json.dumps(data, ensure_ascii=False)[:250]}")
        return 1
    auth_state = (data or {}).get("auth_state") or ""
    print(f"   flow={data.get('flow')} has_muse_account={data.get('has_muse_account')}")

    print("3) 等验证码…")
    otp = ""
    for i in range(20):
        time.sleep(6)
        for m in messages(aid):
            mid = m.get("id")
            if not mid:
                continue
            got = read_code(aid, mid)
            if got:
                otp = got
                print(f"   收到: {otp}")
                break
        if otp:
            break
        if i % 3 == 2:
            print(f"   …第 {i+1} 次未收到")
    if not otp:
        print("   没收到验证码")
        return 1

    code, data = fw("POST", "/hatch/auth/confirm_otp", h2, {
        "otp_code": otp, "device_id": dev.upper(),
        "waterfall_id": str(uuid.uuid4()),
        "remember_device": True,
        "supports_muse_link_transparency": True,
        "security_key_related_origins": True,
        "auth_state": auth_state})
    print(f"4) confirm_otp → {code}")
    if code not in (200, 201):
        print(f"   {json.dumps(data, ensure_ascii=False)[:250]}")
        return 1
    handle = (data or {}).get("completion_handle") or ""
    tos = (data or {}).get("tos")
    print(f"   completion_handle: {'有' if handle else '无'}")

    version = ""
    if isinstance(tos, dict):
        version = tos.get("content_version") or ""
    if not version:
        c2, d2 = fw("GET", "/hatch/tos_status", h2)
        if isinstance(d2, dict):
            version = d2.get("content_version") or (d2.get("tos") or {}).get("content_version") or ""

    payload = {
        "device_id": dev.upper(),
        "completion_handle": handle,
        "contact_point": email,
        "first_name": "Nolan",
        "last_name": "Hazel",
        "date_of_birth": "1996-05-07",
        "tos_content_version": version,
        "region": "JP",
    }
    att = attestation(h2)
    if att:
        payload["attestation"] = att
    code, data = fw("POST", "/hatch/auth/register_completion", h2, payload)
    print(f"5) register_completion → {code}")
    print(f"   {json.dumps(data, ensure_ascii=False)[:200]}")

    new_token = (data.get("abra_access_token")
                 or (data.get("auth_meta_session") or {}).get("access_token") or "")
    if not new_token:
        print("   没拿到 token")
        return 1
    h3 = dict(h)
    h3["Authorization"] = "Bearer " + new_token

    print("\n6) 查激活状态")
    code, data = fw("GET", "/hatch/activation_statuses", h3)
    print(f"   HTTP {code}")
    if isinstance(data, dict):
        for k in ("ccv_status", "waitlist_status", "has_provisioned_vm",
                  "has_cleared_acquisition", "has_completed_hatch_activation"):
            print(f"     {k:34} {data.get(k)}")
        vm = data.get("has_provisioned_vm")
        print()
        print(f"   ★ 有 VM: {'是 ✅' if vm else '否 ❌'}")
        Path(r"D:/systemCache/last_mailtd_result.json").write_text(
            json.dumps({"email": email, "status": data}, ensure_ascii=False),
            encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

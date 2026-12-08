# -*- coding: utf-8 -*-
"""救活「已建号但 token 失效」的账号：重新登录取新 token，再补完激活拿 VM。

全程不调用 register_completion，因此不会触发 registrationBlocked。

用法：
  python tools/rescue_relogin.py <邮箱>            # 单个
  python tools/rescue_relogin.py --scan            # 扫全部 401 的并逐个救
  python tools/rescue_relogin.py --scan --dry-run  # 只列出，不动手
"""
import argparse
import json
import re
import sys
import time
import uuid
from pathlib import Path

PROJECT = Path(r"D:/Axiangmu/Snow Auto Register")
sys.path.insert(0, str(PROJECT))

import requests  # noqa: E402
from sqlmodel import Session, select  # noqa: E402

from core.config_store import config_store  # noqa: E402
from core.db import MuseAttempt, engine  # noqa: E402
from platforms.muse import app_storage  # noqa: E402
from platforms.muse.module_endpoint import module_base_url  # noqa: E402

BASE = "https://hatch-api.meta.ai"
MAIL_API = "https://mail.td"
NO_PROXY = {"http": None, "https": None}


def fw(h: dict, method: str, path: str, body: dict | None = None,
       timeout: int = 45) -> tuple:
    payload = json.dumps(body) if body is not None else ""
    try:
        r = requests.post(module_base_url() + "/forward", json={
            "url": BASE + path, "method": method, "headers": h, "body": payload,
        }, timeout=timeout, proxies=NO_PROXY)
        raw = str(r.json().get("result", ""))
        cs, _, text = raw.partition("|")
        code = int(cs) if cs.lstrip("-").isdigit() else -1
        try:
            return code, json.loads(text)
        except Exception:  # noqa: BLE001
            return code, {"_raw": text[:200]}
    except Exception as exc:  # noqa: BLE001
        return -1, {"_err": f"{type(exc).__name__}"}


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


# ---------------- mail.td ----------------
def mail_token() -> str:
    return config_store.get_all().get("mailtd_api_token") or ""


def find_mailbox(address: str) -> str:
    """按邮箱地址反查 mail.td 的 account id。"""
    r = requests.get(MAIL_API + "/api/accounts/" + address,
                     headers={"Authorization": "Bearer " + mail_token()},
                     timeout=25, proxies=NO_PROXY)
    if r.status_code != 200:
        return ""
    d = r.json()
    return str(d.get("id") or (d.get("account") or {}).get("id") or "")


def latest_codes(aid: str) -> list:
    r = requests.get(f"{MAIL_API}/api/accounts/{aid}/messages?page=1",
                     headers={"Authorization": "Bearer " + mail_token()},
                     timeout=25, proxies=NO_PROXY)
    if r.status_code != 200:
        return []
    d = r.json()
    msgs = d if isinstance(d, list) else (
        d.get("messages") or d.get("data") or d.get("items") or [])
    return msgs


def read_code(aid: str, mid: str) -> str:
    r = requests.get(f"{MAIL_API}/api/accounts/{aid}/messages/{mid}",
                     headers={"Authorization": "Bearer " + mail_token()},
                     timeout=25, proxies=NO_PROXY)
    if r.status_code != 200:
        return ""
    d = r.json()
    text = " ".join(str(d.get(k) or "") for k in ("html_body", "text_body", "subject"))
    text = re.sub(r"<[^>]+>", " ", text)
    m = re.findall(r"\b(\d{6})\b", text)
    return m[0] if m else ""


def wait_otp(address: str, aid: str, seen: set, timeout_s: int = 150) -> str:
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        time.sleep(6)
        for m in latest_codes(aid):
            mid = str(m.get("id") or "")
            if not mid or mid in seen:
                continue
            code = read_code(aid, mid)
            if code:
                return code
    return ""


# ---------------- 救活主流程 ----------------
def relogin(address: str, verbose: bool = True) -> dict:
    """返回 {ok, token, state, notes}"""
    out = {"email": address, "ok": False, "notes": []}
    aid = find_mailbox(address)
    if not aid:
        out["notes"].append("mail.td 里找不到这个邮箱")
        return out

    seen = {str(m.get("id") or "") for m in latest_codes(aid)}

    h = device()
    dev = str(h.get("X-FB-Device-ID") or "")
    mach = str(h.get("X-FB-Integrity-Machine-Id") or "")
    code, data = fw(h, "POST", "/hatch/auth/start", {
        "device_id": dev.upper(), "waterfall_id": str(uuid.uuid4()),
        "id_for_aymh": mach})
    token0 = (data or {}).get("access_token") or ""
    if not token0:
        out["notes"].append(f"start 失败 {code}")
        return out
    h2 = dict(h)
    h2["Authorization"] = "Bearer " + token0

    code, data = fw(h2, "POST", "/hatch/auth/send_otp", {
        "device_id": dev.upper(), "waterfall_id": str(uuid.uuid4()),
        "contact_point": address,
        "supported_landing_presentations": ["neutral"],
        "supports_meta_two_factor": True,
        "supports_ntp_upsell_account_choice": True,
        "supports_xapp_two_factor_ntp_upsell": True,
        "region": "JP"})
    if code not in (200, 201):
        out["notes"].append(f"send_otp {code} {str((data or {}).get('detail'))[:60]}")
        return out
    out["has_muse_account"] = (data or {}).get("has_muse_account")
    out["flow"] = (data or {}).get("flow")
    auth_state = (data or {}).get("auth_state") or ""

    otp = wait_otp(address, aid, seen)
    if not otp:
        out["notes"].append("没收到验证码")
        return out
    out["otp"] = otp

    payload = {"otp_code": otp, "device_id": dev.upper(),
               "waterfall_id": str(uuid.uuid4()), "remember_device": True,
               "supports_muse_link_transparency": True,
               "security_key_related_origins": True}
    if auth_state:
        payload["auth_state"] = auth_state
    code, data = fw(h2, "POST", "/hatch/auth/confirm_otp", payload)
    if code not in (200, 201):
        out["notes"].append(f"confirm_otp {code} {str((data or {}).get('detail'))[:60]}")
        return out

    new_token = ((data or {}).get("abra_access_token")
                 or ((data or {}).get("auth_meta_session") or {}).get("access_token") or "")
    if not new_token:
        out["notes"].append(f"confirm_otp 没给 token，keys={list((data or {}).keys())[:8]}")
        return out
    out["token"] = new_token
    h3 = dict(h)
    h3["Authorization"] = "Bearer " + new_token

    # 1) 查状态
    code, d = fw(h3, "GET", "/hatch/activation_statuses")
    if code != 200:
        out["notes"].append(f"activation_statuses {code}")
        return out
    out["state"] = d

    if d.get("has_provisioned_vm") is True:
        out["ok"] = True
        out["notes"].append("已有 VM，无需处理")
        return out
    if str(d.get("ccv_status") or "").upper() not in ("NOT_REQUIRED",):
        out["notes"].append(f"ccv={d.get('ccv_status')}，需先解年龄门")
        return out

    # 2) accept_tos
    c, tos = fw(h3, "GET", "/hatch/tos_status")
    if c == 200 and tos.get("has_accepted_tos") is not True:
        ver = tos.get("disclosure_version") or tos.get("content_version") or ""
        txt = tos.get("disclosure_text") or ""
        if ver:
            fw(h3, "POST", "/hatch/accept_tos",
               {"disclosure_version": ver, "disclosure_text": txt})
            out["notes"].append("accept_tos 已提交")

    # 3) wearables
    fw(h3, "POST", "/hatch/wearables/link", {})
    # 4) lease_vm
    c, b = fw(h3, "POST", "/hatch/lease_vm", {"hatchling_vm_type": 0})
    vms = (b or {}).get("vm_list") or []
    if vms:
        out["ok"] = True
        out["vm_name"] = vms[0].get("vm_name")
        out["vm_url"] = vms[0].get("vm_ws_url")
        out["notes"].append("lease_vm 成功")
    else:
        out["notes"].append(f"lease_vm {c} {str((b or {}).get('error_title'))[:40]}")
    return out


def save_result(address: str, res: dict) -> None:
    with Session(engine) as session:
        rows = [r for r in session.exec(select(MuseAttempt)).all()
                if (r.email or "") == address]
        if not rows:
            return
        row = rows[0]
        public = json.loads(row.public_json or "{}")
        if res.get("token"):
            cred = app_storage.recoverable_credentials(row) or {}
            cred["abra_access_token"] = res["token"]
            app_storage.store_credentials(row, cred)
        if res.get("vm_url"):
            public["vm_ws_url"] = res["vm_url"]
            public["vm_name"] = res.get("vm_name")
        public["rescue"] = {"ok": res.get("ok"), "notes": res.get("notes")}
        row.public_json = json.dumps(public, ensure_ascii=False)
        session.add(row)
        session.commit()


def scan(dry: bool, limit: int) -> int:
    with Session(engine) as session:
        rows = [r for r in session.exec(select(MuseAttempt)).all() if r.created_at]
    rows.sort(key=lambda r: r.created_at, reverse=True)
    targets = []
    for r in rows[:limit]:
        public = json.loads(r.public_json or "{}")
        if str(public.get("result_code") or "").startswith("registrationBlocked"):
            continue
        cred = app_storage.recoverable_credentials(r) or {}
        tok = cred.get("abra_access_token") or ""
        if not tok:
            continue
        ident = public.get("device_identity") or {}
        h = {"Accept": "application/json", "X-API-Version": "1.0.0",
             "Authorization": "Bearer " + tok}
        for k, v in ident.items():
            if v:
                h[k] = str(v)
        code, _ = fw(h, "GET", "/hatch/activation_statuses")
        if code == 401:
            targets.append(r.email)
    print(f"查到 {len(targets)} 个 token 失效的账号")
    if dry:
        for e in targets:
            print("  ", e)
        return 0
    ok = 0
    for e in targets:
        print(f"\n=== {e} ===")
        res = relogin(e)
        print("  ", "✅ " + str(res.get("vm_name")) if res.get("ok")
              else "✗ " + "; ".join(res.get("notes") or []))
        if res.get("ok"):
            ok += 1
            save_result(e, res)
        time.sleep(2)
    print(f"\n救活 {ok} / {len(targets)}")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("email", nargs="?")
    ap.add_argument("--scan", action="store_true")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--limit", type=int, default=200)
    a = ap.parse_args()
    if a.scan:
        return scan(a.dry_run, a.limit)
    if not a.email:
        print(__doc__)
        return 1
    res = relogin(a.email)
    print(json.dumps({k: v for k, v in res.items() if k != "state"},
                     ensure_ascii=False, indent=2))
    if res.get("ok"):
        save_result(a.email, res)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

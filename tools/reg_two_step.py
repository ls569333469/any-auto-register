"""Muse 注册两步走：先发码并保存 session，拿到码后再提交。

用法：
  # 第 1 步：发码（保存 token + auth_state + completion_handle 到 session 文件）
  python tools/reg_two_step.py step1 <email>

  # 第 2 步：提交验证码（用保存的 session，不要重新 start）
  python tools/reg_two_step.py step2 <otp>

  # 第 3 步：建号并查状态
  python tools/reg_two_step.py step3

成功后自动走 register_completion 并查状态。
"""
import json
import sys
import time
import uuid
from pathlib import Path

PROJECT = Path(r"D:/Axiangmu/Snow Auto Register")
sys.path.insert(0, str(PROJECT))

import requests  # noqa: E402

from platforms.muse.module_endpoint import module_base_url  # noqa: E402

BASE = "https://hatch-api.meta.ai"
NO_PROXY = {"http": None, "https": None}
SESSION_FILE = Path(r"D:/systemCache/muse_reg_session.json")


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


def fw(method: str, path: str, headers: dict, body: dict | None = None,
       timeout: int = 45) -> tuple:
    payload = json.dumps(body) if body is not None else ""
    try:
        r = requests.post(module_base_url() + "/forward", json={
            "url": BASE + path, "method": method,
            "headers": headers, "body": payload,
        }, timeout=timeout, proxies=NO_PROXY)
        raw = str(r.json().get("result", ""))
        code, _, text = raw.partition("|")
        cc = int(code) if code.lstrip("-").isdigit() else -1
        try:
            return cc, json.loads(text)
        except Exception:  # noqa: BLE001
            return cc, {"_raw": text[:300]}
    except Exception as exc:  # noqa: BLE001
        return -1, {"_err": f"{type(exc).__name__}: {exc}"}


def step1(email: str) -> int:
    h = device()
    dev = str(h.get("X-FB-Device-ID") or "")
    mach = str(h.get("X-FB-Integrity-Machine-Id") or "")
    code, data = fw("POST", "/hatch/auth/start", h, {
        "device_id": dev.upper(), "waterfall_id": str(uuid.uuid4()),
        "id_for_aymh": mach,
    })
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
        "region": "JP",
    })
    print(f"2) send_otp → {code}")
    print(f"   {json.dumps(data, ensure_ascii=False)[:250]}")
    if code not in (200, 201):
        return 1

    SESSION_FILE.write_text(json.dumps({
        "email": email,
        "token": token,
        "headers": h2,
        "auth_state": data.get("auth_state") or "",
        "flow": data.get("flow"),
        "has_muse_account": data.get("has_muse_account"),
        "ts": time.time(),
    }, ensure_ascii=False), encoding="utf-8")
    print(f"\n已保存 session → {SESSION_FILE}")
    print("把邮箱收到的验证码发给我，然后运行 reg_step2.py <otp>")
    return 0


def step2(otp: str) -> int:
    if not SESSION_FILE.is_file():
        print("没有 session 文件，先跑 reg_step1.py")
        return 1
    st = json.loads(SESSION_FILE.read_text(encoding="utf-8"))
    email, token = st["email"], st["token"]
    auth_state = st.get("auth_state") or ""
    h = st["headers"]
    dev = str(h.get("X-FB-Device-ID") or "")
    age = time.time() - st.get("ts", 0)
    print(f"session: {email}  （{age/60:.1f} 分钟前）")

    code, data = fw("POST", "/hatch/auth/confirm_otp", h, {
        "otp_code": otp, "device_id": dev.upper(),
        "waterfall_id": str(uuid.uuid4()),
        "remember_device": True,
        "supports_muse_link_transparency": True,
        "security_key_related_origins": True,
        "auth_state": auth_state,
    })
    print(f"1) confirm_otp → {code}")
    print(f"   {json.dumps(data, ensure_ascii=False)[:300]}")
    if code not in (200, 201):
        return 1

    new_token = (data.get("abra_access_token")
                 or (data.get("auth_meta_session") or {}).get("access_token")
                 or token)
    h2 = dict(h)
    h2["Authorization"] = "Bearer " + new_token
    SESSION_FILE.write_text(json.dumps({
        **st,
        "token": new_token,
        "headers": h2,
        "otp_confirmed": True,
        # 关键：保存 confirm_otp 的完整响应
        "completion_handle": data.get("completion_handle") or "",
        "requires_birthday": data.get("requires_birthday"),
        "requires_name": data.get("requires_name"),
        "tos": data.get("tos"),
        "confirm_response": data,
    }, ensure_ascii=False), encoding="utf-8")
    print(f"   completion_handle: {'有（%d 字符）' % len(data.get('completion_handle') or '') if data.get('completion_handle') else '无'}")
    print("\n验证码通过。下一步跑 step3 完成建号")
    return 0


def build_attestation(headers: dict) -> dict | None:
    """从模块拿 attestation 证明。"""
    try:
        r = requests.post(module_base_url() + "/attest",
                          json={"device_id": headers.get("X-FB-Device-ID", "")},
                          timeout=30, proxies=NO_PROXY)
        data = r.json()
        if isinstance(data, dict) and data.get("evidence"):
            return {
                "evidence": data["evidence"],
                "proof": data.get("proof") or "",
                "request_id": data.get("request_id") or str(uuid.uuid4()),
            }
    except Exception:  # noqa: BLE001
        pass
    return None


def step3(first_name: str = "Nolan", last_name: str = "Hazel",
          birthday: str = "1996-05-07") -> int:
    if not SESSION_FILE.is_file():
        print("没有 session 文件")
        return 1
    st = json.loads(SESSION_FILE.read_text(encoding="utf-8"))
    if not st.get("otp_confirmed"):
        print("还没过 confirm_otp，先跑 step2")
        return 1
    handle = st.get("completion_handle") or ""
    if not handle:
        print("session 里没有 completion_handle，需要重跑 step1+step2")
        return 1
    h = st["headers"]
    email = st["email"]
    dev = str(h.get("X-FB-Device-ID") or "")

    # 拿 tos_content_version
    version = ""
    tos = st.get("tos")
    if isinstance(tos, dict):
        version = tos.get("content_version") or ""
    if not version:
        code, data = fw("GET", "/hatch/tos_status", h)
        print(f"tos_status → {code}")
        if isinstance(data, dict):
            version = (data.get("content_version")
                       or (data.get("tos") or {}).get("content_version") or "")
    print(f"tos_content_version: {version or '（空）'}")

    payload = {
        "device_id": dev.upper(),
        "completion_handle": handle,
        "contact_point": email,
        "first_name": first_name,
        "last_name": last_name,
        "date_of_birth": birthday,
        "tos_content_version": version,
        "region": "JP",
    }
    attest = build_attestation(h)
    if attest:
        payload["attestation"] = attest
        print(f"attestation: 有（evidence {len(attest['evidence'])} 字符）")
    else:
        print("attestation: 无（可能被拒）")

    code, data = fw("POST", "/hatch/auth/register_completion", h, payload)
    print(f"\nregister_completion → {code}")
    print(f"  {json.dumps(data, ensure_ascii=False)[:400]}")

    token = (data.get("abra_access_token")
             or (data.get("auth_meta_session") or {}).get("access_token") or "")
    if token:
        h2 = dict(h)
        h2["Authorization"] = "Bearer " + token
        SESSION_FILE.write_text(json.dumps({
            **st, "token": token, "headers": h2,
            "created": True, "create_response": data,
        }, ensure_ascii=False), encoding="utf-8")
        print("\n=== 立刻查激活状态 ===")
        c2, d2 = fw("GET", "/hatch/activation_statuses", h2)
        print(f"  HTTP {c2}")
        if isinstance(d2, dict):
            for k in ("ccv_status", "waitlist_status", "has_provisioned_vm",
                      "has_cleared_acquisition", "has_completed_hatch_activation",
                      "has_redeemed_invite_code"):
                print(f"    {k:34} {d2.get(k)}")
            ok = (d2.get("ccv_status") == "not_required"
                  and d2.get("waitlist_status") == "admitted")
            print(f"\n  判定: {'✅ 可用' if ok else '❌ 还需处理'}")
    else:
        print("\n没有拿到 token")
    return 0


if __name__ == "__main__":
    mode = sys.argv[1] if len(sys.argv) > 1 else ""
    if mode == "step1" and len(sys.argv) > 2:
        raise SystemExit(step1(sys.argv[2]))
    if mode == "step2" and len(sys.argv) > 2:
        raise SystemExit(step2(sys.argv[2]))
    if mode == "step3":
        raise SystemExit(step3())
    print(__doc__)
    raise SystemExit(1)

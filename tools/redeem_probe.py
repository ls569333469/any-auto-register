"""对指定账号：打印全链路状态 → 兑换邀请码 → 复读状态 → 尝试 lease_vm。"""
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

EMAIL = sys.argv[1]
CODE = sys.argv[2] if len(sys.argv) > 2 else ""


def call(headers, method, path, payload=None, query=""):
    resp = requests.post(MODULE + "/forward",
                         json={"url": BASE + path + query, "method": method,
                               "headers": headers,
                               "body": json.dumps(payload or {}, ensure_ascii=False)},
                         timeout=60, proxies=NO_PROXY)
    result = resp.json().get("result", "")
    if "|" not in result:
        return -1, {}
    code, text = result.split("|", 1)
    try:
        return int(code.strip()), json.loads(text)
    except Exception:  # noqa: BLE001
        return int(code.strip()), {"_raw": text[:150]}


def main() -> int:
    with Session(engine) as session:
        rows = session.exec(select(MuseAttempt)).all()
    row = next(r for r in rows if EMAIL in (r.email or ""))
    credentials = app_storage.recoverable_credentials(row) or {}
    public = json.loads(row.public_json or "{}")
    identity = public.get("device_identity") or {}
    device_id = public.get("device_id") or row.device_id or ""
    headers = {"Accept": "application/json", "X-API-Version": "1.0.0",
               "Authorization": "Bearer " + credentials.get("abra_access_token", ""), **identity}
    query = f"?device_id={device_id}" if device_id else ""

    print("=" * 68)
    print("账号:", row.email, "| 建号:", row.created_at)
    print("凭据: abra_token", "有" if credentials.get("abra_access_token") else "无",
          "| frl_token", "有" if credentials.get("frl_access_token") else "无")

    print("\n【L1 注册链路】（来自任务记录）")
    result_code = public.get("result_code")
    print("  result_code      :", result_code)
    print("  account_id       :", public.get("account_id"))
    print("  abra_user_id     :", public.get("abra_user_id"))

    print("\n【L2 条款/穿戴】")
    code, tos = call(headers, "GET", "/hatch/tos_status")
    print("  GET tos_status   :", code, "has_accepted_tos =", tos.get("has_accepted_tos"),
          "| version =", tos.get("disclosure_version"))
    code, act = call(headers, "GET", "/hatch/activation_statuses", query=query)
    print("  activation_statuses:", code)
    for key in ("waitlist_status", "waitlist_available", "has_cleared_acquisition",
                "has_hatch_access", "has_provisioned_vm", "ccv_status",
                "hatch_wearables_linked", "requires_name", "retos",
                "is_vm_type_selection_required", "has_redeemed_invite_code",
                "invite_code_entry_available"):
        print(f"    {key:32} = {act.get(key)}")

    print("\n【L3 年龄层】")
    code, age = call(headers, "GET", "/hatch/age_verification/status")
    print("  age_verification :", code, "state =", age.get("state"), "methods =", age.get("methods"))

    print("\n【L4 能否租用 VM】（未放行时应报没有访问权限）")
    code, body = call(headers, "POST", "/hatch/lease_vm", {"hatchling_vm_type": 0})
    print("  lease_vm         :", code, json.dumps(body, ensure_ascii=False)[:160])

    if CODE:
        print("\n【L5 兑换邀请码", CODE, "】")
        code, body = call(headers, "POST", "/hatch/invite_code/redeem", {"code": CODE})
        print("  redeem           :", code, json.dumps(body, ensure_ascii=False)[:200])
        _, act2 = call(headers, "GET", "/hatch/activation_statuses", query=query)
        print("  兑换后 waitlist   :", act2.get("waitlist_status"),
              "| cleared =", act2.get("has_cleared_acquisition"),
              "| redeemed =", act2.get("has_redeemed_invite_code"))
        code, body = call(headers, "POST", "/hatch/lease_vm", {"hatchling_vm_type": 0})
        vms = body.get("vm_list") if isinstance(body, dict) else None
        print("  兑换后 lease_vm   :", code,
              f"vm_count={len(vms) if isinstance(vms, list) else 0}",
              (body.get("error_title") if isinstance(body, dict) else "") or "")
        _, act3 = call(headers, "GET", "/hatch/activation_statuses", query=query)
        print("  最终 waitlist     :", act3.get("waitlist_status"),
              "| vm =", act3.get("has_provisioned_vm"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

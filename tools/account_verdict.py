"""账号状态自查：给一个邮箱（或 --all），输出「已开户 / 数据未齐 / 能不能用」的明确判断。

判断标准（来自 98 个历史可用账号的反推，无例外）：
  可用 = ccv_status == not_required  且  waitlist_status == admitted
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


def query(row) -> dict:
    """返回该账号的实时激活状态结论。"""
    public = json.loads(row.public_json or "{}")
    code = str(public.get("result_code") or "")
    out = {
        "email": row.email,
        "opened": code.startswith("created"),          # 已开户
        "result_code": code,
        "device_id": str(public.get("device_id") or ""),
        "vm": bool(public.get("vm_ws_url")),
    }
    if not out["opened"]:
        out.update(reachable=False, reason=f"未建号：{code}", usable=False)
        return out

    creds = app_storage.recoverable_credentials(row) or {}
    token = creds.get("abra_access_token") or ""
    if not token:
        out.update(reachable=False, reason="无 token", usable=False)
        return out

    ident = public.get("device_identity") or {}
    headers = {"Accept": "application/json", "X-API-Version": "1.0.0",
               "Authorization": "Bearer " + token}
    for key in ("X-ANDROID-ID", "X-FB-Device-ID", "X-FB-Family-Device-Id",
                "X-FB-Integrity-Machine-Id", "User-Agent", "X-Meta-USDID",
                "X-Meta-USDID-Missing"):
        if ident.get(key):
            headers[key] = str(ident[key])

    try:
        resp = requests.post(module_base_url() + "/forward", json={
            "url": BASE + "/hatch/activation_statuses", "method": "GET",
            "headers": headers, "body": "",
        }, timeout=40, proxies=NO_PROXY)
        raw = str(resp.json().get("result", ""))
        if "|" not in raw:
            out.update(reachable=False, reason=f"模块返回异常：{raw[:60]}", usable=False)
            return out
        status_text, _, body = raw.partition("|")
        http = int(status_text) if status_text.strip().lstrip("-").isdigit() else -1
        data = json.loads(body) if body.startswith("{") else {}
    except Exception as exc:  # noqa: BLE001
        out.update(reachable=False, reason=f"查询异常：{type(exc).__name__}", usable=False)
        return out

    if http != 200:
        out.update(reachable=False, http=http,
                   reason=f"HTTP {http} {data.get('type') or ''}".strip(), usable=False)
        return out

    ccv = data.get("ccv_status")
    wl = data.get("waitlist_status")
    out.update(reachable=True, http=http, ccv=ccv, waitlist=wl,
               cleared=data.get("has_cleared_acquisition"),
               vm_ready=data.get("has_provisioned_vm"))
    if ccv == "not_required" and wl == "admitted":
        out.update(usable=True, reason="✅ 可用（能进 agent 页面）")
    elif ccv == "not_required" and str(wl or "").lower() == "waitlisted":
        out.update(usable=False, reason="候审中（waitlisted），等不到放行")
    elif ccv == "ccv_required":
        out.update(usable=False, reason="需年龄验证（可用 FB/IG 关联解）")
    else:
        out.update(usable=False, reason=f"状态不满足：ccv={ccv} waitlist={wl}")
    return out


def show(result: dict) -> None:
    print(f"\n邮箱       : {result['email']}")
    print(f"已开户     : {'是' if result['opened'] else '否'}（{result['result_code']}）")
    if not result["opened"]:
        print(f"判定       : ❌ {result['reason']}")
        return
    print(f"能查到状态 : {'是' if result['reachable'] else '否 ← 这就是「数据未齐」'}")
    if not result["reachable"]:
        print(f"  原因     : {result['reason']}")
        print(f"判定       : ❌ 不可用（服务端不认这个账号的会话）")
        return
    print(f"ccv_status : {result.get('ccv')}")
    print(f"waitlist   : {result.get('waitlist')}")
    print(f"has_cleared: {result.get('cleared')}")
    print(f"有 VM      : {result.get('vm_ready')}")
    print(f"判定       : {result['reason']}")


def main() -> int:
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    all_mode = "--all" in sys.argv

    with Session(engine) as session:
        rows = [r for r in session.exec(select(MuseAttempt)).all() if r.created_at]
    rows.sort(key=lambda r: r.created_at, reverse=True)

    if all_mode:
        # 只统计今天的
        today = [r for r in rows if r.created_at.strftime("%m-%d") == "12-07"]
        print(f"今天共 {len(today)} 个账号，逐个判定（可能较慢）…\n")
        stats = {"usable": 0, "unreachable": 0, "age_gate": 0, "other": 0}
        for row in today:
            result = query(row)
            if result["usable"]:
                stats["usable"] += 1
            elif not result.get("reachable"):
                stats["unreachable"] += 1
            elif result.get("ccv") == "ccv_required":
                stats["age_gate"] += 1
            else:
                stats["other"] += 1
            mark = "✅" if result["usable"] else "❌"
            print(f"  {mark} {row.email[:30]:32} {result['reason']}")
        print(f"\n汇总: 可用 {stats['usable']} / 查不到状态 {stats['unreachable']} / "
              f"需年龄验证 {stats['age_gate']} / 其他 {stats['other']}")
        return 0

    if not args:
        print("用法: python tools/account_verdict.py <邮箱片段> [更多]")
        print("      python tools/account_verdict.py --all")
        return 1

    for needle in args:
        hits = [r for r in rows if needle in (r.email or "")]
        if not hits:
            print(f"\n找不到匹配 {needle} 的账号")
            continue
        show(query(hits[0]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

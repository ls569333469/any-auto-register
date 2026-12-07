# -*- coding: utf-8 -*-
"""今日账号状态普查 + 可救的立即激活（accept_tos → wearables/link → lease_vm）。

用法：
  python tools/census_today.py            # 只普查（只读）
  python tools/census_today.py --rescue   # 普查并对可救的立即激活
"""
import argparse
import datetime as dt
import json
import sys
import time
from collections import Counter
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


def fw(headers: dict, method: str, path: str, body: dict | None = None,
       timeout: int = 40) -> tuple:
    payload = json.dumps(body) if body is not None else ""
    try:
        r = requests.post(module_base_url() + "/forward", json={
            "url": BASE + path, "method": method,
            "headers": headers, "body": payload,
        }, timeout=timeout, proxies=NO_PROXY)
        raw = str(r.json().get("result", ""))
        code_s, _, text = raw.partition("|")
        code = int(code_s) if code_s.lstrip("-").isdigit() else -1
        try:
            return code, json.loads(text)
        except Exception:  # noqa: BLE001
            return code, {"_raw": text[:200]}
    except Exception as exc:  # noqa: BLE001
        return -1, {"_err": f"{type(exc).__name__}"}


def headers_for(row: MuseAttempt) -> tuple:
    public = json.loads(row.public_json or "{}")
    cred = app_storage.recoverable_credentials(row) or {}
    token = cred.get("abra_access_token") or ""
    if not token:
        return {}, public
    ident = public.get("device_identity") or {}
    h = {"Accept": "application/json", "X-API-Version": "1.0.0",
         "Content-Type": "application/json; charset=utf-8",
         "Authorization": "Bearer " + token}
    ua = public.get("user_agent")
    if ua:
        h["User-Agent"] = ua
    for k, v in ident.items():
        if v:
            h[k] = str(v)
    return h, public


def activate(h: dict) -> dict:
    """尝试把账号激活到有 VM。返回每一步结果。"""
    out = {}
    # 1) tos
    code, tos = fw(h, "GET", "/hatch/tos_status")
    out["tos_status"] = code
    if code != 200:
        return out
    if tos.get("has_accepted_tos") is not True:
        ver = tos.get("disclosure_version") or tos.get("content_version") or ""
        txt = tos.get("disclosure_text") or ""
        if ver:
            c2, b2 = fw(h, "POST", "/hatch/accept_tos",
                        {"disclosure_version": ver, "disclosure_text": txt})
            out["accept_tos"] = c2
            c3, reread = fw(h, "GET", "/hatch/tos_status")
            out["tos_accepted_now"] = reread.get("has_accepted_tos") if c3 == 200 else None
    # 2) wearables
    c4, b4 = fw(h, "POST", "/hatch/wearables/link", {})
    out["wearables"] = c4
    # 3) lease
    c5, b5 = fw(h, "POST", "/hatch/lease_vm", {"hatchling_vm_type": 0})
    out["lease_vm"] = c5
    vms = b5.get("vm_list") if isinstance(b5, dict) else None
    if vms:
        out["vm_got"] = vms[0].get("vm_name")
        out["vm_url"] = vms[0].get("vm_ws_url")
    else:
        out["lease_error"] = str((b5 or {}).get("error_title") or "")[:60]
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--rescue", action="store_true", help="对可救的立即激活")
    ap.add_argument("--day", default="12-07")
    ap.add_argument("--sleep", type=float, default=0.5)
    args = ap.parse_args()

    with Session(engine) as session:
        rows = [r for r in session.exec(select(MuseAttempt)).all() if r.created_at]
    rows = [r for r in rows if r.created_at.strftime("%m-%d") == args.day]
    rows.sort(key=lambda r: r.created_at)
    print(f"{args.day} 共 {len(rows)} 条记录\n")

    codes = Counter()
    states = Counter()
    rescuable = []
    for r in rows:
        public = json.loads(r.public_json or "{}")
        codes[str(public.get("result_code") or "?")] += 1
    print("=== 按 result_code ===")
    for k, v in codes.most_common():
        print(f"  {k:30} {v:4}")

    print("\n=== 实时查询（只读）===")
    queryable = []
    for i, r in enumerate(rows):
        public = json.loads(r.public_json or "{}")
        if str(public.get("result_code") or "").startswith("registrationBlocked"):
            states["403无token"] += 1
            continue
        h, public = headers_for(r)
        if not h:
            states["无token"] += 1
            continue
        code, data = fw(h, "GET", "/hatch/activation_statuses")
        if code != 200:
            states[f"查询失败 HTTP {code}"] += 1
            continue
        ccv = data.get("ccv_status")
        wl = data.get("waitlist_status")
        vm = data.get("has_provisioned_vm")
        tos = data.get("is_tos_accepted")
        if vm is True:
            states["已有VM ✅"] += 1
            continue
        if ccv != "not_required":
            states[f"ccv={ccv}"] += 1
            continue
        states[f"可救 ccv=OK tos={tos}"] += 1
        queryable.append((r, h, data))
        if i % 20 == 0:
            time.sleep(args.sleep)

    print()
    for k, v in states.most_common():
        print(f"  {k:34} {v:4}")

    print(f"\n★ 可立即救活（ccv 已 OK 但无 VM）: {len(queryable)} 个")
    if not args.rescue:
        for r, _h, _d in queryable[:12]:
            print(f"    {r.email}")
        if len(queryable) > 12:
            print(f"    …还有 {len(queryable)-12} 个")
        print("\n加 --rescue 参数即可对它们执行 accept_tos → wearables → lease_vm")
        return 0

    print("\n=== 开始激活 ===")
    ok = 0
    fail = 0
    for r, h, d in queryable:
        res = activate(h)
        got = res.get("vm_got")
        if got:
            ok += 1
            print(f"  ✅ {r.email[:30]:32} VM={got}")
            public = json.loads(r.public_json or "{}")
            public["vm_ws_url"] = res.get("vm_url")
            public["vm_name"] = got
            with Session(engine) as session:
                row = session.get(MuseAttempt, r.id)
                if row:
                    row.public_json = json.dumps(public, ensure_ascii=False)
                    session.add(row)
                    session.commit()
        else:
            fail += 1
            print(f"  ✗ {r.email[:30]:32} lease={res.get('lease_vm')} {res.get('lease_error') or ''}")
        time.sleep(args.sleep)

    print(f"\n救活 {ok} / {len(queryable)}（失败 {fail}）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

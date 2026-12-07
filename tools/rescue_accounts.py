"""批量拯救窗口内账号：查状态 → 对 ccv=not_required + waitlisted 的兑换邀请码。

约束（实测）：
  - 邀请码只能给"别的账号"用，生成者自己不能兑
  - 兑换窗口：注册后 48 小时内
  - 每个账号只能兑一次

用法：
  python tools/rescue_accounts.py --limit 30
  python tools/rescue_accounts.py --limit 200 --codes 6YH7E5,0I2IH2
"""
import argparse
import datetime as dt
import json
import sys
import time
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
WINDOW_HOURS = 48.0


def age_hours(ts: dt.datetime) -> float:
    now = dt.datetime.now(dt.timezone.utc)
    if ts.tzinfo is None:
        ts = ts.replace(tzinfo=dt.timezone.utc)
    return (now - ts).total_seconds() / 3600.0


def headers_for(row: MuseAttempt) -> dict | None:
    public = json.loads(row.public_json or "{}")
    cred = app_storage.recoverable_credentials(row) or {}
    token = cred.get("abra_access_token") or ""
    if not token:
        return None
    ident = public.get("device_identity") or {}
    h = {"Accept": "application/json", "X-API-Version": "1.0.0",
         "Authorization": "Bearer " + token,
         "Content-Type": "application/json; charset=utf-8"}
    for key, value in ident.items():
        if value:
            h[key] = str(value)
    return h


def fw(headers: dict, method: str, path: str, body: dict | None = None,
       timeout: int = 40) -> tuple:
    payload = json.dumps(body) if body is not None else ""
    try:
        r = requests.post(module_base_url() + "/forward", json={
            "url": BASE + path, "method": method,
            "headers": headers, "body": payload,
        }, timeout=timeout, proxies=NO_PROXY)
        raw = str(r.json().get("result", ""))
        code, _, text = raw.partition("|")
        try:
            return int(code), json.loads(text)
        except Exception:  # noqa: BLE001
            return int(code), {"_raw": text[:200]}
    except Exception as exc:  # noqa: BLE001
        return -1, {"_err": f"{type(exc).__name__}"}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=30)
    ap.add_argument("--codes", default="6YH7E5,0I2IH2")
    ap.add_argument("--sleep", type=float, default=0.6)
    args = ap.parse_args()
    codes = [c.strip() for c in args.codes.split(",") if c.strip()]

    with Session(engine) as session:
        rows = [r for r in session.exec(select(MuseAttempt)).all() if r.created_at]

    # 候选：非403、无VM、48h 内
    cands = []
    for r in rows:
        public = json.loads(r.public_json or "{}")
        if public.get("result_code") == "registrationBlocked":
            continue
        if public.get("vm_ws_url"):
            continue
        if age_hours(r.created_at) > WINDOW_HOURS:
            continue
        cands.append(r)
    cands.sort(key=lambda r: r.created_at, reverse=True)

    print(f"窗口内候选: {len(cands)} 个  邀请码: {codes}")
    print(f"本次处理: {min(args.limit, len(cands))} 个\n")

    rescued = 0
    skipped = 0
    failed = 0
    no_token = 0
    code_idx = 0

    for i, row in enumerate(cands[: args.limit]):
        email = row.email or ""
        h = headers_for(row)
        if not h:
            no_token += 1
            continue

        # 1) 查状态
        status_code, data = fw(h, "GET", "/hatch/activation_statuses")
        if status_code != 200:
            failed += 1
            print(f"  [{i+1:3}] {email[:32]:34} 查状态 HTTP {status_code}")
            time.sleep(args.sleep)
            continue

        ccv = data.get("ccv_status")
        wl = data.get("waitlist_status")
        vm = data.get("has_provisioned_vm")

        if vm:
            skipped += 1
            print(f"  [{i+1:3}] {email[:32]:34} 已有 VM，跳过")
            time.sleep(args.sleep)
            continue
        if wl == "admitted" and ccv == "not_required":
            skipped += 1
            print(f"  [{i+1:3}] {email[:32]:34} 已满足条件，跳过")
            time.sleep(args.sleep)
            continue
        if ccv != "not_required":
            skipped += 1
            print(f"  [{i+1:3}] {email[:32]:34} ccv={ccv}，暂不可救")
            time.sleep(args.sleep)
            continue
        if wl != "waitlisted":
            skipped += 1
            print(f"  [{i+1:3}] {email[:32]:34} wl={wl}，跳过")
            time.sleep(args.sleep)
            continue

        # 2) 兑换
        code = codes[code_idx % len(codes)]
        rcode, rdata = fw(h, "POST", "/hatch/invite_code/redeem", {"code": code})
        status = str(rdata.get("redemption_status") or rdata.get("type") or "")
        if status == "redeemed":
            rescued += 1
            print(f"  [{i+1:3}] ✅ {email[:32]:34} code={code} → admitted")
        else:
            failed += 1
            print(f"  [{i+1:3}] ✗ {email[:32]:34} code={code} HTTP {rcode} {status}")
            if status == "inviteCodeInvalid":
                code_idx += 1   # 换下一个码
        time.sleep(args.sleep)

    print()
    print("=" * 60)
    print(f"  救回: {rescued}")
    print(f"  跳过: {skipped}")
    print(f"  失败: {failed}")
    print(f"  无token: {no_token}")
    print("=" * 60)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

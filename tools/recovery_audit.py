"""全量验证：所有 ccv_required 账号当前是否恢复为 not_required。

若恢复率高，则：
  1. 被拦账号是可回收资产（不是废号）
  2. 查已有账号的 ccv_status 可作为「零成本窗口探针」
"""
import json
import sys
import time
from collections import Counter
from pathlib import Path

PROJECT = Path(r"D:/Axiangmu/Snow Auto Register")
sys.path.insert(0, str(PROJECT))

from sqlmodel import Session, select  # noqa: E402

from core.db import MuseAttempt, engine  # noqa: E402
from platforms.muse import app_storage, live_state  # noqa: E402
from platforms.muse.module_endpoint import module_base_url  # noqa: E402

LIMIT = int(sys.argv[1]) if len(sys.argv) > 1 else 15


def main() -> int:
    with Session(engine) as session:
        rows = [r for r in session.exec(select(MuseAttempt)).all() if r.created_at]
    rows.sort(key=lambda r: r.created_at, reverse=True)

    targets = []
    for row in rows:
        public = json.loads(row.public_json or "{}")
        snap = public.get("activation_snapshot") or {}
        if str(snap.get("ccv_status") or "").lower() == "ccv_required":
            targets.append(row)
        if len(targets) >= LIMIT:
            break

    print(f"模块: {module_base_url()}")
    print(f"抽查最近 {len(targets)} 个 ccv_required 账号的当前状态\n")

    counter = Counter()
    for row in targets:
        credentials = app_storage.recoverable_credentials(row) or {}
        token = credentials.get("abra_access_token") or ""
        if not token:
            counter["无令牌"] += 1
            continue
        public = json.loads(row.public_json or "{}")
        device_id = public.get("device_id") or row.device_id or ""
        headers = {"Accept": "application/json", "X-API-Version": "1.0.0",
                   "Authorization": "Bearer " + token, **(public.get("device_identity") or {})}
        body = live_state._call(headers, "/hatch/activation_statuses",
                                f"?device_id={device_id}" if device_id else "")
        if not body:
            counter["读取失败"] += 1
            continue
        now = str(body.get("ccv_status") or "?")
        counter[now] += 1
        waitlist = body.get("waitlist_status")
        cleared = body.get("has_cleared_acquisition")
        print(f"  {row.created_at.strftime('%H:%M')}  {row.email[:24]:26} "
              f"{'→ ' + now:20} waitlist={waitlist} cleared={cleared}")
        time.sleep(0.4)

    print("\n=== 汇总 ===")
    for key, count in counter.most_common():
        print(f"  {key:22} {count} 个")
    recovered = counter.get("not_required", 0)
    if targets:
        print(f"\n恢复率: {recovered}/{len(targets)} = {recovered/len(targets)*100:.0f}%")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

"""关键验证：历史 waitlisted 账号是否已经变成 admitted（候补是否会排队放行）。"""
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

LIMIT = int(sys.argv[1]) if len(sys.argv) > 1 else 12


def main() -> int:
    with Session(engine) as session:
        rows = [r for r in session.exec(select(MuseAttempt)).all() if r.created_at]
    rows.sort(key=lambda r: r.created_at)   # 从最老的开始（有更多时间排队）

    # 挑老的非 admitted 账号
    targets = []
    for row in rows:
        public = json.loads(row.public_json or "{}")
        snap = public.get("activation_snapshot") or {}
        if snap.get("has_provisioned_vm") is True:
            continue
        day = row.created_at.strftime("%m-%d")
        if day not in ("12-03", "12-05", "12-06"):
            continue
        targets.append(row)
        if len(targets) >= LIMIT:
            break

    print(f"抽查最老的 {len(targets)} 个非成功账号（跨 12-03/05/06）\n")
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
                                f"?device_id={device_id}" if device_id else "") or {}
        waitlist = str(body.get("waitlist_status") or "?")
        counter[waitlist] += 1
        snap = public.get("activation_snapshot") or {}
        print(f"  {row.created_at.strftime('%m-%d %H:%M')}  {row.email[:22]:24} "
              f"快照ccv={str(snap.get('ccv_status')):13} 当前={waitlist:12} "
              f"cleared={body.get('has_cleared_acquisition')}")
        time.sleep(0.4)

    print("\n=== 汇总 ===")
    for key, count in counter.most_common():
        print(f"  waitlist_status = {key:14} {count} 个")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

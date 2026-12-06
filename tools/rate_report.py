"""统计真实注册速率：按小时看成功率、可用率、当前状态。"""
import json
import sys
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path

PROJECT = Path(r"D:/Axiangmu/Snow Auto Register")
sys.path.insert(0, str(PROJECT))

from sqlmodel import Session, select  # noqa: E402

from core.db import MuseAttempt, engine  # noqa: E402


def main() -> int:
    now = datetime.now(timezone.utc)
    with Session(engine) as session:
        rows = [r for r in session.exec(select(MuseAttempt)).all() if r.created_at]
    today = sorted([r for r in rows if r.created_at.strftime("%m-%d") == "12-06"],
                   key=lambda r: r.created_at)

    print(f"当前 UTC: {now.strftime('%H:%M')}  （北京 {(now + timedelta(hours=8)).strftime('%H:%M')}）")
    print(f"今天总尝试: {len(today)} 个\n")

    by_hour = defaultdict(lambda: {"total": 0, "created": 0, "usable": 0,
                                   "blocked": 0, "gate": 0})
    for row in today:
        public = json.loads(row.public_json or "{}")
        code = str(public.get("result_code") or "")
        snap = public.get("activation_snapshot") or {}
        hour = row.created_at.strftime("%H")
        bucket = by_hour[hour]
        bucket["total"] += 1
        if code.startswith("created"):
            bucket["created"] += 1
        if snap.get("has_provisioned_vm") is True:
            bucket["usable"] += 1
        if code == "registrationBlocked":
            bucket["blocked"] += 1
        if code == "created_age_verification_required":
            bucket["gate"] += 1

    print(f"{'UTC':5} {'尝试':>4} {'建号成功':>6} {'可用':>4} {'被拒':>4}  建号率  可用率")
    for hour in sorted(by_hour):
        b = by_hour[hour]
        rate = b["created"] / b["total"] * 100 if b["total"] else 0
        usable_rate = b["usable"] / b["total"] * 100 if b["total"] else 0
        print(f"{hour}:00 {b['total']:>4} {b['created']:>6} {b['usable']:>4} "
              f"{b['blocked']:>4}  {rate:>5.0f}%  {usable_rate:>5.0f}%")

    # 最后成功时间
    last_created = None
    last_usable = None
    for row in today:
        public = json.loads(row.public_json or "{}")
        code = str(public.get("result_code") or "")
        if code.startswith("created"):
            last_created = row.created_at
        snap = public.get("activation_snapshot") or {}
        if snap.get("has_provisioned_vm") is True:
            last_usable = row.created_at
    print(f"\n最后一次建号成功: {last_created.strftime('%H:%M:%S')} UTC"
          f"（距今 {(now - last_created).total_seconds()/60:.0f} 分钟）" if last_created else "")
    print(f"最后一次拿到可用号: {last_usable.strftime('%H:%M:%S')} UTC"
          f"（距今 {(now - last_usable).total_seconds()/60:.0f} 分钟）" if last_usable else "")

    # 今天成功的实际速率
    usable_rows = [r for r in today
                   if (json.loads(r.public_json or "{}").get("activation_snapshot") or {})
                   .get("has_provisioned_vm") is True]
    if usable_rows:
        first = min(r.created_at for r in usable_rows)
        span_h = (max(r.created_at for r in usable_rows) - first).total_seconds() / 3600
        print(f"\n今天可用号 {len(usable_rows)} 个，跨度 {span_h:.1f} 小时 "
              f"→ 平均 {len(usable_rows)/span_h:.1f} 个/小时" if span_h > 0 else "")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

"""按天/按小时统计注册量与被放行数量，用于判断配额是否按日重置。"""
import collections
import json
import sys
from pathlib import Path

PROJECT = Path(r"D:/Axiangmu/Snow Auto Register")
sys.path.insert(0, str(PROJECT))

from sqlmodel import Session, select  # noqa: E402

from core.db import MuseAttempt, engine  # noqa: E402


def main() -> int:
    with Session(engine) as session:
        rows = [r for r in session.exec(select(MuseAttempt)).all() if r.created_at]

    by_day = collections.defaultdict(lambda: collections.Counter())
    by_hour = collections.defaultdict(lambda: collections.Counter())
    for row in rows:
        public = json.loads(row.public_json or "{}")
        snapshot = public.get("activation_snapshot") or {}
        admitted = snapshot.get("has_provisioned_vm") is True
        day = row.created_at.strftime("%m-%d")
        hour = f"{day} {row.created_at.strftime('%H')}"
        by_day[day]["admitted" if admitted else "pending"] += 1
        by_hour[hour]["admitted" if admitted else "pending"] += 1

    print("按天：")
    print(f"{'日期':8}{'放行':>6}{'未放行':>8}{'放行率':>8}")
    for day in sorted(by_day):
        counts = by_day[day]
        total = counts["admitted"] + counts["pending"]
        rate = (counts["admitted"] / total * 100) if total else 0
        print(f"{day:8}{counts['admitted']:>6}{counts['pending']:>8}{rate:>7.0f}%")

    print("\n按小时（仅显示 12-05 12:00 之后与 12-06）：")
    print(f"{'小时':10}{'放行':>6}{'未放行':>8}")
    for hour in sorted(by_hour):
        if hour < "12-05 12":
            continue
        counts = by_hour[hour]
        print(f"{hour:10}{counts['admitted']:>6}{counts['pending']:>8}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

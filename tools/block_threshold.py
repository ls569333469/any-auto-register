"""找 registrationBlocked 的触发阈值：累计尝试数 / 速率 / 时间。"""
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
    rows.sort(key=lambda r: r.created_at)

    today = [r for r in rows if r.created_at.strftime("%m-%d") == "12-06"]

    # 找第一次出现 registrationBlocked
    first_blocked = None
    for row in today:
        public = json.loads(row.public_json or "{}")
        if str(public.get("result_code") or "") == "registrationBlocked":
            first_blocked = row.created_at
            break
    if not first_blocked:
        print("今天没有 registrationBlocked")
        return 1

    print(f"第一次 registrationBlocked: {first_blocked.strftime('%H:%M:%S')} UTC\n")

    # 统计触发前的累计尝试（按不同起始点）
    for window_min in (30, 60, 120, 180, 360):
        start = first_blocked.timestamp() - window_min * 60
        count = sum(1 for r in today if start <= r.created_at.timestamp() < first_blocked.timestamp())
        rate = count / (window_min / 60)
        print(f"  触发前 {window_min:3} 分钟内尝试 {count:3} 单  → 平均 {rate:.2f} 单/小时 = {rate/60:.2f} 单/分钟")

    # 关键：从今天第一个号开始累计
    day_start = today[0].created_at
    total_before = sum(1 for r in today
                       if day_start.timestamp() <= r.created_at.timestamp() < first_blocked.timestamp())
    span_min = (first_blocked - day_start).total_seconds() / 60
    print(f"\n  从今天第一单({day_start.strftime('%H:%M')}) 到触发: "
          f"{span_min:.0f} 分钟，共 {total_before} 单")

    # 触发前的逐单（最后 20 个）
    before = [r for r in today if r.created_at.timestamp() < first_blocked.timestamp()][-20:]
    print("\n  触发前最后 20 单：")
    prev = None
    for row in before:
        public = json.loads(row.public_json or "{}")
        gap = (row.created_at - prev).total_seconds() if prev else 0
        prev = row.created_at
        print(f"    {row.created_at.strftime('%H:%M:%S')} 间隔{gap:5.0f}s "
              f"code={str(public.get('result_code'))[:34]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

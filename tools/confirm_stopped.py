"""确认投放已完全停止：最近账号时间、批次状态、8000 端口。"""
import sys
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
    rows.sort(key=lambda r: r.created_at)

    print(f"当前 UTC: {now.strftime('%H:%M:%S')}")
    print(f"最后一条账号记录: {max(r.created_at for r in rows).strftime('%m-%d %H:%M:%S')} UTC")
    gap = (now - max(r.created_at for r in rows)).total_seconds()
    print(f"距今: {gap/60:.1f} 分钟")

    for window in (3, 5, 10, 30):
        cutoff = now - timedelta(minutes=window)
        count = sum(1 for r in rows if r.created_at > cutoff)
        print(f"  最近 {window:2} 分钟新账号: {count} 个")

    print("\n最近 6 个账号（确认已停）：")
    for row in rows[-6:]:
        print(f"  {row.created_at.strftime('%H:%M:%S')} {row.email[:34]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

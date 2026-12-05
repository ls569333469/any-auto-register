"""按时间轴统计今天所有注册的命中情况，找出翻转点与累计数量。"""
import json
import sys
from pathlib import Path

PROJECT = Path(r"D:/Axiangmu/Snow Auto Register")
sys.path.insert(0, str(PROJECT))

from sqlmodel import Session, select  # noqa: E402

from core.db import MuseAttempt, engine  # noqa: E402


def main() -> int:
    with Session(engine) as session:
        rows = session.exec(select(MuseAttempt)).all()
    rows = [r for r in rows if r.created_at and r.created_at.date().isoformat() == "2026-12-05"]
    rows = sorted(rows, key=lambda r: r.created_at)

    clean = gated = 0
    print(f"{'#':>3} {'UTC时间':10} {'状态':16} {'累计干净':>6} {'IP':16} email")
    for index, row in enumerate(rows, 1):
        public = json.loads(row.public_json or "{}")
        access = public.get("access") or {}
        state = access.get("age_verification") or "unknown"
        if state == "not_required":
            clean += 1
            marker = "干净"
        elif state == "required":
            gated += 1
            marker = "命中"
        else:
            marker = state
        if index % 1 == 0 and (index <= 5 or marker != "干净" or index % 5 == 0):
            ip = (public.get("registration_exit") or {}).get("ip") or "-"
            print(f"{index:>3} {row.created_at.strftime('%H:%M:%S')} {marker:16} {clean:>6} "
                  f"{ip:16} {(row.email or '')[:26]}")
    print(f"\n今日总计: {len(rows)} | 干净 {clean} | 命中 {gated}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

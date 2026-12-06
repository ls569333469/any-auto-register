"""查历史「连续成功」时段的逐单细节：验证窗口内可高频投放。"""
import json
import sys
from pathlib import Path

PROJECT = Path(r"D:/Axiangmu/Snow Auto Register")
sys.path.insert(0, str(PROJECT))

from sqlmodel import Session, select  # noqa: E402

from core.db import MuseAttempt, engine  # noqa: E402


def dump(rows, label: str) -> None:
    print(f"\n===== {label} =====")
    prev = None
    for row in rows:
        public = json.loads(row.public_json or "{}")
        snap = public.get("activation_snapshot") or {}
        device = str(public.get("device_id") or row.device_id or "?")[:8].upper()
        ok = snap.get("has_provisioned_vm") is True
        gap = (row.created_at - prev).total_seconds() if prev else 0
        prev = row.created_at
        print(f"  {row.created_at.strftime('%m-%d %H:%M:%S')} 间隔{gap:5.0f}s  {device}  "
              f"{'✅成功' if ok else '❌拦截'}  {(row.email or '')[:24]}")


def main() -> int:
    with Session(engine) as session:
        rows = [r for r in session.exec(select(MuseAttempt)).all() if r.created_at]
    rows.sort(key=lambda r: r.created_at)

    # 1) 12-03 11:20-11:50 窗口
    seg = [r for r in rows if r.created_at.strftime("%m-%d") == "12-03"
           and "11:20" <= r.created_at.strftime("%H:%M") <= "11:50"]
    dump(seg, "12-03 11:20-11:50（历史最高频窗口）")

    # 2) 12-06 02:56-03:10 窗口
    seg2 = [r for r in rows if r.created_at.strftime("%m-%d") == "12-06"
            and "02:55" <= r.created_at.strftime("%H:%M") <= "03:10"]
    dump(seg2, "12-06 02:55-03:10（今天第一个窗口）")

    # 3) 12-06 04:15-04:40 窗口
    seg3 = [r for r in rows if r.created_at.strftime("%m-%d") == "12-06"
            and "04:15" <= r.created_at.strftime("%H:%M") <= "04:40"]
    dump(seg3, "12-06 04:15-04:40（今天第二个窗口，窗口内转拦）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

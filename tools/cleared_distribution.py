"""验证 has_cleared_acquisition 是否可变：对比建号快照与当前值，并看成功账号的分布。"""
import json
import sys
from collections import Counter
from pathlib import Path

PROJECT = Path(r"D:/Axiangmu/Snow Auto Register")
sys.path.insert(0, str(PROJECT))

from sqlmodel import Session, select  # noqa: E402

from core.db import MuseAttempt, engine  # noqa: E402


def main() -> int:
    with Session(engine) as session:
        rows = [r for r in session.exec(select(MuseAttempt)).all() if r.created_at]
    rows.sort(key=lambda r: r.created_at, reverse=True)

    print("=== 建号快照里 cleared 的分布（全部历史）===")
    counter = Counter()
    for row in rows:
        public = json.loads(row.public_json or "{}")
        snap = public.get("activation_snapshot") or {}
        if not snap:
            counter["无快照"] += 1
            continue
        cleared = snap.get("has_cleared_acquisition")
        ccv = str(snap.get("ccv_status") or "-")
        vm = snap.get("has_provisioned_vm") is True
        counter[(cleared, ccv, vm)] += 1
    for (cleared, ccv, vm), count in counter.most_common(12):
        print(f"  cleared={str(cleared):6} ccv={ccv:14} vm={str(vm):6} → {count} 个")

    print("\n=== 今天成功(vm=True)的账号，建号快照是什么 ===")
    for row in rows:
        if row.created_at.strftime("%m-%d") != "12-06":
            continue
        public = json.loads(row.public_json or "{}")
        snap = public.get("activation_snapshot") or {}
        if snap.get("has_provisioned_vm") is True:
            print(f"  {row.created_at.strftime('%H:%M')}  {row.email[:24]:26} "
                  f"cleared={snap.get('has_cleared_acquisition')} "
                  f"ccv={snap.get('ccv_status')}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

"""查最近 10 个账号的时间与结果，确认当前窗口状态。"""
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
    rows.sort(key=lambda r: r.created_at, reverse=True)
    print(f"{'UTC时间':16} {'邮箱':30} {'ccv_status':16} vm")
    for row in rows[:12]:
        public = json.loads(row.public_json or "{}")
        snap = public.get("activation_snapshot") or {}
        ccv = str(snap.get("ccv_status") or "-")
        vm = snap.get("has_provisioned_vm")
        mark = " ✅" if vm is True else ""
        print(f"{row.created_at.strftime('%m-%d %H:%M:%S')} {(row.email or '')[:28]:30} {ccv:16} {vm}{mark}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

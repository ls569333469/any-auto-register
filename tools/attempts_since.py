"""列出指定时间之后的全部账号：设备、结果、状态。"""
import json
import sys
from pathlib import Path

PROJECT = Path(r"D:/Axiangmu/Snow Auto Register")
sys.path.insert(0, str(PROJECT))

from sqlmodel import Session, select  # noqa: E402

from core.db import MuseAttempt, engine  # noqa: E402

SINCE = sys.argv[1] if len(sys.argv) > 1 else "09:00"


def main() -> int:
    with Session(engine) as session:
        rows = [r for r in session.exec(select(MuseAttempt)).all() if r.created_at]
    rows = [r for r in rows if r.created_at.strftime("%H:%M") >= SINCE]
    rows.sort(key=lambda r: r.created_at)

    print(f"{'UTC':9} {'设备(前8)':10} {'邮箱':28} {'ccv':14} vm")
    for row in rows:
        public = json.loads(row.public_json or "{}")
        snapshot = public.get("activation_snapshot") or {}
        device = str(public.get("device_id") or row.device_id or "?")[:8]
        ccv = str(snapshot.get("ccv_status") or "-")
        vm = snapshot.get("has_provisioned_vm")
        mark = " ✅" if vm is True else ""
        print(f"{row.created_at.strftime('%H:%M:%S')} {device:10} "
              f"{(row.email or '')[:26]:28} {ccv:14} {vm}{mark}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

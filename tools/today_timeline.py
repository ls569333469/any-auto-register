"""精确列出今天每单的 UTC 时间与 ccv 状态，确认配额滚动恢复节奏。"""
import json
import sys
from pathlib import Path

PROJECT = Path(r"D:/Axiangmu/Snow Auto Register")
sys.path.insert(0, str(PROJECT))

from sqlmodel import Session, select  # noqa: E402

from core.db import MuseAttempt, engine  # noqa: E402


def main() -> int:
    day = sys.argv[1] if len(sys.argv) > 1 else "12-06"
    with Session(engine) as session:
        rows = [r for r in session.exec(select(MuseAttempt)).all()
                if r.created_at and r.created_at.strftime("%m-%d") == day]
    rows.sort(key=lambda r: r.created_at)

    print(f"{'UTC':6} {'邮箱':28} {'ccv_status':16} vm")
    prev_ok = None
    for row in rows:
        public = json.loads(row.public_json or "{}")
        snapshot = public.get("activation_snapshot") or {}
        ccv = str(snapshot.get("ccv_status") or "-")
        vm = snapshot.get("has_provisioned_vm")
        mark = ""
        if prev_ok is True and ccv.lower() == "ccv_required":
            mark = "  ← 闸门落下"
        if vm is True:
            prev_ok = True
            mark = "  ✅"
        print(f"{row.created_at.strftime('%H:%M')}  {(row.email or '')[:26]:28} {ccv:16} {vm}{mark}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

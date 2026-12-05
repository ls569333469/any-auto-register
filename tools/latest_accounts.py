"""查看最近 N 个账号的真实激活状态。"""
import json
import sys
from pathlib import Path

PROJECT = Path(r"D:/Axiangmu/Snow Auto Register")
sys.path.insert(0, str(PROJECT))

LIMIT = int(sys.argv[1]) if len(sys.argv) > 1 else 5

from sqlmodel import Session, select  # noqa: E402

from core.db import MuseAttempt, engine  # noqa: E402
from platforms.muse import live_state  # noqa: E402


def main() -> int:
    with Session(engine) as session:
        rows = sorted(session.exec(select(MuseAttempt)).all(), key=lambda r: r.created_at)[-LIMIT:]
    print(f"{'邮箱':32} {'标签':10} {'waitlist':12} {'cleared':8} {'ccv':14} vm")
    for row in rows:
        result = live_state.refresh_account(row.id)
        public = json.loads(row.public_json or "{}")
        snapshot = public.get("activation_snapshot") or {}
        email = (row.email or "")[:30]
        label = result.get("label") or result.get("state") or "?"
        print(f"{email:32} {label:10} "
              f"{str(snapshot.get('waitlist_status')):12} "
              f"{str(snapshot.get('has_cleared_acquisition')):8} "
              f"{str(snapshot.get('ccv_status')):14} "
              f"{snapshot.get('has_provisioned_vm')}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

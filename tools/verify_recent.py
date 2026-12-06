"""核实窗口期新建账号的真实状态（是否真的 admitted / vm=True）。"""
import json
import sys
import time
from pathlib import Path

PROJECT = Path(r"D:/Axiangmu/Snow Auto Register")
sys.path.insert(0, str(PROJECT))

from sqlmodel import Session, select  # noqa: E402

from core.db import MuseAttempt, engine  # noqa: E402
from platforms.muse import app_storage, live_state  # noqa: E402


def main() -> int:
    since = sys.argv[1] if len(sys.argv) > 1 else "10:18"
    with Session(engine) as session:
        rows = [r for r in session.exec(select(MuseAttempt)).all()
                if r.created_at and r.created_at.strftime("%H:%M") >= since]
    rows.sort(key=lambda r: r.created_at)
    print(f"{len(rows)} 个账号（{since} 之后）\n")
    for row in rows:
        credentials = app_storage.recoverable_credentials(row) or {}
        token = credentials.get("abra_access_token") or ""
        public = json.loads(row.public_json or "{}")
        device = str(public.get("device_id") or row.device_id or "")[:8]
        snap = public.get("activation_snapshot") or {}
        label = "快照"
        detail = (f"ccv={snap.get('ccv_status')} cleared={snap.get('has_cleared_acquisition')} "
                  f"vm={snap.get('has_provisioned_vm')} waitlist={snap.get('waitlist_status')}")
        if token:
            did = public.get("device_id") or row.device_id or ""
            headers = {"Accept": "application/json", "X-API-Version": "1.0.0",
                       "Authorization": "Bearer " + token,
                       **(public.get("device_identity") or {})}
            body = live_state._call(headers, "/hatch/activation_statuses",
                                    f"?device_id={did}" if did else "") or {}
            if body:
                label = "实时"
                detail = (f"ccv={body.get('ccv_status')} cleared={body.get('has_cleared_acquisition')} "
                          f"vm={body.get('has_provisioned_vm')} waitlist={body.get('waitlist_status')}")
        print(f"{row.created_at.strftime('%H:%M:%S')} {device} {row.email[:26]:28} [{label}] {detail}")
        time.sleep(0.3)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

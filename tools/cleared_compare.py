"""对照：已成功(vm=True)账号与未成功账号的当前 cleared 值。"""
import json
import sys
import time
from pathlib import Path

PROJECT = Path(r"D:/Axiangmu/Snow Auto Register")
sys.path.insert(0, str(PROJECT))

from sqlmodel import Session, select  # noqa: E402

from core.db import MuseAttempt, engine  # noqa: E402
from platforms.muse import app_storage, live_state  # noqa: E402


def status_of(row) -> dict:
    credentials = app_storage.recoverable_credentials(row) or {}
    token = credentials.get("abra_access_token") or ""
    if not token:
        return {}
    public = json.loads(row.public_json or "{}")
    device_id = public.get("device_id") or row.device_id or ""
    headers = {"Accept": "application/json", "X-API-Version": "1.0.0",
               "Authorization": "Bearer " + token, **(public.get("device_identity") or {})}
    return live_state._call(headers, "/hatch/activation_statuses",
                            f"?device_id={device_id}" if device_id else "") or {}


def main() -> int:
    with Session(engine) as session:
        rows = [r for r in session.exec(select(MuseAttempt)).all() if r.created_at]
    rows.sort(key=lambda r: r.created_at, reverse=True)

    vm_rows, gate_rows = [], []
    for row in rows:
        public = json.loads(row.public_json or "{}")
        snap = public.get("activation_snapshot") or {}
        if snap.get("has_provisioned_vm") is True:
            vm_rows.append(row)
        elif str(snap.get("ccv_status") or "").lower() == "ccv_required":
            gate_rows.append(row)
        if len(vm_rows) >= 3 and len(gate_rows) >= 3:
            break

    print("=== 已成功(vm=True)账号的当前状态 ===")
    for row in vm_rows[:3]:
        body = status_of(row)
        print(f"  {row.created_at.strftime('%H:%M')} {row.email[:24]:26} "
              f"cleared={body.get('has_cleared_acquisition')} "
              f"ccv={body.get('ccv_status')} waitlist={body.get('waitlist_status')}")
        time.sleep(0.4)

    print("\n=== 被拦账号的当前状态 ===")
    for row in gate_rows[:3]:
        body = status_of(row)
        print(f"  {row.created_at.strftime('%H:%M')} {row.email[:24]:26} "
              f"cleared={body.get('has_cleared_acquisition')} "
              f"ccv={body.get('ccv_status')} waitlist={body.get('waitlist_status')}")
        time.sleep(0.4)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

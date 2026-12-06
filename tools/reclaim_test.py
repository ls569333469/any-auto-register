"""回收实验：对 ccv 已自愈的账号重跑 advance()，看能否拿到 VM。

若成功，历史被拦账号立即可回收 → 直接提升可用量，不需要等新注册窗口。
"""
import json
import sys
import time
from pathlib import Path

PROJECT = Path(r"D:/Axiangmu/Snow Auto Register")
sys.path.insert(0, str(PROJECT))

from sqlmodel import Session, select  # noqa: E402

from core.db import MuseAttempt, engine  # noqa: E402
from platforms.muse import app_storage, live_state  # noqa: E402

LIMIT = int(sys.argv[1]) if len(sys.argv) > 1 else 3


def main() -> int:
    from platforms.muse.advance import advance

    with Session(engine) as session:
        rows = [r for r in session.exec(select(MuseAttempt)).all() if r.created_at]
    rows.sort(key=lambda r: r.created_at, reverse=True)

    # 挑 ccv_required 且 cleared=True 的号
    candidates = []
    for row in rows:
        public = json.loads(row.public_json or "{}")
        snap = public.get("activation_snapshot") or {}
        if (str(snap.get("ccv_status") or "").lower() == "ccv_required"
                and snap.get("has_cleared_acquisition") is True
                and snap.get("has_provisioned_vm") is not True):
            candidates.append(row)
        if len(candidates) >= LIMIT:
            break

    print(f"候选（快照 ccv_required + cleared=True）: {len(candidates)} 个\n")

    for row in candidates:
        credentials = app_storage.recoverable_credentials(row) or {}
        token = credentials.get("abra_access_token") or ""
        public = json.loads(row.public_json or "{}")
        device_id = public.get("device_id") or row.device_id or ""
        headers = {"Accept": "application/json", "X-API-Version": "1.0.0",
                   "Authorization": "Bearer " + token, **(public.get("device_identity") or {})}

        before = live_state._call(headers, "/hatch/activation_statuses",
                                  f"?device_id={device_id}" if device_id else "") or {}
        print(f"{row.created_at.strftime('%H:%M')} {row.email[:26]}")
        print(f"   改前: ccv={before.get('ccv_status')} cleared={before.get('has_cleared_acquisition')} "
              f"waitlist={before.get('waitlist_status')} vm={before.get('has_provisioned_vm')}")

        try:
            result = advance(row.id)
            print(f"   advance 返回: {str(result)[:120]}")
        except Exception as exc:  # noqa: BLE001
            print(f"   advance 异常: {type(exc).__name__}: {str(exc)[:80]}")

        with Session(engine) as session2:
            fresh = session2.get(MuseAttempt, row.id)
            pub2 = json.loads(fresh.public_json or "{}")
            snap2 = pub2.get("activation_snapshot") or {}
        print(f"   改后: ccv={snap2.get('ccv_status')} vm={snap2.get('has_provisioned_vm')}")
        print()
        time.sleep(2)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

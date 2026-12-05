"""验证 accept_tos 修复效果：对比最近若干账号的 accept 字段与回读结果。"""
import json
import sys
from pathlib import Path

PROJECT = Path(r"D:/Axiangmu/Snow Auto Register")
sys.path.insert(0, str(PROJECT))

import requests  # noqa: E402
from sqlmodel import Session, select  # noqa: E402

from core.db import MuseAttempt, engine  # noqa: E402

API = "http://127.0.0.1:8000"
NO_PROXY = {"http": None, "https": None}


def main() -> int:
    with Session(engine) as session:
        rows = session.exec(select(MuseAttempt)).all()
    rows = sorted(rows, key=lambda r: r.created_at, reverse=True)[:4]

    for row in rows:
        public = json.loads(row.public_json or "{}")
        activation = public.get("activation") or {}
        task_id = getattr(row, "task_id", "")
        detail = {}
        if task_id:
            try:
                detail = requests.get(f"{API}/api/tasks/{task_id}", timeout=20,
                                      proxies=NO_PROXY).json()
            except Exception:  # noqa: BLE001
                detail = {}
        attempts = (detail.get("meta") or {}).get("muse_attempts") or []
        record = (attempts[0].get("activation") if attempts else None) or activation

        print("=" * 70)
        print(f"账号: {row.email}   创建: {row.created_at}")
        print(f"  used_fields      : {record.get('used_fields')}")
        print(f"  accepted(HTTP 2xx): {record.get('accepted')}")
        print(f"  after_accept     : {record.get('after_accept')}")
        print(f"  after_session    : { {k: v for k, v in (record.get('after_session') or {}).items() if k != 'status'} }")

        snapshot = public.get("activation_snapshot") or {}
        if snapshot:
            keys = ("waitlist_status", "waitlist_available", "has_cleared_acquisition",
                    "invite_code_entry_available", "has_hatch_access", "has_provisioned_vm",
                    "has_completed_hatch_activation", "is_nda_required", "requires_name",
                    "retos", "ccv_status", "age_verification_methods",
                    "is_vm_type_selection_required", "hatch_wearables_linked",
                    "is_in_geoblocked_region")
            print("  激活快照:")
            for key in keys:
                if key in snapshot:
                    print(f"    {key:32} = {snapshot[key]}")
            print(f"    (字段总数 {len(snapshot)})")
        else:
            print("  激活快照: 未记录（旧版本或未激活）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

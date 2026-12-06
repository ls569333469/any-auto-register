"""对已 has_provisioned_vm=true 的账号重新调 lease_vm，尝试补回 vm_ws_url / vm_auth_token。"""
import json
import sys
import time
from pathlib import Path

PROJECT = Path(r"D:/Axiangmu/Snow Auto Register")
sys.path.insert(0, str(PROJECT))

from sqlmodel import Session, select  # noqa: E402

from core.db import MuseAttempt, engine  # noqa: E402
from platforms.muse import app_storage, live_state  # noqa: E402
from platforms.muse.advance import _lease_payload, _persist_vms  # noqa: E402

LIMIT = int(sys.argv[1]) if len(sys.argv) > 1 else 3


def main() -> int:
    with Session(engine) as session:
        rows = [r for r in session.exec(select(MuseAttempt)).all() if r.created_at]
    rows.sort(key=lambda r: r.created_at, reverse=True)

    targets = []
    for row in rows:
        public = json.loads(row.public_json or "{}")
        snapshot = public.get("activation_snapshot") or {}
        if (snapshot.get("has_provisioned_vm") is True
                and not public.get("vm_list")):
            targets.append(row)
        if len(targets) >= LIMIT:
            break

    print(f"待补 VM 信息的账号: {len(targets)} 个\n")
    ok = 0
    for row in targets:
        credentials = app_storage.recoverable_credentials(row) or {}
        token = credentials.get("abra_access_token") or ""
        if not token:
            print(f"  {row.email[:26]:28} 无 token，跳过")
            continue
        public = json.loads(row.public_json or "{}")
        device_id = public.get("device_id") or row.device_id or ""
        headers = {"Accept": "application/json", "X-API-Version": "1.0.0",
                   "Authorization": "Bearer " + token,
                   **(public.get("device_identity") or {})}
        from platforms.muse.advance import _call as _adv_call

        code, body = _adv_call(headers, "POST", "/hatch/lease_vm",
                               _lease_payload(device_id))
        vms = body.get("vm_list") if isinstance(body, dict) else None
        keys = list(body.keys())[:6] if isinstance(body, dict) else []
        print(f"  {row.email[:26]:28} lease_vm → {code}  "
              f"vm_list={'有' if vms else '无'}  返回键={keys}")
        if vms:
            _persist_vms(row.id, vms)
            ok += 1
            first = vms[0] if isinstance(vms[0], dict) else {}
            print(f"      vm_ws_url={str(first.get('vm_ws_url'))[:60]}")
        time.sleep(1.5)

    print(f"\n成功补回 {ok} 个")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

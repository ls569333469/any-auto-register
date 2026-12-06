"""零成本探测实验：已有账号的 ccv_status 是否随全局窗口变化？

如果 ccv_required 的账号会变回 not_required，说明状态是动态的，
可以用「查已有账号」代替「投新号」来探测窗口 —— 零成本。
"""
import json
import sys
from pathlib import Path

PROJECT = Path(r"D:/Axiangmu/Snow Auto Register")
sys.path.insert(0, str(PROJECT))

import requests  # noqa: E402
from sqlmodel import Session, select  # noqa: E402

from core.db import MuseAttempt, engine  # noqa: E402
from platforms.muse import app_storage, live_state  # noqa: E402
from platforms.muse.module_endpoint import module_base_url  # noqa: E402

NO_PROXY = {"http": None, "https": None}


def main() -> int:
    with Session(engine) as session:
        rows = [r for r in session.exec(select(MuseAttempt)).all() if r.created_at]
    rows.sort(key=lambda r: r.created_at, reverse=True)

    # 挑最近的几个 ccv_required 账号
    targets = []
    for row in rows:
        public = json.loads(row.public_json or "{}")
        snap = public.get("activation_snapshot") or {}
        if str(snap.get("ccv_status") or "").lower() == "ccv_required":
            targets.append((row, snap))
        if len(targets) >= 4:
            break

    print(f"模块: {module_base_url()}")
    print(f"待查账号: {len(targets)} 个 ccv_required 的号\n")
    for row, snap in targets:
        credentials = app_storage.recoverable_credentials(row) or {}
        token = credentials.get("abra_access_token") or ""
        public = json.loads(row.public_json or "{}")
        device_id = public.get("device_id") or row.device_id or ""
        headers = {"Accept": "application/json", "X-API-Version": "1.0.0",
                   "Authorization": "Bearer " + token, **(public.get("device_identity") or {})}
        body = live_state._call(headers, "/hatch/activation_statuses",
                                f"?device_id={device_id}" if device_id else "")
        if not body:
            print(f"  {row.email[:26]:28} 读取失败")
            continue
        now_ccv = str(body.get("ccv_status") or "-")
        methods = body.get("age_verification_methods")
        print(f"  {row.email[:26]:28} 快照={snap.get('ccv_status')}  "
              f"当前={now_ccv}  methods={methods}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

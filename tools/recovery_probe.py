"""空置恢复探针：每隔 N 分钟单投 1 个，看 registrationBlocked 是否解除。

用法: python tools/recovery_probe.py <总分钟数> <间隔分钟>
"""
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

PROJECT = Path(r"D:/Axiangmu/Snow Auto Register")
sys.path.insert(0, str(PROJECT))

import requests  # noqa: E402
from sqlmodel import Session, select  # noqa: E402

from core.db import MuseAttempt, engine  # noqa: E402

API = "http://127.0.0.1:8000"
NO_PROXY = {"http": None, "https": None}


def probe_once() -> str:
    resp = requests.post(f"{API}/api/muse/batches",
                         json={"params": {"count": 1, "interval_seconds": 60,
                                          "muse_module_url": "http://127.0.0.1:18082"},
                               "autostart": True},
                         timeout=40, proxies=NO_PROXY)
    batch_id = resp.json()["id"]
    deadline = time.time() + 240
    while time.time() < deadline:
        time.sleep(20)
        info = requests.get(f"{API}/api/muse/batches/{batch_id}",
                            timeout=30, proxies=NO_PROXY).json()
        if info.get("state") in ("finished", "stopped", "failed"):
            break
    with Session(engine) as session:
        rows = [r for r in session.exec(select(MuseAttempt)).all() if r.created_at]
    rows.sort(key=lambda r: r.created_at, reverse=True)
    if not rows:
        return f"批次{batch_id} 无记录"
    row = rows[0]
    public = __import__("json").loads(row.public_json or "{}")
    snapshot = public.get("activation_snapshot") or {}
    return (f"批次{batch_id} code={public.get('result_code')} "
            f"ccv={snapshot.get('ccv_status')} vm={snapshot.get('has_provisioned_vm')}")


def main() -> int:
    total = int(sys.argv[1]) if len(sys.argv) > 1 else 120
    gap = int(sys.argv[2]) if len(sys.argv) > 2 else 30
    deadline = time.time() + total * 60
    print(f"恢复探针：每 {gap} 分钟投 1 个，共 {total} 分钟")
    while time.time() < deadline:
        stamp = datetime.now(timezone.utc).strftime("%H:%M")
        try:
            result = probe_once()
        except Exception as exc:  # noqa: BLE001
            result = f"异常 {type(exc).__name__}"
        print(f"[{stamp}Z] {result}", flush=True)
        if "created" in result.lower() and "ccv_required" not in result:
            print("→ 已解除限制！")
            break
        time.sleep(gap * 60)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

"""双设备并行长时间运行（不停跑），等窗口开启并记录产出。

用法: python tools/dual_run.py <小时数>
"""
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

PROJECT = Path(r"D:/Axiangmu/Snow Auto Register")
sys.path.insert(0, str(PROJECT))

import requests  # noqa: E402

API = "http://127.0.0.1:8000"
NO_PROXY = {"http": None, "https": None}
DEVICES = ("http://127.0.0.1:18081", "http://127.0.0.1:18082")


def create(module_url: str, count: int) -> int:
    resp = requests.post(f"{API}/api/muse/batches",
                         json={"params": {"count": count, "interval_seconds": 60,
                                          "muse_module_url": module_url},
                               "autostart": True},
                         timeout=40, proxies=NO_PROXY)
    resp.raise_for_status()
    return int(resp.json()["id"])


def snapshot(bid: int) -> dict:
    return requests.get(f"{API}/api/muse/batches/{bid}", timeout=30, proxies=NO_PROXY).json()


def main() -> int:
    hours = float(sys.argv[1]) if len(sys.argv) > 1 else 2.0
    per_device = int(hours * 60)   # 60 秒一单
    print(f"双设备并行 {hours} 小时（每台 {per_device} 单，60 秒间隔）")
    ids = {}
    for url in DEVICES:
        bid = create(url, per_device)
        ids[bid] = url
        print(f"  批次 #{bid} → {url}")
    print()

    deadline = time.time() + hours * 3600
    last_print = 0.0
    while time.time() < deadline:
        time.sleep(60)
        now = time.time()
        if now - last_print < 300:
            continue
        last_print = now
        stamp = datetime.now(timezone.utc).strftime("%H:%M")
        parts = []
        total_ok = total_gate = 0
        for bid, url in ids.items():
            try:
                data = snapshot(bid)
            except Exception:  # noqa: BLE001
                continue
            ok = int(data.get("success") or 0)
            gate = int(data.get("gated") or 0)
            total_ok += ok
            total_gate += gate
            parts.append(f"#{bid}[{url[-5:]}] 成功{ok} 命中{gate} {data.get('state')}")
        print(f"[{stamp}Z] " + " | ".join(parts) + f"  ‖ 合计 成功{total_ok} 命中{total_gate}")
    print("结束")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

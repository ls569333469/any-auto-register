"""启动两个批次，各绑定一台设备，验证多设备并行。"""
import sys
import time
from pathlib import Path

PROJECT = Path(r"D:/Axiangmu/Snow Auto Register")
sys.path.insert(0, str(PROJECT))

import requests  # noqa: E402

API = "http://127.0.0.1:8000"
NO_PROXY = {"http": None, "https": None}


def create(module_url: str, count: int) -> int:
    resp = requests.post(f"{API}/api/muse/batches",
                         json={"params": {"count": count, "interval_seconds": 60,
                                          "muse_module_url": module_url},
                               "autostart": True},
                         timeout=40, proxies=NO_PROXY)
    resp.raise_for_status()
    data = resp.json()
    print(f"  批次 #{data['id']}  设备={module_url}  目标={count}")
    return int(data["id"])


def main() -> int:
    print("创建两个批次（各绑定一台设备）：")
    a = create("http://127.0.0.1:18081", 4)
    b = create("http://127.0.0.1:18082", 4)

    print("\n等待 90 秒后查看状态…")
    time.sleep(90)
    for bid in (a, b):
        data = requests.get(f"{API}/api/muse/batches/{bid}", timeout=30, proxies=NO_PROXY).json()
        params = data.get("params") or {}
        print(f"  批次 #{bid}: state={data.get('state')} "
              f"成功{data.get('success')}/{params.get('count')} "
              f"命中{data.get('gated')} 失败{data.get('failed')} "
              f"设备={params.get('muse_module_url')}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

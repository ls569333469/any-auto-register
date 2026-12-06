"""确认后端使用的模块地址与两台设备可用性。"""
import sys
from pathlib import Path

PROJECT = Path(r"D:/Axiangmu/Snow Auto Register")
sys.path.insert(0, str(PROJECT))

import requests  # noqa: E402

from platforms.muse.module_endpoint import module_base_url  # noqa: E402

NO_PROXY = {"http": None, "https": None}


def main() -> int:
    print("当前模块地址:", module_base_url())
    for port in (18081, 18082):
        try:
            data = requests.get(f"http://127.0.0.1:{port}/device", timeout=10, proxies=NO_PROXY).json()
            device_id = str(data.get("device_id") or "")
            headers = data.get("headers") or {}
            print(f"  {port}: 可用  device_id={device_id[:22]}…  "
                  f"machine={str(headers.get('X-FB-Integrity-Machine-Id'))[:14]}…")
        except Exception as exc:  # noqa: BLE001
            print(f"  {port}: 不可用 ({type(exc).__name__})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

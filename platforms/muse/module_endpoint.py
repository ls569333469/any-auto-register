"""模块（设备内 LSPatch 注入的 HTTP 服务）地址解析。

多设备场景下，每台设备用不同的本地转发端口：
  adb -s 127.0.0.1:16512 forward tcp:18082 tcp:18081
然后设置 muse_module_url=http://127.0.0.1:18082 即可切到那台设备。
"""
from __future__ import annotations

import os

DEFAULT_MODULE_URL = "http://127.0.0.1:18081"


def module_base_url() -> str:
    env = os.environ.get("MUSE_MODULE_URL", "").strip()
    if env:
        return env.rstrip("/")
    try:
        from core.config_store import config_store

        value = str(config_store.get_all().get("muse_module_url") or "").strip()
        if value:
            return value.rstrip("/")
    except Exception:  # noqa: BLE001
        pass
    return DEFAULT_MODULE_URL

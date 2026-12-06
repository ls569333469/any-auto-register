"""模块（设备内 LSPatch 注入的 HTTP 服务）地址解析。

多设备场景下，每台设备用不同的本地转发端口：
  adb -s 127.0.0.1:16512 forward tcp:18082 tcp:18081
然后设置 muse_module_url=http://127.0.0.1:18082 即可切到那台设备。

**线程级覆盖**：同一个后端进程可以同时驱动多台设备 —— 每个任务在独立线程里
用 `use_module(url)` 声明自己要用哪台设备，互不干扰（不需要重启后端）。
"""
from __future__ import annotations

import os
import threading
from contextlib import contextmanager

DEFAULT_MODULE_URL = "http://127.0.0.1:18081"

# 线程局部覆盖：{thread_id: url}
_CTX = threading.local()


def current_override() -> str:
    return str(getattr(_CTX, "module_url", "") or "").strip()


@contextmanager
def use_module(url: str | None):
    """在本线程内临时指定模块地址（任务级设备绑定）。"""
    value = str(url or "").strip().rstrip("/")
    previous = current_override()
    if value:
        _CTX.module_url = value
    try:
        yield
    finally:
        _CTX.module_url = previous


def module_base_url() -> str:
    override = current_override()
    if override:
        return override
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

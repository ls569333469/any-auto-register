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
from urllib.parse import urlsplit

DEFAULT_MODULE_URL = "http://127.0.0.1:18081"

# 线程局部覆盖：{thread_id: url}
_CTX = threading.local()


def parse_module_endpoint(value):
    """现有模块只支持HTTP根端点；显式非法配置不能退回另一台设备。"""
    if not isinstance(value, str) or not value.strip():
        raise ValueError('Muse模块地址必须为明确的HTTP端点')
    text = value.strip()
    if any(character.isspace() or ord(character) < 32 for character in text):
        raise ValueError('Muse模块地址含非法字符')
    try:
        parts = urlsplit(text)
        host, port = parts.hostname, parts.port
        valid = (parts.scheme == 'http' and host and parts.username is None and parts.password is None
                 and parts.path in ('', '/') and not parts.query and not parts.fragment)
    except ValueError:
        valid = False
    if not valid:
        raise ValueError('Muse模块仅支持不含凭据、路径和查询参数的HTTP根端点')
    host = host.lower()
    if host == 'localhost':
        host = '127.0.0.1'
    port = 80 if port is None else port
    if not 1 <= port <= 65535:
        raise ValueError('Muse模块端口必须在1至65535之间')
    return host, port


def canonical_module_endpoint(value):
    host, port = parse_module_endpoint(value)
    return f'http://[{host}]:{port}' if ':' in host else f'http://{host}:{port}'


def resolve_task_endpoint(extra):
    """任务显式旧别名一致才接受；无显式值时读取一次全局来源。"""
    supplied = []
    for key in ('muse_module_url', 'muse_attest_provider_url'):
        value = extra.get(key)
        if value is not None and value != '':
            supplied.append(canonical_module_endpoint(value))
    if len(set(supplied)) > 1:
        raise ValueError('Muse模块地址与旧证明地址冲突，未选择默认节点')
    return supplied[0] if supplied else module_base_url()


def current_override() -> str:
    return str(getattr(_CTX, "module_url", "") or "").strip()


@contextmanager
def use_module(url: str | None):
    """在本线程内临时指定模块地址（任务级设备绑定）。"""
    value = canonical_module_endpoint(url) if url is not None and url != '' else ''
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
        return canonical_module_endpoint(env)
    from core.config_store import config_store
    value = config_store.get_all().get("muse_module_url")
    if value is not None and value != '':
        return canonical_module_endpoint(value)
    return DEFAULT_MODULE_URL

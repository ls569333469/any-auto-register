"""确保 Tigon 模块可用：MuMu 没开就自动拉起，App 没起就自动冷启。

为什么需要它
------------
tigon 是当前模块转发路径，但不保证免核验。它依赖三件事同时在线：
MuMu 实例、App 进程、adb forward。任何一件掉线，任务都会在预检处失败。
这个模块把这些恢复动作自动化，让「能正常运行」不依赖人工。

设计约束
--------
- 只做本机设备操作，不碰公共层、不新建配置源。
- 每一步都可跳过：已经健康就直接返回，不重复冷启（冷启会重置 Tigon 连接池状态）。
- 失败时给出可执行的具体原因，而不是笼统的「模块未就绪」。
"""
from __future__ import annotations

import os
import socket
import subprocess
import time
from pathlib import Path

DEFAULT_MUMU_DIR = Path(r"D:/软件目录/MuMuPlayer/nx_main")
TIGON_PORT = 18081
APP_PACKAGE = "com.facebook.aura"
APP_ACTIVITY = "com.facebook.aura/.main.AuraMainActivity"


def _cfg(name: str, default: str) -> str:
    return str(os.environ.get(name) or default)


def manager_path() -> Path:
    return Path(_cfg("MUSE_MUMU_MANAGER", str(DEFAULT_MUMU_DIR / "MuMuManager.exe")))


def adb_path() -> Path:
    return Path(_cfg("MUSE_MUMU_ADB", str(DEFAULT_MUMU_DIR / "adb.exe")))


def serial() -> str:
    return _cfg("MUSE_MUMU_SERIAL", "127.0.0.1:16416")


def instance_index() -> str:
    return _cfg("MUSE_MUMU_INSTANCE", "1")


def module_health(timeout: float = 3.0) -> bool:
    """模块 /health 是否可用。"""
    from .module_endpoint import module_base_url, parse_module_endpoint
    endpoint = module_base_url()
    host, port = parse_module_endpoint(endpoint)
    try:
        with socket.create_connection((host, port), timeout=timeout):
            pass
    except OSError:
        return False
    try:
        import json
        import urllib.request

        with urllib.request.urlopen(endpoint + '/health',
                                    timeout=timeout) as response:
            return bool(json.loads(response.read().decode() or "{}").get("ok"))
    except Exception:  # noqa: BLE001
        return False


def _run(cmd, timeout=90):
    return subprocess.run(cmd, capture_output=True, text=True, check=False,
                          timeout=timeout)


def _adb(*args, timeout=60):
    return _run([str(adb_path()), "-s", serial(), *args], timeout=timeout)


def _device_online() -> bool:
    out = _run([str(adb_path()), "devices"], timeout=30).stdout or ""
    for line in out.splitlines():
        if serial() in line and "device" in line and "offline" not in line:
            return True
    return False


def _forward_ready() -> bool:
    out = _adb("forward", "--list", timeout=30).stdout or ""
    return f"tcp:{TIGON_PORT}" in out


def ensure_ready(*, cold_start_app: bool = True, timeout: float = 180.0,
                 log=None) -> dict:
    """把 MuMu / App / forward / 模块 拉到可用状态。

    返回每步做了什么，便于任务日志如实记录。
    """
    actions: list[str] = []
    say = log or (lambda _message: None)
    deadline = time.time() + timeout

    if module_health():
        return {"ready": True, "actions": ["module_already_healthy"]}

    from .module_endpoint import module_base_url, DEFAULT_MODULE_URL
    if module_base_url() != DEFAULT_MODULE_URL:
        # 旧恢复器的实例号/ADB/转发固定为默认节点，不能拿它修复另一个目标。
        raise RuntimeError('指定Muse模块不可达，未启动或重连默认MuMu实例；请核对该节点映射')

    if not _device_online():
        say("Tigon 预检：MuMu 实例未在线，尝试启动")
        _run([str(manager_path()), "control", "-v", instance_index(), "launch"], timeout=120)
        actions.append("launch_instance")
        while time.time() < deadline:
            _run([str(adb_path()), "connect", serial()], timeout=30)
            if _device_online():
                break
            time.sleep(5)
        else:
            raise RuntimeError("MuMu 实例启动超时，请确认模拟器可正常启动")
        actions.append("adb_connected")
        time.sleep(15)  # 等系统服务就绪
    else:
        # 设备在线但可能是 offline 状态，重连一次
        _run([str(adb_path()), "disconnect", serial()], timeout=20)
        _run([str(adb_path()), "connect", serial()], timeout=30)
        actions.append("adb_reconnect")

    if cold_start_app:
        _adb("shell", f"am force-stop {APP_PACKAGE}", timeout=60)
        time.sleep(3)
        _adb("shell", f"am start -n {APP_ACTIVITY}", timeout=60)
        actions.append("cold_start_app")
        say("Tigon 预检：已冷启 App，等待模块就绪")
        time.sleep(20)
    else:
        _adb("shell", f"am start -n {APP_ACTIVITY}", timeout=60)
        actions.append("start_app")

    if not _forward_ready():
        _adb("forward", f"tcp:{TIGON_PORT}", f"tcp:{TIGON_PORT}", timeout=30)
        actions.append("adb_forward")

    while time.time() < deadline:
        if module_health():
            actions.append("module_healthy")
            return {"ready": True, "actions": actions}
        time.sleep(3)

    raise RuntimeError("App 已启动但模块仍不可用：请确认 LSPatch 模块安装正常、"
                       "App 内 xposed_init 生效（可查 logcat 关键字 LSPTEST）")

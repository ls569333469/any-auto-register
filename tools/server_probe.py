"""连上 .env 里配置的服务器，检测能否运行安卓运行时。

本机所有 TCP 走 Meta Tunnel，直连拿不到数据，因此统一经本地 HTTP 代理建立
CONNECT 隧道后再开 SSH。只做只读检测，不改动服务器任何配置。
"""
from __future__ import annotations

import socket
import sys
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT))

import paramiko  # noqa: E402

DEFAULT_PROXY = ("127.0.0.1", 7897)

CHECKS = [
    ("系统与内核", "uname -a"),
    ("发行版", "cat /etc/os-release 2>/dev/null | head -4"),
    ("CPU 虚拟化", "grep -m1 -oE 'vmx|svm' /proc/cpuinfo || echo none"),
    ("KVM 设备", "ls -l /dev/kvm 2>/dev/null || echo 'no /dev/kvm'"),
    ("binder 支持", "grep -c binder /proc/filesystems 2>/dev/null || echo 0"),
    ("binder 模块", "lsmod 2>/dev/null | grep -c binder || echo 0"),
    ("Docker", "docker --version 2>/dev/null || echo 'no docker'"),
    ("Docker 权限", "docker info --format '{{.ServerVersion}}' 2>/dev/null || echo 'no daemon'"),
    ("内存", "free -h | head -2"),
    ("磁盘", "df -h / | tail -1"),
    ("CPU 核数", "nproc"),
    ("架构", "uname -m"),
]


def _proxy_from(*urls):
    """从代理 URL 解析出 (host, port, auth_header)。

    本机所有 TCP 被 Meta Tunnel 接管，本地 7897 只回 200 但不转发，
    实测只有 Shifter 的 CONNECT 能真正建到 22 端口。
    """
    import base64
    from urllib.parse import urlparse

    for url in urls:
        if not url:
            continue
        parsed = urlparse(url)
        if not parsed.hostname or not parsed.port:
            continue
        header = ""
        if parsed.username:
            token = base64.b64encode(
                f"{parsed.username}:{parsed.password or ''}".encode()).decode()
            header = f"Proxy-Authorization: Basic {token}\r\n"
        return (parsed.hostname, parsed.port, header)
    return None


def connect_via_proxy(proxy, target_host, target_port, timeout=12):
    host, port, auth_header = proxy
    sock = socket.create_connection((host, port), timeout=timeout)
    sock.settimeout(timeout)
    target = f"{target_host}:{target_port}"
    request = (f"CONNECT {target} HTTP/1.1\r\nHost: {target}\r\n"
               f"{auth_header}\r\n")
    sock.sendall(request.encode())
    response = sock.recv(200)
    if b"200" not in response.split(b"\r\n", 1)[0]:
        raise RuntimeError(f"代理拒绝 CONNECT: {response[:80]!r}")
    return sock


def main() -> int:
    from core.config_store import config_store

    config = config_store.get_all()
    host = (config.get("server_host") or "").strip()
    user = (config.get("server_user") or "root").strip()
    password = config.get("server_password") or ""
    port = int((config.get("server_ssh_port") or "22").strip())
    if not host or not password:
        print("服务器信息未填完整（server_host / server_password）")
        return 2

    proxy = _proxy_from(config.get("server_ssh_proxy"), config.get("shifter_proxy_url"))
    if proxy is None:
        print("没有可用代理：本机直连无法建立 SSH 隧道")
        return 3

    print(f"经代理 {proxy[0]}:{proxy[1]} 连接 {user}@{host}:{port} …", flush=True)
    sock = connect_via_proxy(proxy, host, port)
    transport = paramiko.Transport(sock)
    transport.start_client(timeout=20)
    transport.auth_password(user, password)
    print("认证成功\n", flush=True)

    channel = transport.open_session()
    for label, command in CHECKS:
        channel.close()
        channel = transport.open_session()
        channel.exec_command(command)
        output = ""
        for stream in (channel.makefile("rb"),):
            output += stream.read().decode("utf-8", "ignore")
        output = output.strip()
        print(f"=== {label} ===")
        for line in output.splitlines()[:6]:
            print("   ", line)
        print(flush=True)

    transport.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

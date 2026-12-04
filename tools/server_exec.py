"""在 .env 配置的服务器上执行命令（经 Shifter CONNECT 隧道）。

用法： python tools/server_exec.py "命令1" "命令2" ...
"""
import base64
import socket
import sys
import time
from pathlib import Path
from urllib.parse import urlparse

PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT))

import paramiko  # noqa: E402

from core.config_store import config_store  # noqa: E402


def connect(config, attempts=4):
    """经 Shifter 隧道连接服务器；Shifter 握手偶发抖动，这里重试。"""
    last_error = None
    for attempt in range(1, attempts + 1):
        try:
            proxy = urlparse(config["shifter_proxy_url"])
            token = base64.b64encode(
                f"{proxy.username}:{proxy.password}".encode()).decode()
            sock = socket.create_connection((proxy.hostname, proxy.port), timeout=15)
            sock.settimeout(15)
            target = f"{config['server_host']}:{config['server_ssh_port']}"
            sock.sendall((f"CONNECT {target} HTTP/1.1\r\nHost: {target}\r\n"
                          f"Proxy-Authorization: Basic {token}\r\n\r\n").encode())
            sock.recv(200)
            transport = paramiko.Transport(sock)
            transport.start_client(timeout=25)
            transport.auth_password(config["server_user"], config["server_password"])
            return transport
        except Exception as exc:  # noqa: BLE001
            last_error = exc
            if attempt < attempts:
                print(f"[连接重试 {attempt}/{attempts}] {type(exc).__name__}", flush=True)
                time.sleep(6)
    raise last_error


def run(transport, command, timeout=180):
    channel = transport.open_session()
    channel.settimeout(timeout)
    channel.exec_command(command)
    out = channel.makefile("rb").read().decode("utf-8", "ignore")
    err = channel.makefile_stderr("rb").read().decode("utf-8", "ignore")
    code = channel.recv_exit_status()
    return code, out.strip(), err.strip()


def main() -> int:
    config = config_store.get_all()
    transport = connect(config)
    commands = sys.argv[1:]
    for command in commands:
        print(f"\n=== $ {command} ===", flush=True)
        code, out, err = run(transport, command)
        if out:
            print(out[:1200])
        if err:
            print("[stderr]", err[:600])
        print(f"[exit {code}]")
    transport.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

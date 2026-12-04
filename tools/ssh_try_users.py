"""在多个用户名下测试密码认证，定位是用户名还是密码的问题。"""
import base64
import socket
import sys
from pathlib import Path
from urllib.parse import urlparse

PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT))

import paramiko  # noqa: E402

from core.config_store import config_store  # noqa: E402


def tunnel(host, port):
    config = config_store.get_all()
    proxy = urlparse(config["shifter_proxy_url"])
    token = base64.b64encode(f"{proxy.username}:{proxy.password}".encode()).decode()
    sock = socket.create_connection((proxy.hostname, proxy.port), timeout=12)
    sock.settimeout(12)
    target = f"{host}:{port}"
    sock.sendall((f"CONNECT {target} HTTP/1.1\r\nHost: {target}\r\n"
                  f"Proxy-Authorization: Basic {token}\r\n\r\n").encode())
    sock.recv(200)
    return sock


def main() -> int:
    config = config_store.get_all()
    host = config["server_host"]
    port = int(config["server_ssh_port"])
    password = config["server_password"]
    users = [config["server_user"], "root", "ubuntu", "admin"]

    for user in users:
        sock = tunnel(host, port)
        transport = paramiko.Transport(sock)
        try:
            transport.start_client(timeout=20)
        except Exception as exc:  # noqa: BLE001
            print(f"{user:16} 握手失败: {type(exc).__name__}")
            transport.close()
            continue
        try:
            transport.auth_password(user, password)
            print(f"{user:16} ✅ 认证成功")
            channel = transport.open_session()
            channel.exec_command("id && uname -a")
            print("   ", channel.makefile("rb").read().decode("utf-8", "ignore").strip()[:200])
            transport.close()
            return 0
        except paramiko.BadAuthenticationType as exc:
            print(f"{user:16} 类型被拒: {exc.allowed_types}")
        except paramiko.AuthenticationException:
            print(f"{user:16} ❌ 密码被拒")
        except Exception as exc:  # noqa: BLE001
            print(f"{user:16} 异常: {type(exc).__name__} {str(exc)[:80]}")
        transport.close()
    return 1


if __name__ == "__main__":
    raise SystemExit(main())

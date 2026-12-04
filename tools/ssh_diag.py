"""诊断 SSH 认证失败原因：打印服务器返回的认证交互细节。"""
import base64
import socket
import sys
from pathlib import Path
from urllib.parse import urlparse

PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT))

import paramiko  # noqa: E402

from core.config_store import config_store  # noqa: E402


def tunnel():
    config = config_store.get_all()
    proxy = urlparse(config["shifter_proxy_url"])
    token = base64.b64encode(
        f"{proxy.username}:{proxy.password}".encode()).decode()
    host = config["server_host"]
    port = int(config["server_ssh_port"])
    sock = socket.create_connection((proxy.hostname, proxy.port), timeout=12)
    sock.settimeout(12)
    target = f"{host}:{port}"
    sock.sendall((f"CONNECT {target} HTTP/1.1\r\nHost: {target}\r\n"
                  f"Proxy-Authorization: Basic {token}\r\n\r\n").encode())
    sock.recv(200)
    return sock, config


def main() -> int:
    sock, config = tunnel()
    transport = paramiko.Transport(sock)
    transport.start_client(timeout=20)
    print("远端:", transport.remote_version)
    print("本端:", transport.local_version)

    attempts = [
        ("password(root)", lambda: transport.auth_password("root", config["server_password"])),
    ]
    for label, action in attempts:
        try:
            action()
            print(label, "-> 成功")
            break
        except paramiko.BadAuthenticationType as exc:
            print(label, "-> 类型被拒，可用:", exc.allowed_types)
        except paramiko.AuthenticationException as exc:
            print(label, "-> 认证失败:", type(exc).__name__, str(exc)[:160] or "（无附加信息）")
        except Exception as exc:  # noqa: BLE001
            print(label, "-> 异常:", type(exc).__name__, str(exc)[:160])

    # 再试 keyboard-interactive，判断是否要求二次验证
    try:
        def handler(title, instructions, prompts, echo):
            print("  键盘交互:", title, instructions, prompts)
            return [config["server_password"] for _ in prompts]
        transport.auth_interactive("root", handler)
        print("keyboard-interactive -> 成功")
    except Exception as exc:  # noqa: BLE001
        print("keyboard-interactive -> 失败:", type(exc).__name__, str(exc)[:120])

    transport.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

"""检查 Shifter 隧道到服务器 22 端口是否正常（区分代理问题与服务器问题）。"""
import base64
import socket
import sys
from pathlib import Path
from urllib.parse import urlparse

PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT))

from core.config_store import config_store  # noqa: E402


def probe(proxy, target, timeout=12):
    sock = socket.create_connection((proxy.hostname, proxy.port), timeout=timeout)
    sock.settimeout(timeout)
    token = base64.b64encode(f"{proxy.username}:{proxy.password}".encode()).decode()
    sock.sendall((f"CONNECT {target} HTTP/1.1\r\nHost: {target}\r\n"
                  f"Proxy-Authorization: Basic {token}\r\n\r\n").encode())
    head = sock.recv(200)
    status = head.split(b"\r\n", 1)[0].decode("latin-1")
    try:
        data = sock.recv(160)
        payload = repr(data[:60])
    except Exception as exc:  # noqa: BLE001
        payload = f"no-data({type(exc).__name__})"
    sock.close()
    return status, payload


def main() -> int:
    config = config_store.get_all()
    proxy = urlparse(config["shifter_proxy_url"])
    targets = [
        (f"{config['server_host']}:{config['server_ssh_port']}", "目标服务器"),
        ("github.com:22", "对照组"),
        ("api.ipify.org:443", "对照HTTPS"),
    ]
    for target, label in targets:
        try:
            status, payload = probe(proxy, target)
            print(f"{label:10} {target:26} {status[:34]:36} {payload}")
        except Exception as exc:  # noqa: BLE001
            print(f"{label:10} {target:26} 失败 {type(exc).__name__}: {str(exc)[:60]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

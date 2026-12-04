"""多次重试：判断服务器 22 端口不可达是代理抖动还是服务器故障。"""
import base64
import socket
import sys
import time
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
    head = sock.recv(300)
    status = head.split(b"\r\n", 1)[0].decode("latin-1")
    try:
        data = sock.recv(160)
        payload = data[:40].decode("latin-1", "ignore")
    except Exception:  # noqa: BLE001
        payload = "(no-data)"
    sock.close()
    return status, payload


def main() -> int:
    config = config_store.get_all()
    proxy = urlparse(config["shifter_proxy_url"])
    target = f"{config['server_host']}:{config['server_ssh_port']}"
    for attempt in range(6):
        try:
            status, payload = probe(proxy, target)
            print(f"{attempt+1}. {target} -> {status[:36]} | {payload}")
            if "200" in status and "SSH" in payload:
                print("结果: 服务器正常")
                return 0
        except Exception as exc:  # noqa: BLE001
            print(f"{attempt+1}. 失败 {type(exc).__name__}: {str(exc)[:50]}")
        time.sleep(8)
    print("结果: 6 次均不可达")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())

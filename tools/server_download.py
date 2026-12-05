"""下载服务器上的文件到本机（经 Shifter 隧道）。"""
import base64
import socket
import sys
from pathlib import Path
from urllib.parse import urlparse

PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT))

import paramiko  # noqa: E402

from core.config_store import config_store  # noqa: E402


def main() -> int:
    if len(sys.argv) < 3:
        print("用法: python tools/server_download.py <远端路径> <本地路径>")
        return 2
    remote, local = sys.argv[1], sys.argv[2]
    config = config_store.get_all()
    proxy = urlparse(config["shifter_proxy_url"])
    token = base64.b64encode(f"{proxy.username}:{proxy.password}".encode()).decode()
    sock = socket.create_connection((proxy.hostname, proxy.port), timeout=20)
    sock.settimeout(20)
    target = f"{config['server_host']}:{config['server_ssh_port']}"
    sock.sendall((f"CONNECT {target} HTTP/1.1\r\nHost: {target}\r\n"
                  f"Proxy-Authorization: Basic {token}\r\n\r\n").encode())
    sock.recv(200)
    transport = paramiko.Transport(sock)
    transport.start_client(timeout=30)
    transport.auth_password(config["server_user"], config["server_password"])
    sftp = paramiko.SFTPClient.from_transport(transport)
    sftp.get(remote, local)
    print("已下载:", remote, "->", local, "大小:", Path(local).stat().st_size)
    sftp.close()
    transport.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

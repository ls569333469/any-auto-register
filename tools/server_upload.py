"""经 Shifter 隧道把本地文件上传到服务器（SFTP）。"""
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
        print("用法: python tools/server_upload.py <本地文件> <远端路径>")
        return 2
    local = Path(sys.argv[1])
    remote = sys.argv[2]
    if not local.is_file():
        print("本地文件不存在:", local)
        return 2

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

    size_mb = local.stat().st_size / 1024 / 1024
    print(f"上传 {local.name} ({size_mb:.1f} MB) -> {remote} …", flush=True)
    # 文本脚本必须用 LF：CRLF 会让远端 sh 报 "set: Illegal option -"
    payload_path = local
    if local.suffix.lower() in (".sh", ".py", ".conf", ".service"):
        raw = local.read_bytes()
        if b"\r\n" in raw:
            payload_path = local.with_suffix(local.suffix + ".lf")
            payload_path.write_bytes(raw.replace(b"\r\n", b"\n"))
            print("  已转为 LF 行尾")
    sftp.put(str(payload_path), remote)
    if payload_path is not local:
        payload_path.unlink(missing_ok=True)
    print("上传完成")
    print("远端大小:", sftp.stat(remote).st_size)
    sftp.close()
    transport.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

# -*- coding: utf-8 -*-
"""独立运行设备出口转发（调试用）。

生产路径由后端进程在 lifespan 里托管（`core.shifter_forwarder.start_daemon`），
本脚本只用于脱离后端单独排障。
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from core.shifter_forwarder import _serve, _log, LISTEN_HOST, LISTEN_PORT, UPSTREAM_HOST, UPSTREAM_PORT
import socket


def main() -> int:
    server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    server.bind((LISTEN_HOST, LISTEN_PORT))
    server.listen(128)
    _log(f"监听 {LISTEN_HOST}:{LISTEN_PORT} → 上游 {UPSTREAM_HOST}:{UPSTREAM_PORT}")
    _log(f"设备侧请设置全局代理 10.0.2.2:{LISTEN_PORT}")
    try:
        _serve(server)
    except KeyboardInterrupt:
        _log("退出")
    finally:
        server.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

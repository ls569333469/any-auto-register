# -*- coding: utf-8 -*-
"""设备出口转发代理（进程内托管）。

背景：MuMu 内的 App 请求要经 Shifter 出去，需要在宿主机上有一个带认证的转发器，
设备侧把 `http_proxy` 指向 `10.0.2.2:18900`。

早期的做法是单独跑一个脚本进程，但它会**静默死亡**——进程一死，MuMu 就彻底断网，
而外部看不出原因（表现为任务预检的 SSL／ProxyError）。因此改为：

- 由后端进程在 lifespan 里启动守护线程（`start_daemon`）
- 线程内 `accept` 循环异常时自动重启，不会静默退出
- 后端活着，转发就在；不依赖任何外部脚本

粘性会话：每账号一个 sid，写入 `outputs/shifter-session.txt`，
上游用户名变成 `<BASE_USER>-sid-<sid>`，同一 sid 固定同一出口 IP（实测）。
"""
from __future__ import annotations

import base64
import selectors
import socket
import threading
import time
from pathlib import Path

LISTEN_HOST = "127.0.0.1"
LISTEN_PORT = 18900
#: 上游地址由配置或环境提供，**不在源码里写死凭证**。
#: 优先读环境变量 SHIFTER_FORWARD_UPSTREAM（形如 http://user:pass@host:port），
#: 否则读配置项 shifter_proxy_url。读不到就不启动，不内置任何默认凭证。
UPSTREAM_ENV = "SHIFTER_FORWARD_UPSTREAM"
#: 粘性会话标识文件（相对仓库根目录）
SID_FILE = Path("outputs/shifter-session.txt")

_LOCK = threading.Lock()
_STATE = {"thread": None, "server": None, "restarts": 0, "connections": 0}


def _load_upstream() -> tuple[str, int, str, str]:
    """返回 (host, port, base_user, password)；读不到返回空值，由调用方拒绝启动。"""
    import os
    from urllib.parse import unquote, urlsplit

    raw = os.environ.get(UPSTREAM_ENV, "").strip()
    if not raw:
        try:
            from core.config_store import config_store
            raw = str((config_store.get_all() or {}).get("shifter_proxy_url") or "").strip()
        except Exception:  # noqa: BLE001
            raw = ""
    if not raw:
        return "", 0, "", ""
    parts = urlsplit(raw if "://" in raw else "http://" + raw)
    host = parts.hostname or ""
    port = parts.port or 443
    user = unquote(parts.username or "")
    password = unquote(parts.password or "")
    return host, int(port), user, password


def current_auth() -> tuple[str, str]:
    """每次新连接都重读 sid，便于按账号切换而不重启代理。"""
    _, _, base_user, password = _load_upstream()
    user = base_user
    if user:
        try:
            if SID_FILE.exists():
                # PowerShell 的 UTF8 会带 BOM，必须用 utf-8-sig 剥掉
                sid = SID_FILE.read_text(encoding="utf-8-sig").strip()
                if sid and all(c.isalnum() or c in "-_" for c in sid):
                    user = f"{base_user}-sid-{sid}"
        except OSError:
            pass
    token = base64.b64encode(f"{user}:{password}".encode()).decode() if user else ""
    return token, user


def _log(message: str) -> None:
    print(f"[SHIFTER-FWD {time.strftime('%H:%M:%S')}] {message}", flush=True)


def _relay(a: socket.socket, b: socket.socket) -> None:
    """双向搬运，任一方向结束即收尾。"""
    sel = selectors.DefaultSelector()
    sel.register(a, selectors.EVENT_READ)
    sel.register(b, selectors.EVENT_READ)
    try:
        while True:
            events = sel.select(timeout=300)
            if not events:
                break
            stop = False
            for key, _ in events:
                try:
                    data = key.fileobj.recv(65536)
                except OSError:
                    stop = True
                    break
                if not data:
                    stop = True
                    break
                other = b if key.fileobj is a else a
                try:
                    other.sendall(data)
                except OSError:
                    stop = True
                    break
            if stop:
                break
    finally:
        sel.close()


def _read_head(conn: socket.socket, limit: int = 65536):
    buffer = b""
    while b"\r\n\r\n" not in buffer:
        chunk = conn.recv(4096)
        if not chunk:
            return None, b""
        buffer += chunk
        if len(buffer) > limit:
            return None, b""
    head, _, rest = buffer.partition(b"\r\n\r\n")
    return head, rest


def handle(conn: socket.socket) -> None:
    upstream = None
    try:
        head, rest = _read_head(conn)
        if head is None:
            return
        lines = head.split(b"\r\n")
        try:
            method, target, _ = lines[0].split(b" ", 2)
        except ValueError:
            return
        method_text = method.decode("latin-1").upper()
        target_text = target.decode("latin-1")
        auth, user = current_auth()
        host, port, _, _ = _load_upstream()
        if not host:
            _log("未配置上游（shifter_proxy_url 为空），拒绝转发")
            try:
                conn.sendall(b"HTTP/1.1 502 Bad Gateway\r\n\r\n")
            except OSError:
                pass
            return
        upstream = socket.create_connection((host, port), timeout=20)
        if method_text == "CONNECT":
            upstream.sendall(
                (f"CONNECT {target_text} HTTP/1.1\r\nHost: {target_text}\r\n"
                 f"Proxy-Authorization: Basic {auth}\r\n\r\n").encode()
            )
            reply = b""
            while b"\r\n\r\n" not in reply:
                chunk = upstream.recv(4096)
                if not chunk:
                    break
                reply += chunk
            status_line = reply.split(b"\r\n")[0] if reply else b""
            if b" 200" not in status_line:
                _log(f"CONNECT {target_text} -> 上游拒绝 {status_line.decode('latin-1', 'replace')}")
                try:
                    conn.sendall(b"HTTP/1.1 502 Bad Gateway\r\n\r\n")
                except OSError:
                    pass
                return
            _STATE["connections"] += 1
            _log(f"CONNECT {target_text} -> 已通过 Shifter [{user}]")
            conn.sendall(b"HTTP/1.1 200 Connection established\r\n\r\n")
            if rest:
                upstream.sendall(rest)
        else:
            kept = [line for line in lines[1:]
                    if not line.lower().startswith(b"proxy-authorization:")]
            rebuilt = lines[0] + (b"\r\n" + b"\r\n".join(kept) if kept else b"") + b"\r\n"
            request = rebuilt + f"Proxy-Authorization: Basic {auth}\r\n\r\n".encode()
            upstream.sendall(request + rest)
            _STATE["connections"] += 1
            _log(f"{method_text} {target_text[:70]} -> 已通过 Shifter [{user}]")
        _relay(conn, upstream)
    except Exception as exc:  # noqa: BLE001
        _log(f"处理失败: {type(exc).__name__}: {exc}")
    finally:
        for sock in (upstream, conn):
            try:
                if sock is not None:
                    sock.close()
            except OSError:
                pass


def _serve(server: socket.socket) -> None:
    """accept 循环；单个连接的问题不影响整体。"""
    while True:
        try:
            conn, _ = server.accept()
        except OSError as exc:
            _log(f"accept 失败: {exc}")
            time.sleep(0.5)
            continue
        threading.Thread(target=handle, args=(conn,), daemon=True).start()


def _supervise() -> None:
    """监听器异常退出后自动重建，避免静默死亡（MuMu 会因此断网）。"""
    while True:
        server = None
        try:
            server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            server.bind((LISTEN_HOST, LISTEN_PORT))
            server.listen(128)
            _STATE["server"] = server
            _log(f"监听 {LISTEN_HOST}:{LISTEN_PORT} → 上游由配置提供")
            _serve(server)
        except OSError as exc:
            # 端口被占：可能已有一个实例在跑，不视为致命
            _log(f"监听失败（端口 {LISTEN_PORT} 可能已被占用）: {exc}")
            return
        except Exception as exc:  # noqa: BLE001
            _STATE["restarts"] += 1
            _log(f"监听器异常退出，1 秒后重建: {type(exc).__name__}: {exc}")
            time.sleep(1.0)
        finally:
            try:
                if server is not None:
                    server.close()
            except OSError:
                pass


def start_daemon(port: int | None = None) -> bool:
    """幂等启动守护线程。已在运行返回 False。"""
    global LISTEN_PORT
    with _LOCK:
        thread = _STATE.get("thread")
        if thread is not None and thread.is_alive():
            return False
        if port:
            LISTEN_PORT = int(port)
        thread = threading.Thread(target=_supervise, name="shifter_forwarder", daemon=True)
        _STATE["thread"] = thread
        thread.start()
        return True


def is_running() -> bool:
    thread = _STATE.get("thread")
    return bool(thread is not None and thread.is_alive())


def stats() -> dict:
    return {"running": is_running(), "restarts": _STATE["restarts"],
            "connections": _STATE["connections"], "port": LISTEN_PORT}

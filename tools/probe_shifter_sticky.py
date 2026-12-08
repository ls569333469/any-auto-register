# -*- coding: utf-8 -*-
"""探测 Shifter 是否支持粘性会话（固定出口 IP）。

常见实现：用户名后缀 -session-<id> / -sid-<id> / -sticky-<id>，同后缀复用同一出口。
逐个试，判定标准：同后缀连续 3 次请求 IP 是否一致。
"""
import base64
import socket
import sys
import time

UPSTREAM_HOST = "syd.p.shifter.io"
UPSTREAM_PORT = 443
BASE_USER = "customer-ls569333469-country-jp"
PASSWORD = "UFOCPR9"
TEST_URL = b"ifconfig.me:80"

VARIANTS = [
    ("基线（无后缀）", BASE_USER),
    ("-session-", f"{BASE_USER}-session-abc123"),
    ("-sid-", f"{BASE_USER}-sid-abc123"),
    ("-sticky-", f"{BASE_USER}-sticky-abc123"),
    ("-sessid-", f"{BASE_USER}-sessid-abc123"),
]


def fetch_via(user, timeout=20):
    """用给定用户名经 Shifter 取一次出口 IP。"""
    auth = base64.b64encode(f"{user}:{PASSWORD}".encode()).decode()
    try:
        up = socket.create_connection((UPSTREAM_HOST, UPSTREAM_PORT), timeout=timeout)
    except OSError as exc:
        return f"连接失败 {exc}"
    try:
        up.sendall((f"CONNECT {TEST_URL.decode()} HTTP/1.1\r\n"
                    f"Host: {TEST_URL.decode()}\r\n"
                    f"Proxy-Authorization: Basic {auth}\r\n\r\n").encode())
        reply = b""
        while b"\r\n\r\n" not in reply:
            chunk = up.recv(4096)
            if not chunk:
                break
            reply += chunk
        first = reply.split(b"\r\n")[0].decode("latin-1", "replace")
        if " 200" not in first:
            return f"拒绝: {first}"
        up.sendall(b"GET /ip HTTP/1.1\r\nHost: ifconfig.me\r\nConnection: close\r\nUser-Agent: curl/8\r\n\r\n")
        data = b""
        while True:
            chunk = up.recv(4096)
            if not chunk:
                break
            data += chunk
            if len(data) > 4000:
                break
        text = data.decode("latin-1", "replace")
        body = text.split("\r\n\r\n", 1)[1] if "\r\n\r\n" in text else text
        return body.strip().splitlines()[-1][:40] if body.strip() else "(空)"
    finally:
        try:
            up.close()
        except OSError:
            pass


print("=" * 72)
print("逐种写法测试：同后缀连发 3 次，看 IP 是否固定")
print("=" * 72)
for label, user in VARIANTS:
    ips = []
    for _ in range(3):
        ips.append(fetch_via(user))
        time.sleep(0.8)
    unique = len(set(ips))
    verdict = "✅ 粘性" if unique == 1 and not ips[0].startswith(("连接失败", "拒绝")) else "❌ 不粘"
    print(f"  {label:14} {verdict}   3 次: {ips}")
    if verdict.startswith("✅"):
        print(f"    → 可用写法: 用户名 = {user}")
print()
print("说明：若全部不粘，则 Shifter 无法保证「整段注册固定一个 IP」。")

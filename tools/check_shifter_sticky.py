# -*- coding: utf-8 -*-
"""测 Shifter 出口是否粘性：连续多次请求是否固定同一个 IP。

结论直接决定「设备走 Shifter」能不能满足「整个注册不跳 IP」。
"""
import sys
import time

import requests

PROXY = {"http": "http://127.0.0.1:18900", "https": "http://127.0.0.1:18900"}
ECHO = "http://ifconfig.me/ip"


def one(label):
    try:
        r = requests.get(ECHO, proxies=PROXY, timeout=25)
        ip = (r.text or "").strip()
    except Exception as exc:
        ip = f"ERR {type(exc).__name__}"
    print(f"  {label}: {ip}")
    return ip


print("=" * 70)
print("A) 走本地转发（每次新建连接）")
print("=" * 70)
seen = []
for i in range(6):
    seen.append(one(f"第 {i + 1} 次"))
    time.sleep(1)

print()
print(f"  不同 IP 数量: {len(set(x for x in seen if not x.startswith('ERR')))} / {len(seen)}")
print(f"  是否粘性: {'✅ 固定同一 IP' if len(set(seen)) == 1 else '❌ 每次都可能不同（非粘性）'}")

print()
print("=" * 70)
print("B) 对照：同一请求内多次访问（复用会话）")
print("=" * 70)
s = requests.Session()
s.proxies = PROXY
inner = []
for i in range(4):
    try:
        inner.append(s.get(ECHO, timeout=25).text.strip())
    except Exception as exc:
        inner.append(f"ERR {type(exc).__name__}")
print(f"  {inner}")
print(f"  会话内是否粘性: {'✅ 是' if len(set(inner)) == 1 else '❌ 否'}")

print()
print("=" * 70)
print("C) 直连对照（不走代理）")
print("=" * 70)
for i in range(2):
    try:
        print(f"  第 {i + 1} 次: {requests.get(ECHO, timeout=20).text.strip()}")
    except Exception as exc:
        print(f"  第 {i + 1} 次: ERR {type(exc).__name__}")

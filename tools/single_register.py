# -*- coding: utf-8 -*-
"""单账号 Muse 注册：提交 1 个任务并跟踪，最多 2 个（按用户限制）。

隔离变量：muse_activate=0（不动激活/VM 链路），muse_auto_terms=1。
资料为记录在案的测试值，非自动生成（后端拒绝 auto_profile）。
"""
import json
import sys
import time

import requests

BASE = "http://127.0.0.1:8000"
PROFILE = {
    "muse_first_name": "Ethan",
    "muse_last_name": "Whitaker",
    "muse_birthdate": "1992-06-15",
    # validate_profile 要求 muse_accept_terms 严格为 True（不是 1，也不是 muse_auto_terms）
    "muse_accept_terms": True,
    "muse_auto_terms": 1,
    "muse_activate": 0,
    "muse_set_assistant_name": 0,
    "muse_send_region": 0,
    "muse_auto_profile": 0,
    # 本次新增：允许用本机软件证明应答 attestation_request（默认关）
    "muse_attest_software": 1,
    # 本次新增：把请求/响应原文写到 outputs/muse-debug-raw/，便于查看服务端到底回了什么
    "muse_debug_raw_capture": 1,
}

COUNT = int(sys.argv[1]) if len(sys.argv) > 1 else 1
assert 1 <= COUNT <= 2, "按用户限制，单次最多 2 个"

payload = {
    "platform": "muse",
    "count": COUNT,
    "concurrency": 1,
    "executor_type": "protocol",
    # Muse App 首版只接受 数量1 / 并发1 / 重试0
    "register_retry_times": 0,
    # Python 侧也走同一个本地转发，确保探测 IP = 设备实际注册 IP（同一个 sid）
    "proxy": "http://127.0.0.1:18900",
    "extra": dict(PROFILE),
}

print("=" * 74)
print("提交注册任务")
print("=" * 74)
print(f"  平台 muse，count={COUNT}，concurrency=1，executor=protocol")
print(f"  资料: {PROFILE['muse_first_name']} {PROFILE['muse_last_name']} / {PROFILE['muse_birthdate']}")
print(f"  激活: 关闭（隔离注册环节）")

try:
    resp = requests.post(f"{BASE}/api/tasks/register", json=payload, timeout=60)
except Exception as exc:
    print(f"  请求失败: {type(exc).__name__}: {exc}")
    raise SystemExit(1)

print(f"  HTTP {resp.status_code}")
body = None
try:
    body = resp.json()
except Exception:
    pass
print(f"  响应: {json.dumps(body, ensure_ascii=False)[:600] if body is not None else resp.text[:600]}")

if resp.status_code >= 400:
    raise SystemExit(2)

task_ids = []
if isinstance(body, dict):
    for key in ("task_ids", "tasks", "ids"):
        if isinstance(body.get(key), list):
            task_ids = [t if isinstance(t, str) else t.get("task_id") for t in body[key]]
            break
    if not task_ids and body.get("task_id"):
        task_ids = [body["task_id"]]
print(f"  任务ID: {task_ids}")
if not task_ids:
    raise SystemExit(3)

print()
print("=" * 74)
print("跟踪任务（最长 9 分钟）")
print("=" * 74)
deadline = time.time() + 540
last = {}
while time.time() < deadline:
    alive = False
    for tid in task_ids:
        try:
            r = requests.get(f"{BASE}/api/tasks/{tid}", timeout=20)
            d = r.json() if r.status_code == 200 else {"status": f"http{r.status_code}"}
        except Exception as exc:
            d = {"status": f"err:{type(exc).__name__}"}
        status = str(d.get("status") or d.get("state") or "")
        if status.upper() not in ("SUCCESS", "FAILED", "STOPPED", "CANCELLED", "COMPLETED"):
            alive = True
        if last.get(tid) != status:
            print(f"  [{time.strftime('%H:%M:%S')}] {tid[:8]} → {status}")
            last[tid] = status
    if not alive:
        break
    time.sleep(5)

print()
print("=" * 74)
print("最终结果")
print("=" * 74)
for tid in task_ids:
    try:
        d = requests.get(f"{BASE}/api/tasks/{tid}", timeout=20).json()
    except Exception as exc:
        print(f"  {tid}: 读取失败 {exc}")
        continue
    print(f"  任务 {tid}")
    for key in ("status", "email", "success_count", "fail_count", "message", "error"):
        if d.get(key) is not None:
            print(f"    {key}: {str(d[key])[:300]}")

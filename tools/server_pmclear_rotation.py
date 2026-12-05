"""轻量换身份实验：每单前 pm clear App 数据 → App 重新生成 device_id。

相比切容器（docker rm + run），这个不会造成两个 Android 同时驻留，
因此不会把 4GB 内存打爆。
"""
import json
import subprocess
import sys
import time

sys.path.insert(0, "/opt/muse")

import requests  # noqa: E402
from sqlmodel import Session, select  # noqa: E402

from core.db import MuseAttempt, engine  # noqa: E402
from platforms.muse import app_storage  # noqa: E402

API = "http://127.0.0.1:8000"
MODULE = "http://127.0.0.1:18081"
BASE = "https://hatch-api.meta.ai"
DEVICE = "127.0.0.1:5555"
ROUNDS = 3


def sh(command, timeout=180):
    result = subprocess.run(command, shell=True, capture_output=True, text=True, timeout=timeout)
    return (result.stdout or "") + (result.stderr or "")


def mem_available_mb():
    out = sh("awk '/MemAvailable/ {print int($2/1024)}' /proc/meminfo")
    try:
        return int(out.strip())
    except ValueError:
        return -1


def device_id():
    try:
        return requests.get(MODULE + "/device", timeout=10,
                            proxies={"http": None, "https": None}).json().get("device_id", "?")
    except Exception:  # noqa: BLE001
        return "?"


def ensure_runtime():
    if not sh("systemctl is-active muse-register").strip() == "active":
        sh("systemctl start --no-block muse-register")
        time.sleep(8)
    adb = f"adb -s {DEVICE}"
    sh(f"{adb} connect {DEVICE}")
    sh(f"{adb} forward tcp:18081 tcp:18081")
    sh(f"{adb} shell am start -n com.facebook.aura/.main.AuraMainActivity")
    for _ in range(20):
        time.sleep(5)
        try:
            if requests.get(MODULE + "/health", timeout=5,
                            proxies={"http": None, "https": None}).json().get("ok"):
                return True
        except Exception:  # noqa: BLE001
            continue
    return False


def submit_and_wait(timeout=420):
    body = open("/root/reg_act.json", encoding="utf-8").read()
    resp = requests.post(API + "/api/tasks/register", data=body,
                         headers={"Content-Type": "application/json"}, timeout=60,
                         proxies={"http": None, "https": None})
    task_id = resp.json().get("task_id", "")
    deadline = time.time() + timeout
    status = ""
    while time.time() < deadline:
        time.sleep(15)
        try:
            info = requests.get(f"{API}/api/tasks/{task_id}", timeout=30,
                                proxies={"http": None, "https": None}).json()
            status = info.get("status", "")
            if status in ("done", "failed"):
                break
        except Exception:  # noqa: BLE001
            continue
    return task_id, status


def read_age(email):
    with Session(engine) as session:
        rows = session.exec(select(MuseAttempt)).all()
    row = next((r for r in rows if r.email == email), None)
    if row is None:
        return "无记录"
    credentials = app_storage.recoverable_credentials(row)
    if not credentials:
        return "无凭据"
    public = json.loads(row.public_json or "{}") if row.public_json else {}
    identity = public.get("device_identity") or {}
    headers = {"Accept": "application/json", "X-API-Version": "1.0.0",
               "Authorization": "Bearer " + credentials["abra_access_token"], **identity}
    resp = requests.post(MODULE + "/forward",
                         json={"url": BASE + "/hatch/age_verification/status",
                               "method": "GET", "headers": headers, "body": ""},
                         timeout=40, proxies={"http": None, "https": None})
    result = resp.json().get("result", "")
    if "|" not in result:
        return result[:60]
    body = json.loads(result.split("|", 1)[1])
    return f'{body.get("state")} methods={body.get("methods")}'


def main() -> int:
    print("=== 轻量换身份实验（pm clear） ===", flush=True)
    if not ensure_runtime():
        print("运行时未就绪，退出", flush=True)
        return 1
    results = []
    for round_index in range(1, ROUNDS + 1):
        print(f"\n--- 第 {round_index} 轮 ---", flush=True)
        before = device_id()
        print(f"  清数据前 device_id = {before}", flush=True)
        sh(f"adb -s {DEVICE} shell pm clear com.facebook.aura")
        time.sleep(6)
        sh(f"adb -s {DEVICE} shell am start -n com.facebook.aura/.main.AuraMainActivity")
        sh(f"adb -s {DEVICE} forward tcp:18081 tcp:18081")
        for _ in range(24):
            time.sleep(5)
            try:
                if requests.get(MODULE + "/health", timeout=5,
                                proxies={"http": None, "https": None}).json().get("ok"):
                    break
            except Exception:  # noqa: BLE001
                continue
        after = device_id()
        print(f"  清数据后 device_id = {after}", flush=True)
        print(f"  可用内存 = {mem_available_mb()} MB", flush=True)
        task_id, status = submit_and_wait()
        with Session(engine) as session:
            rows = session.exec(select(MuseAttempt)).all()
        latest = max(rows, key=lambda r: r.created_at) if rows else None
        email = latest.email if latest else "?"
        age = read_age(email)
        print(f"  账号 {email} | 任务 {status} | {age}", flush=True)
        results.append((round_index, before, after, email, status, age))
    print("\n=== 汇总 ===", flush=True)
    for item in results:
        print(" | ".join(str(x) for x in item), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

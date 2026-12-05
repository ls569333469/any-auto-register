"""tigon 下轮换设备身份实验：每单前清 App 数据，让 App 重新生成 device_id。

流程（每轮）：
  1. adb shell pm clear com.facebook.aura
  2. 冷启 App，等模块 /health
  3. 读模块 /device 记录新的 device_id
  4. 提交 1 单（tigon + activate）
  5. 等任务完成后，读该账号 age_verification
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
TASK_BODY = "/root/reg_act.json"


def sh(command, timeout=90):
    result = subprocess.run(command, shell=True, capture_output=True, text=True, timeout=timeout)
    return (result.stdout or "") + (result.stderr or "")


def module_device():
    try:
        resp = requests.get(MODULE + "/device", timeout=15, proxies={"http": None, "https": None})
        return resp.json().get("device_id", "")
    except Exception:  # noqa: BLE001
        return ""


def wait_health(timeout=120):
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            resp = requests.get(MODULE + "/health", timeout=5, proxies={"http": None, "https": None})
            if resp.json().get("ok"):
                return True
        except Exception:  # noqa: BLE001
            pass
        time.sleep(5)
    return False


def submit_and_wait(timeout=420):
    body = open(TASK_BODY, encoding="utf-8").read()
    resp = requests.post(API + "/api/tasks/register", data=body,
                         headers={"Content-Type": "application/json"}, timeout=60,
                         proxies={"http": None, "https": None})
    task_id = resp.json().get("task_id", "")
    print(f"  任务: {task_id}", flush=True)
    deadline = time.time() + timeout
    status = ""
    while time.time() < deadline:
        time.sleep(15)
        info = requests.get(f"{API}/api/tasks/{task_id}", timeout=30,
                            proxies={"http": None, "https": None}).json()
        status = info.get("status", "")
        if status in ("done", "failed"):
            break
    return task_id, status


def read_age(email):
    with Session(engine) as session:
        rows = session.exec(select(MuseAttempt)).all()
    row = next((r for r in rows if r.email == email), None)
    if row is None:
        return "no-row"
    credentials = app_storage.recoverable_credentials(row)
    if not credentials:
        return "no-cred"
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
    print("=== tigon 设备身份轮换实验 ===", flush=True)
    for round_index in range(1, ROUNDS + 1):
        print(f"\n--- 第 {round_index} 轮 ---", flush=True)
        print("  旧 device_id:", module_device(), flush=True)
        print("  清除 App 数据…", flush=True)
        sh(f"adb -s {DEVICE} shell pm clear com.facebook.aura")
        time.sleep(5)
        sh(f"adb -s {DEVICE} shell am start -n com.facebook.aura/.main.AuraMainActivity")
        sh(f"adb -s {DEVICE} forward tcp:18081 tcp:18081")
        if not wait_health():
            print("  模块未就绪，跳过本轮", flush=True)
            continue
        print("  新 device_id:", module_device(), flush=True)
        task_id, status = submit_and_wait()
        print(f"  任务状态: {status}", flush=True)
        with Session(engine) as session:
            rows = session.exec(select(MuseAttempt)).all()
        latest = max(rows, key=lambda r: r.created_at) if rows else None
        if latest:
            print(f"  最新账号: {latest.email}", flush=True)
            print(f"  年龄核验: {read_age(latest.email)}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

"""B 方案实验：每单轮换一个独立 redroid 实例（不同 /data → 不同 device_id）。

内存约束：同一时刻只跑一个容器，靠切换数据卷实现"换实例"。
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
IMAGE = "erstt/redroid:12.0.0_ndk_ChromeOS"
VOLUMES = ["a", "b", "c"]


def sh(command, timeout=180):
    result = subprocess.run(command, shell=True, capture_output=True, text=True, timeout=timeout)
    return (result.stdout or "") + (result.stderr or "")


def adb(command):
    return sh(f"adb -s {DEVICE} {command}")


def switch_instance(volume):
    print(f"  切换到实例 rd{volume} …", flush=True)
    sh("docker rm -f muse-redroid", timeout=120)
    time.sleep(4)
    sh(f"docker run -itd --privileged --network host --name muse-redroid "
       f"-v /root/rd{volume}:/data {IMAGE}", timeout=180)
    time.sleep(45)
    sh(f"adb disconnect {DEVICE}")
    sh(f"adb connect {DEVICE}")
    time.sleep(4)
    adb("shell am start -n com.facebook.aura/.main.AuraMainActivity")
    adb("forward tcp:18081 tcp:18081")
    for _ in range(24):
        time.sleep(5)
        try:
            resp = requests.get(MODULE + "/health", timeout=5, proxies={"http": None, "https": None})
            if resp.json().get("ok"):
                break
        except Exception:  # noqa: BLE001
            continue
    try:
        device = requests.get(MODULE + "/device", timeout=10,
                              proxies={"http": None, "https": None}).json().get("device_id", "")
    except Exception:  # noqa: BLE001
        device = "?"
    print(f"  device_id = {device}", flush=True)
    return device


def submit_and_wait(timeout=420):
    body = open("/root/reg_act.json", encoding="utf-8").read()
    resp = requests.post(API + "/api/tasks/register", data=body,
                         headers={"Content-Type": "application/json"}, timeout=60,
                         proxies={"http": None, "https": None})
    task_id = resp.json().get("task_id", "")
    print(f"  任务 {task_id}", flush=True)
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
    print("=== 实例轮换实验（每单换一个 redroid 实例） ===", flush=True)
    results = []
    for volume in VOLUMES:
        print(f"\n--- 实例 rd{volume} ---", flush=True)
        device = switch_instance(volume)
        task_id, status = submit_and_wait()
        with Session(engine) as session:
            rows = session.exec(select(MuseAttempt)).all()
        latest = max(rows, key=lambda r: r.created_at) if rows else None
        email = latest.email if latest else "?"
        age = read_age(email)
        print(f"  账号 {email} | 任务 {status} | {age}", flush=True)
        results.append((volume, device, email, status, age))
    print("\n=== 汇总 ===", flush=True)
    for volume, device, email, status, age in results:
        print(f"rd{volume} | {device[:20]}… | {email} | {status} | {age}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

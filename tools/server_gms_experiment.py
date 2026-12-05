"""GMS 实验：换带 litegapps 的 redroid 镜像，验证是否不再要求 SELFIE。

安全约束（今天已因容器切换失联 4 次）：
  - 用 docker stop（不是 restart/rm -f 后立刻 run）
  - 停止后等待内存释放（MemAvailable ≥ 2000MB）
  - 只跑单实例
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
IMAGE = "erstt/redroid:12.0.0_ndk_litegapps_ChromeOS"
VOLUME = "/root/rdg"
APK = "/root/muse.apk"


def sh(command, timeout=240):
    result = subprocess.run(command, shell=True, capture_output=True, text=True, timeout=timeout)
    return (result.stdout or "") + (result.stderr or "")


def mem_available_mb():
    try:
        return int(sh("awk '/MemAvailable/ {print int($2/1024)}' /proc/meminfo").strip())
    except ValueError:
        return -1


def wait_memory(target=2000, timeout=120):
    deadline = time.time() + timeout
    while time.time() < deadline:
        available = mem_available_mb()
        print(f"    可用内存 {available} MB", flush=True)
        if available >= target:
            return True
        time.sleep(10)
    return False


def main() -> int:
    print("=== GMS 实验：litegapps 镜像 ===", flush=True)

    print("1) 停旧容器（等待内存释放）", flush=True)
    sh("docker stop -t 20 muse-redroid", timeout=180)
    time.sleep(5)
    if not wait_memory():
        print("内存未释放到 2000MB，放弃本次实验", flush=True)
        return 1
    sh("docker rm muse-redroid", timeout=120)

    print("2) 起新镜像", flush=True)
    sh(f"mkdir -p {VOLUME}")
    out = sh(f"docker run -itd --privileged --network host --name muse-redroid "
             f"-v {VOLUME}:/data {IMAGE}", timeout=240)
    print("   ", out.strip()[:90], flush=True)
    time.sleep(50)

    print("3) adb 接入 + 装 APK", flush=True)
    sh(f"adb disconnect {DEVICE}")
    sh(f"adb connect {DEVICE}")
    time.sleep(5)
    print("   devices:", sh("adb devices").replace("\n", " ")[:90], flush=True)
    print("   install:", sh(f"adb -s {DEVICE} install -r {APK} 2>&1 | tail -1").strip(), flush=True)
    print("   gms    :", sh(f"adb -s {DEVICE} shell pm list packages | grep -c com.google.android.gms").strip(), flush=True)
    print("   vending:", sh(f"adb -s {DEVICE} shell pm list packages | grep -c com.android.vending").strip(), flush=True)

    print("4) 启 App + 等模块", flush=True)
    sh(f"adb -s {DEVICE} shell setprop persist.sys.timezone Asia/Tokyo")
    sh(f"adb -s {DEVICE} shell setprop persist.sys.locale ja-JP")
    sh(f"adb -s {DEVICE} shell am start -n com.facebook.aura/.main.AuraMainActivity")
    sh(f"adb -s {DEVICE} forward tcp:18081 tcp:18081")
    ready = False
    for _ in range(30):
        time.sleep(10)
        try:
            if requests.get(MODULE + "/health", timeout=6,
                            proxies={"http": None, "https": None}).json().get("ok"):
                ready = True
                break
        except Exception:  # noqa: BLE001
            continue
    print("   模块就绪:", ready, flush=True)
    if not ready:
        print(sh("adb -s 127.0.0.1:5555 logcat -d 2>/dev/null | grep -i FATAL | tail -4"))
        return 2
    try:
        device = requests.get(MODULE + "/device", timeout=10,
                              proxies={"http": None, "https": None}).json()
        print("   device_id:", device.get("device_id"), flush=True)
        print("   UA:", (device.get("user_agent") or "")[:110], flush=True)
    except Exception:  # noqa: BLE001
        pass

    print("5) 提交 1 单", flush=True)
    sh("systemctl start --no-block muse-register")
    time.sleep(8)
    body = open("/root/reg_act.json", encoding="utf-8").read()
    resp = requests.post(API + "/api/tasks/register", data=body,
                         headers={"Content-Type": "application/json"}, timeout=60,
                         proxies={"http": None, "https": None})
    task_id = resp.json().get("task_id", "")
    print("   task:", task_id, flush=True)
    status = ""
    for _ in range(30):
        time.sleep(15)
        try:
            info = requests.get(f"{API}/api/tasks/{task_id}", timeout=30,
                                proxies={"http": None, "https": None}).json()
            status = info.get("status", "")
            if status in ("done", "failed"):
                break
        except Exception:  # noqa: BLE001
            continue
    print("   任务状态:", status, flush=True)

    print("6) 用该账号自身身份查询 age", flush=True)
    with Session(engine) as session:
        rows = session.exec(select(MuseAttempt)).all()
    latest = max(rows, key=lambda r: r.created_at) if rows else None
    if latest is None:
        print("   无账号记录", flush=True)
        return 3
    credentials = app_storage.recoverable_credentials(latest) or {}
    public = json.loads(latest.public_json or "{}") if latest.public_json else {}
    identity = public.get("device_identity") or {}
    headers = {"Accept": "application/json", "X-API-Version": "1.0.0",
               "Authorization": "Bearer " + (credentials.get("abra_access_token") or ""), **identity}
    resp = requests.post(MODULE + "/forward",
                         json={"url": BASE + "/hatch/age_verification/status", "method": "GET",
                               "headers": headers, "body": ""},
                         timeout=45, proxies={"http": None, "https": None})
    print("   账号:", latest.email, flush=True)
    print("   结果:", resp.json().get("result", "")[:160], flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

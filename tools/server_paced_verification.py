"""按文档 16 的经验执行：固定实例 + 每单间隔 ≥10 分钟 + 命中核验即停。

参数依据（docs/16 §15 间隔对照实验）：
  4~5 分钟间隔  → 5/5 干净
  压到 1~4 分钟 → 1/4 干净
  空置约 8 分钟 → 1/1 干净
结论：同一实例每单间隔 ≥8 分钟，保守取 10 分钟；禁止并发。
"""
import json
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
INTERVAL = 600          # 每单间隔（秒）
ROUNDS = 2
COOLDOWN = 600          # 命中核验后的空置


def get(path, token, identity, query=""):
    headers = {"Accept": "application/json", "X-API-Version": "1.0.0",
               "Authorization": "Bearer " + token, **identity}
    try:
        resp = requests.post(MODULE + "/forward",
                             json={"url": BASE + path + query, "method": "GET",
                                   "headers": headers, "body": ""},
                             timeout=45, proxies={"http": None, "https": None})
        result = resp.json().get("result", "")
        if "|" not in result:
            return None
        return json.loads(result.split("|", 1)[1])
    except Exception:  # noqa: BLE001
        return None


def submit_and_wait(timeout=480):
    body = open("/root/reg_act.json", encoding="utf-8").read()
    resp = requests.post(API + "/api/tasks/register", data=body,
                         headers={"Content-Type": "application/json"}, timeout=60,
                         proxies={"http": None, "https": None})
    task_id = resp.json().get("task_id", "")
    status = ""
    deadline = time.time() + timeout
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


def latest_account():
    with Session(engine) as session:
        rows = session.exec(select(MuseAttempt)).all()
    if not rows:
        return None
    return max(rows, key=lambda r: r.created_at)


def verdict(row):
    credentials = app_storage.recoverable_credentials(row) or {}
    public = json.loads(row.public_json or "{}") if row.public_json else {}
    identity = public.get("device_identity") or {}
    token = credentials.get("abra_access_token") or ""
    age = get("/hatch/age_verification/status", token, identity) or {}
    device_id = public.get("device_id") or row.device_id or ""
    act = get("/hatch/activation_statuses", token, identity,
              f"?device_id={device_id}" if device_id else "") or {}
    return {
        "state": age.get("state"),
        "methods": age.get("methods"),
        "waitlist": act.get("waitlist_status"),
        "hatch": act.get("has_hatch_access"),
        "vm": act.get("has_provisioned_vm"),
    }


def main() -> int:
    print(f"=== 节奏验证（间隔 {INTERVAL}s，共 {ROUNDS} 单）===", flush=True)
    results = []
    for round_index in range(1, ROUNDS + 1):
        print(f"\n--- 第 {round_index} 单 ---", flush=True)
        task_id, status = submit_and_wait()
        row = latest_account()
        if row is None:
            print("  无账号记录", flush=True)
            continue
        info = verdict(row)
        print(f"  {row.email} | 任务 {status} | {json.dumps(info, ensure_ascii=False)}", flush=True)
        results.append((row.email, info))
        if info.get("state") == "REQUIRED":
            print(f"  命中年龄核验 → 按文档 16.4 立即停止，空置 {COOLDOWN}s", flush=True)
            time.sleep(COOLDOWN)
            break
        if round_index < ROUNDS:
            print(f"  等待 {INTERVAL}s（节奏保护）", flush=True)
            time.sleep(INTERVAL)
    print("\n=== 汇总 ===", flush=True)
    for email, info in results:
        print(f"  {email} | {info.get('state')} {info.get('methods')} "
              f"waitlist={info.get('waitlist')} vm={info.get('vm')}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

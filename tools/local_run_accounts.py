"""本地（MuMu + tigon）批量注册并记录关键状态，用于积累数据。

每单：提交 → 等待完成 → 用该账号自身身份查询 age/waitlist/hatch/vm → 追加 CSV。
默认间隔 600 秒（对齐 docs/16 的节奏经验），命中年龄核验即停止。
"""
from __future__ import annotations

import csv
import json
import sys
import time
from datetime import datetime
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT))

import requests  # noqa: E402
from sqlmodel import Session, select  # noqa: E402

from core.config_store import config_store  # noqa: E402
from core.db import MuseAttempt, engine  # noqa: E402
from platforms.muse import app_storage  # noqa: E402

API = "http://127.0.0.1:8000"
MODULE = "http://127.0.0.1:18081"
BASE = "https://hatch-api.meta.ai"
CSV_PATH = PROJECT / "outputs" / "local-mumu-accounts.csv"
ROUNDS = int(sys.argv[1]) if len(sys.argv) > 1 else 3
INTERVAL = int(sys.argv[2]) if len(sys.argv) > 2 else 600


def no_proxy():
    return {"http": None, "https": None}


def submit_and_wait(timeout=600) -> tuple[str, str]:
    body = {
        "platform": "muse",
        "executor_type": "protocol",
        "count": 1,
        "concurrency": 1,
        "register_retry_times": 0,
        "proxy": config_store.get_all().get("shifter_proxy_url", ""),
        "extra": {
            "muse_transport": "tigon",
            "muse_attest_mode": "local",
            "muse_otp_mode": "auto",
            "muse_activate": True,
            "muse_set_assistant_name": True,
        },
    }
    resp = requests.post(API + "/api/tasks/register", json=body, timeout=60,
                         proxies=no_proxy())
    task_id = resp.json().get("task_id", "")
    deadline = time.time() + timeout
    status = ""
    while time.time() < deadline:
        time.sleep(15)
        try:
            info = requests.get(f"{API}/api/tasks/{task_id}", timeout=30,
                                proxies=no_proxy()).json()
            status = info.get("status", "")
            if status in ("done", "failed"):
                break
        except Exception:  # noqa: BLE001
            continue
    return task_id, status


def latest_attempt():
    with Session(engine) as session:
        rows = session.exec(select(MuseAttempt)).all()
    return max(rows, key=lambda r: r.created_at) if rows else None


def read_state(row) -> dict:
    credentials = app_storage.recoverable_credentials(row) or {}
    public = json.loads(row.public_json or "{}") if row.public_json else {}
    identity = public.get("device_identity") or {}
    device_id = public.get("device_id") or row.device_id or ""
    token = credentials.get("abra_access_token") or ""
    headers = {"Accept": "application/json", "X-API-Version": "1.0.0",
               "Authorization": "Bearer " + token, **identity}

    def call(path, query=""):
        resp = requests.post(MODULE + "/forward",
                             json={"url": BASE + path + query, "method": "GET",
                                   "headers": headers, "body": ""},
                             timeout=45, proxies=no_proxy())
        result = resp.json().get("result", "")
        if "|" not in result:
            return {}
        try:
            return json.loads(result.split("|", 1)[1])
        except Exception:  # noqa: BLE001
            return {}

    age = call("/hatch/age_verification/status")
    tos = call("/hatch/tos_status")
    act = call("/hatch/activation_statuses", f"?device_id={device_id}" if device_id else "")
    return {
        "age_state": age.get("state"),
        "age_methods": ",".join(age.get("methods") or []),
        "tos_accepted": tos.get("has_accepted_tos"),
        "waitlist": act.get("waitlist_status"),
        "hatch": act.get("has_hatch_access"),
        "vm": act.get("has_provisioned_vm"),
        "completed": act.get("has_completed_activation"),
        "device_id": device_id,
        "name": (call("/hatch/viewer/profile") or {}).get("name"),
    }


def main() -> int:
    CSV_PATH.parent.mkdir(parents=True, exist_ok=True)
    first_write = not CSV_PATH.exists()
    fields = ["time", "task_id", "task_status", "email", "device_id", "name",
              "age_state", "age_methods", "tos_accepted", "waitlist",
              "hatch", "vm", "completed"]
    with CSV_PATH.open("a", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        if first_write:
            writer.writeheader()
            handle.flush()

        for index in range(1, ROUNDS + 1):
            print(f"\n=== 第 {index}/{ROUNDS} 单 ===", flush=True)
            task_id, status = submit_and_wait()
            row = latest_attempt()
            if row is None:
                print("  无尝试记录", flush=True)
                continue
            state = read_state(row)
            record = {
                "time": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                "task_id": task_id,
                "task_status": status,
                "email": row.email,
                **state,
            }
            writer.writerow(record)
            handle.flush()
            print("  " + json.dumps({k: record[k] for k in
                                     ("email", "age_state", "age_methods", "waitlist", "vm")},
                                    ensure_ascii=False), flush=True)
            if record.get("age_state") == "REQUIRED":
                print("  命中年龄核验 → 按 docs/16 停止本轮", flush=True)
                break
            if index < ROUNDS:
                print(f"  等待 {INTERVAL}s（节奏）", flush=True)
                time.sleep(INTERVAL)
    print(f"\nCSV: {CSV_PATH}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

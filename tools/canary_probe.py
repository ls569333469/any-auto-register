"""放行窗口探针（canary）：定时注册 1 个号，记录「放行 / 年龄门」，画出 24h 窗口地图。

目的：找出服务端放行窗口的开启规律（多久开一次、每次给几个名额）。
"""
import csv
import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

PROJECT = Path(r"D:/Axiangmu/Snow Auto Register")
sys.path.insert(0, str(PROJECT))

import requests  # noqa: E402

API = "http://127.0.0.1:8000"
NO_PROXY = {"http": None, "https": None}
CANARY_CSV = PROJECT / "outputs" / "canary.csv"
INTERVAL = int(sys.argv[1]) if len(sys.argv) > 1 else 600   # 默认 10 分钟
ROUNDS = int(sys.argv[2]) if len(sys.argv) > 2 else 144      # 默认 24 小时


def submit_one() -> dict:
    payload = {
        "platform": "muse", "executor_type": "protocol", "count": 1,
        "concurrency": 1, "register_retry_times": 0,
        "extra": {"muse_otp_mode": "auto", "muse_transport": "tigon",
                  "muse_activate": True, "muse_auto_terms": True,
                  "muse_auto_profile": True, "muse_set_assistant_name": True},
    }
    resp = requests.post(API + "/api/tasks/register", json=payload, timeout=90, proxies=NO_PROXY)
    return resp.json() if resp.ok else {"error": resp.text[:200]}


def outcome_of(task_id: str) -> str:
    try:
        task = requests.get(f"{API}/api/tasks/{task_id}", timeout=30, proxies=NO_PROXY).json()
    except Exception:  # noqa: BLE001
        return "unknown"
    detail = task.get("detail") or task
    public = detail.get("public") or {}
    snapshot = public.get("activation_snapshot") or {}
    if snapshot.get("has_provisioned_vm") is True:
        return "放行"
    if str(snapshot.get("ccv_status") or "").lower() not in ("", "not_required"):
        return "年龄门"
    if str(snapshot.get("waitlist_status") or "").lower() == "waitlisted":
        return "候补"
    return "其它"


def main() -> int:
    print(f"canary 启动：每 {INTERVAL}s 一轮，共 {ROUNDS} 轮")
    new_file = not CANARY_CSV.exists()
    with CANARY_CSV.open("a", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=["time_utc", "task_id", "outcome", "latency_s"])
        if new_file:
            writer.writeheader()
        for round_no in range(1, ROUNDS + 1):
            started = time.time()
            resp = submit_one()
            task_id = str(resp.get("task_id") or resp.get("id") or "")
            outcome = "submit_failed"
            deadline = time.time() + 300
            while task_id and time.time() < deadline:
                time.sleep(15)
                outcome = outcome_of(task_id)
                if outcome in ("放行", "年龄门", "候补"):
                    break
            record = {
                "time_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                "task_id": task_id,
                "outcome": outcome,
                "latency_s": round(time.time() - started, 1),
            }
            writer.writerow(record)
            handle.flush()
            print(f"[{round_no}/{ROUNDS}] {record['time_utc']} → {outcome} ({record['latency_s']}s)", flush=True)
            time.sleep(max(0, INTERVAL - (time.time() - started)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

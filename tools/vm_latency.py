"""测量「建号 → VM 交付」耗时：对比账号创建时间与当前 VM 状态。"""
import csv
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

PROJECT = Path(r"D:/Axiangmu/Snow Auto Register")
sys.path.insert(0, str(PROJECT))

import requests  # noqa: E402
from sqlmodel import Session, select  # noqa: E402

from core.db import MuseAttempt, engine  # noqa: E402
from platforms.muse import app_storage  # noqa: E402

MODULE = "http://127.0.0.1:18081"
BASE = "https://hatch-api.meta.ai"
NO_PROXY = {"http": None, "https": None}
BATCH = sys.argv[1] if len(sys.argv) > 1 else "17"


def call(headers: dict, path: str, query: str = "") -> dict:
    try:
        resp = requests.post(MODULE + "/forward",
                             json={"url": BASE + path + query, "method": "GET",
                                   "headers": headers, "body": ""},
                             timeout=45, proxies=NO_PROXY)
        result = resp.json().get("result", "")
        if "|" not in result:
            return {}
        return json.loads(result.split("|", 1)[1])
    except Exception:  # noqa: BLE001
        return {}


def main() -> int:
    path = PROJECT / "outputs" / f"muse-batch-{BATCH}.csv"
    emails = [row["email"] for row in csv.DictReader(path.open(encoding="utf-8"))]

    with Session(engine) as session:
        rows = session.exec(select(MuseAttempt)).all()
    by_email = {r.email: r for r in rows}

    now = datetime.now(timezone.utc)
    vm_ready, pending = [], []
    for email in emails:
        row = by_email.get(email)
        if row is None:
            continue
        credentials = app_storage.recoverable_credentials(row) or {}
        public = json.loads(row.public_json or "{}")
        identity = public.get("device_identity") or {}
        device_id = public.get("device_id") or row.device_id or ""
        token = credentials.get("abra_access_token") or ""
        if not token:
            continue
        headers = {"Accept": "application/json", "X-API-Version": "1.0.0",
                   "Authorization": "Bearer " + token, **identity}
        act = call(headers, "/hatch/activation_statuses",
                   f"?device_id={device_id}" if device_id else "")
        created = row.created_at
        age_min = (now - created).total_seconds() / 60 if created else 0
        entry = (email, round(age_min, 1), str(act.get("waitlist_status")),
                 bool(act.get("has_provisioned_vm")))
        if act.get("has_provisioned_vm") is True:
            vm_ready.append(entry)
        else:
            pending.append(entry)

    print(f"账号共 {len(emails)} | 已交付 VM {len(vm_ready)} | 未交付 {len(pending)}")
    if vm_ready:
        print("\n已交付（账号年龄分钟数）：")
        for email, age, waitlist, _ in vm_ready:
            print(f"  {email[:30]:30} 建号 {age:>6.1f} 分钟  waitlist={waitlist}")
        sorted_ages = sorted(item[1] for item in vm_ready)
        print(f"\n交付耗时区间: 最短 {sorted_ages[0]:.1f} 分钟 / 中位 {sorted_ages[len(sorted_ages)//2]:.1f} 分钟 / 最长 {sorted_ages[-1]:.1f} 分钟")
    if pending:
        print("\n未交付（仍在候补）：")
        for email, age, waitlist, _ in pending[-6:]:
            print(f"  {email[:30]:30} 建号 {age:>6.1f} 分钟  waitlist={waitlist}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

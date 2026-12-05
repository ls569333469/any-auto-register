"""统计本次本地批量产生的账号数量与状态分布。"""
import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT))

import requests  # noqa: E402
from sqlmodel import Session, select  # noqa: E402

from core.db import MuseAttempt, engine  # noqa: E402

NO_PROXY = {"http": None, "https": None}


def main() -> int:
    summary = requests.get("http://127.0.0.1:8000/api/muse/batches/7", timeout=20,
                           proxies=NO_PROXY).json()
    params = summary["params"]
    print("=== 批次 #7 ===")
    print(f"  状态={summary['state']} 成功(无核验)={summary['success']}/{params['count']} "
          f"命中核验={summary['gated']} 失败={summary['failed']} 已提交={summary['submitted']}")
    print(f"  参数: interval={params['interval_seconds']}s concurrency={params['concurrency']} "
          f"stop_on_gate={params['stop_on_age_gate']}")

    since = datetime.now(timezone.utc) - timedelta(hours=2)
    with Session(engine) as session:
        rows = session.exec(select(MuseAttempt)).all()
    recent = [r for r in rows if r.created_at and r.created_at >= since]
    print(f"\n=== 最近 2 小时 ===")
    print(f"  账号总数: {len(recent)}")
    all_total = len(rows)
    print(f"  库内账号总数: {all_total}")

    gated = ok = 0
    for row in recent:
        try:
            public = json.loads(row.public_json or "{}")
        except Exception:  # noqa: BLE001
            public = {}
        state = ((public.get("access") or {}).get("age_verification"))
        if state == "REQUIRED":
            gated += 1
        elif state == "NOT_REQUIRED":
            ok += 1
    print(f"  按注册时记录: NOT_REQUIRED={ok} REQUIRED={gated} 其它={len(recent) - ok - gated}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

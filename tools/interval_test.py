"""间隔阈值实验：用指定秒数间隔跑 N 个，统计 result_code 分布。

用法: python tools/interval_test.py <秒> <数量>
目的：找出「不会触发 registrationBlocked」的最快间隔。
"""
import json
import sys
import time
from collections import Counter
from pathlib import Path

PROJECT = Path(r"D:/Axiangmu/Snow Auto Register")
sys.path.insert(0, str(PROJECT))

import requests  # noqa: E402
from sqlmodel import Session, select  # noqa: E402

from core.db import MuseAttempt, engine  # noqa: E402

API = "http://127.0.0.1:8000"
NO_PROXY = {"http": None, "https": None}


def main() -> int:
    interval = int(sys.argv[1]) if len(sys.argv) > 1 else 240
    count = int(sys.argv[2]) if len(sys.argv) > 2 else 5
    print(f"实验：间隔 {interval}s，共 {count} 单\n")

    resp = requests.post(f"{API}/api/muse/batches",
                         json={"params": {"count": count,
                                          "interval_seconds": interval,
                                          # 命中不停、被拒也继续跑，才能看到完整分布
                                          "stop_on_age_gate": False,
                                          "stop_on_registration_blocked": False,
                                          "muse_module_url": "http://127.0.0.1:18082"},
                               "autostart": True},
                         timeout=40, proxies=NO_PROXY)
    batch_id = resp.json()["id"]
    print(f"批次 #{batch_id} 已启动，预计 {count * interval // 60 + 2} 分钟")

    deadline = time.time() + count * interval + 600
    while time.time() < deadline:
        time.sleep(30)
        info = requests.get(f"{API}/api/muse/batches/{batch_id}",
                            timeout=30, proxies=NO_PROXY).json()
        if info.get("state") in ("finished", "stopped", "failed"):
            break

    # 统计该批次产出的 result_code
    with Session(engine) as session:
        rows = [r for r in session.exec(select(MuseAttempt)).all() if r.created_at]
    rows.sort(key=lambda r: r.created_at)
    # 取最近 count 条
    recent = rows[-count:]
    counter = Counter()
    print("\n逐单结果：")
    for row in recent:
        public = json.loads(row.public_json or "{}")
        code = str(public.get("result_code") or "(空)")
        snap = public.get("activation_snapshot") or {}
        counter[code] += 1
        print(f"  {row.created_at.strftime('%H:%M:%S')} {row.email[:24]:26} "
              f"code={code:36} ccv={snap.get('ccv_status')}")

    print("\n汇总：")
    for code, n in counter.most_common():
        print(f"  {code:36} {n} 个")
    blocked = counter.get("registrationBlocked", 0)
    created = sum(n for c, n in counter.items() if c.startswith("created"))
    print(f"\n结论：建号成功 {created} 个 / 被拒 {blocked} 个（间隔 {interval}s）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

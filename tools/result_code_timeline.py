"""统计 result_code 分布与时间线，区分 registrationBlocked / ccv_required / created。"""
import json
import sys
from collections import Counter
from pathlib import Path

PROJECT = Path(r"D:/Axiangmu/Snow Auto Register")
sys.path.insert(0, str(PROJECT))

from sqlmodel import Session, select  # noqa: E402

from core.db import MuseAttempt, engine  # noqa: E402


def main() -> int:
    with Session(engine) as session:
        rows = [r for r in session.exec(select(MuseAttempt)).all() if r.created_at]
    rows.sort(key=lambda r: r.created_at)

    print("=== 全部 result_code 分布 ===")
    counter = Counter()
    for row in rows:
        public = json.loads(row.public_json or "{}")
        code = str(public.get("result_code") or "(空)")
        counter[code] += 1
    for code, count in counter.most_common():
        print(f"  {code:26} {count} 个")

    print("\n=== 今天 10:00 UTC 之后的逐单结果 ===")
    for row in rows:
        if row.created_at.strftime("%m-%d") != "12-06":
            continue
        if row.created_at.strftime("%H:%M") < "09:30":
            continue
        public = json.loads(row.public_json or "{}")
        snap = public.get("activation_snapshot") or {}
        device = str(public.get("device_id") or "")[:8]
        print(f"  {row.created_at.strftime('%H:%M:%S')} {device} "
              f"stage={row.stage:22} code={str(public.get('result_code')):22} "
              f"ccv={snap.get('ccv_status')}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

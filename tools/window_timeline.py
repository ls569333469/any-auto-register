"""按 10 分钟粒度看「放行 vs 被年龄门拦」的时间分布，找窗口规律。"""
import collections
import json
import sys
from pathlib import Path

PROJECT = Path(r"D:/Axiangmu/Snow Auto Register")
sys.path.insert(0, str(PROJECT))

from sqlmodel import Session, select  # noqa: E402

from core.db import MuseAttempt, engine  # noqa: E402


def main() -> int:
    with Session(engine) as session:
        rows = [r for r in session.exec(select(MuseAttempt)).all() if r.created_at]

    buckets = collections.defaultdict(lambda: collections.Counter())
    for row in rows:
        public = json.loads(row.public_json or "{}")
        snapshot = public.get("activation_snapshot") or {}
        if snapshot.get("has_provisioned_vm") is True:
            kind = "放行"
        elif str(snapshot.get("ccv_status") or "").lower() not in ("", "not_required"):
            kind = "年龄门"
        else:
            continue
        minute = row.created_at.minute // 10 * 10
        key = row.created_at.strftime("%m-%d %H") + f":{minute:02d}"
        buckets[key][kind] += 1

    print("时间(UTC,10分钟粒度)   放行  年龄门")
    for key in sorted(buckets):
        if key < "12-05 20":
            continue
        counts = buckets[key]
        mark = "  ★" if counts["放行"] else ""
        print(f"{key:22}{counts['放行']:>6}{counts['年龄门']:>7}{mark}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

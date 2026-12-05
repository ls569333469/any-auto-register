"""按出口 IP 统计命中率：验证「IP 标记」假设。"""
import csv
import json
import sys
from pathlib import Path

PROJECT = Path(r"D:/Axiangmu/Snow Auto Register")
sys.path.insert(0, str(PROJECT))

from sqlmodel import Session, select  # noqa: E402

from core.db import MuseAttempt, engine  # noqa: E402

BATCH = sys.argv[1] if len(sys.argv) > 1 else "17"


def main() -> int:
    path = PROJECT / "outputs" / f"muse-batch-{BATCH}.csv"
    emails = [row["email"] for row in csv.DictReader(path.open(encoding="utf-8"))]
    with Session(engine) as session:
        rows = session.exec(select(MuseAttempt)).all()
    by_email = {r.email: r for r in rows}

    groups: dict[str, dict] = {}
    for email in emails:
        row = by_email.get(email)
        if row is None:
            continue
        public = json.loads(row.public_json or "{}")
        ip = (public.get("registration_exit") or {}).get("ip") or "未知"
        access = public.get("access") or {}
        state = access.get("age_verification") or "unknown"
        bucket = groups.setdefault(ip, {"clean": 0, "gated": 0, "first": row.created_at})
        if state == "not_required":
            bucket["clean"] += 1
        elif state == "required":
            bucket["gated"] += 1

    print(f"批次 {BATCH} 的出口 IP 分布：")
    for ip, stat in sorted(groups.items(), key=lambda kv: kv[1]["first"] or ""):
        total = stat["clean"] + stat["gated"]
        rate = stat["gated"] / total * 100 if total else 0
        print(f"  {ip:16} 干净 {stat['clean']:3}  命中 {stat['gated']:3}  "
              f"命中率 {rate:5.1f}%  起始 {str(stat['first'])[11:19]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

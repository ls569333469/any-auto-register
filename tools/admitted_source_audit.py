"""核实：最终 vm=True 的账号里，有多少来自批量（建号时已跑激活），多少来自手动单条。"""
import csv
import glob
import json
import re
from pathlib import Path

PROJECT = Path(r"D:/Axiangmu/Snow Auto Register")
import sys
sys.path.insert(0, str(PROJECT))

from sqlmodel import Session, select  # noqa: E402

from core.db import MuseAttempt, engine  # noqa: E402


def batch_rows() -> dict:
    rows = {}
    for path in glob.glob(str(PROJECT / "outputs/muse-batch-*.csv")):
        with open(path, encoding="utf-8") as handle:
            for row in csv.DictReader(handle):
                email = (row.get("email") or "").strip().lower()
                if email:
                    rows[email] = row
    return rows


def main() -> int:
    known = batch_rows()
    with Session(engine) as session:
        rows = session.exec(select(MuseAttempt)).all()

    admitted = []
    for row in rows:
        email = (row.email or "").strip().lower()
        if not email:
            continue
        public = json.loads(row.public_json or "{}")
        snapshot = public.get("activation_snapshot") or {}
        if snapshot.get("has_provisioned_vm") is True:
            admitted.append((email, snapshot, row.created_at))

    print(f"最终 vm=True 的账号：{len(admitted)} 个")
    from_batch = [a for a in admitted if a[0] in known]
    manual = [a for a in admitted if a[0] not in known]
    print(f"  来自批量建号：{len(from_batch)}")
    print(f"  非批量（手动/其它）：{len(manual)}")

    print("\n批量建号时 CSV 记录的状态分布（只看已放行的）：")
    stats = {}
    for email, _, _ in from_batch:
        row = known[email]
        key = f"waitlist={row.get('waitlist') or '-'} vm={row.get('vm') or '-'}"
        stats[key] = stats.get(key, 0) + 1
    for key, count in sorted(stats.items(), key=lambda kv: -kv[1]):
        print(f"  {key:34} {count}")

    print("\n非批量的已放行账号（前 8 个）：")
    for email, snapshot, created in manual[:8]:
        print(f"  {created:%m-%d %H:%M} {email[:34]:36} cleared={snapshot.get('has_cleared_acquisition')} ccv={snapshot.get('ccv_status')}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

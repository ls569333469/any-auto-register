"""验证 L4 是服务端字段：对照已放行账号与候补账号的字段差异，并列出时间段。"""
import collections
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

PROJECT = Path(r"D:/Axiangmu/Snow Auto Register")
sys.path.insert(0, str(PROJECT))

from sqlmodel import Session, select  # noqa: E402

from core.db import MuseAttempt, engine  # noqa: E402


def main() -> int:
    with Session(engine) as session:
        rows = session.exec(select(MuseAttempt)).all()
    rows = [r for r in rows if r.created_at]

    table = collections.Counter()
    admitted_times, waited_times = [], []
    for row in rows:
        snapshot = json.loads(row.public_json or "{}").get("activation_snapshot") or {}
        waitlist = str(snapshot.get("waitlist_status") or "").lower()
        cleared = snapshot.get("has_cleared_acquisition")
        redeemed = snapshot.get("has_redeemed_invite_code")
        vm = snapshot.get("has_provisioned_vm")
        key = (waitlist or "none", str(cleared), str(redeemed), str(vm))
        table[key] += 1
        if waitlist in ("admitted", "activated"):
            admitted_times.append(row.created_at)
        elif waitlist == "waitlisted":
            waited_times.append(row.created_at)

    print(f"{'waitlist':10} {'cleared':8} {'redeemed':9} {'vm':6} 数量")
    for (waitlist, cleared, redeemed, vm), count in table.most_common():
        print(f"{waitlist:10} {cleared:8} {redeemed:9} {vm:6} {count}")

    if admitted_times:
        print(f"\n已放行账号建号时间范围: {min(admitted_times):%m-%d %H:%M} ~ {max(admitted_times):%m-%d %H:%M} UTC")
    if waited_times:
        print(f"候补账号建号时间范围:   {min(waited_times):%m-%d %H:%M} ~ {max(waited_times):%m-%d %H:%M} UTC")
        now = datetime.now(timezone.utc)
        longest = max((now - t).total_seconds() / 60 for t in waited_times)
        print(f"候补最久等待: {longest/60:.1f} 小时")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

"""按建号小时统计「已放行 / 候补」分布，看放行是否成批出现。"""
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
        rows = session.exec(select(MuseAttempt)).all()
    stat: dict[str, collections.Counter] = collections.defaultdict(collections.Counter)
    for row in rows:
        if not row.created_at:
            continue
        public = json.loads(row.public_json or "{}")
        snapshot = public.get("activation_snapshot") or {}
        hour = row.created_at.strftime("%m-%d %H")
        if snapshot.get("has_provisioned_vm") is True:
            bucket = "通过"
        elif str(snapshot.get("waitlist_status") or "").lower() == "waitlisted":
            bucket = "候补"
        else:
            bucket = "其它"
        stat[hour][bucket] += 1

    print("建号小时(UTC)   通过   候补   其它")
    for hour in sorted(stat):
        counts = stat[hour]
        print(f"{hour:>12}   {counts['通过']:>4}   {counts['候补']:>4}   {counts['其它']:>4}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

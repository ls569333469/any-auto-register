"""按设备分组统计今日注册的命中情况，并给出 MuMu 设备的翻转时间。"""
import collections
import json
import sys
from pathlib import Path

PROJECT = Path(r"D:/Axiangmu/Snow Auto Register")
sys.path.insert(0, str(PROJECT))

from sqlmodel import Session, select  # noqa: E402

from core.db import MuseAttempt, engine  # noqa: E402

MUMU_DEVICE = "3b25749b-d2d1-4a55-9102-6dc8396b449c"


def main() -> int:
    with Session(engine) as session:
        rows = session.exec(select(MuseAttempt)).all()
    rows = sorted([r for r in rows
                   if r.created_at and r.created_at.date().isoformat() == "2026-12-05"],
                  key=lambda r: r.created_at)

    devices = collections.defaultdict(lambda: {"clean": 0, "gated": 0, "unknown": 0,
                                              "first": None, "last": None})
    for row in rows:
        public = json.loads(row.public_json or "{}")
        device = (public.get("device_id") or row.device_id or "-").lower()[:38]
        state = (public.get("access") or {}).get("age_verification")
        bucket = devices[device]
        bucket["first"] = bucket["first"] or row.created_at
        bucket["last"] = row.created_at
        if state == "not_required":
            bucket["clean"] += 1
        elif state == "required":
            bucket["gated"] += 1
        else:
            bucket["unknown"] += 1

    print("按设备分组：")
    for device, bucket in sorted(devices.items(), key=lambda kv: kv[1]["clean"], reverse=True):
        print(f"  {device:38} 干净{bucket['clean']:3} 命中{bucket['gated']:3} "
              f"其他{bucket['unknown']:2}  {bucket['first'].strftime('%H:%M')}~"
              f"{bucket['last'].strftime('%H:%M')}")

    print("\nMuMu 设备时间轴（最后 20 条）：")
    timeline = [r for r in rows
                if (json.loads(r.public_json or "{}").get("device_id") or "").lower() == MUMU_DEVICE]
    for row in timeline[-20:]:
        public = json.loads(row.public_json or "{}")
        state = (public.get("access") or {}).get("age_verification") or "?"
        print(f"  {row.created_at.strftime('%H:%M:%S')} {state:16} {(row.email or '')[:26]}")
    print(f"\nMuMu 今日总数 {len(timeline)}")

    print("\n按天 × 设备统计：")
    per_day = collections.defaultdict(lambda: collections.Counter())
    for row in rows:
        public = json.loads(row.public_json or "{}")
        device = (public.get("device_id") or row.device_id or "-").lower()[:26]
        state = (public.get("access") or {}).get("age_verification") or "unknown"
        per_day[(device, row.created_at.date().isoformat())][state] += 1
    for (device, day), counter in sorted(per_day.items()):
        print(f"  {day} {device:28} 干净{counter['not_required']:3} "
              f"命中{counter['required']:3} 其他{counter['unknown']:2}")

    print("\n全部历史按设备累计：")
    all_devices = collections.defaultdict(lambda: collections.Counter())
    for row in session_rows():
        public = json.loads(row.public_json or "{}")
        device = (public.get("device_id") or row.device_id or "-").lower()[:26]
        state = (public.get("access") or {}).get("age_verification") or "unknown"
        all_devices[device][state] += 1
    for device, counter in sorted(all_devices.items(),
                                   key=lambda kv: kv[1]["not_required"], reverse=True):
        print(f"  {device:28} 干净{counter['not_required']:3} 命中{counter['required']:3} "
              f"其他{counter['unknown']:2}")
    return 0


def session_rows():
    with Session(engine) as session:
        return session.exec(select(MuseAttempt)).all()


if __name__ == "__main__":
    raise SystemExit(main())

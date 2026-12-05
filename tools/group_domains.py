"""按最终状态分组，统计邮箱域名分布与时间分布，找成功组与被拒组的差异。"""
from __future__ import annotations

import collections
import json
import sys
from pathlib import Path

PROJECT = Path(r"D:/Axiangmu/Snow Auto Register")
sys.path.insert(0, str(PROJECT))

from sqlmodel import Session, select  # noqa: E402

from core.db import MuseAttempt, engine  # noqa: E402

NEW_DEVICE = "da5e34a5-2100-4b62-b541-17d187df4027"


def group_and_domain(public: dict, device: str) -> tuple[str, str, str]:
    snapshot = public.get("activation_snapshot") or {}
    is_new = device == NEW_DEVICE
    if snapshot.get("has_provisioned_vm") is True:
        group = "通过"
    elif snapshot.get("ccv_status") and str(snapshot["ccv_status"]).lower() != "not_required":
        group = "需核验"
    else:
        group = "候补"
    return group + ("(新设备)" if is_new else "(旧设备)"), "", ""


def main() -> int:
    with Session(engine) as session:
        rows = session.exec(select(MuseAttempt)).all()
    rows = [r for r in rows if r.email]

    domains = collections.defaultdict(collections.Counter)
    hours = collections.defaultdict(collections.Counter)
    for row in rows:
        public = json.loads(row.public_json or "{}")
        device = str(public.get("device_id") or row.device_id or "").lower()
        snapshot = public.get("activation_snapshot") or {}
        is_new = device == NEW_DEVICE
        if snapshot.get("has_provisioned_vm") is True:
            group = "A通过"
        elif snapshot.get("ccv_status") and str(snapshot["ccv_status"]).lower() != "not_required":
            group = "C需核验"
        else:
            group = "B候补"
        group += "(新)" if is_new else "(旧)"
        domain = row.email.split("@")[-1]
        domains[group][domain] += 1
        hours[group][row.created_at.strftime("%H") if row.created_at else "?"] += 1

    for group, counter in sorted(domains.items()):
        total = sum(counter.values())
        print(f"\n== {group}  共 {total} 个")
        print("   域名 top5:", ", ".join(f"{d}×{c}" for d, c in counter.most_common(5)))
        print("   建号小时:", ", ".join(f"{h}点×{c}" for h, c in sorted(hours[group].items())[:12]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

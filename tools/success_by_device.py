"""按设备统计成功/失败分布，推算单设备真实产能与恢复周期。"""
import json
import sys
from collections import defaultdict
from pathlib import Path

PROJECT = Path(r"D:/Axiangmu/Snow Auto Register")
sys.path.insert(0, str(PROJECT))

from sqlmodel import Session, select  # noqa: E402

from core.db import MuseAttempt, engine  # noqa: E402


def main() -> int:
    with Session(engine) as session:
        rows = [r for r in session.exec(select(MuseAttempt)).all() if r.created_at]
    rows.sort(key=lambda r: r.created_at)

    by_device = defaultdict(list)
    for row in rows:
        public = json.loads(row.public_json or "{}")
        device = str(public.get("device_id") or row.device_id or "?")[:8].upper()
        snapshot = public.get("activation_snapshot") or {}
        ok = snapshot.get("has_provisioned_vm") is True
        by_device[device].append({
            "t": row.created_at,
            "ok": ok,
            "ccv": str(snapshot.get("ccv_status") or "-"),
        })

    print("=== 按设备统计（全部历史）===")
    for device, items in sorted(by_device.items(), key=lambda kv: -len(kv[1])):
        oks = [i for i in items if i["ok"]]
        print(f"\n设备 {device}：共 {len(items)} 单，成功 {len(oks)} 单")
        if oks:
            first, last = oks[0]["t"], oks[-1]["t"]
            span = (last - first).total_seconds() / 3600
            print(f"   成功时间跨度: {first.strftime('%m-%d %H:%M')} → {last.strftime('%m-%d %H:%M')} ({span:.1f} 小时)")
            print(f"   成功率 {len(oks)/len(items)*100:.0f}%")
            print("   成功时刻: " + ", ".join(i["t"].strftime("%H:%M") for i in oks[-12:]))

    print("\n=== 今天(12-06)成功的时间分布 ===")
    today = [r for r in rows if r.created_at.strftime("%m-%d") == "12-06"]
    oks = []
    for row in today:
        public = json.loads(row.public_json or "{}")
        if (public.get("activation_snapshot") or {}).get("has_provisioned_vm") is True:
            oks.append(row.created_at)
    print(f"今天成功 {len(oks)} 个，时刻：")
    print("  " + ", ".join(t.strftime("%H:%M") for t in oks))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

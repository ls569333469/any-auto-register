"""后台监控最近 5 个账号的放行状态，每 5 分钟一轮，共 12 轮（约 1 小时）。"""
import json
import sys
import time
from pathlib import Path

PROJECT = Path(r"D:/Axiangmu/Snow Auto Register")
sys.path.insert(0, str(PROJECT))

from sqlmodel import Session, select  # noqa: E402

from core.db import MuseAttempt, engine  # noqa: E402
from platforms.muse import live_state  # noqa: E402


def snapshot(ids: list[int]) -> list[str]:
    lines = []
    with Session(engine) as session:
        rows = {r.id: r for r in session.exec(select(MuseAttempt)).all()}
    for attempt_id in ids:
        row = rows.get(attempt_id)
        if row is None:
            continue
        result = live_state.refresh_account(attempt_id)
        public = json.loads(row.public_json or "{}")
        snap = public.get("activation_snapshot") or {}
        lines.append(f"{row.email[:26]:28} {result.get('label') or '?':10} "
                     f"cleared={str(snap.get('has_cleared_acquisition')):6} "
                     f"vm={snap.get('has_provisioned_vm')}")
    return lines


def main() -> int:
    with Session(engine) as session:
        rows = sorted(session.exec(select(MuseAttempt)).all(), key=lambda r: r.created_at)[-5:]
    ids = [r.id for r in rows]
    print(f"监控账号 {len(ids)} 个，开始于 {time.strftime('%H:%M:%S')}")
    for round_no in range(1, 13):
        time.sleep(300)
        stamp = time.strftime("%H:%M:%S")
        print(f"\n== 第 {round_no} 轮 {stamp}")
        for line in snapshot(ids):
            print("  ", line)
        sys.stdout.flush()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

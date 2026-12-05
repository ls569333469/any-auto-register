"""统计 has_redeemed_invite_code 与最终激活状态的关系。"""
import collections
import json
import sys
from pathlib import Path

PROJECT = Path(r"D:/Axiangmu/Snow Auto Register")
sys.path.insert(0, str(PROJECT))

from sqlmodel import Session, select  # noqa: E402

from core.db import AccountModel, MuseAttempt, engine  # noqa: E402


def main() -> int:
    with Session(engine) as session:
        attempts = session.exec(select(MuseAttempt)).all()
        accounts = session.exec(select(AccountModel)).all()

    labels = {}
    for account in accounts:
        try:
            access = (json.loads(account.extra_json or "{}").get("muse_result") or {}).get("access") or {}
        except Exception:  # noqa: BLE001
            continue
        labels[account.email] = access.get("activation_label") or "未刷新"

    stats = collections.Counter()
    for attempt in attempts:
        public = json.loads(attempt.public_json or "{}")
        snapshot = public.get("activation_snapshot") or {}
        redeemed = snapshot.get("has_redeemed_invite_code")
        label = labels.get(attempt.email, "未刷新")
        stats[(label, redeemed)] += 1

    print(f"{'状态':16} {'已兑换邀请码':>10} 数量")
    for (label, redeemed), count in sorted(stats.items(),
                                           key=lambda kv: (-kv[1], str(kv[0][0]))):
        print(f"{label:16} {str(redeemed):>10} {count}")

    print("\n已激活账号的兑换分布：")
    for (label, redeemed), count in stats.items():
        if label == "完全可用":
            print(f"  redeemed={redeemed} → {count} 个")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

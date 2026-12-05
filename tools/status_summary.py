"""汇总账号状态：总量、条款/穿戴/VM 各自的推进数量、激活状态分布。"""
import collections
import json
import sys
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT))

from sqlmodel import Session, select  # noqa: E402

from core.db import AccountModel, MuseAttempt, engine  # noqa: E402


def main() -> int:
    with Session(engine) as session:
        attempts = session.exec(select(MuseAttempt)).all()
        accounts = session.exec(select(AccountModel)).all()

    labels = collections.Counter()
    tos = wear = vm = admitted = 0
    for account in accounts:
        try:
            access = (json.loads(account.extra_json or "{}").get("muse_result") or {}).get("access") or {}
        except Exception:  # noqa: BLE001
            continue
        if not access:
            continue
        labels[access.get("activation_label") or "未刷新"] += 1
        if access.get("tos_accepted") is True:
            tos += 1
        if access.get("waitlist_raw") and str(access["waitlist_raw"]).upper() in ("ADMITTED", "ACTIVATED"):
            admitted += 1
        if access.get("vm") is True or str(access.get("vm")).lower() == "true":
            vm += 1

    with Session(engine) as session:
        rows = session.exec(select(MuseAttempt)).all()
    wear = sum(1 for r in rows
               if (json.loads(r.public_json or "{}").get("activation_snapshot") or {}
                   ).get("hatch_wearables_linked") is True)

    print(f"账号记录总数: {len(accounts)}  尝试记录: {len(rows)}")
    print(f"条款已接受: {tos}   穿戴已关联: {wear}   已放行(admitted): {admitted}   VM 已交付: {vm}")
    print("激活状态分布:")
    for label, count in labels.most_common():
        print(f"  {label:14} {count}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

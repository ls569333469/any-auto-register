"""核对批次 20 账号的真实状态与前端显示字段。"""
import csv
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

PROJECT = Path(r"D:/Axiangmu/Snow Auto Register")
sys.path.insert(0, str(PROJECT))

from sqlmodel import Session, select  # noqa: E402

from core.db import AccountModel, MuseAttempt, engine  # noqa: E402


def main() -> int:
    emails = [row["email"] for row in
              csv.DictReader((PROJECT / "outputs/muse-batch-20.csv").open(encoding="utf-8"))]
    with Session(engine) as session:
        attempts = {r.email: r for r in session.exec(select(MuseAttempt)).all()}
        accounts = {r.email: r for r in session.exec(select(AccountModel)).all()}

    now = datetime.now(timezone.utc)
    print(f"{'邮箱':34} {'建号':>6} {'waitlist':12} {'vm':6} {'标签':10} {'条款':6}")
    for email in emails:
        attempt = attempts.get(email)
        age = ""
        if attempt and attempt.created_at:
            age = f"{(now - attempt.created_at).total_seconds() / 60:.1f}m"
        account = accounts.get(email)
        access = {}
        if account:
            try:
                access = (json.loads(account.extra_json or "{}").get("muse_result") or {}).get("access") or {}
            except Exception:  # noqa: BLE001
                access = {}
        print(f"{email[:34]:34} {age:>6} {str(access.get('waitlist_raw'))[:12]:12} "
              f"{str(access.get('vm'))[:6]:6} {str(access.get('activation_label'))[:10]:10} "
              f"{str(access.get('tos_accepted'))[:6]:6}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

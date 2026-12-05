"""全库邮箱存活普查：哪些账号还能收到验证码。"""
import json
import sys
from pathlib import Path

PROJECT = Path(r"D:/Axiangmu/Snow Auto Register")
sys.path.insert(0, str(PROJECT))

import requests  # noqa: E402
from sqlmodel import Session, select  # noqa: E402

from core.config_store import config_store  # noqa: E402
from core.db import MuseAttempt, engine  # noqa: E402

config = config_store.get_all()
API = config["maliapi_base_url"].rstrip("/")
KEY = config["maliapi_api_key"]


def check(address: str) -> tuple[int, int, str]:
    try:
        resp = requests.get(API + "/messages", params={"address": address},
                            headers={"accept": "application/json", "X-API-Key": KEY}, timeout=25)
        if resp.status_code != 200:
            return resp.status_code, 0, ""
        messages = ((resp.json().get("data") or {}).get("messages") or [])
        latest = (messages[0].get("createdAt") or "")[:19] if messages else ""
        return 200, len(messages), latest
    except Exception as exc:  # noqa: BLE001
        return -1, 0, type(exc).__name__


def main() -> int:
    with Session(engine) as session:
        rows = session.exec(select(MuseAttempt)).all()
    emails = sorted({(r.email or "").strip() for r in rows if r.email})
    alive, dead = [], []
    for index, email in enumerate(emails, 1):
        status, count, latest = check(email)
        if status == 200:
            alive.append((email, count, latest))
        else:
            dead.append((email, status))
        if index % 40 == 0:
            print(f"  …已查 {index}/{len(emails)}")

    print(f"\n总计 {len(emails)} 个邮箱")
    print(f"  可收码（HTTP 200）: {len(alive)}")
    print(f"  已失效（404 等）  : {len(dead)}")
    print("\n可收码示例（前 8 个）:")
    for email, count, latest in alive[:8]:
        print(f"  {email:34} 邮件 {count:2} 封  最新 {latest}")
    if dead:
        print("\n已失效示例（前 5 个）:")
        for email, status in dead[:5]:
            print(f"  {email:34} HTTP {status}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

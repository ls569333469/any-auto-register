"""最终核对：每个账号的注册结果、HTTP 状态、年龄核验、激活状态。"""
import json
import sys

sys.path.insert(0, "/opt/muse")

from sqlmodel import Session, select  # noqa: E402

from core.db import AccountModel, MuseAttempt, engine  # noqa: E402

with Session(engine) as session:
    attempts = session.exec(select(MuseAttempt)).all()
    accounts = session.exec(select(AccountModel)).all()

print(f"账号 {len(accounts)} 个 / 尝试记录 {len(attempts)} 条")
print()
print(f"{'邮箱':44} {'结果':8} {'HTTP':5} {'年龄核验':14} {'geo':16} {'激活'}")
print("-" * 105)

created = blocked = age_ok = 0
for row in attempts:
    payload = {}
    try:
        payload = json.loads(row.public_json or "{}")
    except Exception:  # noqa: BLE001
        pass
    access = payload.get("access") or {}
    result = str(payload.get("result_code") or "?")
    http = str(payload.get("http_status") or "?")
    age = str(access.get("age_verification") or "?")
    geo = str(access.get("geo_access") or "?")
    activation = str(access.get("activation") or "?")
    if result == "created":
        created += 1
    if http == "403":
        blocked += 1
    if age == "not_required":
        age_ok += 1
    print(f"{row.email:44} {result:8} {http:5} {age:14} {geo:16} {activation}")

print("-" * 105)
print(f"created={created}/{len(attempts)}   http403={blocked}   age_not_required={age_ok}/{len(attempts)}")

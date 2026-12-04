"""列出每个 Muse 账号用的邮箱供应商 / 域名 / 是否有可登录凭据。"""
import json
import sys

sys.path.insert(0, "/opt/muse")

from sqlmodel import Session, select  # noqa: E402

from core.db import AccountModel, engine  # noqa: E402
from core.db import MuseAttempt  # noqa: E402  (若存在)

with Session(engine) as session:
    accounts = session.exec(select(AccountModel)).all()
    try:
        attempts = session.exec(select(MuseAttempt)).all()
    except Exception as exc:  # noqa: BLE001
        attempts = []
        print("muse_attempts 读取失败:", type(exc).__name__)

print("=== muse_attempts 字段 ===")
if attempts:
    sample = attempts[0]
    print([name for name in getattr(sample, "__fields__", sample.__dict__.keys())][:20])

print("\n=== 账号 → 邮箱供应商 ===")
for acc in accounts:
    extra = acc.get_extra()
    mail = extra.get("mailbox") or {}
    provider = mail.get("provider") or extra.get("mail_provider") or "?"
    domain = acc.email.split("@")[-1]
    has_cred = bool(extra.get("credentials") or extra.get("mailbox_password"))
    print(f"{acc.email:42} provider={provider:12} domain={domain:34} cred={has_cred}")

print("\n=== 尝试记录里的邮箱来源 ===")
for row in attempts[:10]:
    data = getattr(row, "public_json", None) or getattr(row, "result_json", None) or "{}"
    try:
        payload = json.loads(data)
    except Exception:  # noqa: BLE001
        payload = {}
    email = payload.get("email") or getattr(row, "email", "")
    mailbox = payload.get("mailbox") or {}
    print(f"  {email:42} provider={mailbox.get('provider')} domain={mailbox.get('domain')}")

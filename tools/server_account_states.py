"""列出服务器上 Muse 账号的状态（读 accounts + 最近尝试记录）。"""
import json
import sys
from pathlib import Path

PROJECT = "/opt/muse"
sys.path.insert(0, PROJECT)

from sqlmodel import Session, select  # noqa: E402

from core.db import AccountModel  # noqa: E402
from core.db import engine  # noqa: E402

with Session(engine) as session:
    accounts = session.exec(select(AccountModel)).all()

print(f"账号总数: {len(accounts)}\n")
for acc in accounts:
    extra = acc.get_extra()
    muse = extra.get("muse") or {}
    public = muse.get("public") or {}
    access = public.get("access") or {}
    print(f"邮箱: {acc.email}")
    print(f"  平台/状态 : {acc.platform} / {acc.status}")
    print(f"  创建时间  : {acc.created_at}")
    print(f"  waitlist  : {access.get('waitlist')} (device={public.get('waitlist_device')})")
    print(f"  age        : {access.get('age_verification')}")
    print(f"  geo_access : {access.get('geo_access')}")
    print(f"  terms      : {access.get('terms')} / activation={access.get('activation')}")
    print(f"  hatch      : {access.get('hatch_access')} vm={access.get('vm')} chat={access.get('chat')}")
    print(f"  device_id  : {public.get('device_id')}")
    print()

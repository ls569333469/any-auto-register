"""按账号输出 Muse 状态（从 extra_json 的尝试记录里取值）。"""
import json
import sys

sys.path.insert(0, "/opt/muse")

from sqlmodel import Session, select  # noqa: E402

from core.db import AccountModel, engine  # noqa: E402


def dig(data, key):
    """在嵌套结构里按 key 找第一个非 None 值。"""
    if isinstance(data, dict):
        if key in data and data[key] not in (None, "", {}, []):
            return data[key]
        for value in data.values():
            found = dig(value, key)
            if found not in (None, "", {}, []):
                return found
    elif isinstance(data, list):
        for item in data:
            found = dig(item, key)
            if found not in (None, "", {}, []):
                return found
    return None


with Session(engine) as session:
    accounts = session.exec(select(AccountModel)).all()

print(f"账号总数: {len(accounts)}\n")
for acc in accounts:
    extra = acc.get_extra()
    print(f"{acc.email}")
    print(f"  status    : {acc.status}")
    print(f"  created   : {acc.created_at}")
    print(f"  result    : {dig(extra, 'result_code')} / http={dig(extra, 'http_status')}")
    print(f"  age       : {dig(extra, 'age_verification')}")
    print(f"  geo       : {dig(extra, 'geo_access')}")
    print(f"  waitlist  : {dig(extra, 'waitlist')} (device={dig(extra, 'waitlist_device')})")
    print(f"  terms     : {dig(extra, 'terms')} / activation={dig(extra, 'activation')}")
    print(f"  hatch/vm  : {dig(extra, 'hatch_access')} / {dig(extra, 'vm')}")
    print()

"""核对服务器上 Muse 注册是否真正完成：HTTP 状态、403、年龄核验、凭据。"""
import json
import sys

sys.path.insert(0, "/opt/muse")

from sqlmodel import Session, select  # noqa: E402

from core.db import AccountModel, engine  # noqa: E402
from core.db import MuseAttempt  # noqa: E402


def walk(node, hits, key_parent="root"):
    """递归收集所有 (path, http_status, outcome) 以及 403 出现处。"""
    if isinstance(node, dict):
        for key, value in node.items():
            if key in ("http_status", "outcome", "status_code", "result_code"):
                hits.setdefault(key_parent, []).append((key, value))
            walk(value, hits, f"{key_parent}.{key}" if isinstance(value, (dict, list)) else key_parent)
    elif isinstance(node, list):
        for item in node:
            walk(item, hits, key_parent)


with Session(engine) as session:
    accounts = session.exec(select(AccountModel)).all()
    attempts = session.exec(select(MuseAttempt)).all()

print(f"账号 {len(accounts)} 个，尝试记录 {len(attempts)} 条\n")

for row in attempts:
    payload = {}
    try:
        payload = json.loads(row.public_json or "{}")
    except Exception:  # noqa: BLE001
        pass

    email = row.email or payload.get("email", "?")
    print(f"=== {email} ===")
    print(f"  stage            : {row.stage}")
    print(f"  completion_submitted: {row.completion_submitted}")
    print(f"  result_code      : {payload.get('result_code')}")
    print(f"  http_status      : {payload.get('http_status')}")
    print(f"  credentials_cipher: {'已存' if row.credentials_cipher else '空'}")
    print(f"  evidence_cipher  : {'已存' if row.evidence_cipher else '空'}")

    text = json.dumps(payload, ensure_ascii=False)
    print(f"  出现 403        : {'是' if '403' in text else '否'}")
    print(f"  出现 registrationBlocked: {'是' if 'registrationBlocked' in text or 'registration_blocked' in text else '否'}")
    access = payload.get("access") or {}
    print(f"  age / geo        : {access.get('age_verification')} / {access.get('geo_access')}")
    print(f"  terms / activation: {access.get('terms')} / {access.get('activation')}")
    print()

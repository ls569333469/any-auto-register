"""定位 Muse 尝试记录里出现 403 的具体接口与响应片段。"""
import json
import sys

sys.path.insert(0, "/opt/muse")

from sqlmodel import Session, select  # noqa: E402

from core.db import MuseAttempt, engine  # noqa: E402


def find_403(node, path="root"):
    found = []
    if isinstance(node, dict):
        for key, value in node.items():
            if key in ("http_status", "status_code", "status") and str(value) in ("403", "403 "):
                found.append((path, "status", value))
            if isinstance(value, str) and "403" in value and len(value) < 400:
                found.append((path, "text", value[:200]))
            found.extend(find_403(value, f"{path}.{key}"))
    elif isinstance(node, list):
        for index, item in enumerate(node):
            found.extend(find_403(item, f"{path}[{index}]"))
    return found


with Session(engine) as session:
    rows = session.exec(select(MuseAttempt)).all()

print("尝试记录数:", len(rows))
for row in rows:
    payload = {}
    try:
        payload = json.loads(row.public_json or "{}")
    except Exception:  # noqa: BLE001
        pass
    hits = find_403(payload)
    if not hits:
        continue
    print(f"\n=== {row.email} ===")
    for path, kind, value in hits[:8]:
        print(f"  {kind:6} {path}")
        print(f"         {str(value)[:180]}")

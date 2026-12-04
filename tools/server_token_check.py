"""检查存储凭据里的 token 类型与有效期，判断 401 是否因为过期。"""
import sys
from datetime import datetime, timezone

sys.path.insert(0, "/opt/muse")

from sqlmodel import Session, select  # noqa: E402

from core.db import MuseAttempt, engine  # noqa: E402
from platforms.muse import app_storage  # noqa: E402

with Session(engine) as session:
    rows = session.exec(select(MuseAttempt)).all()

for row in rows:
    credentials = app_storage.recoverable_credentials(row)
    print(f"=== {row.email} ===")
    if not credentials:
        print("  无凭据")
        continue
    keys = sorted(credentials.keys())
    print("  凭据字段:", ", ".join(keys))
    print("  expires_in:", credentials.get("expires_in"))
    print("  created_at:", row.created_at)
    now = datetime.now(timezone.utc)
    created = row.created_at
    if created is not None:
        if created.tzinfo is None:
            created = created.replace(tzinfo=timezone.utc)
        print("  已过去:", round((now - created).total_seconds() / 60, 1), "分钟")
    for key in ("abra_access_token", "frl_access_token"):
        token = credentials.get(key) or ""
        print(f"  {key}: {'有' if token else '无'} 长度={len(token)}")
    print()

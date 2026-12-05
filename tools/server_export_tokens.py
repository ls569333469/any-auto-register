"""从服务器库导出指定账号的 token（供本机用 MuMu 身份对照查询）。"""
import json
import sys

sys.path.insert(0, "/opt/muse")

from sqlmodel import Session, select  # noqa: E402

from core.db import MuseAttempt, engine  # noqa: E402
from platforms.muse import app_storage  # noqa: E402

TARGETS = sys.argv[1:] or ["44wpc0b4uw@fluix.qzz.io"]
OUT = "/root/tokens.json"

with Session(engine) as session:
    rows = session.exec(select(MuseAttempt)).all()

payload = {}
for row in rows:
    if row.email not in TARGETS:
        continue
    credentials = app_storage.recoverable_credentials(row) or {}
    public = json.loads(row.public_json or "{}") if row.public_json else {}
    payload[row.email] = {
        "abra": credentials.get("abra_access_token") or "",
        "frl": credentials.get("frl_access_token") or "",
        "server_device_id": public.get("device_id") or row.device_id or "",
    }

open(OUT, "w", encoding="utf-8").write(json.dumps(payload, ensure_ascii=False, indent=2))
print("导出:", ", ".join(payload.keys()) or "无匹配账号")

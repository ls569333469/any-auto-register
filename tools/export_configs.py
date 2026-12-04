"""导出本机 SQLite 的 configs 表为 JSON，用于迁移到服务器。"""
import json
import sys
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT))

from sqlmodel import Session, select  # noqa: E402

from core.config_store import ConfigItem, engine  # noqa: E402

OUT = Path(r"D:/systemCache/configs-export.json")

with Session(engine) as session:
    rows = session.exec(select(ConfigItem)).all()

payload = {row.key: str(row.value or "") for row in rows}
OUT.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
print("导出配置项:", len(payload))
print("文件:", OUT)
keys = ("muse_app_protocol_enabled", "proxy_management_provider", "registration_task_exit", "mail_provider")
for key in keys:
    print(f"  {key} = {payload.get(key, '(缺失)')}")

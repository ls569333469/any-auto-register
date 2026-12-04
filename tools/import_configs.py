"""把 configs-export.json 导入服务器本地 SQLite（configs 表）。"""
import json
import sys
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT))

from sqlmodel import Session  # noqa: E402

from core.config_store import ConfigItem, engine  # noqa: E402
from core.db import init_db  # noqa: E402

SOURCE = Path(sys.argv[1] if len(sys.argv) > 1 else "/root/configs.json")

init_db()
payload = json.loads(SOURCE.read_text(encoding="utf-8"))
print("待导入配置项:", len(payload))

with Session(engine) as session:
    for key, value in payload.items():
        item = session.get(ConfigItem, key)
        if item is None:
            session.add(ConfigItem(key=key, value=str(value or "")))
        else:
            item.value = str(value or "")
            session.add(item)
    session.commit()

with Session(engine) as session:
    count = len(session.exec(__import__("sqlmodel").select(ConfigItem)).all())

print("导入完成，当前配置项:", count)

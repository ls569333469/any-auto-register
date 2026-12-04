"""打印服务器上账号记录的真实结构，定位 Muse 状态字段所在位置。"""
import json
import sys

sys.path.insert(0, "/opt/muse")

from sqlmodel import Session, select  # noqa: E402

from core.db import AccountModel, engine  # noqa: E402

with Session(engine) as session:
    acc = session.exec(select(AccountModel)).first()

print("=== AccountModel 字段 ===")
print([c for c in acc.__class__.__model_fields__]) if hasattr(acc.__class__, "__model_fields__") else None

extra = acc.get_extra() if acc else {}
print("\n=== extra_json 顶层键 ===", list(extra.keys()))
print(json.dumps(extra, ensure_ascii=False, indent=2)[:1200])

print("\n=== 数据库所有表 ===")
from sqlalchemy import inspect  # noqa: E402

inspector = inspect(engine)
for name in inspector.get_table_names():
    print(" ", name)

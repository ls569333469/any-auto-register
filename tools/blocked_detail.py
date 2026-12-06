"""挖 registrationBlocked 的服务端返回详情：有没有具体原因/提示。"""
import json
import sys
from pathlib import Path

PROJECT = Path(r"D:/Axiangmu/Snow Auto Register")
sys.path.insert(0, str(PROJECT))

from sqlmodel import Session, select  # noqa: E402

from core.db import MuseAttempt, engine  # noqa: E402


def main() -> int:
    with Session(engine) as session:
        rows = [r for r in session.exec(select(MuseAttempt)).all() if r.created_at]
    rows.sort(key=lambda r: r.created_at, reverse=True)

    shown = 0
    for row in rows:
        public = json.loads(row.public_json or "{}")
        if str(public.get("result_code") or "") != "registrationBlocked":
            continue
        print(f"=== {row.created_at.strftime('%H:%M:%S')} {row.email[:26]}")
        print(f"    stage={row.stage}  device={str(public.get('device_id'))[:8]}")
        # 打印除凭证之外的字段
        for key, value in public.items():
            if any(secret in key.lower() for secret in ("token", "secret", "password", "cookie")):
                continue
            text = json.dumps(value, ensure_ascii=False) if not isinstance(value, str) else value
            if len(text) > 220:
                text = text[:220] + "…"
            print(f"      {key} = {text}")
        shown += 1
        if shown >= 2:
            break
    if not shown:
        print("没有 registrationBlocked 记录")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

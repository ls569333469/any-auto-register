"""查最近批次进度与参数。"""
import json
import sys
from pathlib import Path

PROJECT = Path(r"D:/Axiangmu/Snow Auto Register")
sys.path.insert(0, str(PROJECT))

from sqlmodel import Session, select  # noqa: E402

from core.db import engine  # noqa: E402
from platforms.muse.batch import MuseBatch  # noqa: E402


def main() -> int:
    with Session(engine) as session:
        rows = sorted(session.exec(select(MuseBatch)).all(), key=lambda b: b.id, reverse=True)[:3]
    for batch in rows:
        params = json.loads(batch.params_json or "{}")
        print(f"批次{batch.id}: state={batch.state}  "
              f"提交{batch.submitted} 完成{batch.completed} 成功{batch.success} "
              f"命中{batch.gated} 失败{batch.failed}")
        keys = ("stop_on_age_gate", "require_open_window", "interval_seconds",
                "max_failures", "max_gate_retries")
        print("   " + "  ".join(f"{k}={params.get(k)}" for k in keys))
        print(f"   last_error={str(batch.last_error or '')[:90]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

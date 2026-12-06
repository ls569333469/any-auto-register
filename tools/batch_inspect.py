"""检查批次参数与目录，并停止运行中的批次。"""
import json
import sys
from pathlib import Path

PROJECT = Path(r"D:/Axiangmu/Snow Auto Register")
sys.path.insert(0, str(PROJECT))

from sqlmodel import Session, select  # noqa: E402

from core.db import engine  # noqa: E402
from platforms.muse.batch import MuseBatch, stop_batch  # noqa: E402


def main() -> int:
    with Session(engine) as session:
        rows = sorted(session.exec(select(MuseBatch)).all(), key=lambda b: b.id, reverse=True)
    print("最近 6 个批次的 module_url：")
    for batch in rows[:6]:
        params = json.loads(batch.params_json or "{}")
        print(f"  批次{batch.id}: state={batch.state:9} "
              f"module_url={params.get('muse_module_url')!r} "
              f"成功{batch.success} 命中{batch.gated}")

    running = [b for b in rows if b.state == "running"]
    if running:
        print(f"\n停止 {len(running)} 个运行中批次: {[b.id for b in running]}")
        for batch in running:
            stop_batch(batch.id)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

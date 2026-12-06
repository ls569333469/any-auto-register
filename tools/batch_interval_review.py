"""统计历史批次的参数与结果，用于复盘「节奏 vs 命中率」。"""
import csv
import glob
import json
import os
import re
import sys
from pathlib import Path

PROJECT = Path(r"D:/Axiangmu/Snow Auto Register")
sys.path.insert(0, str(PROJECT))

from sqlmodel import Session, select  # noqa: E402

from core.db import engine  # noqa: E402
from platforms.muse.batch import MuseBatch  # noqa: E402


def main() -> int:
    with Session(engine) as session:
        batches = {b.id: b for b in session.exec(select(MuseBatch)).all()}

    rows_out = []
    for path in glob.glob(str(PROJECT / "outputs/muse-batch-*.csv")):
        num = re.search(r"muse-batch-(\d+)\.csv", path)
        if not num:
            continue
        bid = int(num.group(1))
        with open(path, encoding="utf-8") as handle:
            rows = list(csv.DictReader(handle))
        if not rows:
            continue
        ok = sum(1 for r in rows if (r.get("vm") or "").strip().lower() == "true")
        gate = sum(1 for r in rows if (r.get("age_state") or "").strip() == "REQUIRED")
        batch = batches.get(bid)
        params = json.loads(batch.params_json or "{}") if batch else {}
        rows_out.append({
            "id": bid,
            "interval": params.get("interval_seconds"),
            "count": params.get("count"),
            "rows": len(rows),
            "ok": ok,
            "gate": gate,
            "stop_gate": params.get("stop_on_age_gate"),
        })

    print(f"{'批次':>5} {'间隔(s)':>8} {'目标':>5} {'实跑':>5} {'成功':>5} {'命中':>5} {'命中即停':>8} 命中率")
    for r in sorted(rows_out, key=lambda x: x["id"]):
        rate = (r["gate"] / r["rows"] * 100) if r["rows"] else 0
        print(f"{r['id']:>5} {str(r['interval']):>8} {str(r['count']):>5} "
              f"{r['rows']:>5} {r['ok']:>5} {r['gate']:>5} {str(r['stop_gate']):>8} {rate:>5.0f}%")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

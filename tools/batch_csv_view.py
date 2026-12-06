"""查看批次 CSV 的逐单结果，判断「先放行几个、之后连续命中」的规律。"""
import csv
import glob
import sys
from pathlib import Path

PROJECT = Path(r"D:/Axiangmu/Snow Auto Register")
BATCH = sys.argv[1] if len(sys.argv) > 1 else "33"


def main() -> int:
    path = PROJECT / "outputs" / f"muse-batch-{BATCH}.csv"
    rows = list(csv.DictReader(open(path, encoding="utf-8")))
    print(f"批次 {BATCH}：{len(rows)} 条")
    print(f"{'序':>3}  {'时间':8} {'邮箱':28} {'年龄态':12} {'waitlist':11} vm")
    for row in rows:
        seq = row.get("seq") or ""
        time_part = (row.get("time") or "")[11:]
        email = (row.get("email") or "")[:26]
        age = str(row.get("age_state") or "")[:10]
        wait = str(row.get("waitlist") or "")[:10]
        print(f"{seq:>3}  {time_part:8} {email:28} {age:12} {wait:11} {row.get('vm')}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

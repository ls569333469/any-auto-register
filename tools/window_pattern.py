"""分析历史成功时刻，寻找窗口开启规律（间隔、时长、周期）。"""
import json
import sys
from datetime import timedelta
from pathlib import Path

PROJECT = Path(r"D:/Axiangmu/Snow Auto Register")
sys.path.insert(0, str(PROJECT))

from sqlmodel import Session, select  # noqa: E402

from core.db import MuseAttempt, engine  # noqa: E402

GAP_MIN = 3.0  # 相邻成功间隔超过此值视为「新窗口」（分钟）


def main() -> int:
    with Session(engine) as session:
        rows = [r for r in session.exec(select(MuseAttempt)).all() if r.created_at]
    rows.sort(key=lambda r: r.created_at)

    ok_times = []
    for row in rows:
        public = json.loads(row.public_json or "{}")
        if (public.get("activation_snapshot") or {}).get("has_provisioned_vm") is True:
            ok_times.append(row.created_at)

    if not ok_times:
        print("没有成功记录")
        return 1

    # 切分窗口
    windows = []
    current = [ok_times[0]]
    for prev, cur in zip(ok_times, ok_times[1:]):
        if (cur - prev).total_seconds() / 60 > GAP_MIN:
            windows.append(current)
            current = [cur]
        else:
            current.append(cur)
    windows.append(current)

    print(f"共 {len(ok_times)} 次成功，切成 {len(windows)} 个窗口（相邻间隔 >{GAP_MIN} 分钟视为新窗口）\n")
    print(f"{'窗口':>4} {'开始(UTC)':16} {'时长':>6} {'数量':>4} {'距上个窗口':>10}")
    prev_start = None
    gaps = []
    for idx, win in enumerate(windows, 1):
        start, end = win[0], win[-1]
        dur = (end - start).total_seconds() / 60
        gap_text = ""
        if prev_start is not None:
            gap = (start - prev_start).total_seconds() / 60
            gaps.append(gap)
            gap_text = f"{gap:.0f} 分钟"
        prev_start = start
        print(f"{idx:>4} {start.strftime('%m-%d %H:%M:%S')} {dur:>5.0f}m {len(win):>4} {gap_text:>10}")

    if gaps:
        print(f"\n窗口间隔：最小 {min(gaps):.0f} 分钟，最大 {max(gaps):.0f} 分钟，"
              f"平均 {sum(gaps)/len(gaps):.0f} 分钟")
        print(f"窗口时长平均 {sum((w[-1]-w[0]).total_seconds()/60 for w in windows)/len(windows):.1f} 分钟")
        print(f"单窗口成功数平均 {len(ok_times)/len(windows):.1f} 个")

    # 按小时分布
    print("\n按 UTC 小时分布（窗口开启次数）：")
    buckets = {}
    for win in windows:
        hour = win[0].strftime("%H")
        buckets[hour] = buckets.get(hour, 0) + 1
    for hour in sorted(buckets):
        bar = "#" * buckets[hour]
        print(f"  {hour}:00  {bar} ({buckets[hour]})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

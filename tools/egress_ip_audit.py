"""查每个账号的实际出口 IP，验证「是否所有注册都来自同一个 IP」。"""
import json
import sys
from collections import Counter
from pathlib import Path

PROJECT = Path(r"D:/Axiangmu/Snow Auto Register")
sys.path.insert(0, str(PROJECT))

from sqlmodel import Session, select  # noqa: E402

from core.db import MuseAttempt, engine  # noqa: E402


def main() -> int:
    with Session(engine) as session:
        rows = [r for r in session.exec(select(MuseAttempt)).all() if r.created_at]
    rows.sort(key=lambda r: r.created_at)

    ips = Counter()
    samples = []
    for row in rows:
        public = json.loads(row.public_json or "{}")
        exit_info = public.get("registration_exit") or {}
        ip = str(exit_info.get("ip") or "")
        country = str(exit_info.get("country") or "")
        if not ip:
            continue
        ips[ip] += 1
        samples.append((row.created_at, row.email, ip, country,
                        str(public.get("result_code") or "")[:30]))

    print(f"有出口记录的账号: {len(samples)} 个")
    print(f"**不同出口 IP 数: {len(ips)}**\n")

    print("出现次数最多的 IP（前 10）：")
    for ip, n in ips.most_common(10):
        print(f"  {ip:20} {n:4} 次")

    countries = Counter(c for _, _, _, c, _ in samples)
    print(f"\n国家分布: {dict(countries)}")

    print("\n最近 12 个账号的出口 IP 与结果：")
    for t, email, ip, country, code in samples[-12:]:
        print(f"  {t.strftime('%H:%M:%S')} {ip:18} {country} {email[:22]:24} {code}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

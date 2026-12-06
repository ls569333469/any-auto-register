"""按邮箱域名统计今天的使用量与成功数，找出还有额度的域名。

依据 docs/60 坑 2：单域名只有 2~6 个额度，用完就长期拦截。
"""
import json
import sys
from collections import defaultdict
from pathlib import Path

PROJECT = Path(r"D:/Axiangmu/Snow Auto Register")
sys.path.insert(0, str(PROJECT))

from sqlmodel import Session, select  # noqa: E402

from core.db import MuseAttempt, engine  # noqa: E402


def main() -> int:
    with Session(engine) as session:
        rows = [r for r in session.exec(select(MuseAttempt)).all() if r.created_at]
    rows.sort(key=lambda r: r.created_at)

    today = [r for r in rows if r.created_at.strftime("%m-%d") == "12-06"]
    stats = defaultdict(lambda: {"tried": 0, "created": 0, "blocked": 0, "domain": ""})

    for row in today:
        email = row.email or ""
        if "@" not in email:
            continue
        domain = email.split("@")[-1].lower()
        public = json.loads(row.public_json or "{}")
        code = str(public.get("result_code") or "")
        bucket = stats[domain]
        bucket["domain"] = domain
        bucket["tried"] += 1
        if code.startswith("created"):
            bucket["created"] += 1
        if code == "registrationBlocked":
            bucket["blocked"] += 1

    print(f"今天共 {len(today)} 次尝试，涉及 {len(stats)} 个域名\n")
    print(f"{'域名':32} {'尝试':>4} {'建号成功':>6} {'被拒':>4}  状态")
    print("-" * 72)
    for domain, s in sorted(stats.items(), key=lambda kv: -kv[1]["tried"]):
        if s["created"] > 0:
            state = f"✅ 有效（{s['created']} 个额度已用）"
        elif s["tried"] >= 2:
            state = "⛔ 已耗尽"
        else:
            state = "❓ 只试过 1 次"
        print(f"{domain:32} {s['tried']:>4} {s['created']:>6} {s['blocked']:>4}  {state}")

    # 只试过 1 次且失败的域名（可能还有额度）
    fresh = [d for d, s in stats.items() if s["tried"] <= 1 and s["created"] == 0]
    print(f"\n只试过 ≤1 次、尚未确认额度的域名: {len(fresh)} 个")
    for d in fresh[:20]:
        print(f"  {d}")

    # mail.td 现在可用的域名里，哪些今天没用过
    try:
        import requests
        from core.config_store import config_store
        token = config_store.get_all().get("mailtd_api_token") or ""
        resp = requests.get("https://mail.td/api/domains",
                            headers={"Authorization": "Bearer " + token}, timeout=20)
        available = [d["domain"].lower() for d in (resp.json().get("domains") or [])
                     if d.get("domain")]
        unused = [d for d in available if d not in stats or stats[d]["tried"] == 0]
        print(f"\nmail.td 可用域名 {len(available)} 个，今天完全没用过的: {len(unused)} 个")
        for d in unused:
            print(f"  ✅ {d}  （全新额度）")
    except Exception as exc:  # noqa: BLE001
        print(f"\nmail.td 域名查询失败: {type(exc).__name__}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

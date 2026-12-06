"""方案 C：用今天从未用过的 mail.td 域名，按 docs/60 的 40 秒间隔各投 1 个。

目的：判定 registrationBlocked 是「域名额度耗尽」还是「APK 通道另有原因（attestation）」。
  若某个域名投出 created → 域名额度假设成立，时间可解
  若三个域名全 blocked → APK 通道另有原因
"""
import sys
import time
from pathlib import Path

PROJECT = Path(r"D:/Axiangmu/Snow Auto Register")
sys.path.insert(0, str(PROJECT))

import requests  # noqa: E402
from sqlmodel import Session, select  # noqa: E402

from core.config_store import config_store  # noqa: E402
from core.db import MuseAttempt, engine  # noqa: E402

API = "http://127.0.0.1:8000"
NO_PROXY = {"http": None, "https": None}
DOMAINS = ["end.tw", "6n9.net", "sugtbt.com"]
GAP = 40  # docs/60 坑 3：30~40 秒


def run_one(domain: str) -> str:
    config_store.set("mailtd_domain", domain)
    print(f"  [域={domain}] 已设置，开始投放…", flush=True)
    resp = requests.post(f"{API}/api/muse/batches",
                         json={"params": {"count": 1, "interval_seconds": 600,
                                          "muse_module_url": "http://127.0.0.1:18081"},
                               "autostart": True},
                         timeout=40, proxies=NO_PROXY)
    batch_id = resp.json()["id"]
    deadline = time.time() + 300
    while time.time() < deadline:
        time.sleep(12)
        info = requests.get(f"{API}/api/muse/batches/{batch_id}",
                            timeout=20, proxies=NO_PROXY).json()
        if info.get("state") in ("finished", "stopped", "failed"):
            break
    with Session(engine) as session:
        rows = [r for r in session.exec(select(MuseAttempt)).all() if r.created_at]
    rows.sort(key=lambda r: r.created_at, reverse=True)
    if not rows:
        return f"{domain}: 无记录"
    row = rows[0]
    import json as _json
    public = _json.loads(row.public_json or "{}")
    code = str(public.get("result_code") or "?")
    email = row.email or "?"
    from_email = email.split("@")[-1] if "@" in email else "?"
    return f"{domain}: {code}  ({email}  实际域={from_email})"


def main() -> int:
    print("开始前先清空 mailtd_domain 的残留并确认后端在线")
    try:
        print("后端:", requests.get(f"{API}/api/config", timeout=15, proxies=NO_PROXY).status_code)
    except Exception as exc:  # noqa: BLE001
        print("后端不可用:", type(exc).__name__)
        return 1

    results = []
    for idx, domain in enumerate(DOMAINS, 1):
        print(f"\n=== 第 {idx}/{len(DOMAINS)} 个域名: {domain}")
        results.append(run_one(domain))
        if idx < len(DOMAINS):
            print(f"  等待 {GAP} 秒（docs/60 建议间隔）…", flush=True)
            time.sleep(GAP)

    print("\n" + "=" * 64)
    print("结果：")
    for line in results:
        print("  " + line)
    created = sum(1 for line in results if "created" in line)
    blocked = sum(1 for line in results if "registrationBlocked" in line)
    print(f"\n建号成功 {created}/{len(DOMAINS)}，被拒 {blocked}/{len(DOMAINS)}")
    if created > 0:
        print("→ 域名额度假设成立：刷新域名 + 轮换即可产出")
    else:
        print("→ 三个全新域名全被拒：APK 通道另有原因（非域名额度）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

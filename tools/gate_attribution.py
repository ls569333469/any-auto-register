"""按维度归因「放行 vs 被年龄门拦」，找出限流到底挂在哪个维度上。

维度：设备身份 / 邮箱域名 / 出口 IP（及 C 段）/ 建号小时 / 邮箱服务商
"""
import collections
import json
import sys
from pathlib import Path

PROJECT = Path(r"D:/Axiangmu/Snow Auto Register")
sys.path.insert(0, str(PROJECT))

from sqlmodel import Session, select  # noqa: E402

from core.db import MuseAttempt, engine  # noqa: E402


def bucket(snapshot: dict) -> str:
    if snapshot.get("has_provisioned_vm") is True:
        return "放行"
    ccv = str(snapshot.get("ccv_status") or "").lower()
    if ccv and ccv != "not_required":
        return "年龄门"
    if str(snapshot.get("waitlist_status") or "").lower() == "waitlisted":
        return "候补"
    return "其它"


def main() -> int:
    with Session(engine) as session:
        rows = session.exec(select(MuseAttempt)).all()

    dims = {
        "设备": collections.defaultdict(collections.Counter),
        "邮箱域名": collections.defaultdict(collections.Counter),
        "出口IP_C段": collections.defaultdict(collections.Counter),
        "服务商": collections.defaultdict(collections.Counter),
        "小时(UTC)": collections.defaultdict(collections.Counter),
    }
    for row in rows:
        if not row.created_at:
            continue
        public = json.loads(row.public_json or "{}")
        snapshot = public.get("activation_snapshot") or {}
        result = bucket(snapshot)
        device = str(public.get("device_id") or row.device_id or "?")[:14]
        domain = (row.email or "?").split("@")[-1]
        ip = (public.get("registration_exit") or {}).get("ip") or "?"
        c_seg = ".".join(str(ip).split(".")[:3]) if ip != "?" else "?"
        provider = "mailtd" if domain.endswith(("nqmo.com", "end.tw", "uuf.me")) else "其它"
        hour = row.created_at.strftime("%m-%d %H")

        dims["设备"][device][result] += 1
        dims["邮箱域名"][domain][result] += 1
        dims["出口IP_C段"][c_seg][result] += 1
        dims["服务商"][provider][result] += 1
        dims["小时(UTC)"][hour][result] += 1

    for name in ("设备", "服务商", "邮箱域名", "出口IP_C段", "小时(UTC)"):
        print(f"\n===== {name} =====")
        print(f"{'取值':26}{'放行':>6}{'年龄门':>8}{'候补':>6}{'其它':>6}{'放行率':>8}")
        items = sorted(dims[name].items(), key=lambda kv: -sum(kv[1].values()))
        for value, counter in items[:12]:
            total = sum(counter.values())
            rate = counter["放行"] / total * 100 if total else 0
            print(f"{str(value)[:24]:26}{counter['放行']:>6}{counter['年龄门']:>8}"
                  f"{counter['候补']:>6}{counter['其它']:>6}{rate:>7.0f}%")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

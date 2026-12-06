"""对比「放行」与「被年龄门拦」账号的注册资料（生日/年龄/姓名/region），找触发条件。

重点：生日是客户端完全可控的字段，若与 ccv 触发相关，就能在注册时避开。
"""
import csv
import glob
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

PROJECT = Path(r"D:/Axiangmu/Snow Auto Register")
sys.path.insert(0, str(PROJECT))

from sqlmodel import Session, select  # noqa: E402

from core.db import MuseAttempt, engine  # noqa: E402


def batch_params() -> dict:
    """从批次 CSV 反推每个账号的 birth_year 等（CSV 有 name/age_years 列）。"""
    info = {}
    for path in glob.glob(str(PROJECT / "outputs/muse-batch-*.csv")):
        try:
            with open(path, encoding="utf-8") as handle:
                for row in csv.DictReader(handle):
                    email = (row.get("email") or "").strip().lower()
                    if email:
                        info[email] = {
                            "batch": Path(path).stem.split("-")[-1],
                            "name": row.get("name"),
                            "age_years": row.get("age_years"),
                            "age_state": row.get("age_state"),
                        }
        except Exception:  # noqa: BLE001
            continue
    return info


def main() -> int:
    known = batch_params()
    with Session(engine) as session:
        rows = session.exec(select(MuseAttempt)).all()

    groups = defaultdict(list)
    for row in rows:
        email = (row.email or "").strip().lower()
        if not email:
            continue
        public = json.loads(row.public_json or "{}")
        snapshot = public.get("activation_snapshot") or {}
        if snapshot.get("has_provisioned_vm") is True:
            kind = "放行"
        elif str(snapshot.get("ccv_status") or "").lower() not in ("", "not_required"):
            kind = "年龄门"
        else:
            continue
        profile = public.get("profile") or {}
        groups[kind].append({
            "email": email,
            "birthdate": profile.get("birthdate") or public.get("muse_birthdate") or "",
            "region": public.get("send_otp_region"),
            "meta": known.get(email, {}),
        })

    for kind in ("放行", "年龄门"):
        items = groups[kind]
        print(f"\n===== {kind}：{len(items)} 个 =====")
        years = Counter()
        ages = Counter()
        regions = Counter()
        for item in items:
            birth = str(item["birthdate"])
            if len(birth) >= 4 and birth[:4].isdigit():
                years[birth[:4]] += 1
            age = item["meta"].get("age_years")
            if age:
                ages[str(age)] += 1
            regions[str(item["region"])] += 1
        print("  出生年份分布:", dict(sorted(years.items())))
        print("  年龄(岁)分布 :", dict(sorted(ages.items())))
        print("  region 分布 :", dict(regions))
        print("  样例:", [(i["email"][:22], i["birthdate"], i["meta"].get("age_years")) for i in items[:5]])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

"""查 registrationBlocked 账号到底有没有带 attestation。"""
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
    rows.sort(key=lambda r: r.created_at, reverse=True)

    stats = Counter()
    print("最近 15 个 registrationBlocked 账号的 attestation 情况：\n")
    shown = 0
    for row in rows:
        public = json.loads(row.public_json or "{}")
        if str(public.get("result_code") or "") != "registrationBlocked":
            continue
        source = public.get("attestation_challenge_source")
        identity = public.get("device_identity")
        has_idfaymh = bool(public.get("id_for_aymh"))
        stats[f"challenge={source}"] += 1
        stats[f"identity={'有' if identity else '无'}"] += 1
        if shown < 15:
            print(f"  {row.created_at.strftime('%H:%M:%S')} {row.email[:24]:26} "
                  f"challenge={str(source):8} identity={'有' if identity else '无'}  "
                  f"id_for_aymh={'有' if has_idfaymh else '无'}")
            shown += 1

    print("\n统计：")
    for key, n in stats.most_common():
        print(f"  {key:26} {n}")

    # 对比成功的账号
    print("\n对比：最近 5 个建号成功(created*)的账号：")
    shown = 0
    for row in rows:
        public = json.loads(row.public_json or "{}")
        code = str(public.get("result_code") or "")
        if not code.startswith("created"):
            continue
        print(f"  {row.created_at.strftime('%H:%M:%S')} {row.email[:24]:26} "
              f"code={code:36} challenge={str(public.get('attestation_challenge_source')):8} "
              f"identity={'有' if public.get('device_identity') else '无'}")
        shown += 1
        if shown >= 5:
            break
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

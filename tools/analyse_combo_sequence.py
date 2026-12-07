"""按 (出口IP, 邮箱域名) 组合分组，统计组内第几次尝试开始出现年龄门。

目的：验证「年龄门 = 同一组合累计第 N 次」这个假设，看 N 是否稳定。
"""
import json
import sys
from collections import defaultdict
from pathlib import Path

PROJECT = Path(r"D:/Axiangmu/Snow Auto Register")
sys.path.insert(0, str(PROJECT))

from sqlmodel import Session, select  # noqa: E402

from core.db import MuseAttempt, engine  # noqa: E402

RESULT_SHORT = {
    "created_waitlisted": "可用",
    "created": "建号",
    "created_age_verification_required": "年龄门",
    "registrationBlocked": "403",
}


def main() -> int:
    with Session(engine) as session:
        rows = [r for r in session.exec(select(MuseAttempt)).all() if r.created_at]
    rows.sort(key=lambda r: r.created_at)

    groups = defaultdict(list)
    for r in rows:
        public = json.loads(r.public_json or "{}")
        code = str(public.get("result_code") or "")
        if not code:
            continue
        exit_info = public.get("registration_exit") or {}
        ip = str(exit_info.get("ip") or "")
        email = r.email or ""
        domain = email.split("@")[-1].lower() if "@" in email else ""
        if not ip or not domain:
            continue
        groups[(ip, domain)].append({
            "t": r.created_at,
            "result": code,
            "short": RESULT_SHORT.get(code, code[:8]),
            "email": email,
            "vm": bool(public.get("vm_ws_url")),
        })

    # 只看出现 >=3 次的组合（能看出序列规律）
    multi = {k: v for k, v in groups.items() if len(v) >= 3}
    print(f"组合总数: {len(groups)}   出现≥3次的组合: {len(multi)}\n")

    print("=" * 92)
    print("每个 (IP, 域名) 组合的尝试序列（第N次 → 结果）")
    print("=" * 92)
    # 按组内首次时间排序
    for (ip, domain), seq in sorted(multi.items(), key=lambda kv: kv[1][0]["t"], reverse=True)[:18]:
        if len(seq) > 12:
            seq = seq[:12]
        chain = " → ".join(f"{i+1}:{s['short']}" for i, s in enumerate(seq))
        print(f"{ip:17} {domain:14} {chain}")

    # 统计：组内第几次首次出现年龄门
    print()
    print("=" * 92)
    print("各组「首次出现年龄门」的位置")
    print("=" * 92)
    first_gate = []
    for (ip, domain), seq in groups.items():
        for i, s in enumerate(seq):
            if s["result"] == "created_age_verification_required":
                first_gate.append(i + 1)   # 第几次
                break
    if first_gate:
        from collections import Counter
        c = Counter(first_gate)
        print(f"  共 {len(first_gate)} 个组出现过年龄门")
        for pos, n in sorted(c.items()):
            print(f"    第 {pos:2} 次首次出现年龄门: {n} 组")

    # 统计：组内第几次首次出现 403
    print()
    first_403 = []
    for (ip, domain), seq in groups.items():
        for i, s in enumerate(seq):
            if s["result"] == "registrationBlocked":
                first_403.append(i + 1)
                break
    if first_403:
        from collections import Counter
        c = Counter(first_403)
        print(f"  共 {len(first_403)} 个组出现过 403")
        for pos, n in sorted(c.items()):
            print(f"    第 {pos:2} 次首次出现 403: {n} 组")

    # 统计：组内可用账号出现在第几次
    print()
    print("=" * 92)
    print("可用账号出现在组内第几次")
    print("=" * 92)
    from collections import Counter
    usable_pos = Counter()
    for (ip, domain), seq in groups.items():
        for i, s in enumerate(seq):
            if s["vm"]:
                usable_pos[i + 1] += 1
    for pos, n in sorted(usable_pos.items()):
        print(f"  第 {pos:2} 次: {n} 个可用账号")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

"""对比两条 Muse 尝试记录（干净 vs 命中），列出业务字段差异。"""
import json
import sys
from pathlib import Path

PROJECT = Path(r"D:/Axiangmu/Snow Auto Register")
sys.path.insert(0, str(PROJECT))

from sqlmodel import Session, select  # noqa: E402

from core.db import MuseAttempt, engine  # noqa: E402

NOISY = ("token", "tfrl", "password", "cipher", "signature", "proof", "evidence")


def flatten(obj, prefix="") -> dict:
    out = {}
    if isinstance(obj, dict):
        for key, value in obj.items():
            out.update(flatten(value, f"{prefix}{key}."))
    elif isinstance(obj, list):
        out[prefix.rstrip(".")] = f"[{len(obj)} items]"
    else:
        out[prefix.rstrip(".")] = obj
    return out


def main() -> int:
    clean_email = sys.argv[1]
    gated_email = sys.argv[2]
    with Session(engine) as session:
        rows = session.exec(select(MuseAttempt)).all()

    def pick(email):
        hits = [r for r in rows if (r.email or "") == email]
        return hits[-1] if hits else None

    clean, gated = pick(clean_email), pick(gated_email)
    if not clean or not gated:
        print("未找到记录")
        return 1

    for label, row in (("CLEAN", clean), ("GATED", gated)):
        public = json.loads(row.public_json or "{}")
        print(f"\n=== {label} {row.email}")
        for key in ("access", "profile_source", "profile_validation", "registration_result"):
            if key in public:
                print(f"  {key}: {json.dumps(public[key], ensure_ascii=False)[:300]}")

    cf = flatten(json.loads(clean.public_json or "{}"))
    gf = flatten(json.loads(gated.public_json or "{}"))
    print("\n=== 字段差异（排除敏感项） ===")
    for key in sorted(set(cf) | set(gf)):
        if any(token in key.lower() for token in NOISY):
            continue
        cv, gv = cf.get(key), gf.get(key)
        if cv != gv:
            print(f"  {key}: clean={str(cv)[:80]} | gated={str(gv)[:80]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

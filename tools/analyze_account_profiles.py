# -*- coding: utf-8 -*-
"""从 device-reset 备份里提取每个账号的 profile 字段，做通过/失败对比。"""
import re
import tarfile
from pathlib import Path

RESET_DIR = Path("outputs/device-reset")

FIELDS = [
    "email_address_prefill",
    "profile_name",
    "has_hatch_access",
    "has_provisioned_vm",
    "age_confirmation_status",
    "age_verification_layout",
    "age_verification_methods",
    "waitlist_status",
    "waitlist_available",
    "is_pass_geogating",
    "is_geo_gated",
    "is_nda_required",
    "is_vm_type_selection_required",
    "has_accepted_tos",
    "has_completed_hatch_activation",
]


def parse_profile(raw: bytes) -> dict:
    """profile 是二进制 pref 格式：字段名与值以长度前缀分隔，按可打印串抽取。"""
    txt = "".join(chr(b) if 32 <= b <= 126 else "|" for b in raw)
    toks = [t for t in txt.split("|") if t]
    out = {}
    for f in FIELDS:
        # 找到字段名后，取后面第一个非空 token 作为值（布尔型可能为空）
        for i, t in enumerate(toks):
            if t == f:
                nxt = toks[i + 1] if i + 1 < len(toks) else ""
                # 下一个 token 若是另一个字段名，说明布尔值为空
                out[f] = "" if nxt in FIELDS else nxt
                break
    return out


def main() -> int:
    rows = []
    for bk in sorted(RESET_DIR.glob("*/prefs-before.tar")):
        stamp = bk.parent.name
        try:
            with tarfile.open(bk) as tf:
                for m in tf.getmembers():
                    if m.name.endswith(":aura_user_profile"):
                        uid = m.name.split(":")[0]
                        raw = tf.extractfile(m).read()
                        prof = parse_profile(raw)
                        prof["_uid"] = uid
                        prof["_backup"] = stamp
                        rows.append(prof)
        except Exception as exc:  # noqa: BLE001
            print(f"  {stamp}: 读取失败 {exc}")

    print(f"  共找到 {len(rows)} 个账号 profile\n")
    if not rows:
        return 1

    hdr = ["邮箱", "账号ID", "has_hatch_access", "has_provisioned_vm",
           "age_confirmation_status", "waitlist_status", "age_verification_layout", "结论"]
    print("  " + " | ".join(hdr))
    print("  " + "-" * 118)
    for r in rows:
        mail = r.get("email_address_prefill", "?")
        uid = r["_uid"]
        hatch = r.get("has_hatch_access", "")
        vm = r.get("has_provisioned_vm", "")
        acs = r.get("age_confirmation_status", "")
        wl = r.get("waitlist_status", "")
        avl = r.get("age_verification_layout", "")
        verdict = "通过" if vm else ("年龄门" if acs else "未知")
        cells = [mail[:30], uid, repr(hatch), repr(vm), acs or "-", wl or "-", avl or "-", verdict]
        print("  " + " | ".join(str(c) for c in cells))

    print("\n=== 逐字段全量（按账号）===")
    for r in rows:
        print(f"\n--- {r.get('email_address_prefill','?')}  ({r['_uid']}) [{r['_backup']}] ---")
        for f in FIELDS:
            v = r.get(f, "(无此字段)")
            print(f"    {f:32} = {repr(v)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

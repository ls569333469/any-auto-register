"""核查导出数据的完整性：凭据、VM 信息、设备身份是否都保存。"""
import glob
import json
import os
from collections import Counter
from pathlib import Path

PROJECT = Path(r"D:/Axiangmu/Snow Auto Register")


def main() -> int:
    path = sorted(glob.glob(str(PROJECT / "outputs/accounts-full-*.json")),
                  key=os.path.getmtime, reverse=True)[0]
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    print(f"文件: {os.path.basename(path)}  共 {len(data)} 个账号\n")

    checks = {
        "邮箱": lambda i: bool(i.get("email")),
        "abra_token": lambda i: bool((i.get("credentials") or {}).get("abra_access_token")),
        "密码": lambda i: bool((i.get("credentials") or {}).get("password")),
        "device_id": lambda i: bool(i.get("device_id")),
        "设备身份头": lambda i: bool((i.get("public") or {}).get("device_identity")),
        "VM 信息": lambda i: bool((i.get("public") or {}).get("activation_snapshot", {}).get("has_provisioned_vm")),
        "vm_ws_url": lambda i: bool((i.get("public") or {}).get("vm_ws_url")
                                    or (i.get("public") or {}).get("activation", {}).get("vm_ws_url")),
        "region": lambda i: bool(i.get("region")),
        "生日": lambda i: bool((i.get("public") or {}).get("muse_birthdate")
                              or (i.get("public") or {}).get("profile")),
    }
    print("字段完整性：")
    for name, test in checks.items():
        count = sum(1 for item in data if test(item))
        print(f"  {name:14} {count:4}/{len(data)}  ({count/len(data)*100:.0f}%)")

    # 可用账号的详细情况
    usable = [i for i in data if i.get("has_provisioned_vm") is True]
    print(f"\n可用账号 {len(usable)} 个，抽查第一个的全部字段：")
    if usable:
        item = usable[-1]
        print(f"  邮箱: {item['email']}")
        print(f"  建号: {item['created_at']}")
        print(f"  设备: {item['device_id']}")
        print(f"  凭据键: {list((item.get('credentials') or {}).keys())}")
        pub = item.get("public") or {}
        print(f"  public 键数: {len(pub)}")
        interesting = [k for k in pub if any(w in k for w in
                       ("vm", "token", "account", "assistant", "profile", "birth", "name"))]
        print(f"  相关键: {interesting[:12]}")
        for key in interesting[:6]:
            value = pub[key]
            text = json.dumps(value, ensure_ascii=False) if not isinstance(value, str) else value
            print(f"    {key} = {text[:100]}")

    # 各结果码对应的 vm 情况
    print("\n结果码 vs 可用性：")
    combo = Counter((str(i.get("result_code")), i.get("has_provisioned_vm")) for i in data)
    for (code, vm), n in combo.most_common(8):
        print(f"  {code:36} vm={str(vm):6} → {n} 个")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

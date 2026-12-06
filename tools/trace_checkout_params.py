"""挖 checkout/init 的 session_id / product_id 从哪来（反编译溯源）。"""
import re
from pathlib import Path

SOURCES = Path(r"C:/Users/ls569/Documents/deepseek-harness/default-workspace/muse-re/out/sources")


def find(name: str):
    for path in SOURCES.rglob(name):
        return path
    return None


def main() -> int:
    init_path = find("HatchCheckoutInitRequestJson.java")
    print("=== HatchCheckoutInitRequestJson 字段 ===")
    if init_path:
        text = init_path.read_text(encoding="utf-8", errors="ignore")
        for match in re.finditer(r"public final ([A-Za-z<>\[\]\.]+) ([a-z_0-9A-Za-z]+);", text):
            print(f"   {match.group(1):22} {match.group(2)}")

    print("\n=== 谁构造 HatchCheckoutInitRequestJson ===")
    for path in SOURCES.rglob("*.java"):
        try:
            text = path.read_text(encoding="utf-8", errors="ignore")
        except Exception:  # noqa: BLE001
            continue
        if "new HatchCheckoutInitRequestJson" in text:
            rel = str(path.relative_to(SOURCES))
            for match in re.finditer(r"new HatchCheckoutInitRequestJson\(([^;]{0,300})\)", text):
                print(f"   {rel}\n      ({match.group(1)[:260]})")

    print("\n=== ccv_params 相关字段（product/session 来源线索）===")
    for name in ("HatchAgeConfirmationScreenJson.java", "HatchCcvParamsJson.java"):
        path = find(name)
        if not path:
            continue
        text = path.read_text(encoding="utf-8", errors="ignore")
        print(f"   --- {name}")
        for match in re.finditer(r"public final ([A-Za-z<>\[\]\.]+) ([a-z_0-9A-Za-z]+);", text):
            print(f"       {match.group(1):24} {match.group(2)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

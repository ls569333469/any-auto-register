"""检查 HAR 文件内容（条目数、首条请求的 UA 与设备头）。"""
import glob
import json
import os
from pathlib import Path

PROJECT = Path(r"D:/Axiangmu/Snow Auto Register")


def main() -> int:
    files = sorted(glob.glob(str(PROJECT / "outputs/har/*.har")),
                   key=os.path.getmtime, reverse=True)
    print("HAR 文件数:", len(files))
    for path in files[:6]:
        try:
            data = json.load(open(path, encoding="utf-8"))
        except Exception as exc:  # noqa: BLE001
            print(" ", os.path.basename(path), "读取失败", type(exc).__name__)
            continue
        entries = data["log"]["entries"]
        first = entries[0] if entries else {}
        request = first.get("request", {})
        headers = {h["name"]: h["value"] for h in request.get("headers", [])}
        url = request.get("url", "")
        print(f"\n{os.path.basename(path)[:70]}")
        print(f"  条目数={len(entries)}  首条={request.get('method')} {url[:70]}")
        print(f"  UA={headers.get('User-Agent', '(无)')[:70]}")
        print(f"  设备头: " + ", ".join(k for k in headers if k.startswith("X-FB") or k.startswith("X-"))[:120])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

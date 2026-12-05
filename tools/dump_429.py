"""把所有 429 的 HAR 记录抽出来：时间、请求体、响应体、响应头，用于反查源码规则。"""
import glob
import json
from pathlib import Path

PROJECT = Path(r"D:/Axiangmu/Snow Auto Register")


def main() -> int:
    found = 0
    for path in glob.glob(str(PROJECT / "outputs/har/*.har")):
        try:
            data = json.load(open(path, encoding="utf-8"))
        except Exception:  # noqa: BLE001
            continue
        for entry in data["log"]["entries"]:
            if entry["response"]["status"] != 429:
                continue
            found += 1
            url = entry["request"]["url"].replace("https://hatch-api.meta.ai", "")
            started = entry.get("startedDateTime", "")
            req = (entry["request"].get("postData") or {}).get("text", "")
            resp = (entry["response"].get("content") or {}).get("text", "")
            headers = {h["name"]: h["value"] for h in entry["response"].get("headers", [])}
            print(f"\n[{found}] {started}  {url}")
            print("  请求体:", req[:220])
            print("  响应体:", resp[:300] if resp else "(空)")
            print("  响应头:", {k: str(v)[:40] for k in headers if k.lower().startswith(("x-", "content-type"))})
            print("  文件:", Path(path).name[:48])
    print(f"\n共 {found} 条 429")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

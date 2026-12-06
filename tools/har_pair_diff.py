"""对比两个 HAR：接口序列差异 + 请求体字段差异。"""
import json
import sys
from pathlib import Path


def load(path: str):
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    rows = []
    for entry in data["log"]["entries"]:
        url = entry["request"]["url"].replace("https://hatch-api.meta.ai", "")
        body = (entry["request"].get("postData") or {}).get("text", "")
        obj = {}
        if body.startswith("{"):
            try:
                obj = json.loads(body)
            except ValueError:
                obj = {}
        rows.append({"url": url.split("?")[0], "status": entry["response"]["status"], "body": obj})
    return rows


def main() -> int:
    left = load(sys.argv[1])
    right = load(sys.argv[2])
    lurls = [r["url"] for r in left]
    rurls = [r["url"] for r in right]
    print("A 序列:", lurls)
    print("B 序列:", rurls)
    print("\n仅 A 有:", [u for u in lurls if u not in rurls])
    print("仅 B 有:", [u for u in rurls if u not in lurls])

    shared = [u for u in lurls if u in rurls]
    for url in shared:
        a = next(r for r in left if r["url"] == url)
        b = next(r for r in right if r["url"] == url)
        ak, bk = set(a["body"]), set(b["body"])
        if ak != bk:
            print(f"\n{url}")
            print("  A 缺:", sorted(bk - ak) or "无", "| A 多:", sorted(ak - bk) or "无")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

"""对比两份 HAR：干净账号 vs 命中账号，找出请求/响应差异。"""
import glob
import json
import sys
from pathlib import Path

PROJECT = Path(r"D:/Axiangmu/Snow Auto Register")
CLEAN = sys.argv[1] if len(sys.argv) > 1 else ""
GATED = sys.argv[2] if len(sys.argv) > 2 else ""


def find(email: str) -> str | None:
    hits = glob.glob(str(PROJECT / "outputs/har" / f"*-{email}.har"))
    if not hits:
        hits = glob.glob(str(PROJECT / "outputs/har" / f"*{email}*.har"))
    return hits[0] if hits else None


def load(path: str) -> dict:
    data = json.load(open(path, encoding="utf-8"))
    return {entry["request"]["url"].split("?")[0].split("meta.ai")[-1].rstrip("/"): entry
            for entry in data["log"]["entries"]}


def headers(entry: dict) -> dict:
    return {item["name"]: item["value"] for item in entry["request"]["headers"]}


def body(entry: dict) -> str:
    return (entry["request"].get("postData") or {}).get("text", "")


def main() -> int:
    clean_path, gated_path = find(CLEAN), find(GATED)
    print("干净 HAR:", clean_path)
    print("命中 HAR:", gated_path)
    if not clean_path or not gated_path:
        print("未找到对应 HAR")
        return 1

    clean, gated = load(clean_path), load(gated_path)
    paths = sorted(set(clean) | set(gated))

    print("\n=== 逐路径对比 ===")
    for path in paths:
        c, g = clean.get(path), gated.get(path)
        if c and g:
            ch, gh = headers(c), headers(g)
            diff_headers = {k: (ch.get(k), gh.get(k)) for k in set(ch) | set(gh) if ch.get(k) != gh.get(k)}
            cbody, gbody = body(c), body(g)
            print(f"\n{path}")
            print(f"  status: {c['response']['status']} vs {g['response']['status']}")
            if diff_headers:
                for key, (cv, gv) in diff_headers.items():
                    print(f"  header {key}: {str(cv)[:70]}  →  {str(gv)[:70]}")
            if cbody != gbody:
                print(f"  body clean: {cbody[:220]}")
                print(f"  body gated: {gbody[:220]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

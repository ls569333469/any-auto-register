"""统计我们所有 HAR 的响应状态码分布，以及是否出现限流相关错误串。"""
import collections
import glob
import json
import os
from pathlib import Path

PROJECT = Path(r"D:/Axiangmu/Snow Auto Register")


def main() -> int:
    status = collections.Counter()
    per_path = collections.defaultdict(collections.Counter)
    limit_hits = collections.Counter()
    files = glob.glob(str(PROJECT / "outputs/har/*.har"))
    for path in files:
        try:
            data = json.load(open(path, encoding="utf-8"))
        except Exception:  # noqa: BLE001
            continue
        for entry in data["log"]["entries"]:
            url = entry["request"]["url"]
            if "/hatch/" not in url:
                continue
            code = entry["response"]["status"]
            key = "/hatch/" + url.split("/hatch/", 1)[1].split("?")[0].rstrip("/")
            status[code] += 1
            per_path[key][code] += 1
            text = ((entry["response"].get("content") or {}).get("text") or "").lower()
            for token in ("rate", "too many", "platform_budget", "attempt_block", "quota", "budget"):
                if token in text:
                    limit_hits[f"{token} @ {key}"] += 1

    print(f"HAR 文件 {len(files)} 份，/hatch 请求 {sum(status.values())} 次")
    print("\n状态码分布:")
    for code, count in status.most_common():
        print(f"  {code}: {count}")
    print("\n包含限流字样的响应:")
    if limit_hits:
        for key, count in limit_hits.most_common(10):
            print(f"  {key} × {count}")
    else:
        print("  无（没有任何响应体包含 rate/too many/quota/budget）")
    print("\n各接口状态码:")
    for key in sorted(per_path):
        print(f"  {key:44} {dict(per_path[key])}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

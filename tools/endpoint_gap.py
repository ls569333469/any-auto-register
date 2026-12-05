"""对比 APK 里的全部 /hatch 路径 与 我们 HAR 实际调用过的路径，找漏掉的接口。"""
import collections
import glob
import json
import re
from pathlib import Path

PROJECT = Path(r"D:/Axiangmu/Snow Auto Register")
MUSE_RE = Path(r"C:/Users/ls569/Documents/deepseek-harness/default-workspace/muse-re")


def apk_paths() -> set[str]:
    found = set()
    text_file = MUSE_RE / "strings_all.txt"
    if text_file.exists():
        for line in text_file.read_text(encoding="utf-8", errors="ignore").splitlines():
            match = re.match(r"^\W*(/hatch/[A-Za-z0-9_/\-{}]+)", line.strip())
            if match:
                found.add(match.group(1))
    return found


def our_calls() -> collections.Counter:
    used = collections.Counter()
    for path in glob.glob(str(PROJECT / "outputs/har/*.har")):
        try:
            data = json.load(open(path, encoding="utf-8"))
        except Exception:  # noqa: BLE001
            continue
        for entry in data["log"]["entries"]:
            url = entry["request"]["url"]
            if "/hatch/" in url:
                used["/hatch/" + url.split("/hatch/", 1)[1].split("?")[0].rstrip("/")] += 1
    return used


def main() -> int:
    declared = apk_paths()
    used = our_calls()
    print(f"APK 声明路径 {len(declared)} 个；我们实际调用过 {len(used)} 个\n")

    print("=== APK 有、我们从未调用（按前缀分组） ===")
    groups = collections.defaultdict(list)
    for path in sorted(declared):
        if path not in used:
            prefix = "/".join(path.split("/")[:3])
            groups[prefix].append(path)
    for prefix, items in sorted(groups.items()):
        print(f"\n[{prefix}]  {len(items)} 个")
        for item in items[:8]:
            print("   ", item)
        if len(items) > 8:
            print(f"    … 另 {len(items) - 8} 个")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

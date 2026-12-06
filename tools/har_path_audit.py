"""按「是否来自批次」统计 HAR 请求数，验证手动/批量路径差异。"""
import collections
import csv
import glob
import json
import re
from pathlib import Path

PROJECT = Path(r"D:/Axiangmu/Snow Auto Register")
EMAIL_RE = re.compile(r"(\w+@[\w.\-]+)")


def batch_emails() -> set:
    emails = set()
    for path in glob.glob(str(PROJECT / "outputs/muse-batch-*.csv")):
        try:
            with open(path, encoding="utf-8") as handle:
                for row in csv.DictReader(handle):
                    if row.get("email"):
                        emails.add(row["email"].strip().lower())
        except Exception:  # noqa: BLE001
            continue
    return emails


def main() -> int:
    known = batch_emails()
    stats = {"批次": collections.Counter(), "手动/单条": collections.Counter()}
    detail = collections.defaultdict(list)

    for path in glob.glob(str(PROJECT / "outputs/har/*.har")):
        try:
            data = json.load(open(path, encoding="utf-8"))
        except Exception:  # noqa: BLE001
            continue
        entries = data["log"]["entries"]
        urls = [entry["request"]["url"] for entry in entries]
        has_accept = any("accept_tos" in url for url in urls)
        has_lease = any("lease_vm" in url for url in urls)
        found = EMAIL_RE.findall(Path(path).stem)
        email = found[-1].lower() if found else ""
        if not email or "example.test" in email:
            continue
        kind = "批次" if email in known else "手动/单条"
        stats[kind][f"{len(entries)}请求"] += 1
        if not has_accept:
            detail[kind + "_无激活"].append((email, len(entries)))
        elif not has_lease:
            detail[kind + "_无租约"].append((email, len(entries)))

    for kind in ("批次", "手动/单条"):
        print(f"\n== {kind}：共 {sum(stats[kind].values())} 份 HAR")
        for bucket in sorted(stats[kind], key=lambda b: int(b.replace("请求", ""))):
            print(f"   {bucket:>10}  {stats[kind][bucket]} 份")
    for key in ("批次_无激活", "手动/单条_无激活", "批次_无租约", "手动/单条_无租约"):
        items = detail.get(key) or []
        print(f"\n{key}: {len(items)} 份 {items[:5]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

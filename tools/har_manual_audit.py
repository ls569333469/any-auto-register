"""列出手动/单条任务（非批次）的 HAR 明细。"""
import glob
import json
import re
from pathlib import Path

EMAIL_RE = re.compile(r"(\w+@[\w.\-]+)")
PROJECT = Path(r"D:/Axiangmu/Snow Auto Register")


def main() -> int:
    batch_text = ""
    for path in glob.glob(str(PROJECT / "outputs/muse-batch-*.csv")):
        batch_text += Path(path).read_text(encoding="utf-8", errors="ignore").lower()

    print("手动/单条任务 HAR 明细：")
    print(f"{'邮箱':40}{'请求数':>8}  accept_tos  lease_vm")
    for path in glob.glob(str(PROJECT / "outputs/har/*.har")):
        found = EMAIL_RE.findall(Path(path).stem)
        if not found:
            continue
        email = found[-1].lower()
        if "example.test" in email or email in batch_text:
            continue
        try:
            data = json.loads(Path(path).read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001
            continue
        urls = [entry["request"]["url"] for entry in data["log"]["entries"]]
        accept = any("accept_tos" in url for url in urls)
        lease = any("lease_vm" in url for url in urls)
        print(f"{email[:40]:40}{len(urls):>8}  {str(accept):>10}  {str(lease):>8}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

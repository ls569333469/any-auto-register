"""从 HAR 里挖 register_completion 403 的完整服务端响应体，找具体拒绝原因。"""
import glob
import json
import os
from pathlib import Path

PROJECT = Path(r"D:/Axiangmu/Snow Auto Register")
HAR_DIR = PROJECT / "outputs" / "har"


def main() -> int:
    files = sorted(glob.glob(str(HAR_DIR / "*.har")), key=os.path.getmtime, reverse=True)
    print(f"HAR 总数: {len(files)}，检查最近 12 个里的 403\n")

    shown = 0
    for path in files[:12]:
        try:
            data = json.loads(Path(path).read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001
            continue
        for entry in data.get("log", {}).get("entries", []):
            response = entry.get("response") or {}
            if int(response.get("status") or 0) != 403:
                continue
            url = entry["request"]["url"]
            content = (response.get("content") or {}).get("text", "")
            print(f"=== {os.path.basename(path)[:52]}")
            print(f"    URL: {url}")
            print(f"    status=403  body={content[:600]}")
            # 打印响应头里可能有用的
            for header in response.get("headers") or []:
                name = (header.get("name") or "").lower()
                if name in ("x-fb-debug", "x-fb-trace-id", "www-authenticate",
                            "error", "x-error-reason"):
                    print(f"    {header.get('name')}: {header.get('value')}")
            print()
            shown += 1
            break
        if shown >= 4:
            break
    if not shown:
        print("最近 HAR 里没有 403")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

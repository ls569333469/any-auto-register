"""打印最新 HAR 里关键接口的响应体。"""
import glob
import json
import os


def main() -> int:
    path = max(glob.glob("outputs/har/*.har"), key=os.path.getmtime)
    data = json.load(open(path, encoding="utf-8"))
    print("样本:", os.path.basename(path)[:60])
    for entry in data["log"]["entries"]:
        url = entry["request"]["url"].replace("https://hatch-api.meta.ai", "")
        text = (entry["response"].get("content") or {}).get("text") or ""
        if any(key in url for key in ("send_otp", "confirm_otp", "register_completion")):
            status = entry["response"]["status"]
            print(f"\n{url}  [{status}]  body_len={len(text)}")
            print("  ", text[:700])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

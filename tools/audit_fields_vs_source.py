"""从最新 HAR 提取我们实际发送的字段，与源码必填字段逐项核对。

输出：每个接口的 [源码必填] / [源码可选] / [我们实发] / [缺失必填]
"""
import glob
import json
import os
from pathlib import Path

PROJECT = Path(r"D:/Axiangmu/Snow Auto Register")
FIELDS = json.loads((PROJECT / "outputs/request_fields.json").read_text(encoding="utf-8"))

STAGE_MAP = {
    "auth/start": "/hatch/auth/start",
    "auth/send_otp": "/hatch/auth/send_otp",
    "auth/confirm_otp": "/hatch/auth/confirm_otp",
    "auth/register_completion": "/hatch/auth/register_completion",
}


def latest_real_har() -> str:
    """取最近一份非夹具 HAR。"""
    best = None
    for path in glob.glob(str(PROJECT / "outputs/har/*.har")):
        if "example.test" in path or "TEST-DEVICE-ID" in Path(path).read_text(
                encoding="utf-8", errors="ignore")[:2000]:
            continue
        if best is None or os.path.getmtime(path) > os.path.getmtime(best):
            best = path
    return best or ""


def main() -> int:
    path = latest_real_har()
    print("样本 HAR:", os.path.basename(path)[:70])
    data = json.loads(Path(path).read_text(encoding="utf-8"))

    actual = {}
    for entry in data["log"]["entries"]:
        url = entry["request"]["url"]
        text = (entry["request"].get("postData") or {}).get("text", "")
        if not text.startswith("{"):
            continue
        for stage, endpoint in STAGE_MAP.items():
            if "/hatch/" + stage in url:
                try:
                    actual[endpoint] = set(json.loads(text).keys())
                except ValueError:
                    pass

    for endpoint in STAGE_MAP.values():
        meta = FIELDS.get(endpoint) or {}
        required = [f.split(".")[-1] for f in (meta.get("required") or [])]
        optional = [f.split(".")[-1] for f in (meta.get("optional") or [])]
        sent = actual.get(endpoint)
        print(f"\n=== {endpoint}")
        print("  源码必填:", required)
        print("  源码可选:", optional)
        if sent is None:
            print("  我们实发: （该 HAR 未包含此接口）")
            continue
        print("  我们实发:", sorted(sent))
        missing = [f for f in required if f not in sent]
        print("  ❌ 缺失必填:", missing or "无")
        extra = sorted(sent - set(required) - set(optional))
        print("  ➕ 我们多出:", extra or "无")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

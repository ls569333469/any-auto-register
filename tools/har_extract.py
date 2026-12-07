"""从 HAR 提取某个端点的完整请求/响应，用于新旧对照。"""
import glob
import json
import os
import sys
from pathlib import Path

PROJECT = Path(r"D:/Axiangmu/Snow Auto Register")
HAR_DIR = PROJECT / "outputs" / "har"


def latest_hars(n: int = 40) -> list:
    files = sorted(HAR_DIR.glob("*.har"), key=os.path.getmtime, reverse=True)
    return files[:n]


def find(endpoint: str, want_status=None, limit: int = 3) -> list:
    """找 endpoint 的成功样本。"""
    out = []
    for path in latest_hars():
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001
            continue
        for entry in (data.get("log") or {}).get("entries") or []:
            url = (entry.get("request") or {}).get("url", "")
            if endpoint not in url:
                continue
            status = (entry.get("response") or {}).get("status")
            if want_status is not None and status != want_status:
                continue
            out.append((path.name, entry))
            break
        if len(out) >= limit:
            break
    return out


def show(entry: dict) -> None:
    req = entry.get("request") or {}
    resp = entry.get("response") or {}
    print(f"  URL    : {req.get('url')}")
    print(f"  Method : {req.get('method')}  →  {resp.get('status')}")
    print("  请求头 (关键):")
    for h in req.get("headers") or []:
        name = h.get("name", "")
        if name.lower() in ("authorization", "content-type", "accept",
                            "x-api-version", "x-fb-device-id",
                            "x-fb-family-device-id", "x-fb-integrity-machine-id",
                            "x-android-id", "user-agent", "x-meta-usdid",
                            "x-meta-usdid-missing", "cookie"):
            value = str(h.get("value", ""))
            if name.lower() == "authorization" and len(value) > 30:
                value = value[:20] + "…"
            print(f"    {name}: {value[:100]}")
    body = (req.get("postData") or {}).get("text", "")
    print(f"  请求体 : {body[:600]}")
    content = (resp.get("content") or {})
    text = content.get("text", "")
    print(f"  响应体 : {text[:600]}")


def main() -> int:
    endpoint = sys.argv[1] if len(sys.argv) > 1 else "send_otp"
    want = int(sys.argv[2]) if len(sys.argv) > 2 else None
    samples = find(endpoint, want)
    if not samples:
        print(f"没找到 {endpoint} 的样本")
        return 1
    show(samples[0][1])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

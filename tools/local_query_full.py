"""用本机 MuMu 身份查询指定账号，输出完整响应（与服务器侧对比用）。"""
import json
import sys
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT))

import requests  # noqa: E402

MODULE = "http://127.0.0.1:18081"
BASE = "https://hatch-api.meta.ai"
TOKENS = Path(r"D:/systemCache/tokens.json")


def main() -> int:
    data = json.loads(TOKENS.read_text(encoding="utf-8"))
    device = requests.get(MODULE + "/device", timeout=20, proxies={"http": None, "https": None}).json()
    headers = {
        "Accept": "application/json", "X-API-Version": "1.0.0",
        "User-Agent": device.get("user_agent", ""),
        "X-FB-Device-ID": device.get("device_id", ""),
    }
    for key, value in (device.get("headers") or {}).items():
        headers.setdefault(key, value)

    for email, payload in data.items():
        token = payload.get("abra") or ""
        print(f"=== {email}（MuMu 身份）===")
        for path in ("/hatch/age_verification/status", "/hatch/activation_statuses"):
            url = BASE + path
            if path.endswith("activation_statuses"):
                url += "?device_id=" + device.get("device_id", "")
            resp = requests.post(MODULE + "/forward",
                                 json={"url": url, "method": "GET", "headers": headers, "body": ""},
                                 timeout=45, proxies={"http": None, "https": None})
            result = resp.json().get("result", "")
            print(f"  {path}")
            if "|" in result:
                status, body = result.split("|", 1)
                try:
                    print("    status:", status, json.dumps(json.loads(body), ensure_ascii=False)[:400])
                except Exception:  # noqa: BLE001
                    print("    status:", status, body[:300])
            else:
                print("    ", result[:160])
        print()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

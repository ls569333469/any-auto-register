"""逐字段比对：APK 请求模型 vs 我们实际发出去的请求体。"""
import glob
import json
import os
import re
from pathlib import Path

SOURCES = Path(r"C:/Users/ls569/Documents/deepseek-harness/default-workspace/muse-re/out/sources")
PROJECT = Path(r"D:/Axiangmu/Snow Auto Register")

MODELS = {
    "send_otp": "com/facebook/aura/auth/login/nativeflow/AuthSendOtpRequestJson.java",
    "confirm_otp": "com/facebook/aura/auth/login/nativeflow/AuthConfirmOtpRequestJson.java",
    "register_completion": "com/facebook/aura/auth/login/nativeflow/AuthRegisterCompletionRequestJson.java",
}


def model_fields(rel: str) -> list[str]:
    path = SOURCES / rel
    if not path.exists():
        return []
    text = path.read_text(encoding="utf-8", errors="ignore")
    return re.findall(r"public final [A-Za-z<>\[\]\.]+ ([a-z_0-9A-Za-z]+);\n", text)


def our_body(stage: str) -> dict:
    path = max(glob.glob(str(PROJECT / "outputs/har/*.har")), key=os.path.getmtime)
    data = json.load(open(path, encoding="utf-8"))
    for entry in data["log"]["entries"]:
        url = entry["request"]["url"]
        if "/hatch/auth/" + stage in url:
            text = (entry["request"].get("postData") or {}).get("text", "")
            if text.startswith("{"):
                return json.loads(text)
    return {}


def main() -> int:
    for stage, rel in MODELS.items():
        fields = model_fields(rel)
        body = our_body(stage)
        print(f"\n=== {stage}")
        print("  APK 模型字段:", fields or "(未解析)")
        print("  我们发送字段:", sorted(body.keys()))
        missing = [f for f in fields if f not in body]
        print("  **我们缺失**:", missing or "无")
        extra = [k for k in body if fields and k not in fields]
        print("  我们多出:", extra or "无")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

"""打印 confirm_otp 响应的全部字段与 os_age_collection / attestation_request 结构。"""
import glob
import json
import os


def main() -> int:
    path = max(glob.glob("outputs/har/*.har"), key=os.path.getmtime)
    data = json.load(open(path, encoding="utf-8"))
    for entry in data["log"]["entries"]:
        url = entry["request"]["url"].replace("https://hatch-api.meta.ai", "")
        if "confirm_otp" not in url:
            continue
        text = (entry["response"].get("content") or {}).get("text") or ""
        if not text:
            continue
        body = json.loads(text)
        print("confirm_otp 字段:", sorted(body.keys()))
        for key in ("os_age_collection", "attestation_request", "tos", "registration_state",
                    "requires_birthday", "requires_name", "itemized_consent"):
            if key in body:
                print(f"\n{key}: {json.dumps(body[key], ensure_ascii=False)[:700]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

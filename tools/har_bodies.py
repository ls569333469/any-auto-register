"""列出两份 HAR 的响应体长度，确认是否记录了响应内容。"""
import glob
import json

EMAILS = ["pa1p9dm0e8@rs.sdfe.app", "kocoxejb7o0km@mail.oopenclaw.eu.cc"]


def main() -> int:
    for email in EMAILS:
        hits = glob.glob(f"outputs/har/*-{email}.har") or glob.glob(f"outputs/har/*{email.split('@')[0]}*.har")
        if not hits:
            print(email, "无 HAR")
            continue
        data = json.load(open(hits[0], encoding="utf-8"))
        print("==", email)
        for entry in data["log"]["entries"]:
            url = entry["request"]["url"].replace("https://hatch-api.meta.ai", "")
            text = (entry["response"].get("content") or {}).get("text") or ""
            method = entry["request"]["method"]
            status = entry["response"]["status"]
            print(f"  {method:4} {url[:46]:46} {status} body_len={len(text)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

"""打印指定 HAR 的请求序列（URL、状态码、关键 body 字段、UA）。"""
import json
import sys
from pathlib import Path

PATH = Path(sys.argv[1])


def main() -> int:
    data = json.loads(PATH.read_text(encoding="utf-8"))
    entries = data["log"]["entries"]
    print(f"HAR: {PATH.name[:70]}")
    print(f"请求数: {len(entries)}\n")
    for entry in entries:
        url = entry["request"]["url"].replace("https://hatch-api.meta.ai", "")
        status = entry["response"]["status"]
        body = (entry["request"].get("postData") or {}).get("text", "")
        keys = ""
        if body.startswith("{"):
            try:
                obj = json.loads(body)
                interesting = {k: obj[k] for k in ("region", "notary_token", "os_age_range",
                                                   "password", "registration_source",
                                                   "auth_state", "silent_auth_capability")
                               if k in obj}
                keys = json.dumps(interesting, ensure_ascii=False) if interesting else ""
            except ValueError:
                keys = ""
        ua = next((h["value"] for h in entry["request"]["headers"]
                   if h["name"].lower() == "user-agent"), "")
        fb = ""
        for token in ("FBDV", "FBCR", "FBLC"):
            if token + "/" in ua:
                fb += ua.split(token + "/")[1].split(";")[0] + "|"
        print(f"{url[:44]:46} {status}  FB={fb}")
        if keys:
            print(f"    {keys}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

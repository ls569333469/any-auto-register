"""拉取服务器 /api/accounts，看前端展示的 muse 状态字段（哪个账号带身份验证提示）。"""
import json
import sys

sys.path.insert(0, "/opt/muse")

import requests  # noqa: E402

BASE = "http://127.0.0.1:8000"


def main() -> int:
    resp = requests.get(BASE + "/api/accounts?page=1&page_size=100", timeout=30,
                        proxies={"http": None, "https": None})
    data = resp.json()
    items = data.get("items") or []
    print("账号数:", data.get("total"))
    print()
    for item in items:
        extra = item.get("extra") or {}
        if isinstance(extra, str):
            try:
                extra = json.loads(extra)
            except Exception:  # noqa: BLE001
                extra = {}
        muse = extra.get("muse") or {}
        public = muse.get("public") or {}
        access = public.get("access") or {}
        print(f"{item.get('email')}")
        print(f"  status={item.get('status')} region={item.get('region')}")
        print(f"  age_verification={access.get('age_verification')} "
              f"geo={access.get('geo_access')}")
        print(f"  waitlist={access.get('waitlist')} terms={access.get('terms')} "
              f"activation={access.get('activation')}")
        keys = sorted(extra.keys())
        print(f"  extra 里的键: {keys[:10]}")
        print()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

"""用已有可用账号打通 onboarding（起名）链路——零注册成本。

原理：JarvisPath 的 api/onboarding/* 走 VM 内部服务，
      vm_ws_url（wss://xxx.metaaivm.com/）转 https 后可直接访问。
"""
import json
import sys
from pathlib import Path

PROJECT = Path(r"D:/Axiangmu/Snow Auto Register")
sys.path.insert(0, str(PROJECT))

import requests  # noqa: E402
from sqlmodel import Session, select  # noqa: E402

from core.db import MuseAttempt, engine  # noqa: E402

NO_PROXY = {"http": None, "https": None}
MODULE = "http://127.0.0.1:18081"


def forward(url: str, method: str = "GET", headers: dict | None = None, body: str = "") -> tuple:
    try:
        resp = requests.post(f"{MODULE}/forward",
                             json={"url": url, "method": method,
                                   "headers": headers or {}, "body": body},
                             timeout=45, proxies=NO_PROXY)
        result = resp.json().get("result", "")
        if "|" not in result:
            return -1, {"_raw": str(result)[:200]}
        code, text = result.split("|", 1)
        try:
            return int(code.strip()), json.loads(text)
        except Exception:  # noqa: BLE001
            return int(code.strip()), {"_raw": text[:200]}
    except Exception as exc:  # noqa: BLE001
        return -1, {"_err": type(exc).__name__}


def main() -> int:
    with Session(engine) as session:
        rows = [r for r in session.exec(select(MuseAttempt)).all() if r.created_at]
    rows.sort(key=lambda r: r.created_at, reverse=True)

    target = None
    for row in rows:
        public = json.loads(row.public_json or "{}")
        if public.get("vm_ws_url") and (public.get("activation_snapshot") or {}).get("has_provisioned_vm") is True:
            target = (row, public)
            break
    if target is None:
        print("没有带 vm_ws_url 的可用账号")
        return 1

    row, public = target
    vm_ws = str(public.get("vm_ws_url") or "")
    vm_token = str(public.get("vm_auth_token") or "")
    base = vm_ws.replace("wss://", "https://").replace("ws://", "http://").rstrip("/")
    print(f"账号: {row.email}")
    print(f"VM  : {base}")
    print(f"token: {'有' if vm_token else '无'}\n")

    headers = {"Accept": "application/json", "Content-Type": "application/json"}
    if vm_token:
        headers["Authorization"] = f"Bearer {vm_token}"

    for path in ("api/onboarding/v2/variants", "api/onboarding/identity"):
        code, body = forward(f"{base}/{path}", "GET", headers)
        text = json.dumps(body, ensure_ascii=False)
        print(f"GET {path} → {code}")
        print(f"    {text[:260]}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

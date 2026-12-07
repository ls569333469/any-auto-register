"""实测 /hatch/account-email/ 接口：能不能查/改账号邮箱。

用已可用账号的 token 试 GET 和 POST，看返回结构和方法限制。
"""
import json
import sys
from pathlib import Path

PROJECT = Path(r"D:/Axiangmu/Snow Auto Register")
sys.path.insert(0, str(PROJECT))

import requests  # noqa: E402
from sqlmodel import Session, select  # noqa: E402

from core.db import MuseAttempt, engine  # noqa: E402
from platforms.muse import app_storage  # noqa: E402
from platforms.muse.module_endpoint import module_base_url  # noqa: E402

BASE = "https://hatch-api.meta.ai"
NO_PROXY = {"http": None, "https": None}
NEEDLE = sys.argv[1] if len(sys.argv) > 1 else "y7lbc8dkjl"


def creds(needle: str):
    with Session(engine) as session:
        rows = [r for r in session.exec(select(MuseAttempt)).all()
                if needle in (r.email or "")]
    if not rows:
        return None, None, None
    row = rows[0]
    public = json.loads(row.public_json or "{}")
    c = app_storage.recoverable_credentials(row) or {}
    ident = public.get("device_identity") or {}
    headers = {"Accept": "application/json", "X-API-Version": "1.0.0",
               "Authorization": "Bearer " + (c.get("abra_access_token") or "")}
    for key, value in ident.items():
        if value:
            headers[key] = str(value)
    return row.email, headers, ident


def fw(method: str, path: str, headers: dict, body: dict | None = None):
    payload = json.dumps(body) if body is not None else ""
    r = requests.post(module_base_url() + "/forward", json={
        "url": BASE + path, "method": method, "headers": headers, "body": payload,
    }, timeout=45, proxies=NO_PROXY)
    raw = str(r.json().get("result", ""))
    code, _, text = raw.partition("|")
    try:
        return int(code), json.loads(text)
    except Exception:  # noqa: BLE001
        return int(code), text[:300]


def main() -> int:
    email, headers, ident = creds(NEEDLE)
    if not headers:
        print(f"找不到 {NEEDLE} 或没有 token")
        return 1
    print(f"账号   : {email}")
    print(f"模块   : {module_base_url()}")
    print(f"device : {ident.get('X-FB-Device-ID')}\n")

    print("=" * 70)
    print("1) GET  /hatch/account-email/         查当前绑定的邮箱")
    print("=" * 70)
    code, data = fw("GET", "/hatch/account-email/", headers)
    print(f"  HTTP {code}")
    print(f"  {json.dumps(data, ensure_ascii=False)[:500]}")

    print()
    print("=" * 70)
    print("2) POST /hatch/account-email/         试探是否支持新增/修改")
    print("=" * 70)
    trial = {"email": "probe@example.com"}
    code, data = fw("POST", "/hatch/account-email/", headers, trial)
    print(f"  HTTP {code}  （405=不支持该方式 400=参数问题 200/201=可用）")
    print(f"  {json.dumps(data, ensure_ascii=False)[:500]}")

    print()
    print("=" * 70)
    print("3) POST /hatch/email/addresses/owners/challenges   验证新邮箱所有权")
    print("=" * 70)
    code, data = fw("POST", "/hatch/email/addresses/owners/challenges",
                    headers, {"address": "probe@example.com"})
    print(f"  HTTP {code}")
    print(f"  {json.dumps(data, ensure_ascii=False)[:500]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

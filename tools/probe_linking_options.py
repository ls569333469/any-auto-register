"""查年龄门链路 B（FB/IG 关联）是否开启。

调用：
  1. GET /hatch/age_confirmation/linking_options      服务端支持哪些关联方式
  2. GET /hatch/activation_statuses                   完整状态（含 age_verification_methods/layout）
  3. GET /hatch/age_confirmation/linking_web_auth?account_type=facebook   试探（只看状态码，不真走）

全部经设备模块 /forward 发出（tigon 链路），不消耗邮箱、不新增注册。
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

NO_PROXY = {"http": None, "https": None}
BASE = "https://hatch-api.meta.ai"


def call(headers: dict, method: str, path: str, body: str = "") -> tuple:
    try:
        resp = requests.post(f"{module_base_url()}/forward", json={
            "url": BASE + path, "method": method, "headers": headers, "body": body,
        }, timeout=45, proxies=NO_PROXY)
        raw = str(resp.json().get("result", ""))
        if "|" not in raw:
            return -1, raw[:300]
        code, text = raw.split("|", 1)
        try:
            return int(code), json.loads(text)
        except Exception:  # noqa: BLE001
            return int(code), text[:600]
    except Exception as exc:  # noqa: BLE001
        return -1, f"{type(exc).__name__}: {exc}"


def pick_account() -> tuple:
    """挑一个建号成功的账号，返回 (email, headers)。"""
    with Session(engine) as session:
        rows = [r for r in session.exec(select(MuseAttempt)).all() if r.created_at]
    rows.sort(key=lambda r: r.created_at, reverse=True)
    for row in rows:
        public = json.loads(row.public_json or "{}")
        if not str(public.get("result_code") or "").startswith("created"):
            continue
        creds = app_storage.recoverable_credentials(row) or {}
        token = creds.get("abra_access_token") or ""
        if not token:
            continue
        ident = public.get("device_identity") or {}
        headers = {"Accept": "application/json", "X-API-Version": "1.0.0",
                   "Authorization": "Bearer " + token, "Content-Type": "application/json"}
        for key in ("X-ANDROID-ID", "X-FB-Device-ID", "X-FB-Family-Device-Id",
                    "X-FB-Integrity-Machine-Id", "User-Agent", "X-Meta-USDID",
                    "X-Meta-USDID-Missing"):
            value = ident.get(key)
            if value:
                headers[key] = str(value)
        return row.email, headers
    return "", {}


def main() -> int:
    email, headers = pick_account()
    if not email:
        print("没有可用的成功账号（缺 token）")
        return 1
    print(f"使用账号: {email}")
    print(f"模块: {module_base_url()}\n")

    tests = [
        ("GET", "/hatch/age_confirmation/linking_options", ""),
        ("GET", "/hatch/activation_statuses", ""),
        ("GET", "/hatch/age_confirmation/linking_web_auth?account_type=facebook", ""),
        ("GET", "/hatch/age_confirmation/linking_web_auth?account_type=instagram", ""),
    ]
    for method, path, body in tests:
        code, payload = call(headers, method, path, body)
        print("=" * 70)
        print(f"{method} {path}")
        print(f"  → HTTP {code}")
        text = json.dumps(payload, ensure_ascii=False) if not isinstance(payload, str) else payload
        print(f"  {text[:700]}")
        print()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

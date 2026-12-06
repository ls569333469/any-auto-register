"""完整打印 age_confirmation/linking_options 的响应，找出 CCV 所需的 session_id / product_id。"""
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
EMAIL = sys.argv[1] if len(sys.argv) > 1 else "znmwnjc6n"


def call(headers, method, path, payload=None):
    resp = requests.post(module_base_url() + "/forward",
                         json={"url": BASE + path, "method": method, "headers": headers,
                               "body": json.dumps(payload or {}, ensure_ascii=False) if payload else ""},
                         timeout=45, proxies=NO_PROXY)
    result = resp.json().get("result", "")
    if "|" not in result:
        return -1, {}
    code, text = result.split("|", 1)
    try:
        return int(code.strip()), json.loads(text)
    except Exception:  # noqa: BLE001
        return int(code.strip()), {"_raw": text[:400]}


def main() -> int:
    with Session(engine) as session:
        rows = session.exec(select(MuseAttempt)).all()
    row = next((r for r in rows if EMAIL in (r.email or "")), None)
    credentials = app_storage.recoverable_credentials(row) or {}
    public = json.loads(row.public_json or "{}")
    headers = {"Accept": "application/json", "X-API-Version": "1.0.0",
               "Authorization": "Bearer " + (credentials.get("abra_access_token") or ""),
               **(public.get("device_identity") or {})}

    code, body = call(headers, "GET", "/hatch/age_confirmation/linking_options")
    print(f"linking_options → {code}\n")
    print(json.dumps(body, ensure_ascii=False, indent=2)[:3000])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

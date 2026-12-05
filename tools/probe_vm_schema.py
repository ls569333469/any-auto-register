"""取 vm/wake 与 lease_vm 的完整 schema 报错，确认真实必填参数。"""
import json
import sys
from pathlib import Path

PROJECT = Path(r"D:/Axiangmu/Snow Auto Register")
sys.path.insert(0, str(PROJECT))

import requests  # noqa: E402
from sqlmodel import Session, select  # noqa: E402

from core.db import MuseAttempt, engine  # noqa: E402
from platforms.muse import app_storage  # noqa: E402

MODULE = "http://127.0.0.1:18081"
BASE = "https://hatch-api.meta.ai"
NO_PROXY = {"http": None, "https": None}


def req(headers: dict, method: str, path: str, payload: dict | None = None) -> str:
    try:
        resp = requests.post(MODULE + "/forward",
                             json={"url": BASE + path, "method": method, "headers": headers,
                                   "body": json.dumps(payload or {}, ensure_ascii=False)},
                             timeout=45, proxies=NO_PROXY)
        return resp.json().get("result", "")
    except Exception as exc:  # noqa: BLE001
        return type(exc).__name__


def main() -> int:
    with Session(engine) as session:
        rows = session.exec(select(MuseAttempt)).all()
    row = sorted(rows, key=lambda r: r.created_at, reverse=True)[0]

    credentials = app_storage.recoverable_credentials(row) or {}
    public = json.loads(row.public_json or "{}")
    headers = {"Accept": "application/json", "X-API-Version": "1.0.0",
               "Authorization": "Bearer " + credentials.get("abra_access_token", ""),
               **(public.get("device_identity") or {})}

    for path in ("/hatch/vm/wake", "/hatch/lease_vm", "/hatch/cvm-chip-selection"):
        code_text = req(headers, "POST", path, {})
        print(f"POST {path} → {code_text[:400]}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

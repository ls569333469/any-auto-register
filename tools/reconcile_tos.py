"""对所有历史账号做条款对账：补 accept_tos，并记录是否记账成功。"""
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


def request(headers: dict, method: str, path: str, payload: dict | None = None) -> tuple[int, dict]:
    try:
        resp = requests.post(MODULE + "/forward",
                             json={"url": BASE + path, "method": method,
                                   "headers": headers,
                                   "body": json.dumps(payload or {}, ensure_ascii=False)},
                             timeout=60, proxies=NO_PROXY)
        result = resp.json().get("result", "")
        if "|" not in result:
            return -1, {}
        code_text, text = result.split("|", 1)
        try:
            return int(code_text.strip()), json.loads(text)
        except Exception:  # noqa: BLE001
            return int(code_text.strip()), {"_raw": text[:120]}
    except Exception:  # noqa: BLE001
        return -1, {}


def main() -> int:
    with Session(engine) as session:
        rows = session.exec(select(MuseAttempt)).all()
    rows = sorted(rows, key=lambda r: r.created_at, reverse=True)

    fixed = already = failed = no_token = 0
    for row in rows:
        credentials = app_storage.recoverable_credentials(row) or {}
        public = json.loads(row.public_json or "{}")
        identity = public.get("device_identity") or {}
        token = credentials.get("abra_access_token") or ""
        if not token:
            no_token += 1
            continue
        headers = {"Accept": "application/json", "X-API-Version": "1.0.0",
                   "Authorization": "Bearer " + token, **identity}

        code, tos = request(headers, "GET", "/hatch/tos_status")
        if code != 200 or not isinstance(tos, dict):
            failed += 1
            continue
        if tos.get("has_accepted_tos") is True:
            already += 1
            continue
        version = tos.get("disclosure_version") or ""
        text = tos.get("disclosure_text") or ""
        if not (version and text):
            failed += 1
            continue
        request(headers, "POST", "/hatch/accept_tos",
                {"disclosure_version": version, "disclosure_text": text})
        code2, tos2 = request(headers, "GET", "/hatch/tos_status")
        if isinstance(tos2, dict) and tos2.get("has_accepted_tos") is True:
            fixed += 1
        else:
            failed += 1

    print(f"账号总数 {len(rows)} | 已是 true {already} | 本次补成 true {fixed} "
          f"| 仍失败 {failed} | 无 token {no_token}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

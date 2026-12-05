"""对全部账号执行 lease_vm（type=0/1），记录是否成功拿到 VM 以及状态是否翻转为已交付。"""
import collections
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
LIMIT = 40


def req(headers: dict, method: str, path: str, payload: dict | None = None,
        query: str = "") -> tuple[int, dict]:
    try:
        resp = requests.post(MODULE + "/forward",
                             json={"url": BASE + path + query, "method": method,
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
    rows = sorted(rows, key=lambda r: r.created_at, reverse=True)[:LIMIT]

    ok = empty = denied = failed = no_token = 0
    vm_flipped = 0
    sample = []
    for row in rows:
        credentials = app_storage.recoverable_credentials(row) or {}
        public = json.loads(row.public_json or "{}")
        identity = public.get("device_identity") or {}
        device_id = public.get("device_id") or row.device_id or ""
        token = credentials.get("abra_access_token") or ""
        if not token:
            no_token += 1
            continue
        headers = {"Accept": "application/json", "X-API-Version": "1.0.0",
                   "Authorization": "Bearer " + token, **identity}
        query = f"?device_id={device_id}" if device_id else ""

        _, before = req(headers, "GET", "/hatch/activation_statuses", query=query)
        code, body = req(headers, "POST", "/hatch/lease_vm", {"hatchling_vm_type": 0})
        vms = body.get("vm_list") if isinstance(body, dict) else None
        if code == 200 and vms:
            ok += 1
            if len(sample) < 3:
                sample.append((row.email, vms[0].get("vm_ws_url", "")[:46],
                               (vms[0].get("vm_auth_token") or "")[:20]))
            _, after = req(headers, "GET", "/hatch/activation_statuses", query=query)
            if after.get("has_provisioned_vm") is True and before.get("has_provisioned_vm") is not True:
                vm_flipped += 1
        elif isinstance(body, dict) and body.get("error_title"):
            denied += 1
        elif code == 200:
            empty += 1
        else:
            failed += 1

    print(f"尝试 {len(rows)} 个账号：拿到 VM {ok} | 无权限 {denied} | 空列表 {empty} "
          f"| 失败 {failed} | 无 token {no_token}")
    print(f"状态由未交付 → 已交付：{vm_flipped}")
    for email, url, token_head in sample:
        print(f"  示例 {email[:28]:28} ws={url} token={token_head}…")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

"""对所有「候补/需核验」账号逐个重读并尝试推进，统计能变成「完全可用」的数量。

顺序严格按状态机：accept_tos → waitlist/join → wearables → lease_vm（仅当 cleared 且 ccv=not_required）
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

PROJECT = Path(r"D:/Axiangmu/Snow Auto Register")
sys.path.insert(0, str(PROJECT))

import requests  # noqa: E402
from sqlmodel import Session, select  # noqa: E402

from core.db import AccountModel, MuseAttempt, engine  # noqa: E402
from platforms.muse import app_storage  # noqa: E402

MODULE = "http://127.0.0.1:18081"
BASE = "https://hatch-api.meta.ai"
NO_PROXY = {"http": None, "https": None}


def call(headers, method, path, payload=None, query=""):
    resp = requests.post(MODULE + "/forward",
                         json={"url": BASE + path + query, "method": method,
                               "headers": headers,
                               "body": json.dumps(payload or {}, ensure_ascii=False)},
                         timeout=60, proxies=NO_PROXY)
    result = resp.json().get("result", "")
    if "|" not in result:
        return -1, {}
    code, text = result.split("|", 1)
    try:
        return int(code.strip()), json.loads(text)
    except Exception:  # noqa: BLE001
        return int(code.strip()), {"_raw": text[:100]}


def label_of(access: dict) -> str:
    return access.get("activation_label") or "未刷新"


def main() -> int:
    with Session(engine) as session:
        accounts = session.exec(select(AccountModel)).all()
        attempts = {r.email: r for r in session.exec(select(MuseAttempt)).all()}

    pending = []
    for account in accounts:
        try:
            access = (json.loads(account.extra_json or "{}").get("muse_result") or {}).get("access") or {}
        except Exception:  # noqa: BLE001
            continue
        if label_of(access) != "完全可用":
            pending.append(account.email)

    print(f"非完全可用账号: {len(pending)}")
    moved = 0
    stats = {"仍候补": 0, "仍需核验": 0, "无token": 0, "推进失败": 0}
    for email in pending:
        row = attempts.get(email)
        if row is None:
            continue
        credentials = app_storage.recoverable_credentials(row) or {}
        token = credentials.get("abra_access_token") or ""
        if not token:
            stats["无token"] += 1
            continue
        public = json.loads(row.public_json or "{}")
        identity = public.get("device_identity") or {}
        device_id = public.get("device_id") or row.device_id or ""
        headers = {"Accept": "application/json", "X-API-Version": "1.0.0",
                   "Authorization": "Bearer " + token, **identity}
        query = f"?device_id={device_id}" if device_id else ""

        _, tos = call(headers, "GET", "/hatch/tos_status")
        if tos.get("has_accepted_tos") is not True:
            version, text = tos.get("disclosure_version"), tos.get("disclosure_text")
            if version and text:
                call(headers, "POST", "/hatch/accept_tos",
                     {"disclosure_version": version, "disclosure_text": text})

        _, act = call(headers, "GET", "/hatch/activation_statuses", query=query)
        if not act.get("waitlist_status") and act.get("waitlist_available") is True:
            call(headers, "POST", "/hatch/waitlist/join", {})
        if act.get("hatch_wearables_linked") is not True:
            call(headers, "POST", "/hatch/wearables/link", {})

        ccv = str(act.get("ccv_status") or "").lower()
        if act.get("has_provisioned_vm") is not True and ccv in ("", "not_required"):
            code, body = call(headers, "POST", "/hatch/lease_vm", {"hatchling_vm_type": 0})
            vms = body.get("vm_list") if isinstance(body, dict) else None
            if isinstance(vms, list) and vms:
                moved += 1
                continue

        if ccv not in ("", "not_required"):
            stats["仍需核验"] += 1
        else:
            stats["仍候补"] += 1

    print(f"本轮由候补 → 完全可用: {moved}")
    print(f"其余: {stats}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

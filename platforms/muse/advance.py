"""账号推进器：把「条款 → 穿戴 → VM 租约」补完，并回写真实状态。

为什么需要：建号瞬间 accept_tos 往往不记账（受年龄/CCV 状态前置），
所以注册流程里即使调过，也常常是 200 但不落库；等状态推进后重试才会记账。
本模块负责在注册之后（或定时）补齐这三步，让账号真正到达 FULLY_ACTIVATED，
并把 activation_state / label 写回数据库，供前端显示。
"""
from __future__ import annotations

import json

import requests
from sqlmodel import Session, select

from platforms.muse import live_state

MODULE = "http://127.0.0.1:18081"
BASE = "https://hatch-api.meta.ai"
NO_PROXY = {"http": None, "https": None}

# 每账号冷却：同一账号在冷却窗内不再重复 lease_vm，
# 依据 RATE-LIMIT-AK.md：ATTEMPT_BLOCK / PLATFORM_BUDGET 会因反复尝试而加剧。
LEASE_COOLDOWN_S = 1800
_last_lease: dict[str, float] = {}


def _lease_allowed(email: str) -> bool:
    import time
    now = time.time()
    last = _last_lease.get(email)
    if last is None or now - last >= LEASE_COOLDOWN_S:
        _last_lease[email] = now
        return True
    return False



def _call(headers: dict, method: str, path: str, payload: dict | None = None,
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


def advance(attempt_id: int) -> dict:
    """对一个尝试记录执行完整推进，返回 {email, state, steps}。"""
    from core import db
    from core.db import MuseAttempt
    from platforms.muse import app_storage

    with Session(db.engine) as session:
        row = session.get(MuseAttempt, attempt_id)
        if row is None:
            return {"error": "not_found"}
        credentials = app_storage.recoverable_credentials(row) or {}
        public = json.loads(row.public_json or "{}")
        identity = public.get("device_identity") or {}
        device_id = public.get("device_id") or row.device_id or ""
        email = row.email
    token = credentials.get("abra_access_token") or ""
    if not token:
        return {"email": email, "error": "no_token"}

    headers = {"Accept": "application/json", "X-API-Version": "1.0.0",
               "Authorization": "Bearer " + token, **identity}
    query = f"?device_id={device_id}" if device_id else ""
    steps: list[str] = []

    tos = _call(headers, "GET", "/hatch/tos_status")[1]
    if tos.get("has_accepted_tos") is not True:
        version, text = tos.get("disclosure_version"), tos.get("disclosure_text")
        if version and text:
            code, _ = _call(headers, "POST", "/hatch/accept_tos",
                            {"disclosure_version": version, "disclosure_text": text})
            steps.append(f"accept_tos:{code}")

    act = _call(headers, "GET", "/hatch/activation_statuses", query)[1]
    # 候补登记：has_cleared_acquisition=false 且 waitlist_status 为空时，
    # 客户端状态机停在 REQUEST_WAITLIST，必须先 join 才会被服务端排队/放行。
    if not act.get("waitlist_status") and act.get("waitlist_available") is True:
        code, _ = _call(headers, "POST", "/hatch/waitlist/join", {})
        steps.append(f"waitlist_join:{code}")

    if act.get("hatch_wearables_linked") is not True:
        code, _ = _call(headers, "POST", "/hatch/wearables/link", {})
        steps.append(f"wearables:{code}")

    if act.get("has_provisioned_vm") is not True:
        if _lease_allowed(email):
            code, body = _call(headers, "POST", "/hatch/lease_vm", {"hatchling_vm_type": 0})
            vms = body.get("vm_list") if isinstance(body, dict) else None
            steps.append(f"lease_vm:{code}:{'vm' if vms else (body.get('error_title') or 'none')}")
        else:
            steps.append("lease_vm:skip(冷却中)")

    result = live_state.refresh_account(attempt_id)
    return {"email": email, "state": result.get("state"), "label": result.get("label"),
            "steps": steps}


def advance_pending(limit: int = 60) -> dict:
    """推进尚未完全可用的账号（用于定时任务）。"""
    from core import db
    from core.db import MuseAttempt

    with Session(db.engine) as session:
        rows = session.exec(select(MuseAttempt)).all()
    rows = sorted(rows, key=lambda r: r.created_at, reverse=True)[:limit]
    counts: dict[str, int] = {}
    for row in rows:
        try:
            result = advance(row.id)
        except Exception as exc:  # noqa: BLE001
            counts[f"异常:{type(exc).__name__}"] = counts.get(f"异常:{type(exc).__name__}", 0) + 1
            continue
        key = result.get("state") or result.get("error") or "unknown"
        counts[key] = counts.get(key, 0) + 1
    return counts

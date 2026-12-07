"""账号推进器：把「条款 → 穿戴 → VM 租约」补完，并回写真实状态。

为什么需要：建号瞬间 accept_tos 往往不记账（受年龄/CCV 状态前置），
所以注册流程里即使调过，也常常是 200 但不落库；等状态推进后重试才会记账。
本模块负责在注册之后（或定时）补齐这三步，让账号真正到达 FULLY_ACTIVATED，
并把 activation_state / label 写回数据库，供前端显示。
"""
from __future__ import annotations
from platforms.muse.module_endpoint import module_base_url

import json

import requests
from sqlmodel import Session, select

from platforms.muse import live_state
from platforms.muse.account_guard import guarded_account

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


def _lease_payload(device_id: str) -> dict:
    """APK 的完整租约请求体（gateway/LeaseVmRequestJson.java）：
    (hatchling_vm_type, notary_token=true, device_id, attestation_request_id, attestation)
    """
    return {"hatchling_vm_type": 0, "notary_token": True,
            "device_id": str(device_id or "").upper()}


def _lease_with_attestation(headers: dict, device_id: str, first_body: dict) -> tuple[int, dict]:
    """服务端要求证明时：challenge → 本地签 proof → 带证明重发租约。"""
    import uuid

    from platforms.muse import attestation_local

    lease_request_id = str(uuid.uuid4())
    _, challenge_body = _call(headers, "POST", "/hatch/vm_lease_attestation/challenge",
                              {"device_id": str(device_id or "").upper(),
                               "hatchling_vm_type": 0, "lease_operation": "LEASE_VM",
                               "lease_request_id": lease_request_id})
    request = (challenge_body or {}).get("attestation_request") or {}
    if not request.get("challenge"):
        return -1, first_body
    try:
        attestation = attestation_local.build(request["challenge"], request["challenge"])
    except Exception:  # noqa: BLE001
        return -1, first_body
    return _call(headers, "POST", "/hatch/lease_vm",
                 {**_lease_payload(device_id),
                  "attestation_request_id": request.get("request_id"),
                  "attestation": attestation})



def _call(headers: dict, method: str, path: str, payload: dict | None = None,
          query: str = "") -> tuple[int, dict]:
    try:
        resp = requests.post(module_base_url() + "/forward",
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


def _persist_vms(attempt_id: int, vms) -> None:
    """把租约返回的 VM 连接信息（vm_ws_url / vm_auth_token 等）持久化。

    这些是后续跑 agent、起名、聊天的必需凭据；之前只用来判断「有没有 VM」就丢弃了，
    导致账号虽然 has_provisioned_vm=true 却拿不到连接地址。
    """
    if not isinstance(vms, list) or not vms:
        return
    try:
        from core import db
        from core.db import MuseAttempt

        with Session(db.engine) as session:
            row = session.get(MuseAttempt, attempt_id)
            if row is None:
                return
            public = json.loads(row.public_json or "{}")
            public["vm_list"] = vms
            first = vms[0] if isinstance(vms[0], dict) else {}
            for key in ("vm_ws_url", "vm_auth_token", "vm_id", "vm_type", "expires_at"):
                if first.get(key) is not None:
                    public[key] = first[key]
            import datetime as _dt

            public["vm_captured_at"] = _dt.datetime.now(_dt.timezone.utc).isoformat()
            row.public_json = json.dumps(public, ensure_ascii=False)
            session.add(row)
            session.commit()
    except Exception:  # noqa: BLE001
        pass


@guarded_account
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
        # 服务端准入未完成（has_cleared_acquisition=false）时，租约必定被拒且只返回
        # error_title/error_summary（无 retry_after_ms），属资格问题而非限流：
        # 此时只轮询、不发租约，避免无效请求。
        if act.get("has_cleared_acquisition") is not True:
            steps.append("lease_vm:skip(未放行，仅轮询)")
        elif _lease_allowed(email):
            code, body = _call(headers, "POST", "/hatch/lease_vm", _lease_payload(device_id))
            vms = body.get("vm_list") if isinstance(body, dict) else None
            if isinstance(body, dict) and body.get("vm_lease_attestation_requested"):
                code, body = _lease_with_attestation(headers, device_id, body)
                vms = body.get("vm_list") if isinstance(body, dict) else None
                steps.append(f"lease_vm(证明):{code}:{'vm' if vms else (body.get('error_title') or 'none')}")
            else:
                steps.append(f"lease_vm:{code}:{'vm' if vms else (body.get('error_title') or 'none')}")
            _persist_vms(attempt_id, vms)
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

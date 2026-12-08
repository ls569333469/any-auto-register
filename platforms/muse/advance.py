"""显式授权的后续动作入口；共用P72状态、意图和未知结果保护。"""
from __future__ import annotations
from platforms.muse.module_endpoint import module_base_url

import json

import requests
from sqlmodel import Session, select

from platforms.muse import live_state
from platforms.muse.account_guard import guarded_account

BASE = "https://hatch-api.meta.ai"
from .evidence_capture import capture_exchange
NO_PROXY = {"http": None, "https": None}

def _lease_with_attestation(headers: dict, device_id: str, first_body: dict) -> tuple[int, dict]:
    """保留调用契约，但不请求challenge、不自签、不重发租约。"""
    return -1, {"type": "device_attestation_unavailable",
                "vm_lease_attestation_requested": True,
                "need_manual": True}



def _call(headers: dict, method: str, path: str, payload: dict | None = None,
          query: str = "") -> tuple[int, dict]:
    from .runtime_binding import check_active_binding
    check_active_binding()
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
        capture_exchange(method=method, url=BASE + path + query, headers=headers,
                         request_text=json.dumps(payload or {}, ensure_ascii=False),
                         status=int(code_text.strip()), response_text=text)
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
    from core import db
    from core.db import MuseAttempt
    from .app_storage import private_result, seal_public_result
    with Session(db.engine) as session:
        row = session.get(MuseAttempt, attempt_id)
        if row is None:
            raise ValueError("Muse尝试记录不存在，VM凭据未保存")
        public = private_result(row)
        public["vm_list"] = vms
        public["vm_count"] = len(vms)
        first = vms[0] if isinstance(vms[0], dict) else {}
        for key in ("vm_ws_url", "vm_auth_token", "vm_id", "vm_type", "expires_at"):
            if first.get(key) is not None:
                public[key] = first[key]
        import datetime as _dt
        public["vm_captured_at"] = _dt.datetime.now(_dt.timezone.utc).isoformat()
        seal_public_result(row, public)
        session.add(row)
        session.commit()


@guarded_account
def advance(attempt_id: int, *, allowed_actions: tuple[str, ...] = ()) -> dict:
    """对一个尝试记录执行完整推进，返回 {email, state, steps}。"""
    from core import db
    from core.db import MuseAttempt
    from platforms.muse import app_storage

    with Session(db.engine) as session:
        row = session.get(MuseAttempt, attempt_id)
        if row is None:
            return {"error": "not_found"}
        credentials = app_storage.recoverable_credentials(row) or {}
        public = app_storage.private_result(row)
        email = row.email
    # 先判 token：没有 access token 的记录无论如何都推进不了，
    # 必须在此之前不做任何设备侧动作（此前会白跑一次 ADB 绑定校验）。
    token = credentials.get("abra_access_token") or ""
    if not token:
        return {"email": email, "error": "no_token"}
    from .runtime_binding import current_binding, request_headers
    device_id = current_binding().installation_id

    from urllib.parse import urlencode
    headers = request_headers(token)
    query = '?' + urlencode({'device_id': device_id})
    from .action_contract import execute_plan
    profile = {'first_name': public.get('muse_first_name'), 'last_name': public.get('muse_last_name')}
    def observe():
        return live_state.build_snapshot(headers, query, registration=public.get('registration', ''),
            result_code=public.get('result_code', ''))
    plan = execute_plan(attempt_id, observe=observe,
        read_terms=lambda: _call(headers, 'GET', '/hatch/tos_status'),
        sender=lambda path, payload: _call(headers, 'POST', path, payload),
        allowed_actions=allowed_actions, profile=profile, authorization_source='advance_allowed_actions')
    result = live_state.refresh_account(attempt_id)
    blocked = next((item for item in plan['steps'] if not item.get('ok')), None)
    return {'email': email, 'state': result.get('state'), 'label': result.get('label'),
            'steps': plan['steps'], **({'need_manual': True, 'error': blocked.get('error') or blocked['outcome']}
                                      if blocked else {})}

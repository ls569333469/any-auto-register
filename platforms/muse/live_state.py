"""实时读取账号真实激活状态并回写数据库。

背景：`public["access"]` 是**建号时刻的聚合快照**。后续推进（accept_tos 记账、
wearables 关联、lease_vm 交付）不会自动改它，于是前端一直显示"候补中"。
本模块负责：读真实状态 → 复算 ActivationState → 回写 access，让页面与事实一致。
"""
from __future__ import annotations
from platforms.muse.module_endpoint import module_base_url

import json
from datetime import datetime, timezone
from time import monotonic

import requests
from sqlmodel import Session

from core import db
from core.db import MuseAttempt
from platforms.muse import app_storage
from platforms.muse.account_guard import guarded_account
from .evidence_capture import capture_exchange

BASE = "https://hatch-api.meta.ai"
NO_PROXY = {"http": None, "https": None}

from platforms.muse.account_state import STATE_LABELS

def _pending_reason(state: str, activation: dict) -> str:
    """给前端一句「为什么还没通」，避免把服务端状态误当成程序卡死。"""
    if state == "FULLY_ACTIVATED":
        return ""
    if state in ("ALREADY_WAITLISTED", "LIMITED_WAITLIST", "REQUEST_WAITLIST"):
        cleared = activation.get("has_cleared_acquisition")
        entry = activation.get("invite_code_entry_available")
        return (f"服务端未放行：has_cleared_acquisition={cleared}、"
                f"邀请码入口={'开' if entry else '闭'}（客户端无自助放行接口）")
    if state == "AGE_VERIFICATION":
        return (f"需年龄核验：ccv_status={activation.get('ccv_status')}；"
                f"可用核验方式以本次服务端响应为准")
    if state in ("REQUEST_INVITE_CODE", "GEO_BLOCKED", "NO_ACCESS", "BLOCKED", "NDA"):
        return f"需人工条件：{STATE_LABELS.get(state, state)}"
    return f"待完成：{STATE_LABELS.get(state, state)}"


def _call(headers: dict, path: str, query: str = "") -> dict:
    return call_status(headers, path, query)[1]


def call_status(headers: dict, path: str, query: str = "", *, observation=None) -> tuple[int, dict]:
    """Return HTTP status and an object; transport/schema errors stay explicit."""
    import json as _json
    from .runtime_binding import check_active_binding
    check_active_binding()
    from .status_observation import evidence_reference, utc_now
    started = monotonic()
    metadata = observation if isinstance(observation, dict) else {}
    try:
        resp = requests.post(module_base_url() + "/forward",
                             json={"url": BASE + path + query, "method": "GET",
                                   "headers": headers, "body": ""},
                             timeout=45, proxies=NO_PROXY)
        resp.raise_for_status()
        envelope = resp.json()
        result = envelope.get("result", "") if isinstance(envelope, dict) else ""
        if not isinstance(result, str):
            return -1, {"__error__": "invalid_module_envelope"}
        if "|" not in result:
            return -1, {"__error__": "invalid_module_result"}
        code_s, _, body = result.partition("|")
        code = int(code_s) if code_s.isdigit() and 100 <= int(code_s) <= 599 else -1
        metadata['response_received_at'] = utc_now()
        try:
            reference = capture_exchange(method="GET", url=BASE + path + query, headers=headers,
                              request_text="", status=code, response_text=body)
            metadata['evidence_ref'] = evidence_reference(reference)
            metadata['evidence_status'] = 'saved' if metadata['evidence_ref'] else 'not_configured'
        except Exception:
            # 已收到的HTTP结果不因本地取证失败而变成网络失败。
            metadata['evidence_status'] = 'failed'
        try:
            data = _json.loads(body)
        except Exception:  # noqa: BLE001
            return code, {"__error__": "bad_json"}
        if not isinstance(data, dict):
            return code, {"__error__": "invalid_status_object"}
        if not (200 <= code < 300):
            d = data if isinstance(data, dict) else {}
            d.setdefault("__error__", f"HTTP {code}: {d.get('detail') or d.get('title') or ''}")
            return code, d
        return code, data
    except Exception as exc:  # noqa: BLE001
        try:
            reference = capture_exchange(method='GET', url=BASE + path + query,
                headers=headers, request_text='', status=None, response_text='', error_type=type(exc).__name__)
            metadata['evidence_ref'] = evidence_reference(reference)
            metadata['evidence_status'] = 'saved' if metadata['evidence_ref'] else 'not_configured'
        except Exception:
            metadata['evidence_status'] = 'failed'
        return -1, {"__error__": type(exc).__name__}
    finally:
        metadata['duration_ms'] = round((monotonic() - started) * 1000, 3)


def build_snapshot(headers: dict, query: str = "", *, observations=None, **context) -> dict:
    """Collect GET observations only. No remote account mutation or old snapshot merge."""
    from platforms.muse import account_state as st
    from .status_observation import (endpoint_observation, status_input, utc_now,
                                     http_status_or_none, ACTIVATION, TERMS, AGE)
    records = observations if isinstance(observations, list) else []
    from .runtime_binding import BindingError
    binding_failure = None
    def read(path, scope='session', params=''):
        nonlocal binding_failure
        metadata = {}
        checked_at = utc_now()
        if binding_failure is None:
            try:
                code, body = call_status(headers, path, params, observation=metadata)
            except BindingError as exc:
                binding_failure = exc.state
        if binding_failure is not None:
            records.append({'path': path, 'query_context': scope, 'checked_at': checked_at,
                            'http_status': None, 'outcome': binding_failure})
            return -1, {'__error__': 'binding_' + binding_failure}
        records.append(endpoint_observation(path, scope, code, body,
                                            checked_at=checked_at, metadata=metadata))
        return code, status_input(path, code, body)
    code, activation = read(ACTIVATION)
    tos_code, tos = read(TERMS)
    age_code, age = read(AGE)
    if query:
        read(ACTIVATION, 'installation', query)
    snapshot = st.build_snapshot(activation, tos, age, http_status=http_status_or_none(code), query_ok=code > 0,
                             tos_supplied=True, age_supplied=True,
                             tos_http_status=http_status_or_none(tos_code),
                             age_http_status=http_status_or_none(age_code), **context)
    if binding_failure:
        snapshot['errors'].append('binding_' + binding_failure)
    return snapshot


def compute_activation_state(activation: dict, tos_accepted: bool) -> str:
    """Compatibility wrapper around the common pure classifier."""
    from platforms.muse import account_state as st
    snapshot = st.build_snapshot(activation, {"has_accepted_tos": tos_accepted},
                                 tos_supplied=True)
    return st.verdict(snapshot)["state"]


def _update_account_row(email: str, access: dict, *, attempt_id=None, account_id=None,
                        diagnostic_snapshot=None, diagnostics=None) -> bool:
    """把状态同步进 accounts 表（页面读的是这张表的 extra_json）。"""
    from sqlmodel import select as _select
    from core.db import AccountModel as Account
    with Session(db.engine) as session:
        rows = session.exec(_select(Account).where(Account.email == email, Account.platform == "muse")).all()
        updated = False
        for acc in rows:
            try:
                extra = json.loads(acc.extra_json or "{}")
            except Exception:  # noqa: BLE001
                continue
            if account_id is not None:
                if acc.id != account_id:
                    continue
            if attempt_id is None or (extra.get("muse_attempt_id") or (extra.get("muse_result") or {}).get("attempt_id")) != attempt_id:
                continue
            result = extra.get("muse_result") or {}
            merged = {} if diagnostic_snapshot is not None else dict(result.get("access") or {})
            merged.update(access)
            if "query_error" not in access:
                merged.pop("query_error", None)
            # Old refreshes wrote these raw/boolean fields outside the contract.
            for legacy_key in ("tos_accepted", "waitlist_raw", "ccv_status"):
                merged.pop(legacy_key, None)
            result["access"] = merged
            if diagnostic_snapshot is not None:
                result["diagnostic_snapshot"] = diagnostic_snapshot
                result["activation_snapshot"] = diagnostic_snapshot["activation"]
            if diagnostics is not None:
                result['diagnostics'] = diagnostics
            from .evidence_redaction import public_projection
            clean = public_projection(result)
            if clean != result:
                attempt = session.get(MuseAttempt, attempt_id) if attempt_id else None
                if attempt is None:
                    # 缺明确归属时不删除历史资料；公开读取仍采用白名单。
                    raise ValueError("账号摘要缺少可保全的尝试关联")
                app_storage.archive_account_extra(attempt, acc.id, acc.extra_json)
                session.add(attempt)
            extra["muse_result"] = clean
            acc.extra_json = json.dumps(extra, ensure_ascii=False)
            session.add(acc)
            updated = True
        if updated:
            session.commit()
    return updated

def _record_binding_failure(attempt_id, state):
    """仅本地记录检查被阻断；不取得新节点、不制造HTTP响应或自动绑定。"""
    from .account_guard import account_guard
    from . import account_state as st
    from .status_observation import apply_observations, utc_now, ACTIVATION, TERMS, AGE
    with account_guard(attempt_id), Session(db.engine) as session:
        row = session.get(MuseAttempt, attempt_id)
        if row is None:
            return False
        public = app_storage.private_result(row)
        snapshot = st.build_snapshot(http_status=None, query_ok=False,
            registration=public.get('registration', ''), result_code=public.get('result_code', ''))
        snapshot['errors'].append('binding_' + state)
        decision = st.verdict(snapshot)
        metadata = st.meta(decision['state'])
        public['access'] = {**snapshot['access'], 'activation_state': decision['state'],
            'activation_label': metadata.label, 'query_error': 'binding_' + state,
            'checked_at': utc_now(), 'next_action': '请核对账号保存的Android节点绑定',
            'repair': 'manual', 'reason': '未发出远端状态请求', 'repair_steps': [],
            'terminal': False, 'pending_reason': '未发出远端状态请求', 'waitlist_device': 'unknown'}
        public.update(activation_snapshot=snapshot['activation'], diagnostic_snapshot=snapshot,
                      activation_verdict=decision)
        planned = [{'path': path, 'query_context': 'session', 'checked_at': utc_now(),
                    'http_status': None, 'outcome': state} for path in (ACTIVATION, TERMS, AGE)]
        diagnostics = apply_observations(public, planned)
        app_storage.seal_public_result(row, public)
        session.add(row); session.commit()
        _update_account_row(row.email, public['access'], attempt_id=row.id,
            account_id=public.get('account_id'), diagnostic_snapshot=snapshot, diagnostics=diagnostics)
        return True


@guarded_account(on_binding_failure=_record_binding_failure)
def refresh_account(attempt_id: int) -> dict:
    """Read status, persist Attempt, then explicitly report Account synchronization."""
    with Session(db.engine) as session:
        row = session.get(MuseAttempt, attempt_id)
        if row is None:
            return {"error": "not_found"}
        credentials = app_storage.recoverable_credentials(row) or {}
        public = app_storage.private_result(row)
        from .runtime_binding import current_binding, request_headers
        device_id = current_binding().installation_id
        token = credentials.get("abra_access_token") or ""
        from platforms.muse import account_state as st
        observations = []
        if not token:
            snapshot = st.build_snapshot(has_credentials=False,
                http_status=None, query_ok=False,
                result_code=public.get("result_code", ""), registration=public.get("registration", ""))
        else:
            from urllib.parse import urlencode
            headers = request_headers(token)
            query = '?' + urlencode({'device_id': device_id})
            snapshot = build_snapshot(headers, query, result_code=public.get("result_code", ""),
                                      registration=public.get("registration", ""), observations=observations)
        decision = st.verdict(snapshot)
        state = decision["state"]
        metadata = st.meta(state)
        activation = snapshot["activation"]
        access = dict(snapshot["access"])
        access.update(activation_state=state, activation_label=metadata.label,
            reason=metadata.reason, next_action=metadata.action, repair=metadata.repair,
            repair_steps=decision["actions"], terminal=st.is_terminal(state),
            pending_reason="；".join(STATE_LABELS[code] for code in decision["blockers"]),
            checked_at=datetime.now(timezone.utc).isoformat(timespec="seconds"))
        if snapshot["errors"]:
            access["query_error"] = ", ".join(snapshot["errors"])
        device_observation = next((item for item in reversed(observations)
            if item['path'] == '/hatch/activation_statuses' and item['query_context'] == 'installation'), {})
        access['waitlist_device'] = device_observation.get('snapshot', {}).get('waitlist', 'unknown')
        public["access"] = access
        public["activation_verdict"] = decision
        public["activation_snapshot"] = activation
        public["diagnostic_snapshot"] = snapshot
        from .status_observation import apply_observations
        diagnostics = apply_observations(public, observations)
        if any(item.get('evidence_status') == 'failed' for item in observations):
            public['evidence_storage'] = 'incomplete'
        # 查询期间取证使用独立短事务；避免旧ORM缓存覆盖刚追加的响应证据。
        session.refresh(row, attribute_names=["evidence_cipher"])
        app_storage.seal_public_result(row, public)
        session.add(row)
        session.commit()
        email = row.email
        try:
            synced = _update_account_row(email, dict(access), attempt_id=row.id,
                account_id=public.get("account_id"), diagnostic_snapshot=snapshot, diagnostics=diagnostics)
            sync_status = "updated" if synced else "no_linked_account"
        except Exception:  # noqa: BLE001
            sync_status = "failed"
        result = {"email": email, "state": state, "label": STATE_LABELS.get(state, state),
                  "account_sync": sync_status, "diagnostics": diagnostics}
        binding_error = next((error for error in snapshot['errors'] if error.startswith('binding_')), None)
        if binding_error:
            result.update(error=binding_error.removeprefix('binding_'),
                          binding_state=binding_error.removeprefix('binding_'),
                          ok=False, need_manual=True, diagnostics_persisted=True)
        return result


def refresh_all(limit: int = 200, repair: bool = False) -> dict:
    """刷新一批账号的真实状态。

    repair=False（默认）：只查服务端并回写状态，不改变账号。
    repair=True        ：仅允许诊断计划中的复查，不据此授权远端账号变更。
    """
    from sqlmodel import select as _select
    with Session(db.engine) as session:
        rows = session.exec(_select(MuseAttempt)).all()
        ids = [r.id for r in sorted(rows, key=lambda r: r.created_at, reverse=True)[:limit]]
    counts: dict[str, int] = {}
    repaired = 0
    need_manual = 0
    errors = []
    for attempt_id in ids:
        try:
            result = refresh_account(attempt_id)
        except Exception as exc:  # isolate one broken record; do not expose exception text
            errors.append({"attempt_id": attempt_id, "error": type(exc).__name__})
            counts["QUERY_FAILED"] = counts.get("QUERY_FAILED", 0) + 1
            continue
        key = result.get("state") or result.get("error") or "unknown"
        counts[key] = counts.get(key, 0) + 1
        if not repair:
            continue
        # 只对「可自动修」的状态动手，终态和人工态跳过
        from platforms.muse import account_state as _st
        from platforms.muse import repair as _repair
        meta = _st.meta(key)
        if meta.repair != "auto" or _st.is_terminal(key):
            continue
        rec = _repair.repair_account(attempt_id)
        after = rec.get("after") or key
        if after != key:
            counts[key] = max(0, counts.get(key, 1) - 1)
            if counts[key] == 0:
                del counts[key]
            counts[after] = counts.get(after, 0) + 1
        if after == "FULLY_ACTIVATED" and after != key:
            repaired += 1
        if rec.get("need_manual") or rec.get("need_cdp"):
            need_manual += 1
    out = {"counts": counts, "repaired": repaired, "need_manual": need_manual, "errors": errors}
    return out


def refresh_selected(account_ids: list[int]) -> dict:
    """Query exactly the selected Muse accounts; never fall back to recent rows."""
    from sqlmodel import select
    from core.db import AccountModel

    ids = list(dict.fromkeys(account_ids))
    if not ids or len(ids) > 200:
        raise ValueError("请选择 1 到 200 个 Muse 账号")
    with Session(db.engine) as session:
        accounts = session.exec(select(AccountModel).where(AccountModel.id.in_(ids))).all()
        by_id = {row.id: row for row in accounts}
        if any(key not in by_id or by_id[key].platform != "muse" for key in ids):
            raise ValueError("选中记录包含不存在或不属于 Muse 的账号，未执行刷新")
        targets = []
        for account_id in ids:
            account = by_id[account_id]
            try:
                extra = account.get_extra()
                attempt_id = extra.get("muse_attempt_id") or (extra.get("muse_result") or {}).get("attempt_id")
                attempt = session.get(MuseAttempt, attempt_id) if isinstance(attempt_id, str) else None
                public = json.loads(attempt.public_json or "{}") if attempt else {}
                valid = (attempt is not None and attempt.email == account.email
                         and public.get("account_id") in (None, account_id))
            except (ValueError, TypeError, AttributeError):
                attempt_id, valid = None, False
            targets.append((account_id, attempt_id if valid else None))

    output = {"total": len(ids), "updated": 0, "failed": 0, "skipped": 0,
              "counts": {}, "details": []}
    for account_id, attempt_id in targets:
        detail = {"account_id": account_id}
        started = monotonic()
        if attempt_id is None:
            detail.update(outcome="skipped", error="未找到与该账号一致的注册记录")
        else:
            try:
                result = refresh_account(attempt_id)
                state = result.get("state")
                from .public_schema import result_projection
                diagnostics = result_projection({'diagnostics': result.get('diagnostics')}).get('diagnostics')
                last_check = diagnostics.get('last_check') if isinstance(diagnostics, dict) else None
                endpoints = last_check.get('endpoints', []) if isinstance(last_check, dict) else []
                detail['endpoints'] = endpoints
                failed = (not state or state == "QUERY_FAILED" or result.get("account_sync") != "updated")
                detail.update(state=state, label=result.get("label"),
                              outcome="failed" if failed else "updated")
                if failed:
                    binding_errors = {
                        'account_busy': '账号正被其他操作占用',
                        'node_busy': '该设备正被注册或维护任务占用',
                        'manual_control': '该设备正在申请或处于人工接管，自动查询已停止',
                        'node_control_unavailable': '设备控制记录不可读取，自动查询已停止',
                        'legacy_unbound': '该账号尚未关联Android节点，未执行远端查询',
                        'identity_changed': 'App安装身份已变化，状态查询已停止，请核对原节点',
                        'configuration_conflict': '账号绑定与设备配置不一致，状态查询已停止',
                        'unavailable': '绑定节点或证据暂不可用，未切换到默认设备',
                        'lock_order_conflict': '设备控制锁顺序冲突，请查看服务日志',
                    }
                    detail["error"] = binding_errors.get(result.get('error')) or (
                        "账号状态同步失败" if result.get("account_sync") not in (None, "updated")
                        else "状态查询失败，请检查设备连接或账号凭据")
                if failed and not result.get('error') and result.get('account_sync') in (None, 'updated'):
                    failed_endpoints = [item for item in endpoints if item.get('outcome') != 'received']
                    if failed_endpoints:
                        detail['error'] = '；'.join(
                            f"{item.get('path')} [{item.get('query_context')}]："
                            + (f"HTTP {item['http_status']}，" if item.get('http_status') is not None else '')
                            + str(item.get('outcome', 'unconfirmed')) for item in failed_endpoints)
                if state:
                    output["counts"][state] = output["counts"].get(state, 0) + 1
            except Exception:
                detail.update(outcome="failed", error="状态查询异常，请查看服务日志")
        detail["duration_ms"] = max(0, round((monotonic() - started) * 1000))
        output[detail["outcome"]] += 1
        output["details"].append(detail)
    return output

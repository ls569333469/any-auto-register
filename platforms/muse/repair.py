# -*- coding: utf-8 -*-
"""执行诊断计划并反馈最终状态。

刷新按钮只查状态；修复默认预演，远端动作需要单独的动作授权。
不能因某接口未调用就保证无 403，也不假设写接口天然幂等。
"""
from __future__ import annotations

import json
import time

from platforms.muse import account_state as st
from platforms.muse import app_storage, live_state
from platforms.muse.account_guard import guarded_account
from .evidence_capture import capture_exchange

MAX_ROUNDS = 3


def _headers(row) -> tuple[dict | None, dict]:
    public = app_storage.private_result(row)
    cred = app_storage.recoverable_credentials(row) or {}
    token = cred.get("abra_access_token") or ""
    if not token:
        return None, public
    from .runtime_binding import request_headers
    return request_headers(token), public


def _post(h, path, body=None):
    return _forward(h, "POST", path, body)


def _get(h, path, query=""):
    return _forward(h, "GET", path, None, query)


def _forward(h, method, path, body=None, query=""):
    import requests
    from .runtime_binding import check_active_binding
    check_active_binding()

    from platforms.muse.module_endpoint import module_base_url
    base = "https://hatch-api.meta.ai"
    no_proxy = {"http": None, "https": None}
    payload = json.dumps(body) if body is not None else ""
    try:
        r = requests.post(module_base_url() + "/forward", json={
            "url": base + path + query, "method": method,
            "headers": h, "body": payload,
        }, timeout=45, proxies=no_proxy)
        raw = str(r.json().get("result", ""))
        cs, _, text = raw.partition("|")
        code = int(cs) if cs.lstrip("-").isdigit() else -1
        capture_exchange(method=method, url=base + path + query, headers=h,
                         request_text=payload, status=code, response_text=text)
        try:
            return code, json.loads(text)
        except Exception:  # noqa: BLE001
            return code, {"_raw": text[:200]}
    except Exception as exc:  # noqa: BLE001
        return -1, {"_err": type(exc).__name__}


# ---------------------------------------------------------------- 单步执行

def _execute_followup(row, h, action, payload, *, authorized=False):
    from .action_contract import execute_action
    if row is None or authorized is not True:
        return {'step': action, 'ok': False, 'outcome': 'not_executed',
                'error': 'action_confirmation_required' if row is not None else 'not_found'}
    public = app_storage.private_result(row)
    snapshot = live_state.build_snapshot(h, registration=public.get('registration', ''),
        result_code=public.get('result_code', ''))
    result = execute_action(row.id, action, snapshot, payload,
        lambda path, body: _post(h, path, body), authorized=True,
        authorization_source='repair_confirmed_actions')
    body = result.pop('body', None)
    if action == 'lease_vm' and result['ok'] and isinstance(body, dict):
        _persist_vm(row, body.get('vm_list'))
    return result


def _do_accept_tos(row, h, *, authorized=False) -> dict:
    if row is None or authorized is not True:
        return _execute_followup(row, h, 'accept_tos', {}, authorized=authorized)
    code, tos = _get(h, '/hatch/tos_status')
    if code != 200 or not isinstance(tos, dict) or tos.get('has_accepted_tos') is not False:
        return {'step': 'accept_tos', 'ok': False, 'outcome': 'not_executed', 'error': 'current_terms_required'}
    payload = {key: tos.get(key) for key in ('disclosure_version', 'disclosure_text')}
    return _execute_followup(row, h, 'accept_tos', payload, authorized=authorized)


def _do_waitlist(row, h, *, authorized=False) -> dict:
    return _execute_followup(row, h, 'waitlist_join', {}, authorized=authorized)


def _do_wearables(row, h, *, authorized=False) -> dict:
    return _execute_followup(row, h, 'wearables_link', {}, authorized=authorized)


def _do_viewer_name(row, h, *, authorized=False) -> dict:
    public = app_storage.private_result(row) if row is not None else {}
    payload = {'first_name': public.get('muse_first_name'), 'last_name': public.get('muse_last_name')}
    return _execute_followup(row, h, 'viewer_name', payload, authorized=authorized)


def _do_lease(row, h, *, authorized=False) -> dict:
    from .runtime_binding import current_binding
    binding = current_binding()
    return _execute_followup(row, h, 'lease_vm', {'hatchling_vm_type': 0, 'notary_token': True,
        'device_id': binding.installation_id if binding else None}, authorized=authorized)


def _do_relogin(row, h) -> dict:
    from .relogin import request_relogin
    return request_relogin(row.id)


def _do_refresh_token(row, h) -> dict:
    from .token_refresh import refresh_credentials
    return refresh_credentials(row.id, dry_run=False)


def _persist_vm(row, vms) -> None:
    from .advance import _persist_vms
    _persist_vms(row.id, vms)


STEP_FUNCS = {
    "refresh_token": _do_refresh_token,
    "accept_tos": _do_accept_tos,
    "waitlist_join": _do_waitlist,
    "wearables_link": _do_wearables,
    "viewer_name": _do_viewer_name,
    "lease_vm": _do_lease,
    "relogin": _do_relogin,
}


# ---------------------------------------------------------------- 主入口

def _read_state(row, headers) -> str:
    """Use the same full snapshot as refresh; never classify activation in isolation."""
    public = json.loads(row.public_json or "{}")
    context = {"result_code": public.get("result_code", ""),
               "registration": public.get("registration", "")}
    if headers:
        from urllib.parse import urlencode
        from .runtime_binding import current_binding
        query = '?' + urlencode({'device_id': current_binding().installation_id})
        snapshot = live_state.build_snapshot(headers, query, **context)
    else:
        snapshot = st.build_snapshot(has_credentials=False, **context)
    return st.verdict(snapshot)["state"]


@guarded_account
def repair_account(attempt_id: int, *, max_rounds: int = MAX_ROUNDS,
                   allow_manual: bool = False, dry_run: bool = True,
                   allowed_actions: tuple[str, ...] = ()) -> dict:
    """对一个账号执行修复。返回可展示的完整过程。"""
    from sqlmodel import Session

    from core.db import MuseAttempt, engine

    record = {"attempt_id": attempt_id, "steps": [], "before": None, "after": None,
              "ok": False, "dry_run": dry_run}
    executed = set()
    for _round in range(max_rounds):
        with Session(engine) as session:
            row = session.get(MuseAttempt, attempt_id)
            if row is None:
                record["error"] = "not_found"
                return record
            h, _public = _headers(row)
            state = _read_state(row, h)
            if record["before"] is None:
                record["before"] = state
            record["after"] = state

            if st.is_terminal(state):
                record["ok"] = state == "FULLY_ACTIVATED"
                record["terminal"] = True
                if st.meta(state).repair == "manual":
                    record["need_manual"] = True
                    record["note"] = st.meta(state).action
                break

            m = st.meta(state)
            if m.repair == "manual" and not allow_manual:
                record["need_manual"] = True
                record["note"] = m.action
                break
            if m.repair == "none":
                record["note"] = m.reason
                break

            actions = st.plan(state)
            if not actions:
                break
            if dry_run:
                record["planned_actions"] = actions
                if "refresh_token" in actions:
                    from .token_refresh import refresh_credentials
                    record["preflight"] = refresh_credentials(attempt_id, dry_run=True)
                break

            progressed = False
            for action in actions:
                # Plans describe an observation, not permission to act on stale data.
                fresh_state = _read_state(row, h)
                record["after"] = fresh_state
                if action not in st.plan(fresh_state):
                    record["precondition_changed"] = True
                    if st.meta(fresh_state).repair == "manual":
                        record["need_manual"] = True
                    break
                if action == "recheck":
                    record["steps"].append({"step": "recheck", "state": fresh_state,
                                            "ok": fresh_state != "QUERY_FAILED"})
                    if fresh_state == "QUERY_FAILED":
                        record.update(outcome="unknown", failed_step="recheck")
                    break
                if action == "fb_link":
                    # 需要设备浏览器 + CDP，超出本模块能力，交给上层
                    record["steps"].append({"step": "fb_link", "http": None,
                                            "ok": False, "note": "需 CDP 关联，未自动执行"})
                    record["need_cdp"] = True
                    break
                fn = STEP_FUNCS.get(action)
                if fn is None:
                    record["error"] = "unsupported_action"
                    break
                if action not in allowed_actions:
                    record["error"] = "action_confirmation_required"
                    break
                if action in executed:
                    record["error"] = "action_already_attempted"
                    break
                executed.add(action)
                out = (fn(row, h, authorized=True) if action in {'accept_tos', 'waitlist_join',
                       'wearables_link', 'viewer_name', 'lease_vm'} else fn(row, h))
                record["steps"].append(out)
                if out.get("need_manual"):
                    record["need_manual"] = True
                if not out.get("ok"):
                    record["outcome"] = "unknown" if out.get("http", -1) in (-1, None) else "failed"
                    record["failed_step"] = action
                    break
                if out.get("ok"):
                    progressed = True
                time.sleep(0.4)

            if record.get("failed_step") or not progressed:
                break

    # 收尾复查并刷新入库状态
    if not dry_run:
        try:
            final = live_state.refresh_account(attempt_id)
            if final.get("state"):
                record["after"] = final["state"]
                record["ok"] = final["state"] == "FULLY_ACTIVATED"
                record["terminal"] = st.is_terminal(final["state"])
            else:
                record["ok"] = False
                record["final_query_error"] = final.get("error", "missing_state")
        except Exception:  # noqa: BLE001
            record["ok"] = False
            record["final_query_error"] = "query_failed"
    # Account credentials remain encrypted; the audit contains only safe outcomes.
    with Session(engine) as session:
        row = session.get(MuseAttempt, attempt_id)
        if row:
            public = app_storage.private_result(row)
            public["last_repair"] = record
            app_storage.seal_public_result(row, public)
            session.add(row)
            session.commit()
    return record


def repair_pending(limit: int = 30) -> dict:
    """批量修复：把「可自动修」的账号过一遍。"""
    from sqlmodel import Session, select

    from core.db import MuseAttempt, engine

    with Session(engine) as session:
        rows = [r for r in session.exec(select(MuseAttempt)).all() if r.created_at]
    rows.sort(key=lambda r: r.created_at, reverse=True)

    out = {"scanned": 0, "repaired": 0, "need_manual": 0, "details": []}
    for row in rows[:limit]:
        rec = repair_account(row.id)
        out["scanned"] += 1
        if rec.get("after") == "FULLY_ACTIVATED":
            out["repaired"] += 1
        elif rec.get("need_manual") or rec.get("need_cdp"):
            out["need_manual"] += 1
        out["details"].append({"email": row.email, "before": rec.get("before"),
                               "after": rec.get("after"), "ok": rec.get("ok")})
    return out

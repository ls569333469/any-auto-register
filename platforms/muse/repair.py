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

MAX_ROUNDS = 3


def _headers(row) -> tuple[dict | None, dict]:
    public = json.loads(row.public_json or "{}")
    cred = app_storage.recoverable_credentials(row) or {}
    token = cred.get("abra_access_token") or ""
    if not token:
        return None, public
    ident = public.get("device_identity") or {}
    h = {"Accept": "application/json", "X-API-Version": "1.0.0",
         "Content-Type": "application/json; charset=utf-8",
         "Authorization": "Bearer " + token}
    ua = public.get("user_agent")
    if ua:
        h["User-Agent"] = ua
    for k, v in ident.items():
        if v:
            h[k] = str(v)
    return h, public


def _post(h, path, body=None):
    return _forward(h, "POST", path, body)


def _get(h, path, query=""):
    return _forward(h, "GET", path, None, query)


def _forward(h, method, path, body=None, query=""):
    import requests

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
        try:
            return code, json.loads(text)
        except Exception:  # noqa: BLE001
            return code, {"_raw": text[:200]}
    except Exception as exc:  # noqa: BLE001
        return -1, {"_err": type(exc).__name__}


# ---------------------------------------------------------------- 单步执行

def _do_accept_tos(row, h) -> dict:
    code, tos = _get(h, "/hatch/tos_status")
    if code != 200:
        return {"step": "accept_tos", "http": code, "ok": False, "note": "读条款失败"}
    if tos.get("has_accepted_tos") is True:
        return {"step": "accept_tos", "http": code, "ok": True, "note": "已是接受状态"}
    ver = tos.get("disclosure_version") or tos.get("content_version") or ""
    txt = tos.get("disclosure_text") or ""
    if not ver:
        return {"step": "accept_tos", "http": code, "ok": False, "note": "缺 disclosure_version"}
    code2, _ = _post(h, "/hatch/accept_tos",
                     {"disclosure_version": ver, "disclosure_text": txt})
    code3, reread = _get(h, "/hatch/tos_status")
    accepted = reread.get("has_accepted_tos") if code3 == 200 else None
    return {"step": "accept_tos", "http": code2, "ok": accepted is True,
            "note": f"accept={code2} 复核 has_accepted_tos={accepted}"}


def _do_waitlist(row, h) -> dict:
    code, _ = _post(h, "/hatch/waitlist/join", {})
    return {"step": "waitlist_join", "http": code, "ok": 200 <= code < 300}


def _do_wearables(row, h) -> dict:
    code, _ = _post(h, "/hatch/wearables/link", {})
    return {"step": "wearables_link", "http": code, "ok": 200 <= code < 300}


def _do_viewer_name(row, h) -> dict:
    public = json.loads(row.public_json or "{}")
    first = str(public.get("muse_first_name") or "Nolan")
    last = str(public.get("muse_last_name") or "Hazel")
    code, _ = _post(h, "/hatch/viewer/name",
                    {"first_name": first, "last_name": last})
    return {"step": "viewer_name", "http": code, "ok": 200 <= code < 300}


def _do_lease(row, h) -> dict:
    code, body = _post(h, "/hatch/lease_vm",
                       {"hatchling_vm_type": 0})
    vms = body.get("vm_list") if isinstance(body, dict) else None
    if isinstance(body, dict) and body.get("vm_lease_attestation_requested"):
        return {"step": "lease_vm", "http": code, "ok": False,
                "need_manual": True, "note": "需要真实设备证明，请在官方客户端继续"}
    if vms:
        _persist_vm(row, vms)
        return {"step": "lease_vm", "http": code, "ok": True,
                "note": f"拿到 VM {vms[0].get('vm_name')}"}
    return {"step": "lease_vm", "http": code, "ok": False,
            "note": str((body or {}).get("error_title") or "无 vm_list")[:60]}


def _do_relogin(row, h) -> dict:
    from .relogin import request_relogin
    return request_relogin(row.id)


def _do_refresh_token(row, h) -> dict:
    from .token_refresh import refresh_credentials
    return refresh_credentials(row.id, dry_run=False)


def _persist_vm(row, vms) -> None:
    from sqlmodel import Session

    from core.db import MuseAttempt, engine
    public = json.loads(row.public_json or "{}")
    v0 = vms[0]
    public["vm_ws_url"] = v0.get("vm_ws_url")
    public["vm_name"] = v0.get("vm_name")
    public["vm_auth_token_present"] = bool(v0.get("vm_auth_token"))
    with Session(engine) as session:
        db_row = session.get(MuseAttempt, row.id)
        if db_row:
            db_row.public_json = json.dumps(public, ensure_ascii=False)
            session.add(db_row)
            session.commit()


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
        device_id = public.get("device_id") or row.device_id or ""
        query = f"?device_id={device_id}" if device_id else ""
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
                out = fn(row, h)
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
            public = json.loads(row.public_json or "{}")
            public["last_repair"] = record
            row.public_json = json.dumps(public, ensure_ascii=False)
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

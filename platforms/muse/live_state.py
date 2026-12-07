"""实时读取账号真实激活状态并回写数据库。

背景：`public["access"]` 是**建号时刻的聚合快照**。后续推进（accept_tos 记账、
wearables 关联、lease_vm 交付）不会自动改它，于是前端一直显示"候补中"。
本模块负责：读真实状态 → 复算 ActivationState → 回写 access，让页面与事实一致。
"""
from __future__ import annotations
from platforms.muse.module_endpoint import module_base_url

import json
from datetime import datetime, timezone

import requests
from sqlmodel import Session

from core import db
from core.db import MuseAttempt
from platforms.muse import app_storage
from platforms.muse.account_guard import guarded_account

BASE = "https://hatch-api.meta.ai"
NO_PROXY = {"http": None, "https": None}

from platforms.muse.account_state import STATE_LABELS

# 兜底 UA：注册链路与状态查询必须用同一套客户端标识
_DEFAULT_UA = ("Dalvik/2.1.0 (Linux; U; Android 12; NTH-AN00 Build/6c68859.1) ")
_DEFAULT_UA += ("[FBAN/AuraForAndroid;FBAV/18.0.0.8.161;FBPN/com.facebook.aura;")
_DEFAULT_UA += ("FBLC/zh_CN_%23Hans;FBMF/Xiaomi;FBBD/MuMu;FBDV/NTH-AN00;")
_DEFAULT_UA += ("FBSV/12;FBOP/1;FBCA/arm64-v8a;]")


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
                f"SELFIE/ID 两种方式均返回 method_not_allowed")
    if state in ("REQUEST_INVITE_CODE", "GEO_BLOCKED", "NO_ACCESS", "BLOCKED", "NDA"):
        return f"需人工条件：{STATE_LABELS.get(state, state)}"
    return f"待完成：{STATE_LABELS.get(state, state)}"


def _call(headers: dict, path: str, query: str = "") -> dict:
    return call_status(headers, path, query)[1]


def call_status(headers: dict, path: str, query: str = "") -> tuple[int, dict]:
    """Return HTTP status and an object; transport/schema errors stay explicit."""
    import json as _json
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
        code = int(code_s) if code_s.lstrip("-").isdigit() else -1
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
        return -1, {"__error__": type(exc).__name__}


def build_snapshot(headers: dict, query: str = "", **context) -> dict:
    """Collect GET observations only. No remote account mutation or old snapshot merge."""
    from platforms.muse import account_state as st
    code, activation = call_status(headers, "/hatch/activation_statuses", query)
    tos = _call(headers, "/hatch/tos_status")
    age = _call(headers, "/hatch/age_verification/status")
    return st.build_snapshot(activation, tos, age, http_status=code, query_ok=code > 0,
                             tos_supplied=True, age_supplied=True, **context)


def compute_activation_state(activation: dict, tos_accepted: bool) -> str:
    """Compatibility wrapper around the common pure classifier."""
    from platforms.muse import account_state as st
    snapshot = st.build_snapshot(activation, {"has_accepted_tos": tos_accepted},
                                 tos_supplied=True)
    return st.verdict(snapshot)["state"]


def _update_account_row(email: str, access: dict, *, attempt_id=None, account_id=None,
                        diagnostic_snapshot=None) -> bool:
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
            elif attempt_id is None or (extra.get("muse_attempt_id") or (extra.get("muse_result") or {}).get("attempt_id")) != attempt_id:
                continue
            result = extra.get("muse_result") or {}
            merged = dict(result.get("access") or {})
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
            extra["muse_result"] = result
            acc.extra_json = json.dumps(extra, ensure_ascii=False)
            session.add(acc)
            updated = True
        if updated:
            session.commit()
    return updated

@guarded_account
def refresh_account(attempt_id: int) -> dict:
    """Read status, persist Attempt, then explicitly report Account synchronization."""
    with Session(db.engine) as session:
        row = session.get(MuseAttempt, attempt_id)
        if row is None:
            return {"error": "not_found"}
        credentials = app_storage.recoverable_credentials(row) or {}
        public = json.loads(row.public_json or "{}")
        identity = public.get("device_identity") or {}
        device_id = public.get("device_id") or row.device_id or ""
        token = credentials.get("abra_access_token") or ""
        from platforms.muse import account_state as st
        if not token:
            snapshot = st.build_snapshot(has_credentials=False,
                result_code=public.get("result_code", ""), registration=public.get("registration", ""))
        else:
            headers = {"Accept": "application/json", "X-API-Version": "1.0.0",
                       "Content-Type": "application/json; charset=utf-8",
                       "User-Agent": public.get("user_agent") or _DEFAULT_UA,
                       "Authorization": "Bearer " + token, **identity}
            query = f"?device_id={device_id}" if device_id else ""
            snapshot = build_snapshot(headers, query, result_code=public.get("result_code", ""),
                                      registration=public.get("registration", ""))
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
        previous_access = public.get("access")
        if isinstance(previous_access, dict) and isinstance(previous_access.get("waitlist_device"), str):
            access["waitlist_device"] = previous_access["waitlist_device"]
        public["access"] = access
        public["activation_verdict"] = decision
        public["activation_snapshot"] = activation
        public["diagnostic_snapshot"] = snapshot
        row.public_json = json.dumps(public, ensure_ascii=False)
        session.add(row)
        session.commit()
        email = row.email
        try:
            synced = _update_account_row(email, dict(access), attempt_id=row.id,
                account_id=public.get("account_id"), diagnostic_snapshot=snapshot)
            sync_status = "updated" if synced else "no_linked_account"
        except Exception:  # noqa: BLE001
            sync_status = "failed"
        return {"email": email, "state": state, "label": STATE_LABELS.get(state, state),
                "account_sync": sync_status}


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
        if attempt_id is None:
            detail.update(outcome="skipped", error="未找到与该账号一致的注册记录")
        else:
            try:
                result = refresh_account(attempt_id)
                state = result.get("state")
                failed = (not state or state == "QUERY_FAILED" or result.get("account_sync") != "updated")
                detail.update(state=state, label=result.get("label"),
                              outcome="failed" if failed else "updated")
                if failed:
                    detail["error"] = ("账号正被其他操作占用" if result.get("error") == "account_busy"
                        else "账号状态同步失败" if result.get("account_sync") not in (None, "updated")
                        else "状态查询失败，请检查设备连接或账号凭据")
                if state:
                    output["counts"][state] = output["counts"].get(state, 0) + 1
            except Exception:
                detail.update(outcome="failed", error="状态查询异常，请查看服务日志")
        output[detail["outcome"]] += 1
        output["details"].append(detail)
    return output

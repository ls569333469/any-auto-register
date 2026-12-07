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

BASE = "https://hatch-api.meta.ai"
NO_PROXY = {"http": None, "https": None}

STATE_LABELS = {
    "LOADING": "数据未齐",
    "QUERY_FAILED": "状态查询失败",
    "RETOS": "需重新确认条款",
    "REQUEST_INVITE_CODE": "需邀请码",
    "REQUEST_WAITLIST": "待申请候补",
    "ALREADY_WAITLISTED": "候补中",
    "LIMITED_WAITLIST": "候补受限",
    "GEO_BLOCKED": "地区封锁",
    "NO_ACCESS": "无访问资格",
    "NDA": "待签 NDA",
    "BLOCKED": "被封锁",
    "AGE_VERIFICATION": "需年龄核验",
    "DISCLOSURE_ToS": "待接受条款",
    "WEARABLES_LINKING": "待关联穿戴",
    "NAME_REQUIRED": "待补名字",
    "CONFIDENTIAL_VM_SETUP": "待选虚拟机",
    "VM_PROVISIONING": "虚拟机交付中",
    "FULLY_ACTIVATED": "完全可用",
}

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
    try:
        resp = requests.post(module_base_url() + "/forward",
                             json={"url": BASE + path + query, "method": "GET",
                                   "headers": headers, "body": ""},
                             timeout=45, proxies=NO_PROXY)
        result = resp.json().get("result", "")
        if "|" not in result:
            return {"__error__": f"no_pipe_in_result: {str(result)[:120]}"}
        code_s, _, body = result.partition("|")
        code = int(code_s) if code_s.lstrip("-").isdigit() else -1
        if not (200 <= code < 300):
            # 401/403 的响应体是合法 JSON，不能当成功；必须显式标错
            try:
                detail = json.loads(body).get("detail") or json.loads(body).get("title") or ""
            except Exception:  # noqa: BLE001
                detail = body[:100]
            return {"__error__": f"HTTP {code}: {detail}"[:180]}
        return json.loads(body)
    except Exception as exc:  # noqa: BLE001
        # 不再吞异常：带上错误标记，让上游能显示真实原因而不是「数据未齐」
        return {"__error__": f"{type(exc).__name__}: {exc}"[:180]}


def compute_activation_state(activation: dict, tos_accepted: bool) -> str:
    """复刻客户端 ActivationState.Companion.getCurrentActivationState 的判定顺序。"""
    if not activation or activation.get("has_hatch_access") is None:
        return "LOADING"
    if any(activation.get(k) is None for k in ("has_cleared_acquisition",
                                               "invite_code_entry_available",
                                               "waitlist_available")):
        return "LOADING"
    waitlist = str(activation.get("waitlist_status") or "").upper() or None
    cleared = activation.get("has_cleared_acquisition") is True
    if activation.get("retos") is not None:
        return "RETOS"
    if waitlist in ("WAITLISTED", "LIMITED") and not cleared and activation.get("waitlist_available") is True:
        return "LIMITED_WAITLIST" if waitlist == "LIMITED" else "ALREADY_WAITLISTED"
    if waitlist is None and not cleared and activation.get("waitlist_available") is True:
        return "REQUEST_WAITLIST"
    if waitlist is None and not cleared and activation.get("invite_code_entry_available") is True:
        return "REQUEST_INVITE_CODE"
    if activation.get("has_hatch_access") is False:
        return "NO_ACCESS"
    if activation.get("is_nda_required") is True:
        return "NDA"
    ccv = str(activation.get("ccv_status") or "").upper() or None
    if ccv == "BLOCKED":
        return "BLOCKED"
    if ccv not in (None, "NOT_REQUIRED"):
        return "AGE_VERIFICATION"
    if not tos_accepted:
        return "DISCLOSURE_ToS"
    if activation.get("hatch_wearables_linked") is not True:
        return "WEARABLES_LINKING"
    if activation.get("requires_name") is True:
        return "NAME_REQUIRED"
    vm = activation.get("has_provisioned_vm")
    if activation.get("is_vm_type_selection_required") is True and vm is False:
        return "CONFIDENTIAL_VM_SETUP"
    return "FULLY_ACTIVATED" if vm is True else "VM_PROVISIONING"



def _update_account_row(email: str, access: dict) -> bool:
    """把状态同步进 accounts 表（页面读的是这张表的 extra_json）。"""
    from sqlmodel import select as _select
    from core.db import AccountModel as Account
    with Session(db.engine) as session:
        rows = session.exec(_select(Account).where(Account.email == email)).all()
        updated = False
        for acc in rows:
            try:
                extra = json.loads(acc.extra_json or "{}")
            except Exception:  # noqa: BLE001
                continue
            result = extra.get("muse_result") or {}
            merged = dict(result.get("access") or {})
            merged.update(access)
            result["access"] = merged
            extra["muse_result"] = result
            acc.extra_json = json.dumps(extra, ensure_ascii=False)
            session.add(acc)
            updated = True
        if updated:
            session.commit()
    return updated

def refresh_account(attempt_id: int) -> dict:
    """读真实状态并回写 access / activation_state（在同一 Session 内完成）。"""
    from sqlmodel import select as _select
    with Session(db.engine) as session:
        row = session.get(MuseAttempt, attempt_id)
        if row is None:
            return {"error": "not_found"}
        credentials = app_storage.recoverable_credentials(row) or {}
        public = json.loads(row.public_json or "{}")
        identity = public.get("device_identity") or {}
        device_id = public.get("device_id") or row.device_id or ""
        token = credentials.get("abra_access_token") or ""
        if not token:
            return {"email": row.email, "error": "no_token"}

        # 与注册链路一致：缺 User-Agent 会被服务端判为异常客户端
        headers = {"Accept": "application/json", "X-API-Version": "1.0.0",
                   "Content-Type": "application/json; charset=utf-8",
                   "User-Agent": public.get("user_agent") or _DEFAULT_UA,
                   "Authorization": "Bearer " + token, **identity}
        query = f"?device_id={device_id}" if device_id else ""
        activation = _call(headers, "/hatch/activation_statuses", query)
        tos = _call(headers, "/hatch/tos_status")
        age = _call(headers, "/hatch/age_verification/status")

        query_error = activation.get("__error__") or tos.get("__error__") or age.get("__error__")
        state = compute_activation_state(activation, bool(tos.get("has_accepted_tos")))
        access = public.setdefault("access", {})
        if query_error:
            # 真实失败原因必须可见，否则前端只会显示「数据未齐」
            access["query_error"] = query_error
            state = "QUERY_FAILED"
        else:
            access.pop("query_error", None)
        access["activation_state"] = state
        access["activation_label"] = STATE_LABELS.get(state, state)
        access["pending_reason"] = _pending_reason(state, activation)
        access["checked_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
        if activation.get("waitlist_status"):
            access["waitlist"] = "admitted" if str(activation["waitlist_status"]).upper() in (
                "ADMITTED", "ACTIVATED") else "joined"
        access["waitlist_raw"] = activation.get("waitlist_status")
        access["ccv_status"] = activation.get("ccv_status")
        access["hatch_access"] = activation.get("has_hatch_access")
        access["vm"] = activation.get("has_provisioned_vm")
        access["tos_accepted"] = tos.get("has_accepted_tos")
        access["age_verification"] = "not_required" if (
            str(age.get("state")).upper() == "NOT_REQUIRED" and
            str(activation.get("ccv_status") or "").upper() in ("", "NOT_REQUIRED")
        ) else "required"

        public["activation_snapshot"] = activation
        row.public_json = json.dumps(public, ensure_ascii=False)
        session.add(row)
        session.commit()
        email = row.email
        try:
            _update_account_row(email, dict(access))
        except Exception:  # noqa: BLE001
            pass
        return {"email": email, "state": state, "label": STATE_LABELS.get(state, state)}


def refresh_all(limit: int = 200) -> dict:
    from sqlmodel import select as _select
    with Session(db.engine) as session:
        rows = session.exec(_select(MuseAttempt)).all()
        ids = [r.id for r in sorted(rows, key=lambda r: r.created_at, reverse=True)[:limit]]
    counts: dict[str, int] = {}
    for attempt_id in ids:
        result = refresh_account(attempt_id)
        key = result.get("state") or result.get("error") or "unknown"
        counts[key] = counts.get(key, 0) + 1
    return counts

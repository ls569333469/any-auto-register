"""Pure account diagnostics; no networking, account mutations or bypass actions."""
from __future__ import annotations

from dataclasses import dataclass
from .app_result import DIMENSIONS
from .account_status import classify_native_activation_status, classify_native_terms_status

DIMENSION_VALUES = {
    "age_verification": frozenset(("required", "not_required", "blocked", "pending",
        "failed_retryable", "failed_final", "not_supported", "unknown", "conflict")),
    "waitlist": frozenset(("joined", "unknown", "conflict")),
    "geo_access": frozenset(("restricted", "not_geo_gated", "unknown")),
    "terms": frozenset(("accepted", "not_accepted", "unknown")),
    "activation": frozenset(("completed", "incomplete", "unknown")),
    "hatch_access": frozenset(("granted", "not_granted", "unknown")),
    "vm": frozenset(("provisioned", "not_provisioned", "unknown")),
    "chat": frozenset(("unknown", "verified")),
}


@dataclass(frozen=True)
class StateMeta:
    code: str
    label: str
    reason: str
    action: str
    repair: str = "manual"
    order: int = 99


_LABELS = {
    "LOADING": "数据未齐", "QUERY_FAILED": "状态查询失败",
    "RETOS": "需重新确认条款", "REQUEST_INVITE_CODE": "需邀请码",
    "REQUEST_WAITLIST": "待申请候补", "ALREADY_WAITLISTED": "候补中",
    "LIMITED_WAITLIST": "候补受限", "GEO_BLOCKED": "地区封锁",
    "NO_ACCESS": "无访问资格", "NDA": "待签 NDA", "BLOCKED": "被封锁",
    "AGE_VERIFICATION": "需年龄核验", "DISCLOSURE_ToS": "待接受条款",
    "WEARABLES_LINKING": "待关联穿戴", "NAME_REQUIRED": "待补名字",
    "CONFIDENTIAL_VM_SETUP": "待选虚拟机", "VM_PROVISIONING": "虚拟机交付中",
    "FULLY_ACTIVATED": "激活条件已满足", "CHECKPOINT_REQUIRED": "需安全验证",
    "CREDENTIAL_LOST": "凭据缺失或失效", "NOT_CREATED": "本次开户被拒绝",
}
STATE_META = {
    code: StateMeta(code, label, label, "请在官方客户端核对并完成所需操作", order=i)
    for i, (code, label) in enumerate(_LABELS.items())
}
for _code in ("QUERY_FAILED", "LOADING"):
    STATE_META[_code] = StateMeta(_code, _LABELS[_code], "本次证据不足，不能判断账号可用性",
                                 "稍后重新查询", "auto", 0)
STATE_META["FULLY_ACTIVATED"] = StateMeta(
    "FULLY_ACTIVATED", _LABELS["FULLY_ACTIVATED"],
    "已采集的激活条件满足；未据此认定聊天已验证", "无需自动操作", "none", 99)
STATE_META["CREDENTIAL_LOST"] = StateMeta(
    "CREDENTIAL_LOST", _LABELS["CREDENTIAL_LOST"], "凭据缺失或服务端返回 401",
    "预演凭据恢复，明确确认后用已有 refresh_token 换新凭据", "auto", 0)
STATE_LABELS = {code: item.label for code, item in STATE_META.items()}


def meta(code: str) -> StateMeta:
    return STATE_META.get(code) or StateMeta(code, code, "未知状态", "请人工核对")


def _valid(body) -> bool:
    return isinstance(body, dict) and bool(body) and "__error__" not in body


def build_snapshot(activation=None, tos=None, age=None, *, http_status=200,
                   query_ok=True, has_credentials=True, result_code="",
                   registration="", tos_supplied=False, age_supplied=False,
                   tos_http_status=None, age_http_status=None) -> dict:
    """Build one observation from supplied responses; no I/O or old-value merge."""
    raw = activation if isinstance(activation, dict) else {}
    good = query_ok and http_status == 200 and _valid(activation)
    access = {key: "unknown" for key in DIMENSIONS}
    errors = []
    if good:
        evidence = classify_native_activation_status(raw)
        access.update({k: evidence[k] for k in DIMENSIONS})
        if str(raw.get("waitlist_status") or "").upper() in ("WAITLISTED", "LIMITED"):
            access["waitlist"] = "joined"
    else:
        errors.append("activation_query_failed")
    if tos_supplied:
        tos_valid = _valid(tos) and tos_http_status in (None, 200)
        access["terms"] = (classify_native_terms_status(tos)["terms"] if tos_valid else "unknown")
        if not tos_valid:
            errors.append("terms_query_failed")
    if age_supplied:
        if not _valid(age) or age_http_status not in (None, 200):
            access["age_verification"] = "unknown"
            errors.append("age_query_failed")
        else:
            age_value = {
                "NOT_REQUIRED": "not_required", "REQUIRED": "required", "PENDING": "pending",
                "FAILED_RETRYABLE": "failed_retryable", "FAILED_FINAL": "failed_final",
                "NOT_SUPPORTED": "not_supported",
            }.get(age.get("state") if isinstance(age.get("state"), str) else "", "unknown")
            current = access["age_verification"]
            access["age_verification"] = (
                "conflict" if current != "unknown" and age_value != "unknown" and current != age_value
                else age_value)
    for key, values in DIMENSION_VALUES.items():
        if access[key] not in values:
            access[key] = "unknown"
    return {"access": access, "activation": raw, "errors": errors,
            "http_status": http_status, "has_credentials": bool(has_credentials),
            "result_code": result_code, "registration": registration,
            "activation_valid": good,
            "age_state": age.get("state") if _valid(age) and age_http_status in (None, 200) else None,
            "endpoint_http_statuses": {'activation': http_status, 'terms': tos_http_status, 'age': age_http_status},
            "endpoint_error_types": {
                'terms': 'checkpointRequired' if isinstance(tos, dict) and tos.get('type') == 'checkpointRequired' else None,
                'age': 'checkpointRequired' if isinstance(age, dict) and age.get('type') == 'checkpointRequired' else None}}


def verdict(snapshot: dict) -> dict:
    """Collect independent blockers; choose presentation only after collection."""
    raw = snapshot.get("activation") or {}
    access = snapshot.get("access") or {}
    blockers = []

    def add(condition, code):
        if condition and code not in blockers:
            blockers.append(code)

    status = snapshot.get("http_status", 200)
    add(snapshot.get("registration") != "created" and
        str(snapshot.get("result_code") or "").startswith("registrationBlocked"), "NOT_CREATED")
    statuses = snapshot.get('endpoint_http_statuses') or {}
    types = snapshot.get('endpoint_error_types') or {}
    add(not snapshot.get("has_credentials", True) or status == 401 or 401 in statuses.values(), "CREDENTIAL_LOST")
    add(status == 403 and raw.get("type") == "checkpointRequired" or any(
        statuses.get(key) == 403 and types.get(key) == 'checkpointRequired' for key in ('terms', 'age')),
        "CHECKPOINT_REQUIRED")
    add(bool(snapshot.get("errors")) or not snapshot.get("activation_valid", True), "QUERY_FAILED")
    if raw and any(type(raw.get(key)) is not bool for key in (
            "has_hatch_access", "has_cleared_acquisition",
            "invite_code_entry_available", "waitlist_available")):
        add(True, "LOADING")
    add(raw.get("retos") is not None, "RETOS")
    cleared = raw.get("has_cleared_acquisition")
    waitlist = str(raw.get("waitlist_status") or "").upper()
    add(cleared is False and raw.get("waitlist_available") is True and waitlist == "LIMITED",
        "LIMITED_WAITLIST")
    add(cleared is False and raw.get("waitlist_available") is True and waitlist == "WAITLISTED",
        "ALREADY_WAITLISTED")
    add(cleared is False and not waitlist and raw.get("waitlist_available") is True,
        "REQUEST_WAITLIST")
    add(cleared is False and not waitlist and raw.get("invite_code_entry_available") is True,
        "REQUEST_INVITE_CODE")
    add(not raw and access.get("waitlist") == "joined", "ALREADY_WAITLISTED")
    add(access.get("hatch_access") == "not_granted", "NO_ACCESS")
    add(raw.get("is_nda_required") is True, "NDA")
    add(str(raw.get("ccv_status") or "").upper() == "BLOCKED" or
        access.get("age_verification") in ("blocked", "failed_final"), "BLOCKED")
    add(access.get("geo_access") == "restricted", "GEO_BLOCKED")
    add(access.get("age_verification") in ("required", "pending", "failed_retryable", "not_supported"),
        "AGE_VERIFICATION")
    add(str(raw.get("ccv_status") or "").upper() == "CCV_REQUIRED" or
        snapshot.get("age_state") in ("REQUIRED", "PENDING", "FAILED_RETRYABLE", "NOT_SUPPORTED"),
        "AGE_VERIFICATION")
    add(access.get("terms") == "not_accepted", "DISCLOSURE_ToS")
    add(raw.get("hatch_wearables_linked") is False, "WEARABLES_LINKING")
    add(raw.get("requires_name") is True, "NAME_REQUIRED")
    add(raw.get("is_vm_type_selection_required") is True and access.get("vm") != "provisioned",
        "CONFIDENTIAL_VM_SETUP")
    add(access.get("vm") == "not_provisioned", "VM_PROVISIONING")
    required = {"age_verification": "not_required", "terms": "accepted",
                "hatch_access": "granted", "geo_access": "not_geo_gated",
                "activation": "completed", "vm": "provisioned"}
    dimensions_complete = all(access.get(k) == v for k, v in required.items())
    raw_complete = not snapshot.get("dimensions_only", False) and (
        all(type(raw.get(k)) is bool for k in ("has_cleared_acquisition",
            "invite_code_entry_available", "waitlist_available", "hatch_wearables_linked",
            "requires_name", "is_vm_type_selection_required"))
        and raw.get("hatch_wearables_linked") is True)
    add(not dimensions_complete or not raw_complete, "LOADING")
    state = blockers[0] if blockers else "FULLY_ACTIVATED"
    return {"usable": not blockers, "state": state, "blockers": blockers,
            "actions": plan(state)}


def classify(activation, *, query_ok=True, http_status=200, has_credentials=True,
             result_code="", registration="") -> str:
    return verdict(build_snapshot(activation, query_ok=query_ok, http_status=http_status,
        has_credentials=has_credentials, result_code=result_code, registration=registration))["state"]


def from_access(access: dict) -> str:
    """Legacy display fallback; aggregate dimensions cannot prove completeness."""
    source = access if isinstance(access, dict) else {}
    clean = {k: source.get(k) if isinstance(source.get(k), str) and source[k] in allowed else "unknown"
             for k, allowed in DIMENSION_VALUES.items()}
    return verdict({"access": clean, "activation": {}, "dimensions_only": True})["state"]


def from_public(public: dict) -> dict:
    """Recompute from persisted same-round evidence, never only aggregate access."""
    snapshot = public.get("diagnostic_snapshot")
    if isinstance(snapshot, dict) and isinstance(snapshot.get("activation"), dict):
        return verdict(snapshot)
    raw = public.get("activation_snapshot")
    if isinstance(raw, dict) and raw:
        snapshot = build_snapshot(raw, result_code=public.get("result_code", ""),
                                  registration=public.get("registration", ""))
        # A historical activation body cannot replace newer auxiliary failures.
        observed = public.get("access") or {}
        if observed.get("query_error"):
            snapshot["errors"].append("persisted_query_failed")
        for key in ("age_verification", "terms"):
            value = observed.get(key)
            if value in DIMENSION_VALUES[key]:
                snapshot["access"][key] = value
        return verdict(snapshot)
    state = from_access(public.get("access") or {})
    return {"state": state, "usable": False, "blockers": [state], "actions": plan(state)}


# A plan describes an action; execution still requires a separate explicit grant.
REPAIR_STEPS = {"recheck": "重新查询状态", "refresh_token": "刷新已有凭据"}
REPAIR_PLAN = {code: (["recheck"] if code in ("QUERY_FAILED", "LOADING") else [])
               for code in STATE_META}
REPAIR_PLAN["CREDENTIAL_LOST"] = ["refresh_token"]


def plan(state_code: str) -> list[str]:
    return list(REPAIR_PLAN.get(state_code, []))


def is_terminal(state_code: str) -> bool:
    return state_code in ("FULLY_ACTIVATED", "NOT_CREATED", "BLOCKED", "GEO_BLOCKED",
                          "NDA", "CONFIDENTIAL_VM_SETUP", "CHECKPOINT_REQUIRED")


def describe(state_code: str) -> dict:
    m = meta(state_code)
    return {"code": m.code, "label": m.label, "reason": m.reason, "action": m.action,
            "repair": m.repair, "steps": plan(state_code), "terminal": is_terminal(state_code)}


def summarize(codes: list[str]) -> list[dict]:
    from collections import Counter
    return sorted([dict(describe(code), count=n, order=meta(code).order)
                   for code, n in Counter(codes).items()], key=lambda row: row["order"])

"""Muse 注册结果与登录准入快照分开解释；不从凭证推断可用性。"""
from __future__ import annotations

from datetime import datetime, timezone


CREDENTIAL_FIELDS = ("abra_access_token", "abra_user_id", "frl_access_token", "frl_account_id")


def _boolean(value, true_value: str, false_value: str) -> str:
    # 字符串 "false"、0、null 均不能当作服务端布尔状态。
    if value is True:
        return true_value
    if value is False:
        return false_value
    return "unknown"


def _base(source: str, observed_at: str | None, context: dict | None) -> dict:
    # 每次观察独立保留，不把其他账号/出口/旧会话的状态拼进新快照。
    # 不接收代理 URL、Cookie、token、邮箱或服务器任意响应正文。
    allowed_context = ("account_ref", "session_ref", "client", "egress_ip", "country")
    return {
        "source": source,
        "observed_at": observed_at,
        "recorded_at": datetime.now(timezone.utc).isoformat(),
        "context": {key: context[key] for key in allowed_context
                    if context and isinstance(context.get(key), str)},
        "age_verification": "unknown",
        "waitlist": "unknown",
        "geo_access": "unknown",
        "terms": "unknown",
        "activation": "unknown",
        "hatch_access": "unknown",
        "vm": "unknown",
        "chat": "unknown",
    }


def classify_admission_status(status: dict, *, observed_at: str | None = None,
                              context: dict | None = None) -> dict:
    """输入同次登录的实际准入 status 对象，不是 token 响应或任意递归搜索结果。

    字段和值来自 07 第二节的真实 SSR 快照及客户端分支证据。
    新枚举/字段保守标 unknown，不把 false 当作未通过或账号无效。
    """
    result = _base("admission_status", observed_at, context)
    age = status.get("ccvStatus")
    if isinstance(age, str):
        result["age_verification"] = {
            "ccv_required": "required", "blocked": "blocked", "not_required": "not_required",
        }.get(age, "unknown")
    if status.get("waitlistStatus") == "waitlisted":
        result["waitlist"] = "joined"
    result["geo_access"] = _boolean(status.get("isGeoGated"), "restricted", "not_geo_gated")
    result["terms"] = _boolean(status.get("isTosAccepted"), "accepted", "not_accepted")
    result["activation"] = _boolean(status.get("hasCompletedActivation"), "completed", "incomplete")
    result["hatch_access"] = _boolean(status.get("hasHatchAccess"), "granted", "not_granted")
    result["vm"] = _boolean(status.get("hasProvisionedVm"), "provisioned", "not_provisioned")
    # 即使 access + activation + VM 都为 true，也没有验证真实聊天请求。
    return result


def classify_page_observation(page: str, *, observed_at: str | None = None,
                              context: dict | None = None) -> dict:
    """调用者明确识别页面内容后记录；页面结论不伪装成服务器 JSON 字段。"""
    result = _base("page_observation", observed_at, context)
    if page == "age_verification_required":
        result["age_verification"] = "required"
    elif page == "waitlist_invitation":
        result["waitlist"] = "invited_to_join"
    elif page == "waitlist_joined":
        result["waitlist"] = "joined"
    else:
        raise ValueError("没有已核对的页面状态映射")
    return result


def classify_age_verification_status(data: dict, *, observed_at: str | None = None,
                                     context: dict | None = None) -> dict:
    """App GET /hatch/age_verification/status 的独立状态，不混用 Web ccvStatus。"""
    result = _base("app_age_verification_status", observed_at, context)
    state = data.get("state")
    result["age_verification"] = {
        "NOT_REQUIRED": "not_required", "REQUIRED": "required", "PENDING": "pending",
        "CONFIRMED": "confirmed", "FAILED_RETRYABLE": "failed_retryable",
        "FAILED_FINAL": "failed_final", "NOT_SUPPORTED": "not_supported",
    }.get(state, "unknown") if isinstance(state, str) else "unknown"
    # 这些仅是该接口返回的方法，不能外推为 Web/所有地区的全部核验方式。
    methods = data.get("methods")
    result["age_methods"] = [m for m in methods if m in ("SELFIE", "ID")] if isinstance(methods, list) else []
    retries = data.get("retries_left")
    result["age_retries_left"] = retries if type(retries) is int and retries >= 0 else None
    return result


def classify_native_activation_status(data: dict, *, observed_at: str | None = None,
                                      context: dict | None = None) -> dict:
    """App activation_statuses 的真实 snake_case 字段；映射以现场样本为依据。"""
    mapping = {
        "ccv_status": "ccvStatus", "waitlist_status": "waitlistStatus",
        "is_in_geoblocked_region": "isGeoGated", "is_tos_accepted": "isTosAccepted",
        "has_completed_hatch_activation": "hasCompletedActivation",
        "has_hatch_access": "hasHatchAccess", "has_provisioned_vm": "hasProvisionedVm",
    }
    result = classify_admission_status({target: data[source] for source, target in mapping.items()
                                       if source in data}, observed_at=observed_at, context=context)
    result["source"] = "app_activation_status"
    methods = data.get("age_verification_methods")
    result["age_methods"] = [m for m in methods if m in ("CREDIT_CARD", "FACEBOOK", "INSTAGRAM", "SELFIE", "ID")] if isinstance(methods, list) else []
    return result


def classify_native_terms_status(data: dict, *, observed_at: str | None = None,
                                context: dict | None = None) -> dict:
    result = _base("app_terms_status", observed_at, context)
    result["terms"] = _boolean(data.get("has_accepted_tos"), "accepted", "not_accepted")
    # 保留服务端下发的条款版本与实体信息：accept_tos 必须用它们，丢掉就无法激活。
    version = data.get("disclosure_version")
    if isinstance(version, str) and version.strip():
        result["disclosure_version"] = version.strip()
    result["meta_ai_tos_accepted"] = _boolean(data.get("has_accepted_meta_ai_tos"),
                                              "accepted", "not_accepted")
    return result


def classify_completion_response(data: dict, *, http_status: int,
                                 observed_at: str | None = None, context: dict | None = None) -> dict:
    """只输出安全摘要，不复制凭证。201/200 与完整凭证共同确认开户。"""
    credentials_received = all(isinstance(data.get(key), str) and data[key].strip()
                               for key in CREDENTIAL_FIELDS)
    created = 200 <= http_status < 300 and credentials_received
    return {
        "registration": "created" if created else "unknown",
        "credentials": "received" if created else "unconfirmed",
        "refresh_token_present": bool(created and isinstance(data.get("refresh_token"), str)
                                      and data["refresh_token"].strip()),
        "access": _base("registration_response", observed_at, context),
    }

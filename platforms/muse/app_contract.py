"""APK认证返回的分支分类；公开结果仅含本地固定类型，不含服务端句柄。"""
from .app_terms import completion_itemized_terms
ERROR_MESSAGES = {
    "underageRegistration": "服务端按未达注册年龄拒绝开户，请核对本轮真实出生日期。",
    "registrationBlocked": "服务端拒绝本次开户，具体原因未确认。",
}

OBJECT_INTERACTIONS = ("attestation_request", "os_age_collection", "ntp_upsell",
    "ntp_upsell_choice", "ntp_upsell_pending", "tos_consent_screen",
    "two_factor_decline", "two_factor_linking", "two_factor_meta_account")
BOOLEAN_INTERACTIONS = ("checkpoint_required", "two_factor_required", "account_selection_required",
    "reactivation_required", "requires_consent", "show_muse_transparency")


def interaction_requirements(data):
    kinds = [key for key in OBJECT_INTERACTIONS if data.get(key) is not None]
    # 模型类型异常也不能被当作false后继续；交给显式待处理结果。
    kinds.extend(key for key in BOOLEAN_INTERACTIONS if data.get(key) is True or
                 (data.get(key) is not None and type(data.get(key)) is not bool))
    kinds.extend(key for key in ("login_challenge_context", "tos_consent_items") if data.get(key))
    # selection_state是上下文，不能仅因它非空就跳过合法completion分支。
    if data.get("selection_state") and not isinstance(data["selection_state"], str):
        kinds.append("selection_state")
    elif (data.get("selection_state") and data.get("registration_state") != "proceed_to_completion"
            and "account_selection_required" not in kinds):
        kinds.append("account_selection_required")
    # Only a validated completion disclosure is locally supported; linking/NTP/runtime challenges remain blocking.
    if completion_itemized_terms(data) is not None:
        kinds = [kind for kind in kinds if kind not in {"tos_consent_screen", "tos_consent_items"}
                 and not (kind == "requires_consent" and data.get(kind) is True)]
    elif data.get("disclosure_presentation") == "itemized_consent_screen" and "tos_consent_screen" not in kinds:
        kinds.append("tos_consent_screen")
    return [{"kind": kind, "phase": "before_completion",
             "status": "runtime_required" if kind in {"os_age_collection", "attestation_request"} else "not_implemented",
             "reason": {"os_age_collection": "android_os_age_integration_unavailable",
                        "attestation_request": "device_attestation_unavailable"}.get(kind, "interaction_not_implemented")}
            for kind in kinds]


def public_error_message(server_type=None, *, unknown=False, requirements=(), result_code=None):
    if result_code == "terms_declined":
        return "用户拒绝当前条款，未提交开户。"
    if result_code == "terms_evidence_unavailable":
        return "条款确认记录未能加密保存，未提交开户。"
    if unknown:
        return "开户结果未知，请核对原尝试；未重新提交。"
    if server_type in ERROR_MESSAGES:
        return ERROR_MESSAGES[server_type]
    if requirements:
        return "服务端返回开户前处理要求，当前客户端尚不能完成；未继续提交注册。"
    return "本轮处理已结束，请查看处理阶段和结果码。"

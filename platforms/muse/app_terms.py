"""Completion-only consent. Local selections are never added to the APK request model."""
from copy import deepcopy
import hashlib
import json


def completion_itemized_terms(data):
    """Return a validated completion disclosure, or None for unknown/other branches."""
    if (data.get("registration_state") != "proceed_to_completion" or
            not isinstance(data.get("completion_handle"), str) or not data["completion_handle"].strip() or
            data.get("disclosure_presentation") != "itemized_consent_screen"):
        return None
    terms, screen, items = data.get("tos"), data.get("tos_consent_screen"), data.get("tos_consent_items")
    if (not isinstance(terms, dict) or not isinstance(terms.get("content_version"), str) or
            not terms["content_version"].strip() or not isinstance(screen, dict) or
            not isinstance(items, list) or not 1 <= len(items) <= 64):
        return None
    fields = ("agree_to_all_label", "confirm_label", "decline_label", "footer", "subtitle", "title")
    if any(not isinstance(screen.get(key), str) for key in fields) or not screen["title"].strip():
        return None
    normalized = []
    for item in items:
        if (not isinstance(item, dict) or type(item.get("mandatory")) is not bool or
                not isinstance(item.get("title"), str) or not item["title"].strip() or
                not isinstance(item.get("subtitle_runs"), list)):
            return None
        runs = item["subtitle_runs"]
        if any(not isinstance(run, dict) or not isinstance(run.get("text"), str) or
               run.get("token") is not None for run in runs):
            # Tokenized links need their own resolver; do not turn unresolved disclosures into consent.
            return None
        normalized.append({"title": item["title"], "mandatory": item["mandatory"],
                           "subtitle_runs": [{"text": run["text"]} for run in runs]})
    result = deepcopy(terms)
    result.update(presentation="itemized_consent_screen", consent_screen={key: screen[key] for key in fields},
                  consent_items=normalized)
    result["confirmation_digest"] = hashlib.sha256(
        json.dumps(result, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()).hexdigest()
    return result


def validate_confirmation(terms, value, confirmation_id=None):
    """Validate untrusted UI input again before persisting and before completion."""
    version = terms.get("content_version")
    if not isinstance(version, str) or not version:
        raise ValueError("条款版本无效")
    itemized = terms.get("presentation") == "itemized_consent_screen"
    if isinstance(value, str):
        if not itemized and value == version:
            return {"action": "accept", "version": version, "accepted_items": []}
        try:
            value = json.loads(value)
        except (ValueError, TypeError):
            raise ValueError("请确认当前条款版本及必选项") from None
    if (not isinstance(value, dict) or value.get("version") != version or
            value.get("action") not in ("accept", "decline")):
        raise ValueError("条款版本或确认动作不匹配")
    if confirmation_id is not None and value.get("confirmation_id") != confirmation_id:
        raise ValueError("条款确认已失效，请刷新当前流程")
    if itemized and value.get("digest") != terms.get("confirmation_digest"):
        raise ValueError("条款内容已改变，请重新审阅")
    accepted = value.get("accepted_items", [])
    items = terms.get("consent_items", []) if itemized else []
    if (not isinstance(accepted, list) or len(accepted) != len(items) or
            any(type(v) is not bool for v in accepted)):
        raise ValueError("条款选择数量或类型不匹配")
    if value["action"] == "accept" and any(item["mandatory"] and not v for item, v in zip(items, accepted)):
        raise ValueError("请先确认全部必选条款")
    return {"action": value["action"], "version": version, "accepted_items": accepted.copy(),
            **({"digest": value["digest"]} if itemized else {}),
            **({"confirmation_id": confirmation_id} if confirmation_id else {})}

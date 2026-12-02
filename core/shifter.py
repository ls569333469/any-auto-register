"""Shifter 动态代理的账户用量与单次连通性检测。

配置和检测结果独立保存，不写入任务代理池，也不改变 ``core.proxy_pool`` 的取代理逻辑。
注册任务（含 ChatGPT 与 Muse 真实注册）按已保存的「任务出口」使用 Shifter 连接；管理页浏览开关不能改变该设置。任务批次固定基础连接快照，每个账号的每一注册尝试再从该快照在内存派生独立 sid。
账户 API Token 只用于官方用量接口；代理连接凭据只用于 IP Info 探测。两者分开配置。
"""

from __future__ import annotations

import json
import logging
import re
import time
from datetime import datetime, timezone
from typing import Any, Optional
from urllib.parse import urlparse

import requests

from core.config_store import config_store
from core.proxy_utils import build_requests_proxy_config, normalize_proxy_url, redact_proxy_url

logger = logging.getLogger(__name__)

USAGE_URL = "https://shifter.io/api/v1/user/usage"
IPINFO_JSON_URL = "https://ip-info.com/json"
# json_lite 没有 ip，也常用 country_code 而不是 country；解析仍兼容该字段，但探测改走 /json。
USAGE_TIMEOUT_SECONDS = 15
CHECK_TIMEOUT_SECONDS = 15

PROVIDER_MANUAL = "manual"
PROVIDER_SHIFTER = "shifter"
VALID_PROVIDERS = (PROVIDER_MANUAL, PROVIDER_SHIFTER)

# 官方动态/回连代理产品类型。静态住宅等其他产品仍会展示，但不算「可用于动态代理」。
DYNAMIC_PROXY_SERVICES = frozenset({"backconnect"})
ACTIVE_STATUS_PREFIX = "active"

KEY_API_TOKEN = "shifter_api_token"
KEY_PROXY_URL = "shifter_proxy_url"
KEY_PROVIDER = "proxy_management_provider"
KEY_LAST_USAGE = "shifter_last_usage_json"
KEY_LAST_CHECK = "shifter_last_check_json"
KEY_TASK_EXIT = "registration_task_exit"

STATUS_OK = "ok"
STATUS_NOT_CONFIGURED = "not_configured"
STATUS_AUTH_FAILED = "auth_failed"
STATUS_FORBIDDEN = "forbidden"
STATUS_NOT_FOUND = "not_found"
STATUS_RATE_LIMITED = "rate_limited"
STATUS_NO_VALID_PLAN = "no_valid_plan"
STATUS_ERROR = "error"

STATUS_MESSAGES = {
    STATUS_OK: "用量查询成功",
    STATUS_NOT_CONFIGURED: "未配置密钥",
    STATUS_AUTH_FAILED: "认证失败",
    STATUS_FORBIDDEN: "无权限",
    STATUS_NOT_FOUND: "套餐不存在",
    STATUS_RATE_LIMITED: "请求过于频繁，稍后重试",
    STATUS_NO_VALID_PLAN: "无有效套餐",
    STATUS_ERROR: "用量查询失败",
}

CHECK_MESSAGES = {
    STATUS_OK: "连通性检测成功",
    STATUS_NOT_CONFIGURED: "未配置代理连接",
    STATUS_ERROR: "连通性检测失败",
}

HTTP_STATUS_MAP = {
    401: STATUS_AUTH_FAILED,
    403: STATUS_FORBIDDEN,
    404: STATUS_NOT_FOUND,
    429: STATUS_RATE_LIMITED,
}

_API_TOKEN_QUERY_RE = re.compile(r"(api_token=)([^&\s]+)", re.IGNORECASE)
_BEARER_RE = re.compile(r"(Bearer\s+)(\S+)", re.IGNORECASE)


_USERINFO_RE = re.compile(r"(://)([^/@\s]+):([^/@\s]+)@")


def redact_text(text: str, *secrets: str, proxy_url: str = "") -> str:
    """去掉日志和接口回显里的 Token、完整带 Token 的 URL，以及代理口令。"""
    out = "" if text is None else str(text)
    out = _API_TOKEN_QUERY_RE.sub(r"\1***", out)
    out = _BEARER_RE.sub(r"\1***", out)
    out = _USERINFO_RE.sub(r"\1***:***@", out)
    raw_proxy = str(proxy_url or "").strip()
    if raw_proxy:
        redacted = redact_proxy_url(raw_proxy) or "***"
        if raw_proxy in out:
            out = out.replace(raw_proxy, redacted)
    for secret in secrets:
        value = str(secret or "").strip()
        if not value:
            continue
        # 不要把过短的片段当成密钥替换，以免误伤普通错误文本
        if len(value) >= 4:
            out = out.replace(value, "***")
    return out


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _unknown(value: Any) -> bool:
    if value is None:
        return True
    if isinstance(value, str) and not value.strip():
        return True
    return False


def _as_text(value: Any) -> Optional[str]:
    if _unknown(value):
        return None
    return str(value)


def format_gb(value: Any) -> Optional[str]:
    """优先展示官方 ``*_gb`` 字段，不按 1024 换算。"""
    if _unknown(value):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if number.is_integer():
        return f"{int(number)} GB"
    text = f"{number:.6f}".rstrip("0").rstrip(".")
    return f"{text} GB"


def traffic_display(metered: Any, value: Any) -> str:
    if metered is False:
        return "不按流量计量"
    if _unknown(metered) and _unknown(value):
        return "未知"
    if metered is not True:
        # metered 缺失时仍不把 null 当成 0
        formatted = format_gb(value)
        return formatted if formatted is not None else "未知"
    formatted = format_gb(value)
    return formatted if formatted is not None else "未知"


def percent_display(metered: Any, value: Any) -> str:
    if metered is False:
        return "不按流量计量"
    if _unknown(value):
        return "未知"
    try:
        number = float(value)
    except (TypeError, ValueError):
        return "未知"
    text = f"{number:.6f}".rstrip("0").rstrip(".")
    return f"{text}%"


def _is_active_status(status: Any) -> bool:
    text = str(status or "").strip()
    return text.lower().startswith(ACTIVE_STATUS_PREFIX)


def _is_dynamic_service(service: Any) -> bool:
    text = str(service or "").strip().lower()
    return text in DYNAMIC_PROXY_SERVICES


def is_trial_status(status: Any) -> bool:
    return str(status or "").strip().lower() == "active trial"


def is_valid_dynamic_plan(membership: dict[str, Any]) -> bool:
    return _is_dynamic_service(membership.get("service")) and _is_active_status(
        membership.get("status")
    )


def normalize_provider(value: Any) -> str:
    text = str(value or "").strip().lower()
    if text in VALID_PROVIDERS:
        return text
    return PROVIDER_MANUAL


def get_management_provider() -> str:
    return normalize_provider(config_store.get(KEY_PROVIDER, PROVIDER_MANUAL))


def set_management_provider(provider: str) -> str:
    text = str(provider or "").strip().lower()
    if text not in VALID_PROVIDERS:
        raise ValueError("服务商只能是手动代理或 Shifter 动态代理")
    config_store.set(KEY_PROVIDER, text)
    return text


def get_api_token() -> str:
    return str(config_store.get(KEY_API_TOKEN, "") or "").strip()


def get_proxy_url() -> str:
    return str(config_store.get(KEY_PROXY_URL, "") or "").strip()


def api_token_configured() -> bool:
    return bool(get_api_token())


def connection_configured() -> bool:
    return bool(normalize_proxy_url(get_proxy_url()))


def connection_redacted() -> str:
    url = get_proxy_url()
    if not url:
        return ""
    return redact_proxy_url(url)


import secrets
from urllib.parse import unquote, urlencode, urlsplit, urlunsplit

SHIFTER_USERNAME_PREFIX = "customer"
SHIFTER_FLAG_KEYS = frozenset({"country", "region", "city", "asn", "strict", "sid", "ttl"})
# 首次派生后再有界重新分配的次数；总共最多 3 次探测。
MAX_ATTEMPT_SID_REALLOCATIONS = 2
MIN_SID_TTL_SECONDS = 1


class ShifterProxyParseError(ValueError):
    """连接语法无法按官方参数边界解析，或存在重复/歧义参数。"""


def _split_userinfo(netloc: str) -> tuple[str, str, str]:
    if "@" not in netloc:
        return "", "", netloc
    userinfo, _, hostport = netloc.rpartition("@")
    if ":" in userinfo:
        username, _, password = userinfo.partition(":")
    else:
        username, password = userinfo, ""
    return unquote(username), unquote(password), hostport


def _join_tokens(tokens: list[str]) -> str:
    return "-".join(tokens)



def _parse_trailing_session_flags(tokens: list[str]) -> tuple[list[str], dict[str, str], list[str]]:
    """无 customer- 前缀时，只从末尾解析 sid/ttl，避免把认证用户名拆成地理参数。"""
    flags: dict[str, str] = {}
    flag_order: list[str] = []
    rest = list(tokens)
    if len(rest) >= 2 and rest[-2].lower() == "ttl":
        try:
            ttl_value = int(str(rest[-1]).strip())
        except (TypeError, ValueError):
            ttl_value = None
        if ttl_value is not None:
            if ttl_value < MIN_SID_TTL_SECONDS:
                raise ShifterProxyParseError("ttl 最小为 1 秒")
            flags["ttl"] = str(ttl_value)
            flag_order.insert(0, "ttl")
            rest = rest[:-2]
    sid_at = None
    for index, token in enumerate(rest):
        if token.lower() == "sid":
            sid_at = index
    if sid_at is not None:
        if sid_at == 0 or sid_at == len(rest) - 1:
            raise ShifterProxyParseError("非官方前缀连接的 sid 参数缺失或歧义")
        flags["sid"] = _join_tokens(rest[sid_at + 1 :])
        flag_order.insert(0, "sid")
        rest = rest[:sid_at]
    if "ttl" in flags and "sid" not in flags:
        raise ShifterProxyParseError("ttl 只能与 sid 一起使用")
    if not rest:
        raise ShifterProxyParseError("缺少客户用户名")
    return rest, flags, flag_order


def parse_shifter_proxy_url(url: str) -> dict[str, Any]:
    """按官方 username flag 边界解析 sid/ttl，不使用凭据子串替换。"""
    raw = str(url or "").strip()
    normalized = normalize_proxy_url(raw)
    if not normalized:
        raise ShifterProxyParseError("代理连接地址无效")
    parts = urlsplit(normalized)
    username, password, _hostport = _split_userinfo(parts.netloc)
    if not username:
        raise ShifterProxyParseError("代理连接缺少用户名")

    query_pairs = []
    if parts.query:
        from urllib.parse import parse_qsl

        query_pairs = parse_qsl(parts.query, keep_blank_values=True)
        query_names = [str(name).lower() for name, _value in query_pairs]
        if "sid" in query_names or "ttl" in query_names:
            raise ShifterProxyParseError("sid/ttl 同时出现在用户名和查询参数中，参数歧义")

    tokens = username.split("-")
    if any(token == "" for token in tokens):
        raise ShifterProxyParseError("用户名参数边界为空，无法唯一解析")

    flags: dict[str, str] = {}
    flag_order: list[str] = []
    if tokens[0].lower() == SHIFTER_USERNAME_PREFIX:
        first_flag_at = None
        for index, token in enumerate(tokens[1:], start=1):
            if token.lower() in SHIFTER_FLAG_KEYS:
                first_flag_at = index
                break
        if first_flag_at is None:
            if len(tokens) < 2:
                raise ShifterProxyParseError("缺少客户用户名")
            account_tokens = tokens
            flag_tokens: list[str] = []
        else:
            if first_flag_at < 2:
                raise ShifterProxyParseError("customer 前缀后缺少客户用户名")
            account_tokens = tokens[:first_flag_at]
            flag_tokens = tokens[first_flag_at:]
        index = 0
        while index < len(flag_tokens):
            key = flag_tokens[index].lower()
            if key not in SHIFTER_FLAG_KEYS:
                raise ShifterProxyParseError(f"无法识别的官方参数：{key}")
            if key in flags:
                raise ShifterProxyParseError(f"重复的官方参数：{key}")
            index += 1
            value_parts: list[str] = []
            while index < len(flag_tokens) and flag_tokens[index].lower() not in SHIFTER_FLAG_KEYS:
                value_parts.append(flag_tokens[index])
                index += 1
            if not value_parts:
                raise ShifterProxyParseError(f"官方参数 {key} 缺少取值")
            flags[key] = _join_tokens(value_parts)
            flag_order.append(key)
    else:
        # 非官方 customer- 前缀时，整段用户名视为认证身份，只从末尾解析 sid/ttl。
        account_tokens, flags, flag_order = _parse_trailing_session_flags(tokens)

    if "ttl" in flags and "sid" not in flags:
        raise ShifterProxyParseError("ttl 只能与 sid 一起使用")
    if "ttl" in flags:
        try:
            ttl_value = int(str(flags["ttl"]).strip())
        except (TypeError, ValueError) as exc:
            raise ShifterProxyParseError("ttl 必须是整数秒") from exc
        if ttl_value < MIN_SID_TTL_SECONDS:
            raise ShifterProxyParseError("ttl 最小为 1 秒")
        flags["ttl"] = str(ttl_value)

    return {
        "scheme": parts.scheme,
        "account_tokens": account_tokens,
        "flags": flags,
        "flag_order": flag_order,
        "password": password,
        "hostname": parts.hostname,
        "port": parts.port,
        "path": parts.path or "",
        "query_pairs": query_pairs,
        "fragment": parts.fragment,
        "normalized": normalized,
    }


def build_shifter_proxy_url(parsed: dict[str, Any], *, sid: str | None = None, ttl: str | int | None = None) -> str:
    """用已解析字段重建 URL，不在凭据字符串上做全局替换。"""
    flags = dict(parsed.get("flags") or {})
    flag_order = list(parsed.get("flag_order") or [])
    if sid is not None:
        flags["sid"] = str(sid)
        if "sid" not in flag_order:
            flag_order.append("sid")
    if ttl is not None:
        flags["ttl"] = str(ttl)
        if "ttl" not in flag_order:
            flag_order.append("ttl")
    if "ttl" in flags and "sid" not in flags:
        raise ShifterProxyParseError("ttl 只能与 sid 一起使用")

    user_tokens = list(parsed["account_tokens"])
    for key in flag_order:
        if key not in flags:
            continue
        user_tokens.append(key)
        user_tokens.append(str(flags[key]))
    username = _join_tokens(user_tokens)
    password = str(parsed.get("password") or "")
    hostname = parsed.get("hostname") or ""
    port = parsed.get("port")
    hostport = hostname if port in (None, "") else f"{hostname}:{port}"
    from urllib.parse import quote

    userinfo = quote(username, safe="-._~")
    if password != "" or "password" in parsed:
        userinfo = f"{userinfo}:{quote(password, safe="-._~")}"
    netloc = f"{userinfo}@{hostport}"
    query = urlencode(parsed.get("query_pairs") or [], doseq=True)
    built = urlunsplit((parsed.get("scheme") or "http", netloc, parsed.get("path") or "", query, parsed.get("fragment") or ""))
    normalized = normalize_proxy_url(built)
    if not normalized:
        raise ShifterProxyParseError("无法重建代理连接")
    return normalized


def generate_attempt_sid(*, used_sids: set[str] | None = None, reserved: set[str] | None = None) -> str:
    banned = set(used_sids or ()) | set(reserved or ()) | set(SHIFTER_FLAG_KEYS)
    for _ in range(16):
        value = secrets.token_hex(16)
        if value.lower() not in banned and value.lower() not in SHIFTER_FLAG_KEYS:
            return value
    raise ShifterProxyParseError("无法生成不重复的 sid")


# 测试可替换为虚拟时钟；产品路径默认用单调时钟。
_ttl_clock = time.monotonic


def _ttl_deadline_from_start(ttl, started_at):
    """按首次使用（含探测）起点计算期限，不在探测返回后再起算。"""
    if ttl in (None, ""):
        return None
    try:
        seconds = int(ttl)
    except (TypeError, ValueError):
        return None
    if seconds <= 0:
        return None
    return float(started_at) + seconds


def derive_attempt_proxy_url(
    base_url: str,
    *,
    used_sids: set[str] | None = None,
) -> dict[str, Any]:
    parsed = parse_shifter_proxy_url(base_url)
    reserved = {str(parsed["flags"].get("sid") or "").strip()}
    reserved.discard("")
    new_sid = generate_attempt_sid(used_sids=used_sids, reserved=reserved)
    derived_url = build_shifter_proxy_url(parsed, sid=new_sid, ttl=parsed["flags"].get("ttl"))
    # 再解析一次，确认不是靠子串替换拼出来的歧义结果
    checked = parse_shifter_proxy_url(derived_url)
    if checked["flags"].get("sid") != new_sid:
        raise ShifterProxyParseError("派生 sid 与重建结果不一致")
    if parsed["account_tokens"] != checked["account_tokens"]:
        raise ShifterProxyParseError("派生连接改变了客户认证字段")
    for key, value in parsed["flags"].items():
        if key == "sid":
            continue
        if checked["flags"].get(key) != value:
            raise ShifterProxyParseError(f"派生连接改变了官方参数：{key}")
    return {
        "proxy_url": derived_url,
        "sid": new_sid,
        "ttl": checked["flags"].get("ttl"),
        "base_sid": parsed["flags"].get("sid") or "",
    }


def prepare_attempt_exit(
    base_proxy_url: str,
    *,
    last_observed_ip: str | None = None,
    used_sids: set[str] | None = None,
    probe: bool = True,
    max_reallocations: int = MAX_ATTEMPT_SID_REALLOCATIONS,
    clock=None,
) -> dict[str, Any]:
    """从任务基础快照在内存派生本轮独立 sid，并探测该轮连接。

    不回写用户配置，不写入手动代理池，失败时不回退直连。
    若探测，在每个候选 sid 首次探测前记录单调起点并计算该 sid 的期限；
    返回最终被使用 sid 的期限，供任务复用，避免探测返回后再起算。
    """
    ticker = clock or _ttl_clock
    used = set(used_sids or ())
    last_ip = str(last_observed_ip or "").strip() or None
    attempts: list[dict[str, Any]] = []
    budget = 1 + max(0, int(max_reallocations))
    last_error = ""
    try:
        parse_shifter_proxy_url(base_proxy_url)
    except ShifterProxyParseError as exc:
        return _attempt_exit_result(False, {}, used, attempts, str(exc))
    for index in range(budget):
        try:
            derived = derive_attempt_proxy_url(base_proxy_url, used_sids=used)
        except ShifterProxyParseError as exc:
            last_error = str(exc)
            return _attempt_exit_result(False, {}, used, attempts, last_error)
        used.add(derived["sid"])
        record = {
            "proxy_url": derived["proxy_url"],
            "sid": derived["sid"],
            "ttl": derived["ttl"],
            "allocation_index": index,
        }
        if not probe:
            record.update({"ok": True, "ip": None, "ip_changed": None, "reason": "", "reallocated": index > 0})
            attempts.append(record)
            return _attempt_exit_result(True, record, used, attempts, "未探测")
        # 首次使用该 sid（探测）前记录起点与期限。
        record["ttl_started_at"] = float(ticker())
        record["proxy_deadline"] = _ttl_deadline_from_start(derived["ttl"], record["ttl_started_at"])
        check = check_connectivity(persist=False, proxy_url=derived["proxy_url"])
        record["check_status"] = check.get("status")
        record["ip"] = check.get("ip")
        record["country"] = check.get("country")
        record["checked_at"] = check.get("checked_at")
        record["exit_confirmed"] = check.get("exit_confirmed")
        if str(check.get("status") or "") != STATUS_OK:
            last_error = str(check.get("message") or "派生连接探测失败")
            record["ok"] = False
            record["reason"] = last_error
            attempts.append(record)
            return _attempt_exit_result(False, record, used, attempts, last_error)
        current_ip = _normalize_ip(check.get("ip"))
        record["ip"] = current_ip
        if last_ip and current_ip and ips_equal(current_ip, last_ip):
            record["ip_changed"] = False
            record["reason"] = "未确认换新"
            attempts.append(record)
            if index + 1 < budget:
                continue
            record["ok"] = True
            record["reallocated"] = index > 0
            return _attempt_exit_result(True, record, used, attempts, "未确认换新")
        record["ok"] = True
        record["ip_changed"] = None if not last_ip else (not ips_equal(current_ip, last_ip) if current_ip else None)
        record["reason"] = ""
        record["reallocated"] = index > 0
        attempts.append(record)
        return _attempt_exit_result(True, record, used, attempts, "")
    # 理论上不会落到这里
    return _attempt_exit_result(False, attempts[-1] if attempts else {}, used, attempts, last_error or "无法派生会话")


def _attempt_exit_result(ok: bool, record: dict[str, Any], used_sids: set[str], attempts: list[dict[str, Any]], reason: str) -> dict[str, Any]:
    return {
        "ok": ok,
        "reason": reason or str(record.get("reason") or ""),
        "proxy_url": record.get("proxy_url") if ok else None,
        "sid": record.get("sid"),
        "ttl": record.get("ttl"),
        "ip": record.get("ip"),
        "country": record.get("country"),
        "checked_at": record.get("checked_at"),
        "ip_changed": record.get("ip_changed"),
        "exit_confirmed": record.get("exit_confirmed"),
        "reallocated": bool(record.get("reallocated")),
        "used_sids": used_sids,
        "ttl_started_at": record.get("ttl_started_at"),
        "proxy_deadline": record.get("proxy_deadline"),
        "safe": {
            "ok": ok,
            "reason": reason or str(record.get("reason") or ""),
            "ttl": record.get("ttl"),
            "ip": record.get("ip"),
            "country": record.get("country"),
            "checked_at": record.get("checked_at"),
            "ip_changed": record.get("ip_changed"),
            "exit_confirmed": record.get("exit_confirmed"),
            "allocation_index": record.get("allocation_index"),
            "reallocated": bool(record.get("reallocated")),
            "ttl_started_at": record.get("ttl_started_at"),
            "proxy_deadline": record.get("proxy_deadline"),
        },
    }



def save_shifter_config(
    *,
    api_token: Optional[str] = None,
    clear_api_token: bool = False,
    proxy_url: Optional[str] = None,
    clear_proxy_url: bool = False,
) -> dict[str, Any]:
    if clear_api_token:
        config_store.set(KEY_API_TOKEN, "")
    elif api_token is not None:
        token = str(api_token).strip()
        if token:
            config_store.set(KEY_API_TOKEN, token)

    if clear_proxy_url:
        config_store.set(KEY_PROXY_URL, "")
    elif proxy_url is not None:
        raw = str(proxy_url).strip()
        if raw:
            normalized = normalize_proxy_url(raw)
            if not normalized:
                raise ValueError("代理连接地址无效")
            config_store.set(KEY_PROXY_URL, normalized)

    return management_snapshot()


def _load_json(key: str) -> Optional[dict[str, Any]]:
    raw = str(config_store.get(key, "") or "").strip()
    if not raw:
        return None
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        return None
    return data if isinstance(data, dict) else None


def _save_json(key: str, payload: dict[str, Any]) -> None:
    config_store.set(key, json.dumps(payload, ensure_ascii=False))


def _workspace_fields(raw: Any) -> dict[str, Optional[str]]:
    if not isinstance(raw, dict):
        return {"workspace_name": None, "workspace_role": None, "workspace_id": None}
    return {
        "workspace_name": _as_text(raw.get("name")),
        "workspace_role": _as_text(raw.get("role")),
        "workspace_id": _as_text(raw.get("id")),
    }


def map_membership(raw: Any) -> dict[str, Any]:
    item = raw if isinstance(raw, dict) else {}
    metered = item.get("metered")
    if isinstance(metered, str):
        lowered = metered.strip().lower()
        if lowered in {"true", "1", "yes"}:
            metered = True
        elif lowered in {"false", "0", "no"}:
            metered = False
    workspace = _workspace_fields(item.get("workspace"))
    status = _as_text(item.get("status"))
    service = _as_text(item.get("service"))
    mapped = {
        "id": _as_text(item.get("id")),
        "plan": _as_text(item.get("plan")),
        "service": service,
        "status": status,
        "is_trial": is_trial_status(status),
        "metered": metered if isinstance(metered, bool) else None,
        "quota_gb": item.get("quota_gb") if not _unknown(item.get("quota_gb")) else None,
        "used_gb": item.get("used_gb") if not _unknown(item.get("used_gb")) else None,
        "remaining_gb": item.get("remaining_gb") if not _unknown(item.get("remaining_gb")) else None,
        "overage_gb": item.get("overage_gb") if not _unknown(item.get("overage_gb")) else None,
        "used_percent": item.get("used_percent") if not _unknown(item.get("used_percent")) else None,
        "quota_display": traffic_display(metered, item.get("quota_gb")),
        "used_display": traffic_display(metered, item.get("used_gb")),
        "remaining_display": traffic_display(metered, item.get("remaining_gb")),
        "overage_display": traffic_display(metered, item.get("overage_gb")),
        "used_percent_display": percent_display(metered, item.get("used_percent")),
        "resets_at": _as_text(item.get("resets_at")),
        "usable_for_dynamic_proxy": is_valid_dynamic_plan(
            {"service": service, "status": status}
        ),
        **workspace,
    }
    return mapped


def map_totals(raw: Any, memberships: list[dict[str, Any]]) -> dict[str, Any]:
    totals = raw if isinstance(raw, dict) else {}
    any_metered = any(item.get("metered") is True for item in memberships)
    any_unmetered = any(item.get("metered") is False for item in memberships)
    # 全部不按流量计量时，即便 totals 出现 0 也不能展示成剩余 0。
    effective_metered = True if any_metered else (False if any_unmetered else None)
    return {
        "metered": effective_metered,
        "quota_gb": totals.get("quota_gb") if not _unknown(totals.get("quota_gb")) else None,
        "used_gb": totals.get("used_gb") if not _unknown(totals.get("used_gb")) else None,
        "remaining_gb": totals.get("remaining_gb") if not _unknown(totals.get("remaining_gb")) else None,
        "overage_gb": totals.get("overage_gb") if not _unknown(totals.get("overage_gb")) else None,
        "used_percent": totals.get("used_percent") if not _unknown(totals.get("used_percent")) else None,
        "quota_display": traffic_display(effective_metered, totals.get("quota_gb")),
        "used_display": traffic_display(effective_metered, totals.get("used_gb")),
        "remaining_display": traffic_display(effective_metered, totals.get("remaining_gb")),
        "overage_display": traffic_display(effective_metered, totals.get("overage_gb")),
        "used_percent_display": percent_display(effective_metered, totals.get("used_percent")),
    }


def map_usage_data(data: Any) -> tuple[dict[str, Any], list[dict[str, Any]], bool]:
    payload = data if isinstance(data, dict) else {}
    memberships = [
        map_membership(item)
        for item in (payload.get("memberships") or [])
        if isinstance(item, dict)
    ]
    totals = map_totals(payload.get("totals"), memberships)
    has_valid = any(item.get("usable_for_dynamic_proxy") for item in memberships)
    return totals, memberships, has_valid


def _usage_result(
    status: str,
    *,
    message: Optional[str] = None,
    totals: Optional[dict[str, Any]] = None,
    memberships: Optional[list[dict[str, Any]]] = None,
    http_status: Optional[int] = None,
    reason: Optional[str] = None,
) -> dict[str, Any]:
    result = {
        "status": status,
        "message": message or STATUS_MESSAGES.get(status, STATUS_MESSAGES[STATUS_ERROR]),
        "totals": totals,
        "memberships": memberships or [],
        "http_status": http_status,
        "reason": reason,
        "fetched_at": _now_iso(),
        "api_token_configured": api_token_configured(),
    }
    return result


def _usage_request(token: str):
    """账户控制API独立直连，不继承Windows抓包代理；保留默认TLS校验。"""
    with requests.Session() as session:
        session.trust_env = False
        return session.get(USAGE_URL, params={"api_token": token},
                           timeout=USAGE_TIMEOUT_SECONDS, allow_redirects=False)


def fetch_usage(*, persist: bool = True) -> dict[str, Any]:
    token = get_api_token()
    if not token:
        result = _usage_result(STATUS_NOT_CONFIGURED)
        if persist:
            _save_json(KEY_LAST_USAGE, result)
        return result

    try:
        response = _usage_request(token)
    except Exception as exc:
        safe = redact_text(str(exc), token)
        logger.warning("Shifter usage request failed: %s", safe)
        result = _usage_result(STATUS_ERROR, reason=safe, message=f"网络或其他失败：{safe}")
        if persist:
            _save_json(KEY_LAST_USAGE, result)
        return result

    http_status = int(response.status_code)
    if http_status in HTTP_STATUS_MAP:
        result = _usage_result(HTTP_STATUS_MAP[http_status], http_status=http_status)
        if persist:
            _save_json(KEY_LAST_USAGE, result)
        return result

    if http_status != 200:
        safe = redact_text(f"HTTP {http_status}", token)
        result = _usage_result(STATUS_ERROR, http_status=http_status, reason=safe, message=f"网络或其他失败：{safe}")
        if persist:
            _save_json(KEY_LAST_USAGE, result)
        return result

    try:
        payload = response.json()
    except ValueError:
        result = _usage_result(
            STATUS_ERROR,
            http_status=http_status,
            reason="响应不是合法 JSON",
            message="网络或其他失败：响应不是合法 JSON",
        )
        if persist:
            _save_json(KEY_LAST_USAGE, result)
        return result

    if not isinstance(payload, dict):
        result = _usage_result(
            STATUS_ERROR,
            http_status=http_status,
            reason="响应格式无法识别",
            message="网络或其他失败：响应格式无法识别",
        )
        if persist:
            _save_json(KEY_LAST_USAGE, result)
        return result

    error = payload.get("error")
    code = payload.get("code", http_status)
    if error not in (None, "", False) or (code not in (None, 200, "200")):
        safe = redact_text(str(error or code), token)
        result = _usage_result(
            STATUS_ERROR,
            http_status=http_status,
            reason=safe,
            message=f"网络或其他失败：{safe}",
        )
        if persist:
            _save_json(KEY_LAST_USAGE, result)
        return result

    totals, memberships, has_valid = map_usage_data(payload.get("data"))
    status = STATUS_OK if has_valid else STATUS_NO_VALID_PLAN
    result = _usage_result(status, totals=totals, memberships=memberships, http_status=http_status)
    if persist:
            _save_json(KEY_LAST_USAGE, result)
    return result


def _check_result(
    status: str,
    *,
    message: Optional[str] = None,
    reason: Optional[str] = None,
    warning: Optional[str] = None,
    country: Optional[str] = None,
    country_name: Optional[str] = None,
    region: Optional[str] = None,
    city: Optional[str] = None,
    ip: Optional[str] = None,
    elapsed_ms: Optional[int] = None,
    exit_confirmed: bool = False,
    same_ip: Optional[bool] = None,
    direct_comparison: Optional[dict[str, Any]] = None,
) -> dict[str, Any]:
    return {
        "status": status,
        "ok": status == STATUS_OK,
        "message": message or CHECK_MESSAGES.get(status, CHECK_MESSAGES[STATUS_ERROR]),
        "reason": reason,
        "warning": warning,
        "country": country,
        "country_name": country_name,
        "region": region,
        "city": city,
        "ip": ip,
        "elapsed_ms": elapsed_ms,
        "exit_confirmed": exit_confirmed,
        "same_ip": same_ip,
        "direct_comparison": direct_comparison,
        "checked_at": _now_iso(),
        "connection_configured": connection_configured(),
        "connection_redacted": connection_redacted(),
    }


def _normalize_ip(value: Any) -> Optional[str]:
    text = str(value or "").strip()
    if not text:
        return None
    if text.startswith("[") and text.endswith("]"):
        text = text[1:-1]
    return text.lower()


def ips_equal(left: Any, right: Any) -> bool:
    first = _normalize_ip(left)
    second = _normalize_ip(right)
    return bool(first and second and first == second)


def _parse_ipinfo(payload: Any) -> dict[str, Optional[str]]:
    """兼容官方 /json 与 /json_lite 字段，优先取国家代码和 IP。"""
    data = payload if isinstance(payload, dict) else {}
    country_code = _as_text(data.get("country_code"))
    country_field = _as_text(data.get("country"))
    country_name = _as_text(data.get("country_name"))
    country = country_code
    if not country and country_field and len(country_field) <= 3:
        country = country_field
    if not country:
        country = country_field or country_name
    region = _as_text(data.get("region") or data.get("region_code"))
    city = _as_text(data.get("city"))
    ip = _as_text(data.get("ip"))
    return {
        "country": country,
        "country_name": country_name,
        "region": region,
        "city": city,
        "ip": ip,
    }


def _ipinfo_request(*, proxies: Optional[dict[str, str]] = None) -> Any:
    """请求官方 /json。关闭 trust_env，避免环境代理变量干扰直连对照。"""
    session = requests.Session()
    session.trust_env = False
    try:
        return session.get(
            IPINFO_JSON_URL,
            proxies=proxies or {},
            timeout=CHECK_TIMEOUT_SECONDS,
        )
    finally:
        session.close()


def _read_ipinfo_response(response: Any) -> dict[str, Optional[str]]:
    if int(getattr(response, "status_code", 0) or 0) != 200:
        raise ValueError(f"HTTP {getattr(response, 'status_code', 'unknown')}")
    try:
        payload = response.json()
    except ValueError as exc:
        raise ValueError("响应不是合法 JSON") from exc
    return _parse_ipinfo(payload)


def _direct_comparison() -> dict[str, Any]:
    """明确标记为直连对照：不走代理，并忽略环境代理变量。"""
    started = time.perf_counter()
    try:
        response = _ipinfo_request(proxies={})
        geo = _read_ipinfo_response(response)
    except Exception as exc:
        elapsed_ms = int((time.perf_counter() - started) * 1000)
        safe = redact_text(str(exc))
        logger.warning("Shifter direct comparison failed: %s", safe)
        return {
            "label": "直连对照",
            "ok": False,
            "ip": None,
            "country": None,
            "country_name": None,
            "region": None,
            "city": None,
            "elapsed_ms": elapsed_ms,
            "same_ip": None,
            "reason": safe,
        }
    elapsed_ms = int((time.perf_counter() - started) * 1000)
    return {
        "label": "直连对照",
        "ok": True,
        "elapsed_ms": elapsed_ms,
        "same_ip": None,
        "reason": None,
        **geo,
    }


def _confirm_exit(proxy_geo: dict[str, Optional[str]], comparison: dict[str, Any]) -> dict[str, Any]:
    warning = None
    exit_confirmed = False
    same_ip = None
    message = "连通性检测成功"
    if not comparison.get("ok"):
        warning = "直连对照未能完成，仅记录经代理的检测结果，不能据此确认是 Shifter 出口"
        message = "连通性检测成功，但直连对照未能完成"
    else:
        same_ip = ips_equal(proxy_geo.get("ip"), comparison.get("ip"))
        comparison["same_ip"] = same_ip
        if not _normalize_ip(proxy_geo.get("ip")):
            warning = "代理响应未返回 IP，无法与直连对照确认出口"
            message = "连通性检测成功，但代理响应未返回 IP"
        elif same_ip:
            warning = "代理出口 IP 与直连对照相同，可能是本机出口，不能确认为 Shifter 出口"
            message = "检测成功，但出口与直连对照相同，不能确认为 Shifter 出口"
        else:
            exit_confirmed = True
            message = "连通性检测成功，出口与直连对照不同，可确认为代理出口"
    return {
        "warning": warning,
        "exit_confirmed": exit_confirmed,
        "same_ip": same_ip,
        "message": message,
        "direct_comparison": comparison,
    }


def check_connectivity(*, persist: bool = True, proxy_url: Optional[str] = None,
                       compare_direct: bool = True) -> dict[str, Any]:
    """经指定或当前已配置的 Shifter 连接访问 IP Info。失败时禁止回退直连或手动代理。

    任务启动确认必须传入启动快照里的连接，避免检测期间配置被改后与任务实际使用的连接不一致。
    未传入 ``proxy_url`` 时（管理页检测）读取当前配置。
    compare_direct=False仅观察指定代理，不额外发出直连请求，不改变会话或配置。
    """
    raw_url = str(proxy_url).strip() if proxy_url is not None else get_proxy_url()
    secrets = [secret for secret in (get_api_token(),) if secret]
    if raw_url:
        parsed = urlparse(normalize_proxy_url(raw_url) or raw_url)
        if parsed.password:
            secrets.append(parsed.password)
        if parsed.username:
            secrets.append(parsed.username)

    if not raw_url:
        result = _check_result(STATUS_NOT_CONFIGURED)
        if persist:
            _save_json(KEY_LAST_CHECK, result)
        return result

    proxies = build_requests_proxy_config(raw_url)
    if not proxies:
        result = _check_result(
            STATUS_ERROR,
            reason="代理连接无效",
            message="连通性检测失败：代理连接无效",
        )
        if persist:
            _save_json(KEY_LAST_CHECK, result)
        return result

    started = time.perf_counter()
    try:
        # 必须带已配置的 Shifter 代理。失败后不得改直连重试这次探测。
        response = _ipinfo_request(proxies=proxies)
    except Exception as exc:
        elapsed_ms = int((time.perf_counter() - started) * 1000)
        safe = redact_text(str(exc), *secrets, proxy_url=raw_url)
        logger.warning("Shifter connectivity check failed: %s", safe)
        result = _check_result(
            STATUS_ERROR,
            reason=safe,
            message=f"连通性检测失败：{safe}",
            elapsed_ms=elapsed_ms,
        )
        if persist:
            _save_json(KEY_LAST_CHECK, result)
        return result

    elapsed_ms = int((time.perf_counter() - started) * 1000)
    try:
        geo = _read_ipinfo_response(response)
    except ValueError as exc:
        safe = redact_text(str(exc), *secrets, proxy_url=raw_url)
        result = _check_result(
            STATUS_ERROR,
            reason=safe,
            message=f"连通性检测失败：{safe}",
            elapsed_ms=elapsed_ms,
        )
        if persist:
            _save_json(KEY_LAST_CHECK, result)
        return result

    # 仅在代理探测成功后再做直连对照；对照失败不影响已记录的代理结果，也不得回写到代理字段。
    comparison = _direct_comparison() if compare_direct else None
    confirmed = _confirm_exit(geo, comparison) if comparison is not None else {
        "exit_confirmed": False, "same_ip": None, "direct_comparison": None,
        "message": "已记录经指定代理的出口观测，未执行直连对照",
    }
    result = _check_result(
        STATUS_OK,
        elapsed_ms=elapsed_ms,
        **geo,
        **confirmed,
    )
    if persist:
            _save_json(KEY_LAST_CHECK, result)
    return result


def management_snapshot() -> dict[str, Any]:
    return {
        "provider": get_management_provider(),
        "task_exit": get_task_exit(),
        "shifter": {
            "provider_type": "动态代理",
            "api_token_configured": api_token_configured(),
            "connection_configured": connection_configured(),
            "connection_redacted": connection_redacted(),
            "usage": _load_json(KEY_LAST_USAGE),
            "check": _load_json(KEY_LAST_CHECK),
        },
    }


def get_task_exit() -> str:
    return normalize_provider(config_store.get(KEY_TASK_EXIT, PROVIDER_MANUAL))


def set_task_exit(provider: str) -> str:
    text = str(provider or "").strip().lower()
    if text not in VALID_PROVIDERS:
        raise ValueError("任务出口只能是手动代理或 Shifter 动态代理")
    config_store.set(KEY_TASK_EXIT, text)
    return text


def task_exit_label(provider: str) -> str:
    return "Shifter 动态代理" if normalize_provider(provider) == PROVIDER_SHIFTER else "手动代理"


def confirm_shifter_for_task(*, persist: bool = False) -> dict[str, Any]:
    """Fresh usage and connectivity confirmation for a task start. Never writes the pool."""
    normalized = normalize_proxy_url(get_proxy_url())
    if not normalized:
        return {
            "ok": False,
            "reason": "未配置 Shifter 代理连接，或连接无效",
            "usage": None,
            "check": None,
            "proxy_url": None,
        }

    usage = fetch_usage(persist=persist)
    usage_status = str(usage.get("status") or "")
    if usage_status != STATUS_OK:
        if usage_status == STATUS_NO_VALID_PLAN:
            reason = "没有可用于动态代理的有效套餐（例如套餐过期、状态为 Overdue，或仅有不可用套餐）"
        elif usage_status == STATUS_NOT_CONFIGURED:
            reason = "未配置 Shifter 账户密钥，无法确认用量"
        else:
            reason = str(usage.get("message") or "用量不可用，无法确认套餐可用")
        return {
            "ok": False,
            "reason": reason,
            "usage": usage,
            "check": None,
            "proxy_url": None,
        }

    check = check_connectivity(persist=persist, proxy_url=normalized)
    if str(check.get("status") or "") != STATUS_OK:
        return {
            "ok": False,
            "reason": str(check.get("message") or "连通性检测失败"),
            "usage": usage,
            "check": check,
            "proxy_url": None,
        }
    if not check.get("exit_confirmed"):
        return {
            "ok": False,
            "reason": str(check.get("message") or "出口与当次直连对照无法确认为 Shifter 出口"),
            "usage": usage,
            "check": check,
            "proxy_url": None,
        }
    return {
        "ok": True,
        "reason": "",
        "usage": usage,
        "check": check,
        "proxy_url": normalized,
    }


def _safe_exit_meta(*, provider: str) -> dict[str, Any]:
    return {
        "provider": provider,
        "ok": True,
        "reason": "",
        "usage_status": None,
        "check_status": None,
        "exit_confirmed": None,
        "proxy_ip": None,
        "direct_ip": None,
        "captured_at": _now_iso(),
    }


def prepare_task_exit() -> dict[str, Any]:
    """Read the saved registration task exit and snapshot it for this run.

    Registration tasks call this at start to freeze the base exit snapshot. The
    returned ``proxy_url`` is only for in-memory use and must not be logged
    or stored on the task.
    """
    provider = get_task_exit()
    if provider != PROVIDER_SHIFTER:
        safe = _safe_exit_meta(provider=PROVIDER_MANUAL)
        return {
            "ok": True,
            "provider": PROVIDER_MANUAL,
            "use_shifter": False,
            "ignore_req_proxy": False,
            "proxy_url": None,
            "safe": safe,
        }

    confirmation = confirm_shifter_for_task(persist=False)
    usage = confirmation.get("usage") or {}
    check = confirmation.get("check") or {}
    direct = check.get("direct_comparison") if isinstance(check.get("direct_comparison"), dict) else {}
    safe = _safe_exit_meta(provider=PROVIDER_SHIFTER)
    safe.update(
        {
            "ok": bool(confirmation.get("ok")),
            "reason": str(confirmation.get("reason") or ""),
            "usage_status": usage.get("status"),
            "check_status": check.get("status"),
            "exit_confirmed": check.get("exit_confirmed"),
            "proxy_ip": check.get("ip"),
            "proxy_country": check.get("country"),
            "proxy_country_name": check.get("country_name"),
            "proxy_region": check.get("region"),
            "proxy_city": check.get("city"),
            "direct_ip": direct.get("ip"),
            "direct_country": direct.get("country"),
            "direct_country_name": direct.get("country_name"),
            "direct_region": direct.get("region"),
            "direct_city": direct.get("city"),
        }
    )
    ok = bool(confirmation.get("ok"))
    return {
        "ok": ok,
        "provider": PROVIDER_SHIFTER,
        "use_shifter": ok,
        "ignore_req_proxy": True,
        "proxy_url": confirmation.get("proxy_url") if ok else None,
        "safe": safe,
    }

"""HAR 的保守公开投影；原始材料仅交给现有密文日志。"""
import json
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit
from .public_schema import result_projection, PUBLIC_PATHS

REDACTED = "[REDACTED]"
# 仅输出诊断需要的明确字段；未知字符串及容器不因名字看似无害而公开。
PUBLIC_VALUES = frozenset({
    "status", "state", "code", "error_code", "result_code", "type", "stage",
    "age_verification_status", "waitlist_status", "activation_state",
    "device_id", "waterfall_id", "region", "registration_source",
})
PUBLIC_HEADERS = frozenset({"content-type", "accept", "x-api-version"})
PUBLIC_QUERY = frozenset({"device_id", "waterfall_id", "region"})


def public_projection(value):
    """结果摘要使用明确契约，不根据输入中是否出现某个键切换模式。"""
    return result_projection(value)


def project_embedded_results(value):
    """公共任务容器兼容层：仅识别Muse专属子键，不重写共享字段。"""
    if isinstance(value, list):
        return [project_embedded_results(item) for item in value]
    if isinstance(value, dict):
        return {key: public_projection(item) if key == 'muse_result' else
                [public_projection(row) for row in item if isinstance(row, dict)]
                if key == 'muse_attempts' and isinstance(item, list) else project_embedded_results(item)
                for key, item in value.items()}
    return value


def redact_json(value):
    if isinstance(value, dict):
        return {key: (redact_json(item) if isinstance(item, (dict, list)) else
                      item if key in PUBLIC_VALUES and isinstance(item, (str, bool, int, float, type(None)))
                      else REDACTED)
                for key, item in value.items()}
    if isinstance(value, list):
        return [redact_json(item) if isinstance(item, (dict, list)) else REDACTED for item in value]
    return REDACTED


def redact_body(text):
    if not text:
        return ""
    try:
        value = json.loads(text)
    except (ValueError, TypeError):
        return REDACTED
    return json.dumps(redact_json(value), ensure_ascii=False, separators=(",", ":"))


def redact_headers(headers):
    return {str(key): str(value) if str(key).lower() in PUBLIC_HEADERS else REDACTED
            for key, value in (headers or {}).items()}


def redact_url(url):
    try:
        parts = urlsplit(url)
        host = parts.hostname or ""
        if ":" in host:
            host = f"[{host}]"
        if parts.port is not None:
            host += f":{parts.port}"
        # 短路径也可能是凭据；仅公开本客户端已知的固定业务路径。
        path = parts.path if parts.path in PUBLIC_PATHS else '/' + REDACTED
        query = urlencode([(key, value if key in PUBLIC_QUERY else REDACTED)
                           for key, value in parse_qsl(parts.query, keep_blank_values=True)])
        return urlunsplit((parts.scheme, host, path, query, ""))
    except (TypeError, ValueError):
        return REDACTED

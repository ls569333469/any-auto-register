"""在已有账号锁作用域关联密文取证，不改变业务请求签名或节点选择。"""
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import datetime, timezone

_ATTEMPT = ContextVar('muse_evidence_attempt', default=None)


@contextmanager
def evidence_scope(attempt_id):
    token = _ATTEMPT.set(attempt_id)
    try:
        yield
    finally:
        _ATTEMPT.reset(token)


def capture_exchange(*, method, url, headers, request_text, status, response_text, error_type=None):
    attempt_id = _ATTEMPT.get()
    if attempt_id is None:
        return None
    from .app_storage import append_evidence
    return append_evidence(attempt_id, {
        'stage': 'maintenance_exchange', 'method': method, 'url': url,
        'request_headers': dict(headers or {}), 'request_text': request_text,
        'http_status': status, 'response_text': response_text,
        'observed_at': datetime.now(timezone.utc).isoformat(),
        'request_source': 'client_prepared', 'response_source': None if error_type else 'legacy_module_envelope',
        'response_body_encoding': 'module_returned_text_utf8', 'http_version': None,
        **({'outcome': 'transport_failed', 'error_type': error_type} if error_type else {}),
    })

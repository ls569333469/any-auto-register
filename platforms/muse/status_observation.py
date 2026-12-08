"""逐端点的本次观察与历史参考；账号判定仍只由account_state负责。"""
from copy import deepcopy
from datetime import datetime, timezone

from .account_status import (classify_native_activation_status,
                             classify_native_terms_status, classify_age_verification_status)

ACTIVATION = '/hatch/activation_statuses'
TERMS = '/hatch/tos_status'
AGE = '/hatch/age_verification/status'
BOOL_FIELDS = frozenset(('has_hatch_access', 'has_cleared_acquisition',
    'invite_code_entry_available', 'waitlist_available', 'is_nda_required',
    'hatch_wearables_linked', 'requires_name', 'is_vm_type_selection_required',
    'is_in_geoblocked_region', 'is_tos_accepted', 'has_completed_hatch_activation',
    'has_provisioned_vm'))
NULLABLE_BOOL_FIELDS = frozenset(('has_hatch_access', 'has_cleared_acquisition',
    'invite_code_entry_available', 'waitlist_available', 'has_provisioned_vm'))
BUSINESS_CODES = frozenset(('checkpointRequired', 'session_invalid', 'token_expired',
    'invalid_token', 'registrationBlocked', 'rate_limited', 'access_denied', 'method_not_allowed'))


def http_status_or_none(value):
    return value if type(value) is int and 100 <= value <= 599 else None


def utc_now():
    return datetime.now(timezone.utc).isoformat()


def evidence_reference(value):
    if (isinstance(value, dict) and value.get('container') == 'evidence_cipher'
            and isinstance(value.get('attempt_id'), str)
            and type(value.get('record_index')) is int and value['record_index'] >= 0):
        return f"evidence_cipher:{value['attempt_id']}:{value['record_index']}"
    return None


def valid_status_body(path, data):
    """只认当前已实现模型的已知字段；200与任意JSON对象不足以成为有效快照。"""
    if not isinstance(data, dict) or '__error__' in data:
        return False
    if path == ACTIVATION:
        if any(key in data and type(data[key]) is not bool
               and not (key in NULLABLE_BOOL_FIELDS and data[key] is None) for key in BOOL_FIELDS):
            return False
        return (any(type(data.get(key)) is bool for key in BOOL_FIELDS)
                or any(key in data and data[key] is None for key in NULLABLE_BOOL_FIELDS)
                or data.get('ccv_status') in ('not_required', 'ccv_required', 'blocked')
                or 'ccv_status' in data and data['ccv_status'] is None
                or data.get('waitlist_status') in ('waitlisted', 'WAITLISTED', 'LIMITED', 'limited')
                or 'waitlist_status' in data and data['waitlist_status'] is None
                or data.get('retos') is not None)
    if path == TERMS:
        return type(data.get('has_accepted_tos')) is bool
    if path == AGE:
        return data.get('state') in ('NOT_REQUIRED', 'REQUIRED', 'PENDING', 'CONFIRMED',
            'FAILED_RETRYABLE', 'FAILED_FINAL', 'NOT_SUPPORTED')
    return False


def endpoint_observation(path, scope, status, data, *, checked_at=None, metadata=None):
    meta = metadata or {}
    observation = {'path': path, 'query_context': scope,
        'checked_at': checked_at or utc_now(),
        'http_status': http_status_or_none(status),
        'outcome': 'unconfirmed'}
    for key in ('response_received_at', 'duration_ms', 'evidence_ref', 'evidence_status', 'retry_after'):
        if key in meta:
            observation[key] = deepcopy(meta[key])
    code = observation['http_status']
    if code is None:
        observation['outcome'] = 'transport_failed'
    elif code == 401:
        observation['outcome'] = 'authentication_failed'
    elif code == 429:
        observation['outcome'] = 'rate_limited'
    elif code == 200 and valid_status_body(path, data):
        observation['outcome'] = 'received'
        classify = {ACTIVATION: classify_native_activation_status,
                    TERMS: classify_native_terms_status, AGE: classify_age_verification_status}[path]
        observation['snapshot'] = classify(data, observed_at=observation['checked_at'],
                                            context={'client': 'app_protocol'})
    elif code == 200:
        # profile不向公开状态快照复制原始个人资料。
        observation['outcome'] = ('received' if path == '/hatch/viewer/profile'
            and isinstance(data, dict) and bool(data) and '__error__' not in data else 'invalid_response')
    business = data.get('type') if isinstance(data, dict) else None
    if isinstance(business, str) and business in BUSINESS_CODES:
        observation['business_code'] = business
    return observation


def status_input(path, status, data):
    if status == 200 and valid_status_body(path, data):
        return data
    # 保留错误分支类型给唯一判定器，不能把错误正文当成功状态。
    business = data.get('type') if isinstance(data, dict) else None
    return {'__error__': 'endpoint_not_valid',
            **({'type': business} if isinstance(business, str) and business in BUSINESS_CODES else {})}


def apply_observations(public, observations):
    """同attempt内按path+scope更新历史，永不拿历史输入本次判定。"""
    previous = public.get('diagnostics')
    previous = previous if isinstance(previous, dict) else {}
    history = {}
    old_snapshots = previous.get('last_valid_snapshot')
    for item in old_snapshots if isinstance(old_snapshots, list) else []:
        if (isinstance(item, dict) and item.get('path') in (ACTIVATION, TERMS, AGE)
                and item.get('query_context') in ('session', 'installation')
                and isinstance(item.get('snapshot'), dict) and item.get('checked_at')):
            history[(item['path'], item['query_context'])] = {**deepcopy(item), 'stale': True}
    for item in observations:
        key = (item.get('path'), item.get('query_context'))
        if item.get('outcome') == 'received' and isinstance(item.get('snapshot'), dict):
            history[key] = {**deepcopy(item), 'stale': False}
        elif key in history:
            history[key]['stale'] = True
    public['diagnostics'] = {**previous, 'schema_version': 1,
        'last_check': {'checked_at': utc_now(), 'endpoints': deepcopy(observations)},
        'last_valid_snapshot': list(history.values())}
    # 保持既有schema2字段和access投影，不引入另一套优先级。
    from .app_result import project_diagnostics
    public['diagnostics'] = project_diagnostics(public)
    return public['diagnostics']

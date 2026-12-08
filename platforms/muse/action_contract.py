"""P72既有后续动作共用的前置、提交意图与未知结果保护。"""
from copy import deepcopy
from hashlib import sha256
import json
from uuid import uuid4

from sqlmodel import Session
from core import db
from . import app_storage, account_state
from .status_observation import utc_now, http_status_or_none

PATHS = {
    'accept_tos': '/hatch/accept_tos',
    'waitlist_join': '/hatch/waitlist/join',
    'wearables_link': '/hatch/wearables/link',
    'viewer_name': '/hatch/viewer/name',
    'lease_vm': '/hatch/lease_vm',
}
STATES = dict(zip(PATHS, ('DISCLOSURE_ToS', 'REQUEST_WAITLIST', 'WEARABLES_LINKING',
                         'NAME_REQUIRED', 'VM_PROVISIONING')))
HARD_BLOCKERS = frozenset(('NOT_CREATED', 'CREDENTIAL_LOST', 'CHECKPOINT_REQUIRED',
    'QUERY_FAILED', 'RETOS', 'GEO_BLOCKED', 'NDA', 'BLOCKED', 'AGE_VERIFICATION',
    'ALREADY_WAITLISTED', 'LIMITED_WAITLIST', 'REQUEST_INVITE_CODE', 'CONFIDENTIAL_VM_SETUP'))


def precondition(action, snapshot, payload, *, authorized=False):
    """纯判定；只读当前完整会话快照，不用安装观察或历史补齐。"""
    if authorized is not True:
        return 'action_confirmation_required'
    if action not in PATHS or not isinstance(payload, dict):
        return 'unsupported_action'
    decision = account_state.verdict(snapshot)
    if (snapshot.get('registration') != 'created' or snapshot.get('errors') or snapshot.get('activation_valid') is not True
            or not snapshot.get('has_credentials') or HARD_BLOCKERS.intersection(decision['blockers'])):
        return 'current_conditions_blocked'
    if decision['state'] != STATES[action]:
        return 'precondition_changed'
    raw, access = snapshot['activation'], snapshot['access']
    if access.get('age_verification') != 'not_required':
        return 'age_state_unconfirmed'
    if any(type(raw.get(key)) is not bool for key in (
            'has_hatch_access', 'has_cleared_acquisition', 'invite_code_entry_available', 'waitlist_available')):
        return 'activation_fields_unknown'
    if action == 'accept_tos':
        if (set(payload) != {'disclosure_version', 'disclosure_text'}
                or not all(isinstance(value, str) and value.strip() for value in payload.values())):
            return 'current_terms_required'
    elif action == 'viewer_name':
        if (set(payload) != {'first_name', 'last_name'}
                or not all(isinstance(value, str) and value.strip() for value in payload.values())):
            return 'explicit_profile_required'
    elif action == 'lease_vm':
        if (raw.get('has_provisioned_vm') is not False
                or raw.get('is_vm_type_selection_required') is not False
                or raw.get('has_cleared_acquisition') is not True
                or access.get('hatch_access') != 'granted'):
            return 'lease_conditions_unknown'
        if (set(payload) != {'hatchling_vm_type', 'notary_token', 'device_id'}
                or type(payload['hatchling_vm_type']) is not int or payload['hatchling_vm_type'] != 0
                or payload['notary_token'] is not True
                or not isinstance(payload['device_id'], str) or not payload['device_id'].strip()):
            return 'unsupported_vm_selection'
    elif payload:
        return 'unexpected_action_fields'
    return None


def execute_action(attempt_id, action, snapshot, payload, sender, *, authorized=False,
                   authorization_source='explicit_action'):
    """调用者持已绑定节点锁；先提交本地意图，再允许唯一一次远端写入。"""
    error = precondition(action, snapshot, payload, authorized=authorized)
    if error:
        return {'step': action, 'ok': False, 'outcome': 'not_executed', 'error': error}
    from .runtime_binding import current_binding, load_attempt_binding, assert_same_binding, check_active_binding
    binding = current_binding()
    if binding is None:
        return {'step': action, 'ok': False, 'outcome': 'not_executed', 'error': 'runtime_binding_required'}
    assert_same_binding(load_attempt_binding(attempt_id), binding)
    if action == 'lease_vm' and payload['device_id'] != binding.installation_id:
        return {'step': action, 'ok': False, 'outcome': 'not_executed', 'error': 'identity_changed'}
    check_active_binding()
    digest = sha256(json.dumps(payload, sort_keys=True, ensure_ascii=False,
                               separators=(',', ':')).encode('utf-8')).hexdigest()
    operation = {'id': str(uuid4()), 'action': action, 'step': action, 'outcome': 'submitted',
                 'submitted_at': utc_now(), 'payload_digest': digest,
                 'request_payload': deepcopy(payload), 'runtime_binding': binding.public(),
                 'precondition_snapshot': deepcopy(snapshot),
                 'authorization': {'source': authorization_source, 'action': action, 'confirmed': True}}
    with Session(db.engine) as session:
        row = session.get(db.MuseAttempt, attempt_id)
        if row is None:
            return {'step': action, 'ok': False, 'outcome': 'not_executed', 'error': 'not_found'}
        public = app_storage.private_result(row)
        previous = public.get('action_intents', [])
        if not isinstance(previous, list) or any(not isinstance(item, dict) for item in previous):
            return {'step': action, 'ok': False, 'outcome': 'not_executed', 'error': 'action_history_invalid'}
        if any(item.get('outcome') in ('submitted', 'unknown') for item in previous):
            return {'step': action, 'ok': False, 'outcome': 'not_executed', 'error': 'previous_action_result_unknown'}
        if any(item.get('action') == action and item.get('payload_digest') == digest for item in previous):
            return {'step': action, 'ok': False, 'outcome': 'not_executed', 'error': 'action_already_attempted'}
        public['action_intents'] = previous + [operation]
        app_storage.seal_public_result(row, public)
        session.add(row); session.commit()
    # 崩溃或commit后的异常保留submitted，后续执行不能据此重放。
    try:
        check_active_binding()
        code, body = sender(PATHS[action], deepcopy(payload))
    except Exception as exc:
        _finish(attempt_id, operation['id'], outcome='unknown', http_status=None, error=type(exc).__name__)
        raise
    status = http_status_or_none(code)
    proof_required = isinstance(body, dict) and body.get('vm_lease_attestation_requested') is True
    outcome = ('runtime_required' if proof_required else 'unknown' if status is None or status >= 500
               else 'responded' if 200 <= status < 300 else 'failed')
    _finish(attempt_id, operation['id'], outcome=outcome, http_status=status,
            error='device_attestation_unavailable' if proof_required else None)
    return {'step': action, 'operation_id': operation['id'], 'outcome': outcome, 'http': status,
            'ok': outcome == 'responded', 'body': body,
            **({'need_manual': True, 'error': 'device_attestation_unavailable'} if proof_required else {})}


def _finish(attempt_id, operation_id, **fields):
    with Session(db.engine) as session:
        row = session.get(db.MuseAttempt, attempt_id)
        public = app_storage.private_result(row)
        operation = next(item for item in public['action_intents'] if item['id'] == operation_id)
        operation.update(fields, finished_at=utc_now())
        app_storage.seal_public_result(row, public)
        session.add(row); session.commit()


def execute_plan(attempt_id, *, observe, read_terms, sender, allowed_actions=(), profile=None,
                 authorization_source='explicit_action'):
    """每次写前重新观察；每种动作每轮最多一次，响应不等于状态已推进。"""
    steps, seen = [], set()
    if not allowed_actions:
        return {'steps': steps}
    for _ in range(len(PATHS)):
        snapshot = observe()
        state = account_state.verdict(snapshot)['state']
        action = next((key for key, value in STATES.items() if value == state), None)
        if action is None or action in seen or action not in allowed_actions:
            break
        seen.add(action)
        payload = {}
        if action == 'accept_tos':
            code, terms = read_terms()
            if code != 200 or not isinstance(terms, dict) or terms.get('has_accepted_tos') is not False:
                break
            payload = {key: terms.get(key) for key in ('disclosure_version', 'disclosure_text')}
        elif action == 'viewer_name':
            payload = {key: (profile or {}).get(key) for key in ('first_name', 'last_name')}
        elif action == 'lease_vm':
            from .runtime_binding import current_binding
            binding = current_binding()
            payload = {'hatchling_vm_type': 0, 'notary_token': True,
                       'device_id': binding.installation_id if binding else None}
        result = execute_action(attempt_id, action, snapshot, payload, sender, authorized=True,
                                authorization_source=authorization_source)
        # 原始业务正文只由已有传输密文取证，不复制到公开步骤。
        body = result.pop('body', None)
        steps.append(result)
        if result['ok'] and action == 'lease_vm' and isinstance(body, dict):
            from .advance import _persist_vms
            _persist_vms(attempt_id, body.get('vm_list'))
        if not result['ok']:
            break
    return {'steps': steps}

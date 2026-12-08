"""P72 same-host manual control. No remote account mutations or task resumption.

Control metadata persists independently of DB/checkouts. A short state lock never
waits for the business node lock. Browser-generated tokens are persisted before
POST so a lost response can be checked with the same token, not a new takeover.
"""
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from datetime import datetime, timezone
from hashlib import sha256
import errno
import json
import os
from pathlib import Path
import re
import tempfile
import time
import xml.etree.ElementTree as ET

from .node_guard import NodeBusy, NodeControlBlocked, control_root
from .status_observation import ACTIVATION, TERMS, AGE

_ACCESS = ContextVar('muse_manual_control_access', default=None)
_PHASES = {'automatic', 'takeover_requested', 'manual', 'handback_check'}


class ControlError(ValueError):
    def __init__(self, code, message):
        self.code = code
        super().__init__(message)


@dataclass(frozen=True)
class ControlTarget:
    account_id: int
    attempt_id: str
    owner_ref: str = field(repr=False)
    binding: object = field(repr=False)


def utc_now():
    return datetime.now(timezone.utc).isoformat()


def _path(node_key):
    if not isinstance(node_key, str) or not node_key.startswith('mumu:'):
        raise ControlError('configuration_conflict', '缺少明确的MuMu节点')
    return control_root() / 'node-controls' / (sha256(node_key.encode()).hexdigest() + '.json')


def _load(node_key):
    path = _path(node_key)
    try:
        text = path.read_text(encoding='utf-8')
    except FileNotFoundError:
        return {'schema_version': 1, 'node_key': node_key, 'phase': 'automatic', 'retired_tokens': []}
    except (OSError, UnicodeError):
        raise NodeControlBlocked('node_control_unavailable') from None
    try:
        value = json.loads(text)
        if (not isinstance(value, dict) or type(value.get('schema_version')) is not int
                or value['schema_version'] != 1 or value.get('node_key') != node_key
                or value.get('phase') not in _PHASES
                or not isinstance(value.get('retired_tokens'), list)
                or not all(isinstance(v, str) and re.fullmatch(r'[0-9a-f]{64}', v)
                           for v in value['retired_tokens'])):
            raise ValueError()
        if value['phase'] != 'automatic' and (
                not all(isinstance(value.get(k), str) and re.fullmatch(r'[0-9a-f]{64}', value[k])
                        for k in ('token_hash', 'owner_ref', 'binding_fingerprint'))
                or type(value.get('account_id')) is not int or value['account_id'] < 1):
            raise ValueError()
        return value
    except (ValueError, TypeError, KeyError):
        raise NodeControlBlocked('node_control_unavailable') from None


def _save(node_key, value):
    path = _path(node_key)
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, name = tempfile.mkstemp(prefix=path.stem + '.', dir=path.parent)
    try:
        with os.fdopen(descriptor, 'w', encoding='utf-8') as stream:
            json.dump(value, stream, ensure_ascii=False, separators=(',', ':'))
            stream.flush()
            os.fsync(stream.fileno())
        # A scanner or another reader can briefly deny FILE_SHARE_DELETE on Windows.
        # Only this local atomic replacement is retried; never a business request.
        for attempt in range(4):
            try:
                os.replace(name, path)
                break
            except PermissionError:
                if attempt == 3:
                    raise NodeControlBlocked('node_control_unavailable') from None
                time.sleep((0.01, 0.03, 0.06)[attempt])
    finally:
        if os.path.exists(name):
            os.unlink(name)


@contextmanager
def _state_lock(node_key):
    path = _path(node_key).with_suffix('.lock')
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('a+b') as handle:
        if handle.seek(0, os.SEEK_END) == 0:
            handle.write(b'0'); handle.flush()
        handle.seek(0)
        try:
            if os.name == 'nt':
                import msvcrt
                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            if exc.errno in (errno.EACCES, errno.EAGAIN, errno.EDEADLK):
                raise ControlError('control_busy', '节点控制状态正在更新，请使用原控制凭证重查') from None
            raise
        try:
            yield
        finally:
            handle.seek(0)
            if os.name == 'nt':
                msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                fcntl.flock(handle.fileno(), fcntl.LOCK_UN)


def _digest(token):
    if not isinstance(token, str) or not re.fullmatch(r'[A-Za-z0-9_-]{32,128}', token):
        raise ControlError('invalid_control_token', '控制凭证格式不正确')
    return sha256(token.encode()).hexdigest()


def _fingerprint(binding):
    fields = ('node_key', 'endpoint', 'installation_id', 'android_user_id',
              'package_name', 'app_version', 'module_version')
    return sha256(json.dumps({k: getattr(binding, k) for k in fields},
                            sort_keys=True, separators=(',', ':')).encode()).hexdigest()


def check_permission(node_key):
    value = _load(node_key)
    if value['phase'] == 'automatic':
        return
    access = _ACCESS.get()
    if access and access == (node_key, value['token_hash'], value['owner_ref']):
        return
    raise NodeControlBlocked('manual_control')


@contextmanager
def _control_scope(target, token):
    digest = _digest(token)
    key = _ACCESS.set((target.binding.node_key, digest, target.owner_ref))
    try:
        yield
    finally:
        _ACCESS.reset(key)


def _owned(value, target, digest):
    if (value.get('token_hash') != digest or value.get('owner_ref') != target.owner_ref
            or value.get('binding_fingerprint') != _fingerprint(target.binding)):
        raise ControlError('control_owner_conflict', '该节点由另一控制流程占用，或保存绑定已变化')


def status(target, *, token=None, error=None):
    value = _load(target.binding.node_key)
    owns = value.get('owner_ref') == target.owner_ref
    valid_token = token is not None and value.get('token_hash') == _digest(token) and owns
    return {'schema_version': 1, 'account_id': target.account_id,
            'node_key': target.binding.node_key, 'phase': value['phase'],
            'owned_by_account': owns, 'manual_allowed': value['phase'] == 'manual' and valid_token,
            'updated_at': value.get('updated_at'), 'error': error,
            'page_observation': value.get('page_observation'),
            'automatic_resumed': value['phase'] == 'automatic'}


def resolve_target(account_id):
    from sqlmodel import Session
    from core import db
    from .app_storage import private_result
    from .runtime_binding import load_attempt_binding
    with Session(db.engine) as session:
        account = session.get(db.AccountModel, account_id)
        if account is None or account.platform != 'muse':
            raise ControlError('not_found', 'Muse账号不存在')
        extra = account.get_extra()
        attempt_id = extra.get('muse_attempt_id') or (extra.get('muse_result') or {}).get('attempt_id')
        attempt = session.get(db.MuseAttempt, attempt_id) if isinstance(attempt_id, str) else None
        if attempt is None or attempt.email != account.email:
            raise ControlError('account_association_conflict', '账号缺少一致的原始注册记录')
        public = private_result(attempt)
        if public.get('account_id') not in (None, account_id):
            raise ControlError('account_association_conflict', '账号与注册记录关联不一致')
    binding = load_attempt_binding(attempt_id)
    owner = sha256((str(db.engine.url) + '\0' + str(account_id) + '\0' + attempt_id).encode()).hexdigest()
    return ControlTarget(account_id, attempt_id, owner, binding)


def takeover(target, token):
    from .runtime_binding import locked_binding, BindingError
    node_key, digest = target.binding.node_key, _digest(token)
    with _state_lock(node_key):
        value = _load(node_key)
        if value['phase'] == 'automatic':
            if digest in value['retired_tokens']:
                raise ControlError('control_token_retired', '该次接管已交还，不能重放旧接管请求')
            value.update(phase='takeover_requested', token_hash=digest,
                         owner_ref=target.owner_ref, account_id=target.account_id,
                         binding_fingerprint=_fingerprint(target.binding), updated_at=utc_now())
            value.pop('page_observation', None)
            _save(node_key, value)
        else:
            _owned(value, target, digest)
            if value['phase'] == 'handback_check':
                raise ControlError('handback_pending', '交还核对尚未完成，请继续核对交还')
    # Publication precedes drain. Neither state lock nor account lock is held here.
    try:
        with _control_scope(target, token), locked_binding(target.binding.endpoint, target.binding):
            with _state_lock(node_key):
                value = _load(node_key); _owned(value, target, digest)
                if value['phase'] not in ('takeover_requested', 'manual'):
                    raise ControlError('handback_pending', '接管阶段已变化，请核对交还状态')
                value.update(phase='manual', updated_at=utc_now())
                _save(node_key, value)
    except NodeControlBlocked:
        raise
    except NodeBusy:
        return status(target, token=token, error='waiting_for_inflight_operations')
    except BindingError as exc:
        return status(target, token=token, error=exc.state)
    return status(target, token=token)


def read_page(binding):
    """Read UI hierarchy without retaining text, OTP, names or screenshot contents."""
    from .runtime_binding import _read
    from .tigon_bootstrap import adb_path
    # /dev/tty only reaches captured stdout when the remote shell owns a PTY.
    # Force it even when this backend's stdin/stdout are pipes (Windows service).
    output = _read([str(adb_path()), '-s', binding.adb_serial, 'shell', '-tt', 'uiautomator',
                    'dump', '--compressed', '/dev/tty'])
    start, end = output.find('<hierarchy'), output.rfind('</hierarchy>')
    if start < 0 or end < start or len(output) > 2_000_000 or '<!DOCTYPE' in output:
        raise ControlError('page_unavailable', '未取得当前Android页面，未恢复自动操作')
    raw = output[start:end + len('</hierarchy>')]
    try:
        tree = ET.fromstring(raw)
    except ET.ParseError:
        raise ControlError('page_unavailable', '当前Android页面无法解析') from None
    if not any(node.attrib.get('package') == binding.package_name for node in tree.iter('node')):
        raise ControlError('page_not_muse', '请保持Muse在前台，停止人工操作后再交还')
    return {'source': 'adb_uiautomator_dump', 'package_name': binding.package_name,
            'sha256': sha256(raw.encode('utf-8')).hexdigest(), 'checked_at': utc_now()}


def _no_unknown(node_key):
    from sqlmodel import Session, select
    from core import db
    from .app_storage import private_result
    with Session(db.engine) as session:
        for row in session.exec(select(db.MuseAttempt)).all():
            declared = None
            try:
                raw_public = json.loads(row.public_json or '{}')
                declared = (raw_public.get('runtime_binding') or {}).get('node_key')
                private = private_result(row)
            except Exception:
                if declared == node_key:
                    raise ControlError('evidence_unavailable', '该节点存在不可读取的提交证据') from None
                continue
            binding = private.get('runtime_binding_private') or private.get('runtime_binding') or {}
            if binding.get('node_key') != node_key:
                continue
            operations = private.get('action_intents', [])
            refresh = private.get('token_refresh') or {}
            if (not isinstance(operations, list) or any(not isinstance(x, dict) for x in operations)
                    or not isinstance(refresh, dict)):
                raise ControlError('evidence_unavailable', '该节点动作历史无法核对')
            if ((row.completion_submitted and private.get('registration') not in ('created', 'rejected'))
                    or any(x.get('outcome') in ('submitted', 'unknown') for x in operations)
                    or refresh.get('outcome') in ('submitted', 'unknown')):
                raise ControlError('previous_result_unknown', '该节点存在结果未知的提交，未恢复自动操作')


def handback(target, token, *, manual_finished=False):
    from .runtime_binding import locked_binding, check_active_binding, BindingError
    from .account_guard import account_guard
    from .live_state import refresh_account
    if manual_finished is not True:
        raise ControlError('manual_confirmation_required', '须明确确认已停止人工操作')
    node_key, digest = target.binding.node_key, _digest(token)
    with _state_lock(node_key):
        value = _load(node_key)
        if value['phase'] == 'automatic' and digest in value['retired_tokens']:
            return status(target)  # Lost successful handback reply: no repeated reads/actions.
        _owned(value, target, digest)
        if value['phase'] not in ('manual', 'handback_check'):
            raise ControlError('takeover_not_ready', '尚未完成接管排空，不能交还')
        value.update(phase='handback_check', updated_at=utc_now())
        _save(node_key, value)
    try:
        with _control_scope(target, token), locked_binding(target.binding.endpoint, target.binding), account_guard(target.attempt_id):
            with _state_lock(node_key):
                value = _load(node_key)
                if value['phase'] == 'automatic' and digest in value['retired_tokens']:
                    return status(target)
                _owned(value, target, digest)
                if value['phase'] != 'handback_check':
                    raise ControlError('control_phase_conflict', '交还阶段已变化')
            _no_unknown(node_key)
            page = read_page(target.binding)
            observed = refresh_account(target.attempt_id)
            endpoints = ((observed.get('diagnostics') or {}).get('last_check') or {}).get('endpoints', [])
            required = {(ACTIVATION, 'session'), (TERMS, 'session'),
                        (AGE, 'session'), (ACTIVATION, 'installation')}
            received = {(item.get('path'), item.get('query_context')) for item in endpoints
                        if item.get('outcome') == 'received' and item.get('http_status') == 200}
            if (observed.get('account_sync') != 'updated' or not endpoints
                    or not required.issubset(received)
                    or any(x.get('outcome') != 'received' for x in endpoints)):
                raise ControlError('status_check_failed', '账号状态读取未全部确认，未恢复自动操作')
            _no_unknown(node_key)
            check_active_binding()
            with _state_lock(node_key):
                value = _load(node_key); _owned(value, target, digest)
                value['retired_tokens'].append(digest)
                value.update(phase='automatic', updated_at=utc_now(), page_observation=page)
                for key in ('token_hash', 'owner_ref', 'binding_fingerprint', 'account_id'):
                    value.pop(key, None)
                _save(node_key, value)
    except ControlError as exc:
        return status(target, token=token, error=exc.code)
    except BindingError as exc:
        return status(target, token=token, error=exc.state)
    except NodeBusy:
        return status(target, token=token, error='waiting_for_inflight_operations')
    return status(target)

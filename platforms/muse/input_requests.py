"""Durable OTP/terms waits; live same-host owner required, never resume auth."""
from contextlib import contextmanager
from contextvars import ContextVar
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import errno
import json
import os
import re
from uuid import uuid4

from sqlalchemy import update
from sqlmodel import Session, select

from core import db
from core.secret_box import secret_box
from core.task_runtime import NonRetryableRegisterError
from .app_terms import validate_confirmation
from .node_guard import control_root

ACTIVE = ('pending', 'submitted')
_OWNER = ContextVar('muse_input_wait_owner', default=None)


def now():
    return datetime.now(timezone.utc)


@contextmanager
def _try_lock(label):
    directory = control_root() / 'input-waits'
    directory.mkdir(parents=True, exist_ok=True)
    with (directory / (sha256(label.encode()).hexdigest() + '.lock')).open('a+b') as handle:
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
            if exc.errno not in (errno.EACCES, errno.EAGAIN, errno.EDEADLK):
                raise
            yield False
            return
        try:
            yield True
        finally:
            handle.seek(0)
            if os.name == 'nt':
                msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                fcntl.flock(handle.fileno(), fcntl.LOCK_UN)


def _alive(request_id):
    with _try_lock('request:' + request_id) as acquired:
        return not acquired


def _expired(row):
    return row.expires_at.replace(tzinfo=timezone.utc) <= now()


def _canonical(public):
    return json.dumps(public, ensure_ascii=False, sort_keys=True, separators=(',', ':'))


def _decode(row):
    try:
        envelope = secret_box.decrypt_json(row.value_cipher)
        public = envelope['public']
        if (not isinstance(public, dict) or public.get('kind') != row.kind
                or sha256(_canonical(public).encode()).hexdigest() != row.page_token):
            raise ValueError()
        return envelope
    except Exception:
        raise ValueError('当前输入上下文无法核对，未接受输入') from None


def validate_answer(public, kind, value):
    if kind != public.get('kind') or kind not in ('otp', 'terms'):
        raise ValueError('输入步骤不匹配')
    if not isinstance(value, str) or not 1 <= len(value) <= 2048:
        raise ValueError('输入内容格式无效')
    if kind == 'otp' and not re.fullmatch(r'[0-9]{6}', value):
        raise ValueError('请输入六位验证码')
    if kind == 'terms':
        validate_confirmation(public.get('terms', {'content_version': public.get('version')}),
                              value, public.get('confirmation_id'))


def retire(request_id, state):
    with Session(db.engine) as session:
        session.exec(update(db.MuseInputRequest).where(
            db.MuseInputRequest.id == request_id, db.MuseInputRequest.state.in_(ACTIVE)
        ).values(state=state, value_cipher='', updated_at=now()))
        session.commit()


def _task_active(task_id):
    with Session(db.engine) as session:
        task = session.get(db.TaskRunModel, task_id)
        return bool(task and task.platform == 'muse' and task.status in ('pending', 'running'))


@contextmanager
def open_request(task_id, attempt_id, public, timeout):
    from .runtime_binding import current_binding, check_active_binding
    binding = current_binding()
    if binding is None:
        raise NonRetryableRegisterError('等待人工输入缺少明确的运行时绑定')
    check_active_binding()
    if public.get('kind') not in ('otp', 'terms'):
        raise NonRetryableRegisterError('不支持的输入步骤')
    # No auth handles/tokens or arbitrary additional fields in the display context.
    allowed = {'kind', 'email', 'version', 'terms', 'confirmation_id'}
    if set(public) - allowed:
        raise NonRetryableRegisterError('输入上下文包含未知字段')
    public = deepcopy(public)
    with _try_lock('scope:' + task_id + '\0' + attempt_id) as acquired:
        if not acquired:
            raise NonRetryableRegisterError('该流程已有等待中的输入')
        with Session(db.engine) as session:
            attempt = session.get(db.MuseAttempt, attempt_id)
            if attempt is None or attempt.task_id != task_id or not _task_active(task_id):
                raise NonRetryableRegisterError('输入请求与活跃Muse任务不一致')
            prior = session.exec(select(db.MuseInputRequest).where(
                db.MuseInputRequest.task_id == task_id, db.MuseInputRequest.attempt_id == attempt_id,
                db.MuseInputRequest.state.in_(ACTIVE))).all()
        for row in prior:
            if _alive(row.id):
                raise NonRetryableRegisterError('该流程已有等待中的输入')
            retire(row.id, 'interrupted')
        request_id = uuid4().hex
        with _try_lock('request:' + request_id) as live:
            if not live:
                raise NonRetryableRegisterError('无法建立输入等待独占')
            row = db.MuseInputRequest(id=request_id, task_id=task_id, attempt_id=attempt_id,
                node_key=binding.node_key, page_token=sha256(_canonical(public).encode()).hexdigest(),
                kind=public['kind'], public_json=json.dumps({k: public[k] for k in ('kind', 'version') if k in public}),
                value_cipher=secret_box.encrypt_json({'public': public, 'answer': None}),
                expires_at=now() + timedelta(seconds=timeout))
            with Session(db.engine) as session:
                session.add(row); session.commit()
            owner = _OWNER.set(request_id)
            try:
                yield request_id
            finally:
                try:
                    retire(request_id, 'interrupted')
                finally:
                    _OWNER.reset(owner)


def pending(task_id):
    with Session(db.engine) as session:
        rows = session.exec(select(db.MuseInputRequest).where(
            db.MuseInputRequest.task_id == task_id, db.MuseInputRequest.state.in_(ACTIVE)
        ).order_by(db.MuseInputRequest.created_at, db.MuseInputRequest.id)).all()
    result = []
    for row in rows:
        if _expired(row) or not _alive(row.id) or not _task_active(task_id):
            retire(row.id, 'timed_out' if _expired(row) else 'interrupted')
            continue
        if row.state == 'pending':
            public = deepcopy(_decode(row)['public'])
            result.append({**public, 'attempt_id': row.attempt_id, 'request_id': row.id,
                           'expires_at': row.expires_at.replace(tzinfo=timezone.utc).isoformat()})
    return result


def submit(task_id, attempt_id, kind, value, request_id):
    from .node_control import check_permission
    from .node_guard import NodeControlBlocked
    if not isinstance(request_id, str) or not re.fullmatch(r'[0-9a-f]{32}', request_id):
        raise ValueError('当前输入请求标识已失效，请刷新任务')
    with Session(db.engine) as session:
        row = session.get(db.MuseInputRequest, request_id)
    if not row or row.task_id != task_id or row.attempt_id != attempt_id:
        raise ValueError('输入请求不属于当前流程')
    if row.state != 'pending':
        raise ValueError('当前输入已失效或已提交')
    if _expired(row) or not _alive(request_id) or not _task_active(task_id):
        retire(request_id, 'timed_out' if _expired(row) else 'interrupted')
        raise ValueError('等待进程已退出或输入过期，旧输入不能恢复认证')
    try:
        check_permission(row.node_key)
    except NodeControlBlocked:
        raise ValueError('节点已停止自动操作，当前输入不可提交') from None
    envelope = _decode(row)
    validate_answer(envelope['public'], kind, value)
    envelope['answer'] = value
    cipher = secret_box.encrypt_json(envelope)
    with Session(db.engine) as session:
        changed = session.exec(update(db.MuseInputRequest).where(
            db.MuseInputRequest.id == request_id, db.MuseInputRequest.state == 'pending',
            db.MuseInputRequest.expires_at > now(), db.MuseInputRequest.value_cipher == row.value_cipher
        ).values(state='submitted', value_cipher=cipher, updated_at=now()))
        if changed.rowcount != 1:
            session.rollback()
            raise ValueError('当前输入已失效或已提交')
        session.commit()


def consume(request_id):
    if _OWNER.get() != request_id:
        raise NonRetryableRegisterError('仅当前等待者可消费输入')
    with Session(db.engine) as session:
        row = session.get(db.MuseInputRequest, request_id)
    if row is None or row.state not in ACTIVE:
        raise NonRetryableRegisterError('人工输入已失效，未恢复认证')
    if not _task_active(row.task_id):
        retire(request_id, 'interrupted')
        raise NonRetryableRegisterError('任务已结束，输入未消费')
    if _expired(row):
        retire(request_id, 'timed_out')
        raise NonRetryableRegisterError('等待人工输入超时，未重发验证码或重新开户')
    if row.state == 'pending':
        return None
    envelope = _decode(row)
    validate_answer(envelope['public'], row.kind, envelope.get('answer'))
    with Session(db.engine) as session:
        changed = session.exec(update(db.MuseInputRequest).where(
            db.MuseInputRequest.id == request_id, db.MuseInputRequest.state == 'submitted',
            db.MuseInputRequest.value_cipher == row.value_cipher
        ).values(state='consumed', value_cipher='', updated_at=now()))
        if changed.rowcount != 1:
            raise NonRetryableRegisterError('人工输入已失效，未重复消费')
        session.commit()
    return envelope['answer']

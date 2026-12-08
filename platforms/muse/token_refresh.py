"""Refresh an existing account's credentials; never send OTP or register."""
from datetime import datetime, timezone
import json
from uuid import uuid4

from sqlmodel import Session, select
from core import db
from core.secret_box import secret_box
from . import app_storage
from .account_guard import guarded_account
from .status_observation import http_status_or_none


def _associated_account(session, attempt, public, credentials):
    """只接受一致的双向关联；不凭同邮箱认领其它账号。"""
    uid = credentials.get('abra_user_id')
    if not isinstance(uid, str) or not uid.strip():
        raise ValueError('credential_identity_unknown')
    if public.get('abra_user_id') not in (None, '', uid):
        raise ValueError('credential_identity_conflict')
    account_id = public.get('account_id')
    if account_id is not None and (type(account_id) is not int or account_id <= 0):
        raise ValueError('account_association_conflict')
    candidates = []
    rows = session.exec(select(db.AccountModel).where(db.AccountModel.platform == 'muse')).all()
    if account_id is not None:
        explicit = session.get(db.AccountModel, account_id)
        if explicit is None or explicit.platform != 'muse':
            raise ValueError('account_association_conflict')
    for account in rows:
        try:
            extra = account.get_extra()
        except (TypeError, ValueError):
            if account.id == account_id:
                raise ValueError('account_association_conflict') from None
            continue
        if not isinstance(extra, dict):
            if account.id == account_id:
                raise ValueError('account_association_conflict')
            continue
        result = extra.get('muse_result') or {}
        if not isinstance(result, dict):
            if account.id == account_id or extra.get('muse_attempt_id') == attempt.id:
                raise ValueError('account_association_conflict')
            continue
        links = [value for value in (extra.get('muse_attempt_id'), result.get('attempt_id')) if value is not None]
        if account.id != account_id and attempt.id not in links:
            continue
        if (not links or any(value != attempt.id for value in links)
                or account.email.casefold() != attempt.email.casefold()
                or account.user_id and account.user_id != uid
                or result.get('abra_user_id') not in (None, '', uid)
                or result.get('account_id') is not None and type(result['account_id']) is not int
                or result.get('account_id') not in (None, account.id)
                or account_id is not None and account.id != account_id):
            raise ValueError('account_association_conflict')
        candidates.append((account, extra, result))
    if len(candidates) > 1 or account_id is not None and not candidates:
        raise ValueError('account_association_conflict')
    return candidates[0] if candidates else None


def _sync_account(session, row, latest, credentials, operation, *, valid):
    try:
        association = _associated_account(session, row, latest, credentials)
    except ValueError:
        operation.update(account_sync='association_conflict', account_id=None)
        return 'association_conflict', None
    if association is None:
        operation.update(account_sync='no_linked_account', account_id=None)
        return 'no_linked_account', None
    account, extra, previous = association
    operation.update(account_sync='updated', account_id=account.id,
                     account_synced_at=datetime.now(timezone.utc).isoformat())
    from .evidence_redaction import public_projection
    if public_projection(previous) != previous:
        app_storage.archive_account_extra(row, account.id, account.extra_json)
    result = dict(previous)
    result.update(attempt_id=row.id, account_id=account.id, token_refresh=operation)
    if valid:
        result.update(credentials='stored', refresh_token_present=True)
        account.user_id = credentials['abra_user_id']
    extra.update(muse_attempt_id=row.id, muse_result=public_projection(result))
    account.set_extra(extra)
    account.updated_at = datetime.now(timezone.utc)
    session.add(account)
    return 'updated', account.id


def _credentials(row):
    if row.credentials_cipher:
        value = secret_box.decrypt_json(row.credentials_cipher)
        if isinstance(value, dict):
            return value
    return app_storage.recoverable_credentials(row) or {}


@guarded_account(local_when=lambda args, kwargs: kwargs.get('dry_run', True) is True)
def refresh_credentials(attempt_id: str, *, dry_run: bool = True) -> dict:
    """Durable intent before one POST; uncertain outcomes are never replayed."""
    with Session(db.engine) as session:
        row = session.get(db.MuseAttempt, attempt_id)
        if row is None:
            return {"ok": False, "error": "not_found"}
        public = app_storage.private_result(row)
        try:
            credentials = _credentials(row)
        except Exception:
            return {"ok": False, "error": "credentials_unreadable"}
        actions = public.get('action_intents', [])
        if not isinstance(actions, list) or any(not isinstance(item, dict) for item in actions):
            return {'ok': False, 'error': 'action_history_invalid', 'need_manual': True}
        if any(item.get('outcome') in ('submitted', 'unknown') for item in actions):
            return {'ok': False, 'error': 'previous_action_result_unknown', 'need_manual': True}
        refresh = credentials.get("refresh_token")
        if not isinstance(refresh, str) or not refresh.strip():
            return {"ok": False, "error": "refresh_token_missing", "need_manual": True}
        previous = public.get("token_refresh") or {}
        if not isinstance(previous, dict):
            return {"ok": False, "error": "refresh_history_invalid", "need_manual": True}
        if previous.get("outcome") in ("submitted", "unknown"):
            return {"ok": False, "error": "previous_refresh_result_unknown", "need_manual": True}
        try:
            _associated_account(session, row, public, credentials)
        except ValueError as exc:
            return {"ok": False, "error": str(exc), "need_manual": True}
        if previous.get('outcome') == 'updated' and previous.get('account_sync') != 'updated':
            if dry_run:
                return {'ok': True, 'dry_run': True, 'action': 'sync_refresh_summary', 'writes': False}
            completed = dict(previous)
            sync_state, account_id = _sync_account(session, row, public, credentials, completed, valid=True)
            public['token_refresh'] = completed
            if account_id is not None:
                public['account_id'] = account_id
            app_storage.seal_public_result(row, public)
            session.add(row); session.commit()
            return {'ok': sync_state == 'updated', 'step': 'refresh_token', 'outcome': 'updated',
                    'account_sync': sync_state, 'account_id': account_id, 'remote_request': False,
                    'operation_id': previous.get('id'), 'need_manual': sync_state != 'updated'}
        if dry_run:
            return {"ok": True, "dry_run": True, "action": "refresh_token", "writes": False}
        operation = {"id": str(uuid4()), "outcome": "submitted",
                     "submitted_at": datetime.now(timezone.utc).isoformat()}
        public["token_refresh"] = operation
        app_storage.seal_public_result(row, public)
        session.add(row)
        session.commit()

    from .repair import _post
    from .runtime_binding import request_headers
    headers = request_headers()
    try:
        code, body = _post(headers, "/hatch/refresh_access_token", {"refresh_token": refresh})
    except Exception:
        code, body = -1, {}
    body = body if isinstance(body, dict) else {}
    code = http_status_or_none(code)
    token, rotated = body.get("access_token"), body.get("refresh_token")
    valid = (code == 200 and isinstance(token, str) and bool(token.strip())
             and isinstance(rotated, str) and bool(rotated.strip()))
    old_uid, new_uid = credentials.get("abra_user_id"), body.get("abra_user_id")
    if not isinstance(new_uid, str) or not new_uid.strip() or (old_uid and new_uid != old_uid):
        valid = False
    error = None if valid else (
        "checkpoint_required" if code == 403 and body.get("type") == "checkpointRequired"
        else "refresh_rejected" if code in (401, 403)
        else "refresh_result_unknown" if code is None or code == 200 or code >= 500
        else "refresh_failed")
    outcome = "updated" if valid else "unknown" if error == "refresh_result_unknown" else "failed"
    with Session(db.engine) as session:
        row = session.get(db.MuseAttempt, attempt_id)
        latest = app_storage.private_result(row)
        if valid:
            credentials.update(abra_access_token=token, refresh_token=rotated)
            if new_uid is not None:
                credentials["abra_user_id"] = new_uid
            if type(body.get("expires_in")) is int and body["expires_in"] > 0:
                credentials["expires_in"] = body["expires_in"]
            row.credentials_cipher = secret_box.encrypt_json(credentials)
        completed = {**operation, "outcome": outcome, "http_status": code,
            "error": error, "finished_at": datetime.now(timezone.utc).isoformat()}
        # 同一事务写attempt密文和明确关联账号的安全摘要；不复制令牌到Account.token。
        sync_state, account_id = _sync_account(session, row, latest, credentials, completed, valid=valid)
        if account_id is not None:
            latest['account_id'] = account_id
        latest["token_refresh"] = completed
        app_storage.seal_public_result(row, latest)
        row.updated_at = datetime.now(timezone.utc)
        session.add(row)
        session.commit()
    return {"ok": valid and sync_state != 'association_conflict', "step": "refresh_token", "http": code, "outcome": outcome,
            "credentials_updated": valid, "account_sync": sync_state, "account_id": account_id,
            "error": 'account_association_conflict' if sync_state == 'association_conflict' else error,
            "need_manual": sync_state == 'association_conflict' or error in ("checkpoint_required", "refresh_rejected"),
            "operation_id": operation["id"]}

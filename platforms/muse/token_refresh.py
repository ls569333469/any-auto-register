"""Refresh an existing account's credentials; never send OTP or register."""
from datetime import datetime, timezone
import json
from uuid import uuid4

from sqlmodel import Session
from core import db
from core.secret_box import secret_box
from . import app_storage
from .account_guard import guarded_account


def _credentials(row):
    if row.credentials_cipher:
        value = secret_box.decrypt_json(row.credentials_cipher)
        if isinstance(value, dict):
            return value
    return app_storage.recoverable_credentials(row) or {}


@guarded_account
def refresh_credentials(attempt_id: str, *, dry_run: bool = True) -> dict:
    """Durable intent before one POST; uncertain outcomes are never replayed."""
    with Session(db.engine) as session:
        row = session.get(db.MuseAttempt, attempt_id)
        if row is None:
            return {"ok": False, "error": "not_found"}
        public = json.loads(row.public_json or "{}")
        try:
            credentials = _credentials(row)
        except Exception:
            return {"ok": False, "error": "credentials_unreadable"}
        refresh = credentials.get("refresh_token")
        if not isinstance(refresh, str) or not refresh.strip():
            return {"ok": False, "error": "refresh_token_missing", "need_manual": True}
        previous = public.get("token_refresh") or {}
        if previous.get("outcome") in ("submitted", "unknown"):
            return {"ok": False, "error": "previous_refresh_result_unknown", "need_manual": True}
        if dry_run:
            return {"ok": True, "dry_run": True, "action": "refresh_token", "writes": False}
        operation = {"id": str(uuid4()), "outcome": "submitted",
                     "submitted_at": datetime.now(timezone.utc).isoformat()}
        public["token_refresh"] = operation
        row.public_json = json.dumps(public, ensure_ascii=False)
        session.add(row)
        session.commit()

    from .repair import _post
    headers = {"Accept": "application/json", "X-API-Version": "1.0.0",
               "Content-Type": "application/json; charset=utf-8"}
    if isinstance(public.get("user_agent"), str):
        headers["User-Agent"] = public["user_agent"]
    try:
        code, body = _post(headers, "/hatch/refresh_access_token", {"refresh_token": refresh})
    except Exception:
        code, body = -1, {}
    body = body if isinstance(body, dict) else {}
    token, rotated = body.get("access_token"), body.get("refresh_token")
    valid = (code == 200 and isinstance(token, str) and bool(token.strip())
             and isinstance(rotated, str) and bool(rotated.strip()))
    old_uid, new_uid = credentials.get("abra_user_id"), body.get("abra_user_id")
    if not isinstance(new_uid, str) or not new_uid.strip() or (old_uid and new_uid != old_uid):
        valid = False
    error = None if valid else (
        "checkpoint_required" if code == 403 and body.get("type") == "checkpointRequired"
        else "refresh_rejected" if code in (401, 403)
        else "refresh_result_unknown" if code < 0 or code == 200 or code >= 500
        else "refresh_failed")
    outcome = "updated" if valid else "unknown" if error == "refresh_result_unknown" else "failed"
    with Session(db.engine) as session:
        row = session.get(db.MuseAttempt, attempt_id)
        latest = json.loads(row.public_json or "{}")
        if valid:
            credentials.update(abra_access_token=token, refresh_token=rotated)
            if new_uid is not None:
                credentials["abra_user_id"] = new_uid
            if type(body.get("expires_in")) is int and body["expires_in"] > 0:
                credentials["expires_in"] = body["expires_in"]
            row.credentials_cipher = secret_box.encrypt_json(credentials)
        latest["token_refresh"] = {**operation, "outcome": outcome, "http_status": code,
            "error": error, "finished_at": datetime.now(timezone.utc).isoformat()}
        row.public_json = json.dumps(latest, ensure_ascii=False)
        row.updated_at = datetime.now(timezone.utc)
        session.add(row)
        session.commit()
    return {"ok": valid, "step": "refresh_token", "http": code, "outcome": outcome,
            "error": error, "need_manual": error in ("checkpoint_required", "refresh_rejected"),
            "operation_id": operation["id"]}

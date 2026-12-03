"""Android 模式的人工输入请求。

设计边界（对应方案16 第14.5节）：
- 元数据持久化：task / attempt / node / page_token / kind / 有效期 / 一次性版本。
- 敏感值默认不落库；确需跨进程交接时用 SecretBox 加密，消费即清空。
- 消费是原子操作：同一请求只能成功一次，重复回调不会重复点击。
- 进程重启后一律不重放：遗留 pending 直接标记 expired，旧的页面上下文失效。
"""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from uuid import uuid4

from sqlalchemy import update
from sqlmodel import Session, select

from core import db
from core.secret_box import secret_box

KINDS = {"otp", "terms"}
DEFAULT_TTL_SECONDS = 180
_TZ = timezone.utc


class InputRequestError(RuntimeError):
    """输入请求不可用：已消费、已过期、页面变化或上下文不匹配。"""


def _now():
    return datetime.now(_TZ)


def open_request(*, task_id, attempt_id, node_key, page_token, kind,
                 ttl_seconds=DEFAULT_TTL_SECONDS, public=None) -> dict:
    """Create one pending request. Never two pending requests for the same slot."""
    if not task_id or not attempt_id:
        raise InputRequestError("task_id and attempt_id are required")
    if not node_key or not page_token:
        raise InputRequestError("node_key and page_token are required")
    if kind not in KINDS:
        raise InputRequestError("Unsupported input kind")
    if not isinstance(ttl_seconds, int) or ttl_seconds <= 0:
        raise InputRequestError("ttl_seconds must be a positive integer")

    expires_at = _now() + timedelta(seconds=ttl_seconds)
    request_id = str(uuid4())
    public_payload = json.dumps(public or {}, ensure_ascii=False)
    with Session(db.engine) as session:
        expire_stale(task_id=task_id, session=session)
        active = session.exec(select(db.MuseInputRequest).where(
            db.MuseInputRequest.task_id == task_id,
            db.MuseInputRequest.attempt_id == attempt_id,
            db.MuseInputRequest.node_key == node_key,
            db.MuseInputRequest.state == "pending",
        )).all()
        if active:
            raise InputRequestError("该流程已有等待中的输入请求")
        session.add(db.MuseInputRequest(
            id=request_id, task_id=task_id, attempt_id=attempt_id,
            node_key=node_key, page_token=page_token, kind=kind,
            public_json=public_payload, state="pending", expires_at=expires_at,
        ))
        session.commit()
    return {"request_id": request_id, "kind": kind, "state": "pending",
            "expires_in": ttl_seconds, "public": json.loads(public_payload)}


def attach_value(request_id, value) -> None:
    """Seal a value for cross-process handover; the row keeps no plaintext."""
    if not isinstance(value, str) or not value:
        raise InputRequestError("value must be a non-empty string")
    envelope = secret_box.encrypt_json({"value": value})
    with Session(db.engine) as session:
        result = session.execute(update(db.MuseInputRequest).where(
            db.MuseInputRequest.id == request_id,
            db.MuseInputRequest.state == "pending",
        ).values(value_cipher=envelope, updated_at=_now()))
        if result.rowcount != 1:
            raise InputRequestError("请求不可用，拒绝写入输入值")
        session.commit()


def consume(request_id, *, node_key, page_token) -> dict:
    """Atomically move pending -> consumed and return the public payload.

    A page token mismatch means the operator is looking at a different page than
    the request was opened for, so the request is refused rather than reused.
    """
    with Session(db.engine) as session:
        row = session.get(db.MuseInputRequest, request_id)
        if row is None:
            raise InputRequestError("输入请求不存在")
        if row.state != "pending":
            raise InputRequestError(f"输入请求不可用（{row.state}）")
        if row.expires_at <= _now():
            _mark(session, request_id, "expired")
            raise InputRequestError("输入请求已过期")
        if node_key != row.node_key:
            raise InputRequestError("输入请求绑定的节点不匹配")
        if page_token != row.page_token:
            raise InputRequestError("页面已变化，拒绝消费旧输入请求")
        # Read the sealed value before the UPDATE clears it; the ORM would otherwise
        # expire the attribute and hand back an empty cipher.
        sealed = row.value_cipher
        result = session.execute(update(db.MuseInputRequest).where(
            db.MuseInputRequest.id == request_id,
            db.MuseInputRequest.state == "pending",
        ).values(state="consumed", value_cipher="", updated_at=_now()))
        if result.rowcount != 1:
            session.commit()
            raise InputRequestError("输入请求已被消费")
        payload = {"request_id": request_id, "kind": row.kind,
                   "state": "consumed", "public": json.loads(row.public_json or "{}"),
                   "value": None}
        if sealed:
            try:
                payload["value"] = secret_box.decrypt_json(sealed)["value"]
            except Exception:
                payload["value"] = None  # 解密失败不阻塞状态推进，也不回报明文
        session.commit()
        return payload


def pending_for(task_id) -> list[dict]:
    """Public projection only: no value, no page token, no node secret."""
    with Session(db.engine) as session:
        expire_stale(task_id=task_id, session=session)
        rows = session.exec(select(db.MuseInputRequest).where(
            db.MuseInputRequest.task_id == task_id,
            db.MuseInputRequest.state == "pending",
        )).all()
        return [{"request_id": row.id, "attempt_id": row.attempt_id, "kind": row.kind,
                 "expires_in": max(0, int((row.expires_at - _now()).total_seconds())),
                 "public": json.loads(row.public_json or "{}")}
                for row in rows]


def expire_stale(*, task_id=None, session=None) -> int:
    """Mark expired pending rows. Safe to call on every read path."""
    own = session is None
    if own:
        session = Session(db.engine)
    try:
        query = update(db.MuseInputRequest).where(
            db.MuseInputRequest.state == "pending",
            db.MuseInputRequest.expires_at <= _now(),
        ).values(state="expired", updated_at=_now())
        if task_id:
            query = query.where(db.MuseInputRequest.task_id == task_id)
        result = session.execute(query)
        if own:
            session.commit()
        return result.rowcount
    finally:
        if own:
            session.close()


def abandon_after_restart(*, task_id=None) -> int:
    """Every pending request loses its page context when a process restarts."""
    with Session(db.engine) as session:
        query = update(db.MuseInputRequest).where(
            db.MuseInputRequest.state == "pending",
        ).values(state="expired", page_token="", updated_at=_now())
        if task_id:
            query = query.where(db.MuseInputRequest.task_id == task_id)
        result = session.execute(query)
        session.commit()
        return result.rowcount


def _mark(session, request_id, state) -> None:
    session.execute(update(db.MuseInputRequest).where(
        db.MuseInputRequest.id == request_id,
    ).values(state=state, updated_at=_now()))
    session.commit()

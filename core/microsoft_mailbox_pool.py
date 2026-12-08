"""微软物理池的短事务与持有者检查；不执行网络请求，不按超时回收占用。"""
from contextlib import contextmanager
from uuid import uuid4

from sqlalchemy import func, or_, update, delete
from sqlmodel import Session, select

from core import db
from core.db import OutlookAccountModel as Row, AccountModel, _utcnow


class MailboxPoolBusyError(RuntimeError):
    """已选定共享池邮箱不可用；调用方不得回落到另一收件服务。"""


def oauth_clause():
    return func.coalesce(Row.account_type, "").in_(["", "microsoft_oauth"])


def payload(row):
    return {k: getattr(row, k) for k in (
        "id", "email", "password", "client_id", "refresh_token", "account_type",
        "mailapi_url", "status", "claim_id",
    )}


def claim(*, email="", account_id=None, wanted_type="", probe=False, reader=False):
    """条件 UPDATE 抢占；固定邮箱和 probe 保留原 status，仅持有 claim。"""
    with Session(db.engine) as s:
        available = or_(Row.status.in_(["available", ""]), Row.status.is_(None))
        conditions = [Row.enabled == True, Row.claim_id.is_(None), or_(Row.status != "in_use", Row.status.is_(None))]
        if email:
            conditions.append(func.lower(Row.email) == email.strip().lower())
        elif account_id is not None:
            conditions.append(Row.id == account_id)
        else:
            conditions += [available, func.lower(Row.email).notin_(select(func.lower(AccountModel.email)))]
        if wanted_type == "microsoft_oauth":
            conditions.append(oauth_clause())
        elif wanted_type:
            conditions.append(Row.account_type == wanted_type)
        if reader:
            conditions += [Row.refresh_token.startswith("M."), Row.client_id != "", Row.mailapi_url == ""]
        # UPDATE 的条件在写事务里重新检查，不能依赖先前 SELECT 的结果。
        for _ in range(20):
            row = s.exec(select(Row).where(*conditions).order_by(Row.id)).first()
            if row is None:
                raise RuntimeError("邮箱未导入、已占用、已禁用或没有兼容的可用库存")
            if reader:
                from services.mail_reader.client import credential_line, ReaderError
                try:
                    credential_line(row.email, row.refresh_token, row.client_id)
                except ReaderError:
                    conditions.append(Row.id != row.id)
                    continue
            owner = str(uuid4())
            values = dict(claim_id=owner, claimed_at=_utcnow(), updated_at=_utcnow())
            if not (email or account_id is not None or probe):
                values.update(status="in_use", last_used=_utcnow())
            result = s.execute(update(Row).where(Row.id == row.id, *conditions).values(**values))
            if result.rowcount == 1:
                s.commit()
                s.refresh(row)
                return payload(row)
            s.rollback()
    raise RuntimeError("邮箱池并发繁忙，请稍后重试")


def finish(account_id, owner, status=None):
    if not str(owner or "").strip():
        raise RuntimeError("缺少邮箱领取持有者，未修改库存")
    if status not in {None, "available", "used", "failed", "in_use"}:
        raise ValueError("未知邮箱库存状态")
    values = dict(updated_at=_utcnow())
    if status != "in_use":
        values.update(claim_id=None, claimed_at=None)
    if status is not None:
        values["status"] = status
    with Session(db.engine) as s:
        result = s.execute(update(Row).where(Row.id == int(account_id), Row.claim_id == owner).values(**values))
        if result.rowcount != 1:
            raise RuntimeError("邮箱持有者已变化，未修改库存")
        s.commit()


def restore(account_id, owner):
    with Session(db.engine) as s:
        row = s.get(Row, int(account_id))
        if row is None or row.claim_id != owner or not owner:
            raise RuntimeError("邮箱领取记录失效，未恢复取码")
        return payload(row)


@contextmanager
def inspection(account_id, *, reader=False):
    row = claim(account_id=account_id, wanted_type="microsoft_oauth", probe=True, reader=reader)
    try:
        yield row
    finally:
        finish(row["id"], row["claim_id"])


def remove(email, *, oauth_only=False):
    with Session(db.engine) as s:
        statement = delete(Row).where(
            func.lower(Row.email) == email.strip().lower(), Row.claim_id.is_(None), or_(Row.status != "in_use", Row.status.is_(None)))
        if oauth_only:
            statement = statement.where(oauth_clause())
        result = s.execute(statement)
        if result.rowcount != 1:
            raise RuntimeError("邮箱不存在或正被占用，未从共享池删除")
        s.commit()


def set_enabled(account_id, enabled):
    with Session(db.engine) as s:
        result = s.execute(update(Row).where(
            Row.id == account_id, oauth_clause(), Row.claim_id.is_(None), or_(Row.status != "in_use", Row.status.is_(None)),
        ).values(enabled=enabled, updated_at=_utcnow()))
        if result.rowcount != 1:
            raise RuntimeError("邮箱不存在或正被占用，未更改")
        s.commit()

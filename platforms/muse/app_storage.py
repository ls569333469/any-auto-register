"""App 注册日志：公开摘要与密文分开，提交意图先持久化。"""
from __future__ import annotations

import json
import base64
from datetime import datetime, timezone
from uuid import uuid4

from sqlalchemy import update
from sqlalchemy.exc import IntegrityError
from sqlmodel import Session, select

from core import db
from core.secret_box import secret_box
from core.task_runtime import NonRetryableRegisterError
from .app_result import normalize_result, ACTIVE_EXECUTIONS


def storage_preflight():
    """必须在领取邮箱前执行；不输出密文/密钥，不修改既存业务记录。"""
    with Session(db.engine) as session:
        rows = session.exec(select(db.MuseAttempt)).all()
        envelopes = [cipher for row in rows for cipher in (row.credentials_cipher, row.evidence_cipher) if cipher]
        # 公共任务恢复也使用同一SecretBox，不能因Muse尚无记录而覆盖其缺失密钥。
        for metadata in session.exec(select(db.TaskRunModel.meta_json)).all():
            try:
                values = json.loads(metadata or "{}")
            except (TypeError, ValueError):
                continue
            if isinstance(values, dict):
                envelopes.extend(value for key, value in values.items() if key.endswith("_cipher")
                    and isinstance(value, str) and value.startswith("v1:"))
        secret_box.preflight(envelopes)
        # 检验当前连接可写，事务回滚，不更改运行数据。
        session.execute(update(db.MuseAttempt).where(db.MuseAttempt.id == "").values(stage="preflight"))
        session.rollback()


def installation_id() -> str:
    with Session(db.engine) as session:
        row = session.get(db.MuseInstallation, "local")
        if row:
            return row.device_id
        row = db.MuseInstallation(id="local", device_id=str(uuid4()).upper())
        session.add(row)
        try:
            session.commit()
            return row.device_id
        except IntegrityError:
            session.rollback()
            return session.get(db.MuseInstallation, "local").device_id


class AppJournal:
    def __init__(self, *, task_id: str, email: str):
        self.id = str(uuid4())
        self.device_id = installation_id()
        self.waterfall_id = str(uuid4())
        # 在任何外部请求之前确认密钥和存储可写。
        sealed = secret_box.encrypt_json([])
        with Session(db.engine) as session:
            session.add(db.MuseAttempt(
                id=self.id, task_id=task_id, email=email.strip().lower(),
                device_id=self.device_id, waterfall_id=self.waterfall_id,
                evidence_cipher=sealed,
            ))
            try:
                session.commit()
            except IntegrityError:
                raise NonRetryableRegisterError(
                    "该邮箱已有协议尝试记录，请先核对原结果，禁止自动重复开户"
                ) from None

    def save(self, public: dict, *, credentials: dict | None = None):
        with Session(db.engine) as session:
            row = session.get(db.MuseAttempt, self.id)
            row.public_json = json.dumps(normalize_result(public), ensure_ascii=False)
            row.stage = public.get("stage", row.stage)
            if credentials is not None:
                row.credentials_cipher = secret_box.encrypt_json(credentials)
            row.updated_at = datetime.now(timezone.utc)
            session.add(row)
            session.commit()

    def before_request(self, stage: str):
        if stage != "register_completion":
            return
        with Session(db.engine) as session:
            result = session.execute(update(db.MuseAttempt).where(
                db.MuseAttempt.id == self.id,
                db.MuseAttempt.completion_submitted == False,  # noqa: E712
            ).values(completion_submitted=True, stage="completion_submitted"))
            if result.rowcount != 1:
                raise NonRetryableRegisterError("提交意图已存在，禁止再次提交开户")
            session.commit()

    def capture(self, record: dict):
        with Session(db.engine) as session:
            row = session.get(db.MuseAttempt, self.id)
            records = secret_box.decrypt_json(row.evidence_cipher)
            records.append(record)
            row.evidence_cipher = secret_box.encrypt_json(records)
            session.add(row)
            session.commit()


def public_attempts(task_id: str) -> list[dict]:
    with Session(db.engine) as session:
        rows = session.exec(select(db.MuseAttempt).where(
            db.MuseAttempt.task_id == task_id
        )).all()
        results = []
        for row in rows:
            public = normalize_result(json.loads(row.public_json))
            # device_id 以「本次请求实际使用的值」为准：tigon 下它是 App 自己的
            # device_id，native 下是本账号生成值；row.device_id 只是安装级 ID，
            # 用它展示会让人误判我们发出的身份。
            public.update(attempt_id=row.id, email=row.email,
                          device_id=public.get("device_id") or row.device_id,
                          waterfall_id=row.waterfall_id, task_id=row.task_id)
            if row.completion_submitted and public.get("registration") != "created" and row.stage == "completion_submitted":
                public.update(registration="unknown", stage="completion_submitted",
                              result_code="completion_result_unknown")
            public.update(created_at=row.created_at.isoformat(), updated_at=row.updated_at.isoformat())
            results.append(public)
        return results


def reconcile_interrupted_attempts(task_id: str):
    """由公共任务层确认任务已终止后调用；不凭短暂缺少输入槽判定中断。"""
    with Session(db.engine) as session:
        for row in session.exec(select(db.MuseAttempt).where(db.MuseAttempt.task_id == task_id)).all():
            public = normalize_result(json.loads(row.public_json))
            if public["execution"] not in ACTIVE_EXECUTIONS and public.get("result_code") != "pending":
                continue
            public["execution"] = "interrupted"
            if row.completion_submitted and public["registration"] != "created":
                public.update(registration="unknown", result_code="completion_result_unknown")
            elif public["registration"] != "created":
                public.update(registration="not_started" if row.stage == "prepared" else "in_progress",
                              result_code="task_interrupted")
            row.public_json = json.dumps(normalize_result(public), ensure_ascii=False)
            session.add(row)
        session.commit()


def recoverable_credentials(row):
    """仅私有调用；没有完整成功响应时不制造凭证。"""
    from .account_status import classify_completion_response
    if row.credentials_cipher:
        credentials = secret_box.decrypt_json(row.credentials_cipher)
        if isinstance(credentials, dict) and classify_completion_response(credentials, http_status=201)["registration"] == "created":
            return credentials
    records = secret_box.decrypt_json(row.evidence_cipher) if row.evidence_cipher else []
    for record in records:
        if record.get("stage") != "register_completion":
            continue
        try:
            data = json.loads(base64.b64decode(record["response_body_base64"]))
            if isinstance(data, dict) and classify_completion_response(data, http_status=record["http_status"])["registration"] == "created":
                return data
        except (ValueError, KeyError, TypeError):
            continue
    return None


def recoverable_attempts(*, query=""):
    """待补存不等于失败任务；仅返回确有成功凭证且未落账号的安全结果。"""
    results = []
    with Session(db.engine) as session:
        rows = session.exec(select(db.MuseAttempt)).all()
        for row in rows:
            task = session.get(db.TaskRunModel, row.task_id)
            if task and task.status in {"pending", "running"}:
                continue
            account = session.exec(select(db.AccountModel).where(
                db.AccountModel.platform == "muse", db.AccountModel.email == row.email)).first()
            if account:
                continue
            try:
                if not recoverable_credentials(row):
                    continue
            except Exception:
                continue  # 密钥不可用不代表可安全恢复；私有密文不出此函数。
            public = normalize_result(json.loads(row.public_json), registration="created",
                                      credentials="stored", persistence="recovery_only")
            public.update(email=row.email, task_id=row.task_id, attempt_id=row.id,
                          device_id=row.device_id, waterfall_id=row.waterfall_id,
                          created_at=row.created_at.isoformat(), updated_at=row.updated_at.isoformat())
            if query and query.lower() not in " ".join((row.email, row.device_id, row.waterfall_id)).lower():
                continue
            results.append(public)
    return results

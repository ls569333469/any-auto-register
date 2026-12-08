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
from .evidence_redaction import public_projection


def private_result(row):
    """内部读取私有摘要，兼容尚未迁移的历史行；不用于API返回。"""
    public = json.loads(row.public_json or "{}")
    records = secret_box.decrypt_json(row.evidence_cipher) if row.evidence_cipher else []
    for record in reversed(records):
        if record.get("stage") == "private_result_snapshot":
            # 当前公共状态优先；密文只补回被公开投影删除的字段。
            original = record.get("result") or {}
            return _restore_private(original, public, public_projection(original))
    return public


def _restore_private(original, public, visible):
    if isinstance(original, dict) and isinstance(public, dict):
        restored = dict(public)
        for key, value in original.items():
            if key not in visible:
                restored[key] = value
            elif key in public:
                restored[key] = _restore_private(value, public[key], visible[key])
        return restored
    if isinstance(original, list) and isinstance(public, list) and len(original) == len(public):
        return [_restore_private(left, right, safe) for left, right, safe in zip(original, public, visible)]
    return public


def seal_public_result(row, public, *, private_original=None):
    """同一事务保全敏感摘要并移除公开副本，调用者负责提交。"""
    safe = public_projection(public)
    original = public if private_original is None else private_original
    if public_projection(original) != original:
        records = secret_box.decrypt_json(row.evidence_cipher) if row.evidence_cipher else []
        records.append({"stage": "private_result_snapshot", "result": original})
        sealed = secret_box.encrypt_json(records)
        if secret_box.decrypt_json(sealed) != records:
            raise RuntimeError("Muse私有摘要加密验证失败")
        row.evidence_cipher = sealed
    row.public_json = json.dumps(safe, ensure_ascii=False)


def archive_account_extra(row, account_id, extra_json):
    """移除历史账号公开摘要前在关联attempt中保全原值；调用者同事务提交。"""
    records = secret_box.decrypt_json(row.evidence_cipher) if row.evidence_cipher else []
    records.append({'stage': 'legacy_account_extra_snapshot', 'account_id': account_id,
                    'extra_json': extra_json})
    sealed = secret_box.encrypt_json(records)
    if secret_box.decrypt_json(sealed) != records:
        raise RuntimeError('账号历史摘要加密验证失败')
    row.evidence_cipher = sealed


def append_evidence(attempt_id, record):
    from .runtime_binding import current_binding
    binding = current_binding()
    if binding is not None:
        record = {**record, 'runtime_binding': binding.public(),
                  'module_endpoint': binding.endpoint}
    with Session(db.engine) as session:
        row = session.get(db.MuseAttempt, attempt_id)
        if row is None:
            raise ValueError("Muse取证记录不存在")
        records = secret_box.decrypt_json(row.evidence_cipher) if row.evidence_cipher else []
        records.append(record)
        row.evidence_cipher = secret_box.encrypt_json(records)
        session.add(row)
        session.commit()
        return {"attempt_id": attempt_id, "record_index": len(records) - 1,
                "container": "evidence_cipher"}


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
            # 后续动作独立短事务提交；旧engine内存快照不能抹掉已保存的意图。
            latest = private_result(row)
            if 'action_intents' in latest:
                public['action_intents'] = latest['action_intents']
            # 共用动作执行器独立保存的VM凭据也不能被旧engine快照覆盖。
            if latest.get('vm_captured_at'):
                for key in ('vm_list', 'vm_count', 'vm_id', 'vm_type', 'vm_ws_url',
                            'vm_auth_token', 'expires_at', 'vm_captured_at', 'vm_name'):
                    if key in latest:
                        public[key] = latest[key]
            seal_public_result(row, normalize_result(public), private_original=public)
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
        return append_evidence(self.id, record)


def public_attempts(task_id: str) -> list[dict]:
    with Session(db.engine) as session:
        rows = session.exec(select(db.MuseAttempt).where(
            db.MuseAttempt.task_id == task_id
        )).all()
        results = []
        for row in rows:
            public = normalize_result(json.loads(row.public_json))
            # journal本地ID不能代替未观测的App身份，历史未知值保持未知。
            public.update(attempt_id=row.id, email=row.email,
                          journal_installation_id=row.device_id,
                          waterfall_id=row.waterfall_id, task_id=row.task_id)
            if row.completion_submitted and public.get("registration") != "created" and row.stage == "completion_submitted":
                public.update(registration="unknown", stage="completion_submitted",
                              result_code="completion_result_unknown")
            public.update(created_at=row.created_at.isoformat(), updated_at=row.updated_at.isoformat())
            results.append(public_projection(public))
        return results


def reconcile_interrupted_attempts(task_id: str):
    """由公共任务层确认任务已终止后调用；不凭短暂缺少输入槽判定中断。"""
    with Session(db.engine) as session:
        for row in session.exec(select(db.MuseAttempt).where(db.MuseAttempt.task_id == task_id)).all():
            public = normalize_result(private_result(row))
            if public["execution"] not in ACTIVE_EXECUTIONS and public.get("result_code") != "pending":
                continue
            public["execution"] = "interrupted"
            if row.completion_submitted and public["registration"] != "created":
                public.update(registration="unknown", result_code="completion_result_unknown")
            elif public["registration"] != "created":
                public.update(registration="not_started" if row.stage == "prepared" else "in_progress",
                              result_code="task_interrupted")
            seal_public_result(row, normalize_result(public))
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
                          journal_installation_id=row.device_id, waterfall_id=row.waterfall_id,
                          created_at=row.created_at.isoformat(), updated_at=row.updated_at.isoformat())
            if query and query.lower() not in " ".join((row.email, row.device_id, row.waterfall_id)).lower():
                continue
            results.append(public_projection(public))
    return results

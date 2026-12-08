"""Muse 真实注册插件。"""

from __future__ import annotations

from core.base_platform import Account, BasePlatform
from core.registry import register


@register
class MusePlatform(BasePlatform):
    name = "muse"
    display_name = "Muse"
    version = "0.2.0"
    supported_executors = ["headed", "headless", "protocol"]
    # 候补只证明已加入候补，本阶段没有已证实的有效性探测。
    # 不能改成恒 True；调用方遇到不支持时应保持原状态，不得写 invalid。
    supports_validity_check = False

    @staticmethod
    def registration_preflight(executor_type):
        if executor_type == "protocol":
            from .app_storage import storage_preflight
            from core.task_runtime import NonRetryableRegisterError
            try:
                storage_preflight()
            except Exception:
                raise NonRetryableRegisterError("Muse密钥或存储预检失败，未探测代理、领取邮箱或发码") from None

    @staticmethod
    def uses_registration_journal(account):
        return bool((account.extra or {}).get("muse_attempt_id"))

    @staticmethod
    def task_interrupted(task_id):
        from .app_storage import reconcile_interrupted_attempts
        reconcile_interrupted_attempts(task_id)

    @staticmethod
    def public_task_metadata(task_id):
        from .app_storage import public_attempts
        from .app_interaction import pending
        return {"muse_attempts": public_attempts(task_id), "muse_pending": pending(task_id)}

    @staticmethod
    def registration_save_failed(account):
        import json
        from sqlmodel import Session
        from core import db
        from .app_result import normalize_result
        from .app_storage import private_result, seal_public_result
        from .evidence_redaction import public_projection
        attempt_id = (account.extra or {}).get("muse_attempt_id")
        if not attempt_id:
            return
        with Session(db.engine) as session:
            row = session.get(db.MuseAttempt, attempt_id)
            if row is None:
                return
            result = normalize_result(private_result(row), persistence="recovery_only",
                                      result_code="account_persist_failed")
            if result["execution"] not in {"stopped", "skipped", "interrupted"}:
                result["execution"] = "failed"
            seal_public_result(row, result)
            account.extra["muse_result"] = public_projection(result)
            session.add(row)
            session.commit()

    @staticmethod
    def registration_saved(session, saved, account):
        """与Account保存同事务更新attempt和公开引用；不发任何远端请求。"""
        import json
        from core.db import MuseAttempt
        from .app_result import normalize_result
        from .app_storage import private_result, seal_public_result, archive_account_extra
        from .evidence_redaction import public_projection
        attempt_id = (account.extra or {}).get("muse_attempt_id")
        row = session.get(MuseAttempt, attempt_id)
        if row is None:
            raise ValueError("Muse尝试记录缺失，不能丢弃开户结果关联")
        result = normalize_result(private_result(row), account_id=saved.id,
                                  persistence="saved")
        extra = saved.get_extra()
        previous = extra.get("muse_result") or {}
        # Account已保存后可能有更新的只读状态；恢复不能用旧观察覆盖。
        account_result = normalize_result(previous if previous.get("persistence") == "saved" else result,
                                          account_id=saved.id, persistence="saved")
        seal_public_result(row, result)
        if public_projection(previous) != previous:
            archive_account_extra(row, saved.id, saved.extra_json)
        extra.update(muse_result=public_projection(account_result), muse_attempt_id=attempt_id)
        saved.set_extra(extra)
        session.add(row)
        session.add(saved)

    def __init__(self, config=None, mailbox=None):
        if config is not None and config.executor_type not in self.supported_executors:
            raise ValueError("Muse 不支持该执行器，不自动切换注册入口")
        super().__init__(config)
        self.mailbox = mailbox

    def register(self, email=None, password=None) -> Account:
        if self.config.executor_type == "protocol":
            from .app_registration_engine import MuseAppRegistrationEngine
            return MuseAppRegistrationEngine(self).run(email=email)
        from .registration_engine import MuseRegistrationEngine

        return MuseRegistrationEngine(self).run(email=email)

    def check_valid(self, account: Account) -> bool:
        # 未实现探测。调用方必须先看 supports_validity_check，不得把 False 当成已确认无效。
        return False

"""App 任务交互与安全摘要接口，沿用面板鉴权中间件。"""
import json
import threading
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from sqlmodel import Session, select

from core import db
from platforms.muse import app_interaction
from platforms.muse.app_storage import public_attempts
from platforms.muse.app_result import normalize_result

router = APIRouter(prefix="/muse", tags=["muse"])
_recovery_lock = threading.Lock()


def _validate_task(task_id: str, *, mutation=False, require_active=False):
    """只允许Muse任务。重启协调由公共任务层处理，不创建独立任务状态源。"""
    from api import tasks
    if tasks.engine is db.engine:
        tasks._finalize_orphan_tasks()
    with Session(db.engine) as session:
        task = session.get(db.TaskRunModel, task_id)
        attempts = session.exec(select(db.MuseAttempt).where(db.MuseAttempt.task_id == task_id)).first()
        if task and task.platform != "muse":
            raise HTTPException(404, "Muse任务不存在")
        if not task and not attempts:
            raise HTTPException(404, "Muse任务不存在")
        if require_active and (not task or task.status not in {"pending", "running"}):
            raise HTTPException(409, "任务已结束，输入不再有效")
        if task and task.status in {"pending", "running"}:
            if mutation:
                raise HTTPException(409, "任务仍在执行，不允许并发恢复")
        elif task:
            from platforms.muse.app_storage import reconcile_interrupted_attempts
            reconcile_interrupted_attempts(task_id)


@router.get("/status")
def deployment_status():
    from platforms.muse.app_registration_engine import protocol_enabled
    return {"build": "muse-app-v2-20261202-r5", "app_protocol_enabled": protocol_enabled(),
            "capture_schema_version": 2,
            "mailbox_network_revision": "maliapi-20261202-1",
            "user_agent_evidence_revision": "ua-evidence-20261202-1",
            "completion_terms_revision": "completion-terms-20261202-1",
            "completion_itemized_terms": "text_only_no_runtime_resume",
            "post_registration_checks": ["activation", "age", "activation_device", "tos", "profile", "bounded_recheck", "same_proxy_final_probe"],
            "empty_object_interactions": True,
            "client_transports": ["requests", "httpx_h2"],
            "apk_interaction_classification": True,
            "profile_wire_comparison": True,
            "native_tigon": False, "android_runtime_integrations": False,
            "restart_auth_resume": False,
            "transport_evidence": ["http_version", "tls_version", "alpn", "tls_cipher"],
            "result_schema_version": 2,
            "count": 1, "concurrency": 1, "retry": 0,
            "otp_modes": ["auto_global_mailbox", "manual"]}


class TaskInput(BaseModel):
    attempt_id: str
    kind: str
    value: str = Field(min_length=1, max_length=2048)


@router.get("/attempts")
def list_attempts(recoverable: bool = True, query: str = ""):
    if not recoverable:
        raise HTTPException(400, "请从公共任务记录查询历史尝试")
    from platforms.muse.app_storage import recoverable_attempts
    return {"items": recoverable_attempts(query=query)}


@router.get("/tasks/{task_id}")
def task_result(task_id: str):
    _validate_task(task_id)
    return {"attempts": public_attempts(task_id), "pending": app_interaction.pending(task_id)}


@router.post("/tasks/{task_id}/input")
def task_input(task_id: str, request: TaskInput):
    _validate_task(task_id, require_active=True)
    if not any(row["attempt_id"] == request.attempt_id for row in public_attempts(task_id)):
        raise HTTPException(409, "尝试不属于当前任务")
    try:
        app_interaction.submit(task_id, request.attempt_id, request.kind, request.value)
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from None
    return {"ok": True}


@router.post("/attempts/{attempt_id}/recover")
def recover_account(attempt_id: str):
    if not _recovery_lock.acquire(blocking=False):
        raise HTTPException(409, "正在保存原账号，请稍后核对结果")
    try:
        try:
            return _recover_account(attempt_id)
        except HTTPException:
            raise
        except Exception:
            raise HTTPException(503, "原账号补存失败，请核对密钥与存储后重试；未重新注册") from None
    finally:
        _recovery_lock.release()


def _recover_account(attempt_id: str):
    from core.base_platform import Account, AccountStatus
    from core.secret_box import secret_box
    from platforms.muse.app_storage import recoverable_credentials, storage_preflight

    with Session(db.engine) as session:
        row = session.get(db.MuseAttempt, attempt_id)
        if row is None:
            raise HTTPException(404, "尝试记录不存在")
        _validate_task(row.task_id, mutation=True)
        storage_preflight()
        public = normalize_result(json.loads(row.public_json))
        credentials = recoverable_credentials(row)
        if credentials is None:
            raise HTTPException(409, "没有可恢复的完整开户凭证，不重新发起注册")
        public.update(registration="created", credentials="stored",
                      persistence="recovery_only", execution=public.get("execution", "failed"),
                      email=row.email, device_id=row.device_id, waterfall_id=row.waterfall_id,
                      attempt_id=row.id, task_id=row.task_id,
                      abra_user_id=credentials["abra_user_id"], frl_account_id=credentials["frl_account_id"])
        row.credentials_cipher = secret_box.encrypt_json(credentials)
        row.public_json = json.dumps(public, ensure_ascii=False)
        session.add(row)
        session.commit()
        account = Account(platform="muse", email=row.email, password="", user_id=credentials["abra_user_id"],
            region=public.get("send_otp_region", ""),
            # 补存时同样要区分年龄核验与候补；只看候补会把需核验账号错标为已注册。
            status=(AccountStatus.AGE_VERIFICATION_REQUIRED
                    if public.get("access", {}).get("age_verification") == "required"
                    else AccountStatus.WAITLISTED
                    if public.get("access", {}).get("waitlist") == "joined"
                    else AccountStatus.REGISTERED),
            extra={"muse_result": public, "muse_attempt_id": row.id})
    from services.registration_persistence import save_registered_account
    from core.registry import load_all
    load_all()
    saved = save_registered_account(account)
    return {"ok": True, "account_id": saved.id, "result": account.extra["muse_result"]}

"""App 任务交互与安全摘要接口，沿用面板鉴权中间件。"""
import json
import threading
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from pydantic import StrictBool, StrictInt
from typing import Literal
from sqlmodel import Session, select

from core import db
from platforms.muse import app_interaction
from platforms.muse.app_storage import public_attempts
from platforms.muse.app_result import normalize_result
from platforms.muse.evidence_redaction import public_projection

router = APIRouter(prefix="/muse", tags=["muse"])
_recovery_lock = threading.Lock()


class NodeControlRequest(BaseModel):
    action: Literal['takeover', 'handback']
    confirmed_account_id: StrictInt
    control_token: str = Field(min_length=32, max_length=128, pattern=r'^[A-Za-z0-9_-]+$')
    manual_finished: StrictBool = False


@router.get('/accounts/{account_id}/control')
def account_control_status(account_id: int):
    """Local metadata only; GET never takes over or probes the Android node."""
    from platforms.muse import node_control as control
    from platforms.muse.runtime_binding import BindingError
    from platforms.muse.node_guard import NodeControlBlocked
    try:
        return control.status(control.resolve_target(account_id))
    except control.ControlError as exc:
        raise HTTPException(404 if exc.code == 'not_found' else 409, str(exc)) from None
    except (BindingError, NodeControlBlocked) as exc:
        raise HTTPException(409, exc.state) from None


@router.post('/accounts/{account_id}/control')
def account_control_change(account_id: int, request: NodeControlRequest):
    from platforms.muse import node_control as control
    from platforms.muse.runtime_binding import BindingError
    from platforms.muse.node_guard import NodeControlBlocked
    if request.confirmed_account_id != account_id:
        raise HTTPException(400, '须明确确认当前账号')
    try:
        target = control.resolve_target(account_id)
        if request.action == 'takeover':
            return control.takeover(target, request.control_token)
        return control.handback(target, request.control_token, manual_finished=request.manual_finished)
    except control.ControlError as exc:
        raise HTTPException(404 if exc.code == 'not_found' else 409, str(exc)) from None
    except (BindingError, NodeControlBlocked) as exc:
        raise HTTPException(409, exc.state) from None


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
    from platforms.muse.runtime_binding import MODULE_PACKAGE, SUPPORTED_APP_VERSIONS
    from platforms.muse.runtime_policy import STATE_DIAGNOSTICS_REVISION, background_jobs_enabled
    return {"build": "muse-app-v2-p72-20261208", "p72_release_revision": "p72-v1.31-20261208",
            "app_protocol_enabled": protocol_enabled(),
            "module_package": MODULE_PACKAGE,
            "supported_app_versions": list(SUPPORTED_APP_VERSIONS),
            "state_diagnostics_revision": STATE_DIAGNOSTICS_REVISION,
            "muse_background_jobs_enabled": background_jobs_enabled(),
            "capture_schema_version": 2,
            "mailbox_network_revision": "maliapi-20261202-1",
            "user_agent_evidence_revision": "ua-evidence-20261202-1",
            "completion_terms_revision": "completion-terms-20261202-1",
            "completion_itemized_terms": "text_only_no_runtime_resume",
            "post_registration_checks": ["activation", "age", "activation_device", "tos", "profile", "bounded_recheck", "same_proxy_final_probe"],
            "empty_object_interactions": True,
            "client_transports": ["tigon"],
            "apk_interaction_classification": True,
            "profile_wire_comparison": True,
            # 此接口只报告代码能力，不探测设备，也不把未知观测写成false。
            "native_tigon": None, "android_runtime_integrations": None,
            "restart_auth_resume": False,
            "transport_evidence": ["http_version", "tls_version", "alpn", "tls_cipher"],
            "result_schema_version": 2,
            "diagnostics_schema_version": 1,
            "runtime_binding_schema_version": 1,
            "execution_modes": ["module_forwarded"],
            "transport_observation": "legacy_module_limited",
            "capabilities": {
                "schema_version": 1,
                "source": "code_configuration",
                "device_checked": False,
                "execution_mode": "module_forwarded",
                "supported_interactions": ["otp", "terms"],
                "official_attestation": False,
                "vm_wake": False,
                "restart_auth_resume": False,
                "automatic_runtime_start": False,
                "manual_takeover": True,
                "runtime_binding_required": True,
                "final_network_observation": False,
                "windows_proxy_controls_muse": False,
                "send_otp_region": "explicit_task_or_omitted",
                "completion_region": "omitted_app_email_branch",
            },
            "count": 1, "concurrency": 1, "retry": 0,
            "otp_modes": ["auto_global_mailbox", "manual"]}


class TaskInput(BaseModel):
    attempt_id: str
    kind: str
    value: str = Field(min_length=1, max_length=2048)
    request_id: str | None = Field(default=None, min_length=1, max_length=80)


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
        app_interaction.submit(task_id, request.attempt_id, request.kind, request.value, request.request_id)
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
    from platforms.muse.app_storage import (recoverable_credentials, storage_preflight,
                                           private_result, seal_public_result)

    with Session(db.engine) as session:
        row = session.get(db.MuseAttempt, attempt_id)
        if row is None:
            raise HTTPException(404, "尝试记录不存在")
        _validate_task(row.task_id, mutation=True)
        storage_preflight()
        public = normalize_result(private_result(row))
        credentials = recoverable_credentials(row)
        if credentials is None:
            raise HTTPException(409, "没有可恢复的完整开户凭证，不重新发起注册")
        public.update(registration="created", credentials="stored",
                      persistence="recovery_only", execution=public.get("execution", "failed"),
                      email=row.email, journal_installation_id=row.device_id, waterfall_id=row.waterfall_id,
                      attempt_id=row.id, task_id=row.task_id,
                      abra_user_id=credentials["abra_user_id"], frl_account_id=credentials["frl_account_id"])
        row.credentials_cipher = secret_box.encrypt_json(credentials)
        seal_public_result(row, public)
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
            extra={"muse_result": public_projection(public), "muse_attempt_id": row.id})
    from services.registration_persistence import save_registered_account
    from core.registry import load_all
    load_all()
    saved = save_registered_account(account)
    return {"ok": True, "account_id": saved.id, "result": account.extra["muse_result"]}

# ---------------------------------------------------------------------------
# 批量自动注册（参数全可自定义）
# ---------------------------------------------------------------------------
from fastapi.responses import FileResponse  # noqa: E402
from platforms.muse import batch as muse_batch  # noqa: E402


class BatchCreate(BaseModel):
    params: dict | None = None
    autostart: bool = True
    batch_id: int | None = None


def _batch_summary(row: muse_batch.MuseBatch) -> dict:
    params = json.loads(row.params_json or "{}")
    return {
        "id": row.id,
        "state": row.state,
        "created_at": row.created_at.isoformat() if row.created_at else None,
        "updated_at": row.updated_at.isoformat() if row.updated_at else None,
        "params": {key: value for key, value in params.items() if not key.startswith('_p72_')},
        "stage_stats": muse_batch.batch_stage_stats(params, row.submitted),
        "submitted": row.submitted,
        "completed": row.completed,
        "success": row.success,
        "gated": row.gated,
        "failed": row.failed,
        "remaining": max(0, params.get("count", 0) - row.success),
        "stop_requested": row.stop_requested,
        "last_error": row.last_error,
        "csv_path": row.csv_path,
    }


@router.get("/batches/schema")
def batch_schema():
    """返回参数清单与默认值，前端据此生成表单（新增参数无需改前端）。"""
    return {"defaults": muse_batch.DEFAULT_PARAMS,
            "presets": muse_batch.preset_meta(),
            "schema": muse_batch.param_meta()}


@router.post("/batches")
def create_batch(payload: BatchCreate):
    from core.task_runtime import NonRetryableRegisterError
    try:
        batch = muse_batch.create_batch(payload.params)
    except (ValueError, NonRetryableRegisterError) as exc:
        raise HTTPException(400, str(exc)) from None
    if payload.autostart:
        try:
            muse_batch.start_batch(batch.id)
        except Exception as exc:  # noqa: BLE001
            raise HTTPException(status_code=500,
                                detail=f"批次启动失败: {type(exc).__name__}") from None
    with Session(db.engine) as session:
        row = session.get(muse_batch.MuseBatch, batch.id)
    return _batch_summary(row)


@router.get("/batches")
def list_batches(limit: int = 20):
    with Session(db.engine) as session:
        rows = session.exec(select(muse_batch.MuseBatch)).all()
    rows.sort(key=lambda r: r.created_at, reverse=True)
    return {"total": len(rows),
            "items": [_batch_summary(row) for row in rows[:max(1, limit)]]}


@router.get("/batches/{batch_id}")
def batch_detail(batch_id: int):
    with Session(db.engine) as session:
        row = session.get(muse_batch.MuseBatch, batch_id)
    if row is None:
        raise HTTPException(status_code=404, detail="批次不存在")
    runner = muse_batch.get_runner(batch_id)
    summary = _batch_summary(row)
    if runner is not None:
        summary["live"] = {
            "state": runner.state,
            "success": runner.success,
            "failed": runner.failed,
            "gated": runner.gated,
            "last_error": runner.last_error,
        }
    return summary


@router.post("/batches/{batch_id}/stop")
def batch_stop(batch_id: int):
    ok = muse_batch.stop_batch(batch_id)
    if not ok:
        raise HTTPException(status_code=404, detail="批次不存在")
    return {"stopped": True, "batch_id": batch_id}


@router.get("/batches/{batch_id}/csv")
def batch_csv(batch_id: int):
    with Session(db.engine) as session:
        row = session.get(muse_batch.MuseBatch, batch_id)
    if row is None or not row.csv_path:
        raise HTTPException(status_code=404, detail="批次明细不存在")
    path = Path(row.csv_path)
    if not path.exists():
        raise HTTPException(status_code=404, detail="明细文件尚未生成")
    return FileResponse(path, media_type="text/csv",
                        filename=f"muse-batch-{batch_id}.csv")

class SelectedRefreshRequest(BaseModel):
    account_ids: list[int] = Field(min_length=1, max_length=200)


@router.post("/accounts/refresh")
def refresh_accounts(request: SelectedRefreshRequest | None = None, limit: int = 200, repair: bool = False):
    """只查询明确选中的 Muse 账号，不执行账号变更。"""
    from platforms.muse import live_state
    if request is None:
        if limit != 0:
            raise HTTPException(status_code=400, detail="请刷新页面并先勾选要查询的 Muse 账号")
        result = live_state.refresh_all(limit=0, repair=False)
    else:
        if repair:
            raise HTTPException(status_code=400, detail="刷新真实状态只查询，不执行账号变更")
        try:
            result = live_state.refresh_selected(request.account_ids)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from None
    return {**result, "labels": live_state.STATE_LABELS}


class AccountRepairRequest(BaseModel):
    dry_run: bool = True
    confirmed_account_id: int | None = None
    actions: list[str] = Field(default_factory=list, max_length=1)


@router.post("/accounts/{account_id}/repair")
def repair_selected_account(account_id: int, request: AccountRepairRequest):
    """Separate single-account maintenance; refresh never dispatches mutations."""
    from platforms.muse import repair
    from core.db import AccountModel, MuseAttempt
    if any(action != "refresh_token" for action in request.actions):
        raise HTTPException(400, "当前修复入口仅支持已有凭据刷新")
    if not request.dry_run and (request.confirmed_account_id != account_id
                               or request.actions != ["refresh_token"]):
        raise HTTPException(400, "执行前须明确确认本账号及 refresh_token 动作")
    with Session(db.engine) as session:
        account = session.get(AccountModel, account_id)
        if account is None or account.platform != "muse":
            raise HTTPException(404, "Muse账号不存在")
        extra = account.get_extra()
        attempt_id = extra.get("muse_attempt_id") or (extra.get("muse_result") or {}).get("attempt_id")
        attempt = session.get(MuseAttempt, attempt_id) if isinstance(attempt_id, str) else None
        public = json.loads(attempt.public_json or "{}") if attempt else {}
        if not attempt or attempt.email != account.email or public.get("account_id") not in (None, account_id):
            raise HTTPException(409, "账号缺少一致的原始凭据关联")
        task = session.get(db.TaskRunModel, attempt.task_id)
        if task and task.status in {"pending", "running"}:
            raise HTTPException(409, "账号任务仍在运行，请等待结束")
    return repair.repair_account(attempt_id, dry_run=request.dry_run,
                                  allowed_actions=tuple(request.actions))

@router.post("/batches/{batch_id}/resume")
def batch_resume(batch_id: int):
    """只恢复已确认结束的批次任务；未知提交不重放。"""
    from platforms.muse import batch as muse_batch
    with Session(db.engine) as session:
        row = session.get(muse_batch.MuseBatch, batch_id)
        if row is None:
            raise HTTPException(status_code=404, detail="批次不存在")
    from core.task_runtime import NonRetryableRegisterError
    try:
        muse_batch.start_batch(batch_id)
    except NonRetryableRegisterError as exc:
        raise HTTPException(400, str(exc)) from None
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from None
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=500, detail=f"续跑失败: {type(exc).__name__}") from None
    with Session(db.engine) as session:
        row = session.get(muse_batch.MuseBatch, batch_id)
    return _batch_summary(row)

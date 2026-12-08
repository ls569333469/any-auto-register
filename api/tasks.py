from fastapi import APIRouter, BackgroundTasks, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlmodel import Session, select
from typing import Callable, Optional
from copy import deepcopy
from datetime import datetime, timezone
import secrets
from core.db import TaskLog, TaskRunModel, engine
from core.task_runtime import (
    AttemptOutcome,
    AttemptResult,
    LocalPostSuccessError,
    NonRetryableRegisterError,
    OfficialResultUnknownError,
    ProxySessionExpiredError,
    RegisterTaskStore,
    SkipCurrentAttemptRequested,
    StopTaskRequested,
    sanitize_page_url,
)
import time, json, asyncio, threading, logging

router = APIRouter(prefix="/tasks", tags=["tasks"])
logger = logging.getLogger(__name__)

MAX_FINISHED_TASKS = 200
CLEANUP_THRESHOLD = 250
# LuckMail 的项目编码与本项目平台标识不完全一致，需要显式映射。
LUCKMAIL_PROJECT_CODES = {"chatgpt": "openai"}
_task_store = RegisterTaskStore(
    max_finished_tasks=MAX_FINISHED_TASKS,
    cleanup_threshold=CLEANUP_THRESHOLD,
)

# 测试可替换为虚拟时钟；产品路径默认用单调时钟。
_ttl_clock = time.monotonic
RECOVERY_META_KEY = "recoverable_account_cipher"
_SAVE_ACCOUNT_ATTEMPTS = 3


def _deadline_from_ttl(ttl, clock=_ttl_clock):
    if ttl in (None, ""):
        return None
    try:
        seconds = int(ttl)
    except (TypeError, ValueError):
        return None
    if seconds <= 0:
        return None
    return float(clock()) + seconds


def _bind_proxy_deadline(owners, deadline, clock) -> None:
    for owner in owners:
        if owner is None:
            continue
        owner._proxy_deadline = deadline
        owner._ttl_clock = clock


def _ensure_round_deadline(deadline, clock=None) -> None:
    ticker = _ttl_clock if clock is None else clock
    if deadline is None:
        return
    try:
        now = float(ticker())
        limit = float(deadline)
    except (TypeError, ValueError):
        return
    if now >= limit:
        raise ProxySessionExpiredError(
            "代理会话 TTL 已到期，已结束本轮，未更换 sid 继续旧会话"
        )


def _public_meta(meta) -> dict:
    out = dict(meta or {}) if isinstance(meta, dict) else {}
    if RECOVERY_META_KEY in out:
        out.pop(RECOVERY_META_KEY, None)
        out["recoverable_result"] = True
    # 只清理Muse的专属结果；其他平台/共享任务元数据保持原契约。
    if isinstance(out.get("muse_result"), dict) or isinstance(out.get("muse_attempts"), list):
        from platforms.muse.evidence_redaction import public_projection
        if isinstance(out.get("muse_result"), dict):
            out["muse_result"] = public_projection(out["muse_result"])
        if isinstance(out.get("muse_attempts"), list):
            out["muse_attempts"] = [public_projection(item) for item in out["muse_attempts"]
                                    if isinstance(item, dict)]
    return out


def _public_snapshot(snapshot: dict) -> dict:
    normalized = _normalize_snapshot(snapshot)
    normalized["meta"] = _public_meta(normalized.get("meta"))
    if normalized.get("platform") == "muse":
        from platforms.muse.evidence_redaction import project_embedded_results
        return project_embedded_results(normalized)
    return normalized


def _account_to_recovery_payload(account) -> dict:
    status = getattr(getattr(account, "status", None), "value", None) or str(getattr(account, "status", "") or "")
    extra = dict(getattr(account, "extra", None) or {})
    if extra.get("landing_url"):
        extra["landing_url"] = sanitize_page_url(extra.get("landing_url") or "")
    return {
        "platform": getattr(account, "platform", "") or "",
        "email": getattr(account, "email", "") or "",
        "password": getattr(account, "password", "") or "",
        "user_id": getattr(account, "user_id", "") or "",
        "region": getattr(account, "region", "") or "",
        "token": getattr(account, "token", "") or "",
        "status": status,
        "trial_end_time": getattr(account, "trial_end_time", 0) or 0,
        "extra": extra,
    }


def _account_from_recovery_payload(payload: dict):
    from core.base_platform import Account, AccountStatus

    data = dict(payload or {})
    status_value = str(data.get("status") or "waitlisted")
    try:
        status = AccountStatus(status_value)
    except Exception:
        status = AccountStatus.WAITLISTED
    extra = dict(data.get("extra") or {})
    if extra.get("landing_url"):
        extra["landing_url"] = sanitize_page_url(extra.get("landing_url") or "")
    return Account(
        platform=str(data.get("platform") or ""),
        email=str(data.get("email") or ""),
        password=str(data.get("password") or ""),
        user_id=str(data.get("user_id") or ""),
        region=str(data.get("region") or ""),
        token=str(data.get("token") or ""),
        status=status,
        trial_end_time=int(data.get("trial_end_time") or 0),
        extra=extra,
    )


def _raw_task_meta(task_id: str) -> dict:
    if _task_store.exists(task_id):
        snap = _task_store.snapshot(task_id)
        meta = snap.get("meta") if isinstance(snap, dict) else {}
        if isinstance(meta, dict) and meta.get(RECOVERY_META_KEY):
            return meta
    with Session(engine) as session:
        row = session.get(TaskRunModel, task_id)
        if row is None:
            return {}
        return _json_loads(row.meta_json, {})


def store_recoverable_register_result(task_id: str, account) -> None:
    from core.secret_box import secret_box

    cipher = secret_box.encrypt_json(_account_to_recovery_payload(account))
    if _task_store.exists(task_id):
        _task_store.update_meta(
            task_id,
            {RECOVERY_META_KEY: cipher, "recoverable_result": True},
        )
        _persist_task_snapshot(task_id)
        return
    with Session(engine) as session:
        row = session.get(TaskRunModel, task_id)
        if row is None:
            return
        meta = _json_loads(row.meta_json, {})
        meta[RECOVERY_META_KEY] = cipher
        meta["recoverable_result"] = True
        row.meta_json = _json_dumps(meta, {})
        session.add(row)
        session.commit()


def load_recoverable_register_result(task_id: str):
    from core.secret_box import secret_box

    meta = _raw_task_meta(task_id)
    cipher = meta.get(RECOVERY_META_KEY) if isinstance(meta, dict) else ""
    if not cipher:
        return None
    payload = secret_box.decrypt_json(cipher)
    if not isinstance(payload, dict):
        return None
    return _account_from_recovery_payload(payload)


def _clear_recoverable_register_result(task_id: str) -> None:
    if _task_store.exists(task_id):
        _task_store.discard_meta_keys(task_id, RECOVERY_META_KEY, "recoverable_result")
    with Session(engine) as session:
        row = session.get(TaskRunModel, task_id)
        if row is None:
            if _task_store.exists(task_id):
                _persist_task_snapshot(task_id)
            return
        meta = _json_loads(row.meta_json, {})
        meta.pop(RECOVERY_META_KEY, None)
        meta.pop("recoverable_result", None)
        row.meta_json = _json_dumps(meta, {})
        session.add(row)
        session.commit()
    if _task_store.exists(task_id):
        _persist_task_snapshot(task_id)


def _save_account_with_retry(account, *, attempts: int = _SAVE_ACCOUNT_ATTEMPTS):
    from services.registration_persistence import save_registered_account

    last_exc = None
    for _ in range(max(1, int(attempts))):
        try:
            return save_registered_account(account), None
        except Exception as exc:
            last_exc = exc
    from services.registration_persistence import registration_save_failed
    try:
        registration_save_failed(account)
    except Exception:
        pass  # 原保存错误仍为主错误；凭证/提交锁不在此清理。
    return None, last_exc


def retry_persist_recoverable_register_result(task_id: str):
    """重新读取受保护结果并重试本地保存，不再访问注册接口。"""
    account = load_recoverable_register_result(task_id)
    if account is None:
        raise RuntimeError("没有可恢复的注册结果")
    saved, exc = _save_account_with_retry(account)
    if saved is None:
        raise RuntimeError(f"可恢复结果再次保存失败：{type(exc).__name__}") from exc
    _clear_recoverable_register_result(task_id)
    return saved



MAX_REGISTER_RETRY_TIMES = 10
DEFAULT_REGISTER_RETRY_TIMES = 1
# 「重开也是同样结局」的失败最多连着出现几轮就收手。
#
# 手机注册里这类失败（账号已建好、接码平台一条短信都没收到）以前是一票否决：
# 第一轮撞上就把用户填的重试轮数整个作废，看上去就是「我写了没反应」。可一轮
# 只用了一个号，凭它断定整个号源都被静默拦码证据太薄 —— 再开一轮确认一下，
# 连着两轮同样结局才是真的号源问题，那时候继续只会多几个孤号。
MAX_DEAD_END_ROUNDS = 2


def normalize_register_retry_times(value) -> int:
    """空值按默认算，越界夹回去 —— 这个数字来自表单和配置项，什么都可能填。"""
    try:
        parsed = int(str(value).strip())
    except (TypeError, ValueError):
        return DEFAULT_REGISTER_RETRY_TIMES
    return max(0, min(parsed, MAX_REGISTER_RETRY_TIMES))


class RegisterTaskRequest(BaseModel):
    platform: str
    email: Optional[str] = None
    password: Optional[str] = None
    count: int = 1
    concurrency: int = 1
    # 整条注册流程失败后再开几轮（每轮都是全新的邮箱/号码/会话）。
    # 0 = 不重试；一次网络抖动、一个二手号就判 FAIL 太浪费。
    register_retry_times: int = DEFAULT_REGISTER_RETRY_TIMES
    register_delay_seconds: float = 0
    proxy: Optional[str] = None
    executor_type: str = "protocol"
    captcha_solver: str = "yescaptcha"
    extra: dict = Field(default_factory=dict)


class SimulateRegistrationRequest(BaseModel):
    platform_id: str
    scenario: str


class TaskLogBatchDeleteRequest(BaseModel):
    ids: list[int]


class BackfillRtTaskRequest(BaseModel):
    """批量补 RT 的任务参数。

    默认串行 + 每个号之间隔几秒：补 RT 会对同一批号连续打 OpenAI 的授权链，
    并发拉满等于主动送风控素材，宁可慢点。
    """

    account_ids: list[int] = Field(default_factory=list)
    all_filtered: bool = False
    email: str = ""
    status: str = ""
    plus_status: str = ""
    only_missing_rt: bool = True
    allow_login: bool = True
    concurrency: int = 1
    delay_seconds: float = 5
    proxy: Optional[str] = None


class Bind2faTaskRequest(BaseModel):
    """批量绑 2FA 的任务参数。

    和补 RT 一样默认串行 + 间隔几秒：绑定链要连着打 OpenAI 的登录/enroll 接口，
    并发拉满只会更快撞上风控。
    """

    account_ids: list[int] = Field(default_factory=list)
    all_filtered: bool = False
    email: str = ""
    status: str = ""
    plus_status: str = ""
    only_missing_2fa: bool = True
    allow_login: bool = True
    concurrency: int = 1
    delay_seconds: float = 5
    proxy: Optional[str] = None


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _json_dumps(value, fallback):
    try:
        return json.dumps(value, ensure_ascii=False)
    except Exception:
        return json.dumps(fallback, ensure_ascii=False)


def _json_loads(raw: str, fallback):
    try:
        return json.loads(raw or "")
    except Exception:
        return fallback


def _to_epoch_seconds(value) -> float:
    if isinstance(value, datetime):
        return value.timestamp()
    try:
        return float(value or 0)
    except Exception:
        return 0.0


def _to_datetime(value) -> datetime:
    try:
        ts = float(value or 0)
        if ts > 1_000_000_000_000:
            ts /= 1000
        if ts <= 0:
            return _utcnow()
        return datetime.fromtimestamp(ts, tz=timezone.utc)
    except Exception:
        return _utcnow()


def _normalize_snapshot(snapshot: dict) -> dict:
    return {
        "id": str(snapshot.get("id") or ""),
        "status": str(snapshot.get("status") or "pending"),
        "platform": str(snapshot.get("platform") or ""),
        "source": str(snapshot.get("source") or "manual"),
        "meta": snapshot.get("meta") if isinstance(snapshot.get("meta"), dict) else {},
        "total": int(snapshot.get("total") or 0),
        "progress": str(snapshot.get("progress") or "0/0"),
        "logs": snapshot.get("logs") if isinstance(snapshot.get("logs"), list) else [],
        "success": int(snapshot.get("success") or 0),
        "incomplete": int(snapshot.get("incomplete") or 0),
        "registered": int(snapshot.get("registered") or 0),
        "skipped": int(snapshot.get("skipped") or 0),
        "errors": snapshot.get("errors") if isinstance(snapshot.get("errors"), list) else [],
        "control": snapshot.get("control") if isinstance(snapshot.get("control"), dict) else {},
        "cashier_urls": snapshot.get("cashier_urls") if isinstance(snapshot.get("cashier_urls"), list) else [],
        "error": str(snapshot.get("error") or ""),
        "created_at": _to_epoch_seconds(snapshot.get("created_at")),
        "updated_at": _to_epoch_seconds(snapshot.get("updated_at")),
    }


def _task_run_to_snapshot(row: TaskRunModel) -> dict:
    return _normalize_snapshot(
        {
            "id": row.id,
            "status": row.status,
            "platform": row.platform,
            "source": row.source,
            "meta": _json_loads(row.meta_json, {}),
            "total": row.total,
            "progress": row.progress,
            "logs": _json_loads(row.logs_json, []),
            "success": row.success,
            "incomplete": int(getattr(row, "incomplete", 0) or 0),
            "registered": row.registered,
            "skipped": row.skipped,
            "errors": _json_loads(row.errors_json, []),
            "control": _json_loads(row.control_json, {}),
            "cashier_urls": _json_loads(row.cashier_urls_json, []),
            "error": row.error,
            "created_at": row.created_at,
            "updated_at": row.updated_at,
        }
    )


def _upsert_task_run(snapshot: dict) -> None:
    normalized = _normalize_snapshot(snapshot)
    if not normalized["id"]:
        return
    with Session(engine) as s:
        row = s.get(TaskRunModel, normalized["id"])
        if row is None:
            row = TaskRunModel(
                id=normalized["id"],
                platform=normalized["platform"],
                source=normalized["source"],
                status=normalized["status"],
                total=normalized["total"],
                progress=normalized["progress"],
                success=normalized["success"],
                incomplete=normalized["incomplete"],
                registered=normalized["registered"],
                skipped=normalized["skipped"],
                error=normalized["error"],
                meta_json=_json_dumps(normalized["meta"], {}),
                logs_json=_json_dumps(normalized["logs"], []),
                errors_json=_json_dumps(normalized["errors"], []),
                cashier_urls_json=_json_dumps(normalized["cashier_urls"], []),
                control_json=_json_dumps(normalized["control"], {}),
                created_at=_to_datetime(normalized["created_at"]),
                updated_at=_to_datetime(normalized["updated_at"]),
            )
            s.add(row)
        else:
            row.platform = normalized["platform"]
            row.source = normalized["source"]
            row.status = normalized["status"]
            row.total = normalized["total"]
            row.progress = normalized["progress"]
            row.success = normalized["success"]
            row.incomplete = normalized["incomplete"]
            row.registered = normalized["registered"]
            row.skipped = normalized["skipped"]
            row.error = normalized["error"]
            row.meta_json = _json_dumps(normalized["meta"], {})
            row.logs_json = _json_dumps(normalized["logs"], [])
            row.errors_json = _json_dumps(normalized["errors"], [])
            row.cashier_urls_json = _json_dumps(normalized["cashier_urls"], [])
            row.control_json = _json_dumps(normalized["control"], {})
            if row.created_at is None:
                row.created_at = _to_datetime(normalized["created_at"])
            row.updated_at = _to_datetime(normalized["updated_at"])
            s.add(row)
        s.commit()


def _persist_task_snapshot(task_id: str) -> None:
    if not _task_store.exists(task_id):
        return
    try:
        snapshot = _task_store.snapshot(task_id)
    except Exception:
        return
    _upsert_task_run(snapshot)


def _get_persisted_task(task_id: str) -> Optional[dict]:
    with Session(engine) as s:
        row = s.get(TaskRunModel, task_id)
        if row is None:
            return None
        return _task_run_to_snapshot(row)


def _list_persisted_tasks() -> list[dict]:
    with Session(engine) as s:
        rows = s.exec(select(TaskRunModel)).all()
    snapshots = [_task_run_to_snapshot(row) for row in rows]
    snapshots.sort(
        key=lambda item: (
            {"running": 0, "pending": 1, "done": 2, "failed": 3, "stopped": 4}.get(
                str(item.get("status") or ""),
                9,
            ),
            -_to_epoch_seconds(item.get("created_at")),
        )
    )
    return snapshots


def _finalize_orphan_tasks() -> None:
    with Session(engine) as s:
        rows = s.exec(
            select(TaskRunModel).where(TaskRunModel.status.in_(["pending", "running"]))
        ).all()
        if not rows:
            return
        changed = False
        for row in rows:
            if _task_store.exists(row.id):
                continue
            row.status = "stopped"
            row.error = row.error or "任务因服务重启中断"
            logs = _json_loads(row.logs_json, [])
            tip = "[SYSTEM] 任务因服务重启中断，已自动标记为已停止"
            if tip not in logs:
                ts = datetime.now().strftime("%H:%M:%S")
                logs.append(f"[{ts}] {tip}")
            row.logs_json = _json_dumps(logs, [])
            row.updated_at = _utcnow()
            s.add(row)
            changed = True
        if changed:
            s.commit()
            from core.registry import get
            for row in rows:
                if row.status != "stopped":
                    continue
                try:
                    plugin = get(row.platform)
                except KeyError:
                    continue
                callback = getattr(plugin, "task_interrupted", None)
                if callback:
                    callback(row.id)


def _ensure_task_exists(task_id: str) -> None:
    if _task_store.exists(task_id):
        return
    if _get_persisted_task(task_id) is None:
        raise HTTPException(404, "任务不存在")


def _ensure_task_mutable(task_id: str) -> None:
    _ensure_task_exists(task_id)
    if _task_store.exists(task_id):
        snapshot = _task_store.snapshot(task_id)
    else:
        snapshot = _get_persisted_task(task_id) or {}
    if snapshot.get("status") in {"done", "failed", "stopped"}:
        raise HTTPException(409, "任务已结束，无法再执行控制操作")


def _platform_task_metadata(platform: str, task_id: str) -> dict:
    from core.registry import get
    try:
        callback = getattr(get(platform), "public_task_metadata", None)
    except KeyError:
        callback = None
    return callback(task_id) if callback else {}


def _get_task_snapshot(task_id: str) -> dict:
    _ensure_task_exists(task_id)
    if _task_store.exists(task_id):
        _persist_task_snapshot(task_id)
    snapshot = _get_persisted_task(task_id)
    if snapshot is None and _task_store.exists(task_id):
        snapshot = _normalize_snapshot(_task_store.snapshot(task_id))
    if snapshot is None:
        raise HTTPException(404, "任务不存在")
    public = _public_snapshot(snapshot)
    public.setdefault("meta", {}).update(_platform_task_metadata(snapshot.get("platform"), task_id))
    return public


def _prepare_register_request(req: RegisterTaskRequest) -> RegisterTaskRequest:
    from core.config_store import config_store
    from core.registry import is_platform_enabled

    req_data = req.model_dump()
    req_data["extra"] = deepcopy(req_data.get("extra") or {})
    prepared = RegisterTaskRequest(**req_data)
    # Reader 密钥和私有对象仅由服务端加载；不接受表单覆写或保存到任务资料。
    prepared.extra = {k: v for k, v in prepared.extra.items()
                      if k not in {"_reader_config", "microsoft_reader_api_key", "microsoft_reader_api_key_cipher"}}
    prepared.platform = str(prepared.platform or "").strip().lower()

    if not is_platform_enabled(prepared.platform):
        raise HTTPException(400, f"{prepared.platform} 平台已下线，不再支持注册")

    if prepared.platform == "muse":
        from platforms.muse.registration_engine import validate_profile
        from core.plugin_catalog import list_catalog

        entry = next((item for item in list_catalog() if item["id"] == "muse"), {})
        if "register" not in entry.get("effective_capabilities", []):
            raise HTTPException(400, "Muse 注册能力当前不可用")
        if prepared.executor_type not in ("headed", "headless", "protocol"):
            raise HTTPException(400, "Muse 不支持该执行器")
        if prepared.executor_type == "protocol":
            from platforms.muse.app_registration_engine import protocol_enabled
            if not protocol_enabled():
                raise HTTPException(400, "Muse App 协议开关未开启")
            if prepared.count != 1 or prepared.concurrency != 1 or prepared.register_retry_times != 0:
                raise HTTPException(400, "Muse App 首版仅支持数量1、并发1、重试0")
            mode = prepared.extra.get("muse_otp_mode", "auto")
            if mode not in ("auto", "manual"):
                raise HTTPException(400, "未知接码方式")
            if mode == "manual" and (not prepared.email or "@" not in prepared.email):
                raise HTTPException(400, "人工接码需要指定邮箱")
            from platforms.muse.app_transport import validate_transport
            try:
                # 仅校验现有适配器；使用模块转发不代表服务端免核验。
                validate_transport(prepared.extra.get("muse_transport", "tigon"))
            except ValueError as exc:
                raise HTTPException(400, str(exc)) from None
        # 用户资料与网络出口独立；在创建任务或领取邮箱前严格校验。
        from platforms.muse.registration_options import parse_bool, requested_region, execution_origin
        muse_extra = prepared.extra
        muse_extra.setdefault("muse_activate", True)
        muse_extra.setdefault("muse_set_assistant_name", True)
        muse_extra.setdefault("muse_auto_terms", True)
        muse_extra.setdefault("muse_auto_profile", False)
        muse_extra.setdefault("muse_send_region", False)
        try:
            if prepared.executor_type == 'protocol':
                from platforms.muse.module_endpoint import resolve_task_endpoint
                execution_origin(muse_extra)
                muse_extra['muse_module_url'] = resolve_task_endpoint(muse_extra)
            for key in ("muse_activate", "muse_set_assistant_name", "muse_auto_terms",
                        "muse_auto_profile", "muse_send_region", "muse_skip_device_exit_probe",
                        "muse_attest_software",
                        "muse_debug_raw_capture",
                        "muse_attest_force"):
                if key in muse_extra:
                    muse_extra[key] = parse_bool(muse_extra[key], name=key)
            requested_region(muse_extra)
            if muse_extra["muse_auto_profile"]:
                raise ValueError("Muse注册需要明确提供姓名和生日，不能自动生成资料")
            validate_profile(muse_extra)
        except (ValueError, NonRetryableRegisterError) as exc:
            raise HTTPException(400, str(exc)) from None
        prepared.extra = muse_extra

    mail_provider = prepared.extra.get("mail_provider") or config_store.get(
        "mail_provider", ""
    )
    if mail_provider == "luckmail":
        prepared.extra["luckmail_project_code"] = LUCKMAIL_PROJECT_CODES.get(
            prepared.platform, prepared.platform
        )

    specified_email = str(prepared.email or "").strip()
    if prepared.platform == "muse" and specified_email and not (
        prepared.executor_type == "protocol" and prepared.extra.get("muse_otp_mode") == "manual"
    ):
        from core.base_mailbox import mailbox_provider_supports_fixed_address

        if not mailbox_provider_supports_fixed_address(mail_provider):
            raise HTTPException(
                400,
                "当前邮箱服务不支持指定已有地址，请留空由任务自动分配，未创建新邮箱",
            )

    return prepared


def _create_task_record(
    task_id: str, req: RegisterTaskRequest, source: str, meta: dict | None = None
):
    _task_store.create(
        task_id,
        platform=req.platform,
        total=req.count,
        source=source,
        meta=meta,
    )
    _persist_task_snapshot(task_id)


def enqueue_register_task(
    req: RegisterTaskRequest,
    *,
    background_tasks: BackgroundTasks | None = None,
    source: str = "manual",
    meta: dict | None = None,
) -> str:
    prepared = _prepare_register_request(req)
    task_id = f"task_{int(time.time() * 1000)}_{secrets.token_hex(3)}"
    _create_task_record(task_id, prepared, source, meta)
    if background_tasks is None:
        thread = threading.Thread(
            target=_run_register, args=(task_id, prepared), daemon=True
        )
        thread.start()
    else:
        background_tasks.add_task(_run_register, task_id, prepared)
    return task_id


def has_active_register_task(
    *, platform: str | None = None, source: str | None = None
) -> bool:
    return _task_store.has_active(platform=platform, source=source)


_LOG_PRINT_LOCK = threading.Lock()


def _log(task_id: str, msg: str):
    """向任务追加一条日志"""
    ts = time.strftime("%H:%M:%S")
    entry = f"[{ts}] {msg}"
    _task_store.append_log(task_id, entry)
    _persist_task_snapshot(task_id)
    # 控制台在中文 Windows 上是 GBK，遇到外文地名（如 Ōgi）会让 print 抛
    # UnicodeEncodeError 并把整条任务流程打断；这里只影响控制台输出，不能中断业务。
    # 加锁是为了多线程并发时每一行日志保持完整、不互相穿插。
    with _LOG_PRINT_LOCK:
        try:
            print(entry)
        except UnicodeEncodeError:
            try:
                print(entry.encode("utf-8", "replace").decode("utf-8", "replace"))
            except Exception:
                pass
        except Exception:
            # 输出流被关闭或重定向失败时同样不能中断任务。
            pass


def _save_task_log(
    platform: str, email: str, status: str, error: str = "", detail: dict = None
):
    """Write a TaskLog record to the database (fire-and-forget, non-blocking)."""
    def _write():
        with Session(engine) as s:
            log = TaskLog(
                platform=platform,
                email=email,
                status=status,
                error=error,
                detail_json=json.dumps(detail or {}, ensure_ascii=False),
            )
            s.add(log)
            s.commit()
    threading.Thread(target=_write, daemon=True).start()


def _auto_upload_integrations(task_id: str, account):
    """注册成功后自动导入外部系统（后台线程，不阻塞注册流程）。"""
    def _run():
        try:
            from services.external_sync import sync_account

            for result in sync_account(account):
                name = result.get("name", "Auto Upload")
                ok = bool(result.get("ok"))
                msg = result.get("msg", "")
                _log(task_id, f"  [{name}] {'[OK] ' + msg if ok else '[FAIL] ' + msg}")
        except Exception as e:
            _log(task_id, f"  [Auto Upload] 自动导入异常: {e}")
    threading.Thread(target=_run, daemon=True).start()






def _log_task_exit_probe(task_id: str, prepared: dict) -> None:
    """Record the task-start request through the snapshot exit. Never log the connection."""
    if not prepared.get("use_shifter"):
        return
    safe = prepared.get("safe") or {}
    proxy_loc = " / ".join(
        part for part in (
            safe.get("proxy_country") or safe.get("proxy_country_name"),
            safe.get("proxy_region"),
            safe.get("proxy_city"),
        )
        if part
    ) or "未知地区"
    direct_loc = " / ".join(
        part for part in (
            safe.get("direct_country") or safe.get("direct_country_name"),
            safe.get("direct_region"),
            safe.get("direct_city"),
        )
        if part
    ) or "未知地区"
    proxy_ip = safe.get("proxy_ip") or "未知"
    direct_ip = safe.get("direct_ip") or "未知"
    _log(
        task_id,
        "任务经快照中的 Shifter 出口请求测试端点，观测到 "
        + f"{proxy_ip}，{proxy_loc}；直连对照 {direct_ip}，{direct_loc}",
    )
    if safe.get("exit_confirmed"):
        _log(task_id, "两边 IP 不同，可确认为 Shifter 出口（以当次直连对照为准，不能只看地区）")
    else:
        _log(task_id, "无法确认为 Shifter 出口：出口与当次直连对照相同或对照未完成")


def _apply_task_exit_snapshot(task_id: str) -> dict:
    """Read the saved task exit at the start of this run and persist a safe snapshot."""
    from core import shifter as _shifter

    prepared = _shifter.prepare_task_exit()
    _task_store.update_meta(task_id, {"registration_task_exit": prepared["safe"]})
    _persist_task_snapshot(task_id)
    _log(
        task_id,
        "任务出口快照："
        + _shifter.task_exit_label(prepared["provider"])
        + "（本次运行中途更改不影响）",
    )
    return prepared


def _run_register(task_id: str, req: RegisterTaskRequest):
    from core.registry import get
    from core.base_platform import RegisterConfig
    from core.db import save_account
    from core.base_mailbox import create_mailbox
    from core.proxy_utils import normalize_proxy_url

    control = _task_store.control_for(task_id)
    _task_store.mark_running(task_id)
    _persist_task_snapshot(task_id)
    success = 0
    incomplete = 0
    skipped = 0
    errors = []
    start_gate_lock = threading.Lock()
    next_start_time = time.time()

    def _sleep_with_control(
        wait_seconds: float,
        *,
        attempt_id: int | None = None,
    ) -> None:
        remaining = max(float(wait_seconds or 0), 0.0)
        while remaining > 0:
            control.checkpoint(attempt_id=attempt_id)
            chunk = min(0.25, remaining)
            time.sleep(chunk)
            remaining -= chunk

    preflight_stage = "registration_preflight"
    try:
        PlatformCls = get(req.platform)
        preflight = getattr(PlatformCls, "registration_preflight", None)
        if callable(preflight):
            preflight(req.executor_type)
        preflight_stage = ""
        # 批量预取代理（无固定代理时），减少每线程单独查 DB
        from core.proxy_pool import proxy_pool as _proxy_pool
        from core import shifter as _shifter

        prepared_exit = _apply_task_exit_snapshot(task_id)
        _use_shifter_exit = bool(prepared_exit["use_shifter"])
        _shifter_base_proxy_url = prepared_exit.get("proxy_url")
        _shifter_proxy_url = _shifter_base_proxy_url
        _attempt_sid_lock = threading.Lock()
        _used_attempt_sids: set[str] = set()
        _last_observed_exit_ip = str((prepared_exit.get("safe") or {}).get("proxy_ip") or "") or None
        if prepared_exit["provider"] == _shifter.PROVIDER_SHIFTER and not prepared_exit["ok"]:
            reason = str(prepared_exit["safe"].get("reason") or "Shifter 任务出口不可用")
            _log(task_id, f"[FAIL] Shifter 任务出口不可用，任务失败：{reason}")
            _task_store.finish(
                task_id,
                status="failed",
                success=success,
                incomplete=incomplete,
                registered=0,
                skipped=skipped,
                errors=errors,
                error=reason,
            )
            _persist_task_snapshot(task_id)
            _task_store.cleanup()
            return
        if _use_shifter_exit and req.proxy:
            _log(task_id, "已忽略任务表单中的代理覆盖，仍使用 Shifter 出口")
        if _use_shifter_exit:
            _log(task_id, "已确认 Shifter 出口可用；本次运行使用 Shifter 连接，不计入手动代理池")
            _log_task_exit_probe(task_id, prepared_exit)
        else:
            _log(task_id, "任务出口为手动代理，沿用现有已启用代理池")

        _prefetched_proxies: list[str] = []
        _prefetch_lock = threading.Lock()
        if not _use_shifter_exit and not req.proxy and req.count > 1:
            with Session(engine) as _s:
                from core.db import ProxyModel
                from sqlmodel import select as _sel
                _active = _s.exec(
                    _sel(ProxyModel).where(ProxyModel.is_active == True)
                ).all()
                _prefetched_proxies = [p.url for p in _active if p.url]

        def _get_proxy() -> Optional[str]:
            if _use_shifter_exit:
                return _shifter_proxy_url
            if req.proxy:
                return req.proxy
            if _prefetched_proxies:
                with _prefetch_lock:
                    if _prefetched_proxies:
                        import random
                        return random.choice(_prefetched_proxies)
            return _proxy_pool.get_next()

        # 预先计算 merged_extra，所有线程共享只读副本，避免每线程重复调用 config_store
        from core.config_store import config_store as _cs
        _base_extra = _cs.get_all().copy()
        _base_extra.update(
            {k: v for k, v in req.extra.items() if v is not None and v != ""}
        )

        # 私有配置只在运行内存持有，不进入 req.extra 或公开任务快照。
        _reader_config = None
        if _base_extra.get("mail_provider") == "microsoft_reader" and not (
            req.platform == "muse" and req.executor_type == "protocol" and _base_extra.get("muse_otp_mode") == "manual"
        ):
            from services.mail_reader.config import load_config
            _reader_config = load_config()
        _base_extra = {k: v for k, v in _base_extra.items() if not k.startswith("microsoft_reader_")}

        def _build_mailbox(proxy: Optional[str]):
            if req.platform == "muse" and req.executor_type == "protocol" and _base_extra.get("muse_otp_mode") == "manual":
                return None
            return create_mailbox(
                provider=_base_extra.get("mail_provider", "luckmail"),
                extra={**_base_extra, "_reader_config": _reader_config},
                proxy=proxy,
            )

        retry_times = normalize_register_retry_times(req.register_retry_times)
        total_rounds = 1 + retry_times
        if total_rounds > 1:
            _log(
                task_id,
                f"失败重试轮数 {retry_times}：每个账号失败后最多重开 {retry_times} 轮，"
                f"连同首轮共 {total_rounds} 轮（每轮都是全新的代理/邮箱/号码/会话）",
            )

        def _is_dead_end(result: AttemptResult) -> bool:
            return result.outcome == AttemptOutcome.FAILED and not result.retryable

        def _do_one(i: int):
            """一个序号的完整交付：失败就整流程重开一轮，直到轮次用尽。

            重开的是整条链（新代理、新邮箱/号码、新会话），不是接码层的换号 ——
            半路建出来的号已经被占了，拿它死磕只会一直撞同一堵墙。
            """
            result = _do_one_round(i, 1, total_rounds)
            dead_end_rounds = 1 if _is_dead_end(result) else 0
            for round_no in range(2, total_rounds + 1):
                if not result.retryable and (
                    req.platform == "muse"
                    or result.result_code in {
                        "proxy_ttl_expired",
                        "local_post_success",
                        "local_persist_failed",
                        "account_persist",
                        "completion_result_unknown",
                    }
                ):
                    break
                if result.outcome != AttemptOutcome.FAILED:
                    break
                if control.is_stop_requested():
                    break
                if dead_end_rounds >= MAX_DEAD_END_ROUNDS:
                    _log(
                        task_id,
                        f"[RETRY] 第 {i + 1} 个账号连续 {dead_end_rounds} 轮都栽在"
                        f"「重开也是同样结局」的失败上，剩下 "
                        f"{total_rounds - round_no + 1} 轮不再重开"
                        f"（再开只会多几个没人认领的号）: {result.message}",
                    )
                    break
                _log(
                    task_id,
                    f"[RETRY] 第 {i + 1} 个账号第 {round_no - 1}/{total_rounds} 轮失败，"
                    f"开始第 {round_no}/{total_rounds} 轮重试（全新会话）: {result.message}",
                )
                result = _do_one_round(i, round_no, total_rounds)
                dead_end_rounds = dead_end_rounds + 1 if _is_dead_end(result) else 0
            if result.outcome == AttemptOutcome.FAILED:
                # 注册记录按"一个序号一条结果"记，所以只有跑完所有轮次才落一条
                # failed；否则重试成功了还会在统计里留下一条失败
                _save_task_log(
                    req.platform,
                    result.email,
                    "failed",
                    error=result.message,
                    detail={
                        **(result.detail or {}),
                        "task_id": task_id,
                        "result_code": result.result_code,
                        "http_status": result.http_status,
                        "stage": (result.detail or {}).get("stage") or "",
                        "official_result": (result.detail or {}).get("official_result") or "",
                    },
                )
            return result

        def _do_one_round(i: int, round_no: int, rounds: int):
            nonlocal next_start_time, _last_observed_exit_ip
            _proxy = None
            current_email = req.email or ""
            attempt_id: int | None = None
            _platform = None
            round_suffix = f"（第 {round_no}/{rounds} 轮）" if rounds > 1 else ""
            try:
                control.checkpoint()
                attempt_id = control.start_attempt()
                control.checkpoint(attempt_id=attempt_id)
                _proxy = normalize_proxy_url(_get_proxy())
                if req.register_delay_seconds > 0:
                    with start_gate_lock:
                        control.checkpoint(attempt_id=attempt_id)
                        now = time.time()
                        wait_seconds = max(0.0, next_start_time - now)
                        if wait_seconds > 0:
                            _log(
                                task_id,
                                f"第 {i + 1} 个账号启动前延迟 {wait_seconds:g} 秒",
                            )
                            _sleep_with_control(
                                wait_seconds,
                                attempt_id=attempt_id,
                            )
                        next_start_time = time.time() + req.register_delay_seconds
                control.checkpoint(attempt_id=attempt_id)
                _round_deadline = None
                _round_exit = None

                if _use_shifter_exit:
                    if not _shifter_base_proxy_url:
                        raise NonRetryableRegisterError("Shifter 基础连接快照缺失，未回退直连")
                    with _attempt_sid_lock:
                        used = set(_used_attempt_sids)
                        last_ip = _last_observed_exit_ip
                    derived = _shifter.prepare_attempt_exit(
                        _shifter_base_proxy_url,
                        last_observed_ip=None if req.platform == "muse" and req.executor_type == "protocol" else last_ip,
                        used_sids=used,
                        probe=True,
                        clock=_ttl_clock,
                    )
                    with _attempt_sid_lock:
                        _used_attempt_sids.update(derived.get("used_sids") or [])
                        if derived.get("sid"):
                            _used_attempt_sids.add(derived["sid"])
                    if not derived.get("ok") or not derived.get("proxy_url"):
                        reason = str(derived.get("reason") or "派生 Shifter 会话失败")
                        raise NonRetryableRegisterError(
                            f"{reason}，未回退直连，未中途更换会话继续"
                        )
                    _proxy = derived["proxy_url"]
                    _round_exit = {"ip": derived.get("ip"), "country": derived.get("country"),
                                   "checked_at": derived.get("checked_at"), "source": "shifter_attempt_probe"}
                    # 复用准备阶段在首次探测前计算的期限，不在探测返回后重新起算。
                    if derived.get("proxy_deadline") is not None:
                        _round_deadline = derived["proxy_deadline"]
                    else:
                        _round_deadline = _deadline_from_ttl(derived.get("ttl"), _ttl_clock)
                    _ensure_round_deadline(_round_deadline, _ttl_clock)
                    with _attempt_sid_lock:
                        if derived.get("ip"):
                            _last_observed_exit_ip = derived["ip"]
                    safe = derived.get("safe") or {}
                    if safe.get("reason") == "未确认换新" or derived.get("reason") == "未确认换新":
                        _log(task_id, "本轮派生出口与上次已观测 IP 相同，未确认换新")
                    elif safe.get("reallocated"):
                        _log(task_id, "本轮已有界重新分配会话并完成出口探测")
                    else:
                        _log(task_id, "本轮已派生独立 Shifter 会话并完成出口探测")

                if req.platform == "muse" and req.executor_type == "protocol":
                    if _round_exit is None:
                        if not _proxy:
                            raise NonRetryableRegisterError("Muse App 未配置代理，未回退直连")
                        check = _shifter.check_connectivity(persist=False, proxy_url=_proxy)
                        if check.get("status") != _shifter.STATUS_OK:
                            raise NonRetryableRegisterError("本轮代理出口探测失败，未发码")
                        _round_exit = {"ip": check.get("ip"), "country": check.get("country"),
                                       "checked_at": check.get("checked_at"), "source": "manual_proxy_probe"}
                    from platforms.muse.app_registration_engine import registration_region
                    country = registration_region(_round_exit)
                    _task_store.update_meta(task_id, {"registration_attempt_exit": _round_exit})
                    _log(task_id, f"本轮出口探测：{_round_exit['ip']} / {country}；仅用于发码region，最终开户省略region")

                merged_extra = _base_extra

                _config = RegisterConfig(
                    executor_type=req.executor_type,
                    captcha_solver=req.captcha_solver,
                    proxy=_proxy,
                    extra=merged_extra,
                )
                _ensure_round_deadline(_round_deadline, _ttl_clock)
                _mailbox = _build_mailbox(_proxy)
                _platform = PlatformCls(config=_config, mailbox=_mailbox)
                _platform._task_id = task_id
                _platform._registration_exit = _round_exit
                if req.platform == "muse" and req.executor_type == "protocol":
                    # 原轮代理快照；只读尾部观测，不派生sid，不回写管理页配置。
                    _platform._registration_exit_observer = lambda proxy_snapshot=_proxy: _shifter.check_connectivity(
                        persist=False, proxy_url=proxy_snapshot, compare_direct=False)
                    _platform._registration_exit_probe_budget = _shifter.CHECK_TIMEOUT_SECONDS + 1
                _platform._task_attempt_token = attempt_id
                _platform._log_fn = lambda msg: _log(task_id, msg)
                _platform.bind_task_control(control)
                _bind_proxy_deadline((_platform, getattr(_platform, "mailbox", None)), _round_deadline, _ttl_clock)
                if getattr(_platform, "mailbox", None) is not None:
                    _platform.mailbox._task_attempt_token = attempt_id
                    _platform.mailbox._log_fn = _platform._log_fn
                _task_store.set_progress(task_id, f"{i + 1}/{req.count}")
                _persist_task_snapshot(task_id)
                _log(task_id, f"开始注册第 {i + 1}/{req.count} 个账号{round_suffix}")
                if _proxy:
                    if _use_shifter_exit:
                        _log(task_id, "使用 Shifter 出口")
                    else:
                        from core.proxy_utils import redact_proxy_url
                        _log(task_id, f"使用代理: {redact_proxy_url(_proxy)}")
                _ensure_round_deadline(_round_deadline, _ttl_clock)
                account = _platform.register(
                    email=req.email or None,
                    password=req.password,
                )
                current_email = (
                    account.email
                    or getattr(_platform, "_last_attempt_email", "")
                    or current_email
                )
                # 手机号注册且没绑上邮箱时，account.email 存的是号码，没有域名可校验
                if (
                    str(merged_extra.get("mail_provider", "")).strip() == "cfworker"
                    and "@" in (account.email or "")
                ):
                    from core.email_domain_policy import validate_email_domain_policy

                    validate_email_domain_policy(
                        account.email,
                        {
                            "email_domain_rule_enabled": merged_extra.get(
                                "email_domain_rule_enabled", "0"
                            ),
                            "email_domain_level_count": merged_extra.get(
                                "email_domain_level_count", "2"
                            ),
                        },
                    )
                if isinstance(account.extra, dict):
                    mail_provider = merged_extra.get("mail_provider", "")
                    if mail_provider:
                        account.extra.setdefault("mail_provider", mail_provider)
                    if mail_provider == "microsoft_reader" and _reader_config is not None:
                        reader_account = getattr(_mailbox, "last_account", None)
                        if reader_account:
                            account.extra.update(mailbox_pool_account_id=reader_account.account_id, mailbox_pool_kind="microsoft_oauth",
                                                 microsoft_reader_config_revision=_reader_config.revision)
                    if mail_provider == "luckmail" and req.platform == "chatgpt":
                        mailbox_token = getattr(_mailbox, "_token", "") or ""
                        if mailbox_token:
                            account.extra.setdefault("mailbox_token", mailbox_token)
                        if merged_extra.get("luckmail_project_code"):
                            account.extra.setdefault(
                                "luckmail_project_code",
                                merged_extra.get("luckmail_project_code"),
                            )
                        if merged_extra.get("luckmail_email_type"):
                            account.extra.setdefault(
                                "luckmail_email_type",
                                merged_extra.get("luckmail_email_type"),
                            )
                        if merged_extra.get("luckmail_domain"):
                            account.extra.setdefault(
                                "luckmail_domain", merged_extra.get("luckmail_domain")
                            )
                        if merged_extra.get("luckmail_base_url"):
                            account.extra.setdefault(
                                "luckmail_base_url",
                                merged_extra.get("luckmail_base_url"),
                            )
                saved_account, persist_exc = _save_account_with_retry(account)
                if saved_account is None:
                    try:
                        store_recoverable_register_result(task_id, account)
                        recovered = True
                    except Exception:
                        recovered = False
                    fail_msg = (
                        f"官网流程已完成，但本地保存失败：{type(persist_exc).__name__}"
                        + ("，已保留可恢复结果" if recovered else "")
                    )
                    if _use_shifter_exit:
                        fail_msg = _shifter.redact_text(
                            fail_msg,
                            _shifter.get_api_token(),
                            proxy_url=_proxy or _shifter_base_proxy_url or "",
                        )
                    _log(task_id, f"[FAIL] {fail_msg}")
                    official = getattr(getattr(account, "status", None), "value", "") or ""
                    return AttemptResult.failed(
                        fail_msg,
                        retryable=False,
                        email=current_email,
                        result_code="local_persist_failed",
                        detail={
                            "task_id": task_id,
                            "stage": "account_persist",
                            "muse_result": (account.extra or {}).get("muse_result"),
                            "official_result": official,
                            "recoverable": recovered,
                        },
                    )
                if _proxy and not _use_shifter_exit:
                    _proxy_pool.report_success(_proxy)
                # 用户 2026-12-08 定义：只有开通 VM 才算成功；年龄核验、白名单、仅建号都不算。
                _muse_now = (account.extra or {}).get("muse_result") or {}
                _access_now = _muse_now.get("access") or {}
                _vm_state = _access_now.get("vm")
                _vm_ok = (_vm_state == "provisioned" or _access_now.get("has_provisioned_vm") is True)
                if req.platform == "muse" and req.executor_type == "protocol" and not _vm_ok:
                    _account_state = getattr(account.status, "value", str(account.status))
                    _log(task_id, f"[未完成] 账号已创建但未开通VM: {account.email} 状态={_account_state} vm={_vm_state}")
                    _save_task_log(req.platform, account.email, "incomplete", detail={
                        "task_id": task_id, "account_status": _account_state,
                        "vm_state": _vm_state, "result_code": _muse_now.get("result_code"),
                        "muse_result": _muse_now})
                    return AttemptResult.incomplete(
                        f"账号已创建但未开通VM（{_account_state}）", email=current_email,
                        result_code="vm_not_provisioned",
                        detail={"task_id": task_id, "stage": "account_persist",
                                "account_status": _account_state, "vm_state": _vm_state,
                                "muse_result": _muse_now})
                _log(task_id, f"[OK] 注册成功: {account.email}（已开通VM）")
                _save_task_log(req.platform, account.email, "success", detail={
                    "task_id": task_id,
                    "account_status": account.status.value,
                    "muse_result": (account.extra or {}).get("muse_result"),
                })
                if not (req.platform == "muse" and req.executor_type == "protocol"):
                    _auto_upload_integrations(task_id, saved_account or account)
                cashier_url = (account.extra or {}).get("cashier_url", "")
                if cashier_url:
                    _log(task_id, f"  [升级链接] {cashier_url}")
                    _task_store.add_cashier_url(task_id, cashier_url)
                    _persist_task_snapshot(task_id)
                return AttemptResult.success()
            except SkipCurrentAttemptRequested as e:
                current_email = getattr(_platform, "_last_attempt_email", "") or current_email
                _log(task_id, f"[SKIP] 已跳过当前账号: {e}")
                _save_task_log(
                    req.platform,
                    current_email,
                    "skipped",
                    error=str(e),
                    detail={"task_id": task_id, "stage": getattr(_platform, "_last_failure_stage", "") or "",
                            "muse_result": getattr(_platform, "_muse_result", None)},
                )
                return AttemptResult.skipped(str(e))
            except StopTaskRequested as e:
                current_email = getattr(_platform, "_last_attempt_email", "") or current_email
                _log(task_id, f"[STOP] {e}")
                _save_task_log(
                    req.platform,
                    current_email,
                    "stopped",
                    error=str(e),
                    detail={"task_id": task_id, "stage": getattr(_platform, "_last_failure_stage", "") or "",
                            "muse_result": getattr(_platform, "_muse_result", None)},
                )
                return AttemptResult.stopped(str(e))
            except LocalPostSuccessError as e:
                recovered = getattr(e, "account", None)
                current_email = (
                    getattr(recovered, "email", "")
                    or getattr(_platform, "_last_attempt_email", "")
                    or current_email
                )
                fail_msg = str(e)
                if _use_shifter_exit:
                    fail_msg = _shifter.redact_text(
                        fail_msg,
                        _shifter.get_api_token(),
                        proxy_url=_proxy or _shifter_base_proxy_url or "",
                    )
                stored = False
                if recovered is not None:
                    saved, persist_exc = _save_account_with_retry(recovered)
                    if saved is None:
                        try:
                            store_recoverable_register_result(task_id, recovered)
                            stored = True
                        except Exception:
                            stored = False
                        _log(
                            task_id,
                            f"[FAIL] 可恢复结果再次保存失败：{type(persist_exc).__name__}"
                            + ("，已保留可恢复结果" if stored else ""),
                        )
                official = ""
                if recovered is not None:
                    official = getattr(getattr(recovered, "status", None), "value", "") or ""
                _log(task_id, f"[FAIL] {fail_msg}")
                interruption = (getattr(e, "detail", None) or {}).get("execution")
                if interruption in {"stopped", "skipped"}:
                    _save_task_log(req.platform, current_email, interruption, error=fail_msg, detail={
                        "task_id": task_id, "muse_result": (getattr(recovered, "extra", None) or {}).get("muse_result"),
                    })
                    return AttemptResult.stopped(fail_msg) if interruption == "stopped" else AttemptResult.skipped(fail_msg)
                return AttemptResult.failed(
                    fail_msg,
                    retryable=False,
                    email=current_email,
                    result_code="local_post_success",
                    detail={
                        "task_id": task_id,
                        "stage": getattr(e, "stage", "") or "local_post_success",
                        "official_result": official or "unknown",
                        "muse_result": (getattr(recovered, "extra", None) or {}).get("muse_result") or getattr(_platform, "_muse_result", None),
                        "recoverable": stored,
                    },
                )
            except OfficialResultUnknownError as e:
                current_email = (
                    getattr(e, "email", "")
                    or getattr(_platform, "_last_attempt_email", "")
                    or current_email
                )
                fail_msg = str(e)
                if _use_shifter_exit:
                    fail_msg = _shifter.redact_text(
                        fail_msg,
                        _shifter.get_api_token(),
                        proxy_url=_proxy or _shifter_base_proxy_url or "",
                    )
                _log(task_id, f"[FAIL] {fail_msg}")
                return AttemptResult.failed(
                    fail_msg,
                    retryable=False,
                    email=current_email,
                    result_code="completion_result_unknown",
                    detail={
                        "muse_result": getattr(_platform, "_muse_result", None),
                        "task_id": task_id,
                        "stage": getattr(e, "stage", "") or getattr(_platform, "_last_failure_stage", "") or "",
                        "official_result": "unknown",
                    },
                )
            except ProxySessionExpiredError as e:
                current_email = getattr(_platform, "_last_attempt_email", "") or current_email
                fail_msg = str(e)
                if _use_shifter_exit:
                    fail_msg = _shifter.redact_text(
                        fail_msg,
                        _shifter.get_api_token(),
                        proxy_url=_proxy or _shifter_base_proxy_url or "",
                    )
                _log(task_id, f"[FAIL] {fail_msg}")
                return AttemptResult.failed(
                    fail_msg,
                    retryable=False,
                    email=current_email,
                    result_code="proxy_ttl_expired",
                    detail={
                        "task_id": task_id,
                        "stage": getattr(_platform, "_last_failure_stage", "") or "",
                        "muse_result": getattr(_platform, "_muse_result", None),
                    },
                )
            except Exception as e:
                current_email = getattr(_platform, "_last_attempt_email", "") or current_email
                fail_msg = str(e)
                if _use_shifter_exit:
                    fail_msg = _shifter.redact_text(
                        fail_msg,
                        _shifter.get_api_token(),
                        proxy_url=_proxy or _shifter_base_proxy_url or "",
                    )
                if _proxy and not _use_shifter_exit:
                    _proxy_pool.report_fail(_proxy)
                _log(task_id, f"[FAIL] 注册失败{round_suffix}: {fail_msg}")
                return AttemptResult.failed(
                    fail_msg,
                    retryable=False if req.platform == "muse" and req.executor_type == "protocol" else not isinstance(e, NonRetryableRegisterError),
                    email=current_email,
                    result_code=getattr(e, "result_code", ""),
                    http_status=getattr(e, "status", None),
                    detail={
                        "muse_result": getattr(_platform, "_muse_result", None),
                        "task_id": task_id,
                        "stage": getattr(_platform, "_last_failure_stage", "") or "",
                    },
                )
            finally:
                control.finish_attempt(attempt_id)

        from concurrent.futures import CancelledError, ThreadPoolExecutor, as_completed

        max_workers = min(req.concurrency, req.count)
        stopped = False
        with ThreadPoolExecutor(max_workers=max_workers) as pool:
            futures = [pool.submit(_do_one, i) for i in range(req.count)]
            for f in as_completed(futures):
                try:
                    result = f.result()
                except CancelledError:
                    continue
                except Exception as e:
                    _log(task_id, f"[ERROR] 任务线程异常: {e}")
                    errors.append(str(e))
                    continue
                if result.outcome == AttemptOutcome.SUCCESS:
                    success += 1
                elif result.outcome == AttemptOutcome.INCOMPLETE:
                    incomplete += 1
                elif result.outcome == AttemptOutcome.SKIPPED:
                    skipped += 1
                elif result.outcome == AttemptOutcome.STOPPED:
                    stopped = True
                else:
                    errors.append(result.message)
                _task_store.update_counters(
                    task_id,
                    success=success,
                    incomplete=incomplete,
                    registered=success + incomplete + skipped + len(errors),
                )
                _persist_task_snapshot(task_id)
                if stopped or control.is_stop_requested():
                    stopped = True
                    for pending in futures:
                        if pending is not f:
                            pending.cancel()
    except Exception as e:
        _log(task_id, f"致命错误: {e}")
        if preflight_stage:
            _save_task_log(req.platform, req.email or "", "failed", error=str(e),
                           detail={"task_id": task_id, "stage": preflight_stage})
        _task_store.finish(
            task_id,
            status="failed",
            success=success,
            incomplete=incomplete,
            registered=success + incomplete + skipped + len(errors),
            skipped=skipped,
            errors=errors,
            error=str(e),
        )
        _persist_task_snapshot(task_id)
        _task_store.cleanup()
        return

    final_status = "stopped" if control.is_stop_requested() or stopped else "done"
    if final_status == "stopped":
        summary = (
            f"任务已停止: 成功(已开VM) {success} 个, 未完成 {incomplete} 个, 跳过 {skipped} 个, 失败 {len(errors)} 个"
        )
    else:
        summary = f"完成: 成功(已开VM) {success} 个, 未完成 {incomplete} 个, 跳过 {skipped} 个, 失败 {len(errors)} 个"
    _log(task_id, summary)
    _task_store.finish(
        task_id,
        status=final_status,
        success=success,
        incomplete=incomplete,
        registered=success + incomplete + skipped + len(errors),
        skipped=skipped,
        errors=errors,
    )
    _persist_task_snapshot(task_id)
    _task_store.cleanup()


def _load_account_fields(account_id: int) -> Optional[dict]:
    """把一行账号读成纯数据。

    后面那几十秒网络请求期间不能占着数据库连接不放：连接池就那么几条，攥在手里
    会把面板其它请求一起拖住。
    """
    from core.db import AccountModel

    with Session(engine) as s:
        account = s.get(AccountModel, account_id)
        if account is None or account.platform != "chatgpt":
            return None
        return {
            "email": account.email,
            "password": account.password,
            "extra": account.get_extra(),
            "token": account.token,
        }


def _run_account_batch_task(
    task_id: str,
    account_ids: list[int],
    *,
    label: str,
    concurrency: int = 1,
    delay_seconds: float = 0,
    proxy: Optional[str] = None,
    handle_account: Callable[..., AttemptResult],
) -> None:
    """「逐个号跑一遍」这类后台任务的调度骨架（补 RT、绑 2FA 都走这里）。

    排队限速、可停可跳、计数收尾这些每个批量任务都一样，只有每个号具体做什么
    不同 —— 那部分由 ``handle_account`` 提供，进度和日志复用注册任务那套。
    """
    from core.proxy_pool import proxy_pool
    from core.proxy_utils import normalize_proxy_url

    control = _task_store.control_for(task_id)
    _task_store.mark_running(task_id)
    _persist_task_snapshot(task_id)

    total = len(account_ids)
    success = 0
    incomplete = 0
    skipped = 0
    errors: list[str] = []
    stopped = False
    start_gate = threading.Lock()
    next_start_time = time.time()

    def _resolve_proxy() -> Optional[str]:
        if proxy:
            return normalize_proxy_url(proxy)
        return normalize_proxy_url(proxy_pool.get_next())

    def _wait_turn(attempt_id: int | None) -> None:
        nonlocal next_start_time
        if delay_seconds <= 0:
            return
        with start_gate:
            control.checkpoint(attempt_id=attempt_id)
            remaining = max(0.0, next_start_time - time.time())
            while remaining > 0:
                control.checkpoint(attempt_id=attempt_id)
                chunk = min(0.25, remaining)
                time.sleep(chunk)
                remaining -= chunk
            next_start_time = time.time() + delay_seconds

    def _do_one(index: int, account_id: int) -> AttemptResult:
        attempt_id: int | None = None
        try:
            control.checkpoint()
            attempt_id = control.start_attempt()
            _wait_turn(attempt_id)
            control.checkpoint(attempt_id=attempt_id)

            account_proxy = _resolve_proxy()
            fields = _load_account_fields(account_id)
            if fields is None:
                _log(task_id, f"[SKIP] 账号 #{account_id} 不存在")
                return AttemptResult.skipped("账号不存在")

            _task_store.set_progress(task_id, f"{index + 1}/{total}")
            _log(task_id, f"开始{label} {index + 1}/{total}: {fields['email']}")
            if account_proxy:
                _log(task_id, f"使用代理: {account_proxy}")

            result = handle_account(
                account_id=account_id,
                fields=fields,
                proxy=account_proxy,
                control=control,
                attempt_id=attempt_id,
            )
            if account_proxy:
                if result.outcome == AttemptOutcome.FAILED:
                    proxy_pool.report_fail(account_proxy)
                elif result.outcome == AttemptOutcome.SUCCESS:
                    proxy_pool.report_success(account_proxy)
            return result
        except SkipCurrentAttemptRequested as e:
            _log(task_id, f"[SKIP] 已跳过当前账号: {e}")
            return AttemptResult.skipped(str(e))
        except StopTaskRequested as e:
            _log(task_id, f"[STOP] {e}")
            return AttemptResult.stopped(str(e))
        except Exception as e:
            _log(task_id, f"[FAIL] 账号 #{account_id} {label}异常: {e}")
            return AttemptResult.failed(str(e))
        finally:
            control.finish_attempt(attempt_id)

    try:
        from concurrent.futures import CancelledError, ThreadPoolExecutor, as_completed

        max_workers = max(1, min(int(concurrency or 1), max(total, 1)))
        with ThreadPoolExecutor(max_workers=max_workers) as pool:
            futures = [
                pool.submit(_do_one, index, account_id)
                for index, account_id in enumerate(account_ids)
            ]
            for f in as_completed(futures):
                try:
                    result = f.result()
                except CancelledError:
                    continue
                except Exception as e:
                    _log(task_id, f"[ERROR] 任务线程异常: {e}")
                    errors.append(str(e))
                    continue
                if result.outcome == AttemptOutcome.SUCCESS:
                    success += 1
                elif result.outcome == AttemptOutcome.INCOMPLETE:
                    incomplete += 1
                elif result.outcome == AttemptOutcome.SKIPPED:
                    skipped += 1
                elif result.outcome == AttemptOutcome.STOPPED:
                    stopped = True
                else:
                    errors.append(result.message)
                _task_store.update_counters(
                    task_id,
                    success=success,
                    registered=success + incomplete + skipped + len(errors),
                )
                _persist_task_snapshot(task_id)
                if stopped or control.is_stop_requested():
                    stopped = True
                    for pending in futures:
                        if pending is not f:
                            pending.cancel()
    except Exception as e:
        _log(task_id, f"致命错误: {e}")
        _task_store.finish(
            task_id,
            status="failed",
            success=success,
            incomplete=incomplete,
            registered=success + incomplete + skipped + len(errors),
            skipped=skipped,
            errors=errors,
            error=str(e),
        )
        _persist_task_snapshot(task_id)
        _task_store.cleanup()
        return

    final_status = "stopped" if control.is_stop_requested() or stopped else "done"
    prefix = f"{label}已停止" if final_status == "stopped" else f"{label}完成"
    _log(task_id, f"{prefix}: 成功 {success} 个, 跳过 {skipped} 个, 失败 {len(errors)} 个")
    _task_store.finish(
        task_id,
        status=final_status,
        success=success,
        incomplete=incomplete,
        registered=success + incomplete + skipped + len(errors),
        skipped=skipped,
        errors=errors,
    )
    _persist_task_snapshot(task_id)
    _task_store.cleanup()


def _run_backfill_rt(task_id: str, account_ids: list[int], req: BackfillRtTaskRequest):
    """批量补 RT。逐号跑，可停可跳，进度和日志复用注册任务那套。"""
    from core.config_store import config_store
    from core.db import AccountModel
    from services.chatgpt_rt_backfill import apply_backfill_result, backfill_account_data

    base_config = config_store.get_all() or {}

    def _handle(*, account_id, fields, proxy, control, attempt_id) -> AttemptResult:
        email = fields["email"]
        result = backfill_account_data(
            email=email,
            password=fields["password"],
            extra=fields["extra"],
            token=fields["token"],
            config=base_config,
            proxy=proxy,
            allow_login=req.allow_login,
            log_fn=lambda msg: _log(task_id, f"  {msg}"),
            task_control=control,
            attempt_id=attempt_id,
        )

        with Session(engine) as s:
            account = s.get(AccountModel, account_id)
            if account is not None:
                apply_backfill_result(account, result, session=s, commit=True)

        if result.success:
            _log(task_id, f"[OK] {email} {result.summary()}")
            _save_task_log("chatgpt", email, "success", detail={"action": "backfill_rt"})
            return AttemptResult.success()

        _log(task_id, f"[FAIL] {email} {result.summary()}")
        _save_task_log(
            "chatgpt",
            email,
            "failed",
            error=result.summary(),
            detail={"action": "backfill_rt"},
        )
        return AttemptResult.failed(f"{email}: {result.summary()}")

    _run_account_batch_task(
        task_id,
        account_ids,
        label="补 RT",
        concurrency=req.concurrency,
        delay_seconds=req.delay_seconds,
        proxy=req.proxy,
        handle_account=_handle,
    )


def _run_bind_2fa(task_id: str, account_ids: list[int], req: Bind2faTaskRequest):
    """批量绑 2FA。和补 RT 同一套调度，区别只在每个号跑什么。"""
    from core.config_store import config_store
    from core.db import AccountModel
    from services.chatgpt_two_factor import apply_two_factor_result, bind_account_two_factor

    base_config = config_store.get_all() or {}

    def _handle(*, account_id, fields, proxy, control, attempt_id) -> AttemptResult:
        email = fields["email"]
        result = bind_account_two_factor(
            email=email,
            password=fields["password"],
            extra=fields["extra"],
            token=fields["token"],
            config=base_config,
            proxy=proxy,
            allow_login=req.allow_login,
            log_fn=lambda msg: _log(task_id, f"  {msg}"),
            task_control=control,
            attempt_id=attempt_id,
        )

        with Session(engine) as s:
            account = s.get(AccountModel, account_id)
            if account is not None:
                apply_two_factor_result(account, result, session=s, commit=True)

        if result.ok:
            _log(task_id, f"[OK] {email} {result.summary()}")
            # 密钥只下发这一次，任务日志是用户当场导入验证器的唯一途径
            if result.secret:
                _log(task_id, f"  TOTP 密钥: {result.secret}")
            _save_task_log("chatgpt", email, "success", detail={"action": "bind_2fa"})
            return AttemptResult.success()

        if result.already_bound:
            _log(task_id, f"[SKIP] {email} {result.summary()}")
            return AttemptResult.skipped(f"{email}: {result.summary()}")

        _log(task_id, f"[FAIL] {email} {result.summary()}")
        _save_task_log(
            "chatgpt",
            email,
            "failed",
            error=result.summary(),
            detail={"action": "bind_2fa"},
        )
        return AttemptResult.failed(f"{email}: {result.summary()}")

    _run_account_batch_task(
        task_id,
        account_ids,
        label="绑 2FA",
        concurrency=req.concurrency,
        delay_seconds=req.delay_seconds,
        proxy=req.proxy,
        handle_account=_handle,
    )


@router.post("/backfill-rt")
def create_backfill_rt_task(req: BackfillRtTaskRequest, background_tasks: BackgroundTasks):
    """批量给缺 refresh_token 的 ChatGPT 账号补 RT。"""
    from services.chatgpt_rt_backfill import select_backfill_targets

    with Session(engine) as s:
        try:
            accounts, missing_ids = select_backfill_targets(
                s,
                account_ids=req.account_ids,
                all_filtered=req.all_filtered,
                email=req.email,
                status=req.status,
                plus_status=req.plus_status,
                only_missing_rt=req.only_missing_rt,
            )
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        account_ids = [int(row.id) for row in accounts if row.id]

    if not account_ids:
        if missing_ids:
            detail = "所选账号不存在"
        elif req.only_missing_rt:
            detail = "所选账号都已经有 RT 了"
        else:
            detail = "没有匹配的账号"
        raise HTTPException(400, detail)

    task_id = f"backfill_rt_{int(time.time() * 1000)}_{secrets.token_hex(3)}"
    _task_store.create(
        task_id,
        platform="chatgpt",
        total=len(account_ids),
        source="backfill_rt",
        meta={
            "kind": "backfill_rt",
            "only_missing_rt": req.only_missing_rt,
            "allow_login": req.allow_login,
            "concurrency": req.concurrency,
            "delay_seconds": req.delay_seconds,
            "missing_ids": missing_ids,
        },
    )
    _persist_task_snapshot(task_id)
    _log(task_id, f"待补 RT 账号 {len(account_ids)} 个")
    if missing_ids:
        _log(task_id, f"忽略不存在的账号: {missing_ids}")
    background_tasks.add_task(_run_backfill_rt, task_id, account_ids, req)
    return {"task_id": task_id, "total": len(account_ids), "missing_ids": missing_ids}


@router.post("/bind-2fa")
def create_bind_2fa_task(req: Bind2faTaskRequest, background_tasks: BackgroundTasks):
    """给库里已有的 ChatGPT 账号补绑 TOTP 2FA。"""
    from services.chatgpt_two_factor import select_two_factor_targets

    with Session(engine) as s:
        try:
            accounts, missing_ids = select_two_factor_targets(
                s,
                account_ids=req.account_ids,
                all_filtered=req.all_filtered,
                email=req.email,
                status=req.status,
                plus_status=req.plus_status,
                only_missing_2fa=req.only_missing_2fa,
            )
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        account_ids = [int(row.id) for row in accounts if row.id]

    if not account_ids:
        if missing_ids:
            detail = "所选账号不存在"
        elif req.only_missing_2fa:
            detail = "所选账号都已经有 2FA 密钥了"
        else:
            detail = "没有匹配的账号"
        raise HTTPException(400, detail)

    task_id = f"bind_2fa_{int(time.time() * 1000)}_{secrets.token_hex(3)}"
    _task_store.create(
        task_id,
        platform="chatgpt",
        total=len(account_ids),
        source="bind_2fa",
        meta={
            "kind": "bind_2fa",
            "only_missing_2fa": req.only_missing_2fa,
            "allow_login": req.allow_login,
            "concurrency": req.concurrency,
            "delay_seconds": req.delay_seconds,
            "missing_ids": missing_ids,
        },
    )
    _persist_task_snapshot(task_id)
    _log(task_id, f"待绑 2FA 账号 {len(account_ids)} 个")
    if missing_ids:
        _log(task_id, f"忽略不存在的账号: {missing_ids}")
    background_tasks.add_task(_run_bind_2fa, task_id, account_ids, req)
    return {"task_id": task_id, "total": len(account_ids), "missing_ids": missing_ids}



def _save_simulation_history(
    *,
    task_id: str,
    platform_id: str,
    status: str,
    error: str = "",
    detail: dict | None = None,
) -> None:
    """同步写入历史明细，并把 task_id 放进 detail_json，无需改表。"""
    with Session(engine) as s:
        log = TaskLog(
            platform=platform_id,
            email="",
            status=status,
            error=error,
            detail_json=json.dumps(detail or {}, ensure_ascii=False),
        )
        s.add(log)
        s.commit()


def _build_simulation_context(
    task_id: str,
    platform_id: str,
    scenario: str,
    *,
    task_exit: str = "manual",
    proxy: Optional[str] = None,
):
    from core.simulation import SimulationContext

    control = _task_store.control_for(task_id)

    def _set_progress(current: int, total: int) -> None:
        safe_total = max(int(total), 0)
        safe_current = max(0, int(current))
        _task_store.set_progress(task_id, f"{safe_current}/{safe_total}")
        _persist_task_snapshot(task_id)

    return SimulationContext(
        task_id=task_id,
        platform_id=platform_id,
        scenario=scenario,
        log=lambda message: _log(task_id, message),
        set_progress=_set_progress,
        checkpoint=lambda: control.checkpoint(),
        task_exit=task_exit,
        proxy=proxy,
    )


def _run_simulation(task_id: str, platform_id: str, scenario: str) -> None:
    """执行一次模拟任务。不进入 _run_register，不保存正式账号，不触发自动上传。"""
    from core.plugin_catalog import get_capability_entrypoint
    from core.simulation import SIMULATE_REGISTRATION_CAPABILITY, SIMULATION_MODE
    from core.task_runtime import AttemptOutcome, AttemptResult

    from core import shifter as _shifter

    control = _task_store.control_for(task_id)
    _task_store.mark_running(task_id)
    _persist_task_snapshot(task_id)

    result = None
    unexpected = False
    try:
        prepared_exit = _apply_task_exit_snapshot(task_id)
        if prepared_exit["provider"] == _shifter.PROVIDER_SHIFTER and not prepared_exit["ok"]:
            reason = str(prepared_exit["safe"].get("reason") or "Shifter 任务出口不可用")
            _log(task_id, f"[FAIL] Shifter 任务出口不可用，任务失败：{reason}")
            _task_store.finish(
                task_id,
                status="failed",
                success=0,
                registered=0,
                skipped=0,
                errors=[reason],
                error=reason,
            )
            _persist_task_snapshot(task_id)
            _save_simulation_history(
                task_id=task_id,
                platform_id=platform_id,
                status="failed",
                error=reason,
                detail={"task_id": task_id, "mode": SIMULATION_MODE, "scenario": scenario},
            )
            return
        if prepared_exit["use_shifter"]:
            _log(task_id, "已确认 Shifter 出口可用；本次模拟注册使用 Shifter 连接，不计入手动代理池")
            _log_task_exit_probe(task_id, prepared_exit)
        else:
            _log(task_id, "任务出口为手动代理；本次模拟不改走 Shifter")

        runner = get_capability_entrypoint(platform_id, SIMULATE_REGISTRATION_CAPABILITY)
        if runner is None:
            raise RuntimeError("模拟入口不可用")
        context = _build_simulation_context(
            task_id,
            platform_id,
            scenario,
            task_exit=prepared_exit["provider"],
            proxy=prepared_exit.get("proxy_url") if prepared_exit["use_shifter"] else None,
        )
        result = runner(context, scenario=scenario)
        if not isinstance(result, AttemptResult):
            raise RuntimeError("模拟入口未返回 AttemptResult")
    except StopTaskRequested as exc:
        _log(task_id, f"[STOP] {exc}")
        _task_store.finish(
            task_id,
            status="stopped",
            success=0,
            registered=0,
            skipped=0,
            errors=[],
            error=str(exc),
        )
        _task_store.update_meta(
            task_id,
            {"mode": SIMULATION_MODE, "scenario": scenario, "result_code": "stopped"},
        )
        _persist_task_snapshot(task_id)
        return
    except Exception as exc:
        # 不要在这里再读配置存储（例如 get_api_token）：出口准备若因配置不可读失败，
        # 第二次读取会再次抛错并逃逸，任务会停在 running。
        unexpected = True
        reason = _shifter.redact_text(str(exc))
        result = AttemptResult.failed(
            f"模拟执行异常: {reason}",
            retryable=False,
            result_code="unexpected_error",
            detail={"exception_type": type(exc).__name__},
        )
        _log(task_id, f"[FAIL] {result.message}")
        _task_store.finish(
            task_id,
            status="failed",
            success=0,
            registered=0,
            skipped=0,
            errors=[result.message],
            error=result.message,
        )
        _persist_task_snapshot(task_id)
        try:
            _save_simulation_history(
                task_id=task_id,
                platform_id=platform_id,
                status="failed",
                error=result.message,
                detail={
                    "task_id": task_id,
                    "mode": SIMULATION_MODE,
                    "scenario": scenario,
                    "result_code": "unexpected_error",
                },
            )
        except Exception:
            pass
        return

    if result is None:
        result = AttemptResult.failed(
            "模拟未返回结果",
            retryable=False,
            result_code="unexpected_error",
        )
        unexpected = True

    result_code = result.result_code or (
        "ok" if result.outcome == AttemptOutcome.SUCCESS else "unexpected_error"
    )
    meta_patch = {
        "mode": SIMULATION_MODE,
        "scenario": scenario,
        "result_code": result_code,
    }
    if result.http_status is not None:
        meta_patch["http_status"] = result.http_status
    if result.detail:
        meta_patch["detail"] = dict(result.detail)
    _task_store.update_meta(task_id, meta_patch)

    history_detail = {
        "task_id": task_id,
        "mode": SIMULATION_MODE,
        "scenario": scenario,
        "result_code": result_code,
    }
    if result.http_status is not None:
        history_detail["http_status"] = result.http_status

    if result.outcome == AttemptOutcome.SUCCESS:
        _task_store.finish(
            task_id,
            status="done",
            success=1,
            registered=1,
            skipped=0,
            errors=[],
        )
        _persist_task_snapshot(task_id)
        _save_simulation_history(
            task_id=task_id,
            platform_id=platform_id,
            status="success",
            detail=history_detail,
        )
        return

    errors = [result.message] if result.message else ["模拟失败"]
    # 预期失败保持终态 done；意外异常单独标记为 failed。
    final_status = "failed" if unexpected or result_code == "unexpected_error" else "done"
    _task_store.finish(
        task_id,
        status=final_status,
        success=0,
        registered=1,
        skipped=0,
        errors=errors,
        error=result.message,
    )
    _persist_task_snapshot(task_id)
    _save_simulation_history(
        task_id=task_id,
        platform_id=platform_id,
        status="failed",
        error=result.message,
        detail=history_detail,
    )


def enqueue_simulate_registration_task(
    platform_id: str,
    scenario: str,
    *,
    background_tasks: BackgroundTasks | None = None,
) -> str:
    from core.plugin_catalog import get_capability_entrypoint, get_entry
    from core.simulation import (
        SIMULATE_REGISTRATION_CAPABILITY,
        SIMULATION_MODE,
        SIMULATION_SCENARIOS,
    )

    normalized_id = str(platform_id or "").strip().lower()
    normalized_scenario = str(scenario or "").strip()
    if normalized_scenario not in SIMULATION_SCENARIOS:
        raise HTTPException(400, f"不支持的模拟场景: {scenario}")

    entry = get_entry(normalized_id)
    if entry is None:
        raise HTTPException(400, f"平台 '{platform_id}' 不存在")

    runner = get_capability_entrypoint(normalized_id, SIMULATE_REGISTRATION_CAPABILITY)
    if runner is None:
        if entry.status == "placeholder":
            reason = f"平台 '{entry.display_name}' 为占位，不可提交模拟任务"
        elif entry.status == "disabled":
            reason = f"平台 '{entry.display_name}' 已禁用，不可提交模拟任务"
        elif not entry.compatible or not entry.load_ok:
            reason = entry.diagnostic or "插件不可执行，无法提交模拟任务"
        else:
            reason = "模拟能力未启用或入口不可用"
        raise HTTPException(400, reason)

    task_id = f"task_{int(time.time() * 1000)}_{secrets.token_hex(3)}"
    _task_store.create(
        task_id,
        platform=normalized_id,
        total=1,
        source=SIMULATION_MODE,
        meta={
            "mode": SIMULATION_MODE,
            "scenario": normalized_scenario,
            "kind": "simulate_registration",
        },
    )
    _persist_task_snapshot(task_id)
    if background_tasks is None:
        thread = threading.Thread(
            target=_run_simulation,
            args=(task_id, normalized_id, normalized_scenario),
            daemon=True,
        )
        thread.start()
    else:
        background_tasks.add_task(
            _run_simulation, task_id, normalized_id, normalized_scenario
        )
    return task_id


@router.post("/simulate-registration")
def create_simulate_registration_task(
    req: SimulateRegistrationRequest,
    background_tasks: BackgroundTasks,
):
    """独立于旧注册入口。先校验场景和有效模拟能力，再创建任务。"""
    task_id = enqueue_simulate_registration_task(
        req.platform_id,
        req.scenario,
        background_tasks=background_tasks,
    )
    return {"task_id": task_id}


@router.post("/register")
def create_register_task(
    req: RegisterTaskRequest,
    background_tasks: BackgroundTasks,
):
    task_id = enqueue_register_task(req, background_tasks=background_tasks)
    return {"task_id": task_id}


@router.post("/{task_id}/skip-current")
def skip_current_account(task_id: str):
    _finalize_orphan_tasks()
    _ensure_task_mutable(task_id)
    if not _task_store.exists(task_id):
        raise HTTPException(409, "任务已结束或服务已重启，无法跳过当前账号")
    control = _task_store.request_skip_current(task_id)
    _log(task_id, "收到手动跳过当前账号请求")
    return {"ok": True, "task_id": task_id, "control": control}


@router.post("/{task_id}/stop")
def stop_task(task_id: str):
    _finalize_orphan_tasks()
    _ensure_task_mutable(task_id)
    if not _task_store.exists(task_id):
        raise HTTPException(409, "任务已结束或服务已重启，无法停止")
    control = _task_store.request_stop(task_id)
    _log(task_id, "收到手动停止任务请求")
    return {"ok": True, "task_id": task_id, "control": control}


@router.get("/logs")
def get_logs(platform: str = None, page: int = 1, page_size: int = 50):
    with Session(engine) as s:
        q = select(TaskLog)
        if platform:
            q = q.where(TaskLog.platform == platform)
        q = q.order_by(TaskLog.id.desc())
        total = len(s.exec(q).all())
        items = s.exec(q.offset((page - 1) * page_size).limit(page_size)).all()
    return {"total": total, "items": items}


@router.post("/logs/batch-delete")
def batch_delete_logs(body: TaskLogBatchDeleteRequest):
    if not body.ids:
        raise HTTPException(400, "任务历史 ID 列表不能为空")

    unique_ids = list(dict.fromkeys(body.ids))
    if len(unique_ids) > 1000:
        raise HTTPException(400, "单次最多删除 1000 条任务历史")

    with Session(engine) as s:
        try:
            logs = s.exec(select(TaskLog).where(TaskLog.id.in_(unique_ids))).all()
            found_ids = {log.id for log in logs if log.id is not None}

            for log in logs:
                s.delete(log)

            s.commit()
            deleted_count = len(found_ids)
            not_found_ids = [log_id for log_id in unique_ids if log_id not in found_ids]
            logger.info("批量删除任务历史成功: %s 条", deleted_count)

            return {
                "deleted": deleted_count,
                "not_found": not_found_ids,
                "total_requested": len(unique_ids),
            }
        except Exception as e:
            s.rollback()
            logger.exception("批量删除任务历史失败")
            raise HTTPException(500, f"批量删除任务历史失败: {str(e)}")


@router.get("/{task_id}/logs/stream")
async def stream_logs(task_id: str, since: int = 0):
    """SSE 实时日志流"""
    _finalize_orphan_tasks()
    _ensure_task_exists(task_id)

    async def event_generator():
        sent = since
        use_memory = _task_store.exists(task_id)
        while True:
            if use_memory:
                logs, status = _task_store.log_state(task_id)
                snapshot = _task_store.snapshot(task_id)
                _persist_task_snapshot(task_id)
            else:
                snapshot = _get_persisted_task(task_id) or {}
                logs = snapshot.get("logs") or []
                status = snapshot.get("status") or "failed"
            counters = {
                "success": int(snapshot.get("success") or 0),
                "registered": int(snapshot.get("registered") or 0),
                "total": int(snapshot.get("total") or 0),
            }
            metadata = _platform_task_metadata(snapshot.get("platform"), task_id)
            if metadata:
                yield f"data: {json.dumps({'meta': metadata})}\n\n"
            while sent < len(logs):
                yield f"data: {json.dumps({'line': logs[sent], **counters})}\n\n"
                sent += 1
            if status in ("done", "failed", "stopped"):
                yield f"data: {json.dumps({'done': True, 'status': status, **counters})}\n\n"
                break
            if not use_memory:
                # 非内存任务仅提供持久化快照，不进入无限轮询
                yield f"data: {json.dumps({'done': True, 'status': 'stopped', **counters})}\n\n"
                break
            await asyncio.sleep(0.5)

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        },
    )


@router.get("/{task_id}")
def get_task(task_id: str):
    _finalize_orphan_tasks()
    return _get_task_snapshot(task_id)


@router.get("")
def list_tasks(platform: str = ""):
    _finalize_orphan_tasks()
    # 以 DB 为主返回，避免进程重启导致列表丢失
    results = []
    for item in _list_persisted_tasks():
        if platform and item.get("platform") != platform:
            continue
        public = _public_snapshot(item)
        public.setdefault("meta", {}).update(_platform_task_metadata(item.get("platform"), item["id"]))
        results.append(public)
    return results


@router.delete("/{task_id}")
def delete_task(task_id: str):
    _finalize_orphan_tasks()
    snapshot = _get_task_snapshot(task_id)
    status = str(snapshot.get("status") or "")
    if status in {"pending", "running"}:
        raise HTTPException(409, "运行中的任务不允许删除，请先停止任务")
    with Session(engine) as s:
        row = s.get(TaskRunModel, task_id)
        if row is not None:
            s.delete(row)
            s.commit()
    return {"ok": True, "task_id": task_id}

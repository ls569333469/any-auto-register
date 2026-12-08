from fastapi import APIRouter, Depends, HTTPException, BackgroundTasks
from fastapi.responses import StreamingResponse
from sqlmodel import Session, select, func
from pydantic import BaseModel
from core.db import AccountModel, get_session
from services.account_export import (
    DEFAULT_EXPORT_FORMAT,
    export_filename,
    list_export_formats,
    render_accounts,
)
from services.chatgpt_account_state import filter_accounts_by_plus_status
from typing import Literal, Optional
from datetime import datetime, timezone
import io, csv, json, logging

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/accounts", tags=["accounts"])


def _public_account(account):
    """仅屏蔽Muse摘要的历史敏感字段，不修改ORM行或其他平台契约。"""
    if account.platform != "muse":
        return account
    from platforms.muse.public_schema import extra_projection
    payload = account.model_dump()
    try:
        extra = json.loads(payload.get("extra_json") or "{}")
    except (ValueError, TypeError):
        extra = {}
    payload["extra_json"] = json.dumps(extra_projection(extra), ensure_ascii=False)
    return payload


class AccountCreate(BaseModel):
    platform: str
    email: str
    password: str
    status: str = "registered"
    token: str = ""
    cashier_url: str = ""


class AccountUpdate(BaseModel):
    status: Optional[str] = None
    token: Optional[str] = None
    cashier_url: Optional[str] = None


class ImportRequest(BaseModel):
    platform: str
    lines: list[str]


class BatchDeleteRequest(BaseModel):
    ids: list[int]


class ExportTextRequest(BaseModel):
    """按格式导出：给了 ``account_ids`` 就只导这些，否则导当前筛选的全部。"""

    format: str = DEFAULT_EXPORT_FORMAT
    platform: str = ""
    account_ids: list[int] = []
    status: str = ""
    email: str = ""
    query: str = ""
    muse_state: str = ""
    plus_status: str = ""
    created_at_start: Optional[datetime] = None
    created_at_end: Optional[datetime] = None


def _filtered_accounts(
    session: Session,
    *,
    platform: str = "",
    status: str = "",
    email: str = "",
    query: str = "",
    muse_state: str = "",
    plus_status: str = "",
    created_at_start: Optional[datetime] = None,
    created_at_end: Optional[datetime] = None,
    sort_by: str = "",
    sort_order: str = "desc",
) -> list[AccountModel]:
    q = select(AccountModel)
    if platform:
        q = q.where(AccountModel.platform == platform)
    if status:
        q = q.where(AccountModel.status == status)
    if email:
        q = q.where(AccountModel.email.contains(email))
    if created_at_start:
        q = q.where(AccountModel.created_at >= created_at_start)
    if created_at_end:
        q = q.where(AccountModel.created_at <= created_at_end)
    if sort_by == "created_at":
        # 排序先于内存筛选/分页；同时间记录用 id 保持跨页顺序稳定。
        if sort_order == "asc":
            q = q.order_by(AccountModel.created_at.asc(), AccountModel.id.asc())
        else:
            q = q.order_by(AccountModel.created_at.desc(), AccountModel.id.desc())
    rows = list(session.exec(q).all())
    if platform == "muse":
        def matches(row):
            try:
                extra = row.get_extra()
            except (ValueError, TypeError):
                extra = {}
            result = extra.get("muse_result") if isinstance(extra, dict) else None
            result = result if isinstance(result, dict) else {}
            access = result.get("access") if isinstance(result.get("access"), dict) else {}
            needle = query.strip().lower()
            return (not needle or needle in " ".join(str(value or "") for value in (
                row.email, result.get("device_id"), result.get("waterfall_id"))).lower()) and (
                not muse_state or (muse_state == "age" and access.get("age_verification") == "required") or
                (muse_state == "waitlist" and access.get("waitlist") == "joined"))
        rows = [row for row in rows if matches(row)]
    if plus_status:
        rows = list(filter_accounts_by_plus_status(rows, plus_status))
    return rows


@router.get("")
def list_accounts(
    platform: Optional[str] = None,
    status: Optional[str] = None,
    email: Optional[str] = None,
    query: str = "",
    muse_state: str = "",
    plus_status: Optional[str] = None,
    created_at_start: Optional[datetime] = None,
    created_at_end: Optional[datetime] = None,
    page: int = 1,
    page_size: int = 20,
    session: Session = Depends(get_session),
    sort_by: Optional[Literal["created_at"]] = None,
    sort_order: Literal["asc", "desc"] = "desc",
):
    # Plus 试用状态存在 extra_json 里，SQL 筛不动，只能取出来再过一遍。
    # 反正这个接口本来就要把整个结果集读出来算 total。
    rows = _filtered_accounts(
        session,
        platform=platform or "",
        status=status or "",
        email=email or "",
        query=query, muse_state=muse_state,
        plus_status=plus_status or "",
        created_at_start=created_at_start,
        created_at_end=created_at_end,
        # Muse 默认最新在前；其他平台维持原接口顺序。
        sort_by=(sort_by or "created_at") if platform == "muse" else "",
        sort_order=sort_order,
    )
    total = len(rows)
    start = max(page - 1, 0) * page_size
    return {"total": total, "page": page,
            "items": [_public_account(row) for row in rows[start : start + page_size]]}


@router.post("")
def create_account(body: AccountCreate, session: Session = Depends(get_session)):
    acc = AccountModel(
        platform=body.platform,
        email=body.email,
        password=body.password,
        status=body.status,
        token=body.token,
        cashier_url=body.cashier_url,
    )
    session.add(acc)
    session.commit()
    session.refresh(acc)
    return _public_account(acc)


@router.get("/stats")
def get_stats(session: Session = Depends(get_session), platform: str = "", query: str = "", muse_state: str = ""):
    """统计各平台账号数量和状态分布"""
    accounts = _filtered_accounts(session, platform=platform, query=query, muse_state=muse_state)
    platforms: dict = {}
    statuses: dict = {}
    muse: dict = {}
    for acc in accounts:
        platforms[acc.platform] = platforms.get(acc.platform, 0) + 1
        statuses[acc.status] = statuses.get(acc.status, 0) + 1
        if acc.platform == "muse":
            try:
                result = acc.get_extra().get("muse_result", {})
            except (ValueError, AttributeError):
                result = {}
            if not isinstance(result, dict):
                result = {}
            access = result.get("access") if isinstance(result.get("access"), dict) else {}
            dimensions = {"registration": result.get("registration", "unrecorded")}
            for key in ("age_verification", "waitlist", "geo_access", "terms", "activation", "hatch_access", "vm", "chat"):
                dimensions[key] = access.get(key, "unknown")
            for key, value in dimensions.items():
                value = value if isinstance(value, str) else "unknown"
                bucket = muse.setdefault(key, {})
                bucket[value] = bucket.get(value, 0) + 1
    result = {"total": len(accounts), "by_platform": platforms, "by_status": statuses, "muse_dimensions": muse}
    if platform == "muse":
        from platforms.muse.app_storage import recoverable_attempts
        result["recoverable"] = len(recoverable_attempts(query=query))
    return result


@router.get("/export")
def export_accounts(
    platform: Optional[str] = None,
    status: Optional[str] = None,
    session: Session = Depends(get_session),
):
    q = select(AccountModel)
    if platform:
        q = q.where(AccountModel.platform == platform)
    if status:
        q = q.where(AccountModel.status == status)
    accounts = session.exec(q).all()

    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["platform", "email", "password", "user_id", "region",
                     "status", "cashier_url", "created_at"])
    for acc in accounts:
        writer.writerow([acc.platform, acc.email, acc.password, acc.user_id,
                         acc.region, acc.status, acc.cashier_url,
                         acc.created_at.strftime("%Y-%m-%d %H:%M:%S")])
    output.seek(0)
    return StreamingResponse(
        iter([output.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=accounts.csv"}
    )


@router.get("/export-formats")
def get_export_formats():
    """导出格式清单。前端下拉框直接渲染这个列表，新增格式不用改前端。"""
    return {"formats": list_export_formats(), "default": DEFAULT_EXPORT_FORMAT}


@router.post("/export-text")
def export_accounts_text(body: ExportTextRequest, session: Session = Depends(get_session)):
    if body.account_ids:
        ids = [int(v) for v in body.account_ids if int(v) > 0]
        rows = list(session.exec(select(AccountModel).where(AccountModel.id.in_(ids))).all())
        # 按前端给的顺序回填，勾选顺序就是导出顺序
        row_map = {row.id: row for row in rows}
        accounts = [row_map[i] for i in dict.fromkeys(ids) if i in row_map]
        if body.platform and any(row.platform != body.platform for row in accounts):
            raise HTTPException(400, "选中账号不属于当前平台")
    else:
        accounts = _filtered_accounts(
            session,
            platform=body.platform,
            status=body.status,
            email=body.email,
            query=body.query, muse_state=body.muse_state,
            plus_status=body.plus_status,
            created_at_start=body.created_at_start,
            created_at_end=body.created_at_end,
        )

    try:
        content = render_accounts(accounts, body.format)
    except KeyError:
        raise HTTPException(400, f"未知的导出格式: {body.format}")

    return {
        "format": body.format,
        "total": len(accounts),
        "lines": len([line for line in content.split("\n") if line]) if content else 0,
        "content": content,
        "filename": export_filename(body.platform, body.format),
    }


@router.post("/import")
def import_accounts(
    body: ImportRequest,
    session: Session = Depends(get_session),
):
    """批量导入，每行格式: email password [extra]"""
    created = 0
    for line in body.lines:
        parts = line.strip().split()
        if len(parts) < 2:
            continue
        email, password = parts[0], parts[1]
        extra = parts[2] if len(parts) > 2 else ""
        if extra:
            try:
                json.loads(extra)
            except (json.JSONDecodeError, ValueError):
                extra = "{}"
        else:
            extra = "{}"
        acc = AccountModel(platform=body.platform, email=email,
                           password=password, extra_json=extra)
        session.add(acc)
        created += 1
    session.commit()
    return {"created": created}


@router.post("/batch-delete")
def batch_delete_accounts(
    body: BatchDeleteRequest,
    session: Session = Depends(get_session)
):
    """批量删除账号"""
    if not body.ids:
        raise HTTPException(400, "账号 ID 列表不能为空")
    
    if len(body.ids) > 1000:
        raise HTTPException(400, "单次最多删除 1000 个账号")
    
    deleted_count = 0
    not_found_ids = []
    
    try:
        for account_id in body.ids:
            acc = session.get(AccountModel, account_id)
            if acc:
                session.delete(acc)
                deleted_count += 1
            else:
                not_found_ids.append(account_id)
        
        session.commit()
        logger.info(f"批量删除成功: {deleted_count} 个账号")
        
        return {
            "deleted": deleted_count,
            "not_found": not_found_ids,
            "total_requested": len(body.ids)
        }
    except Exception as e:
        session.rollback()
        logger.exception("批量删除失败")
        raise HTTPException(500, f"批量删除失败: {str(e)}")


@router.post("/check-all")
def check_all_accounts(platform: Optional[str] = None,
                       background_tasks: BackgroundTasks = None):
    from core.scheduler import scheduler
    background_tasks.add_task(scheduler.check_accounts_valid, platform)
    return {"message": "批量检测任务已启动"}


@router.get("/{account_id}")
def get_account(account_id: int, session: Session = Depends(get_session), platform: str = ""):
    acc = session.get(AccountModel, account_id)
    if not acc or (platform and acc.platform != platform):
        raise HTTPException(404, "账号不存在")
    return _public_account(acc)


@router.patch("/{account_id}")
def update_account(account_id: int, body: AccountUpdate,
                   session: Session = Depends(get_session)):
    acc = session.get(AccountModel, account_id)
    if not acc:
        raise HTTPException(404, "账号不存在")
    if body.status is not None:
        acc.status = body.status
    if body.token is not None:
        acc.token = body.token
    if body.cashier_url is not None:
        acc.cashier_url = body.cashier_url
    acc.updated_at = datetime.now(timezone.utc)
    session.add(acc)
    session.commit()
    session.refresh(acc)
    return _public_account(acc)


@router.delete("/{account_id}")
def delete_account(account_id: int, session: Session = Depends(get_session)):
    acc = session.get(AccountModel, account_id)
    if not acc:
        raise HTTPException(404, "账号不存在")
    session.delete(acc)
    session.commit()
    return {"ok": True}


@router.post("/{account_id}/check")
def check_account(account_id: int, background_tasks: BackgroundTasks,
                  session: Session = Depends(get_session)):
    acc = session.get(AccountModel, account_id)
    if not acc:
        raise HTTPException(404, "账号不存在")
    background_tasks.add_task(_do_check, account_id)
    return {"message": "检测任务已启动"}


def _do_check(account_id: int):
    from core.db import engine
    from sqlmodel import Session
    with Session(engine) as s:
        acc = s.get(AccountModel, account_id)
    if acc:
        from core.base_platform import Account, RegisterConfig
        from core.registry import get
        try:
            PlatformCls = get(acc.platform)
            plugin = PlatformCls(config=RegisterConfig())
            obj = Account(platform=acc.platform, email=acc.email,
                         password=acc.password, user_id=acc.user_id,
                         region=acc.region, token=acc.token,
                         extra=json.loads(acc.extra_json or "{}"))
            if not getattr(plugin, "supports_validity_check", True):
                with Session(engine) as s:
                    a = s.get(AccountModel, account_id)
                    if a:
                        a.updated_at = datetime.now(timezone.utc)
                        s.add(a)
                        s.commit()
                return
            valid = plugin.check_valid(obj)
            with Session(engine) as s:
                a = s.get(AccountModel, account_id)
                if a:
                    if a.platform != "chatgpt":
                        a.status = a.status if valid else "invalid"
                    a.updated_at = datetime.now(timezone.utc)
                    s.add(a)
                    s.commit()
        except Exception:
            logger.exception("检测账号 %s 时出错", account_id)

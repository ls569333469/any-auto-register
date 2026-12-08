from fastapi import APIRouter, HTTPException, Query

from services.mail_imports import (
    MailImportBatchDeleteRequest,
    MailImportDeleteRequest,
    MailImportExecuteRequest,
    MailImportSnapshotRequest,
    mail_import_registry,
)

router = APIRouter(prefix="/mail-imports", tags=["mail-imports"])


@router.get("/microsoft-reader/candidates")
def reader_candidates(query: str = "", limit: int = Query(default=20, ge=1, le=100)):
    from sqlmodel import Session, select
    from sqlalchemy import or_
    from core.db import engine, OutlookAccountModel as Row
    from core.microsoft_mailbox_pool import oauth_clause
    from services.mail_reader.client import credential_line, ReaderError
    with Session(engine) as s:
        rows = s.exec(select(Row).where(oauth_clause(), Row.enabled == True,
            or_(Row.status != "in_use", Row.status.is_(None)), Row.claim_id.is_(None),
            Row.mailapi_url == "").order_by(Row.id)).all()
        items = []
        for row in rows:
            if query.lower() not in row.email.lower():
                continue
            try:
                credential_line(row.email, row.refresh_token, row.client_id)
            except ReaderError:
                continue
            items.append({"id": row.id, "email": row.email, "status": row.status, "enabled": row.enabled})
            if len(items) >= limit:
                break
    return {"items": items}


from pydantic import BaseModel


class ReaderProbeRequest(BaseModel):
    pool_account_id: int
    expected_config_revision: str


@router.post("/microsoft-reader/probe")
def reader_probe(body: ReaderProbeRequest):
    import time
    from datetime import datetime, timezone
    from core.microsoft_mailbox_pool import inspection
    from services.mail_reader.config import load_config
    from services.mail_reader.client import MicrosoftReaderClient, ReaderError, credential_line
    try:
        config = load_config()
    except ValueError:
        raise HTTPException(400, "请先保存有效 Reader 配置及密钥") from None
    if body.expected_config_revision != config.revision:
        raise HTTPException(409, "Reader 配置已变化，请重新加载后测试")
    from services.mail_reader.limiter import acquire
    if not acquire(config.base_url, config.key, "probe", time.monotonic() + 1, lambda: None, time.sleep):
        raise HTTPException(429, "连接测试过于频繁，请一分钟后再试")
    started, folders = time.monotonic(), []
    error_code, upstream_status = None, None
    client = MicrosoftReaderClient(config)
    try:
        with inspection(body.pool_account_id, reader=True) as row:
            line = credential_line(row["email"], row["refresh_token"], row["client_id"])
            deadline = started + 30
            try:
                inbox = client.initialize(line, row["email"], deadline)
                for folder in config.folders:
                    try:
                        messages = inbox if folder == "inbox" else client.folder(line, folder, deadline)
                        folders.append({"folder": folder, "ok": True, "message_count": len(messages)})
                    except ReaderError as exc:
                        error_code, upstream_status = exc.code, exc.status
                        folders.append({"folder": folder, "ok": False, "error_code": exc.code})
            except ReaderError as exc:
                error_code, upstream_status = exc.code, exc.status
            return {"ok": error_code is None and len(folders) == len(config.folders),
                "provider": "microsoft_reader", "pool_kind": "microsoft_oauth", "pool_account_id": row["id"],
                "email": row["email"], "checked_at": datetime.now(timezone.utc).isoformat(),
                "elapsed_ms": round((time.monotonic()-started)*1000), "folders": folders,
                "error_code": error_code, "upstream_status": upstream_status}
    except RuntimeError:
        raise HTTPException(409, "测试邮箱不存在、被占用、已禁用或凭据不兼容") from None
    finally:
        client.close()


class MailPoolEnabledRequest(BaseModel):
    pool_account_id: int
    enabled: bool


@router.post("/microsoft-reader/enabled")
def reader_set_enabled(body: MailPoolEnabledRequest):
    from core.microsoft_mailbox_pool import set_enabled
    try:
        set_enabled(body.pool_account_id, body.enabled)
        return {"ok": True}
    except RuntimeError:
        raise HTTPException(409, "邮箱正被占用或不存在，未更改") from None


@router.get("/providers")
def list_mail_import_providers():
    return {"items": mail_import_registry.descriptors()}


@router.get("/snapshot")
def get_mail_import_snapshot(
    provider_type: str = Query(alias="type"),
    pool_dir: str = "",
    pool_file: str = "",
    preview_limit: int = 100,
    service_provider: str | None = None,
):
    try:
        if service_provider and provider_type != "microsoft":
            raise ValueError("Reader 只能查看微软 OAuth 共享池")
        strategy = mail_import_registry.get(provider_type)
        request = MailImportSnapshotRequest(
            type=strategy.descriptor.type,
            service_provider=service_provider,
            pool_dir=pool_dir,
            pool_file=pool_file,
            preview_limit=preview_limit,
        )
        return strategy.get_snapshot(request)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("")
def execute_mail_import(body: MailImportExecuteRequest):
    try:
        if body.service_provider and body.type != "microsoft":
            raise ValueError("Reader 只能使用微软 OAuth 共享池")
        strategy = mail_import_registry.get(body.type)
        return strategy.execute(body)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/delete")
def delete_mail_import_item(body: MailImportDeleteRequest):
    try:
        if body.service_provider and body.type != "microsoft":
            raise ValueError("Reader 只能管理微软 OAuth 共享池")
        strategy = mail_import_registry.get(body.type)
        return strategy.delete(body)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/batch-delete")
def batch_delete_mail_import_items(body: MailImportBatchDeleteRequest):
    try:
        if body.service_provider and body.type != "microsoft":
            raise ValueError("Reader 只能管理微软 OAuth 共享池")
        strategy = mail_import_registry.get(body.type)
        return strategy.batch_delete(body)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

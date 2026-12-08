import time
from sqlalchemy.exc import IntegrityError
from sqlmodel import Session, select
from core.db import engine, OutlookAccountModel, AccountModel
from core.config_store import config_store
from services.mail_reader.client import MicrosoftReaderClient, ReaderError, credential_line
from services.mail_reader.config import load_config
from services.mail_imports.microsoft_import_rules import ReaderRowParser
from services.mail_imports.schemas import MailImportResponse, MailImportSummary, MailImportSnapshotRequest


def execute(request, strategy):
    if request.type != "microsoft" or request.alias_split_enabled:
        raise ValueError("Reader 只支持微软 OAuth 导入，首版不支持别名扩展")
    config = load_config()  # 整个导入批次使用同一份配置。
    parser = ReaderRowParser(request.credential_format)
    errors, imported = [], []
    with Session(engine) as s:
        existing = {email.lower() for email in s.exec(select(OutlookAccountModel.email)).all()}
        registered = {email.lower() for email in s.exec(select(AccountModel.email)).all()}
    client = MicrosoftReaderClient(config)
    try:
        for idx, line in enumerate(request.content.splitlines(), 1):
            if not line.strip() or line.lstrip().startswith("#"):
                continue
            try:
                record = parser.parse(idx, line.strip())
                if record.email in existing or record.email in registered:
                    raise ValueError(f"行 {idx}: 邮箱已在共享池中或已注册，未重复探测")
                existing.add(record.email)
                client.initialize(credential_line(record.email, record.refresh_token, record.client_id), record.email,
                                  time.monotonic() + 30, limit=1)
                with Session(engine) as s:
                    row = OutlookAccountModel(email=record.email, password=record.password,
                        client_id=record.client_id, refresh_token=record.refresh_token,
                        account_type="microsoft_oauth", enabled=request.enabled)
                    s.add(row)
                    s.commit()
                    s.refresh(row)
                    imported.append({"id": row.id, "email": row.email, "account_type": "microsoft_oauth", "enabled": row.enabled})
            except ReaderError as exc:
                errors.append(f"行 {idx}: {exc.code}；Reader 检测失败")
            except ValueError as exc:
                errors.append(str(exc))
            except IntegrityError:
                errors.append(f"行 {idx}: 邮箱已被其他导入加入共享池")
    finally:
        client.close()
    if imported and request.bind_to_config:
        config_store.set("mail_provider", "microsoft_reader")
    return MailImportResponse(type="microsoft", summary=MailImportSummary(total=len(imported)+len(errors),
        success=len(imported), failed=len(errors)), errors=errors,
        snapshot=strategy.get_snapshot(MailImportSnapshotRequest(type="microsoft", service_provider="microsoft_reader", preview_limit=request.preview_limit)),
        meta={"service_provider": "microsoft_reader", "config_revision": config.revision, "accounts": imported,
              "bound_to_config": bool(imported and request.bind_to_config)})

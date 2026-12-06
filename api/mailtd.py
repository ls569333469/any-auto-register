"""mail.td 邮箱服务接口：域名、建箱、列信、查码。

令牌来自全局配置 mailtd_api_token（在前端「邮箱服务」页填写并保存）。
"""
from __future__ import annotations

import re

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel

from core.base_mailbox import MailTdMailbox, create_mailbox
from core.config_store import config_store

router = APIRouter(prefix="/mailtd", tags=["mailtd"])


def _client(token: str | None = None) -> MailTdMailbox:
    config = config_store.get_all()
    mailbox = create_mailbox("mailtd", {
        "mailtd_base_url": config.get("mailtd_base_url") or "https://api.mail.td",
        "mailtd_api_token": token or config.get("mailtd_api_token") or "",
        "mailtd_domain": config.get("mailtd_domain") or "",
        "mailtd_password": config.get("mailtd_password") or "",
    })
    return mailbox


class CreateAccountBody(BaseModel):
    local: str = ""
    domain: str = ""
    password: str = ""
    token: str = ""


@router.get("/status")
def status(token: str = Query(default="")):
    mailbox = _client(token or None)
    result: dict = {"token_set": bool(mailbox.api_token), "domains": [], "user": None}
    try:
        data = mailbox._request_json("GET", "/api/domains", timeout=20)
        result["domains"] = [
            {"domain": item.get("domain"), "pro_only": bool(item.get("pro_only")),
             "is_active": item.get("is_active", True)}
            for item in (data.get("domains") or []) if isinstance(item, dict)
        ]
    except Exception as exc:  # noqa: BLE001
        result["domains_error"] = str(exc)
    if mailbox.api_token:
        try:
            result["user"] = mailbox._request_json("GET", "/api/user/me", timeout=20)
        except Exception as exc:  # noqa: BLE001
            result["user_error"] = str(exc)
    return result


@router.get("/accounts")
def list_accounts(cursor: str = Query(default=""), token: str = Query(default="")):
    mailbox = _client(token or None)
    if not mailbox.api_token:
        raise HTTPException(status_code=400, detail="未配置 mailtd_api_token")
    params = {"cursor": cursor} if cursor else None
    try:
        data = mailbox._request_json("GET", "/api/user/accounts", params=params, timeout=25)
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=502, detail=str(exc)) from None
    return data


@router.post("/accounts")
def create_account(body: CreateAccountBody):
    mailbox = _client(body.token or None)
    if not mailbox.api_token:
        raise HTTPException(status_code=400, detail="未配置 mailtd_api_token")
    try:
        domain = body.domain.strip().lower() or mailbox._pick_domain()
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=502, detail=str(exc)) from None
    local = body.local.strip() or mailbox._gen_local()
    address = f"{local}@{domain}"
    password = body.password.strip() or f"Td{local}Aa1!"
    try:
        data = mailbox._request_json("POST", "/api/accounts",
                                     json_body={"address": address, "password": password})
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=502, detail=str(exc)) from None
    return {"address": address, "password": password,
            "account_id": data.get("id"), "token": data.get("token")}


@router.get("/accounts/{account_id}/messages")
def list_messages(account_id: str, page: int = 1, token: str = Query(default="")):
    mailbox = _client(token or None)
    if not mailbox.api_token:
        raise HTTPException(status_code=400, detail="未配置 mailtd_api_token")
    try:
        return mailbox._request_json("GET", f"/api/accounts/{account_id}/messages",
                                     params={"page": page}, timeout=25)
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=502, detail=str(exc)) from None


@router.get("/accounts/{account_id}/messages/{message_id}")
def message_detail(account_id: str, message_id: str, token: str = Query(default="")):
    mailbox = _client(token or None)
    if not mailbox.api_token:
        raise HTTPException(status_code=400, detail="未配置 mailtd_api_token")
    try:
        detail = mailbox._request_json(
            "GET", f"/api/accounts/{account_id}/messages/{message_id}", timeout=25)
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=502, detail=str(exc)) from None
    text = " ".join(str(detail.get(key) or "") for key in ("subject", "text_body", "html_body"))
    codes = re.findall(r"\b([0-9]{6})\b", text)
    return {"message": detail, "codes": codes[:5]}

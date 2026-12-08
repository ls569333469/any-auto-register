import json
import re
import time
from uuid import UUID

import requests
from urllib3.util import Timeout
from services.mail_reader import limiter


class ReaderError(RuntimeError):
    def __init__(self, code, message, status=None):
        super().__init__(message)
        self.code, self.status = code, status


def credential_line(email, token, client_id):
    try:
        if str(UUID(client_id)).lower() != client_id.lower():
            raise ValueError()
    except (ValueError, TypeError, AttributeError):
        raise ReaderError("reader_credential_unsupported", "Reader client_id 须为 GUID") from None
    if not re.fullmatch(r"[^\s|@]+@[^\s|@]+\.[^\s|@]+", email or "") or not str(token).startswith("M.") or any(c in str(token) for c in "|\r\n\t "):
        raise ReaderError("reader_credential_unsupported", "Reader 需要有效邮箱和 M. 类型 OAuth token")
    return f"{email}||{token}|{client_id}"


class MicrosoftReaderClient:
    def __init__(self, config, *, checkpoint=lambda: None, sleep=time.sleep):
        self.config, self.checkpoint, self.sleep = config, checkpoint, sleep
        self.session = requests.Session()
        self.session.trust_env = False

    def close(self):
        self.session.close()

    def request(self, endpoint, body, deadline):
        for attempt in range(3):
            if not limiter.acquire(self.config.base_url, self.config.key, endpoint, deadline, self.checkpoint, self.sleep):
                raise ReaderError("reader_rate_limited", "Reader 配额等待超过本轮剩余预算")
            self.checkpoint()
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise ReaderError("reader_timeout", "Reader 请求总预算已用尽")
            try:
                with self.session.post(self.config.base_url + "/" + endpoint, json=body,
                        headers={"Authorization": "Bearer " + self.config.key, "Accept": "application/json"},
                        timeout=Timeout(total=remaining, connect=min(5, remaining), read=min(15, remaining)), allow_redirects=False, stream=True) as response:
                    status = response.status_code
                    if status in {429, 503}:
                        try:
                            delay = float(response.headers.get("Retry-After", "1"))
                            if not 0 < delay <= 3600:
                                delay = 1
                        except (ValueError, TypeError):
                            delay = 1
                        if attempt < 2 and time.monotonic() + delay < deadline:
                            self.sleep(delay)
                            continue
                        raise ReaderError("reader_rate_limited" if status == 429 else "reader_busy", "Reader 限流或服务繁忙", status)
                    if status != 200:
                        code = {400: "reader_credential_unsupported", 401: "reader_key_invalid", 502: "reader_upstream_error"}.get(status, "reader_upstream_error")
                        raise ReaderError(code, {401: "Reader API Key 无效", 400: "Reader 拒绝请求格式"}.get(status, "Reader 上游读取失败"), status)
                    content = bytearray()
                    for chunk in response.iter_content(16384):
                        self.checkpoint()
                        if time.monotonic() >= deadline:
                            raise ReaderError("reader_timeout", "Reader 请求总预算已用尽")
                        content.extend(chunk)
                        if len(content) > 2 * 1024 * 1024:
                            raise ReaderError("reader_response_too_large", "Reader 邮件响应超过本系统 2 MiB 限制")
                    try:
                        value = json.loads(content)
                    except (ValueError, UnicodeError):
                        raise ReaderError("reader_invalid_response", "Reader 返回非 JSON 响应") from None
                    if not isinstance(value, dict):
                        raise ReaderError("reader_invalid_response", "Reader 响应结构错误")
                    return value
            except requests.Timeout:
                raise ReaderError("reader_timeout", "Reader 读取超时") from None
            except requests.RequestException:
                raise ReaderError("reader_unreachable", "Reader 连接失败") from None

    @staticmethod
    def messages(result, folder):
        if result.get("success") is not True or result.get("folder") != folder or not isinstance(result.get("messages"), list):
            raise ReaderError("reader_invalid_response", "Reader 邮件列表失败或结构不符合契约")
        messages = result["messages"]
        for m in messages:
            if not isinstance(m, dict) or not isinstance(m.get("id"), str) or not m["id"]:
                raise ReaderError("reader_invalid_response", "Reader 邮件 ID 缺失")
            for key in ("subject", "fromName", "fromAddress", "preview"):
                if key in m and not isinstance(m[key], str):
                    raise ReaderError("reader_invalid_response", "Reader 列表字段类型错误")
            if m.get("date") is not None and not isinstance(m["date"], str):
                raise ReaderError("reader_invalid_response", "Reader 邮件日期类型错误")
        return messages

    def initialize(self, line, email, deadline, limit=50):
        result = self.request("accounts", {"lines": [line], "folder": "inbox", "limit": limit}, deadline)
        rows = result.get("accounts")
        if not isinstance(rows, list) or len(rows) != 1 or not isinstance(rows[0], dict) or str(rows[0].get("email", "")).lower() != email.lower():
            raise ReaderError("reader_invalid_response", "Reader 初始化结果与测试邮箱不符")
        if rows[0].get("success") is False:
            raise ReaderError("reader_upstream_error", "Reader 邮箱初始化失败，授权或上游读取需检查")
        return self.messages(rows[0], "inbox")

    def folder(self, line, folder, deadline):
        return self.messages(self.request("folder", {"line": line, "folder": folder, "limit": 50}, deadline), folder)

    def message(self, line, message_id, deadline):
        data = self.request("message", {"line": line, "id": message_id}, deadline)
        message = data.get("message")
        if data.get("success") is not True or not isinstance(message, dict) or message.get("id") != message_id:
            raise ReaderError("reader_invalid_response", "Reader 正文响应结构或 ID 错误")
        if not any(isinstance(message.get(k), str) for k in ("text", "html")):
            raise ReaderError("reader_invalid_response", "Reader 正文缺失")
        return message

import re
import time
from datetime import datetime
from html import unescape

from core.base_mailbox import BaseMailbox, MailboxAccount
from core import microsoft_mailbox_pool as pool
from services.mail_reader.client import MicrosoftReaderClient, ReaderError, credential_line
from services.mail_reader.config import load_config


class MicrosoftReaderMailbox(BaseMailbox):
    supports_fixed_address = True
    strict_baseline = True

    def __init__(self, config=None, timeout=120):
        self.config = config or load_config()
        self.timeout = max(1, int(timeout or 120))
        self.client = MicrosoftReaderClient(self.config, checkpoint=self._checkpoint, sleep=self._sleep_with_checkpoint)
        self._baselines = {}

    def _account(self, row, fixed=False):
        try:
            credential_line(row["email"], row["refresh_token"], row["client_id"])
        except Exception:
            pool.finish(row["id"], row["claim_id"], None if fixed else "available")
            raise
        account = MailboxAccount(row["email"], str(row["id"]), {
            "provider": "microsoft_reader", "pool_account_id": row["id"], "claim_id": row["claim_id"],
            "account_type": "microsoft_oauth", "config_revision": self.config.revision, "fixed_read": fixed,
        })
        self.last_account = account
        return account

    def get_email(self):
        return self._account(pool.claim(wanted_type="microsoft_oauth", reader=True))

    def resolve_existing_address(self, email):
        return self._account(pool.claim(email=email, wanted_type="microsoft_oauth", reader=True), fixed=True)

    def restore_account(self, account_id, claim_id):
        return self._account(pool.restore(account_id, claim_id))

    def _line(self, account):
        if (account.extra or {}).get("provider") != "microsoft_reader":
            raise ReaderError("reader_credential_invalid", "邮箱服务引用不属于 Reader")
        row = pool.restore(account.account_id, account.extra.get("claim_id"))
        return credential_line(row["email"], row["refresh_token"], row["client_id"])

    def get_registration_message_ids(self, account):
        line = self._line(account)
        deadline, started = time.monotonic() + self.timeout, time.time()
        try:
            inbox = self.client.initialize(line, account.email, deadline)
            ids = set()
            for folder in self.config.folders:
                messages = inbox if folder == "inbox" else self.client.folder(line, folder, deadline)
                if len(messages) >= 50:
                    raise ReaderError("reader_baseline_failed", "Reader 列表达到 50 条，无法确认旧邮件基线完整")
                ids.update(m["id"] for m in messages)
        except Exception:
            # 尚未向平台注册提交地址，按持有者释放；绝不以空基线继续。
            self.client.close()
            self.requeue_account(account)
            raise
        self._baselines[account.account_id] = (ids, started, deadline)
        return ids

    def get_current_ids(self, account):
        return self.get_registration_message_ids(account)

    def export_baseline(self, account):
        ids, started, _ = self._baselines[account.account_id]
        return {"baseline_ids": sorted(ids), "baseline_started_at": started}

    def import_baseline(self, account, ids, started):
        if not isinstance(ids, list) or any(not isinstance(i, str) for i in ids) or not isinstance(started, (int, float)):
            raise ReaderError("reader_baseline_failed", "Reader 基线记录缺失或损坏")
        self._baselines[account.account_id] = (set(ids), started, time.monotonic() + max(0, self.timeout - (time.time() - started)))

    def wait_for_code(self, account, keyword="", timeout=120, before_ids=None, code_pattern=None, **kwargs):
        baseline = self._baselines.get(account.account_id)
        if baseline is None or before_ids is None:
            raise ReaderError("reader_baseline_failed", "Reader 未建立严格基线，拒绝取码")
        ids, started, original_deadline = baseline
        seen = set(before_ids) | ids
        deadline = min(original_deadline, time.monotonic() + max(1, int(timeout)))
        line = self._line(account)
        try:
            while time.monotonic() < deadline:
                self._checkpoint()
                for folder in self.config.folders:
                    messages = self.client.folder(line, folder, deadline)
                    if len(messages) >= 50:
                        raise ReaderError("reader_evidence_insufficient", "Reader 邮件窗口已满，无法确认新邮件覆盖")
                    for m in messages:
                        if m["id"] in seen:
                            continue
                        try:
                            received = datetime.fromisoformat((m.get("date") or "").replace("Z", "+00:00"))
                            if received.tzinfo is None or received.timestamp() < max(started, float(kwargs.get("otp_sent_at") or 0)):
                                continue
                        except (ValueError, TypeError, OverflowError):
                            continue
                        detail = self.client.message(line, m["id"], deadline)
                        text = str(detail.get("text") or "")
                        if not text:
                            html = re.sub(r"(?is)<(script|style)\b.*?</\1>", " ", str(detail.get("html") or ""))
                            text = unescape(re.sub(r"<[^>]+>", " ", html))
                        text = re.sub(r"https?://\S+", " ", text)
                        combined = str(m.get("subject", "")) + " " + text
                        if keyword and keyword.lower() not in combined.lower():
                            continue
                        code = self._safe_extract(combined, code_pattern)
                        if code:
                            return code
                        seen.add(m["id"])
                self._sleep_with_checkpoint(min(self.config.interval, max(0, deadline - time.monotonic())))
            raise ReaderError("reader_code_timeout", "Reader 等待新验证码超时；未返回旧邮件验证码")
        finally:
            self.client.close()


    def requeue_account(self, account):
        pool.finish(account.account_id, (account.extra or {}).get("claim_id"), None if (account.extra or {}).get("fixed_read") else "available")

    def set_account_status(self, account, status):
        pool.finish(account.account_id, (account.extra or {}).get("claim_id"), status)

"""Muse 官网注册执行层，返回 Account 给二代公共任务层保存。"""

from datetime import date
import time
from urllib.parse import urlsplit

from core.base_mailbox import (
    FixedMailboxAddressNotFoundError,
    UnsupportedFixedMailboxAddressError,
    resolve_mailbox_account,
)
from core.base_platform import Account, AccountStatus
from core.proxy_utils import build_playwright_proxy_config
from core.task_runtime import (
    LocalPostSuccessError,
    NonRetryableRegisterError,
    SkipCurrentAttemptRequested,
    StopTaskRequested,
)


KNOWN_BLOCKED_TEXTS = ("你目前无法创建新账户。",)
KNOWN_TOS_TEXTS = ("我们的条款已更新。请重新开始查看条款。",)
KNOWN_WAITLIST_TEXTS = ("你已加入等候名单",)
# 仅用于定位，不据此编造跳转。
KNOWN_EXISTING_ACCOUNT_TEXTS = (
    "已有账号",
    "已经有账户",
    "already have an account",
)
KNOWN_VERIFICATION_TEXTS = (
    "身份核验",
    "安全验证",
    "人机验证",
    "verify you are human",
)


def validate_profile(extra: dict) -> tuple[str, str, date]:
    first = str(extra.get("muse_first_name") or "").strip()
    last = str(extra.get("muse_last_name") or "").strip()
    try:
        birthday = date.fromisoformat(str(extra.get("muse_birthdate") or ""))
    except ValueError:
        raise NonRetryableRegisterError("Muse 需要填写出生日期（YYYY-MM-DD）") from None
    if not first or not last:
        raise NonRetryableRegisterError("Muse 需要填写名和姓")
    if birthday >= date.today():
        raise NonRetryableRegisterError("Muse 出生日期必须早于今天")
    if extra.get("muse_accept_terms") is not True:
        raise NonRetryableRegisterError("请确认 Muse 账户创建条款后提交任务")
    return first, last, birthday


def _visible_text_match(page, texts: tuple[str, ...]) -> str | None:
    for text in texts:
        locator = page.get_by_text(text, exact=True)
        try:
            if locator.is_visible():
                return text
        except Exception:
            continue
    return None


def classify_native_http_error(
    *,
    name: str,
    status: int,
    error_type: str = "",
    official_success: bool = False,
) -> tuple[bool, str, str]:
    """按当前请求和官网错误类型分类。

    返回 (retryable, result_code, message)。
    未知开户结果（尤其是 register-completion）不得自动重试建号。
    """
    typ = str(error_type or "").strip()
    typ_l = typ.lower()
    if official_success:
        return False, "post_success_error", f"Muse 已确认候补后出现错误：{name} HTTP {status}"
    if "registrationblocked" in typ_l or typ_l.endswith("registration_blocked"):
        return False, "registrationBlocked", "Muse 账户创建被拒绝（registrationBlocked），不重试建号"
    if any(token in typ_l for token in ("tos", "terms", "content_version", "content-version")):
        return False, "tos_version", "Muse 提示条款已更新，需要重新开始注册"
    if name == "register-completion" and status == 403:
        return False, "registrationBlocked", "Muse 账户创建被拒绝（HTTP 403），原因未确认，不重试建号"
    if status == 429:
        if name == "register-completion":
            return False, "rate_limited_unknown_completion", f"Muse {name} 返回 HTTP 429，开户结果未知，不重试建号"
        return True, "rate_limited", f"Muse {name} 返回 HTTP 429（限流）"
    if status >= 500:
        if name == "register-completion":
            return False, "server_error_unknown_completion", f"Muse {name} 返回 HTTP {status}，开户结果未知，不重试建号"
        return True, "server_error", f"Muse {name} 返回 HTTP {status}（服务暂态错误）"
    if 400 <= status < 500:
        if name == "confirm-otp":
            return False, "otp_rejected", f"Muse 验证码校验失败（HTTP {status}）"
        if name == "send-otp":
            return False, "otp_send_rejected", f"Muse 发码被拒绝（HTTP {status}）"
        return False, "http_rejected", f"Muse {name} 返回 HTTP {status}，原因未确认"
    return False, "http_error", f"Muse {name} 返回 HTTP {status}，原因未确认"


class MuseRegistrationEngine:
    def __init__(self, platform):
        self.platform = platform
        self.mailbox = platform.mailbox
        self.log = getattr(platform, "_log_fn", lambda message: None)
        self.response_events: list[dict] = []
        self.request_failures: list[str] = []
        self.current_step = ""
        self.official_success = False

    def _set_stage(self, stage: str) -> None:
        self.current_step = stage
        self.platform._last_failure_stage = stage

    def _remember_email(self, address: str) -> None:
        self.platform._last_attempt_email = address

    def checkpoint(self):
        control = self.platform._task_control
        if control is not None:
            control.checkpoint(attempt_id=getattr(self.platform, "_task_attempt_token", None))

    def resolve_mailbox(self, email):
        try:
            return resolve_mailbox_account(self.mailbox, email)
        except (UnsupportedFixedMailboxAddressError, FixedMailboxAddressNotFoundError) as exc:
            raise NonRetryableRegisterError(str(exc)) from exc

    def response_received(self, response):
        parsed = urlsplit(response.url)
        if parsed.hostname != "muse.ai" or not parsed.path.startswith("/api/auth/native/"):
            return
        name = parsed.path.rsplit("/", 1)[-1]
        status = response.status
        error_type = ""
        if status >= 400:
            try:
                payload = response.json()
            except Exception:
                payload = None
            if isinstance(payload, dict):
                error_type = str(payload.get("type") or payload.get("title") or "").strip()
        event = {
            "name": name,
            "status": status,
            "step": self.current_step,
            "error_type": error_type,
        }
        self.response_events.append(event)
        self.log(f"[Muse] {parsed.path} HTTP {status}")

    def request_failed(self, request):
        url = ""
        try:
            url = request.url
        except Exception:
            url = ""
        failure = getattr(request, "failure", None)
        reason = ""
        if callable(failure):
            try:
                info = failure()
                reason = str((info or {}).get("errorText") or info or "")
            except Exception:
                reason = ""
        elif isinstance(failure, dict):
            reason = str(failure.get("errorText") or "")
        host = urlsplit(url).hostname or ""
        summary = f"{host or 'unknown'} {reason}".strip()
        self.request_failures.append(summary)
        if host == "muse.ai" or "/api/auth/" in url:
            self.log(f"[Muse] 请求失败：{summary}")

    def page_diagnostic(self, page) -> str:
        url = ""
        title = ""
        hint = ""
        try:
            url = str(getattr(page, "url", "") or "")
        except Exception:
            url = ""
        try:
            title = str(page.title() or "")
        except Exception:
            title = ""
        for probe in (
            KNOWN_WAITLIST_TEXTS
            + KNOWN_BLOCKED_TEXTS
            + KNOWN_TOS_TEXTS
            + KNOWN_EXISTING_ACCOUNT_TEXTS
            + KNOWN_VERIFICATION_TEXTS
        ):
            if _visible_text_match(page, (probe,)):
                hint = probe
                break
        parts = [part for part in (f"url={url}" if url else "", f"title={title}" if title else "", f"可见提示={hint}" if hint else "") if part]
        return "；".join(parts) if parts else "无页面诊断信息"

    def raise_if_known_stop_page(self, page) -> None:
        if text := _visible_text_match(page, KNOWN_EXISTING_ACCOUNT_TEXTS):
            raise NonRetryableRegisterError(f"Muse 页面提示已有账号（{text}），已停止，未编造跳转")
        if text := _visible_text_match(page, KNOWN_VERIFICATION_TEXTS):
            raise NonRetryableRegisterError(f"Muse 页面出现核验提示（{text}），已停止，需人工处理")

    def current_step_http_errors(self) -> list[dict]:
        return [
            event
            for event in self.response_events
            if event.get("step") == self.current_step and int(event.get("status") or 0) >= 400
        ]

    def wait_for(self, page, predicate, step: str, timeout: int = 45):
        self._set_stage(step)
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            self.checkpoint()
            try:
                ready = bool(predicate())
            except Exception:
                ready = False
            if ready:
                return
            if text := _visible_text_match(page, KNOWN_BLOCKED_TEXTS):
                raise NonRetryableRegisterError("Muse 账户创建被拒绝（HTTP 403），原因未确认")
            if text := _visible_text_match(page, KNOWN_TOS_TEXTS):
                raise NonRetryableRegisterError("Muse 提示条款已更新，需要重新开始注册")
            self.raise_if_known_stop_page(page)
            for event in self.current_step_http_errors():
                retryable, code, message = classify_native_http_error(
                    name=str(event.get("name") or ""),
                    status=int(event.get("status") or 0),
                    error_type=str(event.get("error_type") or ""),
                    official_success=self.official_success,
                )
                if retryable:
                    raise RuntimeError(f"{message} [{code}]")
                raise NonRetryableRegisterError(f"{message} [{code}]")
            page.wait_for_timeout(250)
        diagnostic = self.page_diagnostic(page)
        failures = f"；请求失败={self.request_failures[-3:]}" if self.request_failures else ""
        raise TimeoutError(f"Muse {step}超时（{timeout}s）；{diagnostic}{failures}")

    def _finalize_mailbox(self, mailbox_account, status: str) -> None:
        setter = getattr(self.mailbox, "set_account_status", None)
        if callable(setter) and mailbox_account is not None:
            setter(mailbox_account, status)

    def _safe_cleanup(self, mailbox_account, *, specified: bool, official_success: bool) -> None:
        if official_success or specified or mailbox_account is None:
            return
        try:
            self._finalize_mailbox(mailbox_account, "failed")
        except Exception as cleanup_exc:
            self.log(f"[Muse] 邮箱收尾失败，已保留原始错误：{type(cleanup_exc).__name__}")

    def run(self, *, email=None) -> Account:
        from playwright.sync_api import Error, sync_playwright

        first, last, birthday = validate_profile(self.platform.config.extra)
        if self.mailbox is None:
            raise NonRetryableRegisterError("Muse 未配置邮箱适配器")
        self.checkpoint()
        specified = bool(str(email or "").strip())
        mailbox_account = None
        official_success = False
        browser = None
        self._set_stage("mailbox_resolve")
        try:
            mailbox_account = self.resolve_mailbox(email)
            address = mailbox_account.email
            self._remember_email(address)
            if specified and email.strip().lower() != address.lower():
                raise NonRetryableRegisterError("指定邮箱与邮箱池本次分配地址不一致，未向官网提交")
            self._set_stage("mailbox_baseline")
            before_ids = self.mailbox.get_current_ids(mailbox_account)
            self.log("[Muse] 已准备收件箱")
            self._set_stage("browser_launch")
            with sync_playwright() as playwright:
                options = {"headless": self.platform.config.executor_type == "headless"}
                proxy = build_playwright_proxy_config(self.platform.config.proxy)
                if proxy:
                    options["proxy"] = proxy
                try:
                    browser = playwright.chromium.launch(**options)
                    context = browser.new_context(locale="zh-CN")
                    page = context.new_page()
                    page.set_default_timeout(15000)
                    page.on("response", self.response_received)
                    page.on("requestfailed", self.request_failed)
                    try:
                        page.goto("https://muse.ai/", wait_until="domcontentloaded", timeout=60000)
                    except Error as exc:
                        if "ERR_ABORTED" not in str(exc) and "ERR_EMPTY_RESPONSE" not in str(exc):
                            raise
                    self.wait_for(
                        page,
                        lambda: page.get_by_role("textbox", name="手机号或邮箱", exact=True).is_visible(),
                        "打开注册页",
                    )
                    page.get_by_role("textbox", name="手机号或邮箱", exact=True).fill(address)
                    sent_at = time.time()
                    page.get_by_role("button", name="继续", exact=True).click()
                    code_field = page.get_by_role("textbox", name="6 位数安全码", exact=True)
                    self.wait_for(page, code_field.is_visible, "发送验证码")
                    self.log("[Muse] 等待邮箱验证码")
                    self._set_stage("wait_otp")
                    code = self.mailbox.wait_for_code(
                        mailbox_account,
                        keyword="",
                        before_ids=before_ids,
                        timeout=self.platform.get_mailbox_otp_timeout(180),
                        otp_sent_at=sent_at,
                    )
                    self.checkpoint()
                    code_field.fill(code)
                    first_field = page.get_by_role("textbox", name="名", exact=True)
                    self.wait_for(page, first_field.is_visible, "验证邮箱")
                    first_field.fill(first)
                    page.get_by_role("textbox", name="姓", exact=True).fill(last)
                    for label, option in (
                        ("年", str(birthday.year)),
                        ("月", f"{birthday.month} 月"),
                        ("日", str(birthday.day)),
                    ):
                        self.checkpoint()
                        page.get_by_role("combobox", name=label, exact=True).click()
                        page.get_by_role("option", name=option, exact=True).click()
                    expected = [str(birthday.year), f"{birthday.month} 月", str(birthday.day)]
                    actual = page.get_by_role("combobox").all_text_contents()
                    if [value.strip() for value in actual] != expected:
                        raise NonRetryableRegisterError("Muse 出生日期填写核验失败，未提交开户")
                    self.log("[Muse] 姓名与出生日期已填写并核验，提交账户创建")
                    page.get_by_role("button", name="确认", exact=True).click()
                    self.wait_for(
                        page,
                        lambda: page.get_by_text("你已加入等候名单", exact=True).is_visible(),
                        "确认候补结果",
                        timeout=60,
                    )
                    official_success = True
                    self.official_success = True
                    self.log("[Muse] 已加入等候名单")
                    local_stage = "mailbox_finalize"
                    self._set_stage(local_stage)
                    cookies = []
                    landing_url = ""
                    try:
                        self._finalize_mailbox(mailbox_account, "used")
                    except Exception as exc:
                        raise LocalPostSuccessError(
                            f"官网已加入等候名单，但邮箱状态更新失败：{type(exc).__name__}",
                            account=None,
                            stage="mailbox_finalize",
                        ) from exc
                    local_stage = "credential_collection"
                    self._set_stage(local_stage)
                    try:
                        cookies = context.cookies()
                        landing_url = page.url
                    except Exception as exc:
                        account = Account(
                            platform="muse",
                            email=address,
                            password="",
                            status=AccountStatus.WAITLISTED,
                            extra={
                                "registration_stage": "waitlisted",
                                "registration_transport": "browser",
                                "cookies": [],
                                "landing_url": landing_url,
                                "first_name": first,
                                "last_name": last,
                                "local_incomplete_step": "credential_collection",
                            },
                        )
                        raise LocalPostSuccessError(
                            f"官网已加入等候名单，但本地凭证收集失败：{type(exc).__name__}",
                            account=account,
                            stage="credential_collection",
                        ) from exc
                    return Account(
                        platform="muse",
                        email=address,
                        password="",
                        status=AccountStatus.WAITLISTED,
                        extra={
                            "registration_stage": "waitlisted",
                            "registration_transport": "browser",
                            "cookies": cookies,
                            "landing_url": landing_url,
                            "first_name": first,
                            "last_name": last,
                        },
                    )
                finally:
                    if browser is not None:
                        try:
                            browser.close()
                        except Exception:
                            pass
        except LocalPostSuccessError as exc:
            if exc.account is None and mailbox_account is not None:
                exc.account = Account(
                    platform="muse",
                    email=mailbox_account.email,
                    password="",
                    status=AccountStatus.WAITLISTED,
                    extra={
                        "registration_stage": "waitlisted",
                        "registration_transport": "browser",
                        "local_incomplete_step": exc.stage,
                        "first_name": first,
                        "last_name": last,
                    },
                )
            raise
        except (StopTaskRequested, SkipCurrentAttemptRequested):
            raise
        except Exception:
            self._safe_cleanup(
                mailbox_account,
                specified=specified,
                official_success=official_success,
            )
            raise

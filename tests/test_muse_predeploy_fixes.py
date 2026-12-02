"""部署前 P1/P2 修正的针对性隔离测试。不访问官网，不发真实邮件。"""

from __future__ import annotations

import json
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlmodel import Session, select

from api import accounts as accounts_api
from api import tasks as tasks_module
from core.base_mailbox import MailboxAccount, UnsupportedFixedMailboxAddressError, resolve_mailbox_account
from core.base_platform import Account, AccountStatus, RegisterConfig
from core.db import AccountModel, engine, init_db
from core.registry import load_all
from core.plugin_catalog import load_catalog
from core.task_runtime import (
    LocalPostSuccessError,
    NonRetryableRegisterError,
    SkipCurrentAttemptRequested,
    StopTaskRequested,
)
from platforms.chatgpt.plugin import ChatGPTPlatform
from platforms.icloud.plugin import ICloudPlatform
from platforms.muse.plugin import MusePlatform
from platforms.muse.registration_engine import (
    MuseRegistrationEngine,
    classify_native_http_error,
    validate_profile,
)


PROFILE = {
    "muse_first_name": "Haruto",
    "muse_last_name": "Tanaka",
    "muse_birthdate": "1990-01-01",
    "muse_accept_terms": True,
}


class _LifecycleMailbox:
    supports_fixed_address = False

    def __init__(self):
        self.statuses: list[str] = []
        self.claimed = False
        self.fail_baseline = False
        self.fail_cleanup = False

    def get_email(self):
        self.claimed = True
        return MailboxAccount(email="claimed-user@example.test", account_id="1")

    def get_current_ids(self, account):
        if self.fail_baseline:
            raise RuntimeError("baseline-read-failed")
        return set()

    def wait_for_code(self, *args, **kwargs):
        raise RuntimeError("should not wait for real mail")

    def set_account_status(self, account, status):
        if self.fail_cleanup:
            raise RuntimeError("cleanup-failed")
        self.statuses.append(status)


def test_p11_muse_single_check_keeps_waitlisted(monkeypatch):
    load_all()
    init_db()
    with Session(engine) as session:
        row = AccountModel(
            platform="muse",
            email="waitlisted-user@example.test",
            password="",
            status="waitlisted",
            extra_json="{}",
        )
        session.add(row)
        session.commit()
        account_id = row.id
    accounts_api._do_check(account_id)
    with Session(engine) as session:
        saved = session.get(AccountModel, account_id)
        assert saved.status == "waitlisted"
    assert MusePlatform.supports_validity_check is False
    assert ChatGPTPlatform.supports_validity_check is True
    assert ICloudPlatform.supports_validity_check is True
    plugin = ChatGPTPlatform(config=RegisterConfig())
    # 保持 GPT 检测入口可用，不改成未支持。
    assert hasattr(plugin, "check_valid")
    assert plugin.supports_validity_check is True


def test_p12_mailbox_baseline_failure_is_cleaned_and_original_error_kept():
    platform = MusePlatform(config=RegisterConfig(executor_type="headless", extra=PROFILE), mailbox=_LifecycleMailbox())
    platform.mailbox.fail_baseline = True
    platform.mailbox.fail_cleanup = True
    logs = []
    platform._log_fn = logs.append
    with pytest.raises(RuntimeError, match="baseline-read-failed"):
        MuseRegistrationEngine(platform).run()
    assert platform.mailbox.claimed is True
    assert platform.mailbox.statuses == []
    assert any("邮箱收尾失败" in item for item in logs)
    assert platform._last_attempt_email == "claimed-user@example.test"


def test_p12_stop_and_skip_do_not_mark_failed():
    mailbox = _LifecycleMailbox()
    platform = MusePlatform(config=RegisterConfig(executor_type="headless", extra=PROFILE), mailbox=mailbox)

    def fake_ids(account):
        raise StopTaskRequested("任务已手动停止")

    mailbox.get_current_ids = fake_ids
    with pytest.raises(StopTaskRequested):
        MuseRegistrationEngine(platform).run()
    # 自动领取且尚未向官网提交：回收为 available，且不写 failed
    assert mailbox.statuses == ["available"]

    mailbox = _LifecycleMailbox()
    platform = MusePlatform(config=RegisterConfig(executor_type="headless", extra=PROFILE), mailbox=mailbox)
    mailbox.get_current_ids = lambda account: (_ for _ in ()).throw(SkipCurrentAttemptRequested("已手动跳过当前账号"))
    with pytest.raises(SkipCurrentAttemptRequested):
        MuseRegistrationEngine(platform).run()
    assert mailbox.statuses == ["available"]


def test_p13_and_p15_save_failure_does_not_reregister_and_history_has_task_id():
    load_all()
    load_catalog()
    app = FastAPI()
    app.include_router(tasks_module.router, prefix="/api")
    calls = {"register": 0, "logs": []}
    result = Account(
        platform="muse",
        email="persist-user@example.test",
        password="",
        status=AccountStatus.WAITLISTED,
        extra={"registration_stage": "waitlisted"},
    )

    def fake_run(self, email=None):
        calls["register"] += 1
        self.platform._last_attempt_email = result.email
        self.platform._last_failure_stage = "account_persist"
        return result

    def boom(account):
        raise RuntimeError("disk-full")

    def capture_log(*args, **kwargs):
        calls["logs"].append((args, kwargs))

    with (
        patch("core.shifter.prepare_task_exit", return_value={"ok": True, "provider": "manual", "use_shifter": False, "proxy_url": None, "safe": {}}),
        patch("core.base_mailbox.create_mailbox", return_value=_LifecycleMailbox()),
        patch("core.proxy_pool.proxy_pool.get_next", return_value=None),
        patch("platforms.muse.registration_engine.MuseRegistrationEngine.run", fake_run),
        patch("core.db.save_account", side_effect=boom),
        patch("api.tasks._save_task_log", side_effect=capture_log),
        patch("api.tasks._auto_upload_integrations"),
    ):
        response = TestClient(app).post(
            "/api/tasks/register",
            json={"platform": "muse", "executor_type": "headed", "extra": PROFILE, "register_retry_times": 2},
        )
        assert response.status_code == 200
        task_id = response.json()["task_id"]
        snapshot = TestClient(app).get(f"/api/tasks/{task_id}").json()
    assert snapshot["status"] == "done"
    assert snapshot["success"] == 0
    assert calls["register"] == 1
    assert len(calls["logs"]) == 1
    args, kwargs = calls["logs"][0]
    assert args[1] == "persist-user@example.test"
    assert args[2] == "failed"
    detail = kwargs.get("detail") or {}
    assert detail["task_id"] == task_id
    assert detail["stage"] == "account_persist"
    assert "候补" in kwargs.get("error", args[3] if len(args) > 3 else "") or "本地保存失败" in (kwargs.get("error") or "")


def test_p13_local_post_success_does_not_reregister():
    load_all()
    load_catalog()
    app = FastAPI()
    app.include_router(tasks_module.router, prefix="/api")
    calls = {"register": 0}
    account = Account(platform="muse", email="cookie-user@example.test", password="", status=AccountStatus.WAITLISTED)

    def fake_run(self, email=None):
        calls["register"] += 1
        self.platform._last_attempt_email = account.email
        raise LocalPostSuccessError("官网已加入等候名单，但本地凭证收集失败：RuntimeError", account=account, stage="credential_collection")

    saved = []
    with (
        patch("core.shifter.prepare_task_exit", return_value={"ok": True, "provider": "manual", "use_shifter": False, "proxy_url": None, "safe": {}}),
        patch("core.base_mailbox.create_mailbox", return_value=_LifecycleMailbox()),
        patch("core.proxy_pool.proxy_pool.get_next", return_value=None),
        patch("platforms.muse.registration_engine.MuseRegistrationEngine.run", fake_run),
        patch("core.db.save_account", side_effect=lambda acc: saved.append(acc) or acc),
        patch("api.tasks._auto_upload_integrations"),
    ):
        response = TestClient(app).post(
            "/api/tasks/register",
            json={"platform": "muse", "executor_type": "headed", "extra": PROFILE, "register_retry_times": 2},
        )
        task_id = response.json()["task_id"]
        snapshot = TestClient(app).get(f"/api/tasks/{task_id}").json()
    assert calls["register"] == 1
    assert snapshot["success"] == 0
    assert saved and saved[0].email == "cookie-user@example.test"
    assert any("凭证收集失败" in item for item in snapshot["logs"])


def test_p14_http_errors_are_classified_and_do_not_pollute_next_step():
    blocked = classify_native_http_error(name="register-completion", status=403, error_type="registrationBlocked")
    assert blocked[0] is False and blocked[1] == "registrationBlocked"
    tos = classify_native_http_error(name="restart", status=409, error_type="tos_content_version")
    assert tos[0] is False and tos[1] == "tos_version"
    limited = classify_native_http_error(name="send-otp", status=429)
    assert limited[0] is True and limited[1] == "rate_limited"
    unknown = classify_native_http_error(name="register-completion", status=502)
    assert unknown[0] is False and unknown[1] == "server_error_unknown_completion"
    after = classify_native_http_error(name="register-completion", status=500, official_success=True)
    assert after[0] is False and after[1] == "post_success_error"

    engine = MuseRegistrationEngine(SimpleNamespace(mailbox=None, _log_fn=lambda m: None, _task_control=None, config=RegisterConfig()))
    engine.response_events = [
        {"name": "send-otp", "status": 403, "step": "发送验证码", "error_type": ""},
    ]
    engine.current_step = "验证邮箱"
    assert engine.current_step_http_errors() == []

    class _Page:
        url = "https://muse.ai/unknown"
        def title(self):
            return "Unknown"
        def get_by_text(self, text, exact=True):
            locator = MagicMock()
            locator.is_visible.return_value = False
            return locator
        def wait_for_timeout(self, _ms):
            return None

    with pytest.raises(TimeoutError) as exc:
        engine.wait_for(_Page(), lambda: False, "未知页", timeout=0)
    assert "未知页超时" in str(exc.value)
    assert "url=https://muse.ai/unknown" in str(exc.value)


def test_p22_existing_account_and_verification_stop_without_guessing():
    engine = MuseRegistrationEngine(SimpleNamespace(mailbox=None, _log_fn=lambda m: None, _task_control=None, config=RegisterConfig()))

    class _Page:
        def __init__(self, visible):
            self.visible = visible
        def get_by_text(self, text, exact=True):
            locator = MagicMock()
            locator.is_visible.return_value = text in self.visible
            return locator

    with pytest.raises(NonRetryableRegisterError, match="已有账号"):
        engine.raise_if_known_stop_page(_Page({"已有账号"}))
    with pytest.raises(NonRetryableRegisterError, match="核验"):
        engine.raise_if_known_stop_page(_Page({"身份核验"}))


def test_p23_real_muse_plugin_path_passes_derived_snapshot_to_launch(monkeypatch):
    captured = {}

    class _Browser:
        def new_context(self, locale=None):
            captured["locale"] = locale
            context = MagicMock()
            page = MagicMock()
            page.url = "https://muse.ai/access"
            page.get_by_role.return_value = page
            page.get_by_text.return_value = page
            page.is_visible.return_value = True
            page.all_text_contents.return_value = ["1990", "1 月", "1"]
            context.new_page.return_value = page
            context.cookies.return_value = [{"name": "session", "value": "cookie"}]
            captured["page"] = page
            return context
        def close(self):
            captured["closed"] = True

    class _Chromium:
        def launch(self, **options):
            captured["launch"] = options
            return _Browser()

    class _Playwright:
        chromium = _Chromium()
        def __enter__(self):
            return self
        def __exit__(self, *args):
            return False

    mailbox = _LifecycleMailbox()
    platform = MusePlatform(
        config=RegisterConfig(executor_type="headless", proxy="http://customer-demoUser-sid-abc-ttl-180:x@p.shifter.io:443", extra=PROFILE),
        mailbox=mailbox,
    )
    platform.get_mailbox_otp_timeout = lambda default=180: 1
    mailbox.wait_for_code = lambda *args, **kwargs: "123456"

    monkeypatch.setattr("playwright.sync_api.sync_playwright", lambda: _Playwright())
    # predicate loop: wait_for should succeed because is_visible True
    account = MuseRegistrationEngine(platform).run()
    assert account.status is AccountStatus.WAITLISTED
    assert "proxy" in captured["launch"]
    assert captured["locale"] == "zh-CN"
    assert mailbox.statuses == ["used"]
    assert account.extra["registration_transport"] == "browser"


def test_p21_outlook_fixed_address_contract_only():
    class _Outlook:
        supports_fixed_address = True

        def resolve_existing_address(self, email):
            return MailboxAccount(email=email, account_id="9", extra={"provider": "microsoft"})

        def get_email(self):
            raise AssertionError("指定地址不得改走生成")

    resolved = resolve_mailbox_account(_Outlook(), "outlook-user@example.test")
    assert resolved.email == "outlook-user@example.test"
    assert resolved.extra["provider"] == "microsoft"

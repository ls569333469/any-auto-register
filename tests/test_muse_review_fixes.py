"""Codex 00:36 五项最小修法的边界回归。不访问官网，不发真实邮件，不外泄凭证。"""

from __future__ import annotations

import json
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlmodel import Session, select

from api import tasks as tasks_module
from core.base_mailbox import MailboxAccount, OutlookMailbox
from core.base_platform import Account, AccountStatus, RegisterConfig
from core.db import AccountModel, OutlookAccountModel, TaskRunModel, engine, init_db
from core.plugin_catalog import load_catalog
from core.registry import load_all
from core.task_runtime import (
    NonRetryableRegisterError,
    ProxySessionExpiredError,
    SkipCurrentAttemptRequested,
    StopTaskRequested,
    sanitize_page_url,
)
from platforms.muse.plugin import MusePlatform
from platforms.muse.registration_engine import MuseRegistrationEngine

from tests.test_muse_predeploy_fixes import PROFILE, _LifecycleMailbox


class _Clock:
    def __init__(self, value: float = 0.0):
        self.value = value

    def __call__(self) -> float:
        return self.value


class _FakeRequest:
    def __init__(self, url: str, failure=None):
        self.url = url
        self.failure = failure


class _FakeResponse:
    def __init__(self, name: str, status: int, request=None, payload=None, query=""):
        suffix = f"?{query}" if query else ""
        self.url = f"https://muse.ai/api/auth/native/{name}{suffix}"
        self.status = status
        self.request = request
        self._payload = payload

    def json(self):
        if self._payload is None:
            raise ValueError("no-json")
        return self._payload


class _DiagPage:
    def __init__(self, url: str, visible=None):
        self.url = url
        self.visible = set(visible or ())
        self.delayed = None

    def title(self):
        return "Muse"

    def get_by_text(self, text, exact=True):
        locator = MagicMock()
        locator.is_visible.return_value = text in self.visible
        return locator

    def wait_for_timeout(self, _ms):
        if self.delayed:
            self.delayed()
            self.delayed = None


def _engine(logs=None):
    return MuseRegistrationEngine(
        SimpleNamespace(
            mailbox=None,
            _log_fn=(logs.append if logs is not None else (lambda m: None)),
            _task_control=None,
            config=RegisterConfig(),
        )
    )


def test_sanitize_page_url_strips_query_fragment_and_userinfo():
    assert (
        sanitize_page_url("https://muse.ai/callback?code=DUMMY_SECRET#frag=1")
        == "https://muse.ai/callback"
    )
    assert (
        sanitize_page_url("https://user:proxy-pass@muse.ai:443/path?token=ABC#x")
        == "https://muse.ai:443/path"
    )
    assert sanitize_page_url("") == ""


def test_http_errors_bind_to_action_not_later_step():
    engine = _engine()
    page = _DiagPage("https://muse.ai/join")

    def click_forbidden():
        request = _FakeRequest("https://muse.ai/api/auth/native/register-completion")
        engine.request_started(request)
        engine.response_received(
            _FakeResponse("register-completion", 403, request=request, payload={"type": "registrationBlocked"})
        )

    with pytest.raises(NonRetryableRegisterError, match="不重试建号"):
        engine.perform_and_wait(page, "确认候补结果", click_forbidden, lambda: False, timeout=2)

    for status, needle in ((429, "开户结果未知"), (502, "开户结果未知")):
        fresh = _engine()

        def click(status=status):
            request = _FakeRequest("https://muse.ai/api/auth/native/register-completion")
            fresh.request_started(request)
            fresh.response_received(_FakeResponse("register-completion", status, request=request))

        with pytest.raises(NonRetryableRegisterError, match=needle):
            fresh.perform_and_wait(page, "确认候补结果", click, lambda: False, timeout=2)


def test_delayed_old_response_is_ignored_and_waitlist_wins_over_error():
    engine = _engine()
    page = _DiagPage("https://muse.ai/join")

    # 先发出上一阶段请求，响应故意拖到下一阶段才到。
    engine.begin_step("发送验证码")
    stale_request = _FakeRequest("https://muse.ai/api/auth/native/register-completion")
    engine.request_started(stale_request)
    stale_id = engine.current_action_id

    ready = {"ok": False}

    def arrive_late():
        engine.response_received(
            _FakeResponse("register-completion", 403, request=stale_request, payload={"type": "registrationBlocked"})
        )
        ready["ok"] = True

    page.delayed = arrive_late
    engine.perform_and_wait(page, "验证邮箱", lambda: None, lambda: ready["ok"], timeout=3)
    assert stale_id != engine.current_action_id
    assert engine.current_action_http_errors() == []
    assert engine.response_events[0]["action_id"] == stale_id

    # predicate（候补文案）与当前动作错误同时满足时，仍按官网成功口径。
    win = _engine()
    listed = _DiagPage("https://muse.ai/join", visible={"你已加入等候名单"})

    def click_and_error():
        request = _FakeRequest("https://muse.ai/api/auth/native/register-completion")
        win.request_started(request)
        win.response_received(_FakeResponse("register-completion", 403, request=request))

    win.perform_and_wait(listed, "确认候补结果", click_and_error, lambda: True, timeout=2)


def test_proxy_ttl_virtual_clock_ends_round_without_changing_sid():
    engine = _engine()
    clock = _Clock(10.0)
    engine.platform._ttl_clock = clock
    engine.platform._proxy_deadline = 190.0
    engine.checkpoint()
    clock.value = 190.0
    with pytest.raises(ProxySessionExpiredError, match="未更换 sid"):
        engine.checkpoint()

    page = _DiagPage("https://muse.ai/join")
    waiting = _engine()
    clock2 = _Clock(0.0)
    waiting.platform._ttl_clock = clock2
    waiting.platform._proxy_deadline = 5.0
    page.delayed = lambda: setattr(clock2, "value", 5.0)
    with pytest.raises(ProxySessionExpiredError, match="已结束本轮"):
        waiting.wait_for(page, lambda: False, "发送验证码", timeout=3)

    from core.base_mailbox import BaseMailbox

    class _TtlMailbox(BaseMailbox):
        def get_email(self):
            return MailboxAccount(email="ttl-user@example.test")

        def get_current_ids(self, account):
            return set()

        def wait_for_code(self, *args, **kwargs):
            raise RuntimeError("should not wait for real mail")

    mailbox = _TtlMailbox()
    mailbox._ttl_clock = _Clock(20.0)
    mailbox._proxy_deadline = 20.0
    with pytest.raises(ProxySessionExpiredError):
        mailbox._checkpoint()


def test_tasks_deadline_helper_and_no_sid_reuse_message():
    clock = _Clock(100.0)
    deadline = tasks_module._deadline_from_ttl(180, clock)
    assert deadline == 280.0
    tasks_module._ensure_round_deadline(deadline, clock)
    clock.value = 280.0
    with pytest.raises(ProxySessionExpiredError, match="未更换 sid"):
        tasks_module._ensure_round_deadline(deadline, clock)
    assert tasks_module._deadline_from_ttl(0, clock) is None


def test_save_failure_keeps_recoverable_account_and_reloads_without_reregister():
    load_all()
    load_catalog()
    init_db()
    app = FastAPI()
    app.include_router(tasks_module.router, prefix="/api")
    calls = {"register": 0}
    secret_cookie = "session-cookie-secret"
    dummy_query = "https://muse.ai/callback?code=DUMMY_SECRET#frag=1"
    result = Account(
        platform="muse",
        email="recover-user@example.test",
        password="dummy-pass-not-for-logs",
        status=AccountStatus.WAITLISTED,
        extra={
            "registration_stage": "waitlisted",
            "cookies": [{"name": "sid", "value": secret_cookie}],
            "landing_url": dummy_query,
        },
    )

    def fake_run(self, email=None):
        calls["register"] += 1
        self.platform._last_attempt_email = result.email
        return result

    def boom(account):
        raise RuntimeError("disk-full")

    with (
        patch("core.shifter.prepare_task_exit", return_value={"ok": True, "provider": "manual", "use_shifter": False, "proxy_url": None, "safe": {}}),
        patch("core.base_mailbox.create_mailbox", return_value=_LifecycleMailbox()),
        patch("core.proxy_pool.proxy_pool.get_next", return_value=None),
        patch("platforms.muse.registration_engine.MuseRegistrationEngine.run", fake_run),
        patch("core.db.save_account", side_effect=boom),
        patch("api.tasks._auto_upload_integrations"),
    ):
        response = TestClient(app).post(
            "/api/tasks/register",
            json={"platform": "muse", "executor_type": "headed", "extra": PROFILE, "register_retry_times": 2},
        )
        assert response.status_code == 200
        task_id = response.json()["task_id"]
        snapshot = TestClient(app).get(f"/api/tasks/{task_id}").json()

    assert calls["register"] == 1
    assert snapshot["success"] == 0
    assert snapshot["meta"].get("recoverable_result") is True
    dumped = json.dumps(snapshot, ensure_ascii=False)
    assert "recoverable_account_cipher" not in dumped
    assert secret_cookie not in dumped
    assert "DUMMY_SECRET" not in dumped
    assert "dummy-pass-not-for-logs" not in dumped
    for line in snapshot.get("logs") or []:
        assert secret_cookie not in str(line)
        assert "DUMMY_SECRET" not in str(line)
        assert "dummy-pass-not-for-logs" not in str(line)

    # 模拟进程重启：丢掉内存任务后再读库。
    if task_id in getattr(tasks_module._task_store, "_records", {}):
        tasks_module._task_store._records.pop(task_id, None)
    loaded = tasks_module.load_recoverable_register_result(task_id)
    assert loaded is not None
    assert loaded.email == "recover-user@example.test"
    assert loaded.extra["cookies"][0]["value"] == secret_cookie
    assert loaded.extra["landing_url"] == "https://muse.ai/callback"

    saved = tasks_module.retry_persist_recoverable_register_result(task_id)
    assert saved.email == "recover-user@example.test"
    assert calls["register"] == 1
    with Session(engine) as session:
        row = session.exec(select(AccountModel).where(AccountModel.email == "recover-user@example.test")).first()
        assert row is not None
        assert row.status == "waitlisted"
        task_row = session.get(TaskRunModel, task_id)
        meta = json.loads(task_row.meta_json or "{}")
        assert "recoverable_account_cipher" not in meta

    # 再读公开快照仍不得出现密文或凭证
    public = tasks_module._public_snapshot(tasks_module._get_persisted_task(task_id) or {"id": task_id})
    dumped = json.dumps(public, ensure_ascii=False)
    assert secret_cookie not in dumped
    assert "DUMMY_SECRET" not in dumped


def test_page_diagnostic_and_string_request_failure_are_redacted():
    logs = []
    engine = _engine(logs)
    page = _DiagPage("https://muse.ai/callback?code=DUMMY_SECRET#frag=1", visible={"你已加入等候名单"})
    diagnostic = engine.page_diagnostic(page)
    assert "https://muse.ai/callback" in diagnostic
    assert "DUMMY_SECRET" not in diagnostic
    assert "code=" not in diagnostic
    assert "#" not in diagnostic.split("url=", 1)[-1].split("；", 1)[0]

    engine.request_failed(
        _FakeRequest("https://muse.ai/api/auth/native/send-otp?token=DUMMY_SECRET", failure="ERR_PROXY_CONNECTION_FAILED")
    )
    assert engine.request_failures
    assert "ERR_PROXY_CONNECTION_FAILED" in engine.request_failures[-1]
    assert "DUMMY_SECRET" not in engine.request_failures[-1]
    assert "token=" not in "".join(engine.request_failures)
    assert all("DUMMY_SECRET" not in item for item in logs)

    account = Account(
        platform="muse",
        email="landing-user@example.test",
        password="",
        status=AccountStatus.WAITLISTED,
        extra={"landing_url": sanitize_page_url("https://muse.ai/callback?code=DUMMY_SECRET")},
    )
    blob = json.dumps(account.extra, ensure_ascii=False)
    assert "DUMMY_SECRET" not in blob
    assert account.extra["landing_url"] == "https://muse.ai/callback"


def test_stop_before_submit_releases_auto_claimed_outlook_row():
    init_db()
    with Session(engine) as session:
        existing = session.exec(
            select(OutlookAccountModel).where(OutlookAccountModel.email == "outlook-user@example.test")
        ).first()
        if existing is None:
            row = OutlookAccountModel(
                email="outlook-user@example.test",
                password="dummy-outlook-pass",
                client_id="dummy-client",
                refresh_token="dummy-refresh",
                status="available",
            )
            session.add(row)
            session.commit()
            row_id = row.id
        else:
            existing.status = "available"
            session.add(existing)
            session.commit()
            row_id = existing.id

    def stop_baseline(account):
        raise StopTaskRequested("任务已手动停止")

    class _ClaimedOutlook(OutlookMailbox):
        def __init__(self, account, *args, **kwargs):
            super().__init__(*args, **kwargs)
            self._claimed = account

        def get_email(self):
            return self._claimed

        def get_current_ids(self, account):
            return stop_baseline(account)

    # 先按真实取号口径把临时表行标为 in_use，再走引擎的停止回收。
    with Session(engine) as session:
        row = session.get(OutlookAccountModel, row_id)
        assert row is not None
        row.status = "in_use"
        row.claim_id = "fixture-claim-id"
        session.add(row)
        session.commit()

    claimed = MailboxAccount(email="outlook-user@example.test", account_id=str(row_id),
                             extra={"claim_id": "fixture-claim-id"})
    mailbox = _ClaimedOutlook(claimed)
    mailbox._pool_account_type = ""
    platform = MusePlatform(config=RegisterConfig(executor_type="headless", extra=PROFILE), mailbox=mailbox)
    with pytest.raises(StopTaskRequested):
        MuseRegistrationEngine(platform).run(email=None)
    with Session(engine) as session:
        assert session.get(OutlookAccountModel, row_id).status == "available"

    # 指定地址且未改状态：停止后仍保持原状态，不写 failed。
    with Session(engine) as session:
        row = session.get(OutlookAccountModel, row_id)
        row.status = "available"
        session.add(row)
        session.commit()
    specified = OutlookMailbox()
    platform = MusePlatform(config=RegisterConfig(executor_type="headless", extra=PROFILE), mailbox=specified)
    specified.get_current_ids = stop_baseline
    with pytest.raises(StopTaskRequested):
        MuseRegistrationEngine(platform).run(email="outlook-user@example.test")
    with Session(engine) as session:
        assert session.get(OutlookAccountModel, row_id).status == "available"

    # 已向官网提交后停止：保留 in_use，不盲目回收，不写 failed。
    with Session(engine) as session:
        row = session.get(OutlookAccountModel, row_id)
        row.status = "in_use"
        session.add(row)
        session.commit()
    held = OutlookMailbox()
    muse_engine = MuseRegistrationEngine(
        MusePlatform(config=RegisterConfig(executor_type="headless", extra=PROFILE), mailbox=held)
    )
    muse_engine.submitted_to_site = True
    muse_engine._release_mailbox_on_interrupt(
        MailboxAccount(email="outlook-user@example.test", account_id=str(row_id)),
        specified=False,
        submitted=True,
        official_success=False,
    )
    with Session(engine) as session:
        assert session.get(OutlookAccountModel, row_id).status == "in_use"

    # 无 set_account_status 的供应商（如 YYDS 映射）停止时不能爆炸，也不写 failed。
    class _GenerateOnly:
        def get_email(self):
            return MailboxAccount(email="yyds-user@example.test", account_id="y1")

        def get_current_ids(self, account):
            raise SkipCurrentAttemptRequested("已手动跳过当前账号")

        def wait_for_code(self, *args, **kwargs):
            raise RuntimeError("should not wait for real mail")

    platform = MusePlatform(config=RegisterConfig(executor_type="headless", extra=PROFILE), mailbox=_GenerateOnly())
    with pytest.raises(SkipCurrentAttemptRequested):
        MuseRegistrationEngine(platform).run()

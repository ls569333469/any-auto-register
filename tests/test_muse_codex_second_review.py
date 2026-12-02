"""Codex 二次复核三项最小修法的边界回归。不访问官网，不发真实邮件。"""

from __future__ import annotations

from unittest.mock import patch

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from api import tasks as tasks_module
from core import shifter
from core.plugin_catalog import load_catalog
from core.registry import load_all
from core.task_runtime import ProxySessionExpiredError
from tests.test_muse_review_fixes import PROFILE, _DiagPage, _FakeRequest, _LifecycleMailbox, _engine
from tests.test_shifter_attempt_sid import BASE_URL


class _Clock:
    def __init__(self, value: float = 0.0):
        self.value = value

    def __call__(self) -> float:
        return self.value


def test_prepare_attempt_deadline_counts_probe_time_and_stops_at_original_ttl(monkeypatch):
    clock = _Clock(0.0)

    def fake_check(*, persist=False, proxy_url=None):
        clock.value += 30
        return {"status": shifter.STATUS_OK, "ip": "198.51.100.10", "exit_confirmed": True, "message": ""}

    monkeypatch.setattr(shifter, "check_connectivity", fake_check)
    result = shifter.prepare_attempt_exit(BASE_URL, probe=True, clock=clock)
    assert result["ok"] is True
    assert int(result["ttl"] or 0) == 180
    assert result["ttl_started_at"] == 0.0
    assert result["proxy_deadline"] == 180.0
    assert clock.value == 30.0
    # 探测返回后再起算会得到 210，该项必须被排除。
    assert result["proxy_deadline"] != clock.value + 180
    tasks_module._ensure_round_deadline(result["proxy_deadline"], clock)
    clock.value = 190.0
    with pytest.raises(ProxySessionExpiredError, match="已结束本轮"):
        tasks_module._ensure_round_deadline(result["proxy_deadline"], clock)


def test_prepare_attempt_already_expired_on_return(monkeypatch):
    clock = _Clock(0.0)

    def fake_check(*, persist=False, proxy_url=None):
        clock.value += 200
        return {"status": shifter.STATUS_OK, "ip": "198.51.100.11", "exit_confirmed": True, "message": ""}

    monkeypatch.setattr(shifter, "check_connectivity", fake_check)
    result = shifter.prepare_attempt_exit(BASE_URL, probe=True, clock=clock)
    assert result["proxy_deadline"] == 180.0
    assert clock.value == 200.0
    with pytest.raises(ProxySessionExpiredError):
        tasks_module._ensure_round_deadline(result["proxy_deadline"], clock)


def test_prepare_attempt_returns_final_sid_deadline_after_reallocation(monkeypatch):
    clock = _Clock(0.0)

    def fake_check(*, persist=False, proxy_url=None):
        started = clock.value
        clock.value += 10
        return {"status": shifter.STATUS_OK, "ip": "198.51.100.1", "exit_confirmed": True, "message": ""}

    monkeypatch.setattr(shifter, "check_connectivity", fake_check)
    result = shifter.prepare_attempt_exit(
        BASE_URL,
        last_observed_ip="198.51.100.1",
        probe=True,
        clock=clock,
        max_reallocations=2,
    )
    assert result["ok"] is True
    # 三次探测各耗时 10 秒，最终 sid 起点为 20，期限 200，而不是第一个 sid 的 180。
    assert result["ttl_started_at"] == 20.0
    assert result["proxy_deadline"] == 200.0
    assert clock.value == 30.0


def _submit_completion_boundary(mode: str) -> tuple[dict, dict]:
    load_all()
    load_catalog()
    app = FastAPI()
    app.include_router(tasks_module.router, prefix="/api")
    calls = {"register": 0}

    def fake_run(self, email=None):
        calls["register"] += 1
        self.platform._last_attempt_email = "completion-user@example.test"
        page = _DiagPage("https://muse.ai/join")
        if mode == "timeout":
            self.begin_step("确认候补结果")
            request = _FakeRequest("https://muse.ai/api/auth/native/register-completion")
            self.request_started(request)
            self.wait_for(page, lambda: False, "确认候补结果", timeout=0, action_id=self.current_action_id)
        elif mode == "disconnect":
            self.begin_step("确认候补结果")
            request = _FakeRequest(
                "https://muse.ai/api/auth/native/register-completion",
                failure="ERR_CONNECTION_RESET",
            )
            self.request_started(request)
            self.request_failed(request)
            self.wait_for(page, lambda: False, "确认候补结果", timeout=0, action_id=self.current_action_id)
        elif mode == "click_error":
            def click():
                request = _FakeRequest("https://muse.ai/api/auth/native/register-completion")
                self.request_started(request)
                raise RuntimeError("page crashed after submit")

            self.perform_and_wait(page, "确认候补结果", click, lambda: False, timeout=0)
        else:
            raise AssertionError(mode)
        raise AssertionError("应在真实 wait_for / perform_and_wait 处转为不可重试未知结果")

    with (
        patch("core.shifter.prepare_task_exit", return_value={"ok": True, "provider": "manual", "use_shifter": False, "proxy_url": None, "safe": {}}),
        patch("core.base_mailbox.create_mailbox", return_value=_LifecycleMailbox()),
        patch("core.proxy_pool.proxy_pool.get_next", return_value=None),
        patch("platforms.muse.registration_engine.MuseRegistrationEngine.run", fake_run),
        patch("api.tasks._auto_upload_integrations"),
    ):
        response = TestClient(app).post(
            "/api/tasks/register",
            json={
                "platform": "muse",
                "executor_type": "headed",
                "extra": PROFILE,
                "count": 1,
                "register_retry_times": 2,
            },
        )
        assert response.status_code == 200
        task_id = response.json()["task_id"]
        snapshot = TestClient(app).get(f"/api/tasks/{task_id}").json()
    return calls, snapshot


@pytest.mark.parametrize("mode", ["timeout", "disconnect", "click_error"])
def test_completion_unknown_is_not_retried(mode):
    calls, snapshot = _submit_completion_boundary(mode)
    assert calls["register"] == 1
    assert snapshot["success"] == 0
    logs = "\n".join(str(item) for item in (snapshot.get("logs") or []))
    assert "开户结果未知" in logs
    # 不把批次 status=done 当成开户成功；只确认没有成功计数且未重开。
    assert snapshot["status"] in {"done", "failed"}
    if mode == "disconnect":
        assert "ERR_CONNECTION_RESET" in logs


def test_completion_disconnect_does_not_override_visible_waitlist():
    engine = _engine()
    page = _DiagPage("https://muse.ai/join", visible={"你已加入等候名单"})
    request = _FakeRequest(
        "https://muse.ai/api/auth/native/register-completion",
        failure="ERR_CONNECTION_RESET",
    )
    engine.begin_step("确认候补结果")
    engine.request_started(request)
    engine.request_failed(request)
    engine.wait_for(page, lambda: False, "确认候补结果", timeout=1, action_id=engine.current_action_id)


def test_page_error_before_completion_request_is_not_unknown_result():
    engine = _engine()
    page = _DiagPage("https://muse.ai/join")

    def click():
        raise RuntimeError("locator not ready")

    with pytest.raises(RuntimeError, match="locator not ready"):
        engine.perform_and_wait(page, "确认候补结果", click, lambda: False, timeout=0)
    assert engine.final_submit_issued is False

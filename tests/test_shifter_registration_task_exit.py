"""任务出口的第一性原理：注册和 Muse 模拟按已保存的出口走。"""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlmodel import Session, select

import api.tasks as tasks_module
from api.proxies import router as proxies_router
from api.tasks import RegisterTaskRequest, _run_register, _run_simulation
from core import shifter
from core.config_store import config_store
from core.db import ProxyModel, engine
from core.proxy_pool import ProxyPool, proxy_pool
from core.task_runtime import AttemptOutcome, AttemptResult


SECRET_PROXY = "http://user-name:proxy-pass@p.shifter.io:443"


@pytest.fixture
def client():
    app = FastAPI()
    app.include_router(proxies_router, prefix="/api")
    return TestClient(app)


@pytest.fixture(autouse=True)
def clean_shifter_state(monkeypatch):
    import core.config_store as config_store_module

    original_env = config_store_module._runtime_env_values

    def without_shifter_env():
        values = original_env()
        return {key: value for key, value in values.items() if "shifter" not in str(key).lower()}

    monkeypatch.setattr(config_store_module, "_runtime_env_values", without_shifter_env)
    for key in (
        shifter.KEY_API_TOKEN,
        shifter.KEY_PROXY_URL,
        shifter.KEY_PROVIDER,
        shifter.KEY_LAST_USAGE,
        shifter.KEY_LAST_CHECK,
        shifter.KEY_TASK_EXIT,
    ):
        config_store.set(key, "")
    yield
    for key in (
        shifter.KEY_API_TOKEN,
        shifter.KEY_PROXY_URL,
        shifter.KEY_PROVIDER,
        shifter.KEY_LAST_USAGE,
        shifter.KEY_LAST_CHECK,
        shifter.KEY_TASK_EXIT,
    ):
        config_store.set(key, "")


def _clear_proxies():
    with Session(engine) as session:
        for row in session.exec(select(ProxyModel)).all():
            session.delete(row)
        session.commit()


def _ok_confirm(**_):
    return {
        "ok": True,
        "reason": "",
        "usage": {"status": shifter.STATUS_OK},
        "check": {
            "status": shifter.STATUS_OK,
            "exit_confirmed": True,
            "ip": "203.0.113.10",
            "direct_comparison": {"ip": "198.51.100.20", "same_ip": False},
        },
        "proxy_url": SECRET_PROXY,
    }


def _fail_confirm(reason="用量查询失败"):
    return {
        "ok": False,
        "reason": reason,
        "usage": {"status": shifter.STATUS_ERROR, "message": reason},
        "check": None,
        "proxy_url": None,
    }


def _logs(task_id: str) -> str:
    return "\n".join(tasks_module._task_store.snapshot(task_id).get("logs") or [])


def _add_manual_proxy(url="http://manual-only.example:9000"):
    _clear_proxies()
    with Session(engine) as session:
        session.add(ProxyModel(url=url, is_active=True, success_count=1, fail_count=0))
        session.commit()
    return url


class _FakePlatform:
    last_proxy = None

    def __init__(self, config, mailbox=None):
        self.config = config
        self.mailbox = mailbox
        self._log_fn = None

    def bind_task_control(self, control):
        return None

    def register(self, email=None, password=None):
        _FakePlatform.last_proxy = self.config.proxy
        return SimpleNamespace(email=email or "task-exit@example.com", extra={})


def _derived_from_secret(url: str) -> None:
    parsed = shifter.parse_shifter_proxy_url(url)
    base = shifter.parse_shifter_proxy_url(SECRET_PROXY)
    assert parsed["account_tokens"] == base["account_tokens"]
    assert parsed["flags"].get("sid")
    assert parsed["hostname"] == base["hostname"]


def _patch_register_runtime(monkeypatch):
    monkeypatch.setattr("core.registry.get", lambda platform: _FakePlatform)
    monkeypatch.setattr("core.base_mailbox.create_mailbox", lambda **_: SimpleNamespace())
    monkeypatch.setattr("core.db.save_account", lambda account: account)
    monkeypatch.setattr(tasks_module, "_auto_upload_integrations", lambda *args, **kwargs: None)
    monkeypatch.setattr(
        shifter,
        "check_connectivity",
        lambda **kwargs: {
            "status": shifter.STATUS_OK,
            "exit_confirmed": True,
            "ip": "203.0.113.80",
            "message": "连通性检测成功",
        },
    )


def _run_chatgpt(monkeypatch, **req_kwargs) -> str:
    _patch_register_runtime(monkeypatch)
    _FakePlatform.last_proxy = None
    req = RegisterTaskRequest(platform="chatgpt", count=1, concurrency=1, **req_kwargs)
    task_id = f"task_reg_{id(req)}"
    tasks_module._create_task_record(task_id, req, "manual")
    _run_register(task_id, req)
    return task_id


def test_task_exit_is_independent_of_browse_switch(client):
    assert client.get("/api/proxies/management").json()["task_exit"] == "manual"
    switched = client.put("/api/proxies/management/provider", json={"provider": "shifter"}).json()
    assert switched["provider"] == "shifter"
    assert switched["task_exit"] == "manual"

    saved = client.put("/api/proxies/task-exit", json={"provider": "shifter"})
    body = saved.json()
    assert saved.status_code == 200
    assert body["task_exit"] == "shifter"
    assert body["provider"] == "shifter"
    assert config_store.get(shifter.KEY_TASK_EXIT) == "shifter"
    raw = json.dumps(body)
    assert "proxy-pass" not in raw
    assert SECRET_PROXY not in raw

    client.put("/api/proxies/management/provider", json={"provider": "manual"})
    assert client.get("/api/proxies/management").json()["task_exit"] == "shifter"
    assert client.get("/api/proxies/management").json()["provider"] == "manual"


def test_register_uses_saved_task_exit(monkeypatch):
    manual = _add_manual_proxy()
    shifter.set_task_exit("shifter")
    monkeypatch.setattr(shifter, "confirm_shifter_for_task", _ok_confirm)
    get_next = mock.Mock(return_value=manual)
    monkeypatch.setattr(proxy_pool, "get_next", get_next)
    report_success = mock.Mock()
    monkeypatch.setattr(proxy_pool, "report_success", report_success)

    task_id = _run_chatgpt(monkeypatch, proxy="http://form-override.example:8000")
    snap = tasks_module._task_store.snapshot(task_id)
    logs = _logs(task_id)

    assert snap["status"] == "done"
    _derived_from_secret(_FakePlatform.last_proxy)
    get_next.assert_not_called()
    report_success.assert_not_called()
    assert "已忽略任务表单中的代理覆盖" in logs
    assert SECRET_PROXY not in logs
    assert "proxy-pass" not in logs
    assert snap["meta"]["registration_task_exit"]["provider"] == "shifter"

    shifter.set_task_exit("manual")
    manual_id = _run_chatgpt(monkeypatch)
    assert tasks_module._task_store.snapshot(manual_id)["status"] == "done"
    assert _FakePlatform.last_proxy == manual


def test_shifter_exit_failure_does_not_fallback(monkeypatch):
    manual = _add_manual_proxy()
    shifter.set_task_exit("shifter")
    monkeypatch.setattr(shifter, "confirm_shifter_for_task", lambda **_: _fail_confirm())
    get_next = mock.Mock(return_value=manual)
    monkeypatch.setattr(proxy_pool, "get_next", get_next)

    task_id = _run_chatgpt(monkeypatch)
    snap = tasks_module._task_store.snapshot(task_id)
    assert snap["status"] == "failed"
    assert "用量查询失败" in _logs(task_id)
    assert _FakePlatform.last_proxy is None
    get_next.assert_not_called()


def test_muse_simulation_uses_saved_task_exit(monkeypatch):
    captured = {}

    def runner(context, *, scenario):
        captured["task_exit"] = context.task_exit
        captured["proxy"] = context.proxy
        context.log(f"开始模拟注册，场景: {scenario}")
        if context.task_exit == "shifter":
            context.log("使用 Shifter 出口")
        return AttemptResult(outcome=AttemptOutcome.SUCCESS, message="模拟注册成功", retryable=False, result_code="ok")

    monkeypatch.setattr("core.plugin_catalog.get_capability_entrypoint", lambda *args, **kwargs: runner)
    shifter.set_task_exit("shifter")
    monkeypatch.setattr(shifter, "confirm_shifter_for_task", _ok_confirm)

    task_id = "task_muse_ok"
    tasks_module._task_store.create(task_id, platform="muse", total=1, source="simulation")
    _run_simulation(task_id, "muse", "success")
    snap = tasks_module._task_store.snapshot(task_id)
    logs = _logs(task_id)
    assert snap["status"] == "done"
    assert captured["task_exit"] == "shifter"
    assert captured["proxy"] == SECRET_PROXY
    assert "使用 Shifter 出口" in logs
    assert SECRET_PROXY not in logs
    assert snap["meta"]["registration_task_exit"]["provider"] == "shifter"

    shifter.set_task_exit("shifter")
    monkeypatch.setattr(shifter, "confirm_shifter_for_task", lambda **_: _fail_confirm())
    captured.clear()
    fail_id = "task_muse_fail"
    tasks_module._task_store.create(fail_id, platform="muse", total=1, source="simulation")
    _run_simulation(fail_id, "muse", "success")
    fail_snap = tasks_module._task_store.snapshot(fail_id)
    assert fail_snap["status"] == "failed"
    assert "用量查询失败" in _logs(fail_id)
    assert "proxy" not in captured


def test_running_task_keeps_start_snapshot(monkeypatch):
    shifter.set_task_exit("shifter")

    def confirm(*, persist=False):
        shifter.set_task_exit("manual")
        return _ok_confirm()

    monkeypatch.setattr(shifter, "confirm_shifter_for_task", confirm)
    task_id = _run_chatgpt(monkeypatch)
    assert tasks_module._task_store.snapshot(task_id)["status"] == "done"
    _derived_from_secret(_FakePlatform.last_proxy)
    assert shifter.get_task_exit() == "manual"


def test_followup_paths_unchanged():
    source = Path("api/tasks.py").read_text(encoding="utf-8")
    batch = source.split("def _run_account_batch_task")[1]
    resolve = batch.split("def _resolve_proxy")[1].split("def ", 1)[0]
    assert "prepare_task_exit" not in resolve
    assert "apply_task_exit" not in resolve
    pool_source = Path("core/proxy_pool.py").read_text(encoding="utf-8")
    assert "shifter" not in pool_source.lower()
    payment_source = Path("platforms/chatgpt/payment_channels/direct/channel.py").read_text(encoding="utf-8")
    assert 'get_next("US")' in payment_source
    payments_source = Path("api/payments.py").read_text(encoding="utf-8")
    assert "prepare_task_exit" not in payments_source

    _add_manual_proxy()
    config_store.set(shifter.KEY_PROXY_URL, SECRET_PROXY)
    shifter.set_task_exit("shifter")
    assert ProxyPool().get_next() == "http://manual-only.example:9000"

def test_confirm_and_check_share_start_snapshot(monkeypatch):
    start = "http://user-name:proxy-pass@start.example:443"
    later = "http://user-name:proxy-pass@later.example:443"
    config_store.set(shifter.KEY_API_TOKEN, "secret-token-snapshot")
    config_store.set(shifter.KEY_PROXY_URL, start)
    seen = []

    def fake_usage(*, persist=False):
        config_store.set(shifter.KEY_PROXY_URL, later)
        return {"status": shifter.STATUS_OK, "message": "用量查询成功"}

    def fake_ipinfo(*, proxies=None):
        seen.append(dict(proxies or {}))
        ip = "203.0.113.10" if proxies else "198.51.100.20"
        response = mock.Mock(status_code=200)
        response.json.return_value = {
            "ip": ip,
            "country_code": "JP",
            "country": "Japan",
            "region": "Tokyo",
            "city": "Minato-ku" if proxies else "Shibuya City",
        }
        return response

    monkeypatch.setattr(shifter, "fetch_usage", fake_usage)
    monkeypatch.setattr(shifter, "_ipinfo_request", fake_ipinfo)

    result = shifter.confirm_shifter_for_task(persist=False)
    from core.proxy_utils import build_requests_proxy_config, normalize_proxy_url

    start_normalized = normalize_proxy_url(start)
    assert result["ok"] is True
    assert result["proxy_url"] == start_normalized
    assert shifter.get_proxy_url() == later
    assert seen[0] == build_requests_proxy_config(start_normalized)
    assert "later.example" not in str(seen[0])
    assert seen[1] == {}
    assert result["check"]["ip"] == "203.0.113.10"
    assert result["check"]["direct_comparison"]["ip"] == "198.51.100.20"
    assert result["check"]["exit_confirmed"] is True


def test_muse_config_store_unreadable_finishes_task(monkeypatch):
    """配置存储持续不可读时，出口准备失败后不得再读配置，任务必须进入 failed。"""

    def unreadable(*args, **kwargs):
        raise RuntimeError("config store unreadable")

    import core.config_store as config_store_module

    monkeypatch.setattr(config_store_module.config_store, "get", unreadable)
    task_id = "task_muse_config_unreadable"
    tasks_module._task_store.create(task_id, platform="muse", total=1, source="simulation")
    _run_simulation(task_id, "muse", "success")
    snap = tasks_module._task_store.snapshot(task_id)
    logs = _logs(task_id)
    assert snap["status"] == "failed"
    assert snap["status"] != "running"
    assert "config store unreadable" in (snap.get("error") or "")
    assert "config store unreadable" in logs


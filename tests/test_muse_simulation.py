"""仅测试夹具：目录装载、模拟 API 与 Muse 真实入口隔离。"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlmodel import Session, select
from unittest import mock

from core.db import AccountModel, TaskLog, TaskRunModel, engine
from core.plugin_catalog import load_catalog
from core.simulation import SIMULATION_ENV_VAR, SIMULATION_MODE, SimulationContext
from core.task_runtime import AttemptOutcome, AttemptResult


# 模拟实现仅存在于测试模块，不随 Muse 产品插件提供。
REGISTRATION_BLOCKED_MESSAGE = "账户创建被拒绝，原因未确认"
MAIL_TIMEOUT_MESSAGE = "模拟邮箱读取超时"
SUCCESS_MESSAGE = "模拟注册成功"

SCENARIOS = ("success", "registration_blocked", "mail_timeout")


def run_simulation(context: SimulationContext, *, scenario: str) -> AttemptResult:
    """按约定签名执行一次本地模拟。"""
    context.checkpoint()
    context.set_progress(1, 3)
    context.log(f"开始模拟注册，场景: {scenario}")
    if getattr(context, "task_exit", "manual") == "shifter":
        context.log("使用 Shifter 出口")

    context.checkpoint()
    context.set_progress(2, 3)

    if scenario == "success":
        context.log(SUCCESS_MESSAGE)
        context.set_progress(3, 3)
        return AttemptResult(
            outcome=AttemptOutcome.SUCCESS,
            message=SUCCESS_MESSAGE,
            retryable=False,
            result_code="ok",
        )

    if scenario == "registration_blocked":
        context.log(f"{REGISTRATION_BLOCKED_MESSAGE}（HTTP 403 / registrationBlocked）")
        context.set_progress(3, 3)
        return AttemptResult.failed(
            REGISTRATION_BLOCKED_MESSAGE,
            retryable=False,
            result_code="registrationBlocked",
            http_status=403,
        )

    if scenario == "mail_timeout":
        context.log(MAIL_TIMEOUT_MESSAGE)
        context.set_progress(3, 3)
        return AttemptResult.failed(
            MAIL_TIMEOUT_MESSAGE,
            retryable=False,
            result_code="mail_timeout",
        )

    context.set_progress(3, 3)
    return AttemptResult.failed(
        f"未知模拟场景: {scenario}",
        retryable=False,
        result_code="unexpected_error",
    )


def _app() -> FastAPI:
    from api.platforms import router as platforms_router
    from api.tasks import router as tasks_router

    app = FastAPI()
    app.include_router(platforms_router, prefix="/api")
    app.include_router(tasks_router, prefix="/api")
    return app


def _count_accounts() -> int:
    with Session(engine) as session:
        return len(session.exec(select(AccountModel)).all())


def _count_task_runs() -> int:
    with Session(engine) as session:
        return len(session.exec(select(TaskRunModel)).all())


def _history_for_task(task_id: str) -> list[TaskLog]:
    with Session(engine) as session:
        rows = session.exec(select(TaskLog).where(TaskLog.platform == "muse")).all()
    matched = []
    for row in rows:
        detail = json.loads(row.detail_json or "{}")
        if detail.get("task_id") == task_id:
            matched.append(row)
    return matched


@pytest.fixture
def catalog_default(monkeypatch):
    monkeypatch.delenv(SIMULATION_ENV_VAR, raising=False)
    load_catalog()
    return _app()


@pytest.fixture
def catalog_enabled(monkeypatch, tmp_path):
    monkeypatch.setenv(SIMULATION_ENV_VAR, "1")
    import platforms.muse.plugin as muse_plugin
    monkeypatch.setattr(muse_plugin, "run_simulation", run_simulation, raising=False)
    manifest = tmp_path / "simulation.json"
    manifest.write_text(json.dumps({
        "id": "muse", "display_name": "Muse", "version": "0.1.0",
        "interface_version": 1, "status": "enabled",
        "capabilities": ["simulate_registration"], "entrypoint": "plugin:run_simulation",
    }), encoding="utf-8")
    load_catalog(muse_manifest_path=manifest)
    return _app()


def test_default_instance_lists_muse_but_rejects_simulation(catalog_default):
    import platforms.muse.plugin as muse_plugin
    assert not hasattr(muse_plugin, "run_simulation")
    client = TestClient(catalog_default)
    items = client.get("/api/platforms").json()
    by_id = {item["id"]: item for item in items}

    assert "muse" in by_id
    muse = by_id["muse"]
    assert muse["status"] == "enabled"
    assert "register" in muse["capabilities"]
    assert "simulate_registration" not in muse["effective_capabilities"]
    assert muse["executable"] is True
    assert "entrypoint" not in muse
    assert "module" not in muse

    assert by_id["claude"]["status"] == "placeholder"
    assert by_id["grok"]["status"] == "placeholder"
    assert by_id["claude"]["effective_capabilities"] == []
    assert by_id["grok"]["effective_capabilities"] == []

    before = _count_task_runs()
    rejected = client.post(
        "/api/tasks/simulate-registration",
        json={"platform_id": "muse", "scenario": "success"},
    )
    assert rejected.status_code == 400
    assert "模拟能力未启用" in rejected.json()["detail"]
    assert _count_task_runs() == before

    placeholder = client.post(
        "/api/tasks/simulate-registration",
        json={"platform_id": "claude", "scenario": "success"},
    )
    assert placeholder.status_code == 400
    assert "占位" in placeholder.json()["detail"]
    assert _count_task_runs() == before


def test_old_register_endpoint_still_rejects_muse(catalog_enabled):
    client = TestClient(catalog_enabled)
    before = _count_task_runs()
    response = client.post("/api/tasks/register", json={"platform": "muse", "count": 1})
    assert response.status_code == 400
    assert "不可用" in response.json()["detail"]
    assert _count_task_runs() == before


def test_success_scenario_persists_snapshot_without_accounts(catalog_enabled):
    client = TestClient(catalog_enabled)
    account_before = _count_accounts()

    with (
        mock.patch("api.tasks._auto_upload_integrations") as auto_upload,
        mock.patch("core.db.save_account") as save_account,
    ):
        response = client.post(
            "/api/tasks/simulate-registration",
            json={"platform_id": "muse", "scenario": "success"},
        )
        assert response.status_code == 200
        task_id = response.json()["task_id"]
        snapshot = client.get(f"/api/tasks/{task_id}").json()

        auto_upload.assert_not_called()
        save_account.assert_not_called()

    assert snapshot["id"] == task_id
    assert snapshot["status"] == "done"
    assert snapshot["success"] == 1
    assert snapshot["errors"] == []
    assert snapshot["meta"]["mode"] == SIMULATION_MODE
    assert snapshot["meta"]["scenario"] == "success"
    assert snapshot["meta"]["result_code"] == "ok"
    assert any("模拟注册成功" in line for line in snapshot["logs"])

    history = _history_for_task(task_id)
    assert len(history) == 1
    assert history[0].status == "success"
    detail = json.loads(history[0].detail_json)
    assert detail["task_id"] == task_id
    assert detail["mode"] == SIMULATION_MODE
    assert detail["scenario"] == "success"
    assert detail["result_code"] == "ok"
    assert _count_accounts() == account_before


@pytest.mark.parametrize(
    ("scenario", "result_code", "message", "http_status"),
    [
        (
            "registration_blocked",
            "registrationBlocked",
            "账户创建被拒绝，原因未确认",
            403,
        ),
        (
            "mail_timeout",
            "mail_timeout",
            "模拟邮箱读取超时",
            None,
        ),
    ],
)
def test_expected_failure_scenarios(
    catalog_enabled, scenario, result_code, message, http_status
):
    client = TestClient(catalog_enabled)
    account_before = _count_accounts()
    response = client.post(
        "/api/tasks/simulate-registration",
        json={"platform_id": "muse", "scenario": scenario},
    )
    assert response.status_code == 200
    task_id = response.json()["task_id"]
    snapshot = client.get(f"/api/tasks/{task_id}").json()

    assert snapshot["status"] == "done"
    assert snapshot["success"] == 0
    assert len(snapshot["errors"]) == 1
    assert message in snapshot["errors"][0]
    assert snapshot["meta"]["mode"] == SIMULATION_MODE
    assert snapshot["meta"]["scenario"] == scenario
    assert snapshot["meta"]["result_code"] == result_code
    if http_status is not None:
        assert snapshot["meta"]["http_status"] == http_status
        assert any("HTTP 403" in line and "registrationBlocked" in line for line in snapshot["logs"])
    assert any(message in line for line in snapshot["logs"])
    assert not any("开始第 " in line and "轮重试" in line for line in snapshot["logs"])

    history = _history_for_task(task_id)
    assert len(history) == 1
    assert history[0].status == "failed"
    assert history[0].error == message
    detail = json.loads(history[0].detail_json)
    assert detail["task_id"] == task_id
    assert detail["result_code"] == result_code
    if http_status is not None:
        assert detail["http_status"] == http_status
    assert _count_accounts() == account_before


def test_incompatible_manifest_is_listed_but_not_executable(monkeypatch, tmp_path):
    monkeypatch.setenv(SIMULATION_ENV_VAR, "1")
    manifest = tmp_path / "manifest.json"
    manifest.write_text(
        json.dumps(
            {
                "id": "muse",
                "display_name": "Muse",
                "version": "9.9.9",
                "interface_version": "1",
                "status": "enabled",
                "capabilities": ["simulate_registration"],
                "entrypoint": "plugin:run_simulation",
            }
        ),
        encoding="utf-8",
    )
    diagnostics = load_catalog(muse_manifest_path=manifest)
    assert any("interface_version" in item for item in diagnostics)

    client = TestClient(_app())
    muse = next(item for item in client.get("/api/platforms").json() if item["id"] == "muse")
    assert muse["executable"] is False
    assert "simulate_registration" not in muse["effective_capabilities"]

    before = _count_task_runs()
    response = client.post(
        "/api/tasks/simulate-registration",
        json={"platform_id": "muse", "scenario": "success"},
    )
    assert response.status_code == 400
    assert _count_task_runs() == before


def test_entrypoint_is_selected_by_capability_not_platform_id(catalog_enabled, monkeypatch):
    from core import plugin_catalog
    from core.plugin_catalog import CatalogEntry

    def probe_runner(context, *, scenario):
        context.log("probe-runner-used")
        return AttemptResult(outcome=AttemptOutcome.SUCCESS, message="ok", result_code="ok")

    plugin_catalog._entries["probe"] = CatalogEntry(
        id="probe",
        display_name="Probe",
        version="0.0.1",
        interface_version=1,
        status="enabled",
        declared_capabilities=["simulate_registration"],
        simulation_runner=probe_runner,
        compatible=True,
        load_ok=True,
    )

    client = TestClient(_app())
    response = client.post(
        "/api/tasks/simulate-registration",
        json={"platform_id": "probe", "scenario": "success"},
    )
    assert response.status_code == 200
    snapshot = client.get(f"/api/tasks/{response.json()['task_id']}").json()
    assert snapshot["success"] == 1
    assert any("probe-runner-used" in line for line in snapshot["logs"])


def test_frontend_keeps_existing_chatgpt_and_icloud_routes():
    app = Path(__file__).resolve().parents[1] / "frontend" / "src" / "App.tsx"
    text = app.read_text(encoding="utf-8")
    assert 'path="/accounts/:platform"' in text
    assert 'path="/register"' in text
    assert 'path="/icloud"' in text
    assert 'path="/platforms/muse"' in text
    assert 'path="/platforms/:platformId"' not in text

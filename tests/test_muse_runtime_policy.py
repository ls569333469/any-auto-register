"""Deployment policy: startup must not resume Muse writes when explicitly off."""
import asyncio
import pytest

from platforms.muse.runtime_policy import background_jobs_enabled


@pytest.mark.parametrize("value,expected", [("0", False), ("false", False),
    ("invalid", False), ("1", True), (" true ", True)])
def test_explicit_startup_policy(monkeypatch, value, expected):
    monkeypatch.setenv("MUSE_BACKGROUND_JOBS", value)
    assert background_jobs_enabled() is expected


def test_disabled_startup_creates_no_muse_worker(monkeypatch):
    import main
    import core.plugin_catalog as catalog
    import core.scheduler as schedule
    import platforms.muse.batch as batch
    import services.solver_manager as solver
    import threading
    monkeypatch.setenv("MUSE_BACKGROUND_JOBS", "0")
    monkeypatch.setattr(main, "init_db", lambda: None)
    monkeypatch.setattr(main, "load_all", lambda: None)
    monkeypatch.setattr(catalog, "load_catalog", lambda: [])
    monkeypatch.setattr(catalog, "list_catalog", lambda: [])
    monkeypatch.setattr(schedule.scheduler, "start", lambda: None)
    monkeypatch.setattr(schedule.scheduler, "stop", lambda: None)
    monkeypatch.setattr(solver, "start_async", lambda: None)
    monkeypatch.setattr(solver, "stop", lambda: None)
    # 设备出口转发线程属于基础设施（不做任何 Muse 远端写入），不在本测试的约束内。
    # 这里只允许它，其它任何线程仍然一律拒绝。
    real_thread = threading.Thread

    def forbidden(*args, **kwargs):
        if str(kwargs.get("name") or "").startswith("shifter_forwarder"):
            return real_thread(*args, **kwargs)
        pytest.fail("disabled startup resumed a batch or created a worker")
    monkeypatch.setattr(batch, "resume_running_batches", forbidden)
    monkeypatch.setattr(threading, "Thread", forbidden)
    async def run():
        async with main.lifespan(main.app):
            pass
    asyncio.run(run())

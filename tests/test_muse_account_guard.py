"""Real OS locks, temporary lock directory, synthetic accounts; no networking."""
import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor

import pytest

from platforms.muse.account_guard import AccountBusy, account_guard


@pytest.fixture(autouse=True)
def isolated_locks(monkeypatch, tmp_path):
    monkeypatch.setenv("APP_RUNTIME_DIR", str(tmp_path))


def _try_lock(key):
    try:
        with account_guard(key):
            return "acquired"
    except AccountBusy:
        return "busy"


def test_same_thread_nested_calls_are_reentrant():
    with account_guard("same"):
        with account_guard("same"):
            assert _try_lock("same") == "acquired"


def test_other_threads_block_same_account_but_not_other_accounts():
    with ThreadPoolExecutor(max_workers=1) as pool:
        with account_guard("one"):
            assert pool.submit(_try_lock, "one").result(timeout=5) == "busy"
            assert pool.submit(_try_lock, "two").result(timeout=5) == "acquired"
        assert pool.submit(_try_lock, "one").result(timeout=5) == "acquired"


def _child(source):
    result = subprocess.run([sys.executable, "-c", source], capture_output=True,
                            text=True, timeout=15, env=dict(os.environ))
    assert result.returncode == 0, result.stderr
    return result.stdout.strip()


def test_other_process_cannot_acquire_held_account():
    source = """
from platforms.muse.account_guard import account_guard, AccountBusy
try:
    with account_guard('cross-process'):
        print('acquired')
except AccountBusy:
    print('busy')
"""
    with account_guard("cross-process"):
        assert _child(source) == "busy"
    assert _child(source) == "acquired"


def test_crashed_process_releases_lock():
    _child("""
import os
from platforms.muse.account_guard import account_guard
with account_guard('crash'):
    os._exit(0)
""")
    assert _try_lock("crash") == "acquired"


def test_refresh_repair_and_advance_share_the_same_lock(monkeypatch, muse_bound_runtime):
    from platforms.muse import live_state, repair, advance
    # The wrappers must return before opening a DB session or querying any service.
    def forbidden(*a, **kw):
        pytest.fail("busy entry point reached business logic")
    monkeypatch.setattr(live_state, "Session", forbidden)
    monkeypatch.setattr(advance, "Session", forbidden)
    with ThreadPoolExecutor(max_workers=1) as pool:
        with account_guard("busy-attempt"):
            for fn in (live_state.refresh_account, repair.repair_account, advance.advance):
                result = pool.submit(fn, "busy-attempt").result(timeout=5)
                assert result["error"] == "account_busy"

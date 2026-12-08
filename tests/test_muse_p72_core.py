"""P72 已定位缺陷回归；只用临时数据库和假任务，不访问邮箱或 Meta。"""
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlmodel import SQLModel, Session, create_engine

from api.accounts import router
from core.db import AccountModel, get_session
from platforms.muse import batch


@pytest.fixture
def accounts_api(tmp_path):
    engine = create_engine('sqlite:///' + (tmp_path / 'accounts.db').as_posix(),
                           connect_args={'check_same_thread': False})
    SQLModel.metadata.create_all(engine)
    rows = [
        (1, 'muse', 8, False), (2, 'muse', 1, False),
        (3, 'muse', 8, True), (4, 'muse', 5, True),
        (5, 'chatgpt', 8, False), (6, 'chatgpt', 1, False),
    ]
    with Session(engine) as session:
        for ident, platform, day, age_required in rows:
            row = AccountModel(id=ident, platform=platform, email=f'{ident}@example.test',
                               password='', created_at=datetime(2026, 12, day, tzinfo=timezone.utc))
            row.set_extra({'muse_result': {'access': {
                'age_verification': 'required' if age_required else 'not_required'}}})
            session.add(row)
        session.commit()
    app = FastAPI()
    app.include_router(router)
    def session_override():
        with Session(engine) as session:
            yield session
    app.dependency_overrides[get_session] = session_override
    with TestClient(app) as client:
        yield client
    engine.dispose()


def account_ids(response):
    assert response.status_code == 200, response.text
    return [row['id'] for row in response.json()['items']]


def test_muse_default_order_is_stable_across_pages(accounts_api):
    first = accounts_api.get('/accounts?platform=muse&page=1&page_size=2')
    second = accounts_api.get('/accounts?platform=muse&page=2&page_size=2')
    assert account_ids(first) == [3, 1]
    assert account_ids(second) == [4, 2]
    assert first.json()['total'] == second.json()['total'] == 4


def test_muse_sort_applies_before_filtered_pagination(accounts_api):
    assert account_ids(accounts_api.get(
        '/accounts?platform=muse&sort_by=created_at&sort_order=asc')) == [2, 4, 1, 3]
    first = accounts_api.get('/accounts?platform=muse&muse_state=age&page_size=1')
    second = accounts_api.get('/accounts?platform=muse&muse_state=age&page_size=1&page=2')
    assert account_ids(first) == [3]
    assert account_ids(second) == [4]
    assert first.json()['total'] == 2


def test_other_platform_default_order_is_unchanged(accounts_api):
    assert account_ids(accounts_api.get('/accounts?platform=chatgpt')) == [5, 6]


def test_sort_parameters_are_validated(accounts_api):
    assert accounts_api.get('/accounts?platform=muse&sort_order=sideways').status_code == 422
    assert accounts_api.get('/accounts?platform=muse&sort_by=password').status_code == 422


@pytest.fixture
def runner(tmp_path, monkeypatch):
    monkeypatch.setattr(batch, 'OUTPUT_DIR', tmp_path)
    instance = batch.BatchRunner(731, batch._merge_params({
        'max_failures': 2, 'require_open_window': True,
    }))
    monkeypatch.setattr(instance, '_save', lambda: None)
    return instance


@pytest.mark.parametrize('condition', ['failure', 'target', 'stop_file', 'stop_requested'])
def test_terminal_condition_stops_before_window_probe(runner, monkeypatch, condition):
    if condition == 'failure':
        runner.consecutive_failures = runner.params['max_failures']
    elif condition == 'target':
        runner.success = runner.params['count']
    elif condition == 'stop_file':
        runner._stop_file.touch()
    else:
        runner.stop_requested = True
    monkeypatch.setattr(batch, 'window_probe', lambda: pytest.fail('terminal batch must not probe'))
    assert runner._should_stop() is True


def test_failure_during_window_probe_does_not_wait(runner, monkeypatch):
    def close_window():
        runner.consecutive_failures = runner.params['max_failures']
        return False
    monkeypatch.setattr(batch, 'window_probe', close_window)
    monkeypatch.setattr(batch.time, 'sleep', lambda seconds: pytest.fail('must stop before sleep'))
    assert runner._wait_for_window() is False
    assert runner.stop_requested is True


def test_failure_during_probe_interval_is_observed_before_next_probe(runner, monkeypatch):
    clock, calls = [0.0], []
    monkeypatch.setattr(batch.time, 'monotonic', lambda: clock[0])
    def close_window():
        calls.append('probe')
        return False
    def fail_while_waiting(seconds):
        clock[0] += seconds
        runner.consecutive_failures = runner.params['max_failures']
    monkeypatch.setattr(batch, 'window_probe', close_window)
    monkeypatch.setattr(batch.time, 'sleep', fail_while_waiting)
    assert runner._wait_for_window() is False
    assert calls == ['probe']


def test_age_gate_stops_first_round_without_advance_or_resubmit(runner, monkeypatch):
    from platforms.muse import advance
    runner.params.update(require_open_window=False, stop_on_age_gate=True)
    submitted = []
    def submit():
        submitted.append('task')
        assert len(submitted) == 1
        return 'task', 'done'
    monkeypatch.setattr(runner, '_submit_once', submit)
    row = SimpleNamespace(id='attempt', public_json='{"registration":"created"}')
    monkeypatch.setattr(runner, '_latest_attempt', lambda task: row)
    monkeypatch.setattr(runner, '_record', lambda *args: {
        'email': 'own@example.test', 'age_state': 'REQUIRED'})
    monkeypatch.setattr(advance, 'advance', lambda *args: pytest.fail('gated batch must not advance'))
    runner._worker_loop(0)
    assert runner.stop_requested is True
    assert runner.submitted == runner.completed == runner.gated == 1
    assert runner.success == runner.failed == 0


@pytest.mark.parametrize('value,expected', [(200, 100), (0, 1), (-5, 1), (4, 4), ('200', 100)])
def test_failure_limit_matches_schema_including_legacy_configuration(value, expected):
    assert batch._merge_params({'max_failures': value})['max_failures'] == expected
    assert batch.DEFAULT_PARAMS['max_failures'] == 100
    assert batch._merge_params({'preset': 'balanced'})['max_failures'] == 100

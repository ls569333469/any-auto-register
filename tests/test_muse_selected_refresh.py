"""Selected status queries: isolated DB and no upstream requests."""
import json
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlmodel import Session, SQLModel, create_engine
from core import db
from api.muse import router
from platforms.muse import live_state


@pytest.fixture
def selected_accounts(monkeypatch, tmp_path):
    engine = create_engine('sqlite:///' + (tmp_path / 'selected.db').as_posix())
    SQLModel.metadata.create_all(engine)
    monkeypatch.setattr(db, 'engine', engine)
    with Session(engine) as session:
        rows = []
        for n in range(4):
            attempt_id = f'selected-{n}'
            session.add(db.MuseAttempt(id=attempt_id, task_id='offline', email=f'{n}@example.invalid',
                device_id='offline', waterfall_id='offline'))
            account = db.AccountModel(platform='chatgpt' if n == 3 else 'muse',
                email=f'{n}@example.invalid', password='',
                extra_json=json.dumps({'muse_attempt_id': attempt_id}) if n != 2 else '{}')
            session.add(account)
            rows.append(account)
        session.commit()
        ids = [row.id for row in rows]
    calls = []
    def refresh(attempt_id):
        calls.append(attempt_id)
        return {'state': 'FULLY_ACTIVATED', 'account_sync': 'updated'}
    monkeypatch.setattr(live_state, 'refresh_account', refresh)
    yield ids, calls
    engine.dispose()


def test_exact_selection_deduplicates_and_preserves_order(selected_accounts):
    ids, calls = selected_accounts
    result = live_state.refresh_selected([ids[1], ids[0], ids[1]])
    assert calls == ['selected-1', 'selected-0']
    assert result['updated'] == result['total'] == 2
    assert [item['account_id'] for item in result['details']] == [ids[1], ids[0]]


@pytest.mark.parametrize('bad', ['wrong_platform', 'missing'])
def test_invalid_selection_rejected_before_any_query(selected_accounts, bad):
    ids, calls = selected_accounts
    with pytest.raises(ValueError):
        live_state.refresh_selected([ids[0], ids[3] if bad == 'wrong_platform' else 99999])
    assert calls == []


def test_unlinked_skipped_without_guessing(selected_accounts):
    ids, calls = selected_accounts
    result = live_state.refresh_selected([ids[2]])
    assert result['skipped'] == 1
    assert result['details'][0]['error']
    assert calls == []


@pytest.mark.parametrize('response', [
    {'error': 'account_busy'},
    {'state': 'QUERY_FAILED', 'account_sync': 'updated'},
    {'state': 'FULLY_ACTIVATED', 'account_sync': 'failed'},
])
def test_failure_has_visible_reason(selected_accounts, monkeypatch, response):
    ids, _ = selected_accounts
    monkeypatch.setattr(live_state, 'refresh_account', lambda _: response)
    result = live_state.refresh_selected([ids[0]])
    assert result['failed'] == 1
    assert result['details'][0]['error']


@pytest.mark.parametrize('code,expected', [
    ('legacy_unbound', '尚未关联Android节点'), ('identity_changed', '安装身份已变化'),
    ('node_busy', '设备正被'), ('configuration_conflict', '配置不一致'),
    ('unavailable', '暂不可用'), ('lock_order_conflict', '锁顺序冲突'),
])
def test_binding_failures_have_distinct_user_visible_reasons(selected_accounts, monkeypatch, code, expected):
    ids, _ = selected_accounts
    monkeypatch.setattr(live_state, 'refresh_account', lambda _: {'error': code, 'ok': False})
    result = live_state.refresh_selected([ids[0]])
    assert result['failed'] == 1
    assert expected in result['details'][0]['error']


def test_endpoint_requires_explicit_selection(selected_accounts):
    ids, calls = selected_accounts
    app = FastAPI()
    app.include_router(router, prefix='/api')
    with TestClient(app) as client:
        assert client.post('/api/muse/accounts/refresh?limit=200').status_code == 400
        assert client.post('/api/muse/accounts/refresh?limit=0').status_code == 200
        assert client.post('/api/muse/accounts/refresh', json={'account_ids': []}).status_code == 422
        assert client.post('/api/muse/accounts/refresh?repair=true', json={'account_ids': [ids[0]]}).status_code == 400
        assert calls == []
        assert client.post('/api/muse/accounts/refresh', json={'account_ids': [ids[0]]}).json()['updated'] == 1

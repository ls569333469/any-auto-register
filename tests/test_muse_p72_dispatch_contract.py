"""批次/公共任务派发契约，只用临时库和本地配置。"""
import json

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from sqlmodel import Session, select

from core import db
from core.config_store import config_store
from core.plugin_catalog import load_catalog
from core.registry import load_all
from platforms.muse import batch
from test_muse_app_deployment import isolated, PROFILE


@pytest.mark.parametrize('key,value', [
    ('concurrency', 2), ('concurrency', 8), ('concurrency', 0), ('concurrency', -1),
    ('concurrency', True), ('concurrency', 1.0), ('concurrency', None),
    ('retry_times', 1), ('retry_times', '5'), ('retry_times', False),
    ('retry_times', 0.0), ('retry_times', None), ('otp_mode', 'manual'), ('otp_mode', 'invalid'),
    ('transport', 'native'), ('attest_mode', 'invalid'),
])
def test_invalid_batch_execution_rejected_before_create_or_dispatch(isolated, monkeypatch, key, value):
    from api.muse import router
    monkeypatch.setattr(batch.requests, 'post', lambda *a, **k: pytest.fail('must not dispatch'))
    app = FastAPI()
    app.include_router(router)
    response = TestClient(app).post('/muse/batches', json={
        'params': {**PROFILE, key: value}, 'autostart': True})
    assert response.status_code == 400
    with Session(isolated) as session:
        assert session.exec(select(batch.MuseBatch)).all() == []


def test_schema_presets_and_payload_agree_on_fixed_execution(isolated, monkeypatch):
    monkeypatch.delenv('MUSE_MODULE_URL', raising=False)
    monkeypatch.setattr(config_store, 'get_all', lambda: {'muse_module_url': 'http://localhost:18082/'})
    schema = {item['key']: item for item in batch.param_meta()}
    assert schema['concurrency']['min'] == schema['concurrency']['max'] == 1
    assert schema['retry_times']['min'] == schema['retry_times']['max'] == 0
    assert schema['otp_mode']['options'] == ['auto']
    for preset in batch.PRESETS:
        params = batch._merge_params({**PROFILE, 'preset': preset})
        payload = batch._task_payload(params)
        assert payload['count'] == payload['concurrency'] == params['concurrency'] == 1
        assert payload['register_retry_times'] == params['retry_times'] == 0
        assert payload['extra']['muse_module_url'] == 'http://127.0.0.1:18082'
    assert batch._merge_params({'concurrency': '1', 'retry_times': '0'})['concurrency'] == 1


def test_direct_payload_cannot_bypass_merge_validation(isolated, monkeypatch):
    monkeypatch.setattr(config_store, 'get_all', lambda: pytest.fail('execution validation must be first'))
    params = {**batch.DEFAULT_PARAMS, **PROFILE, 'retry_times': 2}
    with pytest.raises(ValueError, match='重试固定为0'):
        batch._task_payload(params)


def test_batch_default_endpoint_frozen_in_saved_params(isolated, monkeypatch):
    configured = {'muse_module_url': 'http://localhost:18082/'}
    monkeypatch.delenv('MUSE_MODULE_URL', raising=False)
    monkeypatch.setattr(config_store, 'get_all', lambda: dict(configured))
    row = batch.create_batch(PROFILE)
    configured['muse_module_url'] = 'http://localhost:18083'
    with Session(isolated) as session:
        params = json.loads(session.get(batch.MuseBatch, row.id).params_json)
    assert params['muse_module_url'] == 'http://127.0.0.1:18082'
    assert batch._task_payload(params)['extra']['muse_module_url'] == 'http://127.0.0.1:18082'


def test_conflicting_aliases_do_not_create_batch(isolated):
    with pytest.raises(ValueError, match='冲突'):
        batch.create_batch({**PROFILE, 'muse_module_url': 'http://localhost:18081',
                            'attest_provider_url': 'http://localhost:18082'})
    with Session(isolated) as session:
        assert session.exec(select(batch.MuseBatch)).all() == []


@pytest.mark.parametrize('extra', [
    {'muse_module_url': 'https://localhost:18081'},
    {'muse_module_url': 'http://localhost:18081', 'muse_attest_provider_url': 'http://localhost:18082'},
    {'muse_execution_source': 'batch'},
])
def test_public_preflight_rejects_bad_binding_or_source_early(isolated, monkeypatch, extra):
    from api.tasks import _prepare_register_request, RegisterTaskRequest
    from core import base_mailbox
    load_all(); load_catalog()
    monkeypatch.setattr(base_mailbox, 'mailbox_provider_supports_fixed_address',
                        lambda *a: pytest.fail('must reject before mailbox selection'))
    request = RegisterTaskRequest(platform='muse', executor_type='protocol',
        email='own@example.test', register_retry_times=0, extra={**PROFILE, **extra})
    with pytest.raises(HTTPException) as error:
        _prepare_register_request(request)
    assert error.value.status_code == 400


def test_single_manual_otp_still_supported_and_endpoint_is_frozen(isolated, monkeypatch):
    from api.tasks import _prepare_register_request, RegisterTaskRequest
    load_all(); load_catalog()
    monkeypatch.delenv('MUSE_MODULE_URL', raising=False)
    monkeypatch.setattr(config_store, 'get_all', lambda: {'muse_module_url': 'http://localhost:18082'})
    request = RegisterTaskRequest(platform='muse', executor_type='protocol', email='own@example.test',
        register_retry_times=0, extra={**PROFILE, 'muse_otp_mode': 'manual'})
    prepared = _prepare_register_request(request)
    assert prepared.extra['muse_otp_mode'] == 'manual'
    assert prepared.extra['muse_module_url'] == 'http://127.0.0.1:18082'
    assert 'muse_module_url' not in request.extra


def test_legacy_invalid_concurrency_does_not_change_stopped_state(isolated):
    from api.muse import router
    with Session(isolated) as session:
        row = batch.MuseBatch(state='stopped', stop_requested=True,
            params_json=json.dumps({**PROFILE, 'concurrency': 2}))
        session.add(row); session.commit(); session.refresh(row)
        ident = row.id
    app = FastAPI(); app.include_router(router)
    assert TestClient(app).post(f'/muse/batches/{ident}/resume').status_code == 409
    with Session(isolated) as session:
        row = session.get(batch.MuseBatch, ident)
        assert row.state == 'stopped' and row.stop_requested


def test_gpt_preflight_does_not_apply_muse_binding_or_execution_limits(isolated, monkeypatch):
    from api.tasks import _prepare_register_request, RegisterTaskRequest
    from platforms.muse import module_endpoint
    load_all(); load_catalog()
    monkeypatch.setattr(module_endpoint, 'resolve_task_endpoint',
                        lambda *a: pytest.fail('GPT must not resolve Muse node'))
    request = RegisterTaskRequest(platform='chatgpt', executor_type='protocol',
        count=2, concurrency=2, register_retry_times=2, extra={})
    prepared = _prepare_register_request(request)
    assert prepared.count == prepared.concurrency == prepared.register_retry_times == 2
    assert 'muse_module_url' not in prepared.extra

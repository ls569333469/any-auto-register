"""P72 explicit input/nullable contract regression; all wire calls are fixtures."""
import pytest
from core.task_runtime import NonRetryableRegisterError
from platforms.muse.registration_options import parse_bool, requested_region
from test_muse_app_protocol import setup_client, ready, PROFILE as COMPLETION_PROFILE
from test_muse_app_deployment import isolated, execute, PROFILE


@pytest.mark.parametrize('value,expected', [('false', False), ('0', False), ('off', False),
    ('true', True), ('yes', True), (0, False), (1, True), (False, False), (True, True)])
def test_boolean_compatibility_is_explicit(value, expected):
    assert parse_bool(value) is expected


@pytest.mark.parametrize('value', [None, '', [], {}, 2, -1, 1.0, 'maybe'])
def test_ambiguous_flags_are_rejected(value):
    with pytest.raises(ValueError):
        parse_bool(value)


@pytest.mark.parametrize('flag', ['false', False, 0])
def test_false_region_flag_cannot_send_region_even_when_argument_is_present(flag):
    client, wire = setup_client(send_region=flag)
    ready(client)
    client.complete(**COMPLETION_PROFILE)
    assert 'region' not in wire.calls[1][1]['json']
    assert 'region' not in wire.calls[3][1]['json']


@pytest.mark.parametrize('region', [None, '', 'Japan', 12])
def test_explicit_region_requires_real_input_before_sending(region):
    client, wire = setup_client(send_region=True)
    client.start()
    with pytest.raises(ValueError):
        client.send_otp('own@example.test', region)
    assert len(wire.calls) == 1


def test_otp_region_hint_is_not_copied_to_completion():
    client, wire = setup_client(send_region=True)
    ready(client)
    client.complete(**COMPLETION_PROFILE)
    assert wire.calls[1][1]['json']['region'] == 'JP'
    assert 'region' not in wire.calls[3][1]['json']


def test_region_cannot_be_inferred_from_exit_configuration():
    assert requested_region({'muse_send_region': 'false', 'muse_region': 'JP'}) is None
    assert requested_region({'muse_send_region': True, 'muse_region': 'jp'}) == 'JP'
    with pytest.raises(ValueError):
        requested_region({'muse_send_region': True, 'country': 'JP'})


def test_engine_default_preserves_explicit_profile_and_separates_network_country(isolated, monkeypatch):
    platform, wire = execute(monkeypatch)
    platform.config.extra.update(muse_auto_profile='false', muse_send_region='false')
    account = platform.register(email='fixed-profile@example.test')
    completion = wire.posts[3][1]['json']
    assert completion['first_name'] == 'Test'
    assert completion['last_name'] == 'User'
    assert completion['date_of_birth'] == '1990-01-01'
    assert 'region' not in completion
    assert 'region' not in wire.posts[1][1]['json']
    assert account.region == ''
    result = account.extra['muse_result']
    assert result['send_otp_region'] is None
    assert result['registration_exit']['country'] == 'JP'
    assert result['profile_source'] == 'task'


@pytest.mark.parametrize('extra', [{'muse_send_region': True}, {'muse_auto_profile': True},
                                  {'muse_activate': 'unknown'}])
def test_engine_rejects_ambiguous_inputs_before_resources(isolated, monkeypatch, extra):
    from platforms.muse import app_registration_engine as engine
    platform, wire = execute(monkeypatch)
    platform.config.extra.update(extra)
    monkeypatch.setattr(engine, 'storage_preflight', lambda: pytest.fail('must validate before storage preflight'))
    with pytest.raises(NonRetryableRegisterError):
        platform.register(email='no-side-effects@example.test')
    assert not wire.posts


def test_batch_uses_supplied_profile_and_has_same_region_default():
    from platforms.muse import batch
    params = batch._merge_params({**PROFILE, 'auto_profile': 'false', 'muse_send_region': 'false', 'proxy': 'http://fixture'})
    payload = batch._task_payload(params)
    assert payload['extra']['muse_send_region'] is False
    assert payload['extra']['muse_auto_profile'] is False
    for key in ('muse_first_name', 'muse_last_name', 'muse_birthdate'):
        assert payload['extra'][key] == PROFILE[key]
    assert batch.DEFAULT_PARAMS['muse_send_region'] is False
    assert batch.DEFAULT_PARAMS['auto_profile'] is False


def test_batch_without_profile_is_rejected_without_creating_task():
    from platforms.muse import batch
    params = batch._merge_params({'proxy': 'http://fixture'})
    with pytest.raises(NonRetryableRegisterError):
        batch._task_payload(params)


def test_prepare_task_normalizes_false_flags_without_changing_gpt_contract(isolated, monkeypatch):
    from api.tasks import _prepare_register_request, RegisterTaskRequest
    from core.registry import load_all
    from core.plugin_catalog import load_catalog
    load_all(); load_catalog()
    request = RegisterTaskRequest(platform='muse', executor_type='protocol',
        email='fixture@example.test', register_retry_times=0,
        extra={**PROFILE, 'muse_auto_profile': 'false', 'muse_send_region': 'false',
               'muse_activate': 'false', 'muse_set_assistant_name': 'false'})
    prepared = _prepare_register_request(request)
    for key in ('muse_auto_profile', 'muse_send_region', 'muse_activate', 'muse_set_assistant_name'):
        assert prepared.extra[key] is False
    assert request.extra['muse_auto_profile'] == 'false'


def test_invalid_batch_api_reports_client_error(isolated):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from api.muse import router
    app = FastAPI(); app.include_router(router)
    response = TestClient(app).post('/muse/batches', json={'params': {}, 'autostart': False})
    assert response.status_code == 400


def test_invalid_legacy_batch_cannot_be_marked_running_before_validation(isolated):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from sqlmodel import Session
    from platforms.muse.batch import MuseBatch
    from api.muse import router
    with Session(isolated) as session:
        row = MuseBatch(state='stopped', params_json='{}', stop_requested=True)
        session.add(row); session.commit(); session.refresh(row); ident = row.id
    app = FastAPI(); app.include_router(router)
    response = TestClient(app).post(f'/muse/batches/{ident}/resume')
    assert response.status_code == 400
    with Session(isolated) as session:
        row = session.get(MuseBatch, ident)
        assert row.state == 'stopped'
        assert row.stop_requested is True

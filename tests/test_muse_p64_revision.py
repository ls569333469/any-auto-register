"""P64 revised priority, complete observations and scoped credential maintenance."""
import json
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlmodel import Session, SQLModel, create_engine

from core import db
from core.secret_box import secret_box
from platforms.muse import account_state as st, repair, token_refresh
from platforms.muse.app_protocol import MuseAppClient


def activation(**changes):
    return dict(dict(has_hatch_access=True, has_cleared_acquisition=True,
        invite_code_entry_available=False, waitlist_available=False,
        ccv_status='not_required', is_in_geoblocked_region=False,
        is_nda_required=False, is_tos_accepted=True, hatch_wearables_linked=True,
        requires_name=False, is_vm_type_selection_required=False,
        has_provisioned_vm=True, has_completed_hatch_activation=True), **changes)


@pytest.mark.parametrize('changes,expected', [
    ({'waitlist_status': 'WAITLISTED'}, 'NO_ACCESS'),
    ({'has_cleared_acquisition': False, 'waitlist_available': True, 'waitlist_status': 'WAITLISTED'}, 'ALREADY_WAITLISTED'),
    ({'has_cleared_acquisition': False, 'waitlist_available': True, 'waitlist_status': 'LIMITED'}, 'LIMITED_WAITLIST'),
    ({'retos': {}}, 'RETOS'),
    ({'has_cleared_acquisition': False, 'waitlist_available': True}, 'REQUEST_WAITLIST'),
    ({'has_cleared_acquisition': False, 'invite_code_entry_available': True}, 'REQUEST_INVITE_CODE'),
])
def test_e8_combinations_with_no_access(changes, expected):
    result = st.verdict(st.build_snapshot(activation(has_hatch_access=False, **changes)))
    assert result['state'] == expected
    assert 'NO_ACCESS' in result['blockers']
    assert result['usable'] is False


def test_aggregate_only_never_proves_full_activation():
    access = st.build_snapshot(activation())['access']
    assert st.from_access(access) == 'LOADING'
    assert st.from_public({'access': access})['usable'] is False
    assert st.from_public({'activation_snapshot': activation()})['state'] == 'FULLY_ACTIVATED'


def test_full_round_preserves_auxiliary_failure_and_age_requirement():
    snapshot = st.build_snapshot(activation(), age={'__error__': 'timeout'}, age_supplied=True)
    assert st.from_public({'diagnostic_snapshot': snapshot})['state'] == 'QUERY_FAILED'
    client = object.__new__(MuseAppClient)
    client.begin_status_observation()
    client._diagnostic_responses = {
        ('/hatch/activation_statuses', 'session'): (200, activation()),
        ('/hatch/activation_statuses', 'installation'): (200, activation(has_hatch_access=False)),
        ('/hatch/tos_status', 'session'): (200, {'has_accepted_tos': True}),
        ('/hatch/age_verification/status', 'session'): (200, {'state': 'REQUIRED'}),
    }
    assert st.verdict(client.diagnostic_snapshot())['state'] == 'AGE_VERIFICATION'
    client.begin_status_observation()
    assert st.verdict(client.diagnostic_snapshot())['state'] == 'QUERY_FAILED'


@pytest.fixture
def maintenance(monkeypatch, tmp_path, muse_bound_runtime):
    engine = create_engine('sqlite:///' + (tmp_path / 'maintenance.db').as_posix())
    SQLModel.metadata.create_all(engine)
    monkeypatch.setattr(db, 'engine', engine)
    credentials = {'abra_access_token': 'old-access', 'refresh_token': 'old-refresh',
                   'abra_user_id': 'uid', 'frl_access_token': 'keep-frl', 'frl_account_id': 'fid'}
    with Session(engine) as session:
        attempt = db.MuseAttempt(id='maintenance', task_id='offline', email='offline@example.invalid',
            device_id='offline', waterfall_id='offline', public_json='{"registration":"created"}',
            credentials_cipher=secret_box.encrypt_json(credentials))
        account = db.AccountModel(platform='muse', email=attempt.email, password='',
                                  extra_json='{"muse_attempt_id":"maintenance"}')
        wrong = db.AccountModel(platform='chatgpt', email='other@example.invalid', password='')
        session.add_all([attempt, account, wrong]); session.commit()
        ids = account.id, wrong.id
    calls = []
    def post(headers, path, body):
        with Session(engine) as session:
            row = session.get(db.MuseAttempt, 'maintenance')
            assert json.loads(row.public_json)['token_refresh']['outcome'] == 'submitted'
        calls.append((path, body))
        return 200, {'access_token': 'new-access', 'refresh_token': 'new-refresh',
                     'abra_user_id': 'uid', 'expires_in': 3600}
    monkeypatch.setattr(repair, '_post', post)
    yield engine, ids, calls
    engine.dispose()


def read(engine):
    with Session(engine) as session:
        row = session.get(db.MuseAttempt, 'maintenance')
        return secret_box.decrypt_json(row.credentials_cipher), json.loads(row.public_json)


def test_refresh_default_dry_run_then_rotates_atomically(maintenance):
    engine, _, calls = maintenance
    assert token_refresh.refresh_credentials('maintenance')['dry_run'] is True
    assert calls == []
    result = token_refresh.refresh_credentials('maintenance', dry_run=False)
    assert result['ok'] is True
    assert calls == [('/hatch/refresh_access_token', {'refresh_token': 'old-refresh'})]
    credentials, public = read(engine)
    assert credentials['abra_access_token'] == 'new-access'
    assert credentials['refresh_token'] == 'new-refresh'
    assert credentials['frl_access_token'] == 'keep-frl'
    assert public['token_refresh']['outcome'] == 'updated'
    assert all(value not in json.dumps([public, result]) for value in ('old-refresh', 'new-refresh', 'new-access'))


@pytest.mark.parametrize('code,body,error', [
    (401, {}, 'refresh_rejected'),
    (403, {'type': 'checkpointRequired'}, 'checkpoint_required'),
    (-1, {}, 'refresh_result_unknown'),
    (200, {'access_token': 'bad'}, 'refresh_result_unknown'),
    (200, {'access_token': 'bad', 'refresh_token': 'bad', 'abra_user_id': 'different'}, 'refresh_result_unknown'),
])
def test_refresh_failure_never_overwrites_credentials(maintenance, monkeypatch, code, body, error):
    engine, _, _ = maintenance
    monkeypatch.setattr(repair, '_post', lambda *a: (code, body))
    result = token_refresh.refresh_credentials('maintenance', dry_run=False)
    assert result['ok'] is False
    assert result['error'] == error
    assert read(engine)[0]['abra_access_token'] == 'old-access'
    if error == 'refresh_result_unknown':
        monkeypatch.setattr(repair, '_post', lambda *a: pytest.fail('unknown result was replayed'))
        assert token_refresh.refresh_credentials('maintenance', dry_run=False)['error'] == 'previous_refresh_result_unknown'


def test_missing_refresh_token_does_not_send_or_login(maintenance, monkeypatch):
    engine, _, calls = maintenance
    with Session(engine) as session:
        row = session.get(db.MuseAttempt, 'maintenance')
        row.credentials_cipher = secret_box.encrypt_json({'abra_access_token': 'old-access'})
        session.add(row); session.commit()
    result = token_refresh.refresh_credentials('maintenance', dry_run=False)
    assert result['error'] == 'refresh_token_missing'
    assert result['need_manual'] is True
    assert calls == []


def test_interrupted_refresh_intent_is_not_replayed(maintenance, monkeypatch):
    engine, _, calls = maintenance
    with Session(engine) as session:
        row = session.get(db.MuseAttempt, 'maintenance')
        row.public_json = '{"token_refresh":{"outcome":"submitted"}}'
        session.add(row); session.commit()
    assert token_refresh.refresh_credentials('maintenance', dry_run=False)['error'] == 'previous_refresh_result_unknown'
    assert calls == []


def test_repair_default_previews_and_explicit_run_reloads_saved_token(maintenance, monkeypatch):
    engine, _, calls = maintenance
    def state(row, headers):
        return 'FULLY_ACTIVATED' if headers and headers.get('Authorization') == 'Bearer new-access' else 'CREDENTIAL_LOST'
    monkeypatch.setattr(repair, '_read_state', state)
    monkeypatch.setattr(repair.live_state, 'refresh_account', lambda _: {'state': 'FULLY_ACTIVATED'})
    assert repair.repair_account('maintenance')['planned_actions'] == ['refresh_token']
    assert calls == []
    assert repair.repair_account('maintenance', dry_run=False)['error'] == 'action_confirmation_required'
    assert calls == []
    result = repair.repair_account('maintenance', dry_run=False, allowed_actions=('refresh_token',))
    assert result['ok'] is True
    assert len(calls) == 1
    assert read(engine)[1]['last_repair']['steps'][0]['ok'] is True


def test_scoped_endpoint_rejects_wrong_account_and_unconfirmed_actions(maintenance, monkeypatch):
    from api.muse import router
    _, (account_id, wrong_id), calls = maintenance
    app = FastAPI(); app.include_router(router, prefix='/api')
    seen = []
    monkeypatch.setattr(repair, 'repair_account', lambda attempt_id, **kw: seen.append((attempt_id, kw)) or {'ok': True})
    with TestClient(app) as client:
        url = f'/api/muse/accounts/{account_id}/repair'
        assert client.post(url, json={}).status_code == 200
        assert seen[-1][1]['dry_run'] is True
        assert client.post(url, json={'dry_run': False}).status_code == 400
        assert client.post(url, json={'dry_run': False, 'confirmed_account_id': wrong_id, 'actions': ['refresh_token']}).status_code == 400
        assert client.post(url, json={'actions': ['lease_vm']}).status_code == 400
        assert client.post(f'/api/muse/accounts/{wrong_id}/repair', json={}).status_code == 404
        assert client.post(url, json={'dry_run': False, 'confirmed_account_id': account_id, 'actions': ['refresh_token']}).status_code == 200
    assert calls == []


def test_lease_helper_cannot_bypass_account_and_action_grant(monkeypatch):
    calls = []
    monkeypatch.setattr(repair, '_post', lambda h, path, body: calls.append((path, body)) or (200, {'vm_lease_attestation_requested': True}))
    result = repair._do_lease(None, {})
    assert calls == []
    assert result['ok'] is False and result['outcome'] == 'not_executed'
    assert result['error'] == 'not_found'
    assert repair._do_relogin(type('Row', (), {'id': 'offline'})(), {})['need_manual'] is True

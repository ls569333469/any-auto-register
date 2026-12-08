"""逐端点状态及历史，真实入口＋临时SQLite＋假模块，不访问设备/官网。"""
from copy import deepcopy
import json
from types import SimpleNamespace
from urllib.parse import urlsplit, parse_qs
from uuid import uuid4

import pytest
import requests
from sqlmodel import Session, SQLModel, create_engine

from core import db
from core.secret_box import secret_box
from platforms.muse import live_state
from platforms.muse.app_storage import AppJournal, private_result
from platforms.muse.status_observation import (ACTIVATION, TERMS, AGE, apply_observations,
                                               endpoint_observation, valid_status_body)


def activation(**changes):
    return dict(dict(has_hatch_access=True, has_cleared_acquisition=True,
        invite_code_entry_available=False, waitlist_available=False,
        ccv_status='not_required', is_in_geoblocked_region=False, is_nda_required=False,
        is_tos_accepted=True, hatch_wearables_linked=True, requires_name=False,
        is_vm_type_selection_required=False, has_provisioned_vm=True,
        has_completed_hatch_activation=True), **changes)


@pytest.fixture
def scenario(monkeypatch, tmp_path, muse_bound_runtime):
    engine = create_engine('sqlite:///' + (tmp_path / 'history.db').as_posix())
    SQLModel.metadata.create_all(engine)
    monkeypatch.setattr(db, 'engine', engine)
    journal = AppJournal(task_id='offline', email=f'{uuid4()}@example.test')
    journal.save({'registration': 'created', 'credentials': 'stored', 'persistence': 'saved',
        'device_id': muse_bound_runtime.installation_id,
        'runtime_binding': muse_bound_runtime.public(), 'runtime_binding_private': muse_bound_runtime.private()},
        credentials={'abra_access_token': 'private-access-token', 'abra_user_id': 'uid',
                     'frl_access_token': 'private-frl-token', 'frl_account_id': 'fid'})
    with Session(engine) as session:
        account = db.AccountModel(platform='muse', email=f'{uuid4()}@wrong.test', password='',
            extra_json=json.dumps({'muse_attempt_id': journal.id}))
        linked = db.AccountModel(platform='muse', email=journal_email(engine, journal.id), password='',
            extra_json=json.dumps({'muse_attempt_id': journal.id}))
        session.add_all([account, linked]); session.commit()
        account_id = linked.id
    state = {'replies': {
        (ACTIVATION, 'session'): (200, activation()),
        (TERMS, 'session'): (200, {'has_accepted_tos': True}),
        (AGE, 'session'): (200, {'state': 'NOT_REQUIRED'}),
        (ACTIVATION, 'installation'): (200, activation(has_hatch_access=False,
            has_cleared_acquisition=False, waitlist_available=True, waitlist_status='waitlisted', ccv_status='blocked')),
    }, 'calls': [], 'journal': journal, 'account_id': account_id, 'engine': engine}
    def post(url, **kwargs):
        assert url == muse_bound_runtime.endpoint + '/forward'
        request = kwargs['json']
        assert request['headers']['Authorization'] == 'Bearer private-access-token'
        parts = urlsplit(request['url'])
        query = parse_qs(parts.query)
        scope = 'installation' if 'device_id' in query else 'session'
        if scope == 'installation':
            assert query['device_id'] == [muse_bound_runtime.installation_id]
        state['calls'].append((parts.path, scope))
        reply = state['replies'][(parts.path, scope)]
        if isinstance(reply, Exception):
            raise reply
        code, data = reply
        body = data if isinstance(data, str) else json.dumps(data)
        return SimpleNamespace(raise_for_status=lambda: None, json=lambda: {'result': f'{code}|{body}'})
    monkeypatch.setattr(live_state.requests, 'post', post)
    yield state
    engine.dispose()


def journal_email(engine, attempt_id):
    with Session(engine) as session:
        return session.get(db.MuseAttempt, attempt_id).email


def refresh(state):
    result = live_state.refresh_account(state['journal'].id)
    with Session(state['engine']) as session:
        row = session.get(db.MuseAttempt, state['journal'].id)
        public = json.loads(row.public_json)
        account = session.get(db.AccountModel, state['account_id']).get_extra()['muse_result']
        records = secret_box.decrypt_json(row.evidence_cipher)
    assert public['diagnostics'] == account['diagnostics']
    assert public['diagnostics']['access'] == public['access'] == account['access']
    assert 'private-access-token' not in json.dumps(public)
    return result, public, records


def keyed(entries):
    return {(item['path'], item['query_context']): item for item in entries}


def test_session_and_installation_do_not_change_each_other(scenario):
    result, public, records = refresh(scenario)
    assert result['state'] == 'FULLY_ACTIVATED'
    assert public['access']['waitlist'] == 'unknown'
    assert public['access']['waitlist_device'] == 'joined'
    assert public['access']['age_verification'] == 'not_required'
    assert len(public['diagnostics']['last_check']['endpoints']) == 4
    history = keyed(public['diagnostics']['last_valid_snapshot'])
    assert history[ACTIVATION, 'session']['snapshot']['vm'] == 'provisioned'
    assert history[ACTIVATION, 'installation']['snapshot']['age_verification'] == 'blocked'
    assert all(item['stale'] is False for item in history.values())
    refs = public['diagnostics']['last_check']['endpoints']
    assert all(item['evidence_ref'].startswith('evidence_cipher:') for item in refs)
    for item in refs:
        index = int(item['evidence_ref'].rsplit(':', 1)[1])
        assert records[index]['runtime_binding']['installation_id'] == 'APP-INSTALLATION'


def test_failure_keeps_history_separate_and_does_not_erase_other_current_facts(scenario):
    _, original, _ = refresh(scenario)
    before = keyed(original['diagnostics']['last_valid_snapshot'])[ACTIVATION, 'session']
    scenario['replies'][ACTIVATION, 'session'] = (401, {'type': 'session_invalid'})
    result, public, _ = refresh(scenario)
    assert result['state'] == 'CREDENTIAL_LOST'
    assert public['registration'] == 'created' and public['persistence'] == 'saved'
    assert public['access']['vm'] == 'unknown'
    assert public['access']['terms'] == 'accepted'
    assert public['access']['age_verification'] == 'not_required'
    history = keyed(public['diagnostics']['last_valid_snapshot'])
    after = history[ACTIVATION, 'session']
    assert after['stale'] is True and after['checked_at'] == before['checked_at']
    assert after['snapshot']['vm'] == 'provisioned'
    assert history[TERMS, 'session']['stale'] is False
    latest = keyed(public['diagnostics']['last_check']['endpoints'])[ACTIVATION, 'session']
    assert latest['http_status'] == 401 and latest['business_code'] == 'session_invalid'


@pytest.mark.parametrize('path,code,data,expected', [
    (TERMS, 401, {'type': 'session_invalid'}, 'CREDENTIAL_LOST'),
    (AGE, 401, {'type': 'invalid_token'}, 'CREDENTIAL_LOST'),
    (TERMS, 403, {'type': 'checkpointRequired'}, 'CHECKPOINT_REQUIRED'),
    (AGE, 403, {'type': 'checkpointRequired'}, 'CHECKPOINT_REQUIRED'),
    (AGE, 429, {}, 'QUERY_FAILED'),
    (TERMS, 200, {'has_accepted_tos': 'false'}, 'QUERY_FAILED'),
    (AGE, 200, {'state': 'NEW_SERVER_STATE'}, 'QUERY_FAILED'),
])
def test_auxiliary_codes_remain_independent(scenario, path, code, data, expected):
    scenario['replies'][path, 'session'] = code, data
    result, public, _ = refresh(scenario)
    assert result['state'] == expected
    assert public['access']['vm'] == 'provisioned'
    observed = keyed(public['diagnostics']['last_check']['endpoints'])[path, 'session']
    assert observed['http_status'] == code
    assert observed['outcome'] == ('rate_limited' if code == 429 else
        'authentication_failed' if code == 401 else 'invalid_response' if code == 200 else 'unconfirmed')


def test_installation_authentication_failure_is_not_account_authentication_failure(scenario):
    scenario['replies'][ACTIVATION, 'installation'] = 401, {'type': 'session_invalid'}
    result, public, _ = refresh(scenario)
    assert result['state'] == 'FULLY_ACTIVATED'
    assert public['access']['waitlist_device'] == 'unknown'
    assert keyed(public['diagnostics']['last_check']['endpoints'])[ACTIVATION, 'installation']['http_status'] == 401


def test_timeout_is_preserved_without_inventing_http_or_a_response(scenario):
    scenario['replies'][AGE, 'session'] = requests.Timeout('private-diagnostic-message')
    result, public, records = refresh(scenario)
    assert result['state'] == 'QUERY_FAILED'
    observed = keyed(public['diagnostics']['last_check']['endpoints'])[AGE, 'session']
    assert observed['http_status'] is None and observed['outcome'] == 'transport_failed'
    assert observed['evidence_ref']
    record = records[int(observed['evidence_ref'].rsplit(':', 1)[1])]
    assert record['response_source'] is None and record['http_status'] is None
    assert record['error_type'] == 'Timeout'
    assert 'private-diagnostic-message' not in json.dumps(public)


@pytest.mark.parametrize('bad', ['not-json', 'null', '[]', '{"access_token":"private-token"}'])
def test_200_unknown_body_does_not_replace_valid_history(scenario, bad):
    _, original, _ = refresh(scenario)
    history = keyed(original['diagnostics']['last_valid_snapshot'])[ACTIVATION, 'session']
    scenario['replies'][ACTIVATION, 'session'] = 200, bad
    result, public, _ = refresh(scenario)
    assert result['state'] == 'QUERY_FAILED'
    assert public['access']['vm'] == 'unknown'
    old = keyed(public['diagnostics']['last_valid_snapshot'])[ACTIVATION, 'session']
    assert old['checked_at'] == history['checked_at'] and old['stale'] is True
    assert 'private-token' not in json.dumps(public)


def test_new_success_replaces_only_its_own_history(scenario):
    refresh(scenario)
    scenario['replies'][TERMS, 'session'] = 500, {}
    _, failure, _ = refresh(scenario)
    previous = keyed(failure['diagnostics']['last_valid_snapshot'])[TERMS, 'session']
    scenario['replies'][TERMS, 'session'] = 200, {'has_accepted_tos': False}
    result, public, _ = refresh(scenario)
    current = keyed(public['diagnostics']['last_valid_snapshot'])[TERMS, 'session']
    assert current['stale'] is False and current['snapshot']['terms'] == 'not_accepted'
    assert current['checked_at'] != previous['checked_at']
    assert result['state'] == 'DISCLOSURE_ToS'


def test_capture_failure_keeps_the_actual_status(scenario, monkeypatch):
    monkeypatch.setattr(live_state, 'capture_exchange', lambda **kwargs: (_ for _ in ()).throw(OSError('private-error')))
    result, public, _ = refresh(scenario)
    assert result['state'] == 'FULLY_ACTIVATED'
    assert public['evidence_storage'] == 'incomplete'
    assert all(item['http_status'] == 200 and item['evidence_status'] == 'failed'
               for item in public['diagnostics']['last_check']['endpoints'])


def test_later_failure_in_same_round_marks_earlier_success_as_history():
    good = endpoint_observation(ACTIVATION, 'installation', 200, {'waitlist_status': None}, checked_at='2026-12-08T00:00:00Z')
    failed = endpoint_observation(ACTIVATION, 'installation', 403, {}, checked_at='2026-12-08T00:00:01Z')
    public = {'access': {'waitlist': 'unknown'}}
    apply_observations(public, [good, failed])
    assert public['diagnostics']['last_valid_snapshot'][0]['stale'] is True
    assert public['diagnostics']['last_check']['endpoints'] == [good, failed]


def test_nullable_waitlist_is_a_valid_unknown_not_successful_admission():
    assert valid_status_body(ACTIVATION, {'waitlist_status': None})
    observation = endpoint_observation(ACTIVATION, 'session', 200, {'waitlist_status': None})
    assert observation['snapshot']['waitlist'] == 'unknown'
    assert observation['snapshot']['hatch_access'] == 'unknown'


@pytest.mark.parametrize('field', ['has_hatch_access', 'has_cleared_acquisition',
    'invite_code_entry_available', 'waitlist_available', 'has_provisioned_vm'])
def test_target_apk_nullable_boolean_is_unknown_not_malformed(scenario, field):
    scenario['replies'][ACTIVATION, 'session'] = 200, activation(**{field: None})
    result, public, _ = refresh(scenario)
    assert result['state'] == 'LOADING'
    item = keyed(public['diagnostics']['last_check']['endpoints'])[ACTIVATION, 'session']
    assert item['http_status'] == 200 and item['outcome'] == 'received'
    assert public['access']['age_verification'] == 'not_required'


def test_account_id_without_matching_attempt_cannot_override_another_account(scenario):
    journal = scenario['journal']
    with Session(scenario['engine']) as session:
        account = session.get(db.AccountModel, scenario['account_id'])
        account.extra_json = json.dumps({'muse_attempt_id': 'unrelated-attempt'})
        session.add(account)
        row = session.get(db.MuseAttempt, journal.id)
        public = private_result(row)
        public['account_id'] = account.id
        from platforms.muse.app_storage import seal_public_result
        seal_public_result(row, public)
        session.add(row); session.commit()
    result = live_state.refresh_account(journal.id)
    assert result['account_sync'] == 'no_linked_account'
    with Session(scenario['engine']) as session:
        account = session.get(db.AccountModel, scenario['account_id'])
        assert account.get_extra() == {'muse_attempt_id': 'unrelated-attempt'}


def test_protocol_client_records_auxiliary_401_and_resets_rounds():
    from platforms.muse.app_protocol import MuseAppClient, AppContext
    from platforms.muse.account_state import verdict
    class Response:
        status_code = 200
        headers = {}
        def __init__(self, code, data):
            self.status_code, self.data = code, data
            self.text = json.dumps(data)
            self.content = self.text.encode('utf-8')
        def json(self): return self.data
        def __enter__(self): return self
        def __exit__(self, *args): pass
    replies = [Response(200, activation()), Response(200, {'has_accepted_tos': True}),
               Response(401, {'type': 'session_invalid'}), Response(200, {'waitlist_status': None})]
    session = SimpleNamespace(get=lambda *a, **kw: replies.pop(0), close=lambda: None)
    client = MuseAppClient(context=AppContext('device', 'flow'), proxy_url=None, transport='tigon', session=session)
    client.load_status_credentials({'abra_access_token': 'private-access', 'abra_user_id': 'uid',
                                   'frl_access_token': 'private-frl', 'frl_account_id': 'fid'})
    client.begin_status_observation()
    client.read_activation_status(); client.read_terms_status(); client.read_age_verification_status()
    client.read_activation_status(with_device_context=True)
    assert verdict(client.diagnostic_snapshot())['state'] == 'CREDENTIAL_LOST'
    assert len(client.diagnostic_observations()) == 4
    assert client.diagnostic_observations()[-1]['query_context'] == 'installation'
    assert client.diagnostic_observations()[2]['http_status'] == 401
    client.begin_status_observation()
    assert client.diagnostic_observations() == []
    assert verdict(client.diagnostic_snapshot())['state'] == 'QUERY_FAILED'
    assert client.diagnostic_snapshot()['http_status'] is None


@pytest.mark.parametrize('state', ['legacy_unbound', 'identity_changed', 'configuration_conflict', 'unavailable'])
def test_binding_failure_records_unattempted_check_and_keeps_history(scenario, monkeypatch, state):
    _, original, _ = refresh(scenario)
    from platforms.muse import runtime_binding
    def reject(*args):
        raise runtime_binding.BindingError(state, 'private-reason')
    monkeypatch.setattr(runtime_binding, 'load_attempt_binding', reject)
    before = len(scenario['calls'])
    result, public, _ = refresh(scenario)
    assert result['error'] == state and result['diagnostics_persisted'] is True
    assert len(scenario['calls']) == before
    assert public['registration'] == 'created'
    assert public['access']['vm'] == 'unknown'
    assert all(item['stale'] for item in public['diagnostics']['last_valid_snapshot'])
    assert len(public['diagnostics']['last_valid_snapshot']) == len(original['diagnostics']['last_valid_snapshot'])
    assert all(item['http_status'] is None and item['outcome'] == state
               for item in public['diagnostics']['last_check']['endpoints'])


@pytest.mark.parametrize('completed', [1, 2])
def test_binding_change_mid_query_preserves_completed_facts_and_stops(scenario, monkeypatch, completed):
    refresh(scenario)
    scenario['calls'].clear()
    from platforms.muse import runtime_binding
    def check():
        if len(scenario['calls']) >= completed:
            raise runtime_binding.BindingError('identity_changed', 'private-reason')
    monkeypatch.setattr(runtime_binding, 'check_active_binding', check)
    result, public, records = refresh(scenario)
    assert result['error'] == 'identity_changed' and result['diagnostics_persisted'] is True
    assert len(scenario['calls']) == completed
    observations = public['diagnostics']['last_check']['endpoints']
    assert len(observations) == 4
    assert all(item['http_status'] == 200 and item['outcome'] == 'received'
               and item['evidence_ref'] for item in observations[:completed])
    assert all(item['http_status'] is None and item['outcome'] == 'identity_changed'
               and not item.get('evidence_ref') for item in observations[completed:])
    history = keyed(public['diagnostics']['last_valid_snapshot'])
    assert all(history[item['path'], item['query_context']]['stale'] is False
               for item in observations[:completed])
    assert all(history[item['path'], item['query_context']]['stale'] is True
               for item in observations[completed:])
    assert public['access']['age_verification'] == 'unknown'
    assert '未发出远端状态请求' not in json.dumps(public['access'], ensure_ascii=False)


def test_malformed_legacy_history_is_not_used_as_current_state():
    public = {'access': {'vm': 'unknown'}, 'diagnostics': {'last_valid_snapshot': 42}}
    assert apply_observations(public, [])['last_valid_snapshot'] == []

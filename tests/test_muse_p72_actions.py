"""P72后续动作：真实临时库与OS锁，远端仅用确定性假响应。"""
import json
from types import SimpleNamespace

import pytest
import requests
from sqlmodel import SQLModel, Session, create_engine

from core import db
from platforms.muse import account_state as st, action_contract as actions, runtime_binding, app_storage


def snapshot(**changes):
    raw = dict(has_hatch_access=True, has_cleared_acquisition=True,
        invite_code_entry_available=False, waitlist_available=False,
        ccv_status='not_required', is_in_geoblocked_region=False, is_nda_required=False,
        is_tos_accepted=True, hatch_wearables_linked=True, requires_name=False,
        is_vm_type_selection_required=False, has_provisioned_vm=False,
        has_completed_hatch_activation=False)
    raw.update(changes)
    return st.build_snapshot(raw, registration='created')


@pytest.fixture
def attempt(tmp_path, monkeypatch, muse_bound_runtime):
    engine = create_engine('sqlite:///' + (tmp_path / 'actions.db').as_posix())
    SQLModel.metadata.create_all(engine)
    monkeypatch.setattr(db, 'engine', engine)
    journal = app_storage.AppJournal(task_id='offline-actions', email='actions@example.test')
    journal.save({'registration': 'created', 'credentials': 'stored',
        'muse_first_name': 'Real', 'muse_last_name': 'Person',
        'runtime_binding': muse_bound_runtime.public(), 'runtime_binding_private': muse_bound_runtime.private()},
        credentials={'abra_access_token': 'private-token', 'abra_user_id': 'uid',
                     'frl_access_token': 'private-frl', 'frl_account_id': 'fid'})
    yield engine, journal, muse_bound_runtime
    engine.dispose()


def saved(attempt, *, private=False):
    engine, journal, _ = attempt
    with Session(engine) as session:
        row = session.get(db.MuseAttempt, journal.id)
        return app_storage.private_result(row) if private else json.loads(row.public_json)


def run(attempt, send, **kwargs):
    _, journal, binding = attempt
    with runtime_binding.locked_binding(binding.endpoint, binding):
        return actions.execute_action(journal.id, 'lease_vm', snapshot(),
            {'hatchling_vm_type': 0, 'notary_token': True, 'device_id': 'APP-INSTALLATION'}, send, authorized=True, **kwargs)


@pytest.mark.parametrize('changes', [
    {'ccv_status': 'ccv_required'}, {'ccv_status': 'blocked'},
    {'is_in_geoblocked_region': True}, {'is_nda_required': True},
    {'has_hatch_access': False}, {'has_provisioned_vm': True},
    {'has_provisioned_vm': None}, {'has_cleared_acquisition': None},
    {'is_vm_type_selection_required': True}, {'retos': {}},
    {'hatch_wearables_linked': False}, {'requires_name': True},
])
def test_lease_never_skips_prior_conditions(changes):
    assert actions.precondition('lease_vm', snapshot(**changes), {'hatchling_vm_type': 0, 'notary_token': True, 'device_id': 'APP-INSTALLATION'},
                                authorized=True) is not None


@pytest.mark.parametrize('authorized', [False, None, 'true', 1])
def test_grant_is_explicit_boolean(authorized):
    assert actions.precondition('lease_vm', snapshot(), {'hatchling_vm_type': 0, 'notary_token': True, 'device_id': 'APP-INSTALLATION'},
        authorized=authorized) == 'action_confirmation_required'


@pytest.mark.parametrize('profile', [{}, {'first_name': 'Only'},
    {'first_name': 'Real', 'last_name': ' '}, {'first_name': 123, 'last_name': 'Person'}])
def test_name_never_falls_back_or_coerces(profile):
    assert actions.precondition('viewer_name', snapshot(requires_name=True), profile,
        authorized=True) == 'explicit_profile_required'


def test_intent_precedes_post_and_is_encrypted(attempt):
    def send(path, payload):
        assert saved(attempt)['action_intents'][0]['outcome'] == 'submitted'
        private = saved(attempt, private=True)['action_intents'][0]
        assert private['request_payload'] == payload
        assert private['runtime_binding']['node_key'] == attempt[2].node_key
        assert private['precondition_snapshot']['registration'] == 'created'
        assert private['authorization'] == {'source': 'explicit_action', 'action': 'lease_vm', 'confirmed': True}
        assert path == '/hatch/lease_vm'
        return 200, {'vm_list': []}
    result = run(attempt, send)
    assert result['ok'] is True and result['outcome'] == 'responded'
    public = saved(attempt)['action_intents'][0]
    assert public['http_status'] == 200
    assert 'request_payload' not in public and 'payload_digest' not in public


@pytest.mark.parametrize('code', [-1, 500, 503])
def test_uncertain_result_blocks_next_post(attempt, code):
    calls = []
    def send(*args):
        calls.append(args)
        return code, {}
    assert run(attempt, send)['outcome'] == 'unknown'
    assert run(attempt, send)['error'] == 'previous_action_result_unknown'
    assert len(calls) == 1 and saved(attempt)['action_intents'][0]['http_status'] == (code if code > 0 else None)


def test_crash_after_commit_blocks_replay(attempt):
    def crash(*args):
        raise SystemExit('simulated process exit')
    with pytest.raises(SystemExit):
        run(attempt, crash)
    assert saved(attempt)['action_intents'][0]['outcome'] == 'submitted'
    assert run(attempt, lambda *a: pytest.fail('不能重放'))['error'] == 'previous_action_result_unknown'


def test_exception_saved_as_unknown_without_private_message(attempt):
    def fail(*args):
        raise requests.Timeout('private proxy credentials')
    with pytest.raises(requests.Timeout):
        run(attempt, fail)
    public = saved(attempt)
    assert public['action_intents'][0]['outcome'] == 'unknown'
    assert public['action_intents'][0]['error'] == 'Timeout'
    assert 'private proxy credentials' not in json.dumps(public)


def test_intent_failure_prevents_remote_write(attempt, monkeypatch):
    monkeypatch.setattr(app_storage, 'seal_public_result',
        lambda *a, **kw: (_ for _ in ()).throw(OSError('local storage')))
    with pytest.raises(OSError):
        run(attempt, lambda *a: pytest.fail('意图未保存不能POST'))


def test_response_and_later_engine_save_preserve_replay_guard(attempt):
    stale = saved(attempt, private=True)
    assert run(attempt, lambda *a: (200, {}))['ok'] is True
    attempt[1].save(stale)
    assert saved(attempt)['action_intents'][0]['outcome'] == 'responded'
    assert run(attempt, lambda *a: pytest.fail('不得补偿重发'))['error'] == 'action_already_attempted'


def test_proof_request_is_not_success_or_a_second_post(attempt):
    calls = []
    def send(*args):
        calls.append(args)
        return 200, {'vm_lease_attestation_requested': True}
    result = run(attempt, send)
    assert result['ok'] is False and result['need_manual'] is True
    assert result['error'] == 'device_attestation_unavailable'
    assert saved(attempt)['action_intents'][0]['outcome'] == 'runtime_required'
    assert len(calls) == 1


def test_plan_reobserves_and_handles_each_required_action_once(attempt, monkeypatch):
    current = {'hatch_wearables_linked': False, 'requires_name': True, 'has_provisioned_vm': False}
    calls, observes, vms = [], [], []
    def observe():
        observes.append(dict(current))
        return snapshot(**current)
    def send(path, payload):
        calls.append((path, payload))
        if path == '/hatch/wearables/link':
            current['hatch_wearables_linked'] = True
        elif path == '/hatch/viewer/name':
            assert payload == {'first_name': 'Real', 'last_name': 'Person'}
            current['requires_name'] = False
        elif path == '/hatch/lease_vm':
            current.update(has_provisioned_vm=True, has_completed_hatch_activation=True)
            return 200, {'vm_list': [{'vm_id': 'private-vm'}]}
        return 204, {}
    from platforms.muse import advance
    monkeypatch.setattr(advance, '_persist_vms', lambda ident, value: vms.append(value))
    with runtime_binding.locked_binding(attempt[2].endpoint):
        result = actions.execute_plan(attempt[1].id, observe=observe,
            read_terms=lambda: pytest.fail('没有条款分支不能读正文'),
            sender=send, allowed_actions=tuple(actions.PATHS),
            profile={'first_name': 'Real', 'last_name': 'Person'})
    assert [item['step'] for item in result['steps']] == ['wearables_link', 'viewer_name', 'lease_vm']
    assert len(observes) == 4 and len(calls) == 3 and vms == [[{'vm_id': 'private-vm'}]]
    assert 'private-vm' not in json.dumps(saved(attempt))


def test_failed_or_unchanged_action_is_not_repeated_in_plan(attempt):
    calls = []
    with runtime_binding.locked_binding(attempt[2].endpoint):
        result = actions.execute_plan(attempt[1].id, observe=lambda: snapshot(hatch_wearables_linked=False),
            read_terms=lambda: (200, {}), sender=lambda *a: calls.append(a) or (200, {}),
            allowed_actions=('wearables_link',))
    assert len(calls) == 1 and len(result['steps']) == 1


def test_waitlist_cannot_run_through_combined_age_blocker():
    value = snapshot(has_hatch_access=False, has_cleared_acquisition=False,
        waitlist_available=True, ccv_status='ccv_required')
    assert st.verdict(value)['state'] == 'REQUEST_WAITLIST'
    assert actions.precondition('waitlist_join', value, {}, authorized=True) == 'current_conditions_blocked'


def test_unconfirmed_terms_do_not_try_other_request_shapes(attempt):
    with runtime_binding.locked_binding(attempt[2].endpoint):
        result = actions.execute_plan(attempt[1].id, observe=lambda: snapshot(is_tos_accepted=False),
            read_terms=lambda: (200, {'has_accepted_tos': False, 'disclosure_version': 'v2'}),
            sender=lambda *a: pytest.fail('缺当前条款正文不可写'),
            allowed_actions=('accept_tos',))
    assert result['steps'][0]['error'] == 'current_terms_required'


def test_advance_uses_same_durable_gate_and_does_not_resubmit_proof(attempt, monkeypatch):
    from platforms.muse import advance, live_state
    monkeypatch.setattr(live_state, 'build_snapshot', lambda *a, **kw: snapshot())
    monkeypatch.setattr(live_state, 'refresh_account', lambda ident: {'state': 'VM_PROVISIONING'})
    calls = []
    def call(headers, method, path, payload=None, **kwargs):
        calls.append((method, path, payload))
        assert saved(attempt)['action_intents'][0]['outcome'] == 'submitted'
        return 200, {'vm_lease_attestation_requested': True}
    monkeypatch.setattr(advance, '_call', call)
    result = advance.advance(attempt[1].id, allowed_actions=('lease_vm',))
    assert calls == [('POST', '/hatch/lease_vm', {'hatchling_vm_type': 0, 'notary_token': True, 'device_id': 'APP-INSTALLATION'})]
    assert result['need_manual'] is True and result['error'] == 'device_attestation_unavailable'
    assert saved(attempt)['action_intents'][0]['outcome'] == 'runtime_required'
    advance.advance(attempt[1].id, allowed_actions=('lease_vm',))
    assert len(calls) == 1


def test_engine_name_failure_never_uses_sato_or_calls_next_action(attempt):
    from platforms.muse.app_registration_engine import MuseAppRegistrationEngine
    engine = MuseAppRegistrationEngine(SimpleNamespace(config=SimpleNamespace(extra={
        'muse_activate': True, 'muse_set_assistant_name': True})))
    engine.journal = attempt[1]
    calls = []
    class Client:
        def begin_status_observation(self): pass
        def read_activation_status(self): pass
        def read_terms_status(self): pass
        def read_age_verification_status(self): pass
        def diagnostic_snapshot(self): return snapshot(requires_name=True)
        def raw_get(self, *args): pytest.fail('姓名分支无需额外条款')
        def raw_post(self, path, payload):
            calls.append((path, payload))
            return 400, {}
    with runtime_binding.locked_binding(attempt[2].endpoint):
        result = engine._activate(Client(), 'Real', last='Person')
    assert calls == [('/hatch/viewer/name', {'first_name': 'Real', 'last_name': 'Person'})]
    assert result['steps'][0]['outcome'] == 'failed'
    assert saved(attempt)['action_intents'][0]['http_status'] == 400


def test_repair_helper_uses_state_and_intent_contract(attempt, monkeypatch):
    from platforms.muse import repair, live_state
    monkeypatch.setattr(live_state, 'build_snapshot', lambda *a, **kw: snapshot())
    with Session(attempt[0]) as session:
        row = session.get(db.MuseAttempt, attempt[1].id)
        calls = []
        monkeypatch.setattr(repair, '_post', lambda *args: calls.append(args) or (503, {}))
        with runtime_binding.locked_binding(attempt[2].endpoint):
            result = repair._do_lease(row, {}, authorized=True)
    assert len(calls) == 1 and result['outcome'] == 'unknown'
    assert saved(attempt)['action_intents'][0]['outcome'] == 'unknown'


def test_batch_missing_task_does_not_select_unrelated_latest_account(attempt):
    from platforms.muse.batch import BatchRunner
    batch = object.__new__(BatchRunner)
    assert batch._latest_attempt('missing-task') is None
    assert batch._latest_attempt('offline-actions').id == attempt[1].id


def test_invalid_or_unbound_runtime_never_sends(attempt, monkeypatch):
    monkeypatch.setattr(runtime_binding, 'current_binding', lambda: None)
    result = actions.execute_action(attempt[1].id, 'lease_vm', snapshot(),
        {'hatchling_vm_type': 0, 'notary_token': True, 'device_id': 'APP-INSTALLATION'}, lambda *a: pytest.fail('未绑定不能POST'), authorized=True)
    assert result['error'] == 'runtime_binding_required'
    assert 'action_intents' not in saved(attempt)


def test_response_followed_by_local_save_failure_keeps_submitted(attempt, monkeypatch):
    with monkeypatch.context() as patch:
        patch.setattr(actions, '_finish', lambda *a, **kw: (_ for _ in ()).throw(OSError('disk')))
        with pytest.raises(OSError):
            run(attempt, lambda *a: (200, {}))
    assert saved(attempt)['action_intents'][0]['outcome'] == 'submitted'
    assert run(attempt, lambda *a: pytest.fail('已发请求且未落盘不能重放'))['error'] == 'previous_action_result_unknown'


def test_identity_change_between_intent_and_send_stops_post(attempt, monkeypatch):
    checks = []
    def check():
        checks.append(True)
        if len(checks) == 2:
            raise runtime_binding.BindingError('identity_changed', 'private reason')
    monkeypatch.setattr(runtime_binding, 'check_active_binding', check)
    with pytest.raises(runtime_binding.BindingError):
        run(attempt, lambda *a: pytest.fail('设备身份变更后不能POST'))
    assert saved(attempt)['action_intents'][0]['outcome'] == 'unknown'


def test_current_terms_are_sent_once_with_durable_exact_text(attempt):
    text = 'Exact server disclosure\nwith current text'
    calls = []
    def send(path, payload):
        calls.append((path, payload))
        assert saved(attempt, private=True)['action_intents'][0]['request_payload'] == payload
        return 204, {}
    with runtime_binding.locked_binding(attempt[2].endpoint):
        result = actions.execute_plan(attempt[1].id, observe=lambda: snapshot(is_tos_accepted=False),
            read_terms=lambda: (200, {'has_accepted_tos': False,
                'disclosure_version': 'v2', 'disclosure_text': text}),
            sender=send, allowed_actions=('accept_tos',))
    assert calls == [('/hatch/accept_tos', {'disclosure_version': 'v2', 'disclosure_text': text})]
    assert result['steps'][0]['ok'] is True
    assert text not in json.dumps(saved(attempt))


def test_waitlist_request_is_conditional_and_does_not_claim_access(attempt):
    current = snapshot(has_hatch_access=False, has_cleared_acquisition=False, waitlist_available=True)
    with runtime_binding.locked_binding(attempt[2].endpoint):
        result = actions.execute_action(attempt[1].id, 'waitlist_join', current, {},
            lambda path, payload: (201, {}), authorized=True)
    assert result['outcome'] == 'responded'
    assert current['access']['hatch_access'] == 'not_granted'


def test_shared_plan_vm_credentials_survive_stale_engine_save(attempt):
    stale = saved(attempt, private=True)
    vms = [{'vm_id': 'private-vm', 'vm_auth_token': 'private-vm-token', 'vm_ws_url': 'wss://private.example'}]
    with runtime_binding.locked_binding(attempt[2].endpoint):
        actions.execute_plan(attempt[1].id, observe=lambda: snapshot(),
            read_terms=lambda: (200, {}), sender=lambda *a: (200, {'vm_list': vms}),
            allowed_actions=('lease_vm',))
    attempt[1].save(stale)
    assert saved(attempt, private=True)['vm_list'] == vms
    assert saved(attempt, private=True)['vm_auth_token'] == 'private-vm-token'
    assert 'private-vm-token' not in json.dumps(saved(attempt))


@pytest.mark.parametrize('payload', [
    {'hatchling_vm_type': 0},
    {'hatchling_vm_type': 0, 'notary_token': False, 'device_id': 'APP-INSTALLATION'},
    {'hatchling_vm_type': 0, 'notary_token': 'true', 'device_id': 'APP-INSTALLATION'},
])
def test_lease_requires_target_apk_notary_contract(payload):
    assert actions.precondition('lease_vm', snapshot(), payload, authorized=True) == 'unsupported_vm_selection'


def test_lease_rejects_payload_identity_different_from_bound_install(attempt):
    with runtime_binding.locked_binding(attempt[2].endpoint):
        result = actions.execute_action(attempt[1].id, 'lease_vm', snapshot(),
            {'hatchling_vm_type': 0, 'notary_token': True, 'device_id': 'OTHER-INSTALL'},
            lambda *a: pytest.fail('错误设备ID不能发送'), authorized=True)
    assert result['error'] == 'identity_changed'
    assert 'action_intents' not in saved(attempt)

"""P72 manual control: temp DB/control directory, fake ADB and no live HTTP."""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from hashlib import sha256
import json
import threading
from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlmodel import Session

from core import db
from core.task_runtime import StopTaskRequested
from platforms.muse import node_control as control, runtime_binding as runtime, live_state
from platforms.muse.app_registration_engine import MuseAppRegistrationEngine, probe_device_exit
from platforms.muse.app_storage import private_result, seal_public_result
from platforms.muse.node_guard import node_guard, NodeControlBlocked
from platforms.muse.status_observation import ACTIVATION, TERMS, AGE
from test_muse_p72_nodes import isolated, harness, child, NODE

TOKEN = 'a' * 64
OTHER = 'b' * 64


@pytest.fixture
def target(harness):
    journal = harness['seed']()
    with Session(db.engine) as session:
        attempt = session.get(db.MuseAttempt, journal.id)
        account = db.AccountModel(platform='muse', email=attempt.email, password='',
            extra_json=json.dumps({'muse_attempt_id': journal.id}))
        session.add(account); session.commit(); account_id = account.id
    return control.resolve_target(account_id)


def valid_refresh():
    return {'state': 'AGE_VERIFICATION', 'account_sync': 'updated',
            'diagnostics': {'last_check': {'endpoints': [
                {'path': path, 'query_context': scope, 'outcome': 'received', 'http_status': 200}
                for path, scope in [(ACTIVATION, 'session'), (TERMS, 'session'),
                                    (AGE, 'session'), (ACTIVATION, 'installation')]]}}}


def mock_handback(monkeypatch):
    calls = []
    monkeypatch.setattr(control, 'read_page', lambda binding: calls.append('page') or
        {'source':'adb_uiautomator_dump','package_name':binding.package_name,'sha256':'c'*64,'checked_at':'now'})
    monkeypatch.setattr(live_state, 'refresh_account', lambda _: calls.append('status') or valid_refresh())
    return calls


def test_takeover_durable_metadata_no_plain_token_or_identity_headers(target, harness):
    result = control.takeover(target, TOKEN)
    assert result['phase'] == 'manual' and result['manual_allowed']
    text = control._path(NODE).read_text(encoding='utf-8')
    assert TOKEN not in text and 'stale-module-token' not in text and 'APP-ID' not in text
    assert sha256(TOKEN.encode()).hexdigest() in text
    assert 'token_hash' not in control.status(target)
    with pytest.raises(NodeControlBlocked, match='manual_control'):
        with node_guard(NODE):
            pytest.fail('automatic acquired manual node')
    with node_guard(NODE + '-other'):
        pass


def test_request_revokes_checkpoint_and_waits_for_existing_node_lock(target, harness):
    ready, recheck = threading.Event(), threading.Event()
    def ongoing():
        with runtime.locked_binding(target.binding.endpoint, target.binding):
            ready.set(); assert recheck.wait(5)
            engine = MuseAppRegistrationEngine(SimpleNamespace(config=SimpleNamespace(extra={})))
            with pytest.raises(StopTaskRequested, match='manual_control'):
                engine.checkpoint()
    with ThreadPoolExecutor(max_workers=1) as pool:
        running = pool.submit(ongoing); assert ready.wait(5)
        first = control.takeover(target, TOKEN)
        assert first['phase'] == 'takeover_requested' and first['manual_allowed'] is False
        assert first['error'] == 'waiting_for_inflight_operations'
        recheck.set(); running.result(timeout=5)
    assert control.takeover(target, TOKEN)['manual_allowed'] is True


def test_other_process_and_database_cannot_bypass_manual_state(target):
    control.takeover(target, TOKEN)
    source = f"""
from platforms.muse.node_guard import node_guard, NodeControlBlocked
try:
    with node_guard({NODE!r}): print('incorrectly_acquired')
except NodeControlBlocked as exc: print(exc.state)
"""
    assert child(source) == 'manual_control'
    assert control.status(target)['phase'] == 'manual'


def test_get_is_local_only_and_other_owner_or_token_cannot_claim(target, harness):
    assert control.status(target)['phase'] == 'automatic'
    assert harness['reads'] == [] and not control._path(NODE).exists()
    control.takeover(target, TOKEN)
    with pytest.raises(control.ControlError, match='另一控制流程'):
        control.takeover(target, OTHER)
    with pytest.raises(control.ControlError):
        control.takeover(replace(target, owner_ref='d'*64), TOKEN)
    assert control.status(replace(target, owner_ref='d'*64))['owned_by_account'] is False


def test_corrupt_control_file_blocks_automatic_entry_and_is_preserved(target):
    path=control._path(NODE); path.parent.mkdir(parents=True,exist_ok=True); path.write_text('{broken',encoding='utf-8')
    with pytest.raises(NodeControlBlocked, match='node_control_unavailable'):
        with node_guard(NODE): pass
    assert path.read_text(encoding='utf-8') == '{broken'


def test_non_utf8_control_file_blocks_instead_of_resetting(target):
    path = control._path(NODE); path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b'\xff\xfe')
    with pytest.raises(NodeControlBlocked, match='node_control_unavailable'):
        with node_guard(NODE): pass
    assert path.read_bytes() == b'\xff\xfe'


@pytest.mark.parametrize('persistent', [False, True])
def test_atomic_control_file_replace_handles_windows_sharing_conflict(target, monkeypatch, persistent):
    control.takeover(target, TOKEN)
    before = control._path(NODE).read_bytes()
    replace_file = control.os.replace
    calls = []
    def replace(source, destination):
        calls.append(True)
        if persistent or len(calls) < 3: raise PermissionError('simulated sharing conflict')
        return replace_file(source, destination)
    monkeypatch.setattr(control.os, 'replace', replace)
    monkeypatch.setattr(control.time, 'sleep', lambda _: None)
    if persistent:
        with pytest.raises(NodeControlBlocked, match='node_control_unavailable'):
            control.takeover(target, TOKEN)
        assert len(calls) == 4 and control._path(NODE).read_bytes() == before
    else:
        assert control.takeover(target, TOKEN)['manual_allowed']
        assert len(calls) == 3


@pytest.mark.parametrize('missing', range(4))
def test_handback_requires_all_four_successful_current_endpoints(target, monkeypatch, missing):
    control.takeover(target, TOKEN); mock_handback(monkeypatch)
    partial = valid_refresh()
    partial['diagnostics']['last_check']['endpoints'].pop(missing)
    monkeypatch.setattr(live_state, 'refresh_account', lambda _: partial)
    result = control.handback(target, TOKEN, manual_finished=True)
    assert result['error'] == 'status_check_failed' and result['phase'] == 'handback_check'


def test_handback_runs_real_guarded_refresh_and_persists_current_observations(target, monkeypatch):
    from test_muse_p72_status_history import activation
    from urllib.parse import urlsplit, parse_qs
    from core.secret_box import secret_box
    monkeypatch.setattr(control, 'read_page', lambda binding: {'source': 'test_page', 'sha256': 'c'*64})
    calls = []
    def forward(url, **kwargs):
        assert url == target.binding.endpoint + '/forward'
        request = kwargs['json']; parts = urlsplit(request['url'])
        scope = 'installation' if 'device_id' in parse_qs(parts.query) else 'session'
        calls.append((parts.path, scope))
        body = {TERMS: {'has_accepted_tos': True}, AGE: {'state': 'NOT_REQUIRED'}}.get(parts.path, activation())
        return SimpleNamespace(raise_for_status=lambda: None, json=lambda: {'result': '200|' + json.dumps(body)})
    monkeypatch.setattr(live_state.requests, 'post', forward)
    control.takeover(target, TOKEN)
    result = control.handback(target, TOKEN, manual_finished=True)
    assert result['phase'] == 'automatic' and result['error'] is None
    assert set(calls) == {(ACTIVATION, 'session'), (TERMS, 'session'), (AGE, 'session'), (ACTIVATION, 'installation')}
    with Session(db.engine) as session:
        row = session.get(db.MuseAttempt, target.attempt_id)
        data = private_result(row)
        assert len(data['diagnostics']['last_check']['endpoints']) == 4
        assert len(secret_box.decrypt_json(row.evidence_cipher)) >= 4


@pytest.mark.parametrize('same_node', [True, False])
def test_unknown_different_attempt_is_checked_by_node(target, harness, monkeypatch, same_node):
    mock_handback(monkeypatch)
    journal = harness['seed']()
    with Session(db.engine) as session:
        row = session.get(db.MuseAttempt, journal.id); public = private_result(row)
        public['action_intents'] = [{'outcome': 'unknown', 'action': 'lease_vm'}]
        if not same_node:
            for key in ('runtime_binding', 'runtime_binding_private'):
                public[key]['node_key'] = NODE + '-other'
        seal_public_result(row, public); session.add(row); session.commit()
    control.takeover(target, TOKEN)
    result = control.handback(target, TOKEN, manual_finished=True)
    assert result['phase'] == ('handback_check' if same_node else 'automatic')
    assert result['error'] == ('previous_result_unknown' if same_node else None)


def test_handback_requires_explicit_finished_confirmation(target, monkeypatch):
    control.takeover(target,TOKEN); calls=mock_handback(monkeypatch)
    with pytest.raises(control.ControlError, match='确认已停止'):
        control.handback(target,TOKEN)
    assert control.status(target)['phase']=='manual' and calls==[]


def test_successful_handback_is_idempotent_but_old_takeover_never_replays(target,monkeypatch):
    control.takeover(target,TOKEN); calls=mock_handback(monkeypatch)
    result=control.handback(target,TOKEN,manual_finished=True)
    assert result['phase']=='automatic' and result['automatic_resumed']
    assert result['page_observation']['source']=='adb_uiautomator_dump'
    assert calls==['page','status']
    with node_guard(NODE): pass
    assert control.handback(target,TOKEN,manual_finished=True)['automatic_resumed']
    assert calls==['page','status']
    with pytest.raises(control.ControlError, match='不能重放'):
        control.takeover(target,TOKEN)
    assert control.takeover(target,OTHER)['manual_allowed']


@pytest.mark.parametrize('missing', ['page','status','binding'])
def test_failed_handback_keeps_automatic_requests_revoked(target,harness,monkeypatch,missing):
    control.takeover(target,TOKEN); calls=mock_handback(monkeypatch)
    if missing=='page':
        monkeypatch.setattr(control,'read_page',lambda _: (_ for _ in ()).throw(control.ControlError('page_unavailable','no page')))
    elif missing=='status':
        monkeypatch.setattr(live_state,'refresh_account',lambda _: {'state':'QUERY_FAILED','account_sync':'updated'})
    else:
        harness['observed']=replace(target.binding,installation_id='CHANGED')
    result=control.handback(target,TOKEN,manual_finished=True)
    assert result['phase']=='handback_check' and result['error']
    assert result['manual_allowed'] is False
    with pytest.raises(NodeControlBlocked):
        with node_guard(NODE): pass
    with pytest.raises(control.ControlError,match='交还核对'):
        control.takeover(target,TOKEN)


@pytest.mark.parametrize('kind',['completion','action','refresh'])
def test_unknown_submission_on_node_prevents_handback_without_replay(target,monkeypatch,kind):
    control.takeover(target,TOKEN); calls=mock_handback(monkeypatch)
    with Session(db.engine) as session:
        row=session.get(db.MuseAttempt,target.attempt_id); public=private_result(row)
        if kind=='completion': row.completion_submitted=True; public['registration']='unknown'
        if kind=='action': public['action_intents']=[{'outcome':'unknown','action':'lease_vm'}]
        if kind=='refresh': public['token_refresh']={'outcome':'submitted'}
        seal_public_result(row,public);session.add(row);session.commit()
    result=control.handback(target,TOKEN,manual_finished=True)
    assert result['error']=='previous_result_unknown' and calls==[]
    assert result['phase']=='handback_check'


def test_read_page_only_exposes_hash_and_checks_muse_package(target,monkeypatch):
    commands=[]
    def read(command):
        commands.append(command)
        # Actual MuMu behavior: without a remote PTY, exit 0 only says dumped.
        if command[command.index('shell') + 1] != '-tt':
            return 'UI hierchary dumped to: /dev/tty\n'
        return ('<?xml version="1.0" encoding="UTF-8"?>\r\n'
                '<hierarchy><node package="com.facebook.aura" text="private OTP 123456"/></hierarchy>'
                '\r\nUI hierchary dumped to: /dev/tty\r\n')
    monkeypatch.setattr(runtime,'_read',read)
    observed=control.read_page(target.binding)
    assert observed['package_name']=='com.facebook.aura' and len(observed['sha256'])==64
    assert '123456' not in str(observed) and commands[0][-1]=='/dev/tty'
    monkeypatch.setattr(runtime,'_read',lambda _: '<hierarchy><node package="android"/></hierarchy>')
    with pytest.raises(control.ControlError,match='Muse在前台'):control.read_page(target.binding)


@pytest.mark.parametrize('output', [
    'UI hierchary dumped to: /dev/tty\n',
    '<hierarchy><node package="com.facebook.aura"></hierarchy>',
    '<!DOCTYPE hierarchy><hierarchy><node package="com.facebook.aura"/></hierarchy>',
])
def test_read_page_rejects_success_message_invalid_xml_and_doctype(target, monkeypatch, output):
    monkeypatch.setattr(runtime, '_read', lambda _: output)
    with pytest.raises(control.ControlError) as caught:
        control.read_page(target.binding)
    assert caught.value.code == 'page_unavailable'


def test_revoked_requests_stop_before_native_forward_or_exit_probe(target,monkeypatch):
    with runtime.locked_binding(target.binding.endpoint,target.binding):
        # Publish while the current thread holds the business lock, as another controller would.
        with control._state_lock(NODE):
            control._save(NODE,dict(schema_version=1,node_key=NODE,phase='takeover_requested',retired_tokens=[],
                token_hash=sha256(TOKEN.encode()).hexdigest(),owner_ref=target.owner_ref,
                binding_fingerprint=control._fingerprint(target.binding),account_id=target.account_id))
        with pytest.raises(runtime.BindingError,match='停止自动操作'):runtime.check_active_binding()
        with pytest.raises(runtime.BindingError):probe_device_exit()


def test_api_confirmation_and_get_no_device_side_effects(target,harness):
    from api.muse import router
    app=FastAPI();app.include_router(router,prefix='/api')
    with TestClient(app) as client:
        path=f'/api/muse/accounts/{target.account_id}/control'
        assert client.get(path).json()['phase']=='automatic'
        assert harness['reads']==[]
        body={'action':'takeover','confirmed_account_id':target.account_id,'control_token':TOKEN}
        assert client.post(path,json={**body,'confirmed_account_id':True}).status_code==422
        assert client.post(path,json={**body,'confirmed_account_id':target.account_id+1}).status_code==400
        assert not control._path(NODE).exists()
        result=client.post(path,json=body)
        assert result.status_code==200 and result.json()['manual_allowed']
        assert client.get(path).json()['manual_allowed'] is False
        assert client.post(path,json={**body,'action':'handback','manual_finished':'true'}).status_code==422
        assert TOKEN not in client.get(path).text

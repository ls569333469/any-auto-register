"""P72节点锁/维护绑定，临时数据库、假模块和真实本地OS锁。"""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from contextlib import contextmanager
import json
import os
import subprocess
import sys
from types import SimpleNamespace
from uuid import uuid4

import pytest
from sqlmodel import Session, SQLModel, create_engine

from core import db
from core.secret_box import secret_box
from platforms.muse import runtime_binding as runtime
from platforms.muse import live_state, repair, advance, token_refresh
from platforms.muse.account_guard import guarded_account, account_guard, accounts_held
from platforms.muse.app_storage import AppJournal, private_result
from platforms.muse.module_endpoint import module_base_url
from platforms.muse.node_guard import node_guard, held_node, NodeBusy, LockOrderError

NODE = 'mumu:00000000-0000-0000-0000-000000000001'


@pytest.fixture(autouse=True)
def isolated(monkeypatch, tmp_path):
    monkeypatch.setenv('LOCALAPPDATA', str(tmp_path / 'shared-control'))
    engine = create_engine('sqlite:///' + (tmp_path / 'nodes.db').as_posix())
    SQLModel.metadata.create_all(engine)
    monkeypatch.setattr(db, 'engine', engine)
    monkeypatch.setattr('requests.post', lambda *a, **kw: pytest.fail('unstubbed network call'))
    yield
    engine.dispose()


@pytest.fixture
def harness(monkeypatch):
    binding = runtime.RuntimeBinding(node_key=NODE, endpoint='http://127.0.0.1:18082',
        adb_serial='127.0.0.1:16416', installation_id='APP-ID', android_user_id=0,
        app_version='18', identity_observed_at='2026-12-08T00:00:00Z',
        headers=(('X-FB-Device-ID', 'APP-ID'), ('Authorization', 'stale-module-token')),
        user_agent='observed-module-ua')
    state = {'observed': binding, 'located': NODE, 'reads': []}
    def collect(endpoint):
        assert held_node() == NODE
        state['reads'].append(endpoint)
        return state['observed']
    monkeypatch.setattr(runtime, 'locate_node', lambda endpoint: ({'node_key': state['located']}, binding.adb_serial))
    monkeypatch.setattr(runtime, 'collect_binding', collect)
    monkeypatch.setattr(runtime, '_read', lambda *a: pytest.fail('unexpected real ADB'))
    def seed(*, bound=True):
        journal = AppJournal(task_id='offline', email=f'{uuid4()}@example.test')
        public = {'registration': 'created', 'device_id': binding.installation_id,
                  'installation_id': binding.installation_id, 'journal_installation_id': journal.device_id}
        if bound:
            public.update(runtime_binding=binding.public(), runtime_binding_private=binding.private())
        journal.save(public, credentials={'abra_access_token': 'token', 'abra_user_id': 'uid',
            'frl_account_id': 'fid', 'frl_access_token': 'frl', 'refresh_token': 'refresh'})
        return journal
    state.update(binding=binding, seed=seed)
    return state


def try_node(key):
    try:
        with node_guard(key):
            return 'acquired'
    except NodeBusy:
        return 'busy'


def child(source, *, runtime_dir='different-runtime', database='sqlite:///other.db'):
    env = {**os.environ, 'DATABASE_URL': database, 'APP_RUNTIME_DIR': runtime_dir}
    result = subprocess.run([sys.executable, '-c', source], capture_output=True, text=True,
                            timeout=20, env=env)
    assert result.returncode == 0, result.stderr
    return result.stdout.strip()


def test_node_lock_reentrant_and_order_enforced():
    with node_guard(NODE):
        with account_guard('one'), node_guard(NODE):
            assert held_node() == NODE
        with pytest.raises(LockOrderError):
            with node_guard(NODE + '-other'):
                pass
    with account_guard('one'):
        with pytest.raises(LockOrderError):
            with node_guard(NODE):
                pass


def test_node_lock_blocks_other_threads_but_allows_other_nodes():
    with ThreadPoolExecutor(max_workers=1) as pool:
        with node_guard(NODE):
            assert pool.submit(try_node, NODE).result(timeout=5) == 'busy'
            assert pool.submit(try_node, NODE + '-other').result(timeout=5) == 'acquired'
        assert pool.submit(try_node, NODE).result(timeout=5) == 'acquired'


def test_cross_process_lock_independent_of_database_and_runtime_dir():
    source = f"""
from platforms.muse.node_guard import node_guard, NodeBusy
try:
    with node_guard({NODE!r}): print('acquired')
except NodeBusy: print('busy')
"""
    with node_guard(NODE):
        assert child(source) == 'busy'
    assert child(source) == 'acquired'


def test_process_exit_releases_node_lock():
    child(f"""
import os
from platforms.muse.node_guard import node_guard
with node_guard({NODE!r}): os._exit(0)
""")
    assert try_node(NODE) == 'acquired'


@pytest.mark.parametrize('entry,kwargs', [
    (live_state.refresh_account, {}), (repair.repair_account, {}),
    (advance.advance, {}), (token_refresh.refresh_credentials, {'dry_run': False}),
])
def test_legacy_unbound_never_uses_current_device(harness, entry, kwargs):
    journal = harness['seed'](bound=False)
    result = entry(journal.id, **kwargs)
    assert result['error'] == 'legacy_unbound'
    assert harness['reads'] == []
    with Session(db.engine) as session:
        assert 'runtime_binding' not in private_result(session.get(db.MuseAttempt, journal.id))


def test_local_refresh_preflight_does_not_need_device(harness, monkeypatch):
    journal = harness['seed'](bound=False)
    monkeypatch.setattr(runtime, 'locate_node', lambda *a: pytest.fail('dry run touched device'))
    assert token_refresh.refresh_credentials(journal.id)['dry_run'] is True


@pytest.mark.parametrize('field,value,state', [
    ('installation_id', 'DIFFERENT', 'identity_changed'),
    ('android_user_id', 10, 'configuration_conflict'),
    ('app_version', '19', 'configuration_conflict'),
    ('node_key', NODE + '-other', 'configuration_conflict'),
])
def test_changed_binding_blocks_every_remote_write(harness, monkeypatch, field, value, state):
    journal = harness['seed']()
    harness['observed'] = replace(harness['binding'], **{field: value})
    monkeypatch.setattr(repair, '_post', lambda *a: pytest.fail('sent after identity changed'))
    result = token_refresh.refresh_credentials(journal.id, dry_run=False)
    assert result['binding_state'] == state
    with Session(db.engine) as session:
        assert 'token_refresh' not in private_result(session.get(db.MuseAttempt, journal.id))


def test_endpoint_reassignment_and_config_change_stop_before_module(harness):
    journal = harness['seed']()
    harness['located'] = NODE + '-other'
    assert live_state.refresh_account(journal.id)['error'] == 'configuration_conflict'
    assert not harness['reads']


def test_maintenance_freezes_saved_endpoint_and_acquires_node_before_account(harness, monkeypatch):
    journal = harness['seed']()
    monkeypatch.setenv('MUSE_MODULE_URL', 'http://localhost:19999')
    @guarded_account
    def action(attempt_id):
        assert held_node() == NODE and accounts_held()
        assert module_base_url() == harness['binding'].endpoint
        headers = runtime.request_headers('actual-token')
        assert headers['Authorization'] == 'Bearer actual-token'
        assert headers['User-Agent'] == 'observed-module-ua'
        assert 'User-Agent' in runtime.request_headers()
        assert 'Authorization' not in runtime.request_headers()
        monkeypatch.setenv('MUSE_MODULE_URL', 'http://localhost:18888')
        return {'ok': module_base_url() == harness['binding'].endpoint}
    assert action(journal.id)['ok']
    assert module_base_url().endswith(':18888')
    assert held_node() is None and runtime.current_binding() is None


def test_same_node_different_account_is_busy(harness):
    journal = harness['seed']()
    with ThreadPoolExecutor(max_workers=1) as pool:
        with node_guard(NODE):
            result = pool.submit(live_state.refresh_account, journal.id).result(timeout=5)
    assert result['error'] == 'node_busy'
    assert not harness['reads']


def test_nested_account_entry_reuses_same_node_lock(harness):
    journal = harness['seed']()
    @guarded_account
    def inner(attempt_id):
        assert held_node() == NODE and accounts_held()
        return {'ok': True}
    @guarded_account
    def outer(attempt_id):
        return inner(attempt_id)
    assert outer(journal.id)['ok'] is True
    assert held_node() is None


def test_runtime_identity_change_during_step_blocks_forward(harness, monkeypatch):
    journal = harness['seed']()
    @guarded_account
    def action(attempt_id):
        harness['observed'] = replace(harness['binding'], installation_id='REINSTALLED')
        return repair._post(runtime.request_headers('token'), '/hatch/accept_tos', {})
    result = action(journal.id)
    assert result['error'] == 'identity_changed'


def test_tampered_saved_summary_fails_closed(harness):
    journal = harness['seed']()
    with Session(db.engine) as session:
        row = session.get(db.MuseAttempt, journal.id)
        public = json.loads(row.public_json)
        public['runtime_binding']['installation_id'] = 'OTHER'
        row.public_json = json.dumps(public)
        session.add(row); session.commit()
    assert live_state.refresh_account(journal.id)['error'] == 'configuration_conflict'
    assert not harness['reads']


def test_maintenance_evidence_carries_node_and_attempt(harness, monkeypatch):
    journal = harness['seed']()
    monkeypatch.setattr('requests.post', lambda *a, **kw: SimpleNamespace(json=lambda: {'result': '200|{}'}))
    @guarded_account
    def action(attempt_id):
        return repair._get(runtime.request_headers('token'), '/hatch/tos_status')
    assert action(journal.id) == (200, {})
    with Session(db.engine) as session:
        records = secret_box.decrypt_json(session.get(db.MuseAttempt, journal.id).evidence_cipher)
    record = next(row for row in records if row['stage'] == 'maintenance_exchange')
    assert record['runtime_binding']['node_key'] == NODE
    assert record['module_endpoint'] == harness['binding'].endpoint

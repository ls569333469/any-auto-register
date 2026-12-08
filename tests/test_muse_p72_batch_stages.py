"""P72批次阶段及未知提交回归；临时库，不连接真实节点或业务服务。"""
import json
from types import SimpleNamespace

import pytest
from sqlmodel import SQLModel, Session, create_engine

from core import db
from platforms.muse import batch, live_state


@pytest.fixture
def isolated(tmp_path, monkeypatch):
    engine = create_engine('sqlite:///' + (tmp_path / 'batch.db').as_posix())
    SQLModel.metadata.create_all(engine)
    monkeypatch.setattr(db, 'engine', engine)
    monkeypatch.setattr(batch, 'OUTPUT_DIR', tmp_path)
    monkeypatch.setattr(batch.requests, 'get', lambda *a, **k: pytest.fail('unexpected network'))
    monkeypatch.setattr(batch.requests, 'post', lambda *a, **k: pytest.fail('unexpected network'))
    yield engine
    engine.dispose()


def add_attempt(engine, ident, task, public):
    with Session(engine) as session:
        session.add(db.MuseAttempt(id=ident, task_id=task, email=ident + '@example.test',
            device_id='INSTALL', waterfall_id='FLOW', public_json=json.dumps(public)))
        session.commit()


def test_stage_counts_overlap_without_claiming_vm_is_usable(isolated):
    add_attempt(isolated, 'created', 't1', {'registration': 'created', 'access': {
        'age_verification': 'required', 'repair': 'manual', 'vm': 'provisioned'}})
    add_attempt(isolated, 'rejected', 't2', {'registration': 'rejected'})
    add_attempt(isolated, 'unknown', 't3', {'registration': 'unknown'})
    add_attempt(isolated, 'unrelated', 'elsewhere', {'registration': 'created'})
    stats = batch.batch_stage_stats({'_p72_task_refs': ['t1', 't2', 't3', 't1', 'missing']}, 4)
    assert stats['created'] == stats['rejected'] == stats['registration_unknown'] == 1
    assert stats['manual_required'] == stats['age_required'] == 1
    assert stats['observed_tasks'] == 3 and stats['unobserved_tasks'] == 1
    assert stats['usability_available'] == stats['usability_observed'] == 0
    assert stats['coverage'] == 'partial'


def test_old_batches_are_unlinked(isolated):
    stats = batch.batch_stage_stats({}, 8)
    assert stats['coverage'] == 'unlinked' and stats['unobserved_tasks'] == 8


def test_latest_attempt_per_task_and_timestamped_usability(isolated):
    add_attempt(isolated, 'old', 't1', {'registration': 'rejected'})
    add_attempt(isolated, 'new', 't1', {'registration': 'created', 'diagnostics': {
        'usability': {'state': 'available', 'checked_at': '2026-12-08T00:00:00Z'}}})
    stats = batch.batch_stage_stats({'_p72_task_refs': ['t1']}, 1)
    assert stats['created'] == stats['usability_available'] == stats['observed_tasks'] == 1
    assert stats['rejected'] == 0 and stats['coverage'] == 'linked_records'


def test_summary_hides_internal_refs(isolated):
    from api.muse import _batch_summary
    row = batch.MuseBatch(params_json=json.dumps({'count': 3, '_p72_task_refs': ['t1']}))
    assert '_p72_task_refs' not in _batch_summary(row)['params']


def test_create_does_not_accept_client_task_refs(isolated, monkeypatch):
    monkeypatch.setattr(batch, '_task_payload', lambda params: {})
    row = batch.create_batch({'_p72_task_refs': ['foreign']})
    assert '_p72_task_refs' not in json.loads(row.params_json)


def test_read_state_uses_guarded_refresh_and_reports_missing_binding(isolated, monkeypatch):
    calls = []
    def refresh(ident):
        calls.append(ident)
        return {'error': 'binding_missing'}
    monkeypatch.setattr(live_state, 'refresh_account', refresh)
    assert batch._read_state(SimpleNamespace(id='bound')) == {'query_error': 'binding_missing'}
    assert calls == ['bound']


def test_read_state_preserves_null_and_real_installation(isolated, monkeypatch):
    add_attempt(isolated, 'bound', 't1', {'diagnostic_snapshot': {
        'age_state': 'REQUIRED', 'activation': {'has_provisioned_vm': None,
        'has_completed_hatch_activation': False}}, 'device_id': 'REAL'})
    monkeypatch.setattr(live_state, 'refresh_account', lambda _: {'state': 'AGE_VERIFICATION'})
    state = batch._read_state(SimpleNamespace(id='bound'))
    assert state['vm'] is None and state['completed_assistant'] is False
    assert state['device_id'] == 'REAL' and state['age_state'] == 'REQUIRED'


def test_window_unknown_stops_without_network(isolated, monkeypatch):
    runner = batch.BatchRunner(123, batch._merge_params({'require_open_window': True}))
    monkeypatch.setattr(runner, '_save', lambda: None)
    assert batch.window_probe() is None and batch.window_signal() is None
    assert runner._should_stop() is True and runner.stop_requested
    assert '未取得' in runner.last_error


def test_activation_age_requirement_stops_even_without_age_endpoint(isolated, monkeypatch):
    add_attempt(isolated, 'age', 't1', {'access': {'age_verification': 'required'},
        'diagnostic_snapshot': {'age_state': None, 'activation': {'ccv_status': 'ccv_required'}}})
    monkeypatch.setattr(live_state, 'refresh_account', lambda _: {'state': 'AGE_VERIFICATION'})
    assert batch._read_state(SimpleNamespace(id='age'))['age_state'] == 'REQUIRED'


@pytest.mark.parametrize('outcome', ['exception', 'timeout'])
def test_unknown_submission_stops_instead_of_resubmitting(isolated, monkeypatch, outcome):
    runner = batch.BatchRunner(124, batch._merge_params({}))
    monkeypatch.setattr(runner, '_save', lambda: None)
    monkeypatch.setattr(runner, '_acquire_slot', lambda: True)
    calls = []
    def submit():
        calls.append(1)
        assert len(calls) == 1
        if outcome == 'exception':
            raise TimeoutError()
        return 'task', 'timeout'
    monkeypatch.setattr(runner, '_submit_once', submit)
    monkeypatch.setattr(runner, '_record', lambda *a: pytest.fail('unknown must not advance'))
    runner._worker_loop(1)
    assert runner.stop_requested and len(calls) == 1


def test_task_link_persisted_before_polling(isolated, monkeypatch):
    runner = batch.BatchRunner(125, batch._merge_params({}))
    monkeypatch.setattr(batch, '_task_payload', lambda _: {'extra': {}})
    saved = []
    monkeypatch.setattr(runner, '_save', lambda: saved.append(list(runner.params['_p72_task_refs'])))
    monkeypatch.setattr(batch.requests, 'post', lambda *a, **k: SimpleNamespace(json=lambda: {'task_id': 't1'}))
    def poll(*args, **kwargs):
        assert saved == [[], ['t1']]
        return SimpleNamespace(json=lambda: {'status': 'done'})
    monkeypatch.setattr(batch.requests, 'get', poll)
    monkeypatch.setattr(batch.time, 'sleep', lambda _: None)
    assert runner._submit_once() == ('t1', 'done')


@pytest.mark.parametrize('task_id', ['', None, 4, {}])
def test_missing_task_id_is_unknown(isolated, monkeypatch, task_id):
    with Session(isolated) as session:
        session.add(batch.MuseBatch(id=126))
        session.commit()
    runner = batch.BatchRunner(126, batch._merge_params({}))
    monkeypatch.setattr(batch, '_task_payload', lambda _: {'extra': {}})
    monkeypatch.setattr(batch.requests, 'post', lambda *a, **k: SimpleNamespace(json=lambda: {'task_id': task_id}))
    with pytest.raises(ValueError, match='task_submission_unknown'):
        runner._submit_once()

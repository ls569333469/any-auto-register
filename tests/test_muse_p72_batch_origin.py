"""显式来源贯穿、并发序号及重启未知提交保护；无真实注册。"""
import csv
import json
import threading
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace

import pytest
from sqlmodel import SQLModel, Session, create_engine

from core import db
from core.task_runtime import NonRetryableRegisterError
from platforms.muse import batch
from platforms.muse.registration_options import execution_origin
from test_muse_app_deployment import isolated, execute


@pytest.fixture
def batch_db(tmp_path, monkeypatch):
    engine = create_engine('sqlite:///' + (tmp_path / 'batch.db').as_posix(),
                          connect_args={'check_same_thread': False})
    SQLModel.metadata.create_all(engine)
    monkeypatch.setattr(db, 'engine', engine)
    monkeypatch.setattr(batch, 'OUTPUT_DIR', tmp_path)
    monkeypatch.setattr(batch, '_task_payload', lambda _: {'extra': {}})
    monkeypatch.setattr(batch.requests, 'get', lambda *a, **k: pytest.fail('unexpected network'))
    monkeypatch.setattr(batch.requests, 'post', lambda *a, **k: pytest.fail('unexpected network'))
    yield engine
    engine.dispose()


@pytest.mark.parametrize('metadata', [
    {'muse_execution_source': 'batch'}, {'muse_batch_id': 1},
    {'muse_execution_source': 'batch', 'muse_batch_id': True, 'muse_batch_attempt_no': 1},
    {'muse_execution_source': 'batch', 'muse_batch_id': 1, 'muse_batch_attempt_no': '1'},
    {'muse_execution_source': 'other'},
])
def test_invalid_source_fails_before_remote_or_mailbox(isolated, monkeypatch, metadata):
    platform, wire = execute(monkeypatch)
    platform.config.extra.update(metadata)
    with pytest.raises(NonRetryableRegisterError, match='批次来源'):
        platform.register(email='invalid-origin@example.test')
    assert not wire.posts


@pytest.mark.parametrize('source', ['single', 'batch'])
def test_source_persisted_in_result_and_public_attempt(isolated, monkeypatch, source):
    from platforms.muse.app_storage import public_attempts
    platform, wire = execute(monkeypatch)
    if source == 'batch':
        platform.config.extra.update(muse_execution_source='batch', muse_batch_id=7,
                                     muse_batch_attempt_no=3)
    result = platform.register(email=source + '@example.test').extra['muse_result']
    expected = {'source': source, 'batch_id': 7 if source == 'batch' else None,
                'attempt_no': 3 if source == 'batch' else None}
    assert result['execution_origin'] == expected
    assert public_attempts(platform._task_id)[0]['execution_origin'] == expected
    assert all('execution_origin' not in call[1].get('json', {}) for call in wire.posts)


def test_old_missing_source_is_not_rewritten_by_projection():
    from platforms.muse.evidence_redaction import public_projection
    assert 'execution_origin' not in public_projection({'registration': 'created'})
    assert execution_origin({}) == {'source': 'single', 'batch_id': None, 'attempt_no': None}


def save_batch(engine, ident=808, params=None):
    with Session(engine) as session:
        session.add(batch.MuseBatch(id=ident, params_json=json.dumps(params or {})))
        session.commit()


def test_two_workers_get_unique_durable_sequences(batch_db, monkeypatch):
    save_batch(batch_db)
    runner = batch.BatchRunner(808, batch._merge_params({}))
    barrier = threading.Barrier(2)
    payloads = []
    def post(*args, **kwargs):
        extra = kwargs['json']['extra']
        sequence = extra['muse_batch_attempt_no']
        with Session(batch_db) as session:
            params = json.loads(session.get(batch.MuseBatch, 808).params_json)
        assert any(i['attempt_no'] == sequence and i['outcome'] == 'submitted'
                   for i in params['_p72_submission_intents'])
        assert extra['muse_batch_id'] == 808 and extra['muse_execution_source'] == 'batch'
        payloads.append(extra)
        barrier.wait(timeout=5)
        return SimpleNamespace(json=lambda: {'task_id': f't{sequence}'})
    monkeypatch.setattr(batch.requests, 'post', post)
    monkeypatch.setattr(batch.requests, 'get', lambda *a, **k: SimpleNamespace(json=lambda: {'status': 'done'}))
    monkeypatch.setattr(batch.time, 'sleep', lambda _: None)
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _: runner._submit_once(), range(2)))
    assert sorted(task for task, _ in results) == ['t1', 't2']
    with Session(batch_db) as session:
        params = json.loads(session.get(batch.MuseBatch, 808).params_json)
    assert sorted(params['_p72_task_refs']) == ['t1', 't2']
    assert params['_p72_next_attempt_no'] == 2
    assert all(i['outcome'] == 'linked' for i in params['_p72_submission_intents'])


@pytest.mark.parametrize('intent', [
    {'attempt_no': 1, 'outcome': 'submitted', 'task_id': None},
    {'attempt_no': 1, 'outcome': 'linked', 'task_id': 'missing'},
])
def test_resume_unknown_intent_or_unconfirmed_task_does_not_submit(batch_db, monkeypatch, intent):
    save_batch(batch_db, params={'_p72_submission_intents': [intent]})
    monkeypatch.setattr(batch.BatchRunner, 'start', lambda _: pytest.fail('must not start'))
    with pytest.raises(ValueError, match='不重新派发'):
        batch.start_batch(808)


def test_duplicate_start_preserves_current_stop_file(batch_db, monkeypatch):
    runner = batch.BatchRunner(809, batch._merge_params({}))
    runner._stop_file.touch()
    monkeypatch.setitem(batch._RUNNERS, 809, runner)
    assert batch.start_batch(809) is runner
    assert runner._stop_file.exists()


def test_client_cannot_inject_sequence_or_submit_intent(batch_db):
    row = batch.create_batch({'_p72_next_attempt_no': 900, '_p72_submission_intents': [{}]})
    assert not any(k.startswith('_p72_') for k in json.loads(row.params_json))


def test_failed_intent_persistence_prevents_post(batch_db, monkeypatch):
    runner = batch.BatchRunner(810, batch._merge_params({}))
    def fail():
        raise RuntimeError('storage unavailable')
    monkeypatch.setattr(runner, '_save', fail)
    with pytest.raises(RuntimeError, match='storage unavailable'):
        runner._submit_once()


def test_concurrent_csv_records_have_unique_sequences_and_one_header(batch_db, monkeypatch):
    runner = batch.BatchRunner(811, batch._merge_params({}))
    monkeypatch.setattr(batch, '_task_detail', lambda _: {})
    with ThreadPoolExecutor(max_workers=4) as pool:
        records = list(pool.map(lambda n: runner._record(f't{n}', 'done', None), range(20)))
    assert sorted(r['seq'] for r in records) == list(range(1, 21))
    with runner._csv_path.open(encoding='utf-8', newline='') as handle:
        rows = list(csv.DictReader(handle))
    assert len(rows) == 20 and sorted(int(r['seq']) for r in rows) == list(range(1, 21))


def test_resume_api_rejection_preserves_stopped_state(batch_db):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from api.muse import router
    save_batch(batch_db, params={'_p72_submission_intents': [
        {'attempt_no': 1, 'outcome': 'submitted', 'task_id': None}]})
    with Session(batch_db) as session:
        row = session.get(batch.MuseBatch, 808)
        row.state = 'stopped'
        row.stop_requested = True
        session.add(row)
        session.commit()
    app = FastAPI()
    app.include_router(router)
    result = TestClient(app).post('/muse/batches/808/resume')
    assert result.status_code == 409
    with Session(batch_db) as session:
        row = session.get(batch.MuseBatch, 808)
        assert row.state == 'stopped' and row.stop_requested


def test_confirmed_terminal_task_can_resume_without_resetting_sequence(batch_db, monkeypatch):
    save_batch(batch_db, params={'_p72_next_attempt_no': 6, '_p72_submission_intents': [
        {'attempt_no': 6, 'outcome': 'linked', 'task_id': 'finished'}]})
    with Session(batch_db) as session:
        session.add(db.TaskRunModel(id='finished', platform='muse', status='done'))
        row = session.get(batch.MuseBatch, 808)
        row.submitted = row.completed = row.success = 1
        session.add(row)
        session.commit()
    monkeypatch.setattr(batch.BatchRunner, 'start', lambda self: None)
    runner = batch.start_batch(808)
    try:
        assert runner.params['_p72_next_attempt_no'] == 6
    finally:
        batch._RUNNERS.pop(808, None)


def test_start_failure_does_not_leave_a_fake_running_runner(batch_db, monkeypatch):
    save_batch(batch_db, ident=812)
    def fail(self):
        raise RuntimeError('cannot persist')
    monkeypatch.setattr(batch.BatchRunner, 'start', fail)
    with pytest.raises(RuntimeError, match='cannot persist'):
        batch.start_batch(812)
    assert batch.get_runner(812) is None


def test_blocked_without_stop_counts_failure_once(batch_db, monkeypatch):
    runner = batch.BatchRunner(813, batch._merge_params({'stop_on_registration_blocked': False}))
    monkeypatch.setattr(runner, '_save', lambda: None)
    slots = iter([True, False])
    monkeypatch.setattr(runner, '_acquire_slot', lambda: next(slots))
    monkeypatch.setattr(runner, '_submit_once', lambda: ('t', 'failed'))
    row = SimpleNamespace(id='a', public_json='{"result_code":"registrationBlocked"}')
    monkeypatch.setattr(runner, '_latest_attempt', lambda _: row)
    monkeypatch.setattr(runner, '_record', lambda *args: {})
    from platforms.muse import advance
    monkeypatch.setattr(advance, 'advance', lambda *a, **kw: {})
    runner._worker_loop(1)
    assert runner.completed == runner.failed == runner.consecutive_failures == 1


def test_missing_batch_record_cannot_send(batch_db):
    runner = batch.BatchRunner(999, batch._merge_params({}))
    with pytest.raises(ValueError, match='批次记录不存在'):
        runner._submit_once()

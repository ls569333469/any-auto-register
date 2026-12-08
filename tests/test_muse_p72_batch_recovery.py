"""批次中断计数只读恢复；临时SQLite和假公共任务，不联网、不调用设备。"""
import csv
import json
from types import SimpleNamespace

import pytest
from sqlmodel import SQLModel, Session, create_engine

from core import db
from platforms.muse import batch


@pytest.fixture
def local(tmp_path, monkeypatch):
    engine = create_engine('sqlite:///' + (tmp_path / 'batch.db').as_posix(),
                          connect_args={'check_same_thread': False})
    SQLModel.metadata.create_all(engine)
    monkeypatch.setattr(db, 'engine', engine)
    monkeypatch.setattr(batch, 'OUTPUT_DIR', tmp_path)
    monkeypatch.setattr(batch, '_task_payload', lambda _: {'extra': {}})
    monkeypatch.setattr(batch.requests, 'post', lambda *a, **k: pytest.fail('unexpected POST'))
    monkeypatch.setattr(batch.requests, 'get', lambda *a, **k: pytest.fail('unexpected GET'))
    monkeypatch.setattr(batch, '_read_state', lambda _: pytest.fail('recovery must not query device'))
    monkeypatch.setattr(batch.BatchRunner, 'start', lambda _: None)
    yield engine
    batch._RUNNERS.pop(902, None)
    engine.dispose()


def new_runner(engine, **params):
    params = batch._merge_params(params)
    with Session(engine) as session:
        session.add(batch.MuseBatch(id=902, state='stopped', params_json=json.dumps(params)))
        session.commit()
    return batch.BatchRunner(902, params)


def link(runner, task_id, sequence=1):
    runner._accounting()
    runner.params.setdefault('_p72_submission_intents', []).append({
        'attempt_no': sequence, 'task_id': task_id, 'outcome': 'linked'})
    runner._mark_submitted(task_id)


def terminal(engine, task_id, public, *, status='done', submitted=True):
    with Session(engine) as session:
        session.add(db.TaskRunModel(id=task_id, platform='muse', status=status))
        session.add(db.MuseAttempt(id=task_id + '-attempt', task_id=task_id,
            email=task_id + '@example.test', device_id='REAL', waterfall_id='FLOW',
            completion_submitted=submitted, public_json=json.dumps(public)))
        session.commit()


CREATED = {'registration': 'created', 'diagnostic_snapshot': {'activation': {'has_provisioned_vm': True}}}


def test_crash_after_link_before_polling_counts_submission(local, monkeypatch):
    runner = new_runner(local)
    class Crash(BaseException):
        pass
    monkeypatch.setattr(batch.requests, 'post', lambda *a, **k: SimpleNamespace(json=lambda: {'task_id': 't'}))
    monkeypatch.setattr(batch.requests, 'get', lambda *a, **k: (_ for _ in ()).throw(Crash()))
    monkeypatch.setattr(batch.time, 'sleep', lambda _: None)
    with pytest.raises(Crash):
        runner._submit_once()
    with Session(local) as session:
        row = session.get(batch.MuseBatch, 902)
        assert row.submitted == 1 and row.completed == 0
        assert json.loads(row.params_json)['_p72_accounting']['tasks']['t']['bucket'] is None


def test_recover_terminal_result_once_with_zero_network(local):
    runner = new_runner(local)
    link(runner, 't')
    terminal(local, 't', CREATED)
    recovered = batch.start_batch(902)
    assert recovered.submitted == recovered.completed == recovered.success == 1
    assert recovered.gated == recovered.failed == 0
    item = recovered.params['_p72_accounting']['tasks']['t']
    assert item['source'] == 'saved_attempt_recovery' and item['observed_at']
    recovered._save()
    batch._RUNNERS.pop(902)
    again = batch.start_batch(902)
    assert again.submitted == again.completed == again.success == 1


def test_duplicate_result_does_not_change_historical_contribution(local):
    runner = new_runner(local)
    link(runner, 't')
    runner._finish_task('t', 'done', {'email': 't@example.test', 'vm': True}, CREATED)
    runner._finish_task('t', 'done', {'email': 't@example.test', 'age_state': 'REQUIRED'}, CREATED)
    assert runner.submitted == runner.completed == runner.success == 1
    assert runner.gated == 0


def test_crash_after_csv_before_count_uses_saved_attempt_not_csv_truthiness(local):
    runner = new_runner(local)
    link(runner, 't')
    with runner._csv_path.open('w', encoding='utf-8', newline='') as handle:
        writer = csv.DictWriter(handle, fieldnames=batch.BATCH_FIELDS)
        writer.writeheader()
        writer.writerow({'seq': 10, 'task_id': 't', 'vm': 'true'})
    terminal(local, 't', {'registration': 'created', 'diagnostic_snapshot': {
        'activation': {'has_provisioned_vm': False}}})
    recovered = batch.start_batch(902)
    assert recovered.success == 0 and recovered.gated == 1
    assert recovered._seq == 10


@pytest.mark.parametrize('reason', ['age', 'blocked'])
def test_recovered_stop_condition_updates_counts_without_starting(local, reason):
    runner = new_runner(local, stop_on_age_gate=True)
    link(runner, 't')
    public = ({'registration': 'created', 'access': {'age_verification': 'required'}}
              if reason == 'age' else {'registration': 'rejected', 'result_code': 'registrationBlocked'})
    terminal(local, 't', public)
    with pytest.raises(ValueError, match='原停止条件'):
        batch.start_batch(902)
    with Session(local) as session:
        row = session.get(batch.MuseBatch, 902)
        assert row.state == 'stopped' and row.stop_requested
        assert row.completed == row.submitted == 1
        assert row.gated == (1 if reason == 'age' else 0)
        assert row.failed == (1 if reason == 'blocked' else 0)
    assert batch.get_runner(902) is None


@pytest.mark.parametrize('public', [
    {'registration': 'unknown'}, {'registration': 'in_progress'},
    {'registration': 'created', 'action_intents': [{'outcome': 'unknown'}]},
    {'registration': 'created', 'action_intents': [{'outcome': 'submitted'}]},
    {},
])
def test_unknown_results_never_become_new_registration(local, public):
    runner = new_runner(local)
    link(runner, 't')
    terminal(local, 't', public)
    with pytest.raises(ValueError, match='不重新派发'):
        batch.start_batch(902)
    assert batch.get_runner(902) is None


def test_failed_final_save_recovers_from_committed_submission_only(local, monkeypatch):
    runner = new_runner(local)
    link(runner, 't')
    terminal(local, 't', CREATED)
    monkeypatch.setattr(runner, '_save', lambda: (_ for _ in ()).throw(RuntimeError('disk')))
    with pytest.raises(RuntimeError, match='disk'):
        runner._finish_task('t', 'done', {'email': 't@example.test', 'vm': True}, CREATED)
    with Session(local) as session:
        row = session.get(batch.MuseBatch, 902)
        assert row.submitted == 1 and row.completed == row.success == 0
    recovered = batch.start_batch(902)
    assert recovered.completed == recovered.success == 1


def test_unknown_legacy_count_gap_does_not_guess_which_task_counted(local):
    runner = new_runner(local)
    with Session(local) as session:
        row = session.get(batch.MuseBatch, 902)
        row.params_json = json.dumps({**runner.params, '_p72_task_refs': ['t'],
            '_p72_submission_intents': [{'attempt_no': 1, 'outcome': 'linked', 'task_id': 't'}]})
        session.add(row)
        session.commit()
    terminal(local, 't', CREATED)
    with pytest.raises(ValueError, match='旧批次缺少逐任务计数凭据'):
        batch.start_batch(902)


def test_corrupted_counter_cache_rebuilt_from_task_contributions(local):
    runner = new_runner(local)
    link(runner, 't')
    terminal(local, 't', CREATED)
    runner._finish_task('t', 'done', {'email': 't@example.test', 'vm': True}, CREATED)
    with Session(local) as session:
        row = session.get(batch.MuseBatch, 902)
        row.submitted = row.completed = row.success = 0
        session.add(row)
        session.commit()
    recovered = batch.start_batch(902)
    assert recovered.submitted == recovered.completed == recovered.success == 1


def test_failure_streak_survives_restart(local):
    runner = new_runner(local, max_failures=2, stop_on_registration_blocked=False)
    for n in (1, 2):
        task = f't{n}'
        link(runner, task, n)
        terminal(local, task, {'registration': 'rejected'})
        runner._finish_task(task, 'failed', {}, {'registration': 'rejected'})
    with pytest.raises(ValueError, match='连续失败达到上限'):
        batch.start_batch(902)
    with Session(local) as session:
        row = session.get(batch.MuseBatch, 902)
        assert row.failed == row.completed == 2 and row.stop_requested


def test_bad_csv_is_preserved_and_does_not_start(local):
    runner = new_runner(local)
    runner._csv_path.write_text('not,the,header\n', encoding='utf-8')
    with pytest.raises(ValueError, match='历史CSV表头未确认'):
        batch.start_batch(902)
    assert runner._csv_path.read_text(encoding='utf-8') == 'not,the,header\n'


def test_failed_legacy_streak_is_unknown_instead_of_reset_to_zero(local):
    new_runner(local)
    with Session(local) as session:
        row = session.get(batch.MuseBatch, 902)
        row.failed = 1
        session.add(row)
        session.commit()
    with pytest.raises(ValueError, match='失败事件顺序'):
        batch.start_batch(902)


@pytest.mark.parametrize('change', ['version', 'bool_version', 'baseline', 'bucket', 'event', 'duplicate_event'])
def test_invalid_accounting_evidence_does_not_resume(local, change):
    runner = new_runner(local)
    link(runner, 't')
    terminal(local, 't', CREATED)
    runner._finish_task('t', 'done', {'email': 't@example.test', 'vm': True}, CREATED)
    with Session(local) as session:
        row = session.get(batch.MuseBatch, 902)
        params = json.loads(row.params_json)
        accounting = params['_p72_accounting']
        if change == 'version':
            accounting['version'] = 2
        elif change == 'bool_version':
            accounting['version'] = True
        elif change == 'baseline':
            accounting['baseline']['consecutive_failures'] = '1'
        elif change == 'bucket':
            accounting['tasks']['t']['bucket'] = 'available'
        elif change == 'event':
            accounting['tasks']['t']['event'] = None
        else:
            accounting['errors'].append({'event': accounting['tasks']['t']['event']})
        row.params_json = json.dumps(params)
        session.add(row)
        session.commit()
    with pytest.raises(ValueError, match='不重新派发'):
        batch.start_batch(902)


def test_unknown_recovery_keeps_stop_file(local):
    runner = new_runner(local)
    link(runner, 't')
    terminal(local, 't', {'registration': 'unknown'})
    runner._stop_file.touch()
    with pytest.raises(ValueError):
        batch.start_batch(902)
    assert runner._stop_file.exists()


def test_missing_intent_link_is_not_replaced_by_counter_evidence(local):
    runner = new_runner(local)
    runner._mark_submitted('t')
    terminal(local, 't', CREATED)
    with pytest.raises(ValueError, match='缺少明确提交关联'):
        batch.start_batch(902)


def test_legacy_reference_also_requires_terminal_task(local):
    runner = new_runner(local)
    with Session(local) as session:
        row = session.get(batch.MuseBatch, 902)
        row.params_json = json.dumps({**runner.params, '_p72_task_refs': ['not-finished']})
        row.submitted = row.completed = row.success = 1
        session.add(row)
        session.add(db.TaskRunModel(id='not-finished', platform='muse', status='running'))
        session.commit()
    with pytest.raises(ValueError, match='尚未确认结束'):
        batch.start_batch(902)


def test_reused_public_task_id_does_not_merge_two_submissions(local, monkeypatch):
    runner = new_runner(local)
    link(runner, 't')
    monkeypatch.setattr(batch.requests, 'post', lambda *a, **k: SimpleNamespace(json=lambda: {'task_id': 't'}))
    with pytest.raises(ValueError, match='task_submission_conflict'):
        runner._submit_once()
    with Session(local) as session:
        row = session.get(batch.MuseBatch, 902)
        params = json.loads(row.params_json)
        assert row.submitted == 1
        assert params['_p72_submission_intents'][-1]['outcome'] == 'submitted'


def test_terminal_task_without_attempt_is_not_sufficient_to_recover(local):
    runner = new_runner(local)
    link(runner, 't')
    with Session(local) as session:
        session.add(db.TaskRunModel(id='t', platform='muse', status='done'))
        session.commit()
    with pytest.raises(ValueError, match='缺少可核对的账号结果'):
        batch.start_batch(902)

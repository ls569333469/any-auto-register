"""Existing OTP/terms lifecycle: temp SQLite, real local locks, fake runtime only."""
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
import json
import os
import subprocess
import sys
import threading
import time

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlmodel import Session, select

from core import db
from core.secret_box import SecretBox
from core.task_runtime import StopTaskRequested, NonRetryableRegisterError
from platforms.muse import app_interaction, input_requests as inputs, runtime_binding as runtime
from test_muse_p72_nodes import isolated, harness


@pytest.fixture
def flow(harness, monkeypatch, tmp_path):
    monkeypatch.setenv('CREDENTIAL_ENCRYPTION_KEY_FILE', str(tmp_path / 'input-key'))
    monkeypatch.setattr(inputs, 'secret_box', SecretBox())
    journal = harness['seed']()
    with Session(db.engine) as session:
        session.add(db.TaskRunModel(id='offline', platform='muse', status='running')); session.commit()
    return {'journal': journal, 'binding': harness['binding']}


def opened(flow, public=None, timeout=30):
    return inputs.open_request('offline', flow['journal'].id, public or {'kind': 'otp', 'email': 'private@example.test'}, timeout)


def row(request_id):
    with Session(db.engine) as session:
        return session.get(db.MuseInputRequest, request_id)


def run_child(source):
    result = subprocess.run([sys.executable, '-c', source], capture_output=True, text=True, timeout=15,
                            env={**os.environ, 'DATABASE_URL': str(db.engine.url)})
    assert result.returncode == 0, result.stderr
    return result.stdout.strip()


def test_metadata_persists_encrypted_and_request_id_is_required(flow):
    with runtime.locked_binding(flow['binding'].endpoint, flow['binding']), opened(flow) as request_id:
        view = app_interaction.pending('offline')
        assert view[0]['request_id'] == request_id and view[0]['email'] == 'private@example.test'
        saved = row(request_id)
        assert saved.node_key == flow['binding'].node_key
        assert 'private@example.test' not in saved.public_json + saved.value_cipher
        with pytest.raises(ValueError, match='标识已失效'):
            app_interaction.submit('offline', flow['journal'].id, 'otp', '123456')
        app_interaction.submit('offline', flow['journal'].id, 'otp', '123456', request_id)
        assert row(request_id).state == 'submitted'
        assert '123456' not in row(request_id).value_cipher
        assert app_interaction.pending('offline') == []
        assert inputs.consume(request_id) == '123456'
        assert row(request_id).state == 'consumed' and row(request_id).value_cipher == ''
        with pytest.raises(NonRetryableRegisterError): inputs.consume(request_id)


@pytest.mark.parametrize('bad', ['12345', '１２３４５６', '1234567', 'abcdef'])
def test_bad_otp_stays_pending(flow, bad):
    with runtime.locked_binding(flow['binding'].endpoint, flow['binding']), opened(flow) as request_id:
        with pytest.raises(ValueError): inputs.submit('offline', flow['journal'].id, 'otp', bad, request_id)
        assert row(request_id).state == 'pending'


def test_wrong_step_attempt_task_and_old_id_do_not_consume_new_wait(flow):
    with runtime.locked_binding(flow['binding'].endpoint, flow['binding']):
        with opened(flow) as old_id: pass
        assert row(old_id).state == 'interrupted' and row(old_id).value_cipher == ''
        with opened(flow) as current:
            for task, attempt, kind, request_id in [('other', flow['journal'].id, 'otp', current),
                    ('offline', 'other', 'otp', current), ('offline', flow['journal'].id, 'terms', current),
                    ('offline', flow['journal'].id, 'otp', old_id)]:
                with pytest.raises(ValueError): inputs.submit(task, attempt, kind, '123456', request_id)
            assert row(current).state == 'pending'


def test_only_one_concurrent_submission_is_accepted(flow):
    with runtime.locked_binding(flow['binding'].endpoint, flow['binding']), opened(flow) as request_id:
        barrier = threading.Barrier(2)
        def submit(value):
            barrier.wait(5)
            try:
                inputs.submit('offline', flow['journal'].id, 'otp', value, request_id)
                return 'accepted'
            except ValueError: return 'rejected'
        with ThreadPoolExecutor(2) as pool:
            futures = [pool.submit(submit, value) for value in ['123456', '654321']]
            assert sorted(f.result(5) for f in futures) == ['accepted', 'rejected']
        assert inputs.consume(request_id) in ('123456', '654321')


def test_other_process_can_submit_to_live_owner_without_plaintext_persistence(flow):
    with runtime.locked_binding(flow['binding'].endpoint, flow['binding']), opened(flow) as request_id:
        code = f"""
from platforms.muse import input_requests as inputs
assert inputs.pending('offline')[0]['request_id'] == {request_id!r}
inputs.submit('offline', {flow['journal'].id!r}, 'otp', '123456', {request_id!r})
print('accepted')
"""
        assert run_child(code) == 'accepted'
        assert inputs.consume(request_id) == '123456'


def test_second_waiter_on_same_flow_cannot_replace_active_request(flow):
    with runtime.locked_binding(flow['binding'].endpoint, flow['binding']), opened(flow) as request_id:
        with pytest.raises(NonRetryableRegisterError, match='已有等待'):
            with opened(flow): pass
        assert inputs.pending('offline')[0]['request_id'] == request_id


def test_only_original_waiter_can_consume_and_terminal_task_is_not_resumed(flow):
    with runtime.locked_binding(flow['binding'].endpoint, flow['binding']), opened(flow) as request_id:
        inputs.submit('offline', flow['journal'].id, 'otp', '123456', request_id)
        with ThreadPoolExecutor(1) as pool:
            future = pool.submit(inputs.consume, request_id)
            with pytest.raises(NonRetryableRegisterError, match='当前等待者'): future.result(5)
        assert row(request_id).state == 'submitted'
        with Session(db.engine) as session:
            task = session.get(db.TaskRunModel, 'offline'); task.status = 'stopped'
            session.add(task); session.commit()
        with pytest.raises(NonRetryableRegisterError, match='任务已结束'): inputs.consume(request_id)
        assert row(request_id).state == 'interrupted' and row(request_id).value_cipher == ''


def test_manual_revocation_rejects_input_before_waiter_checkpoint(flow):
    from platforms.muse import node_control as control
    from hashlib import sha256
    with runtime.locked_binding(flow['binding'].endpoint, flow['binding']), opened(flow) as request_id:
        control._save(flow['binding'].node_key, dict(schema_version=1, node_key=flow['binding'].node_key,
            phase='takeover_requested', retired_tokens=[], token_hash=sha256(b'x').hexdigest(),
            owner_ref='a'*64, binding_fingerprint='b'*64, account_id=1))
        with pytest.raises(ValueError, match='停止自动操作'):
            inputs.submit('offline', flow['journal'].id, 'otp', '123456', request_id)
        assert row(request_id).state == 'pending'


def test_changed_terms_context_and_terminal_task_reject_submission(flow):
    with runtime.locked_binding(flow['binding'].endpoint, flow['binding']), opened(flow) as request_id:
        with Session(db.engine) as session:
            saved = session.get(db.MuseInputRequest, request_id); saved.page_token = '0'*64
            session.add(saved); session.commit()
        with pytest.raises(ValueError, match='上下文无法核对'):
            inputs.submit('offline', flow['journal'].id, 'otp', '123456', request_id)
        with Session(db.engine) as session:
            task = session.get(db.TaskRunModel, 'offline'); task.status = 'stopped'
            session.add(task); session.commit()
        with pytest.raises(ValueError, match='进程已退出或输入过期'):
            inputs.submit('offline', flow['journal'].id, 'otp', '123456', request_id)
        assert row(request_id).state == 'interrupted' and row(request_id).value_cipher == ''


def test_process_exit_invalidates_pending_and_submitted_answers(flow):
    for submit in [False, True]:
        code = f"""
import os
from platforms.muse import input_requests as inputs, runtime_binding as runtime
runtime.current_binding=lambda: runtime.RuntimeBinding(node_key={flow['binding'].node_key!r}, endpoint='http://127.0.0.1:18082', adb_serial='fake', installation_id='APP-ID', android_user_id=0, app_version='18', identity_observed_at='fixture')
runtime.check_active_binding=lambda:None
with inputs.open_request('offline', {flow['journal'].id!r}, {{'kind':'otp'}}, 30) as request_id:
    if {submit!r}: inputs.submit('offline', {flow['journal'].id!r}, 'otp', '123456', request_id)
    print(request_id, flush=True)
    os._exit(0)
"""
        request_id = run_child(code)
        assert row(request_id).state == ('submitted' if submit else 'pending')
        assert inputs.pending('offline') == []
        assert row(request_id).state == 'interrupted' and row(request_id).value_cipher == ''
        with pytest.raises(ValueError): inputs.submit('offline', flow['journal'].id, 'otp', '123456', request_id)


def test_expiry_uses_wall_deadline_and_clears_cipher(flow):
    with runtime.locked_binding(flow['binding'].endpoint, flow['binding']), opened(flow) as request_id:
        with Session(db.engine) as session:
            saved = session.get(db.MuseInputRequest, request_id); saved.expires_at = inputs.now() - timedelta(seconds=1)
            session.add(saved); session.commit()
        assert inputs.pending('offline') == []
        assert row(request_id).state == 'timed_out' and row(request_id).value_cipher == ''


def test_terms_context_nonce_and_digest_are_checked_again(flow):
    from test_muse_completion_terms import disclosure, answer
    from platforms.muse.app_terms import completion_itemized_terms
    terms = completion_itemized_terms(disclosure())
    public = {'kind': 'terms', 'version': 'v1', 'terms': terms, 'confirmation_id': 'current'}
    with runtime.locked_binding(flow['binding'].endpoint, flow['binding']), opened(flow, public) as request_id:
        assert 'Required text' not in row(request_id).public_json + row(request_id).value_cipher
        for changes in [{'confirmation_id': 'old'}, {'digest': 'wrong'}, {'accepted_items': [False, False]}]:
            with pytest.raises(ValueError):
                inputs.submit('offline', flow['journal'].id, 'terms', json.dumps(answer(terms, **{'confirmation_id': 'current', **changes})), request_id)
        value = json.dumps(answer(terms, confirmation_id='current'))
        inputs.submit('offline', flow['journal'].id, 'terms', value, request_id)
        assert inputs.consume(request_id) == value


def test_wait_checks_stop_and_clears_persistent_input(flow):
    calls = []
    def checkpoint():
        calls.append(True)
        if len(calls) > 1: raise StopTaskRequested('fixture stop')
    with runtime.locked_binding(flow['binding'].endpoint, flow['binding']):
        with pytest.raises(StopTaskRequested):
            app_interaction.wait('offline', flow['journal'].id, {'kind': 'otp'}, checkpoint)
    with Session(db.engine) as session:
        saved = session.exec(select(db.MuseInputRequest)).one()
        assert saved.state == 'interrupted' and saved.value_cipher == ''


def test_full_wait_consumes_api_submission_with_exact_request_id(flow, monkeypatch):
    from api.muse import router
    from api import tasks
    monkeypatch.setattr(tasks, 'engine', object())
    ready = threading.Event()
    def waiting():
        with runtime.locked_binding(flow['binding'].endpoint, flow['binding']):
            return app_interaction.wait('offline', flow['journal'].id, {'kind': 'otp'}, lambda: ready.set(), 10)
    app = FastAPI(); app.include_router(router, prefix='/api')
    with ThreadPoolExecutor(1) as pool, TestClient(app) as client:
        future = pool.submit(waiting); assert ready.wait(5)
        for _ in range(50):
            view = client.get('/api/muse/tasks/offline').json()['pending']
            if view: break
            time.sleep(.02)
        assert view
        body = {'attempt_id': flow['journal'].id, 'kind': 'otp', 'value': '123456'}
        assert client.post('/api/muse/tasks/offline/input', json=body).status_code == 409
        assert client.post('/api/muse/tasks/offline/input', json={**body, 'request_id': view[0]['request_id']}).status_code == 200
        assert future.result(5) == '123456'
        assert row(view[0]['request_id']).state == 'consumed'

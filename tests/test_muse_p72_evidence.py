"""P72-12 HAR子项：仅临时DB与假数据，不连接模块或官网。"""
import json
from uuid import uuid4

import pytest
from sqlmodel import Session

from core import db
from core.secret_box import secret_box
from platforms.muse.app_storage import AppJournal
from platforms.muse.har import HarRecorder


def record(recorder, **updates):
    values = dict(method='POST', url='https://example.test/hatch/status',
                  request_headers={}, request_body='{}', status=200,
                  response_headers={}, response_text='{}')
    values.update(updates)
    recorder.add(**values)


def test_raw_exchange_encrypted_before_redacted_export(tmp_path):
    journal = AppJournal(task_id='har-test', email=f'{uuid4()}@example.test')
    recorder = HarRecorder(tmp_path, 'safe', evidence_sink=journal.capture,
                           override_headers={'X-ANDROID-ID': 'private-android-id'})
    request_text = json.dumps({'otp_code': 'private-otp', 'first_name': 'private-name',
                               'device_id': 'public-installation'})
    response_text = json.dumps({'access_token': 'private-access',
                                'nested': [{'vm_auth_token': 'private-vm'}], 'state': 'REQUIRED'})
    record(recorder, url='https://private-user:private-password@example.test/hatch/status?access_token=private-query#private-fragment',
           request_headers={'aUtHoRiZaTiOn': 'Bearer private-auth'}, request_body=request_text,
           response_headers={'Set-Cookie': 'private-cookie'}, response_text=response_text)
    export = recorder.path.read_text(encoding='utf-8')
    assert 'private-' not in export
    entry = recorder.entries[0]
    assert entry['_rawEvidenceStored'] is True
    assert entry['_evidenceReference']['attempt_id'] == journal.id
    assert json.loads(entry['response']['content']['text'])['state'] == 'REQUIRED'
    with Session(db.engine) as session:
        row = session.get(db.MuseAttempt, journal.id)
        assert 'private-' not in row.evidence_cipher
        records = secret_box.decrypt_json(row.evidence_cipher)
    raw = records[entry['_evidenceReference']['record_index']]
    assert raw['request_text'] == request_text
    assert raw['response_text'] == response_text
    assert raw['device_header_snapshot']['X-ANDROID-ID'] == 'private-android-id'


@pytest.mark.parametrize('body', ['secret-unstructured', '{"token":"unfinished',
                                   '["secret-list-value"]', '"secret-scalar"'])
def test_unknown_or_malformed_body_never_falls_back_to_plaintext(tmp_path, body):
    recorder = HarRecorder(tmp_path, 'malformed')
    record(recorder, request_body=body, response_text=body)
    entry = recorder.entries[0]
    assert entry['_rawEvidenceStored'] is False
    assert entry['_evidenceReference'] is None
    assert body not in recorder.path.read_text(encoding='utf-8')
    assert entry['request']['_redacted'] is True


def test_redaction_precedes_truncation(tmp_path):
    recorder = HarRecorder(tmp_path, 'truncate')
    record(recorder, response_text=json.dumps({'access_token': 'secret' * 10000}))
    entry = recorder.entries[0]['response']
    assert 'secret' not in entry['content']['text']
    assert entry['_originalBodySize'] > 20000
    assert entry['_bodyTruncated'] is False  # 脱敏已移除内容，并非原文截断。
    assert entry['_redactedBodySize'] == entry['bodySize']


def test_encryption_failure_does_not_write_raw_fallback(tmp_path):
    def fail(_):
        raise RuntimeError('storage unavailable')
    recorder = HarRecorder(tmp_path, 'failed', evidence_sink=fail)
    with pytest.raises(RuntimeError, match='storage unavailable'):
        record(recorder, response_text='secret')
    assert not recorder.path.exists()
    assert recorder.entries == []


def test_journal_save_remains_independent_of_capture_return():
    journal = AppJournal(task_id='save-test', email=f'{uuid4()}@example.test')
    journal.save({'stage': 'prepared', 'registration': 'not_started'})
    reference = journal.capture({'stage': 'test'})
    assert reference['container'] == 'evidence_cipher'
    assert reference['record_index'] == 0


def test_private_identity_preserved_across_public_status_update():
    from platforms.muse.app_storage import private_result, public_attempts, seal_public_result
    task_id = f'status-{uuid4()}'
    journal = AppJournal(task_id=task_id, email=f'{uuid4()}@example.test')
    source = {'stage': 'prepared', 'device_id': 'installation',
              'device_identity': {'X-ANDROID-ID': 'private-id'},
              'id_for_aymh': 'private-machine', 'registration': 'created'}
    journal.save(source)
    with Session(db.engine) as session:
        row = session.get(db.MuseAttempt, journal.id)
        assert 'private-' not in row.public_json
        restored = private_result(row)
        assert restored['device_identity'] == source['device_identity']
        restored['stage'] = 'refreshed'
        seal_public_result(row, restored)
        session.add(row)
        session.commit()
        assert private_result(row)['stage'] == 'refreshed'
        assert private_result(row)['id_for_aymh'] == 'private-machine'
    attempts = public_attempts(task_id)
    assert len(attempts) == 1
    assert 'private-' not in json.dumps(attempts)
    assert source['device_identity']['X-ANDROID-ID'] == 'private-id'


def test_advance_and_repair_vm_writes_are_encrypted():
    from platforms.muse.advance import _persist_vms
    from platforms.muse.repair import _persist_vm
    from platforms.muse.app_storage import private_result
    journal = AppJournal(task_id='vm-test', email=f'{uuid4()}@example.test')
    vms = [{'vm_id': 'vm-1', 'vm_name': 'test-vm', 'vm_auth_token': 'private-token',
            'vm_ws_url': 'wss://example.test/?auth=private-url'}]
    _persist_vms(journal.id, vms)
    with Session(db.engine) as session:
        row = session.get(db.MuseAttempt, journal.id)
        assert 'private-' not in row.public_json
        assert private_result(row)['vm_list'] == vms
        _persist_vm(row, vms)
    with Session(db.engine) as session:
        row = session.get(db.MuseAttempt, journal.id)
        assert 'private-' not in row.public_json
        assert private_result(row)['vm_auth_token'] == 'private-token'


def test_vm_encryption_failure_keeps_existing_record(monkeypatch):
    from platforms.muse.advance import _persist_vms
    journal = AppJournal(task_id='failure-test', email=f'{uuid4()}@example.test')
    journal.save({'stage': 'prepared'})
    with Session(db.engine) as session:
        row = session.get(db.MuseAttempt, journal.id)
        before = (row.public_json, row.evidence_cipher)
    def fail(_):
        raise RuntimeError('encryption failed')
    monkeypatch.setattr(secret_box, 'encrypt_json', fail)
    with pytest.raises(RuntimeError, match='encryption failed'):
        _persist_vms(journal.id, [{'vm_auth_token': 'private-token'}])
    with Session(db.engine) as session:
        row = session.get(db.MuseAttempt, journal.id)
        assert (row.public_json, row.evidence_cipher) == before


def test_history_read_mask_does_not_mutate_database():
    from api.accounts import _public_account
    from platforms.muse.app_storage import public_attempts
    task_id = f'legacy-{uuid4()}'
    journal = AppJournal(task_id=task_id, email=f'{uuid4()}@example.test')
    legacy = json.dumps({'device_identity': {'X-Meta-USDID': 'private-usdid'},
                         'vm_ws_url': 'wss://private-url', 'token_head': 'private-prefix'})
    with Session(db.engine) as session:
        row = session.get(db.MuseAttempt, journal.id)
        row.public_json = legacy
        session.add(row)
        session.commit()
        attempts = public_attempts(task_id)
        assert len(attempts) == 1
        assert 'private-' not in json.dumps(attempts)
        session.refresh(row)
        assert row.public_json == legacy
    acc = db.AccountModel(platform='muse', email='legacy@example.test', password='',
                          extra_json=json.dumps({'muse_result': json.loads(legacy)}))
    original = acc.extra_json
    assert 'private-' not in _public_account(acc)['extra_json']
    assert acc.extra_json == original
    acc.platform = 'chatgpt'
    assert _public_account(acc) is acc


@pytest.mark.parametrize('caller', ['repair', 'advance'])
def test_maintenance_exchange_uses_current_attempt_cipher(monkeypatch, caller, muse_bound_runtime):
    from types import SimpleNamespace
    from platforms.muse.account_guard import guarded_account
    from platforms.muse import repair, advance
    journal = AppJournal(task_id='maintenance', email=f'{uuid4()}@example.test')
    monkeypatch.setattr('requests.post', lambda *args, **kwargs: SimpleNamespace(
        json=lambda: {'result': '200|{"refresh_token":"private-rotated"}'}))
    @guarded_account
    def run(attempt_id):
        if caller == 'repair':
            return repair._post({'Authorization': 'private-auth'}, '/hatch/refresh_access_token',
                                {'refresh_token': 'private-refresh'})
        return advance._call({'Authorization': 'private-auth'}, 'POST', '/hatch/lease_vm',
                             {'device_id': 'installation'})
    status, body = run(journal.id)
    assert status == 200
    assert body['refresh_token'] == 'private-rotated'
    with Session(db.engine) as session:
        row = session.get(db.MuseAttempt, journal.id)
        records = secret_box.decrypt_json(row.evidence_cipher)
        assert 'private-' not in row.public_json
    assert len(records) == 1
    assert records[0]['request_headers']['Authorization'] == 'private-auth'
    assert records[0]['response_text'] == '{"refresh_token":"private-rotated"}'
    assert records[0]['http_version'] is None


def test_evidence_context_is_reset_after_exception():
    from platforms.muse.evidence_capture import evidence_scope, capture_exchange
    with pytest.raises(RuntimeError):
        with evidence_scope('not-existing-attempt'):
            raise RuntimeError('stop')
    assert capture_exchange(method='GET', url='https://example.test', headers={},
                            request_text='', status=200, response_text='{}') is None


def test_history_account_list_and_detail_are_masked_without_rewrite():
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from api.accounts import router
    email = f'{uuid4()}@example.test'
    with Session(db.engine) as session:
        account = db.AccountModel(platform='muse', email=email, password='',
            extra_json=json.dumps({'muse_result': {'device_identity': {'X-ANDROID-ID': 'private-id'},
                                                   'vm_list': [{'unknown_connection': 'private-url'}]}}))
        session.add(account)
        session.commit()
        session.refresh(account)
        account_id = account.id
        before = account.extra_json
    app = FastAPI()
    app.include_router(router)
    client = TestClient(app)
    for url in (f'/accounts?platform=muse&email={email}', f'/accounts/{account_id}?platform=muse'):
        response = client.get(url)
        assert response.status_code == 200
        assert 'private-' not in response.text
        assert email in response.text
    with Session(db.engine) as session:
        assert session.get(db.AccountModel, account_id).extra_json == before


def test_raw_response_capture_does_not_depend_on_har(monkeypatch):
    import base64
    from platforms.muse.app_protocol import AppContext, MuseAppClient
    from platforms.muse.app_transport import TigonTransport
    transport = TigonTransport({})
    monkeypatch.setattr(transport, '_call', lambda *args: {'result': '200|{"vm_auth_token":"private-token"}'})
    records = []
    client = MuseAppClient(context=AppContext('installation', 'flow'), proxy_url=None,
                           transport='tigon', capture=records.append)
    client.transport = transport
    assert client.har is None
    status, body = client.raw_get('/hatch/example')
    assert status == 200
    assert body['vm_auth_token'] == 'private-token'
    assert len(records) == 1
    assert json.loads(base64.b64decode(records[0]['response_body_base64'])) == body
    assert records[0]['response_body_encoding'] == 'module_returned_text_utf8'

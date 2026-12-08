"""P72凭据/账号安全摘要同步：临时SQLite、假运行时，不访问真实邮箱或设备。"""
import json

import pytest
from sqlmodel import SQLModel, Session, create_engine

from core import db
from core.secret_box import secret_box
from platforms.muse import app_storage, token_refresh, repair


@pytest.fixture
def linked(tmp_path, monkeypatch, muse_bound_runtime):
    engine = create_engine('sqlite:///' + (tmp_path / 'sync.db').as_posix())
    SQLModel.metadata.create_all(engine)
    monkeypatch.setattr(db, 'engine', engine)
    journal = app_storage.AppJournal(task_id='offline-sync', email='sync@example.test')
    credentials = {'abra_access_token': 'old-access', 'refresh_token': 'old-refresh',
        'abra_user_id': 'uid', 'frl_access_token': 'frl', 'frl_account_id': 'fid'}
    journal.save({'registration': 'created', 'credentials': 'stored', 'abra_user_id': 'uid',
        'runtime_binding': muse_bound_runtime.public(), 'runtime_binding_private': muse_bound_runtime.private()},
        credentials=credentials)
    with Session(engine) as session:
        account = db.AccountModel(platform='muse', email='sync@example.test', password='', user_id='uid')
        account.set_extra({'muse_attempt_id': journal.id, 'muse_result': {
            'registration': 'created', 'attempt_id': journal.id, 'access': {'age_verification': 'required'}}})
        unrelated = db.AccountModel(platform='muse', email=account.email, password='', token='unrelated-marker',
            extra_json='{"muse_attempt_id":"other-attempt"}')
        session.add_all([account, unrelated]); session.commit()
        account_id, other_id = account.id, unrelated.id
    calls = []
    def post(headers, path, payload):
        with Session(engine) as session:
            row = session.get(db.MuseAttempt, journal.id)
            assert json.loads(row.public_json)['token_refresh']['outcome'] == 'submitted'
        calls.append((path, payload))
        return 200, {'access_token': 'new-access', 'refresh_token': 'new-refresh',
                     'abra_user_id': 'uid', 'expires_in': 3600}
    monkeypatch.setattr(repair, '_post', post)
    yield {'engine': engine, 'journal': journal, 'account_id': account_id, 'other_id': other_id,
           'calls': calls, 'post': post}
    engine.dispose()


def read(linked):
    with Session(linked['engine']) as session:
        row = session.get(db.MuseAttempt, linked['journal'].id)
        account = session.get(db.AccountModel, linked['account_id'])
        return (secret_box.decrypt_json(row.credentials_cipher), json.loads(row.public_json),
                account.model_dump(mode='json'), secret_box.decrypt_json(row.evidence_cipher))


def refresh(linked, **kwargs):
    return token_refresh.refresh_credentials(linked['journal'].id, **kwargs)


def test_rotation_and_account_summary_commit_together_without_plaintext(linked):
    result = refresh(linked, dry_run=False)
    credentials, public, account, _ = read(linked)
    summary = json.loads(account['extra_json'])['muse_result']
    assert result['ok'] is True and result['credentials_updated'] is True
    assert result['account_sync'] == 'updated' and result['account_id'] == account['id']
    assert credentials['abra_access_token'] == 'new-access'
    assert summary['token_refresh'] == public['token_refresh']
    assert summary['access'] == {'age_verification': 'required'}
    assert account['token'] == '' and account['user_id'] == 'uid'
    assert all(secret not in json.dumps([public, account, result]) for secret in
               ('new-access', 'new-refresh', 'old-refresh'))
    with Session(linked['engine']) as session:
        assert session.get(db.AccountModel, linked['other_id']).token == 'unrelated-marker'


def test_dry_run_changes_neither_table_nor_evidence(linked):
    before = read(linked)
    assert refresh(linked)['writes'] is False
    assert linked['calls'] == [] and read(linked) == before


@pytest.mark.parametrize('change', ['email', 'uid', 'nested_uid', 'links', 'nested_id', 'explicit_id', 'duplicate'])
def test_conflicting_account_association_stops_before_post(linked, change):
    with Session(linked['engine']) as session:
        account = session.get(db.AccountModel, linked['account_id'])
        extra = account.get_extra()
        if change == 'email': account.email = 'wrong@example.test'
        elif change == 'uid': account.user_id = 'wrong-uid'
        elif change == 'nested_uid': extra['muse_result']['abra_user_id'] = 'wrong-uid'
        elif change == 'links': extra['muse_result']['attempt_id'] = 'wrong-attempt'
        elif change == 'nested_id': extra['muse_result']['account_id'] = True
        elif change == 'explicit_id':
            row = session.get(db.MuseAttempt, linked['journal'].id)
            public = app_storage.private_result(row)
            public['account_id'] = linked['other_id']
            app_storage.seal_public_result(row, public); session.add(row)
        elif change == 'duplicate':
            duplicate = db.AccountModel(platform='muse', email=account.email, password='', user_id='uid',
                extra_json=json.dumps({'muse_attempt_id': linked['journal'].id}))
            session.add(duplicate)
        account.set_extra(extra)
        session.add(account); session.commit()
    assert refresh(linked, dry_run=False)['error'] == 'account_association_conflict'
    assert linked['calls'] == [] and 'token_refresh' not in read(linked)[1]


@pytest.mark.parametrize('code,body', [
    (401, {}), (403, {'type': 'checkpointRequired'}), (-1, {}), (None, {}),
    (200, {'access_token': 'bad', 'refresh_token': 'bad', 'abra_user_id': 'wrong'}),
])
def test_failed_rotation_preserves_credentials_and_mirrors_safe_failure(linked, monkeypatch, code, body):
    monkeypatch.setattr(repair, '_post', lambda *args: (code, body))
    result = refresh(linked, dry_run=False)
    credentials, public, account, _ = read(linked)
    assert not result['ok'] and credentials['abra_access_token'] == 'old-access'
    assert json.loads(account['extra_json'])['muse_result']['token_refresh'] == public['token_refresh']
    if code in (-1, None):
        assert public['token_refresh']['http_status'] is None


def test_association_changed_after_post_keeps_rotated_cipher_and_skips_wrong_account(linked, monkeypatch):
    def post(*args):
        result = linked['post'](*args)
        with Session(linked['engine']) as session:
            account = session.get(db.AccountModel, linked['account_id'])
            account.user_id = 'changed-after-submit'
            session.add(account); session.commit()
        return result
    monkeypatch.setattr(repair, '_post', post)
    result = refresh(linked, dry_run=False)
    credentials, public, account, _ = read(linked)
    assert result['credentials_updated'] is True and not result['ok']
    assert result['error'] == 'account_association_conflict'
    assert credentials['abra_access_token'] == 'new-access'
    assert public['token_refresh']['account_sync'] == 'association_conflict'
    assert account['user_id'] == 'changed-after-submit'
    assert 'token_refresh' not in json.loads(account['extra_json'])['muse_result']


def test_success_without_linked_account_is_not_linked_by_email(linked):
    with Session(linked['engine']) as session:
        account = session.get(db.AccountModel, linked['account_id'])
        account.set_extra({'muse_attempt_id': 'different-attempt'})
        session.add(account); session.commit()
    result = refresh(linked, dry_run=False)
    assert result['credentials_updated'] is True and result['account_sync'] == 'no_linked_account'
    assert json.loads(read(linked)[2]['extra_json']) == {'muse_attempt_id': 'different-attempt'}


def test_later_local_reconciliation_does_not_rotate_again(linked, monkeypatch):
    with Session(linked['engine']) as session:
        account = session.get(db.AccountModel, linked['account_id'])
        extra = account.extra_json
        account.extra_json = '{}'
        session.add(account); session.commit()
    assert refresh(linked, dry_run=False)['account_sync'] == 'no_linked_account'
    with Session(linked['engine']) as session:
        account = session.get(db.AccountModel, linked['account_id'])
        account.extra_json = extra
        session.add(account); session.commit()
    assert refresh(linked)['action'] == 'sync_refresh_summary'
    monkeypatch.setattr(repair, '_post', lambda *a: pytest.fail('只同步本地摘要不能再刷新令牌'))
    result = refresh(linked, dry_run=False)
    assert result['remote_request'] is False and result['account_sync'] == 'updated'
    assert len(linked['calls']) == 1
    assert json.loads(read(linked)[2]['extra_json'])['muse_result']['token_refresh'] == read(linked)[1]['token_refresh']


def test_final_save_failure_rolls_back_both_tables_and_does_not_replay(linked, monkeypatch):
    original = app_storage.seal_public_result
    def fail(row, public, **kwargs):
        if public.get('token_refresh', {}).get('outcome') == 'updated':
            raise OSError('simulated local commit failure')
        return original(row, public, **kwargs)
    monkeypatch.setattr(app_storage, 'seal_public_result', fail)
    with pytest.raises(OSError):
        refresh(linked, dry_run=False)
    credentials, public, account, _ = read(linked)
    assert credentials['abra_access_token'] == 'old-access'
    assert public['token_refresh']['outcome'] == 'submitted'
    assert 'token_refresh' not in json.loads(account['extra_json'])['muse_result']
    assert refresh(linked, dry_run=False)['error'] == 'previous_refresh_result_unknown'
    assert len(linked['calls']) == 1


def test_legacy_sensitive_summary_archived_before_safe_sync(linked):
    with Session(linked['engine']) as session:
        account = session.get(db.AccountModel, linked['account_id'])
        extra = account.get_extra()
        extra['muse_result']['access_token'] = 'legacy-private-token'
        account.set_extra(extra); session.add(account); session.commit()
    refresh(linked, dry_run=False)
    _, public, account, evidence = read(linked)
    assert 'legacy-private-token' not in json.dumps([public, account])
    assert any('legacy-private-token' in item.get('extra_json', '') for item in evidence)


@pytest.mark.parametrize('outcome', ['submitted', 'unknown'])
def test_refresh_cannot_bypass_other_unconfirmed_action(linked, outcome):
    with Session(linked['engine']) as session:
        row = session.get(db.MuseAttempt, linked['journal'].id)
        public = app_storage.private_result(row)
        public['action_intents'] = [{'id': 'old', 'action': 'lease_vm', 'outcome': outcome}]
        app_storage.seal_public_result(row, public)
        session.add(row); session.commit()
    assert refresh(linked, dry_run=False)['error'] == 'previous_action_result_unknown'
    assert linked['calls'] == []


def test_installed_identity_conflict_does_not_send_refresh(linked, monkeypatch, muse_bound_runtime):
    from dataclasses import replace
    from platforms.muse import runtime_binding
    monkeypatch.setattr(runtime_binding, 'collect_binding',
        lambda endpoint: replace(muse_bound_runtime, installation_id='REINSTALLED'))
    assert refresh(linked, dry_run=False)['error'] == 'identity_changed'
    assert linked['calls'] == []


def test_malformed_refresh_history_is_not_treated_as_permission(linked):
    with Session(linked['engine']) as session:
        row = session.get(db.MuseAttempt, linked['journal'].id)
        row.public_json = '{"token_refresh":["malformed"]}'
        session.add(row); session.commit()
    assert refresh(linked, dry_run=False)['error'] == 'refresh_history_invalid'
    assert linked['calls'] == []

import json
import sqlite3

import pytest
from sqlmodel import SQLModel, Session, create_engine

from core.db import AccountModel, MuseAttempt
from core.secret_box import secret_box
from platforms.muse.app_storage import private_result
from platforms.muse.evidence_migration import migrate_public_evidence


@pytest.fixture
def migration_db(tmp_path):
    engine = create_engine(f'sqlite:///{tmp_path / "migration.db"}')
    SQLModel.metadata.create_all(engine)
    with Session(engine) as session:
        attempt = MuseAttempt(id='selected', task_id='finished-task', email='owned@example.test',
            device_id='journal-id', waterfall_id='flow', evidence_cipher=secret_box.encrypt_json([]),
            public_json=json.dumps({'registration': 'created', 'device_id': 'actual-id',
                'device_identity': {'X-ANDROID-ID': 'private-device'},
                'access': {'age_verification': 'required'}}))
        account = AccountModel(platform='muse', email=attempt.email, password='',
            extra_json=json.dumps({'muse_attempt_id': attempt.id, 'shared_mail_metadata': 'keep',
                'muse_result': {'device_id': 'actual-id', 'registration': 'created',
                                'vm_ws_url': 'private-url'}}))
        session.add_all([attempt, account])
        session.commit()
    yield engine
    engine.dispose()


def snapshot(engine):
    with Session(engine) as session:
        row = session.get(MuseAttempt, 'selected')
        account = session.get(AccountModel, 1)
        return row.public_json, row.evidence_cipher, account.extra_json


def test_migration_defaults_to_read_only_preview(migration_db, tmp_path):
    before = snapshot(migration_db)
    report = migrate_public_evidence(engine=migration_db, attempt_ids=['selected'])
    assert report == {'dry_run': True, 'attempts': 1, 'accounts': 1, 'accounts_unbound': 0, 'backup': None}
    assert snapshot(migration_db) == before
    assert not (tmp_path / 'backup.db').exists()


def test_backup_then_atomic_migration_and_private_recovery(migration_db, tmp_path):
    before = snapshot(migration_db)
    backup = tmp_path / 'backup.db'
    report = migrate_public_evidence(engine=migration_db, attempt_ids=['selected'],
                                    dry_run=False, backup_path=backup)
    assert report['attempts'] == report['accounts'] == 1
    assert len(report['backup']['sha256']) == 64
    with sqlite3.connect(backup) as connection:
        assert connection.execute('select public_json from muse_attempts where id=?', ('selected',)).fetchone()[0] == before[0]
        assert connection.execute('PRAGMA quick_check').fetchone() == ('ok',)
    with Session(migration_db) as session:
        row = session.get(MuseAttempt, 'selected')
        assert 'private-' not in row.public_json
        assert private_result(row)['device_identity']['X-ANDROID-ID'] == 'private-device'
        assert json.loads(row.public_json)['access']['age_verification'] == 'required'
        records = secret_box.decrypt_json(row.evidence_cipher)
        assert next(item for item in records if item['stage'] == 'legacy_account_extra_snapshot')['extra_json'] == before[2]
        extra = session.get(AccountModel, 1).get_extra()
        assert extra['shared_mail_metadata'] == 'keep'
        assert 'vm_ws_url' not in extra['muse_result']
    again = migrate_public_evidence(engine=migration_db, attempt_ids=['selected'])
    assert again['attempts'] == again['accounts'] == 0


def test_failed_encryption_rolls_back_and_keeps_backup(migration_db, tmp_path, monkeypatch):
    before = snapshot(migration_db)
    original_encrypt = secret_box.encrypt_json
    calls = 0
    def fail_second(payload):
        nonlocal calls
        calls += 1
        if calls == 2:
            raise RuntimeError('fixture encryption failure')
        return original_encrypt(payload)
    monkeypatch.setattr(secret_box, 'encrypt_json', fail_second)
    backup = tmp_path / 'failed-backup.db'
    with pytest.raises(RuntimeError, match='fixture encryption failure'):
        migrate_public_evidence(engine=migration_db, attempt_ids=['selected'], dry_run=False, backup_path=backup)
    assert snapshot(migration_db) == before
    assert backup.exists()


def test_existing_backup_and_missing_ids_never_modify_data(migration_db, tmp_path):
    before = snapshot(migration_db)
    backup = tmp_path / 'existing.db'
    backup.write_bytes(b'keep-backup')
    with pytest.raises(FileExistsError):
        migrate_public_evidence(engine=migration_db, attempt_ids=['selected'], dry_run=False, backup_path=backup)
    with pytest.raises(ValueError, match='不完整'):
        migrate_public_evidence(engine=migration_db, attempt_ids=['missing'])
    with pytest.raises(ValueError, match='明确指定'):
        migrate_public_evidence(engine=migration_db, attempt_ids=[])
    assert snapshot(migration_db) == before
    assert backup.read_bytes() == b'keep-backup'


def test_running_task_blocks_migration_before_backup(migration_db, tmp_path):
    from core.db import TaskRunModel
    with Session(migration_db) as session:
        session.add(TaskRunModel(id='finished-task', platform='muse', status='running'))
        session.commit()
    before = snapshot(migration_db)
    backup = tmp_path / 'blocked.db'
    with pytest.raises(ValueError, match='运行中的任务'):
        migrate_public_evidence(engine=migration_db, attempt_ids=['selected'], dry_run=False, backup_path=backup)
    assert snapshot(migration_db) == before
    assert not backup.exists()


def test_unbound_account_is_reported_and_not_claimed(migration_db, tmp_path):
    with Session(migration_db) as session:
        account = session.get(AccountModel, 1)
        original = account.extra_json.replace('"selected"', '"unrelated"')
        account.extra_json = original
        session.add(account)
        session.commit()
    report = migrate_public_evidence(engine=migration_db, attempt_ids=['selected'],
                                    dry_run=False, backup_path=tmp_path / 'unbound.db')
    assert report['accounts'] == 0
    assert report['accounts_unbound'] == 1
    with Session(migration_db) as session:
        assert session.get(AccountModel, 1).extra_json == original


def test_writer_lock_covers_backup_and_migration(migration_db, tmp_path, monkeypatch):
    original_encrypt = secret_box.encrypt_json
    blocked = []
    def check_lock(payload):
        with sqlite3.connect(migration_db.url.database, timeout=0.01) as contender:
            with pytest.raises(sqlite3.OperationalError, match='locked'):
                contender.execute('update muse_attempts set stage=? where id=?', ('wrong', 'selected'))
        blocked.append(True)
        return original_encrypt(payload)
    monkeypatch.setattr(secret_box, 'encrypt_json', check_lock)
    migrate_public_evidence(engine=migration_db, attempt_ids=['selected'], dry_run=False,
                           backup_path=tmp_path / 'locked.db')
    assert len(blocked) >= 2


def test_plaintext_only_preview_does_not_create_key(migration_db, tmp_path, monkeypatch):
    with Session(migration_db) as session:
        row = session.get(MuseAttempt, 'selected')
        row.evidence_cipher = ''
        session.add(row)
        session.commit()
    missing_key = tmp_path / 'must-not-be-created.key'
    monkeypatch.setenv('CREDENTIAL_ENCRYPTION_KEY_FILE', str(missing_key))
    report = migrate_public_evidence(engine=migration_db, attempt_ids=['selected'])
    assert report['attempts'] == 1
    assert not missing_key.exists()


def test_missing_original_key_never_creates_replacement_or_backup(migration_db, tmp_path, monkeypatch):
    from core.secret_box import CredentialKeyError
    before = snapshot(migration_db)
    missing_key = tmp_path / 'missing-original.key'
    monkeypatch.setenv('CREDENTIAL_ENCRYPTION_KEY_FILE', str(missing_key))
    backup = tmp_path / 'not-created.db'
    with pytest.raises(CredentialKeyError, match='密钥文件缺失'):
        migrate_public_evidence(engine=migration_db, attempt_ids=['selected'], dry_run=False, backup_path=backup)
    assert snapshot(migration_db) == before
    assert not missing_key.exists()
    assert not backup.exists()

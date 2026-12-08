"""P72历史摘要的显式本地迁移；不在启动/查询路径自动执行。"""
from hashlib import sha256
import json
import os
from pathlib import Path
import sqlite3

from sqlmodel import Session, select

from core.db import AccountModel, MuseAttempt, TaskRunModel
from core.secret_box import secret_box
from .app_storage import private_result, seal_public_result, archive_account_extra
from .evidence_redaction import public_projection


def _sqlite_backup(engine, backup_path):
    source = Path(engine.url.database).resolve()
    target = Path(backup_path).resolve()
    if source == target:
        raise ValueError('备份路径不得覆盖原数据库')
    if not target.parent.is_dir():
        raise ValueError('请提供已存在的备份目录')
    # 禁止覆盖旧备份；备份包含原始敏感记录，继承目录权限并尽量限制文件权限。
    descriptor = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    os.close(descriptor)
    with sqlite3.connect(source.as_uri() + '?mode=ro', uri=True) as reader:
        with sqlite3.connect(target) as destination:
            reader.backup(destination)
            if destination.execute('PRAGMA quick_check').fetchone() != ('ok',):
                raise RuntimeError('数据库备份完整性校验失败')
    return {'path': str(target), 'sha256': sha256(target.read_bytes()).hexdigest()}


def migrate_public_evidence(*, engine, attempt_ids, dry_run=True, backup_path=None):
    """仅处理显式选中的attempt及有明确关联的Muse账号。

    实际执行先取得SQLite写事务，另一个只读连接做一致性备份；此时尚未修改记录。
    全部成功后才提交；任一解密/加密/关联错误回滚，保留原数据与备份。
    不迁移未选中或关联不确定的账号，不发起任何远端操作。
    """
    if not isinstance(attempt_ids, (list, tuple, set)) or any(not isinstance(value, str) for value in attempt_ids):
        raise ValueError('attempt_ids必须为明确的字符串记录列表')
    ids = list(dict.fromkeys(value.strip() for value in attempt_ids if value.strip()))
    if not ids:
        raise ValueError('必须明确指定待迁移的尝试记录')
    if type(dry_run) is not bool:
        raise ValueError('dry_run必须为布尔值')
    if engine.url.get_backend_name() != 'sqlite':
        raise ValueError('本迁移仅支持项目现有SQLite数据库')
    if not dry_run and (not backup_path or not engine.url.database or engine.url.database == ':memory:'):
        raise ValueError('实际迁移必须提供文件数据库与独立备份路径')
    report = {'dry_run': dry_run, 'attempts': 0, 'accounts': 0, 'accounts_unbound': 0, 'backup': None}
    with engine.connect() as connection:
        # 预演不取写锁；执行时锁住其他数据库写入直到备份、验证与提交完成。
        if not dry_run:
            connection.exec_driver_sql('BEGIN IMMEDIATE')
        try:
            with Session(bind=connection) as session:
                rows = session.exec(select(MuseAttempt).where(MuseAttempt.id.in_(ids))).all()
                if len(rows) != len(ids):
                    raise ValueError('所选尝试记录不完整，未执行迁移')
                for row in rows:
                    task = session.get(TaskRunModel, row.task_id)
                    if task is not None and task.status in {'pending', 'running'}:
                        raise ValueError('存在运行中的任务，未执行迁移')
                envelopes = [cipher for row in rows
                    for cipher in (row.evidence_cipher, row.credentials_cipher) if cipher]
                # 无历史密文的预演也不能生成密钥文件。
                if envelopes or not dry_run:
                    secret_box.preflight(envelopes)
                if not dry_run:
                    report['backup'] = _sqlite_backup(engine, backup_path)
                for row in rows:
                    original = json.loads(row.public_json or '{}')
                    if not isinstance(original, dict):
                        raise ValueError('尝试摘要格式异常，未移除原始内容')
                    restored = private_result(row)  # 验证原密文；不能用新密钥覆盖不可读历史。
                    changed = public_projection(original) != original
                    if changed:
                        report['attempts'] += 1
                        if not dry_run:
                            seal_public_result(row, restored)
                    accounts = session.exec(select(AccountModel).where(
                        AccountModel.platform == 'muse', AccountModel.email == row.email)).all()
                    for account in accounts:
                        extra = account.get_extra()
                        result = extra.get('muse_result')
                        if not isinstance(result, dict):
                            continue
                        link = extra.get('muse_attempt_id') or result.get('attempt_id')
                        if link != row.id:
                            report['accounts_unbound'] += 1
                            continue
                        safe = public_projection(result)
                        if result == safe:
                            continue
                        report['accounts'] += 1
                        if dry_run:
                            continue
                        archive_account_extra(row, account.id, account.extra_json)
                        extra['muse_result'] = safe
                        account.set_extra(extra)
                        session.add(account)
                    if not dry_run:
                        session.add(row)
                if not dry_run:
                    session.flush()
            if not dry_run:
                connection.commit()
            else:
                connection.rollback()
        except BaseException:
            connection.rollback()
            raise
    return report

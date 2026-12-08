"""同一主机控制目录中的节点OS锁；不使用数据库/任务端口作为锁身份。"""
from contextlib import contextmanager
from hashlib import sha256
import errno
import os
from pathlib import Path
import threading

_LOCAL = threading.local()


class NodeBusy(RuntimeError):
    pass


class NodeControlBlocked(NodeBusy):
    def __init__(self, state='manual_control'):
        self.state = state
        super().__init__(state)


class LockOrderError(RuntimeError):
    pass


def control_root():
    # 同一用户的不同数据库、checkout和APP_RUNTIME_DIR共享控制目录。
    base = os.environ.get('LOCALAPPDATA')
    return (Path(base) if base else Path.home() / '.cache') / 'SnowAutoRegister' / 'runtime-control'


def _held():
    if getattr(_LOCAL, 'pid', None) != os.getpid():
        _LOCAL.pid = os.getpid()
        _LOCAL.nodes = {}
    return _LOCAL.nodes


def held_node():
    held = _held()
    return next(iter(held), None)


@contextmanager
def node_guard(node_key):
    if not isinstance(node_key, str) or not node_key.strip():
        raise ValueError('节点锁缺少明确node_key')
    from .node_control import check_permission
    check_permission(node_key)
    held = _held()
    if node_key in held:
        held[node_key] += 1
        try:
            yield
        finally:
            held[node_key] -= 1
        return
    from .account_guard import accounts_held
    if held or accounts_held():
        raise LockOrderError('必须先取得单一节点锁，再取得账号锁')
    lock_dir = control_root() / 'node-locks'
    lock_dir.mkdir(parents=True, exist_ok=True)
    key = sha256(node_key.encode('utf-8')).hexdigest()
    with (lock_dir / (key + '.lock')).open('a+b') as handle:
        if handle.seek(0, os.SEEK_END) == 0:
            handle.write(b'0')
            handle.flush()
        handle.seek(0)
        try:
            if os.name == 'nt':
                import msvcrt
                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            if exc.errno in (errno.EACCES, errno.EAGAIN, errno.EDEADLK):
                raise NodeBusy('node_busy') from None
            raise
        held[node_key] = 1
        try:
            check_permission(node_key)
            yield
        finally:
            held.pop(node_key, None)
            handle.seek(0)
            if os.name == 'nt':
                msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                fcntl.flock(handle.fileno(), fcntl.LOCK_UN)

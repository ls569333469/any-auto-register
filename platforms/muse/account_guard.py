"""Process-held account locks shared by refresh and maintenance entry points.

The OS releases a lock after a crash. Lock files are never deleted while in use;
their names contain a hash of the database identity and attempt id, not email.
"""
from contextlib import contextmanager
from functools import wraps
from hashlib import sha256
import errno
import os
from pathlib import Path
import threading

_LOCAL = threading.local()


class AccountBusy(RuntimeError):
    pass


def accounts_held():
    return getattr(_LOCAL, 'pid', None) == os.getpid() and bool(getattr(_LOCAL, 'held', {}))


@contextmanager
def account_guard(attempt_id):
    from core import db

    identity = str(db.engine.url) + "\0muse\0" + str(attempt_id)
    key = sha256(identity.encode("utf-8")).hexdigest()
    if getattr(_LOCAL, "pid", None) != os.getpid():
        _LOCAL.pid = os.getpid()
        _LOCAL.held = {}
    held = _LOCAL.held
    if key in held:
        held[key] += 1
        try:
            yield
        finally:
            held[key] -= 1
        return
    runtime = Path(os.environ.get("APP_RUNTIME_DIR") or
                   Path(__file__).resolve().parents[2] / "outputs" / "local-runtime")
    lock_dir = runtime / "account-locks"
    lock_dir.mkdir(parents=True, exist_ok=True)
    with (lock_dir / (key + ".lock")).open("a+b") as handle:
        if handle.seek(0, os.SEEK_END) == 0:
            handle.write(b"0")
            handle.flush()
        handle.seek(0)
        try:
            if os.name == "nt":
                import msvcrt
                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            if exc.errno in (errno.EACCES, errno.EAGAIN, errno.EDEADLK):
                raise AccountBusy("account_busy") from None
            raise
        held[key] = 1
        try:
            yield
        finally:
            held.pop(key, None)
            handle.seek(0)
            if os.name == "nt":
                msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                fcntl.flock(handle.fileno(), fcntl.LOCK_UN)


def guarded_account(fn=None, *, local_when=None, on_binding_failure=None):
    if fn is None:
        return lambda target: guarded_account(target, local_when=local_when, on_binding_failure=on_binding_failure)
    @wraps(fn)
    def wrapped(attempt_id, *args, **kwargs):
        from .evidence_capture import evidence_scope
        from .runtime_binding import BindingError, load_attempt_binding, locked_binding
        from .node_guard import NodeBusy, NodeControlBlocked, LockOrderError
        business_started = False
        try:
            if local_when is not None and local_when(args, kwargs):
                with account_guard(attempt_id), evidence_scope(attempt_id):
                    return fn(attempt_id, *args, **kwargs)
            # 预读只用于定位锁，不进行设备请求；取节点锁后再取账号锁。
            expected = load_attempt_binding(attempt_id)
            with locked_binding(expected.endpoint, expected), account_guard(attempt_id), evidence_scope(attempt_id):
                latest = load_attempt_binding(attempt_id)
                if latest.private() != expected.private():
                    raise BindingError('configuration_conflict', '取得账号锁时保存的绑定已变化')
                business_started = True
                return fn(attempt_id, *args, **kwargs)
        except AccountBusy:
            return {"attempt_id": attempt_id, "error": "account_busy", "ok": False}
        except NodeControlBlocked as exc:
            return {"attempt_id": attempt_id, "error": exc.state, "ok": False}
        except NodeBusy:
            return {"attempt_id": attempt_id, "error": "node_busy", "ok": False}
        except LockOrderError:
            return {"attempt_id": attempt_id, "error": "lock_order_conflict", "ok": False}
        except BindingError as exc:
            result = {"attempt_id": attempt_id, "error": exc.state, "binding_state": exc.state,
                      "ok": False, "need_manual": exc.state != 'not_found'}
            if on_binding_failure is not None and not business_started:
                try:
                    result['diagnostics_persisted'] = bool(on_binding_failure(attempt_id, exc.state))
                except Exception:
                    result['diagnostics_persisted'] = False
            return result
    return wrapped

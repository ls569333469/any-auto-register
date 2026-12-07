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


def guarded_account(fn):
    @wraps(fn)
    def wrapped(attempt_id, *args, **kwargs):
        try:
            with account_guard(attempt_id):
                return fn(attempt_id, *args, **kwargs)
        except AccountBusy:
            return {"attempt_id": attempt_id, "error": "account_busy", "ok": False}
    return wrapped

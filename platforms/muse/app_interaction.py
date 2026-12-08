"""人工输入生命周期；持久请求绑定流程，退出后旧输入不恢复认证。"""
import threading
import time
from copy import deepcopy

from . import input_requests

from core.task_runtime import NonRetryableRegisterError

_lock = threading.Lock()
_pending: dict[tuple[str, str], dict] = {}


def pending(task_id: str) -> list[dict]:
    with _lock:
        legacy = [{"attempt_id": attempt, **deepcopy(slot["public"])}
                for (task, attempt), slot in _pending.items()
                if task == task_id and slot["deadline"] > time.monotonic() and slot["value"] is None]
    return legacy + input_requests.pending(task_id)


def submit(task_id: str, attempt_id: str, kind: str, value: str, request_id=None):
    with _lock:
        slot = _pending.get((task_id, attempt_id))
        if slot is not None:
            # Existing process-local slots remain compatible; new waits always use durable IDs.
            if request_id is not None:
                raise ValueError("输入请求标识与当前等待不匹配")
            if slot["deadline"] <= time.monotonic() or slot["value"] is not None:
                raise ValueError("当前输入已失效或已提交")
            input_requests.validate_answer(slot['public'], kind, value)
            slot["value"] = value
            return
    return input_requests.submit(task_id, attempt_id, kind, value, request_id)


def wait(task_id: str, attempt_id: str, public: dict, checkpoint, timeout: int = 180):
    checkpoint()
    if timeout <= 0:
        raise NonRetryableRegisterError("等待人工输入超时，未重发验证码或重新开户")
    deadline = time.monotonic() + timeout
    with input_requests.open_request(task_id, attempt_id, public, timeout) as request_id:
        while True:
            checkpoint()
            if time.monotonic() >= deadline:
                input_requests.retire(request_id, 'timed_out')
                raise NonRetryableRegisterError("等待人工输入超时，未重发验证码或重新开户")
            value = input_requests.consume(request_id)
            if value is not None:
                return value
            time.sleep(0.2)

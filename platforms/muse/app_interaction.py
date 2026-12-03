"""短期人工输入槽；OTP 仅在内存保留，绑定 task + attempt + 当前步骤。"""
import re
import threading
import time
from copy import deepcopy

from .app_terms import validate_confirmation

from core.task_runtime import NonRetryableRegisterError

_lock = threading.Lock()
_pending: dict[tuple[str, str], dict] = {}


def pending(task_id: str) -> list[dict]:
    with _lock:
        return [{"attempt_id": attempt, **deepcopy(slot["public"])}
                for (task, attempt), slot in _pending.items()
                if task == task_id and slot["deadline"] > time.monotonic() and slot["value"] is None]


def submit(task_id: str, attempt_id: str, kind: str, value: str):
    with _lock:
        slot = _pending.get((task_id, attempt_id))
        if not slot or slot["deadline"] <= time.monotonic() or slot["value"] is not None:
            raise ValueError("当前输入已失效或已提交")
        if kind != slot["public"]["kind"]:
            raise ValueError("输入步骤不匹配")
        if kind not in {"otp", "terms"}:
            raise ValueError("不支持的输入步骤")
        if kind == "otp" and (not isinstance(value, str) or not re.fullmatch(r"\d{6}", value)):
            raise ValueError("请输入六位验证码")
        if kind == "terms":
            public = slot["public"]
            validate_confirmation(public.get("terms", {"content_version": public["version"]}), value,
                                  public.get("confirmation_id"))
        slot["value"] = value


def wait(task_id: str, attempt_id: str, public: dict, checkpoint, timeout: int = 180):
    key = (task_id, attempt_id)
    with _lock:
        if key in _pending:
            raise NonRetryableRegisterError("该流程已有等待中的输入")
        _pending[key] = {"public": public, "value": None, "deadline": time.monotonic() + timeout}
    try:
        while True:
            checkpoint()
            with _lock:
                slot = _pending[key]
                if slot["value"] is not None:
                    return slot["value"]
                if time.monotonic() >= slot["deadline"]:
                    raise NonRetryableRegisterError("等待人工输入超时，未重发验证码或重新开户")
            time.sleep(0.2)
    finally:
        with _lock:
            _pending.pop(key, None)

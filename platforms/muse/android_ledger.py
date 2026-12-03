"""Android 模式账号账本。

记录每次 Android App 注册的**账号级**结果，供调度避开不可用账号：
- `created`    开户通过并进入主界面，账号可用
- `age_gated`  开户通过但停在年龄核验，核验通过前账号不可用（已验证是持久状态）
- `unknown`    提交后没拿到可判定的页面，需要人工核对

邮箱是账号主键；同一邮箱重复记录时以最后一次为准。账本只落在受限运行目录，
公开投影不返回完整邮箱。
"""
import json
import os
from pathlib import Path
from uuid import uuid4

OUTCOMES = {"created", "age_gated", "unknown"}
USABLE = {"created"}


class LedgerError(RuntimeError):
    pass


def _mask(email):
    local, _, domain = (email or "").partition("@")
    head = local[:2] if len(local) > 2 else local[:1]
    return f"{head}***@{domain}" if domain else "***"


def load(path):
    path = Path(path)
    if not path.exists():
        return {}
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise LedgerError("账本格式异常")
    return data


def record(path, *, email, outcome, profile_name="", mailbox_source="", run_ref=""):
    """Write one account-level outcome atomically."""
    if not email:
        raise LedgerError("email is required")
    if outcome not in OUTCOMES:
        raise LedgerError(f"unsupported outcome: {outcome}")
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    data = load(path)
    data[email] = {
        "email_masked": _mask(email),
        "profile_name": profile_name,
        "outcome": outcome,
        "usable": outcome in USABLE,
        "mailbox_source": mailbox_source,
        "run_ref": run_ref,
    }
    temporary = path.with_suffix("." + uuid4().hex + ".tmp")
    try:
        with temporary.open("x", encoding="utf-8") as output:
            json.dump(data, output, ensure_ascii=False, indent=2)
            output.flush()
            os.fsync(output.fileno())
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)
    return data[email]


def summary(path):
    """Public counts only; never returns addresses."""
    data = load(path)
    counts = {outcome: 0 for outcome in OUTCOMES}
    for entry in data.values():
        counts[entry.get("outcome", "unknown")] = counts.get(entry.get("outcome", "unknown"), 0) + 1
    return {"total": len(data), "usable": counts.get("created", 0),
            "age_gated": counts.get("age_gated", 0),
            "unknown": counts.get("unknown", 0)}


def usable(path):
    return [email for email, entry in load(path).items() if entry.get("outcome") in USABLE]


def unavailable(path):
    return [email for email, entry in load(path).items()
            if entry.get("outcome") not in USABLE]

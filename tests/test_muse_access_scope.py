"""候补判定的作用域隔离测试。

服务端对同一账号在不同作用域返回不同 waitlist_status：
- session（账号级）：登录后的真实账号状态
- installation（设备级）：这台设备是否加入候补队列
把两者混在一起会把「账号未候补」误报成「候补中」，页面因此显示错误的候补标签。
"""
from __future__ import annotations

from platforms.muse.app_result import aggregate_access


def _obs(path, context, waitlist, age="not_required"):
    return {"path": path, "query_context": context,
            "snapshot": {"waitlist": waitlist, "age_verification": age}}


def test_session_scope_decides_account_waitlist():
    observations = [
        _obs("/hatch/activation_statuses", "session", "unknown"),
        _obs("/hatch/activation_statuses", "installation", "joined"),
    ]
    access = aggregate_access(observations)
    assert access["waitlist"] == "unknown"          # 账号级没有候补判定
    assert access["waitlist_device"] == "joined"    # 设备级单独记录


def test_session_waitlisted_reports_joined():
    observations = [
        _obs("/hatch/activation_statuses", "session", "joined"),
        _obs("/hatch/activation_statuses", "installation", "joined"),
    ]
    access = aggregate_access(observations)
    assert access["waitlist"] == "joined"


def test_no_session_observation_falls_back_to_unknown():
    access = aggregate_access([_obs("/hatch/activation_statuses", "installation", "joined")])
    assert access["waitlist"] == "unknown"
    assert access["waitlist_device"] == "joined"

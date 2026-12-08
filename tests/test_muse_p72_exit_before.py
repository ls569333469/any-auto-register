"""P72-21：直接调用 observe_final_exit 验证 before/after 观测口径。

与前版区别：前版在测试里「复现」判定逻辑，生产代码改名或改判定时测试不会失败。
本版直接驱动真实方法，只桩掉设备/网络依赖。
"""
from __future__ import annotations

import time
from types import SimpleNamespace

import pytest

from platforms.muse.app_registration_engine import MuseAppRegistrationEngine


class _Stub:
    """承载 observe_final_exit 所需的最小状态。"""

    def __init__(self, public, observer=None, deadline=None, budget=16):
        self.public = public
        self.checkpoint = lambda: None
        self.platform = SimpleNamespace(
            _registration_exit_observer=observer,
            _proxy_deadline=deadline,
            _ttl_clock=time.monotonic,
            _registration_exit_probe_budget=budget,
        )


def _run(public, observer=None, deadline=None):
    stub = _Stub(public, observer=observer, deadline=deadline)
    MuseAppRegistrationEngine.observe_final_exit(stub)
    return stub.public


def _before(result):
    return next(o for o in result["exit_observations"] if o["phase"] == "before_registration")


def _after(result):
    return next(o for o in result["exit_observations"] if o["phase"] == "after_registration")


# ── before 侧：无有效 IP 不得标 observed ──────────────────────

@pytest.mark.parametrize("public", [
    {},
    {"registration_exit": None},
    {"registration_exit": {}},
    {"registration_exit": {"ip": "", "country": "JP"}},
    {"registration_exit": {"ip": "   ", "country": "JP"}},
])
def test_before_without_ip_is_not_observed(public):
    before = _before(_run(public))
    assert before["outcome"] == "not_executed"
    assert before["reason"] == "before_probe_unavailable"


def test_before_with_ip_stays_observed():
    before = _before(_run({"registration_exit": {
        "ip": "1.2.3.4", "country": "JP",
        "checked_at": "2026-12-08T00:00:00+00:00", "source": "device_module_probe"}}))
    assert before["outcome"] == "observed"
    assert before["ip"] == "1.2.3.4"
    assert "reason" not in before


# ── after 侧：跨来源不判定 ────────────────────────────────────

def _observer_returning(ip, country="JP"):
    def observer():
        return {"ok": True, "ip": ip, "country": country,
                "checked_at": "2026-12-08T01:00:00+00:00"}
    return observer


def test_device_source_is_not_compared_even_with_same_ip():
    """设备来源 vs Windows 代理观察：即便 IP 相同也不判一致。"""
    result = _run(
        {"registration_exit": {"ip": "9.9.9.9", "country": "JP", "source": "device_module_probe"}},
        observer=_observer_returning("9.9.9.9"),
    )
    assert result["exit_consistency"] == "unknown"
    assert _after(result)["reason"] == "incomparable_device_vs_proxy_source"


def test_proxy_source_is_compared_same():
    result = _run(
        {"registration_exit": {"ip": "1.2.3.4", "country": "JP", "source": "shifter_attempt_probe"}},
        observer=_observer_returning("1.2.3.4"),
    )
    assert result["exit_consistency"] == "same_at_observed_times"
    assert "reason" not in _after(result)


def test_proxy_source_is_compared_changed():
    result = _run(
        {"registration_exit": {"ip": "1.2.3.4", "country": "JP", "source": "manual_proxy_probe"}},
        observer=_observer_returning("5.6.7.8"),
    )
    assert result["exit_consistency"] == "changed"


# ── after 侧：失败分类保持可区分 ──────────────────────────────

def test_missing_observer_is_reported():
    result = _run({"registration_exit": {"ip": "1.2.3.4", "country": "JP",
                                        "source": "device_module_probe"}})
    assert _after(result)["outcome"] == "not_executed"
    assert _after(result)["reason"] == "observer_unavailable"


def test_insufficient_proxy_lifetime_is_reported():
    result = _run(
        {"registration_exit": {"ip": "1.2.3.4", "country": "JP", "source": "device_module_probe"}},
        observer=_observer_returning("1.2.3.4"),
        deadline=time.monotonic() + 1,      # 剩余 1 秒 < budget 16
    )
    assert _after(result)["reason"] == "insufficient_proxy_lifetime"


def test_failed_probe_is_reported():
    def bad():
        return {"ok": False}
    result = _run(
        {"registration_exit": {"ip": "1.2.3.4", "country": "JP", "source": "device_module_probe"}},
        observer=bad,
    )
    assert _after(result)["outcome"] == "failed"
    assert _after(result)["reason"] == "probe_failed"


def test_invalid_country_is_rejected():
    result = _run(
        {"registration_exit": {"ip": "1.2.3.4", "country": "JP", "source": "device_module_probe"}},
        observer=_observer_returning("1.2.3.4", country="JPN"),
    )
    assert _after(result)["reason"] == "invalid_probe_result"


# ── P72-21 三处缺口（§100.4 / §101.9 复现，§105 修复）────────
# 这三项此前没有任何测试覆盖：凡"初始无 ip"的用例都不传 observer，
# 会在 observer_unavailable 处提前返回，永远走不到一致性判定。

def test_non_ip_string_is_not_observed():
    """初始 ip 非空但不是合法 IP —— 不能冒充实测。"""
    result = _run({"registration_exit": {"ip": "not-an-ip", "country": "JP",
                                        "checked_at": None,
                                        "source": "device_module_probe"}},
                  observer=_observer_returning("1.2.3.4"))
    before = _before(result)
    assert before["outcome"] == "not_executed"
    assert before["reason"] == "before_invalid_ip"


def test_missing_source_is_not_compared():
    """初始 IP 合法但来源缺失 —— 来源未知不得声称同链路一致。"""
    result = _run({"registration_exit": {"ip": "1.2.3.4", "country": "JP"}},
                  observer=_observer_returning("1.2.3.4"))
    assert result["exit_consistency"] == "unknown"
    assert _after(result)["reason"] == "incomparable_unknown_source"


def test_missing_before_keeps_final_observation():
    """初始无 IP + 末尾探测成功 —— 末尾必须保留 observed，不能被覆盖成 failed。"""
    result = _run({"registration_exit": None}, observer=_observer_returning("1.2.3.4"))
    after = _after(result)
    assert after["outcome"] == "observed"
    assert after["ip"] == "1.2.3.4"
    assert after["country"] == "JP"
    assert after.get("reason") == "before_observation_missing"
    assert result["exit_consistency"] == "unknown"


def test_no_before_observation_does_not_lose_probe_result():
    """同上但初始键完全缺失：不能因解析初始 IP 抛错而丢掉已成功的末尾观测。"""
    result = _run({}, observer=_observer_returning("9.9.9.9", country="US"))
    after = _after(result)
    assert after["outcome"] == "observed"
    assert after["ip"] == "9.9.9.9"
    assert after["country"] == "US"


def test_after_side_invalid_ip_is_rejected():
    """末尾侧返回非法 IP —— 仍应判 invalid_probe_result，而不是抛异常冒成 probe_failed。"""
    result = _run(
        {"registration_exit": {"ip": "1.2.3.4", "country": "JP", "source": "shifter_attempt_probe"}},
        observer=_observer_returning("not-an-ip"),
    )
    assert _after(result)["outcome"] == "failed"
    assert _after(result)["reason"] == "invalid_probe_result"


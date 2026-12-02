"""每次注册尝试从任务基础快照派生独立 Shifter sid 的隔离测试。"""

from __future__ import annotations

import threading
from types import SimpleNamespace
from unittest import mock

import pytest

from core import shifter
from core.config_store import config_store
from core.proxy_utils import normalize_proxy_url, redact_proxy_url
from core.task_runtime import LocalPostSuccessError, NonRetryableRegisterError
from fastapi import HTTPException

from api.tasks import RegisterTaskRequest, _prepare_register_request, _run_register, _task_store
from core.base_platform import Account, AccountStatus
from core.base_mailbox import (
    mailbox_provider_supports_fixed_address,
    resolve_mailbox_account,
    UnsupportedFixedMailboxAddressError,
)


BASE_URL = "http://customer-demoUser-country-jp-sid-baseSid001-ttl-180:proxy-pass@p.shifter.io:443"
PLAIN_URL = "http://user-name:proxy-pass@p.shifter.io:443"


@pytest.fixture(autouse=True)
def isolate_shifter_config(monkeypatch):
    import core.config_store as config_store_module

    original_env = config_store_module._runtime_env_values

    def without_shifter_env():
        values = original_env()
        return {key: value for key, value in values.items() if "shifter" not in str(key).lower()}

    monkeypatch.setattr(config_store_module, "_runtime_env_values", without_shifter_env)
    for key in (
        shifter.KEY_API_TOKEN,
        shifter.KEY_PROXY_URL,
        shifter.KEY_PROVIDER,
        shifter.KEY_LAST_USAGE,
        shifter.KEY_LAST_CHECK,
        shifter.KEY_TASK_EXIT,
    ):
        config_store.set(key, "")
    yield
    for key in (
        shifter.KEY_API_TOKEN,
        shifter.KEY_PROXY_URL,
        shifter.KEY_PROVIDER,
        shifter.KEY_LAST_USAGE,
        shifter.KEY_LAST_CHECK,
        shifter.KEY_TASK_EXIT,
    ):
        config_store.set(key, "")


def _assert_no_secrets(text: str) -> None:
    blob = str(text or "")
    assert "proxy-pass" not in blob
    assert "baseSid001" not in blob
    assert BASE_URL not in blob
    assert PLAIN_URL not in blob


def test_parse_official_sid_ttl_and_reject_ambiguity():
    parsed = shifter.parse_shifter_proxy_url(BASE_URL)
    assert parsed["flags"]["sid"] == "baseSid001"
    assert parsed["flags"]["ttl"] == "180"
    assert parsed["flags"]["country"] == "jp"
    assert parsed["account_tokens"] == ["customer", "demoUser"]

    derived = shifter.derive_attempt_proxy_url(BASE_URL, used_sids={"baseSid001"})
    assert derived["sid"] != "baseSid001"
    assert derived["ttl"] == "180"
    again = shifter.parse_shifter_proxy_url(derived["proxy_url"])
    assert again["flags"]["sid"] == derived["sid"]
    assert again["flags"]["ttl"] == "180"
    assert again["flags"]["country"] == "jp"
    assert again["account_tokens"] == ["customer", "demoUser"]
    assert derived["proxy_url"] != normalize_proxy_url(BASE_URL)
    _assert_no_secrets(shifter.redact_text("err", "proxy-pass", proxy_url=derived["proxy_url"]))

    with pytest.raises(shifter.ShifterProxyParseError):
        shifter.parse_shifter_proxy_url(
            "http://customer-demoUser-country-jp-country-us-sid-abc:proxy-pass@p.shifter.io:443"
        )
    with pytest.raises(shifter.ShifterProxyParseError):
        shifter.parse_shifter_proxy_url(
            "http://customer-demoUser-ttl-180:proxy-pass@p.shifter.io:443"
        )
    with pytest.raises(shifter.ShifterProxyParseError):
        shifter.parse_shifter_proxy_url(
            "http://customer-demoUser-sid-abc:proxy-pass@p.shifter.io:443?sid=other"
        )


def test_plain_username_keeps_credentials_and_appends_sid():
    derived = shifter.derive_attempt_proxy_url(PLAIN_URL)
    parsed = shifter.parse_shifter_proxy_url(derived["proxy_url"])
    assert parsed["account_tokens"] == ["user", "name"]
    assert parsed["flags"]["sid"] == derived["sid"]
    assert "ttl" not in parsed["flags"]


def test_prepare_attempt_same_round_and_next_round_and_concurrency(monkeypatch):
    seen = []

    def fake_check(*, persist=False, proxy_url=None):
        assert persist is False
        parsed = shifter.parse_shifter_proxy_url(proxy_url)
        seen.append(parsed["flags"]["sid"])
        return {
            "status": shifter.STATUS_OK,
            "exit_confirmed": True,
            "ip": f"203.0.113.{10 + len(seen)}",
            "message": "连通性检测成功",
        }

    monkeypatch.setattr(shifter, "check_connectivity", fake_check)
    used = set()
    first = shifter.prepare_attempt_exit(BASE_URL, used_sids=used, last_observed_ip="198.51.100.1")
    assert first["ok"] is True
    second = shifter.prepare_attempt_exit(
        first["proxy_url"],  # must not be used as base; use original base
        used_sids=first["used_sids"],
        last_observed_ip=first["ip"],
    )
    # next attempt must start from the same base snapshot
    second = shifter.prepare_attempt_exit(
        BASE_URL,
        used_sids=first["used_sids"],
        last_observed_ip=first["ip"],
    )
    assert first["sid"] != second["sid"]
    assert first["ttl"] == second["ttl"] == "180"
    first_again = shifter.parse_shifter_proxy_url(first["proxy_url"])
    assert first_again["flags"]["sid"] == first["sid"]

    results = []

    def worker():
        results.append(shifter.derive_attempt_proxy_url(BASE_URL, used_sids={r["sid"] for r in results}))

    threads = [threading.Thread(target=worker) for _ in range(8)]
    # Unique generation itself is tested with an accumulating set
    used_sids = set()
    lock = threading.Lock()

    def locked_worker():
        with lock:
            item = shifter.derive_attempt_proxy_url(BASE_URL, used_sids=used_sids)
            used_sids.add(item["sid"])
            results.append(item)

    threads = [threading.Thread(target=locked_worker) for _ in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    sids = [item["sid"] for item in results[-8:]]
    assert len(sids) == len(set(sids))


def test_same_ip_reallocates_then_records_unconfirmed(monkeypatch):
    ips = ["203.0.113.10", "203.0.113.10", "203.0.113.10"]

    def fake_check(*, persist=False, proxy_url=None):
        return {
            "status": shifter.STATUS_OK,
            "exit_confirmed": True,
            "ip": ips.pop(0) if ips else "203.0.113.10",
        }

    monkeypatch.setattr(shifter, "check_connectivity", fake_check)
    result = shifter.prepare_attempt_exit(
        BASE_URL,
        last_observed_ip="203.0.113.10",
        max_reallocations=2,
    )
    assert result["ok"] is True
    assert result["reason"] == "未确认换新"
    assert result["safe"]["reason"] == "未确认换新"
    assert result["safe"]["allocation_index"] == 2


def test_probe_failure_does_not_fallback_or_persist(monkeypatch):
    saved = {"url": BASE_URL}
    config_store.set(shifter.KEY_PROXY_URL, BASE_URL)

    def fake_check(*, persist=False, proxy_url=None):
        assert persist is False
        if persist:
            config_store.set(shifter.KEY_PROXY_URL, PLAIN_URL)
        return {"status": shifter.STATUS_ERROR, "message": "连通性检测失败", "ip": None}

    monkeypatch.setattr(shifter, "check_connectivity", fake_check)
    result = shifter.prepare_attempt_exit(BASE_URL, last_observed_ip="198.51.100.1")
    assert result["ok"] is False
    assert result["proxy_url"] is None
    assert "直连" not in (result["reason"] or "")
    assert config_store.get(shifter.KEY_PROXY_URL) == saved["url"]


def test_running_config_change_does_not_change_base_snapshot(monkeypatch):
    monkeypatch.setattr(
        shifter,
        "check_connectivity",
        lambda **_: {"status": shifter.STATUS_OK, "exit_confirmed": True, "ip": "203.0.113.44"},
    )
    config_store.set(shifter.KEY_PROXY_URL, BASE_URL)
    first = shifter.prepare_attempt_exit(BASE_URL)
    config_store.set(shifter.KEY_PROXY_URL, PLAIN_URL)
    second = shifter.prepare_attempt_exit(BASE_URL, used_sids=first["used_sids"], last_observed_ip=first["ip"])
    parsed = shifter.parse_shifter_proxy_url(second["proxy_url"])
    assert parsed["account_tokens"] == ["customer", "demoUser"]
    assert parsed["flags"]["ttl"] == "180"
    assert config_store.get(shifter.KEY_PROXY_URL) == PLAIN_URL
    # restore isolation
    config_store.set(shifter.KEY_PROXY_URL, "")


class _SidPlatform:
    proxies: list[str] = []

    def __init__(self, config, mailbox=None):
        self.config = config
        self.mailbox = mailbox
        self._log_fn = None
        self._last_attempt_email = "sid-user@example.test"

    def bind_task_control(self, control):
        return None

    def register(self, email=None, password=None):
        type(self).proxies.append(self.config.proxy)
        return SimpleNamespace(email=email or "sid-user@example.test", extra={}, status=SimpleNamespace(value="registered"))


def _run_sid_task(monkeypatch, *, count=1, retry_times=1, confirm_url=BASE_URL):
    _SidPlatform.proxies = []
    monkeypatch.setattr("core.registry.get", lambda platform: _SidPlatform)
    monkeypatch.setattr("core.base_mailbox.create_mailbox", lambda **_: SimpleNamespace())
    monkeypatch.setattr("core.db.save_account", lambda account: account)
    monkeypatch.setattr("api.tasks._auto_upload_integrations", lambda *args, **kwargs: None)
    shifter.set_task_exit("shifter")
    config_store.set(shifter.KEY_PROXY_URL, confirm_url)
    monkeypatch.setattr(
        shifter,
        "confirm_shifter_for_task",
        lambda **_: {
            "ok": True,
            "reason": "",
            "usage": {"status": shifter.STATUS_OK},
            "check": {
                "status": shifter.STATUS_OK,
                "exit_confirmed": True,
                "ip": "198.51.100.20",
                "direct_comparison": {"ip": "203.0.113.1", "same_ip": False},
            },
            "proxy_url": confirm_url,
        },
    )
    monkeypatch.setattr(
        shifter,
        "check_connectivity",
        lambda **kwargs: {
            "status": shifter.STATUS_OK,
            "exit_confirmed": True,
            "ip": "203.0.113.80",
            "message": "连通性检测成功",
        },
    )
    req = RegisterTaskRequest(platform="chatgpt", count=count, concurrency=count, register_retry_times=retry_times)
    task_id = f"task_sid_{id(req)}"
    from api import tasks as tasks_module

    tasks_module._create_task_record(task_id, req, "manual")
    _run_register(task_id, req)
    return task_id, _SidPlatform.proxies, tasks_module._task_store.snapshot(task_id)


def test_gpt_register_uses_derived_sid_and_keeps_saved_config(monkeypatch):
    config_store.set(shifter.KEY_PROXY_URL, BASE_URL)
    task_id, proxies, snap = _run_sid_task(monkeypatch, count=2, retry_times=0, confirm_url=BASE_URL)
    assert snap["status"] == "done"
    assert snap["success"] == 2
    assert len(proxies) == 2
    sids = [shifter.parse_shifter_proxy_url(url)["flags"]["sid"] for url in proxies]
    assert sids[0] != sids[1]
    assert "baseSid001" not in sids
    for url in proxies:
        parsed = shifter.parse_shifter_proxy_url(url)
        assert parsed["flags"]["ttl"] == "180"
        assert parsed["account_tokens"] == ["customer", "demoUser"]
    logs = "\n".join(snap["logs"])
    _assert_no_secrets(logs)
    assert "proxy-pass" not in logs
    assert config_store.get(shifter.KEY_PROXY_URL) == BASE_URL
    assert shifter.get_task_exit() == "shifter"


def test_mail_factory_maps_yyds_to_maliapi_and_rejects_fixed_address():
    from core.registry import load_all
    from core.plugin_catalog import load_catalog
    load_all()
    load_catalog()
    assert mailbox_provider_supports_fixed_address("maliapi") is False
    assert mailbox_provider_supports_fixed_address("outlook") is True
    assert mailbox_provider_supports_fixed_address("microsoft") is True

    class _Yyds:
        supports_fixed_address = False

        def get_email(self):
            raise AssertionError("不得悄悄新建邮箱")

    with pytest.raises(UnsupportedFixedMailboxAddressError):
        resolve_mailbox_account(_Yyds(), "someone@example.test")

    req = RegisterTaskRequest(
        platform="muse",
        executor_type="headed",
        email="someone@example.test",
        extra={
            "mail_provider": "maliapi",
            "muse_first_name": "Haruto",
            "muse_last_name": "Tanaka",
            "muse_birthdate": "1990-01-01",
            "muse_accept_terms": True,
        },
    )
    with pytest.raises(HTTPException) as exc:
        _prepare_register_request(req)
    assert exc.value.status_code == 400
    assert "未创建新邮箱" in str(exc.value.detail)
    assert "Outlook" not in str(exc.value.detail)

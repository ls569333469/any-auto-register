"""Shifter 代理管理：用量映射、错误状态、服务商切换与检测隔离。"""

from __future__ import annotations

import inspect
import logging
from pathlib import Path
from unittest import mock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlmodel import Session, select

from core.config_store import config_store
from core.db import ProxyModel, engine
from core.proxy_pool import ProxyPool, proxy_pool
from core import shifter
from api.proxies import router as proxies_router


OFFICIAL_USAGE_DATA = {
    "totals": {
        "quota_bytes": 25000000000,
        "used_bytes": 12300000000,
        "remaining_bytes": 12700000000,
        "overage_bytes": 0,
        "quota_gb": 25,
        "used_gb": 12.3,
        "remaining_gb": 12.7,
        "overage_gb": 0,
        "used_percent": 49.2,
    },
    "workspaces": [
        {"id": "qbz6", "name": "Personal", "role": "owner", "personal": True, "wallet_balance": 25.00},
        {"id": "7dLm", "name": "Acme Inc", "role": "viewer", "personal": False, "wallet_balance": 0},
    ],
    "memberships": [
        {
            "id": "aB3xY9",
            "plan": "Residential Proxies 25 GB",
            "service": "backconnect",
            "status": "Active",
            "metered": True,
            "quota_bytes": 25000000000,
            "used_bytes": 12300000000,
            "remaining_bytes": 12700000000,
            "overage_bytes": 0,
            "quota_gb": 25,
            "used_gb": 12.3,
            "remaining_gb": 12.7,
            "overage_gb": 0,
            "used_percent": 49.2,
            "resets_at": "2026-08-14T09:31:00+00:00",
            "overage_billed": True,
            "overage_rate_per_gb": 0.4,
            "wallet_balance": 25.00,
            "wallet_covers_gb": 62.5,
            "workspace": {"id": "qbz6", "name": "Personal", "role": "owner", "personal": True},
        },
        {
            "id": "kM7pQ2",
            "plan": "ISP Proxies 10 IPs",
            "service": "static-residential-proxies",
            "status": "Active",
            "metered": False,
            "quota_bytes": None,
            "used_bytes": None,
            "remaining_bytes": None,
            "overage_bytes": None,
            "quota_gb": None,
            "used_gb": None,
            "remaining_gb": None,
            "overage_gb": None,
            "used_percent": None,
            "resets_at": None,
            "overage_billed": False,
            "overage_rate_per_gb": None,
            "wallet_balance": 0,
            "wallet_covers_gb": None,
            "workspace": {"id": "7dLm", "name": "Acme Inc", "role": "viewer", "personal": False},
        },
    ],
}


@pytest.fixture
def client():
    app = FastAPI()
    app.include_router(proxies_router, prefix="/api")
    return TestClient(app)


@pytest.fixture(autouse=True)
def clean_shifter_state(monkeypatch):
    """测试只用临时库中的 Shifter 配置，不读取本机 .env / 环境变量里的凭据。"""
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


def _clear_proxies():
    with Session(engine) as session:
        for row in session.exec(select(ProxyModel)).all():
            session.delete(row)
        session.commit()


def _proxy_snapshot():
    with Session(engine) as session:
        rows = session.exec(select(ProxyModel)).all()
        return [
            (row.id, row.url, row.region, row.is_active, row.success_count, row.fail_count)
            for row in rows
        ]


def test_metered_false_is_not_displayed_as_zero():
    totals, memberships, has_valid = shifter.map_usage_data(OFFICIAL_USAGE_DATA)

    assert has_valid is True
    assert totals["quota_display"] == "25 GB"
    assert totals["used_display"] == "12.3 GB"
    assert totals["remaining_display"] == "12.7 GB"
    assert totals["used_percent_display"] == "49.2%"

    unmetered = next(item for item in memberships if item["id"] == "kM7pQ2")
    assert unmetered["metered"] is False
    assert unmetered["quota_display"] == "不按流量计量"
    assert unmetered["used_display"] == "不按流量计量"
    assert unmetered["remaining_display"] == "不按流量计量"
    assert unmetered["overage_display"] == "不按流量计量"
    assert unmetered["used_percent_display"] == "不按流量计量"
    assert "0 GB" not in unmetered["remaining_display"]
    assert unmetered["usable_for_dynamic_proxy"] is False
    assert unmetered["workspace_name"] == "Acme Inc"
    assert unmetered["workspace_role"] == "viewer"

    metered = next(item for item in memberships if item["id"] == "aB3xY9")
    assert metered["usable_for_dynamic_proxy"] is True
    assert metered["is_trial"] is False
    assert metered["resets_at"] == "2026-08-14T09:31:00+00:00"


def test_all_unmetered_plans_do_not_show_totals_as_zero():
    data = {
        "totals": {
            "quota_gb": 0,
            "used_gb": 0,
            "remaining_gb": 0,
            "overage_gb": 0,
            "used_percent": 0,
        },
        "memberships": [
            {
                "plan": "ISP Proxies 10 IPs",
                "service": "static-residential-proxies",
                "status": "Active",
                "metered": False,
                "quota_gb": None,
                "used_gb": None,
                "remaining_gb": None,
            }
        ],
    }
    totals, memberships, has_valid = shifter.map_usage_data(data)
    assert has_valid is False
    assert totals["remaining_display"] == "不按流量计量"
    assert memberships[0]["remaining_display"] == "不按流量计量"


def test_active_trial_is_marked_but_keeps_original_status():
    mapped = shifter.map_membership(
        {
            "plan": "Residential Proxies Trial",
            "service": "backconnect",
            "status": "Active Trial",
            "metered": True,
            "quota_gb": 1,
            "used_gb": 0.2,
            "remaining_gb": 0.8,
            "workspace": {"name": "Personal", "role": "owner"},
        }
    )
    assert mapped["is_trial"] is True
    assert mapped["status"] == "Active Trial"
    assert mapped["usable_for_dynamic_proxy"] is True


def test_missing_fields_stay_unknown():
    mapped = shifter.map_membership({"plan": "Mystery"})
    assert mapped["status"] is None
    assert mapped["quota_display"] == "未知"
    assert mapped["remaining_display"] == "未知"
    assert mapped["workspace_name"] is None


def test_redact_text_hides_token_in_query_and_does_not_rewrite_plain_errors():
    token = "super-secret-token-value"
    url = f"{shifter.USAGE_URL}?api_token={token}"
    redacted = shifter.redact_text(f"failed: {url}", token)
    assert token not in redacted
    assert "api_token=***" in redacted
    assert shifter.redact_text("HTTPSConnectionPool(host='shifter.io', port=443)") == (
        "HTTPSConnectionPool(host='shifter.io', port=443)"
    )


def test_usage_not_configured_does_not_call_network():
    with mock.patch("core.shifter._usage_request") as get:
        result = shifter.fetch_usage()
    get.assert_not_called()
    assert result["status"] == shifter.STATUS_NOT_CONFIGURED
    assert result["message"] == "未配置密钥"


@pytest.mark.parametrize(
    ("http_status", "expected"),
    [
        (401, shifter.STATUS_AUTH_FAILED),
        (403, shifter.STATUS_FORBIDDEN),
        (404, shifter.STATUS_NOT_FOUND),
        (429, shifter.STATUS_RATE_LIMITED),
    ],
)
def test_usage_http_errors_are_mapped(http_status, expected):
    config_store.set(shifter.KEY_API_TOKEN, "secret-token-aaaa")
    response = mock.Mock()
    response.status_code = http_status
    with mock.patch("core.shifter._usage_request", return_value=response) as get:
        result = shifter.fetch_usage()
    get.assert_called_once()
    args, kwargs = get.call_args
    assert args == ("secret-token-aaaa",)
    assert kwargs == {}
    assert result["status"] == expected
    assert result["message"] == shifter.STATUS_MESSAGES[expected]
    assert "secret-token-aaaa" not in str(result)


def test_usage_network_error_is_redacted(caplog):
    config_store.set(shifter.KEY_API_TOKEN, "secret-token-bbbb")
    with caplog.at_level(logging.WARNING, logger="core.shifter"):
        with mock.patch(
            "core.shifter._usage_request",
            side_effect=Exception("GET https://shifter.io/api/v1/user/usage?api_token=secret-token-bbbb failed"),
        ):
            result = shifter.fetch_usage()
    assert result["status"] == shifter.STATUS_ERROR
    assert "secret-token-bbbb" not in result["reason"]
    assert "secret-token-bbbb" not in result["message"]
    assert "secret-token-bbbb" not in caplog.text
    assert "api_token=***" in result["reason"]


def test_usage_ignores_capture_and_environment_proxies_without_disabling_tls(monkeypatch):
    import requests
    monkeypatch.setenv("HTTPS_PROXY", "http://127.0.0.1:9000")
    session = requests.Session()
    seen = []
    def send(request, **kwargs):
        seen.append((request, kwargs))
        response = requests.Response()
        response.status_code = 200
        response._content = b'{}'
        response.request = request
        return response
    monkeypatch.setattr(session, "send", send)
    monkeypatch.setattr(shifter.requests, "Session", lambda: session)
    with mock.patch("requests.utils.getproxies", return_value={"https": "http://127.0.0.1:9000"}):
        assert shifter._usage_request("test-token").status_code == 200
    request, options = seen[0]
    assert not session.trust_env
    assert options["proxies"] == {} and options["verify"] is True
    assert options["allow_redirects"] is False
    assert options["timeout"] == shifter.USAGE_TIMEOUT_SECONDS


def test_usage_success_and_no_valid_plan_status():
    config_store.set(shifter.KEY_API_TOKEN, "secret-token-cccc")
    ok_response = mock.Mock()
    ok_response.status_code = 200
    ok_response.json.return_value = {"error": None, "code": 200, "data": OFFICIAL_USAGE_DATA}
    with mock.patch("core.shifter._usage_request", return_value=ok_response):
        ok = shifter.fetch_usage()
    assert ok["status"] == shifter.STATUS_OK
    assert ok["totals"]["remaining_display"] == "12.7 GB"

    empty_response = mock.Mock()
    empty_response.status_code = 200
    empty_response.json.return_value = {"error": None, "code": 200, "data": {"totals": {}, "memberships": []}}
    with mock.patch("core.shifter._usage_request", return_value=empty_response):
        empty = shifter.fetch_usage()
    assert empty["status"] == shifter.STATUS_NO_VALID_PLAN
    assert empty["message"] == "无有效套餐"


def test_provider_switch_keeps_shifter_and_manual_configs_apart(client):
    _clear_proxies()
    with Session(engine) as session:
        session.add(ProxyModel(url="http://manual-pool.example:8000", region="US", is_active=True))
        session.commit()

    save = client.put(
        "/api/proxies/shifter/config",
        json={
            "api_token": "secret-token-dddd",
            "proxy_url": "http://user-name:proxy-pass@p.shifter.io:443",
        },
    )
    assert save.status_code == 200
    body = save.json()
    assert body["shifter"]["api_token_configured"] is True
    assert body["shifter"]["connection_configured"] is True
    assert "secret-token-dddd" not in str(body)
    assert "proxy-pass" not in str(body)
    assert "user-name" not in body["shifter"]["connection_redacted"]
    assert body["shifter"]["connection_redacted"] == "http://***:***@p.shifter.io:443"

    switched = client.put("/api/proxies/management/provider", json={"provider": "shifter"})
    assert switched.json()["provider"] == "shifter"

    # 切到 Shifter 后，手动代理列表接口必须仍返回原来的条目
    proxies = client.get("/api/proxies").json()
    assert [item["url"] for item in proxies] == ["http://manual-pool.example:8000"]
    assert proxies[0]["is_active"] is True

    back = client.put("/api/proxies/management/provider", json={"provider": "manual"})
    assert back.json()["provider"] == "manual"

    snapshot = client.get("/api/proxies/management").json()
    assert snapshot["provider"] == "manual"
    assert snapshot["shifter"]["api_token_configured"] is True
    assert snapshot["shifter"]["connection_configured"] is True
    assert snapshot["shifter"]["connection_redacted"] == "http://***:***@p.shifter.io:443"
    assert "secret-token-dddd" not in str(snapshot)

    proxies_again = client.get("/api/proxies").json()
    assert [item["url"] for item in proxies_again] == ["http://manual-pool.example:8000"]
    assert proxies_again[0]["is_active"] is True
    assert proxies_again[0]["region"] == "US"


def test_empty_config_update_keeps_existing_secrets(client):
    client.put(
        "/api/proxies/shifter/config",
        json={"api_token": "secret-token-eeee", "proxy_url": "http://u:p@p.shifter.io:443"},
    )
    again = client.put("/api/proxies/shifter/config", json={})
    assert again.json()["shifter"]["api_token_configured"] is True
    assert again.json()["shifter"]["connection_configured"] is True
    assert config_store.get(shifter.KEY_API_TOKEN) == "secret-token-eeee"


def test_clear_config_flags(client):
    client.put(
        "/api/proxies/shifter/config",
        json={"api_token": "secret-token-ffff", "proxy_url": "http://u:p@p.shifter.io:443"},
    )
    cleared = client.put(
        "/api/proxies/shifter/config",
        json={"clear_api_token": True, "clear_proxy_url": True},
    )
    assert cleared.json()["shifter"]["api_token_configured"] is False
    assert cleared.json()["shifter"]["connection_configured"] is False


def test_usage_api_not_configured(client):
    body = client.get("/api/proxies/shifter/usage").json()
    assert body["status"] == "not_configured"
    assert body["message"] == "未配置密钥"


def test_parse_ipinfo_reads_json_lite_country_code_without_inventing_ip():
    parsed = shifter._parse_ipinfo(
        {
            "city": "Chiyoda City",
            "country_code": "JP",
            "region": "Tokyo",
            "timezone": "Asia/Tokyo",
        }
    )
    assert parsed["country"] == "JP"
    assert parsed["country_name"] is None
    assert parsed["region"] == "Tokyo"
    assert parsed["city"] == "Chiyoda City"
    assert parsed["ip"] is None


def test_parse_ipinfo_reads_full_json_ip_and_country():
    parsed = shifter._parse_ipinfo(
        {
            "ip": "61.206.203.109",
            "country": "JP",
            "country_name": "Japan",
            "region": "Tokyo",
            "city": "Chiyoda City",
        }
    )
    assert parsed["country"] == "JP"
    assert parsed["country_name"] == "Japan"
    assert parsed["ip"] == "61.206.203.109"
    assert parsed["region"] == "Tokyo"
    assert parsed["city"] == "Chiyoda City"


def test_parse_ipinfo_prefers_country_code_over_country_name():
    parsed = shifter._parse_ipinfo(
        {"country_code": "US", "country": "United States", "country_name": "United States"}
    )
    assert parsed["country"] == "US"
    assert parsed["country_name"] == "United States"


def test_shifter_check_without_connection_does_not_call_network():
    with mock.patch("core.shifter._ipinfo_request") as request:
        result = shifter.check_connectivity()
    request.assert_not_called()
    assert result["status"] == shifter.STATUS_NOT_CONFIGURED
    assert result["ok"] is False
    assert result["direct_comparison"] is None


def test_shifter_check_failure_does_not_fallback_to_direct():
    _clear_proxies()
    config_store.set(shifter.KEY_PROXY_URL, "http://user-name:proxy-pass@p.shifter.io:443")
    before = _proxy_snapshot()
    calls = []

    def fake_request(*, proxies=None):
        calls.append({"proxies": proxies})
        if not proxies:
            response = mock.Mock()
            response.status_code = 200
            response.json.return_value = {
                "ip": "203.0.113.10",
                "country": "JP",
                "country_name": "Japan",
                "region": "Tokyo",
                "city": "Shibuya City",
            }
            return response
        raise ConnectionError(
            "Failed to connect via http://user-name:proxy-pass@p.shifter.io:443"
        )

    with mock.patch("core.shifter._ipinfo_request", side_effect=fake_request):
        result = shifter.check_connectivity()

    assert result["ok"] is False
    assert result["status"] == shifter.STATUS_ERROR
    assert result["country"] is None
    assert result["ip"] is None
    assert result["direct_comparison"] is None
    assert "203.0.113.10" not in str(result)
    assert "Shibuya" not in str(result)
    assert "proxy-pass" not in result["reason"]
    assert "user-name" not in result["reason"]
    assert calls and all(item["proxies"] for item in calls)
    assert _proxy_snapshot() == before


def test_shifter_check_success_uses_ipinfo_and_does_not_touch_pool(client):
    _clear_proxies()
    with Session(engine) as session:
        session.add(
            ProxyModel(
                url="http://manual-pool.example:8001",
                region="SG",
                is_active=False,
                success_count=2,
                fail_count=3,
            )
        )
        session.commit()
    before = _proxy_snapshot()

    client.put(
        "/api/proxies/shifter/config",
        json={"proxy_url": "http://user:pass@p.shifter.io:443"},
    )

    def fake_request(*, proxies=None):
        response = mock.Mock()
        response.status_code = 200
        if proxies:
            response.json.return_value = {
                "ip": "198.51.100.20",
                "country": "US",
                "country_name": "United States",
                "region": "California",
                "city": "Los Angeles",
            }
        else:
            response.json.return_value = {
                "ip": "203.0.113.10",
                "country": "JP",
                "country_name": "Japan",
                "region": "Tokyo",
                "city": "Shibuya City",
            }
        return response

    with mock.patch("core.shifter._ipinfo_request", side_effect=fake_request) as request:
        body = client.post("/api/proxies/shifter/check").json()

    assert request.call_count == 2
    assert request.call_args_list[0].kwargs["proxies"] == {
        "http": "http://user:pass@p.shifter.io:443",
        "https": "http://user:pass@p.shifter.io:443",
    }
    assert request.call_args_list[1].kwargs["proxies"] == {}
    assert body["ok"] is True
    assert body["ip"] == "198.51.100.20"
    assert body["country"] == "US"
    assert body["country_name"] == "United States"
    assert body["region"] == "California"
    assert body["exit_confirmed"] is True
    assert body["same_ip"] is False
    assert body["direct_comparison"]["ok"] is True
    assert body["direct_comparison"]["ip"] == "203.0.113.10"
    assert body["direct_comparison"]["country"] == "JP"
    assert body["direct_comparison"]["label"] == "直连对照"
    assert isinstance(body["elapsed_ms"], int)
    assert "pass" not in str(body)
    assert _proxy_snapshot() == before
    # 手动代理条目与启停保持原样
    with Session(engine) as session:
        row = session.exec(select(ProxyModel)).one()
        assert row.url == "http://manual-pool.example:8001"
        assert row.is_active is False
        assert row.success_count == 2
        assert row.fail_count == 3


def test_get_next_still_uses_only_manual_proxy_pool():
    _clear_proxies()
    config_store.set(shifter.KEY_PROXY_URL, "http://user:pass@p.shifter.io:443")
    config_store.set(shifter.KEY_PROVIDER, shifter.PROVIDER_SHIFTER)
    with Session(engine) as session:
        session.add(ProxyModel(url="http://manual-only.example:9000", is_active=True))
        session.commit()

    pool = ProxyPool()
    assert pool.get_next() == "http://manual-only.example:9000"
    assert proxy_pool.get_next() == "http://manual-only.example:9000"


def test_task_proxy_logic_does_not_import_or_reference_shifter():
    """后续研究路径仍不读取 Shifter：get_next、_resolve_proxy 与支付回退保持原样。"""
    import api.tasks as tasks_module

    tasks_source = Path("api/tasks.py").read_text(encoding="utf-8")
    pool_source = Path("core/proxy_pool.py").read_text(encoding="utf-8")
    resolve_source = inspect.getsource(tasks_module).split("def _run_account_batch_task")[1]
    resolve_source = resolve_source.split("def _resolve_proxy")[1].split("def ", 1)[0]
    assert "shifter" not in pool_source.lower()
    assert "shifter" not in resolve_source.lower()
    assert "prepare_register_exit" not in resolve_source
    assert "proxy_pool.get_next" in tasks_source
    assert "ProxyModel" in inspect.getsource(ProxyPool.get_next)
    payment_source = Path("platforms/chatgpt/payment_channels/direct/channel.py").read_text(encoding="utf-8")
    assert 'get_next("US")' in payment_source or "get_next('US')" in payment_source


def test_invalid_provider_is_rejected(client):
    response = client.put("/api/proxies/management/provider", json={"provider": "direct"})
    assert response.status_code == 400
    assert client.get("/api/proxies/management").json()["provider"] == "manual"


def test_shifter_check_same_ip_is_not_confirmed_exit():
    config_store.set(shifter.KEY_PROXY_URL, "http://user:pass@p.shifter.io:443")
    payload = {
        "ip": "203.0.113.10",
        "country": "JP",
        "country_name": "Japan",
        "region": "Tokyo",
        "city": "Shibuya City",
    }

    def fake_request(*, proxies=None):
        response = mock.Mock()
        response.status_code = 200
        response.json.return_value = dict(payload)
        return response

    with mock.patch("core.shifter._ipinfo_request", side_effect=fake_request) as request:
        result = shifter.check_connectivity()

    assert request.call_count == 2
    assert result["ok"] is True
    assert result["ip"] == "203.0.113.10"
    assert result["country"] == "JP"
    assert result["same_ip"] is True
    assert result["exit_confirmed"] is False
    assert result["direct_comparison"]["ip"] == "203.0.113.10"
    assert "可能是本机出口" in (result["warning"] or "")
    assert "不能确认为 Shifter 出口" in result["message"]


def test_json_probe_uses_official_json_endpoint(monkeypatch):
    seen = {}

    class FakeSession:
        def __init__(self):
            self.trust_env = True

        def get(self, url, proxies=None, timeout=None):
            seen["url"] = url
            seen["proxies"] = proxies
            seen["timeout"] = timeout
            seen["trust_env"] = self.trust_env
            response = mock.Mock()
            response.status_code = 200
            response.json.return_value = {
                "ip": "198.51.100.20",
                "country": "DE",
                "country_name": "Germany",
                "region": "Berlin",
                "city": "Berlin",
            }
            return response

        def close(self):
            return None

    monkeypatch.setattr(shifter.requests, "Session", FakeSession)
    response = shifter._ipinfo_request(proxies={"http": "http://proxy.example:443", "https": "http://proxy.example:443"})
    assert seen["url"] == "https://ip-info.com/json"
    assert seen["url"].endswith("/json")
    assert seen["trust_env"] is False
    assert seen["proxies"]["https"] == "http://proxy.example:443"
    assert shifter._parse_ipinfo(response.json())["country"] == "DE"
    assert shifter._parse_ipinfo(response.json())["ip"] == "198.51.100.20"


def test_exit_observation_uses_snapshot_without_direct_probe_or_persistence(monkeypatch):
    reply = mock.Mock(status_code=200)
    reply.json.return_value = {"ip": "192.0.2.123", "country": "JP"}
    with mock.patch.object(shifter, "_ipinfo_request", return_value=reply) as request, \
         mock.patch.object(shifter, "_direct_comparison") as direct, \
         mock.patch.object(shifter, "_save_json") as save:
        result = shifter.check_connectivity(persist=False, proxy_url="http://snapshot.test:8080", compare_direct=False)
    request.assert_called_once_with(proxies={"http": "http://snapshot.test:8080", "https": "http://snapshot.test:8080"})
    direct.assert_not_called()
    save.assert_not_called()
    assert result["ok"] is True and result["ip"] == "192.0.2.123"
    assert result["exit_confirmed"] is False and result["direct_comparison"] is None


def test_exit_observation_error_does_not_fall_back_to_direct():
    with mock.patch.object(shifter, "_ipinfo_request", side_effect=RuntimeError("offline")) as request, \
         mock.patch.object(shifter, "_direct_comparison") as direct:
        result = shifter.check_connectivity(persist=False, proxy_url="http://snapshot.test:8080", compare_direct=False)
    assert result["ok"] is False
    request.assert_called_once()
    direct.assert_not_called()

"""Tigon 传输单元测试。

旧的 requests / httpx_h2 传输已物理删除（它们在 register_completion 上稳定 403），
这里只覆盖现存的 Tigon 传输与校验逻辑，不访问设备。
"""
from __future__ import annotations

import pytest
import requests

from platforms.muse.app_transport import (
    APP_USER_AGENT,
    TIGON_DEFAULT_PORT,
    TRANSPORTS,
    TigonTransport,
    build_device_identity,
    create_transport,
    validate_transport,
)


def test_supported_transports_are_native_and_tigon():
    assert TRANSPORTS == {"native", "tigon"}
    for name in ("native", "tigon"):
        assert validate_transport(name) == name


@pytest.mark.parametrize("name", ["requests", "httpx_h2", "", None, 123, "tigon2"])
def test_removed_transports_are_rejected(name):
    with pytest.raises(ValueError):
        validate_transport(name)


def test_create_transport_builds_native_with_identity():
    identity = build_device_identity("abc-123")
    transport = create_transport("native", {}, identity=identity)
    assert transport.name == "native"
    assert transport.identity["X-FB-Device-ID"] == "abc-123"
    assert transport.identity["User-Agent"] == APP_USER_AGENT


def test_create_transport_builds_tigon():
    transport = create_transport("tigon", {})
    assert transport.name == "tigon"
    assert transport.port == TIGON_DEFAULT_PORT


def test_device_identity_is_self_consistent():
    identity = build_device_identity("dev-1")
    assert identity["X-FB-Device-ID"] == "dev-1"
    assert len(identity["X-ANDROID-ID"]) == 16
    assert all(c in "0123456789abcdef" for c in identity["X-ANDROID-ID"])
    # App 的 machine id 形状为 9+1+15，例如 iWYRa6HKG-Y0EaJgblPLx1Kf。
    machine = identity["X-FB-Integrity-Machine-Id"]
    assert len(machine) == 25 and machine[9] == "-"
    assert machine[:9].isalnum() and machine[10:].isalnum()
    assert identity["X-Meta-USDID"] == "" and identity["X-Meta-USDID-Missing"] == "1"
    with pytest.raises(ValueError):
        build_device_identity("")


def test_injected_session_seam_is_test_only():
    """只有显式传 session 才会走假会话，生产调用必然构造 Tigon。"""

    class _Fake:
        def post(self, url, **kwargs):
            return "posted"

        def get(self, url, **kwargs):
            return "got"

        def close(self):
            pass

    transport = create_transport("tigon", {}, session=_Fake())
    assert transport.name == "test_injected"
    assert transport.get("http://x") == "got"


def test_params_are_appended_to_url(monkeypatch):
    captured = {}

    def fake_call(path, payload, timeout):
        captured.update(payload)
        return {"result": "200|{}"}

    transport = TigonTransport({})
    monkeypatch.setattr(transport, "_call", fake_call)
    transport.get("https://hatch-api.meta.ai/hatch/activation_statuses",
                  params={"device_id": "abc"})
    assert captured["url"].endswith("?device_id=abc")


def test_params_merge_with_existing_query(monkeypatch):
    captured = {}

    def fake_call(path, payload, timeout):
        captured.update(payload)
        return {"result": "200|{}"}

    transport = TigonTransport({})
    monkeypatch.setattr(transport, "_call", fake_call)
    transport.get("https://hatch-api.meta.ai/hatch/x?env=1", params={"device_id": "abc"})
    assert captured["url"].endswith("?env=1&device_id=abc")


def test_negative_status_raises_connection_error(monkeypatch):
    monkeypatch.setattr(TigonTransport, "_call",
                        lambda self, path, payload, timeout: {"result": "-1|null"})
    transport = TigonTransport({})
    with pytest.raises(requests.ConnectionError):
        transport.get("https://hatch-api.meta.ai/hatch/x")


def test_malformed_result_raises_connection_error(monkeypatch):
    monkeypatch.setattr(TigonTransport, "_call",
                        lambda self, path, payload, timeout: {"result": "ERROR|boom"})
    transport = TigonTransport({})
    with pytest.raises(requests.ConnectionError):
        transport.post("https://hatch-api.meta.ai/hatch/x")


def test_unreachable_module_raises_connection_error(monkeypatch):
    def boom(self, path, payload, timeout):
        raise requests.ConnectionError("down")

    monkeypatch.setattr(TigonTransport, "_call", boom)
    transport = TigonTransport({})
    with pytest.raises(requests.ConnectionError):
        transport.get("https://hatch-api.meta.ai/hatch/x")


def test_response_exposes_json_and_body(monkeypatch):
    monkeypatch.setattr(TigonTransport, "_call",
                        lambda self, path, payload, timeout: {"result": '201|{"ok":true}'})
    transport = TigonTransport({})
    response = transport.post("https://hatch-api.meta.ai/hatch/auth/start", json={"a": 1})
    assert response.status_code == 201
    assert response.json() == {"ok": True}
    assert response.connection_evidence()["transport"] == "tigon_in_app"
    with response as entered:
        assert entered is response


def test_device_identity_is_cached(monkeypatch):
    calls = []

    def fake_call(path, payload, timeout):
        calls.append(path)
        return {"device_id": "abc-123", "user_agent": "Dalvik/2.1.0 test"}

    transport = TigonTransport({})
    monkeypatch.setattr(transport, "_call", fake_call)
    assert transport.device_identity() == "ABC-123"
    assert transport.device_identity() == "ABC-123"
    assert calls == ["/device"]
    assert transport.app_user_agent == "Dalvik/2.1.0 test"


def test_device_identity_requires_value(monkeypatch):
    monkeypatch.setattr(TigonTransport, "_call",
                        lambda self, path, payload, timeout: {"device_id": ""})
    transport = TigonTransport({})
    with pytest.raises(requests.ConnectionError):
        transport.device_identity()


def test_request_headers_recorded(monkeypatch):
    monkeypatch.setattr(TigonTransport, "_call",
                        lambda self, path, payload, timeout: {"result": "200|{}"})
    transport = TigonTransport({})
    transport.post("https://hatch-api.meta.ai/hatch/auth/start", headers={"X-API-Version": "1.0.0"})
    assert transport.last_request_headers == {"X-API-Version": "1.0.0"}

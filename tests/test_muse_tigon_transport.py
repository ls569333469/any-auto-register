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
    create_transport,
    validate_transport,
)


def test_only_tigon_is_supported():
    """只允许 tigon：设备身份必须由模块从 App 真实读取，本地伪造已移除。"""
    assert TRANSPORTS == {"tigon"}
    assert validate_transport("tigon") == "tigon"


def test_native_is_rejected():
    """native 已移除 —— 自行伪造设备头与设备真实值不一致，是可识别的异常信号。"""
    with pytest.raises(ValueError):
        validate_transport("native")


@pytest.mark.parametrize("name", ["requests", "httpx_h2", "", None, 123, "tigon2"])
def test_removed_transports_are_rejected(name):
    with pytest.raises(ValueError):
        validate_transport(name)


def test_create_transport_rejects_native():
    with pytest.raises(ValueError):
        create_transport("native", {})


def test_create_transport_builds_tigon():
    transport = create_transport("tigon", {})
    assert transport.name == "tigon"
    assert transport.port == TIGON_DEFAULT_PORT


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

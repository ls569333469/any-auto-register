"""验证诊断能区分代理连接、TLS与HTTP，不发送注册请求。"""
from types import SimpleNamespace

from platforms.muse.app_protocol import connection_evidence


def response(sock=None, version=11):
    return SimpleNamespace(raw=SimpleNamespace(version=version, _connection=SimpleNamespace(
        host="proxy.test", _tunnel_host="hatch-api.meta.ai", proxy=SimpleNamespace(host="proxy.test"),
        sock=sock)))


def test_negotiated_transport_is_observed_without_credentials():
    sock = SimpleNamespace(getpeername=lambda: ("192.0.2.1", 443), version=lambda: "TLSv1.3",
        selected_alpn_protocol=lambda: "h2", cipher=lambda: ("TLS_AES_128_GCM_SHA256", "TLSv1.3", 128))
    result = connection_evidence(response(sock, version=20))
    assert result["http_version"] == "HTTP/2"
    assert result["tls_version"] == "TLSv1.3"
    assert result["alpn"] == "h2"
    assert result["tls_cipher"] == "TLS_AES_128_GCM_SHA256"
    assert result["socket_peer"] == ["192.0.2.1", 443]
    assert "exit_ip" not in result


def test_tls_probe_failure_keeps_peer_and_other_observations():
    def unavailable():
        raise RuntimeError("socket API unavailable")
    sock = SimpleNamespace(getpeername=lambda: ("192.0.2.1", 443), version=unavailable,
        selected_alpn_protocol=lambda: None, cipher=lambda: None)
    result = connection_evidence(response(sock))
    assert result["tls_version_available"] is False
    assert result["http_version"] == "HTTP/1.1"
    assert result["socket_peer"] == ["192.0.2.1", 443]
    assert result["alpn"] is None
    assert result["tls_cipher"] is None


def test_released_socket_does_not_invent_tls_or_http():
    result = connection_evidence(response(None, version=None))
    assert result["http_version"] is None
    assert "tls_version" not in result
    assert "alpn" not in result
    assert connection_evidence(SimpleNamespace(raw=None)) == {"available": False, "http_version": None}

"""Public mailbox routing and ambiguous creation failures; no external requests."""
import pytest
import requests

from core.base_mailbox import MaliAPICreateError, MaliAPIMailbox, MaliAPIReadError, MailboxAccount
from core.task_runtime import NonRetryableRegisterError


@pytest.mark.parametrize("proxy", [None, "http://user:secret@proxy.example:8080"])
def test_explicit_route_does_not_inherit_system_proxy(monkeypatch, proxy):
    monkeypatch.setenv("HTTPS_PROXY", "http://unwanted.example:9000")
    monkeypatch.setenv("REQUESTS_CA_BUNDLE", "unwanted-ca.pem")
    observations = []

    def request(session, method, url, **kwargs):
        settings = session.merge_environment_settings(url, kwargs["proxies"] or {}, None, True, None)
        observations.append((session.trust_env, settings, kwargs))
        assert session.get_adapter(url).max_retries.total == 0
        response = requests.Response()
        response.status_code = 200
        response._content = b'{"data": {"address": "test@example.test"}}'
        return response

    monkeypatch.setattr(requests.Session, "request", request)
    mailbox = MaliAPIMailbox(api_key="private-key", proxy=proxy)
    assert mailbox.get_email().email == "test@example.test"
    assert len(observations) == 1
    trust_env, settings, kwargs = observations[0]
    assert trust_env is False
    assert settings["verify"] is True
    assert settings["proxies"] == (mailbox.proxy or {})
    assert kwargs["allow_redirects"] is False
    assert kwargs["timeout"] == 15


@pytest.mark.parametrize("error", [requests.ReadTimeout, requests.ConnectTimeout, requests.exceptions.SSLError, requests.exceptions.ProxyError])
def test_creation_network_failure_is_safe_and_never_retryable(monkeypatch, error):
    calls = []
    closed = []
    original_close = requests.Session.close

    def close(session):
        closed.append(True)
        original_close(session)

    def request(*args, **kwargs):
        calls.append(True)
        raise error("private-key http://user:secret@proxy.example:8080")

    monkeypatch.setattr(requests.Session, "request", request)
    monkeypatch.setattr(requests.Session, "close", close)
    mailbox = MaliAPIMailbox(api_key="private-key")
    with pytest.raises(MaliAPICreateError) as caught:
        mailbox.get_email()
    assert isinstance(caught.value, NonRetryableRegisterError)
    assert "尚未进入目标平台注册" in str(caught.value)
    assert "未自动重试" in str(caught.value)
    assert "private-key" not in str(caught.value)
    assert "secret" not in str(caught.value)
    assert mailbox._email is None
    assert len(calls) == len(closed) == 1


def test_message_failure_preserves_strict_baseline(monkeypatch):
    def request(*args, **kwargs):
        raise requests.ReadTimeout("private-key")

    monkeypatch.setattr(requests.Session, "request", request)
    mailbox = MaliAPIMailbox(api_key="private-key")
    with pytest.raises(MaliAPIReadError, match="ReadTimeout"):
        mailbox.get_registration_message_ids(MailboxAccount("test@example.test"))


def test_message_list_still_parses(monkeypatch):
    def request(*args, **kwargs):
        response = requests.Response()
        response.status_code = 200
        response._content = b'{"data": {"messages": [{"id": "before-1"}]}}'
        return response

    monkeypatch.setattr(requests.Session, "request", request)
    mailbox = MaliAPIMailbox(api_key="private-key")
    assert mailbox.get_registration_message_ids(MailboxAccount("test@example.test")) == {"before-1"}


@pytest.mark.parametrize("path,method,error", [
    ("/accounts", "POST", NonRetryableRegisterError),
    ("/messages", "GET", MaliAPIReadError),
])
def test_redirect_does_not_forward_credentials(monkeypatch, path, method, error):
    def request(*args, **kwargs):
        response = requests.Response()
        response.status_code = 307
        response.headers["Location"] = "https://untrusted.example"
        return response

    monkeypatch.setattr(requests.Session, "request", request)
    with pytest.raises(error, match="307"):
        MaliAPIMailbox(api_key="private-key")._request(method, path)

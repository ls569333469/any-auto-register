"""Tests for the Muse attestation provider client."""

from __future__ import annotations

import pytest

from platforms.muse.attestation_client import (
    DEFAULT_ATTEST_APP_ID,
    NONCE_PREFIX,
    AttestationClient,
    AttestationError,
    Challenge,
    build_attestation,
    new_challenge,
)


class _FakeResponse:
    def __init__(self, status_code=200, payload=None, *, raise_on_json=False):
        self.status_code = status_code
        self._payload = payload
        self._raise_on_json = raise_on_json

    def json(self):
        if self._raise_on_json:
            raise ValueError("bad json")
        return self._payload


class _FakeSession:
    def __init__(self, *, post_response=None, get_response=None, post_raises=None):
        self.post_response = post_response
        self.get_response = get_response
        self.post_raises = post_raises
        self.calls = []

    def post(self, url, json=None, timeout=None):
        self.calls.append(("post", url, json))
        if self.post_raises is not None:
            raise self.post_raises
        return self.post_response

    def get(self, url, timeout=None):
        self.calls.append(("get", url, None))
        return self.get_response


def _evidence():
    return "-----BEGIN CERTIFICATE-----\nMIIB\n-----END CERTIFICATE-----\n"


def test_new_challenge_format():
    challenge = new_challenge(now=1796298000)
    assert isinstance(challenge, Challenge)
    parts = challenge.value.split(".")
    assert len(parts) == 3
    assert parts[0] == "1796298000"
    assert parts[1] == challenge.request_id
    assert len(parts[1]) == 36
    assert parts[2].startswith(NONCE_PREFIX)
    assert challenge.key_alias.startswith("muse-")
    assert challenge.request_id in challenge.key_alias


def test_new_challenge_is_unique():
    a = new_challenge(now=1)
    b = new_challenge(now=1)
    assert a.value != b.value
    assert a.request_id != b.request_id


def test_generate_success():
    session = _FakeSession(post_response=_FakeResponse(200, {
        "evidence": _evidence(), "proof": "MEUCIQ", "request_id": "rid", "error": None,
    }))
    client = AttestationClient("http://127.0.0.1:18080", session=session)
    evidence, proof, request_id = client.generate(
        challenge="1.rid.nonce", key_alias="alias", message="msg")
    assert evidence == _evidence()
    assert proof == "MEUCIQ"
    assert request_id == "rid"
    call = session.calls[0]
    assert call[0] == "post"
    assert call[1] == "http://127.0.0.1:18080/attest"
    # attest_app_id 让证书扩展记录 App 的包名，服务端据此判断调用方身份。
    assert call[2] == {"challenge": "1.rid.nonce", "key_alias": "alias",
                       "message": "msg", "attest_app_id": DEFAULT_ATTEST_APP_ID}


def test_generate_empty_argument_rejected():
    client = AttestationClient("http://x", session=_FakeSession())
    with pytest.raises(AttestationError):
        client.generate(challenge="", key_alias="a", message="m")
    with pytest.raises(AttestationError):
        client.generate(challenge="c", key_alias=" ", message="m")
    with pytest.raises(AttestationError):
        client.generate(challenge="c", key_alias="a", message="")


def test_generate_unreachable():
    session = _FakeSession(post_raises=ConnectionError("boom"))
    client = AttestationClient("http://x", session=session)
    with pytest.raises(AttestationError) as exc:
        client.generate(challenge="c", key_alias="a", message="m")
    assert str(exc.value) == "attestation_unreachable"


def test_generate_http_error():
    session = _FakeSession(post_response=_FakeResponse(500, {}))
    client = AttestationClient("http://x", session=session)
    with pytest.raises(AttestationError) as exc:
        client.generate(challenge="c", key_alias="a", message="m")
    assert str(exc.value) == "attestation_http_error"


def test_generate_invalid_json():
    session = _FakeSession(post_response=_FakeResponse(200, None, raise_on_json=True))
    client = AttestationClient("http://x", session=session)
    with pytest.raises(AttestationError) as exc:
        client.generate(challenge="c", key_alias="a", message="m")
    assert str(exc.value) == "attestation_invalid_json"


def test_generate_provider_error():
    session = _FakeSession(post_response=_FakeResponse(200, {
        "evidence": None, "proof": None, "request_id": None,
        "error": "chain_empty",
    }))
    client = AttestationClient("http://x", session=session)
    with pytest.raises(AttestationError) as exc:
        client.generate(challenge="c", key_alias="a", message="m")
    assert str(exc.value) == "attestation_provider_error"
    assert exc.value.detail == "chain_empty"


def test_generate_missing_evidence():
    session = _FakeSession(post_response=_FakeResponse(200, {"proof": "p"}))
    client = AttestationClient("http://x", session=session)
    with pytest.raises(AttestationError) as exc:
        client.generate(challenge="c", key_alias="a", message="m")
    assert str(exc.value) == "attestation_evidence_invalid"


def test_generate_missing_proof():
    session = _FakeSession(post_response=_FakeResponse(200, {"evidence": _evidence()}))
    client = AttestationClient("http://x", session=session)
    with pytest.raises(AttestationError) as exc:
        client.generate(challenge="c", key_alias="a", message="m")
    assert str(exc.value) == "attestation_proof_invalid"


def test_health_ok():
    session = _FakeSession(get_response=_FakeResponse(200, {"ok": True}))
    client = AttestationClient("http://x", session=session)
    assert client.health() is True


def test_health_unreachable():
    session = _FakeSession(get_response=_FakeResponse(503, {}))
    client = AttestationClient("http://x", session=session)
    assert client.health() is False


def test_build_attestation_uses_challenge_request_id():
    captured = {}

    class _Client:
        def generate(self, *, challenge, key_alias, message):
            captured["challenge"] = challenge
            captured["key_alias"] = key_alias
            captured["message"] = message
            # 真实服务从 challenge 里提取 request_id，所以回传值必然一致
            return _evidence(), "MEUCIQ", challenge.split(".")[1]

    challenge = new_challenge(now=1796298000)
    result = build_attestation(_Client(), challenge, "handle")
    assert result["evidence"] == _evidence()
    assert result["proof"] == "MEUCIQ"
    assert result["request_id"] == challenge.request_id
    assert captured["challenge"] == challenge.value
    assert captured["message"] == "handle"


def test_build_attestation_rejects_mismatched_request_id():
    class _Client:
        def generate(self, *, challenge, key_alias, message):
            return _evidence(), "MEUCIQ", "different-id"

    challenge = new_challenge(now=1)
    with pytest.raises(AttestationError) as exc:
        build_attestation(_Client(), challenge, "handle")
    assert str(exc.value) == "attestation_request_id_mismatch"


def test_client_rejects_empty_base_url():
    with pytest.raises(ValueError):
        AttestationClient("")
    with pytest.raises(ValueError):
        AttestationClient("   ")


def test_client_strips_trailing_slash():
    client = AttestationClient("http://127.0.0.1:18080/")
    assert client.base_url == "http://127.0.0.1:18080"

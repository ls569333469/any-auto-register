"""Muse attestation provider client.

The Python protocol cannot build a KeyStore attestation itself, so a small service
running on the Android instance generates it. This module owns everything the
protocol layer needs: challenge construction, the HTTP call, and shape validation.

Contract (see docs/18-MUSE-ATTESTATION-ARCHITECTURE.md):

    POST {base_url}/attest
      {"challenge": "<ts>.<uuid>.<nonce>", "key_alias": "<random>", "message": "<completion_handle>"}
    -> {"evidence": "<3-level PEM>", "proof": "<base64url ECDSA>",
        "request_id": "<uuid>", "error": null}
"""

from __future__ import annotations

import secrets
import time
import uuid
from dataclasses import dataclass

import requests

DEFAULT_BASE_URL = "http://127.0.0.1:18080"
DEFAULT_TIMEOUT = (5, 30)
NONCE_PREFIX = "Q8LeGA"
# App 的证书扩展里记录的是这个包名；服务端可能校验调用方身份。
DEFAULT_ATTEST_APP_ID = "com.facebook.aura"


class AttestationError(Exception):
    """Raised when the provider cannot produce a usable attestation.

    Callers must treat this as non-retryable: register_completion is submitted at
    most once, so a failed attestation ends the attempt instead of re-running it.
    """

    def __init__(self, message: str, *, detail: str = ""):
        super().__init__(message)
        self.detail = detail


@dataclass(frozen=True)
class Challenge:
    value: str
    request_id: str
    key_alias: str


def new_challenge(*, now: int | None = None) -> Challenge:
    """Build the client-side challenge triple the attestor expects.

    Format matches what the app sends: ``<unix_ts>.<uuid>.<nonce>`` where the
    nonce carries the fixed ``Q8LeGA`` prefix observed in every captured sample.
    """
    timestamp = int(time.time()) if now is None else int(now)
    request_id = str(uuid.uuid4())
    nonce = NONCE_PREFIX + secrets.token_urlsafe(24)[:26]
    value = f"{timestamp}.{request_id}.{nonce}"
    return Challenge(value=value, request_id=request_id, key_alias=f"muse-{request_id}")


def build_attestation(client: AttestationClient, challenge: Challenge, message: str) -> dict:
    """Return the ``attestation`` object to embed in the completion payload."""
    evidence, proof, request_id = client.generate(
        challenge=challenge.value,
        key_alias=challenge.key_alias,
        message=message,
    )
    if request_id and request_id != challenge.request_id:
        raise AttestationError(
            "attestation_request_id_mismatch",
            detail=f"expected {challenge.request_id}, got {request_id}",
        )
    return {"evidence": evidence, "proof": proof, "request_id": challenge.request_id}


class AttestationClient:
    def __init__(self, base_url: str = DEFAULT_BASE_URL, *, session=None,
                 timeout=DEFAULT_TIMEOUT, attest_app_id: str = DEFAULT_ATTEST_APP_ID):
        if not isinstance(base_url, str) or not base_url.strip():
            raise ValueError("attestation base_url is required")
        self.base_url = base_url.rstrip("/")
        self.session = session or requests.Session()
        self.timeout = timeout
        self.attest_app_id = attest_app_id or ""

    def health(self) -> bool:
        try:
            response = self.session.get(self.base_url + "/health", timeout=(3, 10))
        except Exception:  # noqa: BLE001 - 任何连接异常都等价于「不可用」
            return False
        if response.status_code != 200:
            return False
        try:
            return bool(response.json().get("ok"))
        except ValueError:
            return False

    def generate(self, *, challenge: str, key_alias: str, message: str) -> tuple[str, str, str]:
        """Call the provider and return ``(evidence, proof, request_id)``.

        Raises AttestationError for every failure mode; the caller must not retry
        the surrounding register_completion request.
        """
        for name, value in (("challenge", challenge), ("key_alias", key_alias),
                            ("message", message)):
            if not isinstance(value, str) or not value.strip():
                raise AttestationError(f"attestation_{name}_empty")

        payload = {"challenge": challenge, "key_alias": key_alias, "message": message}
        if self.attest_app_id:
            payload["attest_app_id"] = self.attest_app_id
        try:
            response = self.session.post(self.base_url + "/attest", json=payload,
                                         timeout=self.timeout)
        except Exception as exc:  # noqa: BLE001
            raise AttestationError("attestation_unreachable",
                                   detail=type(exc).__name__) from None

        if response.status_code != 200:
            raise AttestationError("attestation_http_error",
                                   detail=str(response.status_code))

        try:
            data = response.json()
        except ValueError:
            raise AttestationError("attestation_invalid_json") from None
        if not isinstance(data, dict):
            raise AttestationError("attestation_invalid_shape")

        error = data.get("error")
        if error:
            raise AttestationError("attestation_provider_error", detail=str(error)[:200])

        evidence = data.get("evidence")
        proof = data.get("proof")
        if not isinstance(evidence, str) or "BEGIN CERTIFICATE" not in evidence:
            raise AttestationError("attestation_evidence_invalid")
        if not isinstance(proof, str) or not proof.strip():
            raise AttestationError("attestation_proof_invalid")

        request_id = data.get("request_id")
        return evidence, proof, request_id if isinstance(request_id, str) else ""

"""纯 Python 生成 Android Key Attestation（无需任何安卓设备）。

原理见 attest_assets/README.md：Android「软件证明」的中间 CA 私钥是 AOSP 公开
编译进系统库的固定密钥，因此可以在任意机器上为任意 challenge 生成一条能验证到
Google Software Attestation Root 的证书链。

与真实 App 的一致性
-------------------
- 只替换两处：`challenge`（**优先采用服务端 attestation_request 下发的值**）与叶子密钥。
- `attestationVersion` / `securityLevel=Software` / `keymasterVersion` /
  `attestationApplicationId`（含 App 签名摘要）等字段直接沿用真实证据模板。
- 叶子为 EC P-256，`proof` 用叶子私钥 ECDSA-SHA256 签名，与服务端验签方式一致。
"""
from __future__ import annotations

import base64
import datetime as dt
import secrets
from pathlib import Path

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID

ASSET_DIR = Path(__file__).resolve().parent / "attest_assets"
ATTESTATION_OID = x509.ObjectIdentifier("1.3.6.1.4.1.11129.2.1.17")

_KEY_USAGE = x509.KeyUsage(
    digital_signature=True, content_commitment=False, key_encipherment=False,
    data_encipherment=False, key_agreement=False, key_cert_sign=False,
    crl_sign=False, encipher_only=False, decipher_only=False,
)


class AttestationAssetError(RuntimeError):
    """资产缺失或被替换时抛出，表示无法生成可信证据。"""


def _tlv(tag: int, value: bytes) -> bytes:
    length = len(value)
    if length < 0x80:
        return bytes([tag, length]) + value
    if length < 0x100:
        return bytes([tag, 0x81, length]) + value
    if length < 0x10000:
        return bytes([tag, 0x82, (length >> 8) & 0xFF, length & 0xFF]) + value
    raise ValueError("DER 长度超出支持范围")


def _read_tlv(data: bytes, offset: int):
    tag = data[offset]
    first = data[offset + 1]
    if first & 0x80 == 0:
        return tag, 2, first
    count = first & 0x7F
    return tag, 2 + count, int.from_bytes(data[offset + 2:offset + 2 + count], "big")


def split_layout(template: bytes):
    """返回模板里各段的字节区间，供重建时原样拼接。"""
    if template[0] != 0x30:
        raise ValueError("KeyDescription 模板不是 SEQUENCE")
    _, hdr, _ = _read_tlv(template, 0)
    pos = hdr
    challenge_at = None
    # version, securityLevel, keymasterVersion, keymasterSecurityLevel, challenge
    for _ in range(5):
        tag, h, length = _read_tlv(template, pos)
        if tag == 0x04 and challenge_at is None and length >= 8:
            challenge_at = pos
        pos += h + length
    if challenge_at is None:
        raise ValueError("模板缺少 challenge 字段")
    challenge_tlv_len = _read_tlv(template, challenge_at)[1] + _read_tlv(template, challenge_at)[2]
    # uniqueId
    tag, h, length = _read_tlv(template, pos)
    pos += h + length
    # softwareEnforced
    tag, h, length = _read_tlv(template, pos)
    sw = (pos, h + length)
    pos += h + length
    # teeEnforced
    tag, h, length = _read_tlv(template, pos)
    tee = (pos, h + length)
    return challenge_at, challenge_tlv_len, sw, tee


def build_key_description(template: bytes, challenge: str) -> bytes:
    """重建 KeyDescription，仅替换 challenge。"""
    challenge_at, challenge_len, sw, tee = split_layout(template)
    head = template[:challenge_at]
    tail = template[challenge_at + challenge_len:sw[0]]  # uniqueId
    body = (
        head
        + _tlv(0x04, challenge.encode("utf-8"))
        + tail
        + template[sw[0]:sw[0] + sw[1]]
        + template[tee[0]:tee[0] + tee[1]]
    )
    return _tlv(0x30, body)



def build_key_description_enhanced(template: bytes, challenge: str,
                                   enhance: bool = True) -> bytes:
    """在原模板基础上补全真实设备属性（rootOfTrust / osVersion / 设备 ID 等）。

    enhance=False 时与旧行为完全一致（便于回滚与对照）。
    """
    challenge_at, challenge_len, sw, tee = split_layout(template)
    head = template[:challenge_at]
    tail = template[challenge_at + challenge_len:sw[0]]
    if not enhance:
        body = (head + _tlv(0x04, challenge.encode("utf-8")) + tail
                + template[sw[0]:sw[0] + sw[1]]
                + template[tee[0]:tee[0] + tee[1]])
        return _tlv(0x30, body)
    try:
        from platforms.muse.attestation_enhance import (
            build_software_enforced, build_tee_enforced,
        )

        new_sw = build_software_enforced()
        new_tee = build_tee_enforced()
    except Exception:  # noqa: BLE001
        new_sw = template[sw[0]:sw[0] + sw[1]]
        new_tee = template[tee[0]:tee[0] + tee[1]]
    body = (head + _tlv(0x04, challenge.encode("utf-8")) + tail + new_sw + new_tee)
    return _tlv(0x30, body)

def load_assets(asset_dir: Path | None = None):
    """读取并自检资产：中间证书必须由根签发，私钥必须与中间证书公钥一致。"""
    base = Path(asset_dir) if asset_dir is not None else ASSET_DIR
    files = ("intermediate.pem", "root.pem", "intermediate.key.pem", "keydesc_template.der")
    for name in files:
        if not (base / name).is_file():
            raise AttestationAssetError(f"缺少资产：{name}")
    intermediate = x509.load_pem_x509_certificate((base / "intermediate.pem").read_bytes())
    root = x509.load_pem_x509_certificate((base / "root.pem").read_bytes())
    key = serialization.load_pem_private_key(
        (base / "intermediate.key.pem").read_bytes(), password=None)
    template = (base / "keydesc_template.der").read_bytes()

    if key.public_key().public_numbers() != intermediate.public_key().public_numbers():
        raise AttestationAssetError("中间私钥与中间证书公钥不匹配")
    try:
        root.public_key().verify(intermediate.signature,
                                 intermediate.tbs_certificate_bytes,
                                 ec.ECDSA(hashes.SHA256()))
    except Exception as exc:
        raise AttestationAssetError("中间证书未由根证书签发") from exc
    return intermediate, root, key, template


def build(challenge: str, message: str, asset_dir: Path | None = None) -> dict:
    """生成 evidence 与 proof。"""
    if not isinstance(challenge, str) or not challenge.strip():
        raise ValueError("challenge 不能为空")
    if not isinstance(message, str) or not message:
        raise ValueError("message 不能为空")
    intermediate, root, intermediate_key, template = load_assets(asset_dir)
    import os as _os

    # 默认补全真实设备属性（rootOfTrust/osVersion/设备ID）；
    # MUSE_ATTEST_ENHANCE=0 可回滚到旧的最简模板做对照。
    enhance = str(_os.environ.get("MUSE_ATTEST_ENHANCE", "1")).strip().lower() not in (
        "0", "false", "no", "off")

    leaf_key = ec.generate_private_key(ec.SECP256R1())
    now = dt.datetime.now(dt.UTC)
    subject = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "Android Keystore Key")])

    cert = (
        x509.CertificateBuilder()
        .subject_name(subject)
        .issuer_name(intermediate.subject)
        .public_key(leaf_key.public_key())
        .serial_number(secrets.randbits(64) | 1)
        .not_valid_before(now - dt.timedelta(minutes=5))
        .not_valid_after(now + dt.timedelta(days=365))
        .add_extension(_KEY_USAGE, critical=True)
        .add_extension(
            x509.UnrecognizedExtension(
                ATTESTATION_OID,
                build_key_description_enhanced(template, challenge, enhance=enhance)),
            critical=False)
        .sign(intermediate_key, hashes.SHA256())
    )

    def pem(cert_obj):
        return cert_obj.public_bytes(serialization.Encoding.PEM).decode()

    evidence = pem(cert) + pem(intermediate) + pem(root)
    proof = leaf_key.sign(message.encode("utf-8"), ec.ECDSA(hashes.SHA256()))
    proof_b64 = base64.urlsafe_b64encode(proof).decode().rstrip("=")
    return {"evidence": evidence, "proof": proof_b64}

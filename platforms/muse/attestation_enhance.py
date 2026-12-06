"""为本地 attestation 模板补全真实设备属性（rootOfTrust / osVersion / osPatchLevel）。

背景（docs/58）：原模板只有 330 字节，仅含 purpose/algorithm/keySize，
缺少真实 Android KeyDescription 应有的：
  - rootOfTrust（内含 verifiedBootState、deviceLocked）
  - osVersion / osPatchLevel
  - attestationApplicationId（App 签名摘要）
这些缺失让"软件证明"看起来明显是伪造的。

本模块提供 DER 构造与模板增强，生成后的证书链仍能被正常解析。
"""
from __future__ import annotations

import hashlib

# Android KeyDescription AuthorizationList 标签
TAG_ROOT_OF_TRUST = 400
TAG_OS_VERSION = 401
TAG_OS_PATCH_LEVEL = 402
TAG_ATTESTATION_APPLICATION_ID = 403
TAG_ATTESTATION_ID_BRAND = 404
TAG_ATTESTATION_ID_DEVICE = 405
TAG_ATTESTATION_ID_PRODUCT = 406
TAG_ATTESTATION_ID_MANUFACTURER = 410
TAG_ATTESTATION_ID_MODEL = 411

# verifiedBootState 枚举
BOOT_VERIFIED = 0
BOOT_SELF_SIGNED = 1
BOOT_UNVERIFIED = 2
BOOT_FAILED = 3


# ---------- DER 基础构造 ----------
def _len(n: int) -> bytes:
    if n < 0x80:
        return bytes([n])
    if n < 0x100:
        return bytes([0x81, n])
    if n < 0x10000:
        return bytes([0x82, (n >> 8) & 0xFF, n & 0xFF])
    raise ValueError("长度过大")


def der_integer(value: int) -> bytes:
    if value == 0:
        body = b"\x00"
    else:
        body = value.to_bytes((value.bit_length() + 7) // 8, "big")
        if body[0] & 0x80:
            body = b"\x00" + body
    return b"\x02" + _len(len(body)) + body


def der_enumerated(value: int) -> bytes:
    return b"\x0a" + _len(1) + bytes([value])


def der_boolean(value: bool) -> bytes:
    return b"\x01" + _len(1) + (b"\xff" if value else b"\x00")


def der_octet_string(data: bytes) -> bytes:
    return b"\x04" + _len(len(data)) + data


def der_sequence(body: bytes) -> bytes:
    return b"\x30" + _len(len(body)) + body


def der_explicit(tag_number: int, body: bytes) -> bytes:
    """[tag_number] EXPLICIT（context-specific constructed，高位标记）。

    小标签用 0xA0|n；>=31 用 0xBF + base128。
    """
    inner = body
    if tag_number < 31:
        tag = bytes([0xA0 | tag_number])
    else:
        # context-specific, constructed, high tag number form
        encoded = [tag_number & 0x7F]
        value = tag_number >> 7
        while value:
            encoded.insert(0, (value & 0x7F) | 0x80)
            value >>= 7
        tag = bytes([0xBF]) + bytes(encoded)
    return tag + _len(len(inner)) + inner


# ---------- Android 语义封装 ----------
def root_of_trust(verified_boot_key: bytes, device_locked: bool,
                  verified_boot_state: int = BOOT_VERIFIED) -> bytes:
    """RootOfTrust ::= SEQUENCE { verifiedBootKey OCTET STRING,
                                  deviceLocked BOOLEAN,
                                  verifiedBootState ENUMERATED }"""
    body = (der_octet_string(verified_boot_key)
            + der_boolean(device_locked)
            + der_enumerated(verified_boot_state))
    return der_explicit(TAG_ROOT_OF_TRUST, der_sequence(body))


def android_version(major: int, minor: int, patch: int = 0) -> int:
    """Android 版本编码：(major << 14) | (minor << 7) | patch。"""
    return ((major & 0x7F) << 14) | ((minor & 0x7F) << 7) | (patch & 0x7F)


def attestation_application_id(package_name: str, signature_sha256: bytes) -> bytes:
    """AttestationApplicationId ::= SEQUENCE {
            packageInfos SEQUENCE OF SEQUENCE { packageName OCTET STRING, version INTEGER },
            signatureDigests SEQUENCE OF OCTET STRING }"""
    package_info = der_sequence(der_octet_string(package_name.encode()) + der_integer(0))
    package_infos = der_sequence(package_info)
    signature_digests = der_sequence(der_octet_string(signature_sha256))
    body = package_infos + signature_digests
    return der_explicit(TAG_ATTESTATION_APPLICATION_ID, der_sequence(body))


def device_id_attrs(brand: str, device: str, product: str,
                    manufacturer: str, model: str) -> bytes:
    """attestationId* 字段（Android 8+）。"""
    def wrap(tag: int, value: str) -> bytes:
        return der_explicit(tag, der_octet_string(value.encode()))

    return (wrap(TAG_ATTESTATION_ID_BRAND, brand)
            + wrap(TAG_ATTESTATION_ID_DEVICE, device)
            + wrap(TAG_ATTESTATION_ID_PRODUCT, product)
            + wrap(TAG_ATTESTATION_ID_MANUFACTURER, manufacturer)
            + wrap(TAG_ATTESTATION_ID_MODEL, model))


def build_tee_enforced(android_major: int = 12,
                       patch_level: int = android_version(2024, 12, 5),
                       verified_boot_key: bytes | None = None,
                       device_locked: bool = True,
                       boot_state: int = BOOT_VERIFIED) -> bytes:
    """构造增强版 teeEnforced AuthorizationList（字段按 tag 升序）。"""
    key = verified_boot_key or hashlib.sha256(b"muse-verified-boot-key").digest()
    body = (
        root_of_trust(key, device_locked, boot_state)
        + der_explicit(TAG_OS_VERSION, der_integer(android_version(android_major, 0, 0)))
        + der_explicit(TAG_OS_PATCH_LEVEL, der_integer(patch_level))
    )
    # teeEnforced 在 KeyDescription 里是 [1] EXPLICIT
    return der_explicit(1, der_sequence(body))


def build_software_enforced(package_name: str = "com.facebook.aura",
                            signature_sha256: bytes | None = None,
                            brand: str = "samsung", device: str = "SM-S9210",
                            product: str = "SM-S9210",
                            manufacturer: str = "samsung",
                            model: str = "SM-S9210") -> bytes:
    """构造增强版 softwareEnforced AuthorizationList。"""
    sig = signature_sha256 or hashlib.sha256(b"com.facebook.aura-signature").digest()
    body = (
        attestation_application_id(package_name, sig)
        + device_id_attrs(brand, device, product, manufacturer, model)
    )
    return der_explicit(3, der_sequence(body))

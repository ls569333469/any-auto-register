"""dump 增强后 KeyDescription 的完整 TLV 结构，确认 softwareEnforced / teeEnforced 都在。"""
import re
import sys
from pathlib import Path

PROJECT = Path(r"D:/Axiangmu/Snow Auto Register")
sys.path.insert(0, str(PROJECT))

from platforms.muse.attestation_local import build  # noqa: E402


def walk(data: bytes, depth: int = 0, limit: int = 40) -> int:
    """粗略遍历 TLV，打印 context-specific 标签。"""
    pos = 0
    count = 0
    while pos < len(data) and count < limit:
        tag = data[pos]
        pos += 1
        if pos >= len(data):
            break
        first = data[pos]
        if first & 0x80:
            n = first & 0x7F
            length = int.from_bytes(data[pos + 1:pos + 1 + n], "big")
            pos += 1 + n
        else:
            length = first
            pos += 1
        body = data[pos:pos + length]
        label = ""
        if tag in (0xA1,):
            label = " ← teeEnforced [1]"
        elif tag in (0xA3,):
            label = " ← softwareEnforced [3]"
        elif tag == 0xBF:
            label = " ← high-tag (rootOfTrust 等)"
        elif tag == 0x04:
            try:
                text = body.decode("utf-8")
                if text.isprintable():
                    label = f' 内容="{text[:32]}"'
            except Exception:  # noqa: BLE001
                pass
        if label:
            print(f"{'  ' * depth}tag=0x{tag:02x} len={length}{label}")
        pos += length
        count += 1
    return pos


def main() -> int:
    built = build("probe-challenge-xyz123", "probe-handle")
    from cryptography import x509

    blocks = re.findall(r"-----BEGIN CERTIFICATE-----(.*?)-----END CERTIFICATE-----",
                        built["evidence"], re.S)
    pem = ("-----BEGIN CERTIFICATE-----" + blocks[0] + "-----END CERTIFICATE-----").encode()
    cert = x509.load_pem_x509_certificate(pem)
    der = b""
    for ext in cert.extensions:
        if "11129.2.1.17" in str(ext.oid):
            der = getattr(ext.value, "value", b"")
    print(f"KeyDescription {len(der)} 字节\n")
    print("顶层结构：")
    walk(der, 1)
    print(f"\n完整 hex（前 200 字节）：\n{der[:200].hex()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

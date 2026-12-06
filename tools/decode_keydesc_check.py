"""解码 evidence 后检查增强字段是否真的写进了 KeyDescription。"""
import base64
import re
import sys
from pathlib import Path

PROJECT = Path(r"D:/Axiangmu/Snow Auto Register")
sys.path.insert(0, str(PROJECT))

from platforms.muse.attestation_local import build  # noqa: E402


def main() -> int:
    built = build("probe-challenge-xyz123", "probe-handle")
    evidence = built["evidence"]

    # 提取所有 PEM 块，取叶子证书的 DER，解析扩展里的 KeyDescription
    blocks = re.findall(r"-----BEGIN CERTIFICATE-----(.*?)-----END CERTIFICATE-----",
                        evidence, re.S)
    print(f"evidence 里 {len(blocks)} 张证书，总长 {len(evidence)}\n")

    from cryptography import x509

    oid = "1.3.6.1.4.1.11129.2.1.17"
    for idx, block in enumerate(blocks):
        pem = ("-----BEGIN CERTIFICATE-----" + block + "-----END CERTIFICATE-----").encode()
        try:
            cert = x509.load_pem_x509_certificate(pem)
        except Exception as exc:  # noqa: BLE001
            print(f"[{idx}] 解析失败 {type(exc).__name__}")
            continue
        print(f"[{idx}] {cert.subject.rfc4514_string()[:60]}")
        for ext in cert.extensions:
            if oid not in str(ext.oid):
                continue
            der = getattr(ext.value, "value", b"")
            print(f"    KeyDescription 长度: {len(der)} 字节")
            for token, label in ((b"com.facebook.aura", "packageName"),
                                 (b"SM-S9210", "device model"),
                                 (b"samsung", "brand/manufacturer")):
                print(f"      含 {label:18}: {'YES' if token in der else 'no'}")
            # rootOfTrust tag 400 = 0x82 0x01 0x90（在 context 包装里）
            for marker, label in ((b"\x82\x01\x90", "rootOfTrust(tag400)"),
                                  (b"\x82\x01\x91", "osVersion(tag401)"),
                                  (b"\x82\x01\x92", "osPatchLevel(tag402)"),
                                  (b"\x82\x01\x93", "attestationAppId(tag403)"),
                                  (b"\x82\x01\x94", "attestationIdBrand(tag404)")):
                print(f"      含 {label:26}: {'YES' if marker in der else 'no'}")
            # 打印前 64 字节 hex 便于比对
            print(f"      前48字节: {der[:48].hex()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

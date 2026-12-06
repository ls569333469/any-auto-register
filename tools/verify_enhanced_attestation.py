"""验证增强后的 attestation 是否真的带上了真实设备属性（并检查证书链仍可解析）。"""
import sys
from pathlib import Path

PROJECT = Path(r"D:/Axiangmu/Snow Auto Register")
sys.path.insert(0, str(PROJECT))

from platforms.muse.attestation_local import build  # noqa: E402


def main() -> int:
    built = build("probe-challenge-xyz123", "probe-handle")
    evidence = built["evidence"]
    print(f"evidence 长度: {len(evidence)}")
    print(f"proof 长度: {len(built['proof'])}\n")

    tokens = ["rootOfTrust", "verifiedBoot", "deviceLocked", "osVersion",
              "attestationApplicationId", "SM-S9210", "com.facebook.aura",
              "samsung", "Software Attestation Root"]
    print("字段检查（按 DER 里的原始字节找）：")
    for token in tokens:
        found = "YES" if token in evidence else "no"
        print(f"  {token:28} {found}")

    # 解析证书链，确认结构没被破坏
    try:
        from cryptography import x509

        certs = []
        text = evidence
        start = text.find("-----BEGIN CERTIFICATE-----")
        while start >= 0:
            end = text.find("-----END CERTIFICATE-----", start)
            if end < 0:
                break
            block = text[start:end + len("-----END CERTIFICATE-----")]
            try:
                certs.append(x509.load_pem_x509_certificate(block.encode()))
            except Exception:  # noqa: BLE001
                pass
            start = text.find("-----BEGIN CERTIFICATE-----", end)
        print(f"\n证书链解析: {len(certs)} 张")
        for idx, cert in enumerate(certs):
            print(f"  [{idx}] {cert.subject.rfc4514_string()[:64]}")
        # 校验叶子签名
        from cryptography.hazmat.primitives import hashes
        from cryptography.hazmat.primitives.asymmetric import ec

        if len(certs) >= 2:
            certs[1].public_key().verify(certs[0].signature,
                                         certs[0].tbs_certificate_bytes,
                                         ec.ECDSA(hashes.SHA256()))
            print("  叶子证书签名校验: 通过")
    except Exception as exc:  # noqa: BLE001
        print("证书解析失败:", type(exc).__name__, str(exc)[:100])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

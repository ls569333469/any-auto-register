"""检查本地生成的 attestation 里 securityLevel 到底是什么（Software / TEE / StrongBox）。"""
import sys
from pathlib import Path

PROJECT = Path(r"D:/Axiangmu/Snow Auto Register")
sys.path.insert(0, str(PROJECT))

from platforms.muse.attestation_local import build  # noqa: E402


def main() -> int:
    challenge = "test-challenge-0123456789abcdef"
    handle = "test-handle"
    built = build(challenge, handle)
    evidence = built.get("evidence") or ""
    proof = built.get("proof") or ""
    print(f"evidence 长度: {len(evidence)}   proof 长度: {len(proof)}")

    import base64

    raw = base64.b64decode(evidence) if evidence else b""
    print(f"evidence 解码后: {len(raw)} 字节")

    # 在 evidence 里搜关键字符串
    for token in (b"Software", b"TrustedEnvironment", b"StrongBox",
                  b"verifiedBoot", b"deviceLocked", b"osVersion"):
        idx = raw.find(token)
        print(f"  含 {token.decode():22} : {'是 @' + str(idx) if idx >= 0 else '否'}")

    # 用 cryptography 解析证书链，打印 securityLevel 扩展
    try:
        from cryptography import x509
        from cryptography.hazmat.primitives import serialization

        pem = evidence
        if "-----BEGIN" not in pem and raw:
            pem = base64.b64encode(raw).decode()
        certs = []
        start = pem.find("-----BEGIN CERTIFICATE-----")
        while start >= 0:
            end = pem.find("-----END CERTIFICATE-----", start)
            if end < 0:
                break
            block = pem[start:end + len("-----END CERTIFICATE-----")]
            try:
                certs.append(x509.load_pem_x509_certificate(block.encode()))
            except Exception:  # noqa: BLE001
                pass
            start = pem.find("-----BEGIN CERTIFICATE-----", end)
        print(f"\n解析到 {len(certs)} 张证书")
        for idx, cert in enumerate(certs):
            print(f"  证书{idx}: subject={cert.subject.rfc4514_string()[:60]}")
            for ext in cert.extensions:
                if "11129.2.1.17" in str(ext.oid):
                    data = ext.value.value if hasattr(ext.value, "value") else b""
                    for token in (b"Software", b"TrustedEnvironment", b"StrongBox"):
                        if token in data:
                            print(f"     → securityLevel = {token.decode()}")
    except Exception as exc:  # noqa: BLE001
        print("证书解析失败:", type(exc).__name__, str(exc)[:80])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

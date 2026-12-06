"""解析设备内模块生成的 attestation，看 securityLevel 是 Software 还是 TEE。"""
import base64
import json
import sys
from pathlib import Path

PROJECT = Path(r"D:/Axiangmu/Snow Auto Register")
sys.path.insert(0, str(PROJECT))

import requests  # noqa: E402

NO_PROXY = {"http": None, "https": None}


def analyse(label: str, evidence: str) -> None:
    print(f"\n=== {label}")
    print(f"  evidence 长度: {len(evidence)}")
    raw = evidence.encode() if isinstance(evidence, str) else evidence
    for token in (b"Software", b"TrustedEnvironment", b"StrongBox",
                  b"verifiedBoot", b"deviceLocked", b"osVersion", b"Hardware"):
        print(f"    含 {token.decode():20}: {'是' if token in raw else '否'}")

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
        print(f"    证书链 {len(certs)} 张：")
        for idx, cert in enumerate(certs):
            print(f"      [{idx}] {cert.subject.rfc4514_string()[:66]}")
            for ext in cert.extensions:
                if "11129.2.1.17" in str(ext.oid):
                    data = getattr(ext.value, "value", b"")
                    level = "?"
                    for token in (b"Software", b"TrustedEnvironment", b"StrongBox"):
                        if token in data:
                            level = token.decode()
                    print(f"          → securityLevel = {level}")
                    for token in (b"verifiedBoot", b"deviceLocked", b"osVersion"):
                        if token in data:
                            print(f"          → 含 {token.decode()}")
    except Exception as exc:  # noqa: BLE001
        print("    解析失败:", type(exc).__name__)


def main() -> int:
    for port in (18081, 18082):
        try:
            resp = requests.post(f"http://127.0.0.1:{port}/attest",
                                 json={"challenge": "probe-challenge-abc123",
                                       "message": "probe-handle"},
                                 timeout=30, proxies=NO_PROXY)
            data = resp.json()
            evidence = data.get("evidence") or ""
            if not evidence:
                print(f"\n=== {port}: 无 evidence，返回键={list(data.keys())}")
                continue
            analyse(f"模块 {port}", evidence)
            # 顺带看 proof 长度
            proof = data.get("proof") or ""
            print(f"    proof 长度: {len(proof)}")
        except Exception as exc:  # noqa: BLE001
            print(f"\n=== {port}: 失败 {type(exc).__name__}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

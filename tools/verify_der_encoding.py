"""验证 DER 编码正确性：der_explicit / der_octet_string 的长度字节是否准确。"""
import sys
from pathlib import Path

PROJECT = Path(r"D:/Axiangmu/Snow Auto Register")
sys.path.insert(0, str(PROJECT))

from platforms.muse import attestation_enhance as ae  # noqa: E402


def check(label: str, der: bytes, expect_body_len: int) -> None:
    # 解析 tag 与 length
    pos = 0
    tag = der[pos]
    pos += 1
    if der[pos] & 0x80:
        n = der[pos] & 0x7F
        length = int.from_bytes(der[pos + 1:pos + 1 + n], "big")
        pos += 1 + n
    else:
        length = der[pos]
        pos += 1
    actual_body = len(der) - pos
    ok = "OK" if length == actual_body else f"MISMATCH(len字段={length} 实际={actual_body})"
    print(f"  {label:34} tag=0x{tag:02x} len={length:3} body={actual_body:3}  {ok}")
    print(f"       hex: {der[:20].hex()}")


def main() -> int:
    print("基础构造检查：")
    octet = ae.der_octet_string(b"samsung")
    check("der_octet_string('samsung')", octet, 7)

    exp = ae.der_explicit(ae.TAG_ATTESTATION_ID_BRAND, octet)
    check("der_explicit(404, octet)", exp, len(octet))

    seq = ae.der_sequence(octet)
    check("der_sequence(octet)", seq, len(octet))

    print("\nAndroid 语义封装检查：")
    check("root_of_trust()", ae.root_of_trust(b"k" * 32, True), 0)
    check("attestation_application_id()",
          ae.attestation_application_id("com.facebook.aura", b"s" * 32), 0)
    check("build_software_enforced()", ae.build_software_enforced(), 0)
    check("build_tee_enforced()", ae.build_tee_enforced(), 0)

    print("\n组装校验：")
    sw = ae.build_software_enforced()
    tee = ae.build_tee_enforced()
    print(f"  softwareEnforced {len(sw)} 字节   teeEnforced {len(tee)} 字节")
    # 再看内部 tag 404 的编码
    idx = sw.find(b"\xbf\x83\x14")
    if idx >= 0:
        print(f"  tag404 位置 {idx}: {sw[idx:idx+16].hex()}")
        length_byte = sw[idx + 3]
        inner_start = idx + 4
        print(f"    长度字节=0x{length_byte:02x} ({length_byte})  后续实际可用={len(sw)-inner_start}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

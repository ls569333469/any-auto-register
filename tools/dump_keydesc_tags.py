"""解析 keydesc_template.der，列出真实存在的 AuthorizationList 标签（看能否补 verifiedBoot 等）。"""
import sys
from pathlib import Path

PROJECT = Path(r"D:/Axiangmu/Snow Auto Register")
sys.path.insert(0, str(PROJECT))

from platforms.muse import attestation_local as al  # noqa: E402

# Android KeyDescription AuthorizationList tags
TAGS = {
    1: "purpose", 2: "algorithm", 3: "keySize", 5: "digest", 6: "padding",
    10: "ecCurve", 200: "activeDateTime", 201: "originationExpireDateTime",
    202: "usageExpireDateTime", 400: "rootOfTrust", 401: "osVersion",
    402: "osPatchLevel", 403: "attestationApplicationId", 404: "attestationIdBrand",
    405: "attestationIdDevice", 406: "attestationIdProduct", 407: "attestationIdSerial",
    408: "attestationIdImei", 409: "attestationIdMeid", 410: "attestationIdManufacturer",
    411: "attestationIdModel", 503: "vendorPatchLevel", 504: "bootPatchLevel",
    600: "attestationIdSecondImei",
}


def main() -> int:
    template = (al.ASSET_DIR / "keydesc_template.der").read_bytes()
    print(f"模板 {len(template)} 字节\n")

    # 定位 AuthorizationList（tag 0x30 里最后一个大 SEQUENCE）
    idx = template.rfind(b"\x30")
    # 用简单扫描找 rootOfTrust(400 = 0x82 0x01 0x90) 附近的标签
    seen = set()
    pos = 0
    while pos < len(template) - 3:
        # 处理两字节整数 tag（0x02 0x01 0x82 ... 形式）
        for tag_id, name in TAGS.items():
            if tag_id >= 256:
                marker = bytes([0x02, 0x02, (tag_id >> 8) & 0xFF, tag_id & 0xFF])
            else:
                marker = bytes([0x02, 0x01, tag_id & 0xFF])
            if template[pos:pos + len(marker)] == marker and name not in seen:
                seen.add(name)
        pos += 1

    print("模板里出现的 AuthorizationList 字段：")
    for name in sorted(seen):
        print(f"  ✓ {name}")
    missing = [n for n in ("rootOfTrust", "osVersion", "osPatchLevel",
                           "attestationApplicationId", "attestationIdBrand") if n not in seen]
    print("\n缺失的关键字段：")
    for name in missing:
        print(f"  ✗ {name}")

    # 直接找 verifiedBoot / deviceLocked 的原始字节
    for token in (b"\xbf\x07", b"verifiedBoot", b"deviceLocked"):
        print(f"\n含 {token!r}: {template.find(token)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

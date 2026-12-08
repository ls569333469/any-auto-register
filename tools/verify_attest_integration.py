# -*- coding: utf-8 -*-
"""验证软件证明已按新结构融入：默认关→阻断；开启→生成且标注级别。"""
import sys
from datetime import date

sys.path.insert(0, ".")

from platforms.muse.app_contract import challenge_diagnostic
from platforms.muse.app_protocol import MuseAppClient
from platforms.muse.attestation_client import AttestationError
from platforms.muse.public_schema import result_projection

ok = True


def check(label, cond, extra=""):
    global ok
    ok &= bool(cond)
    print(f"  {'✅' if cond else '❌'} {label}" + (f"  {extra}" if extra else ""))


class Ctx:
    def fields(self):
        return {"device_id": "X", "waterfall_id": "Y"}

    def capabilities(self):
        return {}


def make_client(**kw):
    # tigon 由设备内 App 发请求，不走本机代理；这也是生产唯一传输。
    return MuseAppClient(proxy_url=None, context=Ctx(), transport="tigon", **kw)


print("=" * 74)
print("1) 默认关（不设 muse_attest_software）→ 必须仍阻断")
print("=" * 74)
c = make_client()
c._confirmed = {"completion_handle": "HANDLE"}
c._attestation_request = {"challenge": "C1", "request_id": "R1"}
try:
    c._build_attestation()
    check("默认关应抛 AttestationError", False)
except AttestationError as exc:
    check("默认关抛 AttestationError", True, str(exc))
check("默认关 level 为空", c.attestation_level is None)
print()

print("=" * 74)
print("2) 开启 + local + 服务端下发 challenge → 生成，级别=software")
print("=" * 74)
c2 = make_client(attest_software=True, attestation_mode="local")
c2._confirmed = {"completion_handle": "HANDLE-abc"}
c2._attestation_request = {"challenge": "SERVER-CHALLENGE", "request_id": "RID-1"}
built = c2._build_attestation()
check("返回 evidence", bool(built and built.get("evidence")))
check("返回 proof", bool(built and built.get("proof")))
check("request_id 用服务端的", built.get("request_id") == "RID-1")
check("challenge 来源=server", c2.challenge_source == "server")
check("级别=software", c2.attestation_level == "software")
ev = (built or {}).get("evidence", "")
check("证据是 3 层 PEM", ev.count("BEGIN CERTIFICATE") == 3, f"{ev.count('BEGIN CERTIFICATE')} 层")
# PEM 是 base64，明文 CN 不会直接出现；必须解析证书再判断级别。
try:
    from cryptography import x509
    blocks = [b + "-----END CERTIFICATE-----\n"
              for b in ev.split("-----END CERTIFICATE-----") if "BEGIN CERTIFICATE" in b]
    leaf = x509.load_pem_x509_certificate(blocks[0].encode())
    issuer = leaf.issuer.rfc4514_string()
    chain = [x509.load_pem_x509_certificate(b.encode()).subject.rfc4514_string() for b in blocks]
    check("叶子 issuer 含 Software", "Software" in issuer, issuer)
    check("证书链末级是 Software Root", "Software" in chain[-1], chain[-1])
except Exception as exc:  # noqa: BLE001
    check(f"解析证书失败: {exc}", False)

# 关键：真机是 TrustedEnvironment/StrongBox，软件证明只有 Software —— 这正是 archive/58 的结论。
try:
    from cryptography import x509
    from cryptography.hazmat.primitives.asymmetric import ec
    blocks = [b + "-----END CERTIFICATE-----\n"
              for b in ev.split("-----END CERTIFICATE-----") if "BEGIN CERTIFICATE" in b]
    leaf = x509.load_pem_x509_certificate(blocks[0].encode())
    at = leaf.extensions.get_extension_for_oid(
        x509.ObjectIdentifier("1.3.6.1.4.1.11129.2.1.17")).value
    raw = bytes(at.value)
    # securityLevel 是 ASN.1 ENUMERATED（0=Software / 1=TEE / 2=StrongBox），不是字符串。
    check("securityLevel = Software(0)", b"\x0a\x01\x00" in raw,
          "ENUMERATED 0 命中" if b"\x0a\x01\x00" in raw else "未命中")
    check("不含 TrustedEnvironment 枚举(1)", b"\x0a\x01\x01" not in raw)
    check("不含 StrongBox 枚举(2)", b"\x0a\x01\x02" not in raw)
except Exception as exc:  # noqa: BLE001
    check(f"解析 KeyDescription 失败: {exc}", False)
print()

print("=" * 74)
print("3) 开启但服务端未下发且未 force → 不附带（与真实 App 一致）")
print("=" * 74)
c3 = make_client(attest_software=True)
c3._confirmed = {"completion_handle": "H"}
c3._attestation_request = {}
check("返回 None", c3._build_attestation() is None)
check("级别仍为空", c3.attestation_level is None)
print()

print("=" * 74)
print("4) confirm_otp 的 can_attest 过滤（三态对照）")
print("=" * 74)
from platforms.muse.app_contract import interaction_requirements
payload = {"attestation_request": {"challenge": "C"}, "other": None}
base = interaction_requirements(payload)
check("产出 attestation_request 需求", [i["kind"] for i in base] == ["attestation_request"])

for label, flag, expect_block in (("关闭 → 仍阻断", False, True), ("开启 → 放行", True, False)):
    c4 = make_client(attest_software=flag)
    details = [i for i in interaction_requirements(payload)]
    can = c4.attest_software and (c4.attestation_mode == "local" or c4.attestation_client is not None)
    if details and can:
        details = [i for i in details if i["kind"] != "attestation_request"]
    check(label, bool(details) is expect_block)
print()

print("=" * 74)
print("5) 证据标注能穿过 public 投影")
print("=" * 74)
p = result_projection({"attestation_level": "software", "attestation_challenge_source": "server"})
check("attestation_level 保留", p.get("attestation_level") == "software")
check("attestation_challenge_source 保留", p.get("attestation_challenge_source") == "server")
p2 = result_projection({"attestation": {"evidence": "PEM", "proof": "sig"}})
check("evidence/proof 不进公开投影", "attestation" not in p2)
print()

print("=" * 74)
print(f"结论：{'全部通过' if ok else '有失败项'}")
print("=" * 74)
sys.exit(0 if ok else 1)

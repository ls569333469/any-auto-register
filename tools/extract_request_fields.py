"""重新提取字段（支持 A01 与 A1D 两种注册方式），并把深度核对结果补进 docs/51。"""
import json
import re
from pathlib import Path

SOURCES = Path(r"C:/Users/ls569/Documents/deepseek-harness/default-workspace/muse-re/out/sources")
PROJECT = Path(r"D:/Axiangmu/Snow Auto Register")

MODELS = {
    "/hatch/auth/start": "AuthStartRequestJson",
    "/hatch/auth/send_otp": "AuthSendOtpRequestJson",
    "/hatch/auth/confirm_otp": "AuthConfirmOtpRequestJson",
    "/hatch/auth/register_completion": "AuthRegisterCompletionRequestJson",
    "/hatch/lease_vm": "LeaseVmRequestJson",
    "/hatch/vm_lease_attestation/challenge": "VmLeaseAttestationChallengeRequestJson",
    "/hatch/checkout/init": "HatchCheckoutInitRequestJson",
    "/hatch/age_verification/start": "AgeVerificationStartRequestJson",
    "/hatch/age_verification/submit": "AgeVerificationSubmitRequestJson",
}
CONST_TABLE = {
    "HatchLinkOrderSheetKt.FIRST_NAME": "first_name",
    "HatchLinkOrderSheetKt.LAST_NAME": "last_name",
    "HatchCaaEnumsKt.REGISTRATION_SOURCE_KEY": "registration_source",
    "HatchCaaEnumsKt.TOS_CONTENT_VERSION_KEY": "tos_content_version",
    "NoiseGatewayHatchWebSocket.NOTARY_TOKEN_QUERY_PARAM": "notary_token",
    "AgeCheckFunnelLogging.KEY_METHOD": "method",
    "AuraSavedCredentialsStore.KEY_ID_FOR_AYMH": "id_for_aymh",
}


def serializer_of(model: str):
    candidates = list(SOURCES.rglob(f"{model}$$serializer.java"))
    return candidates[0] if candidates else None


def fields_of(model: str):
    """返回 [(字段, 'required'|'optional'|'required(A1D)')]"""
    ser = serializer_of(model)
    out = []
    if ser:
        text = ser.read_text(encoding="utf-8", errors="ignore")
        for m in re.finditer(r'A01\(\s*(?:"([^"]+)"|([A-Za-z_0-9\.]+))\s*,\s*(true|false)', text):
            name = m.group(1) or CONST_TABLE.get(m.group(2), m.group(2))
            out.append((name, "optional" if m.group(3) == "true" else "required"))
        for m in re.finditer(r'A1D\(\s*([A-Za-z_0-9\.]+)\s*,', text):
            name = CONST_TABLE.get(m.group(1), m.group(1))
            if name not in [f for f, _ in out]:
                out.append((name, "required(A1D)"))
        return out
    # 无 serializer 时退回字段扫描
    for path in SOURCES.rglob(f"{model}.java"):
        text = path.read_text(encoding="utf-8", errors="ignore")
        for m in re.finditer(r"public final [A-Za-z<>\[\]\.]+ ([a-z_0-9A-Za-z]+);", text):
            out.append((m.group(1), "unknown"))
    return out


def main() -> int:
    report = {}
    for endpoint, model in MODELS.items():
        fields = fields_of(model)
        report[endpoint] = {
            "model": model,
            "required": [f for f, k in fields if k.startswith("required")],
            "optional": [f for f, k in fields if k == "optional"],
            "required_note": "A1D 注册视为必填（kotlinx addElement 默认非 optional）",
        }
        print(f"{endpoint}: 必填={report[endpoint]['required']}  可选={report[endpoint]['optional']}")

    out = PROJECT / "outputs" / "request_fields.json"
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print("\n已更新:", out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

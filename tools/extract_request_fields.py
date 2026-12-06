"""从反编译源码系统性提取所有 Muse 请求的字段清单与必填性，并对照我们的代码。

必填性来源：kotlinx.serialization 生成的 `A01("<name>", <optional>)` 描述符，
  optional=false → 必填；optional=true → 可空（Kotlin 默认值）。
"""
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


def find_serializer(model: str):
    for path in SOURCES.rglob(f"{model}$$serializer.java"):
        return path
    for path in SOURCES.rglob(f"{model}$Companion$$childSerializers$1.java"):
        return path
    return None


def fields_of(model: str) -> list:
    """返回 [(字段名, 是否必填)]"""
    out = []
    ser = find_serializer(model)
    if ser is None and model == "AuthStartRequestJson":
        # start 可能没有 serializer，退回字段扫描
        for path in SOURCES.rglob(f"{model}.java"):
            text = path.read_text(encoding="utf-8", errors="ignore")
            out = [(m.group(1), None) for m in re.finditer(
                r"public final [A-Za-z<>\[\]\.]+ ([a-z_0-9A-Za-z]+);", text)]
            return out
    if ser is None:
        return out
    text = ser.read_text(encoding="utf-8", errors="ignore")
    for match in re.finditer(r'A01\(\s*(?:"([^"]+)"|([A-Za-z_0-9\.]+))\s*,\s*(true|false)', text):
        name = match.group(1) or match.group(2)
        optional = match.group(3) == "true"
        out.append((name, not optional))   # 必填 = not optional
    return out


def our_fields(path_name: str, source: Path) -> set:
    text = source.read_text(encoding="utf-8", errors="ignore")
    found = set()
    for match in re.finditer(r'"([a-z_0-9]+)":', text):
        found.add(match.group(1))
    return found


def main() -> int:
    report = {}
    for endpoint, model in MODELS.items():
        fields = fields_of(model)
        report[endpoint] = {
            "model": model,
            "required": [f for f, req in fields if req is True],
            "optional": [f for f, req in fields if req is False],
            "unknown": [f for f, req in fields if req is None],
        }
    print(json.dumps(report, ensure_ascii=False, indent=2))

    out = PROJECT / "outputs" / "request_fields.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print("\n已写入:", out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

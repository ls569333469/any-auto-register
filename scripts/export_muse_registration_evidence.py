"""Package existing static APK disassembly for plan 10; no network or runtime access."""
from pathlib import Path
import hashlib
import json
import shutil
import zipfile

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "outputs/muse-apk-registration-review-2026-12-02"
DEST = ROOT / "outputs/muse-registration-plan10-extract-20261202"
APK = Path("D:/systemCache/muse-apk-audit-16ec209406304a8899235543f6d080e0/base.apk")


def sha(data):
    return hashlib.sha256(data).hexdigest()


def chosen(rel):
    s = rel.as_posix()
    name = rel.name
    if s.startswith("app/com/facebook/aura/auth/login/nativeflow/"):
        return "/entries/" not in s
    if any(s.startswith("app/com/facebook/aura/" + prefix) for prefix in (
        "auth/login/hatchauth/", "auth/login/tos/", "auth/deviceid/",
        "auth/logging/authflow/", "network/transport/", "network/tigon/transport/",
        "activation/repo/", "activation/model/", "activation/ageverification/",
    )):
        return True
    if name.startswith(("StefiHatchPath", "HatchJson", "AuraUserAgent",
                        "AuraTigonServiceProvider", "TigonCrudoNet")):
        return True
    if "direct-dependencies/" in s and name in {
        "DcF.txt", "DcG.txt", "DcH.txt", "DcT.txt", "DcV.txt", "GIr.txt", "GIs.txt"
    }:
        return True
    return False


def main():
    manifest = json.loads((SOURCE / "MANIFEST.json").read_text(encoding="utf-8"))
    expected = manifest["apk_sha256"]
    if not APK.is_file() or sha(APK.read_bytes()) != expected:
        raise RuntimeError("Original APK missing or SHA256 differs")
    source_files = {v["path"].replace("\\", "/"): v for v in manifest["files"]}
    selected = sorted(p for p in (SOURCE / "bytecode").rglob("*.txt")
                      if chosen(p.relative_to(SOURCE / "bytecode")))
    # Validate everything before creating the destination; never overwrite an earlier export.
    for p in selected:
        key = p.relative_to(SOURCE).as_posix()
        if sha(p.read_bytes()) != source_files[key]["sha256"]:
            raise RuntimeError("Source manifest mismatch: " + key)
    DEST.mkdir(exist_ok=False)
    rows = []
    for p in selected:
        data = p.read_bytes()
        text = data.decode("utf-8").replace("\r\n", "\n")
        rel = p.relative_to(SOURCE)
        out = DEST / rel
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(data)
        fields = text.partition("\nFIELDS\n")[2].split("\nMETHOD ", 1)[0].strip().splitlines()
        rows.append({"path": rel.as_posix(), "sha256": sha(data), "bytes": len(data),
                     "class": text.splitlines()[0][6:], "dex": text.splitlines()[1][4:],
                     "fields": fields,
                     "methods": [s[7:] for s in text.splitlines() if s.startswith("METHOD ")]})
    audit_path = SOURCE / "evidence/muse-android-apk-interface-audit-2026-12-01.json"
    audit = json.loads(audit_path.read_text(encoding="utf-8"))
    paths = [p for p in audit["path_and_schema_evidence"]["paths"]
             if "/hatch/auth/" in p["path"] or p["path"] in {
                 "/hatch/tos_status", "/hatch/accept_tos", "/hatch/waitlist/join"}]
    for name in ["muse-app-json-semantics-2026-12-02.json",
                 "muse-android-apk-interface-audit-2026-12-01.json"]:
        out = DEST / "static-evidence" / name
        out.parent.mkdir(exist_ok=True)
        shutil.copyfile(SOURCE / "evidence" / name, out)
    metadata = {"source_apk": str(APK), "apk_sha256": expected,
                "package": "com.facebook.aura", "version": "18.0.0.8.161",
                "version_code": 1062301896, "class_count": len(rows),
                "scope": "Selected DEX disassembly, not original Kotlin/Java or native implementation",
                "verification": "Original APK SHA256 and every selected file matched existing manifest",
                "paths_from_prior_static_audit": paths, "files": rows}
    (DEST / "INDEX.json").write_text(json.dumps(metadata, ensure_ascii=False, indent=2), encoding="utf-8")
    core = ["AuthStartRequestJson", "AuthSendOtpRequestJson", "AuthSendOtpResponseJson",
            "AuthConfirmOtpRequestJson", "AuthCredentialsJson", "AuthRegisterCompletionRequestJson",
            "AuthSelectAccountRequestJson", "AuthRegisterCompletionLinkedRequestJson",
            "AuthOsAgeCollectionJson", "AuthRegistrationAttestationJson", "AuthSilentAuthCapabilityJson",
            "AuthTosConsentItemJson", "AuthTosConsentScreenJson", "AcceptTosRequestJson",
            "TosStatusResponseJson"]
    md = ["# 方案10：APK注册模型原始字段提取", "",
          "以下字段逐行取自 FIELDS 区；只排除 static 字段。不把字段存在解释为必填，也不推断空值及分支默认值。",
          "类型与可空性、必填掩码、序列化字段名须继续核对构造器和 $$serializer。", "",
          f"APK SHA256：`{expected}`", "", "## 接口路径", "",
          "路径来自既有静态审计中的 DEX 常量值；仅列出存在证据，不代表本轮执行过调用。", ""]
    md += [f"- `{p['path']}` — `{p['class']}` / `{p['dex']}`" for p in paths]
    for name in core:
        row = next((r for r in rows if Path(r["path"]).name == name + ".txt"), None)
        if row:
            md += ["", "## " + name, "", f"DEX：`{row['dex']}`；[完整反汇编]({row['path']})", "", "```text"]
            md += [f for f in row["fields"] if " static " not in " " + f + " "]
            md += ["```"]
    (DEST / "01-请求响应字段.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    sections = []
    targets = {
        "HatchAuthClient.txt": ["headers(", "post(", "buildUrl("],
        "HatchItemizedConsent.txt": ["allowsConfirm("],
        "NativeLoginViewModel.txt": ["agreeToCompletionItemizedConsent(", "onItemizedConsentConfirmClicked(",
                                     "onAccountSelectionCreateNewAccountClicked(", "completeRegistration("],
        "HatchAuthApi.txt": ["postWithFamilyDeviceId("],
        "AuraDeviceId.txt": ["get("],
        "TigonTransportFactory.txt": ["willUseTigon("],
    }
    for row in rows:
        name = Path(row["path"]).name
        if name not in targets:
            continue
        text = (DEST / row["path"]).read_text(encoding="utf-8")
        for part in text.split("\nMETHOD ")[1:]:
            if any(part.startswith(prefix) for prefix in targets[name]):
                sections += [f"## {row['class']} / {part.splitlines()[0]}", "",
                             f"DEX：`{row['dex']}`；[来源]({row['path']})", "", "```text", "METHOD " + part.rstrip(), "```", ""]
    (DEST / "02-关键方法原始指令.md").write_text(
        "# 方案10：关键方法原始指令\n\n保留原始指令及方法内偏移；并非人工还原的伪源码。\n\n" + "\n".join(sections), encoding="utf-8")
    readme = f"""# Muse 注册 APK 提取包（方案10）

包名：com.facebook.aura；版本：18.0.0.8.161 / 1062301896。
APK SHA256：{expected}

本包包含 {len(rows)} 个类的现有 DEX 反汇编，逐文件与原提取 MANIFEST 校验一致；同时核对了本地原 APK 哈希。
这是从既有静态提取结果筛选、核验和整理的审阅包，本轮没有重新反编译全部 APK。

先读 `01-请求响应字段.md`、`02-关键方法原始指令.md`，再按 `INDEX.json` 查 class / DEX / method / SHA256。
bytecode 内包括注册入口与协程、模型与序列化器、条款、安装ID、设备provider、Hatch/Tigon传输，以及开户后激活和年龄核验。
包含邻接登录/恢复分支以便核对状态机，不能将所有文件都当作普通新注册必经步骤。

这是编译后 DEX 指令，不是原始 Kotlin/Java 源码；没有导出 native so 实现，也没有完整递归依赖闭包。
全量类和原始 DEX 仍在原提取目录 `outputs/muse-apk-registration-review-2026-12-02`。
static-evidence 为此前静态审计，动态结果和“未知”可能已过时，当前结论以方案10新增附录及12号为准。
不包含原始HAR、运行数据库、邮箱验证码、用户凭证或已登录设备数据。本轮没有发码、注册、改业务代码或部署。
完整性校验只确认本地样本一致，不确认第三方下载样本的发行签名真实性。
"""
    (DEST / "README.md").write_text(readme, encoding="utf-8")
    archive = DEST.with_suffix(".zip")
    if archive.exists():
        raise RuntimeError("Archive already exists")
    with zipfile.ZipFile(archive, "w", compression=zipfile.ZIP_DEFLATED) as z:
        for p in sorted(DEST.rglob("*")):
            if p.is_file():
                z.write(p, p.relative_to(DEST).as_posix())
    with zipfile.ZipFile(archive) as z:
        if z.testzip() is not None:
            raise RuntimeError("ZIP verification failed")
    print(json.dumps({"directory": str(DEST), "archive": str(archive),
                      "class_count": len(rows), "zip_bytes": archive.stat().st_size,
                      "zip_sha256": sha(archive.read_bytes()), "verified": True}, ensure_ascii=False))


if __name__ == "__main__":
    main()

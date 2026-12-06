"""整理 docs：主线保留 / 归档 / 删除冗余，并重建索引。"""
import subprocess
from pathlib import Path

ROOT = Path(r"D:/Axiangmu/Snow Auto Register")
DOCS = ROOT / "docs"
ARCHIVE = DOCS / "archive"

# 主语线（当前 APK 路线直接需要）
KEEP = {
    "00-INDEX.md",
    "16-MUSE-ANDROID-RUNTIME-EXECUTION-PLAN.md",      # 节奏实验原始数据
    "18-MUSE-ATTESTATION-ARCHITECTURE.md",            # attestation
    "27-激活与起名链路攻坚.md",                        # ★他人：onboarding/起名
    "29-MUSE-PACING-SOP-FROM-P16.md",                 # 节奏 SOP
    "32-MUSE-LOCAL-AUTO-REGISTER-PLAN.md",            # 本地自动注册
    "37-MUSE-FIELD-GLOSSARY-ZH.md",                   # 字段字典
    "39-MUSE-DEVICE-IDENTITY-ROTATION-PLAN.md",       # 设备身份
    "40-MUSE-ENDPOINT-AND-STATE-FRAMEWORK.md",        # 接口框架
    "48-mail.td接入说明.md",                           # 邮箱服务
    "49-年龄核验的官方规则.md",                         # 年龄门解法
    "51-Muse协议字段与配置权威手册.md",                 # 字段权威
    "52-历史错误复盘与正确配置.md",                     # 最新 SOP
    "53-两条注册通道链路图.md",                         # ★他人：通道差异
    "54-激活与邀请功能完整实现.md",                      # ★他人：邀请接口
}

# 直接删除（纯冗余/重复可视化）
DELETE = {
    "53-通道链路图-中文.html",
    "53-通道链路图-英文.html",
}


def git(*args) -> tuple:
    proc = subprocess.run(["git", "-c", "core.quotepath=false", *args],
                          cwd=ROOT, capture_output=True, text=True,
                          encoding="utf-8", errors="replace")
    return proc.returncode, (proc.stdout or "") + (proc.stderr or "")


def main() -> int:
    ARCHIVE.mkdir(exist_ok=True)
    moved, deleted, kept = [], [], []

    for path in sorted(DOCS.iterdir()):
        if not path.is_file():
            continue
        name = path.name
        if name == "00-INDEX.md":
            kept.append(name)
            continue
        if name in DELETE:
            rc, out = git("rm", "-f", path.relative_to(ROOT).as_posix())
            deleted.append(name)
            continue
        if name in KEEP:
            kept.append(name)
            continue
        target = ARCHIVE / name
        rc, out = git("mv", path.relative_to(ROOT).as_posix(),
                      target.relative_to(ROOT).as_posix())
        if rc != 0:
            path.rename(target)
        moved.append(name)

    print(f"保留主线: {len(kept)} 个")
    print(f"归档    : {len(moved)} 个")
    print(f"删除    : {len(deleted)} 个")
    print("\n归档清单:")
    for name in moved:
        print("  -", name)
    print("\n删除清单:")
    for name in deleted:
        print("  -", name)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

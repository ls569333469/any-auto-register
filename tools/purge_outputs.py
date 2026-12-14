# -*- coding: utf-8 -*-
"""清理 outputs/：白名单保留一手证据，其余迭代残留全部删除。

保留（一手证据 / 主线需要）：
  har                     HAR 抓包（无法再生成）
  muse-debug-raw          协议路径原始 JSONL
  mitm                    模块采集与解析结果
  device-reset            每次清设备的 prefs 备份（账号 profile）
  manual-muse-capture     手动 App 抓取
  manual-capture          UI 层 dump
  module-build            注入模块构建产物
  muse-device-audit-*     仅保留 origin.apk + json/csv/md/zip（删 jadx/smali/manifest 反向产物）
  p67-p70-audit           审计证据（小）
  p66-reader-review       审计证据（小）
  deploy-*                仅保留最新一个部署日志目录
  顶层 accounts-full-*    仅保留最新
  顶层 muse-success-ledger.jsonl / capture-*.log

删除：p72-* / p64-* / pytest-* / 各类测试快照 / 反编译产物 / 顶层 zip / 旧账号导出
"""
from __future__ import annotations

import shutil
import sys
from pathlib import Path

O = Path("outputs")

KEEP_DIRS = {
    "har", "muse-debug-raw", "mitm", "device-reset",
    "manual-muse-capture", "manual-capture", "module-build",
    "p67-p70-audit", "p66-reader-review",
}
KEEP_PREFIX_DIRS = ("muse-device-audit-", "deploy-")
KEEP_AUDIT_SUFFIX = (".apk", ".json", ".jsonl", ".csv", ".md", ".zip", ".py", ".log",
                     ".png", ".txt")
KEEP_TOP_FILE_PREFIX = ("muse-success-ledger", "capture-")

freed = 0
removed = []


def size_of(p: Path) -> int:
    if p.is_file():
        return p.stat().st_size
    return sum(f.stat().st_size for f in p.rglob("*") if f.is_file())


def kill(p: Path, why: str):
    global freed
    if not p.exists():
        return
    s = size_of(p)
    try:
        shutil.rmtree(p) if p.is_dir() else p.unlink()
        freed += s
        removed.append((p.name, s, why))
        print(f"  ✅ {s/1024/1024:>9.1f} MB  {p.name}  — {why}")
    except Exception as exc:  # noqa: BLE001
        print(f"  ❌ {p.name}: {exc}")


def main() -> int:
    if not O.exists():
        print("outputs 不存在")
        return 1

    # 最新 deploy / accounts 保留哪个
    deploys = sorted([d for d in O.iterdir() if d.is_dir() and d.name.startswith("deploy-")],
                     key=lambda d: d.name)
    keep_deploy = deploys[-1].name if deploys else None
    print(f"  保留最新部署日志: {keep_deploy}")

    accs = sorted(O.glob("accounts-full-*"), key=lambda p: p.stat().st_mtime)
    keep_acc = {p.name for p in accs[-2:]}   # 最新一组（json+csv 同时间戳）
    print(f"  保留最新账号导出: {sorted(keep_acc)}")

    print("\n=== 删除非白名单目录 ===")
    for d in sorted([x for x in O.iterdir() if x.is_dir()], key=lambda x: -size_of(x)):
        n = d.name
        if n in KEEP_DIRS:
            continue
        if any(n.startswith(p) for p in KEEP_PREFIX_DIRS):
            if n.startswith("deploy-") and n != keep_deploy:
                kill(d, "旧部署日志")
            elif n.startswith("muse-device-audit-"):
                # 只保留证据文件，删反编译产物
                for sub in sorted(d.iterdir(), key=lambda x: -size_of(x)):
                    if sub.is_dir() or sub.suffix not in KEEP_AUDIT_SUFFIX:
                        kill(sub, "反编译/中间产物（可由 origin.apk 再生成）")
                print(f"  🔒 保留 {n}（origin.apk + 证据文件）")
            continue
        kill(d, "迭代残留 / 测试快照")

    print("\n=== 删除非白名单顶层文件 ===")
    for f in sorted([x for x in O.iterdir() if x.is_file()], key=lambda x: -size_of(x)):
        if f.name in keep_acc:
            continue
        if any(f.name.startswith(p) for p in KEEP_TOP_FILE_PREFIX):
            continue
        if f.suffix in (".zip", ".json", ".csv", ".log", ".png"):
            kill(f, "重复导出 / 压缩包")

    print("\n=== module-build 内部去重（保留最终 APK 与源码）===")
    mb = O / "module-build"
    if mb.exists():
        for sub in sorted([x for x in mb.iterdir()], key=lambda x: -size_of(x)):
            if sub.name in ("musetest-capture.apk", "musetest-capture-signed.apk",
                            "src", "stubs", "xposed-stub.jar", "musetest.jks", "musetest.keystore"):
                continue
            kill(sub, "构建中间产物")

    print(f"\n  ── 合计释放 {freed/1024/1024/1024:.2f} GB，删除 {len(removed)} 项 ──")

    left = 0
    cnt = 0
    for f in O.rglob("*"):
        if f.is_file():
            try:
                left += f.stat().st_size
                cnt += 1
            except OSError:
                pass
    print(f"  outputs 剩余: {left/1024/1024:.1f} MB / {cnt} 文件")
    return 0


if __name__ == "__main__":
    sys.exit(main())

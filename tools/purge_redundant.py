# -*- coding: utf-8 -*-
"""冗余文件清理（保留主线依赖）。

必须保留（主线依赖）：
  - .secrets/credential_key       ← core/secret_box.py 读取，删了凭据解不开
  - .env                          ← 运行配置
  - platforms/ core/ api/ services/ main.py frontend/ data/（except backups）
  - tools/build_module_capture.py + tools/fix_decompiled.py ← 重建注入模块的唯一路径
  - scripts/ 里被 P72 文档引用的构建/邮箱/导出脚本
  - outputs/（证据）

删除：
  A tests/ 整个目录
  B 缓存 __pycache__ / .pytest_cache / .ruff_cache / *.pyc
  C tools/ 下本次审计用的一次性脚本
  D .secrets/ 下 11 个快照目录
  E data/backups、logs/ 旧日志
  F 空文件（保留 __init__.py）
  G scripts/ 下无引用的诊断脚本
"""
from __future__ import annotations

import shutil
import sys
from pathlib import Path

ROOT = Path(".")
freed = 0
removed = []


def size_of(p: Path) -> int:
    if not p.exists():
        return 0
    if p.is_file():
        return p.stat().st_size
    return sum(f.stat().st_size for f in p.rglob("*") if f.is_file())


def kill(p: Path, why: str):
    global freed
    if not p.exists():
        return
    s = size_of(p)
    try:
        if p.is_file():
            p.unlink()
        else:
            shutil.rmtree(p)
        freed += s
        removed.append((str(p), s, why))
        print(f"  ✅ {s/1024/1024:>8.2f} MB  {p}  — {why}")
    except Exception as exc:  # noqa: BLE001
        print(f"  ❌ 失败 {p}: {exc}")


def main() -> int:
    print("=== A. tests/ 整个目录 ===")
    kill(ROOT / "tests", "主线程不依赖；用户确认无用")

    print("\n=== B. 缓存 ===")
    for name in ("__pycache__", ".pytest_cache", ".ruff_cache"):
        for d in ROOT.rglob(name):
            if any(x in d.parts for x in (".venv", "node_modules")):
                continue
            kill(d, "缓存")
    for f in ROOT.rglob("*.pyc"):
        if any(x in f.parts for x in (".venv", "node_modules")):
            continue
        kill(f, "编译缓存")

    print("\n=== C. tools/ 一次性审计脚本（保留模块重建脚本）===")
    keep_tools = {"build_module_capture.py", "fix_decompiled.py"}
    oneshot = [
        "audit_docs.py", "clean_docs.py", "check_doc_links.py", "audit_muse_refs.py",
        "trace_muse_lines.py", "check_two_lines.py", "collapse_muse_lines.py",
        "audit_tests.py", "clean_migrated_workspace.py", "parse_analytics.py",
        "parse_analytics_events.py", "parse_all_parts.py", "find_device_report.py",
        "scan_body_fingerprint.py", "scan_body_precise.py", "inspect_markers.py",
        "audit_cleanable.py",
    ]
    for n in oneshot:
        if n in keep_tools:
            continue
        kill(ROOT / "tools" / n, "本次审计/迁移用，任务已完成")

    print("\n=== D. .secrets 快照（保留 credential_key）===")
    sec = ROOT / ".secrets"
    if sec.exists():
        for d in sorted(sec.iterdir()):
            if d.is_dir():
                kill(d, "源码/前端快照，git 外冗余备份")
        # 明确保留根级凭据文件
        ck = sec / "credential_key"
        print(f"  🔒 保留 {ck}（{size_of(ck)} 字节，core/secret_box.py 使用）")

    print("\n=== E. 备份与日志 ===")
    bk = ROOT / "data" / "backups"
    if bk.exists():
        kill(bk, "DB/静态资源旧备份")
    for d in (ROOT / "logs",):
        if d.exists():
            for f in d.iterdir():
                kill(f, "历史日志")

    print("\n=== F. 空文件（保留 __init__.py）===")
    for f in ROOT.rglob("*"):
        if not f.is_file() or f.name == "__init__.py":
            continue
        if any(x in f.parts for x in (".venv", "node_modules", "outputs", "_workspace-20261211", ".git")):
            continue
        try:
            if f.stat().st_size == 0:
                kill(f, "空文件")
        except OSError:
            pass

    print("\n=== G. scripts/ 无引用诊断脚本 ===")
    for n in ("capture_manual_muse.py", "generate_chatgpt_payment_links.py",
              "install_camoufox.py", "muse_auth_start_probe.py",
              "start_shifter_dev_instance.ps1"):
        kill(ROOT / "scripts" / n, "仓库内无引用，主线不依赖")

    print(f"\n  ── 合计释放 {freed/1024/1024:.2f} MB，删除 {len(removed)} 项 ──")

    # 收尾统计
    total = 0
    count = 0
    for f in ROOT.rglob("*"):
        if not f.is_file():
            continue
        if any(x in f.parts for x in (".venv", ".git", "outputs", "_workspace-20261211", "node_modules")):
            continue
        try:
            total += f.stat().st_size
            count += 1
        except OSError:
            pass
    print(f"  项目（不含 .venv/.git/outputs/_workspace/node_modules）: {total/1024/1024:.1f} MB / {count} 文件")
    return 0


if __name__ == "__main__":
    sys.exit(main())

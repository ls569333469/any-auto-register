# -*- coding: utf-8 -*-
"""全库失效引用终检。

检查三类：
  L markdown 链接 [label](path)    → 目标必须存在
  B 反引号路径 `docs/xx.md` 等      → 若像本仓库文件路径，目标必须存在（或已标注"已删"）
  S 脚本/配置里引用的文件路径        → 目标必须存在
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(".")
SKIP = {".venv", ".git", "node_modules", "__pycache__", "dist", "build", "outputs"}
DOC_EXTS = (".md", ".html")
CODE_EXTS = (".py", ".ts", ".tsx", ".json", ".ps1", ".bat", ".sh", ".yml")

doc_files = [p for p in ROOT.rglob("*") if p.is_file() and p.suffix in DOC_EXTS
             and not any(x in p.relative_to(ROOT).parts for x in SKIP)]
code_files = [p for p in ROOT.rglob("*") if p.is_file() and p.suffix in CODE_EXTS
              and not any(x in p.relative_to(ROOT).parts for x in SKIP)]

bad_links: list[tuple[Path, int, str]] = []
bad_paths: list[tuple[Path, int, str]] = []

# 已知的历史提及模式（删除清单、git 历史说明），不算失效
ALLOW = ("（已删", "（原文已删", "已移除", "删除清单", "见 archive/", "git 历史")


def looks_like_repo_path(s: str) -> bool:
    if not re.search(r"\.(md|html|py|json|apk|har|db|ts|tsx|java|yml|ps1|bat|sh|zip|png)$", s):
        return False
    if " " in s or len(s) > 120:
        return False
    return ("/" in s) or s.endswith((".md", ".html", ".py", ".json"))


for f in doc_files:
    t = f.read_text(encoding="utf-8", errors="replace")
    lines = t.split("\n")
    for i, line in enumerate(lines, 1):
        # L: markdown 链接
        for m in re.finditer(r"\[([^\]]*)\]\(([^)#\s]+)", line):
            target = m.group(2)
            if target.startswith(("http://", "https://", "mailto:", "#")):
                continue
            if not (f.parent / target).resolve().exists():
                bad_links.append((f, i, target))
        # B: 反引号路径
        for m in re.finditer(r"`([^`\n]+)`", line):
            s = m.group(1).strip()
            if not looks_like_repo_path(s):
                continue
            if any(a in line for a in ALLOW):
                continue
            cand = (f.parent / s)
            if not cand.resolve().exists() and not (ROOT / s).exists():
                bad_paths.append((f, i, s))

print(f"  文档 {len(doc_files)} 份，代码 {len(code_files)} 份\n")

print("=== L. 失效 markdown 链接 ===")
if bad_links:
    for f, i, t in bad_links:
        rel = str(f.relative_to(ROOT)).replace("\\", "/")
        print(f"  ❌ {rel}:{i}  → {t}")
else:
    print("  ✅ 无")

print("\n=== B. 失效反引号路径引用 ===")
if bad_paths:
    for f, i, t in bad_paths:
        rel = str(f.relative_to(ROOT)).replace("\\", "/")
        print(f"  ❌ {rel}:{i}  → `{t}`")
else:
    print("  ✅ 无")

print("\n=== S. 代码里引用的本地文件路径 ===")
bad_code = 0
for f in code_files:
    t = f.read_text(encoding="utf-8", errors="replace")
    for i, line in enumerate(t.split("\n"), 1):
        if line.strip().startswith("#"):
            continue
        for m in re.finditer(r"[\"']((?:outputs|docs|platforms|scripts|tools|tests)/[\w\-./]+)[\"']", line):
            p = m.group(1)
            if not (ROOT / p).exists():
                bad_code += 1
                if bad_code <= 12:
                    rel = str(f.relative_to(ROOT)).replace("\\", "/")
                    print(f"  ❌ {rel}:{i}  → {p}")
if not bad_code:
    print("  ✅ 无")

total = len(bad_links) + len(bad_paths) + bad_code
print(f"\n  合计失效 {total} 处")
sys.exit(0 if total == 0 else 1)

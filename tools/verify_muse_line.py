# -*- coding: utf-8 -*-
"""Muse 线路洁净度终检（唯一权威脚本）。

八项检查：
  1 入口唯一性      plugin.register 只有一条路径
  2 执行器一致性    后端 / api / 前端 三处只允许 protocol
  3 已删线残留      无 registration_engine / MuseRegistrationEngine / headed / headless
  4 已删功能残留    无 advance_pending / advance_allowed_actions / muse_advance_loop
  5 模块唯一性      只有一个模块 APK，dex 哈希与 MANIFEST/APK 名一致
  6 断链            所有 muse 模块可导入
  7 孤儿模块        每个模块都被生产代码引用
  8 后台任务        无残留后台推进循环
"""
from __future__ import annotations

import hashlib
import re
import sys
import zipfile
from pathlib import Path

ROOT = Path(".")
MUSE = ROOT / "platforms/muse"
SELF = Path(__file__).name
SKIP_TOP = {"api", "core", "services", "scripts", "tools"}

ok = fail = 0


def chk(name: str, passed: bool, detail: str = ""):
    global ok, fail
    if passed:
        ok += 1
        print(f"  ✅ {name}" + (f"  {detail}" if detail else ""))
    else:
        fail += 1
        print(f"  ❌ {name}" + (f"  {detail}" if detail else ""))


def py_files() -> dict[Path, str]:
    files: list[Path] = []
    for d in SKIP_TOP:
        p = ROOT / d
        if p.exists():
            files += [f for f in p.rglob("*.py") if f.name != SELF]
    for f in ("main.py",):
        if (ROOT / f).exists():
            files.append(ROOT / f)
    files += [f for f in MUSE.glob("*.py")]
    out = {}
    for f in files:
        try:
            out[f] = f.read_text(encoding="utf-8", errors="replace")
        except OSError:
            out[f] = ""
    return out


SRC = py_files()


def grep(pat: str) -> list[tuple[Path, int]]:
    rx = re.compile(pat)
    hits = []
    for f, t in SRC.items():
        for i, line in enumerate(t.split("\n"), 1):
            if rx.search(line):
                hits.append((f, i))
    return hits


print("=" * 92)
print("  ① 入口唯一性")
print("=" * 92)
pl = (MUSE / "plugin.py").read_text(encoding="utf-8")
m = re.search(r"def register\(.*?\n(?=\n    def |\Z)", pl, re.S)
body = m.group(0) if m else ""
chk("plugin.register 单一路径", body.count("return ") == 1 and "app_registration_engine" in body,
    f"return 出现 {body.count('return ')} 次")
chk("supported_executors 只有 protocol", re.search(r'supported_executors = \["protocol"\]', pl) is not None)

print("\n" + "=" * 92)
print("  ② 执行器三处一致")
print("=" * 92)
h = [(f, i) for f, i in grep(r"headed|headless") if "muse" in str(f).lower()]
chk("muse 后端无 headed/headless", not h, f"{len(h)} 处" if h else "0 处")
tf = ROOT / "frontend/src/lib/platforms.ts"
tt = tf.read_text(encoding="utf-8") if tf.exists() else ""
mb = re.search(r"muse:\s*\{(.*?)\},", tt, re.S)
chk("前端 muse executors = ['protocol']",
    bool(mb) and "executors: ['protocol']" in mb.group(1))
tk = (ROOT / "api/tasks.py").read_text(encoding="utf-8")
chk("api/tasks 校验收敛为 protocol",
    'prepared.executor_type != "protocol"' in tk and '("headed", "headless", "protocol")' not in tk)

print("\n" + "=" * 92)
print("  ③ 已删线残留")
print("=" * 92)
for pat, label in [
    (r"platforms\.muse\.registration_engine", "import 已删模块"),
    (r"\bMuseRegistrationEngine\b", "MuseRegistrationEngine 引用"),
    (r"from \.registration_engine", "相对 import 已删模块"),
]:
    h = grep(pat)
    chk(f"无残留：{label}", not h, f"{len(h)} 处" if h else "0 处")

print("\n" + "=" * 92)
print("  ④ 已删功能残留")
print("=" * 92)
for pat, label in [
    (r"\badvance_pending\b", "advance_pending"),
    (r"\badvance_allowed_actions\b", "advance_allowed_actions"),
    (r"muse_advance_loop", "muse_advance_loop"),
]:
    h = grep(pat)
    chk(f"无残留：{label}", not h, f"{len(h)} 处" if h else "0 处")

print("\n" + "=" * 92)
print("  ⑤ 注入模块唯一性")
print("=" * 92)
apks = sorted((MUSE / "module").glob("*.apk"))
chk("只有一个模块 APK", len(apks) == 1, ", ".join(a.name for a in apks))
if len(apks) == 1:
    with zipfile.ZipFile(apks[0]) as z:
        dex = z.read("classes.dex")
    sha = hashlib.sha256(dex).hexdigest()
    man = (MUSE / "module/MANIFEST.md").read_text(encoding="utf-8")
    chk("MANIFEST 哈希与 APK 一致", sha in man, f"dex {sha[:16]}…")
    chk("APK 名含该哈希前缀", sha[:8] in apks[0].name, apks[0].name)

print("\n" + "=" * 92)
print("  ⑥ 断链检查")
print("=" * 92)
sys.path.insert(0, str(ROOT))
bad = []
mods = [p.stem for p in MUSE.glob("*.py") if p.stem != "__init__"]
for s in mods:
    try:
        __import__(f"platforms.muse.{s}")
    except Exception as exc:  # noqa: BLE001
        bad.append(f"{s}: {type(exc).__name__}")
chk(f"{len(mods)} 个模块全部可导入", not bad, "; ".join(bad[:3]) if bad else "")

print("\n" + "=" * 92)
print("  ⑦ 孤儿模块")
print("=" * 92)
orphans = []
for mod in mods:
    rx = re.compile(rf"^\s*(from|import)\b.*\b{mod}\b|\b{mod}\s*[\(\.,]|\.\s*{mod}\b", re.M)
    found = False
    for f, t in SRC.items():
        if f.stem == mod and f.parent == MUSE:
            continue
        if rx.search(t):
            found = True
            break
    if not found:
        orphans.append(mod)
chk(f"{len(mods)} 个模块均有生产引用", not orphans,
    "孤儿: " + ", ".join(orphans) if orphans else "")

print("\n" + "=" * 92)
print("  ⑧ 后台任务")
print("=" * 92)
rp = (MUSE / "runtime_policy.py").read_text(encoding="utf-8")
chk("MUSE_BACKGROUND_JOBS 默认关闭", 'MUSE_BACKGROUND_JOBS", "0"' in rp)
mn = (ROOT / "main.py").read_text(encoding="utf-8")
chk("main.py 无自动推进循环", "muse_advance_loop" not in mn)

print("\n" + "=" * 92)
print(f"  结果：{ok} 项通过，{fail} 项未通过")
print("=" * 92)
sys.exit(0 if fail == 0 else 1)

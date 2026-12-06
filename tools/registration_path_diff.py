"""核对「手动注册」与「自动批量注册」下发给引擎的 extra 参数是否一致。

手动路径：frontend/src/pages/RegisterTaskPage.tsx::submit 的 registerExtra（muse_* 部分）
批量路径：platforms/muse/batch.py::_task_payload 的 extra
引擎默认：platforms/muse/app_registration_engine.py 的 self.extra.get(..., 默认值)
"""
import re
from pathlib import Path

ROOT = Path(r"D:/Axiangmu/Snow Auto Register")
FRONT = ROOT / "frontend/src/pages/RegisterTaskPage.tsx"
BATCH = ROOT / "platforms/muse/batch.py"
ENGINE = ROOT / "platforms/muse/app_registration_engine.py"


def manual_keys() -> dict:
    text = FRONT.read_text(encoding="utf-8")
    block = text.split("const registerExtra = {", 1)[1].split("}", 1)[0]
    found = {}
    for line in block.splitlines():
        match = re.match(r"\s*(muse_[a-z_]+):\s*(.*?),?\s*$", line)
        if match:
            found[match.group(1)] = match.group(2).strip()
    return found


def batch_keys() -> dict:
    text = BATCH.read_text(encoding="utf-8")
    block = text.split("extra = {", 1)[1].split("}", 1)[0]
    found = {}
    for line in block.splitlines():
        match = re.match(r'\s*"(muse_[a-z_]+)":\s*(.*?),?\s*$', line)
        if match:
            found[match.group(1)] = match.group(2).strip()
    return found


def engine_defaults() -> dict:
    text = ENGINE.read_text(encoding="utf-8")
    found = {}
    for match in re.finditer(r'self\.extra\.get\("(muse_[a-z_]+)",\s*([^)]+)\)', text):
        found[match.group(1)] = match.group(2).strip()
    return found


def main() -> int:
    manual = manual_keys()
    batch = batch_keys()
    defaults = engine_defaults()

    all_keys = sorted(set(manual) | set(batch) | set(defaults))
    print(f"{'参数':28}{'手动':>10}{'批量':>10}{'引擎默认':>12}  结论")
    diffs = []
    for key in all_keys:
        m = "有" if key in manual else "—"
        b = "有" if key in batch else "—"
        d = defaults.get(key, "—")
        if key in manual and key in batch:
            verdict = "一致"
        elif key in batch and key not in manual:
            verdict = f"★ 仅批量有（手动取默认 {d}）"
            if d in ("False", "None", "0"):
                diffs.append(key)
        elif key in manual and key not in batch:
            verdict = "★ 仅手动有"
        else:
            verdict = "仅引擎默认"
        print(f"{key:28}{m:>10}{b:>10}{d:>12}  {verdict}")

    print("\n会造成行为差异的参数（手动走默认、批量显式开）：", diffs or "无")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

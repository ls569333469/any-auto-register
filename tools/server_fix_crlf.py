"""把 /root 下的文本脚本统一转成 LF（修复 CRLF 导致的 'set: Illegal option -'）。"""
from pathlib import Path

PATTERNS = ("*.sh", "*.py")
root = Path("/root")
changed = []
for pattern in PATTERNS:
    for path in root.glob(pattern):
        raw = path.read_bytes()
        if b"\r\n" not in raw:
            continue
        path.write_bytes(raw.replace(b"\r\n", b"\n"))
        changed.append(path.name)

print("已转换:", ", ".join(sorted(changed)) or "无")

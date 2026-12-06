"""盘点 docs 目录：按主题分组、标注作者、给出整理建议。"""
import subprocess
from pathlib import Path

ROOT = Path(r"D:/Axiangmu/Snow Auto Register")
ME = "xueqiu2026"
OTHER = "ls569333469"

# 主题分类（按编号前缀）
GROUPS = {
    "00-索引": ["00-"],
    "01-11 早期邮箱与方案": ["01-", "02-", "03-", "04-", "05-", "06-", "07-", "08-", "09-", "10-", "11-"],
    "12-20 设备/UA/attestation": ["12-", "13-", "14-", "15-", "16-", "17-", "18-", "19-", "20-"],
    "21-26 激活链路": ["21-", "22-", "23-", "24-", "25-", "26-"],
    "27-31 年龄门与节奏": ["27-", "28-", "29-", "30-", "31-"],
    "32-39 本地自动注册与设备": ["32-", "36-", "37-", "38-", "39-"],
    "40-47 本轮排查": ["40-", "41-", "42-", "43-", "44-", "45-", "46-", "47-"],
    "48-52 服务与新结论": ["48-", "49-", "50-", "51-", "52-"],
    "53-54 另一AI文档": ["53-", "54-"],
    "未编号": [],
}


def author_of(rel: str) -> str:
    out = subprocess.run(["git", "-c", "core.quotepath=false", "log", "-1",
                          "--pretty=format:%an", "--", rel],
                         cwd=ROOT, capture_output=True, text=True,
                         encoding="utf-8", errors="replace").stdout.strip()
    return out or "(未跟踪)"


def group_of(name: str) -> str:
    for group, prefixes in GROUPS.items():
        if group == "未编号":
            continue
        if any(name.startswith(p) for p in prefixes):
            return group
    return "未编号"


def main() -> int:
    docs = sorted((ROOT / "docs").glob("*"))
    files = [p for p in docs if p.is_file()]
    print(f"docs 文件总数: {len(files)}\n")

    buckets = {}
    for path in files:
        rel = path.relative_to(ROOT).as_posix()
        group = group_of(path.name)
        size = path.stat().st_size
        buckets.setdefault(group, []).append((path.name, author_of(rel), size))

    total_size = 0
    for group in GROUPS:
        items = buckets.get(group) or []
        if not items:
            continue
        group_size = sum(s for _, _, s in items)
        total_size += group_size
        others = sum(1 for _, a, _ in items if a == OTHER)
        print(f"== {group}  （{len(items)} 个，{group_size/1024:.0f} KB"
              f"{f'，含他人 {others} 个' if others else ''}）")
        for name, author, size in items:
            mark = "★他人" if author == OTHER else (" " if author == ME else f"?{author}")
            print(f"   {mark:5} {size/1024:7.1f} KB  {name}")
        print()

    print(f"合计 {total_size/1024:.0f} KB")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

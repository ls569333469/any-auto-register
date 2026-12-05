"""解析 uiautomator 导出的 ui.xml，列出可点击元素与文本、坐标中心点。"""
import re
import sys
from pathlib import Path

PATH = Path(sys.argv[1] if len(sys.argv) > 1 else r"D:/systemCache/ui.xml")


def center(bounds: str) -> tuple[int, int]:
    nums = [int(n) for n in re.findall(r"\d+", bounds)]
    x1, y1, x2, y2 = nums[:4]
    return (x1 + x2) // 2, (y1 + y2) // 2


def main() -> int:
    text = PATH.read_text(encoding="utf-8", errors="ignore")
    for node in re.findall(r"<node[^>]+>", text):
        label = re.search(r'text="([^"]+)"', node)
        desc = re.search(r'content-desc="([^"]+)"', node)
        bounds = re.search(r'bounds="([^"]+)"', node)
        clickable = 'clickable="true"' in node
        cls = re.search(r'class="([^"]+)"', node)
        if not bounds:
            continue
        name = (label.group(1) if label else (desc.group(1) if desc else ""))
        if not name and not clickable:
            continue
        x, y = center(bounds.group(1))
        kind = cls.group(1).split(".")[-1] if cls else "?"
        print(f"{'CLICK' if clickable else '     '} ({x:>4},{y:>4}) {kind:16} {name[:44]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

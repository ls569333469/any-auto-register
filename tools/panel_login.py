"""登录 ctrl.racknerd.com 面板，列出服务器与其 IP，便于确认目标机器。

只读操作：登录 + 读取列表，不做任何变更。
"""
import re
import sys
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT))

import requests  # noqa: E402

from core.config_store import config_store  # noqa: E402


def main() -> int:
    config = config_store.get_all()
    proxy = config["shifter_proxy_url"]
    session = requests.Session()
    session.proxies = {"http": proxy, "https": proxy}
    session.headers["User-Agent"] = (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/131.0 Safari/537.36")

    url = config["server_panel_url"]
    response = session.get(url, timeout=25)
    print("GET", response.status_code, response.url)
    html = response.text
    print("长度", len(html))

    print("\n--- input 字段 ---")
    for match in re.finditer(r"<input[^>]*>", html):
        tag = match.group(0)
        name = re.search(r'name="([^"]+)"', tag)
        itype = re.search(r'type="([^"]+)"', tag)
        print("  ", itype.group(1) if itype else "?", name.group(1) if name else "(无 name)")

    print("\n--- form ---")
    for match in re.finditer(r"<form[^>]*>", html):
        print("  ", match.group(0)[:160])

    Path(r"D:/systemCache/panel_login.html").write_text(html, encoding="utf-8")
    print("\n已保存 D:/systemCache/panel_login.html")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

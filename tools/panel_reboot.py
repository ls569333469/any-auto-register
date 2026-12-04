"""登录 RackNerd 面板，列出服务器详情页里的可执行操作（含重启）。

默认只探测，不执行；带 --reboot 且找到重启入口时才提交。
"""
import re
import sys
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT))

import requests  # noqa: E402

from core.config_store import config_store  # noqa: E402

VSERVER = "626658"
BASE = "https://ctrl.racknerd.com"


def login(session, config):
    page = session.get(BASE + "/login", timeout=25)
    match = re.search(r'name="_token"[^>]*value="([^"]+)"', page.text)
    token = match.group(1) if match else ""
    session.post(BASE + "/login",
                 data={"_token": token,
                       "username": config["server_panel_user"],
                       "password": config["server_panel_password"]},
                 timeout=25)
    return session


def main() -> int:
    config = config_store.get_all()
    session = requests.Session()
    session.proxies = {"http": config["shifter_proxy_url"],
                       "https": config["shifter_proxy_url"]}
    session.headers["User-Agent"] = "Mozilla/5.0"
    login(session, config)

    html = session.get(f"{BASE}/control.php?vserverid={VSERVER}", timeout=25).text
    print("=== 页面内的 form ===")
    for form in re.findall(r"<form[^>]*>", html)[:14]:
        print(" ", form[:170])

    print("\n=== 疑似操作链接 ===")
    keywords = ("reboot", "restart", "power", "reset", "action")
    for match in re.finditer(r"[\"'=](/[A-Za-z0-9_\-./?=&%:]+)", html):
        path = match.group(1)
        if any(k in path.lower() for k in keywords):
            print(" ", path[:100])

    print("\n=== 包含 reboot 关键字的片段 ===")
    for match in re.finditer(r"reboot", html, re.I):
        start = max(0, match.start() - 120)
        snippet = re.sub(r"\s+", " ", html[start:match.start() + 120])
        print(" ", snippet[:220])
        print()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

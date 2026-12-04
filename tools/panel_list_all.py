"""列出面板中每台服务器的标签、IP、登录凭据，便于选定目标机。

只读：登录 + 读取详情页。
"""
import re
import sys
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT))

import requests  # noqa: E402

from core.config_store import config_store  # noqa: E402


def login(session, base, config):
    page = session.get(base + "/login", timeout=25)
    csrf = re.search(r'name="_token"[^>]*value="([^"]+)"', page.text).group(1)
    session.post(base + "/login",
                 data={"_token": csrf,
                       "username": config["server_panel_user"],
                       "password": config["server_panel_password"]},
                 timeout=25)


def main() -> int:
    config = config_store.get_all()
    proxy = config["shifter_proxy_url"]
    session = requests.Session()
    session.proxies = {"http": proxy, "https": proxy}
    session.headers["User-Agent"] = (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/131.0 Safari/537.36")
    base = "https://ctrl.racknerd.com"
    login(session, base, config)

    home = session.get(base + "/home.php", timeout=25).text
    ids = sorted(set(re.findall(r"vserverid=(\d+)", home)))
    print("面板中的服务器 id:", ids)

    for vid in ids:
        detail = session.get(f"{base}/control.php?vserverid={vid}", timeout=25).text
        codes = [re.sub(r"<[^>]+>", "", c).strip()
                 for c in re.findall(r"<code[^>]*>(.*?)</code>", detail, re.S)]
        codes = [c for c in codes if c]
        label = "?"
        match = re.search(r"racknerd-[0-9a-z]+", detail)
        if match:
            label = match.group(0)
        # 详情页里通常依次是 IP / 用户名 / 密码 / 端口
        ip = next((c for c in codes if re.fullmatch(r"\d{1,3}\.\d{1,3}\.\d{1,3}\.\d{1,3}", c)), "?")
        user = next((c for c in codes if c in ("root", "ubuntu", "vmuser")), "?")
        port = next((c for c in codes if c.isdigit() and len(c) <= 4), "?")
        password = next((c for c in codes if c not in (ip, user, port)
                         and len(c) >= 6 and not c.startswith("racknerd")), "?")
        osname = "?"
        flat = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", detail))
        os_match = re.search(r"Ubuntu\s*\d+\.\d+|AlmaLinux\s*\d+|Debian\s*\d+", flat)
        if os_match:
            osname = os_match.group(0)
        print(f"\n[{label}] vserverid={vid}")
        print(f"  IP       = {ip}")
        print(f"  OS       = {osname}")
        print(f"  用户名   = {user}")
        print(f"  端口     = {port}")
        print(f"  密码     = {password}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

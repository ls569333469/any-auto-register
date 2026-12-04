"""登录 ctrl.racknerd.com，列出账号下的服务器及 IP。

只读：登录 + 读取列表。不做任何变更操作。
"""
import re
import sys
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT))

import requests  # noqa: E402

from core.config_store import config_store  # noqa: E402


def build_session(proxy):
    session = requests.Session()
    session.proxies = {"http": proxy, "https": proxy}
    session.headers["User-Agent"] = (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/131.0 Safari/537.36")
    return session


def main() -> int:
    config = config_store.get_all()
    session = build_session(config["shifter_proxy_url"])
    base = "https://ctrl.racknerd.com"

    login_page = session.get(base + "/login", timeout=25)
    token = re.search(r'name="_token"[^>]*value="([^"]+)"', login_page.text)
    if not token:
        token = re.search(r'value="([^"]+)"[^>]*name="_token"', login_page.text)
    if not token:
        print("找不到 CSRF token")
        return 2
    csrf = token.group(1)

    response = session.post(base + "/login",
                            data={"_token": csrf,
                                  "username": config["server_panel_user"],
                                  "password": config["server_panel_password"]},
                            timeout=25, allow_redirects=True)
    print("登录 POST", response.status_code, "->", response.url)
    logged_in = "/login" not in response.url
    print("登录结果:", "成功" if logged_in else "失败（仍在登录页）")
    if not logged_in:
        body = response.text
        for keyword in ("These credentials", "do not match", "Invalid", "错误"):
            if keyword in body:
                print("  页面提示包含:", keyword)
        return 3

    for path in ("/", "/servers", "/control.php"):
        page = session.get(base + path, timeout=25)
        print(f"\n=== GET {path} -> {page.status_code} ({len(page.text)} 字节) ===")
        ips = re.findall(r"\b(\d{1,3}\.\d{1,3}\.\d{1,3}\.\d{1,3})\b", page.text)
        unique = sorted({ip for ip in ips if not ip.startswith(("0.", "127."))})
        if unique:
            print("  页面内 IP:", ", ".join(unique[:20]))
        for keyword in ("racknerd-29db000", "4 GB", "4GB", "Black Friday", "vserver"):
            if keyword.lower() in page.text.lower():
                print("  命中关键字:", keyword)

    Path(r"D:/systemCache/panel_home.html").write_text(
        session.get(base + "/", timeout=25).text, encoding="utf-8")
    print("\n已保存 D:/systemCache/panel_home.html")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

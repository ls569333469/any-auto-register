"""解析指定 vserverid 的详情页，提取 IP / 用户名 / 密码 / 端口 / 系统。"""
import re
import sys
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT))

import requests  # noqa: E402

from core.config_store import config_store  # noqa: E402

TARGET_ID = sys.argv[1] if len(sys.argv) > 1 else "514330"


def main() -> int:
    config = config_store.get_all()
    session = requests.Session()
    proxy = config["shifter_proxy_url"]
    session.proxies = {"http": proxy, "https": proxy}
    session.headers["User-Agent"] = "Mozilla/5.0"
    base = "https://ctrl.racknerd.com"

    page = session.get(base + "/login", timeout=25)
    csrf = re.search(r'name="_token"[^>]*value="([^"]+)"', page.text).group(1)
    session.post(base + "/login",
                 data={"_token": csrf,
                       "username": config["server_panel_user"],
                       "password": config["server_panel_password"]},
                 timeout=25)

    detail = session.get(f"{base}/control.php?vserverid={TARGET_ID}", timeout=30).text
    codes = [re.sub(r"<[^>]+>", "", c).strip()
             for c in re.findall(r"<code[^>]*>(.*?)</code>", detail, re.S)]
    codes = [c for c in codes if c]

    flat = re.sub(r"<script[^>]*>.*?</script>", " ", detail, flags=re.S)
    flat = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", flat))

    print(f"=== vserverid={TARGET_ID} ===")
    print("code 值:", codes[:10])
    for label, pattern in (
        ("主机名", r"(racknerd-[0-9a-z]+)"),
        ("系统", r"(Ubuntu\s*\d+\.\d+|AlmaLinux\s*\d+|Debian\s*\d+|Rocky\s*\d+)"),
        ("IP", r"(\d{1,3}\.\d{1,3}\.\d{1,3}\.\d{1,3})"),
    ):
        match = re.search(pattern, flat)
        if match:
            print(f"{label}: {match.group(1)}")
    idx = flat.find("User root")
    print("\n凭据段:", flat[max(0, idx - 120): idx + 160] if idx >= 0 else "未找到 'User root'")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

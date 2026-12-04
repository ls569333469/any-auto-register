"""通过面板重启 VPS（POST /control.php + act=reboot）。

用途：清除运行时的 nft 全量 OUTPUT 重定向（该规则会劫持 sshd 回包）。
"""
import re
import sys
import time
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT))

import requests  # noqa: E402

from core.config_store import config_store  # noqa: E402

BASE = "https://ctrl.racknerd.com"
VSERVER = "626658"


def main() -> int:
    config = config_store.get_all()
    session = requests.Session()
    session.proxies = {"http": config["shifter_proxy_url"],
                       "https": config["shifter_proxy_url"]}
    session.headers["User-Agent"] = "Mozilla/5.0"

    page = session.get(BASE + "/login", timeout=25)
    token_match = re.search(r'name="_token"[^>]*value="([^"]+)"', page.text)
    token = token_match.group(1) if token_match else ""
    session.post(BASE + "/login",
                 data={"_token": token,
                       "username": config["server_panel_user"],
                       "password": config["server_panel_password"]},
                 timeout=25)

    detail = session.get(f"{BASE}/control.php?vserverid={VSERVER}", timeout=25).text
    csrf_match = re.search(r'name="_token"[^>]*value="([^"]+)"', detail)
    csrf = csrf_match.group(1) if csrf_match else token

    response = session.post(f"{BASE}/control.php",
                            data={"_token": csrf,
                                  "vserverid": VSERVER,
                                  "act": "reboot",
                                  "tab": "statistics"},
                            timeout=40, allow_redirects=True)
    print("重启请求:", response.status_code, response.url)
    body = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", response.text))
    for keyword in ("reboot", "Rebooting", "successfully", "queued"):
        idx = body.lower().find(keyword.lower())
        if idx >= 0:
            print(f"  [{keyword}] …{body[max(0, idx - 60):idx + 90]}…")
    print("已提交重启，等待 90 秒后可测试 SSH")
    time.sleep(90)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

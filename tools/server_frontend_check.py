"""检查服务器前端（:8000）页面与静态资源是否正常。"""
import re
import sys
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT))

import requests  # noqa: E402

from core.config_store import config_store  # noqa: E402

BASE = "http://107.172.131.101:8000"


def main() -> int:
    config = config_store.get_all()
    proxy = config["shifter_proxy_url"]
    proxies = {"http": proxy, "https": proxy}

    root = requests.get(BASE + "/", proxies=proxies, timeout=25)
    print("GET / ->", root.status_code, len(root.text))
    print(root.text[:420])
    print()

    assets = re.findall(r"(/assets/[A-Za-z0-9._-]+)", root.text)
    print("资源引用:", assets[:6])
    for path in assets[:4]:
        resp = requests.get(BASE + path, proxies=proxies, timeout=30)
        print(f"  {path} -> {resp.status_code} {len(resp.content)} bytes")

    # 顺便验证后端接口
    for api in ("/api/platforms", "/api/accounts?page=1&page_size=5"):
        resp = requests.get(BASE + api, proxies=proxies, timeout=25)
        print(f"  {api} -> {resp.status_code} {resp.text[:120]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

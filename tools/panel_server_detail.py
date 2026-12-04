"""读取面板中指定服务器的详情页，提取真实登录凭据。"""
import re
import sys
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT))

import requests  # noqa: E402

from core.config_store import config_store  # noqa: E402


def main() -> int:
    config = config_store.get_all()
    session = requests.Session()
    proxy = config["shifter_proxy_url"]
    session.proxies = {"http": proxy, "https": proxy}
    session.headers["User-Agent"] = (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/131.0 Safari/537.36")

    base = "https://ctrl.racknerd.com"
    page = session.get(base + "/login", timeout=25)
    csrf = re.search(r'name="_token"[^>]*value="([^"]+)"', page.text).group(1)
    session.post(base + "/login",
                 data={"_token": csrf,
                       "username": config["server_panel_user"],
                       "password": config["server_panel_password"]},
                 timeout=25)

    for path in ("/control.php?vserverid=626658", "/home.php", "/servers/626658"):
        response = session.get(base + path, timeout=25)
        print(f"=== GET {path} -> {response.status_code} ({len(response.text)}) ===")
        if response.status_code != 200:
            continue
        text = re.sub(r"<script[^>]*>.*?</script>", " ", response.text, flags=re.S)
        codes = re.findall(r"<code[^>]*>(.*?)</code>", text, re.S)
        print("  code 值:")
        for item in codes[:10]:
            value = re.sub(r"<[^>]+>", "", item).strip()
            if value:
                print("   ", value[:48])
        flat = re.sub(r"<[^>]+>", " ", text)
        flat = re.sub(r"\s+", " ", flat)
        for keyword in ("Root", "Password", "Username", "root", "SSH"):
            idx = flat.find(keyword)
            if idx >= 0:
                print(f"  [{keyword}] …{flat[max(0, idx - 60):idx + 90]}…")
        Path(f"D:/systemCache/panel_{path.strip('/').replace('?', '_').replace('=', '_')}.html").write_text(
            response.text, encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

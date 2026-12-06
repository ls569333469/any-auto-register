"""验证线上托管的 bundle 中是否包含 mail.td 选项。"""
import re

import requests

NO = {"http": None, "https": None}


def main() -> int:
    home = requests.get("http://127.0.0.1:8000/", timeout=20, proxies=NO)
    print("首页状态:", home.status_code)
    match = re.search(r"index-[A-Za-z0-9_-]+\.js", home.text)
    if not match:
        print("未找到 bundle 引用")
        return 1
    name = match.group(0)
    print("线上 bundle:", name)
    js = requests.get("http://127.0.0.1:8000/assets/" + name, timeout=30, proxies=NO).text
    print("含 'mail.td' 出现次数:", js.count("mail.td"))
    print("含 'mailtd'  出现次数:", js.count("mailtd"))
    print("含 'YYDS Mail / MaliAPI':", js.count("YYDS Mail / MaliAPI"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

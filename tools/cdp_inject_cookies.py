"""用 CDP 把 Facebook cookie 注入设备 Chrome，跳过登录。

CDP 的 Network.setCookie 直接写 cookie，不走登录流程，也就不会触发人机验证。
"""
import base64
import json
import sys
import time
from pathlib import Path

PROJECT = Path(r"D:/Axiangmu/Snow Auto Register")
sys.path.insert(0, str(PROJECT))

import requests  # noqa: E402
import websocket  # noqa: E402

NO_PROXY = {"http": None, "https": None}
CDP = "http://127.0.0.1:9222"

COOKIES_B64 = (
    "eyJjb29raWVzIjpbeyJkb21haW4iOiIuZmFjZWJvb2suY29tIiwiZXhwaXJlcyI6MTgyNzcwNDc2NywiaHR0cE9ubHkiOmZhbHNlLCJuYW1lIjoiZGF0ciIsInBhdGgiOiIvIiwicHJpb3JpdHkiOiJNZWRpdW0iLCJzYW1lUGFydHkiOmZhbHNlLCJzYW1lU2l0ZSI6Ik5vbmUiLCJzZWN1cmUiOnRydWUsInNlc3Npb24iOmZhbHNlLCJzaXplIjoyOSwic291cmNlUG9ydCI6NDQzLCJzb3VyY2VTY2hlbWUiOiJTZWN1cmUiLCJ2YWx1ZSI6ImFFc1BhMXgxOUotUWpobHhfUUlJRnR6SSJ9LHsiZG9tYWluIjoiLmZhY2Vib29rLmNvbSIsImV4cGlyZXMiOjE4Mjc3MDQ3NjcsImh0dHBPbmx5IjpmYWxzZSwibmFtZSI6InNiIiwicGF0aCI6Ii8iLCJwcmlvcml0eSI6Ik1lZGl1bSIsInNhbWVQYXJ0eSI6ZmFsc2UsInNhbWVTaXRlIjoiTm9uZSIsInNlY3VyZSI6dHJ1ZSwic2Vzc2lvbiI6ZmFsc2UsInNpemUiOjI3LCJzb3VyY2VQb3J0Ijo0NDMsInNvdXJjZVNjaGVtZSI6IlNlY3VyZSIsInZhbHVlIjoiYUVzUGE2RmFJTTZzSVZfYlpGLVI5UXp3In0seyJkb21haW4iOiIuZmFjZWJvb2suY29tIiwiZXhwaXJlcyI6MTgyNzcwNDc2NywiaHR0cE9ubHkiOmZhbHNlLCJuYW1lIjoibV9waXhlbF9yYXRpbyIsInBhdGgiOiIvIiwicHJpb3JpdHkiOiJNZWRpdW0iLCJzYW1lUGFydHkiOmZhbHNlLCJzYW1lU2l0ZSI6Ik5vbmUiLCJzZWN1cmUiOnRydWUsInNlc3Npb24iOmZhbHNlLCJzaXplIjoxNSwic291cmNlUG9ydCI6NDQzLCJzb3VyY2VTY2hlbWUiOiJTZWN1cmUiLCJ2YWx1ZSI6IjMifSx7ImRvbWFpbiI6Ii5mYWNlYm9vay5jb20iLCJleHBpcmVzIjoxODI3NzA0NzY3LCJodHRwT25seSI6ZmFsc2UsIm5hbWUiOiJ3ZCIsInBhdGgiOiIvIiwicHJpb3JpdHkiOiJNZWRpdW0iLCJzYW1lUGFydHkiOmZhbHNlLCJzYW1lU2l0ZSI6Ik5vbmUiLCJzZWN1cmUiOnRydWUsInNlc3Npb24iOmZhbHNlLCJzaXplIjoxMCwic291cmNlUG9ydCI6NDQzLCJzb3VyY2VTY2hlbWUiOiJTZWN1cmUiLCJ2YWx1ZSI6IjQwN3g5MDQifSx7ImRvbWFpbiI6Ii5mYWNlYm9vay5jb20iLCJleHBpcmVzIjoxODI3NzA0NzY3LCJodHRwT25seSI6ZmFsc2UsIm5hbWUiOiJjX3VzZXIiLCJwYXRoIjoiLyIsInByaW9yaXR5IjoiTWVkaXVtIiwic2FtZVBhcnR5IjpmYWxzZSwic2FtZVNpdGUiOiJOb25lIiwic2VjdXJlIjp0cnVlLCJzZXNzaW9uIjpmYWxzZSwic2l6ZSI6MjEsInNvdXJjZVBvcnQiOjQ0Mywic291cmNlU2NoZW1lIjoiU2VjdXJlIiwidmFsdWUiOiI2MTU5NjkxMjU2OTc4OCJ9LHsiZG9tYWluIjoiLmZhY2Vib29rLmNvbSIsImV4cGlyZXMiOjE4Mjc3MDQ3NjcsImh0dHBPbmx5IjpmYWxzZSwibmFtZSI6InhzIiwicGF0aCI6Ii8iLCJwcmlvcml0eSI6Ik1lZGl1bSIsInNhbWVQYXJ0eSI6ZmFsc2UsInNhbWVTaXRlIjoiTm9uZSIsInNlY3VyZSI6dHJ1ZSwic2Vzc2lvbiI6ZmFsc2UsInNpemUiOjQ5LCJzb3VyY2VQb3J0Ijo0NDMsInNvdXJjZVNjaGVtZSI6IlNlY3VyZSIsInZhbHVlIjoiNDIlM0F5eW12OEZJY3ZxdFgtZyUzQTIlM0ExNzk2MTY0NDc3JTNBLTElM0EtMSJ9LHsiZG9tYWluIjoiLmZhY2Vib29rLmNvbSIsImV4cGlyZXMiOjE4Mjc3MDQ3NjcsImh0dHBPbmx5IjpmYWxzZSwibmFtZSI6ImZyIiwicGF0aCI6Ii8iLCJwcmlvcml0eSI6Ik1lZGl1bSIsInNhbWVQYXJ0eSI6ZmFsc2UsInNhbWVTaXRlIjoiTm9uZSIsInNlY3VyZSI6dHJ1ZSwic2Vzc2lvbiI6ZmFsc2UsInNpemUiOjEyMywic291cmNlUG9ydCI6NDQzLCJzb3VyY2VTY2hlbWUiOiJTZWN1cmUiLCJ2YWx1ZSI6IjBvVkdZcVk5OXAwdnFEZTQwLkFXZUJ2MVJYZmp4WWs5bXJSY1MxUGdocGV1cW05cnBQaGh0dWhYOVRkU0JLc0NkMm1jUS5CckQwdG8uLkFBQS4wLjAuQnJEMHVDLkFXZVRCR011MzNTNlNVeE9WRHdpNmQ2R2JmZyJ9LHsiZG9tYWluIjoiLmZhY2Vib29rLmNvbSIsImV4cGlyZXMiOjE4Mjc3MDQ3NjcsImh0dHBPbmx5IjpmYWxzZSwibmFtZSI6ImxvY2FsZSIsInBhdGgiOiIvIiwicHJpb3JpdHkiOiJNZWRpdW0iLCJzYW1lUGFydHkiOmZhbHNlLCJzYW1lU2l0ZSI6Ik5vbmUiLCJzZWN1cmUiOnRydWUsInNlc3Npb24iOmZhbHNlLCJzaXplIjoxMiwic291cmNlUG9ydCI6NDQzLCJzb3VyY2VTY2hlbWUiOiJTZWN1cmUiLCJ2YWx1ZSI6ImVuX1VTIn0seyJkb21haW4iOiIuZmFjZWJvb2suY29tIiwiZXhwaXJlcyI6MTgyNzcwNDc2NywiaHR0cE9ubHkiOmZhbHNlLCJuYW1lIjoicGFzIiwicGF0aCI6Ii8iLCJwcmlvcml0eSI6Ik1lZGl1bSIsInNhbWVQYXJ0eSI6ZmFsc2UsInNhbWVTaXRlIjoiTm9uZSIsInNlY3VyZSI6dHJ1ZSwic2Vzc2lvbiI6ZmFsc2UsInNpemUiOjMxLCJzb3VyY2VQb3J0Ijo0NDMsInNvdXJjZVNjaGVtZSI6IlNlY3VyZSIsInZhbHVlIjoiNjE1OTY5MTI1Njk3ODglM0E4N0Q1TDlTQk12In0seyJkb21haW4iOiIuZmFjZWJvb2suY29tIiwiZXhwaXJlcyI6MTgyNzcwNDc2NywiaHR0cE9ubHkiOmZhbHNlLCJuYW1lIjoid2xfY2J2IiwicGF0aCI6Ii8iLCJwcmlvcml0eSI6Ik1lZGl1bSIsInNhbWVQYXJ0eSI6ZmFsc2UsInNhbWVTaXRlIjoiTm9uZSIsInNlY3VyZSI6dHJ1ZSwic2Vzc2lvbiI6ZmFsc2UsInNpemUiOjU4LCJzb3VyY2VQb3J0Ijo0NDMsInNvdXJjZVNjaGVtZSI6IlNlY3VyZSIsInZhbHVlIjoidjIlM0JjbGllbnRfdmVyc2lvbiUzQTMzNzglM0J0aW1lc3RhbXAlM0ExNzk2MTY0NDgyIn0seyJkb21haW4iOiIuZmFjZWJvb2suY29tIiwiZXhwaXJlcyI6MTgyNzcwNDc2NywiaHR0cE9ubHkiOmZhbHNlLCJuYW1lIjoicHNfbCIsInBhdGgiOiIvIiwicHJpb3JpdHkiOiJNZWRpdW0iLCJzYW1lUGFydHkiOmZhbHNlLCJzYW1lU2l0ZSI6Ik5vbmUiLCJzZWN1cmUiOnRydWUsInNlc3Npb24iOmZhbHNlLCJzaXplIjo2LCJzb3VyY2VQb3J0Ijo0NDMsInNvdXJjZVNjaGVtZSI6IlNlY3VyZSIsInZhbHVlIjoiMSJ9LHsiZG9tYWluIjoiLmZhY2Vib29rLmNvbSIsImV4cGlyZXMiOjE4Mjc3MDQ3NjcsImh0dHBPbmx5IjpmYWxzZSwibmFtZSI6InBzX24iLCJwYXRoIjoiLyIsInByaW9yaXR5IjoiTWVkaXVtIiwic2FtZVBhcnR5IjpmYWxzZSwic2FtZVNpdGUiOiJOb25lIiwic2VjdXJlIjp0cnVlLCJzZXNzaW9uIjpmYWxzZSwic2l6ZSI6Niwic291cmNlUG9ydCI6NDQzLCJzb3VyY2VTY2hlbWUiOiJTZWN1cmUiLCJ2YWx1ZSI6IjEifSx7ImRvbWFpbiI6Ii5mYWNlYm9vay5jb20iLCJleHBpcmVzIjoxODI3NzA0NzY3LCJodHRwT25seSI6ZmFsc2UsIm5hbWUiOiJmYmxfc3QiLCJwYXRoIjoiLyIsInByaW9yaXR5IjoiTWVkaXVtIiwic2FtZVBhcnR5IjpmYWxzZSwic2FtZVNpdGUiOiJOb25lIiwic2VjdXJlIjp0cnVlLCJzZXNzaW9uIjpmYWxzZSwic2l6ZSI6MzEsInNvdXJjZVBvcnQiOjQ0Mywic291cmNlU2NoZW1lIjoiU2VjdXJlIiwidmFsdWUiOiIxMDA0MTYyNzYlM0JUJTNBMjk5MzYwNzQifSx7ImRvbWFpbiI6Ii5mYWNlYm9vay5jb20iLCJleHBpcmVzIjoxODI3NzA0NzY3LCJodHRwT25seSI6ZmFsc2UsIm5hbWUiOiJ2cGQiLCJwYXRoIjoiLyIsInByaW9yaXR5IjoiTWVkaXVtIiwic2FtZVBhcnR5IjpmYWxzZSwic2FtZVNpdGUiOiJOb25lIiwic2VjdXJlIjp0cnVlLCJzZXNzaW9uIjpmYWxzZSwic2l6ZSI6MTgsInNvdXJjZVBvcnQiOjQ0Mywic291cmNlU2NoZW1lIjoiU2VjdXJlIiwidmFsdWUiOiJ2MSUzQjcyMHg0MDZ4MyJ9XX0="
)


def pages() -> list:
    return requests.get(CDP + "/json", timeout=12, proxies=NO_PROXY).json()


class Cdp:
    def __init__(self, page: dict):
        self.ws = websocket.create_connection(page["webSocketDebuggerUrl"],
                                              timeout=30, suppress_origin=True)
        self._id = 0

    def call(self, method: str, params: dict | None = None) -> dict:
        self._id += 1
        self.ws.send(json.dumps({"id": self._id, "method": method,
                                 "params": params or {}}))
        deadline = time.time() + 20
        while time.time() < deadline:
            data = json.loads(self.ws.recv())
            if data.get("id") == self._id:
                return data
        return {}

    def close(self):
        self.ws.close()


def main() -> int:
    cookies = json.loads(base64.b64decode(COOKIES_B64))["cookies"]
    print(f"待注入 cookie: {len(cookies)} 个\n")

    # 找一个 facebook 页面
    page = None
    for p in pages():
        if "facebook" in (p.get("url") or "").lower():
            page = p
            break
    if not page:
        print("没有 facebook 页面，先开一个")
        return 1
    print(f"目标页面: {page.get('title', '')[:40]}  {page.get('url')[:60]}")

    c = Cdp(page)
    c.call("Network.enable")

    ok = 0
    fail = 0
    for ck in cookies:
        name = ck["name"]
        param = {
            "name": name,
            "value": ck["value"],
            "domain": ck.get("domain") or ".facebook.com",
            "path": ck.get("path") or "/",
            "secure": bool(ck.get("secure")),
            "httpOnly": bool(ck.get("httpOnly")),
        }
        exp = ck.get("expires")
        if exp and exp > 0:
            param["expires"] = exp
        res = c.call("Network.setCookie", param)
        if (res.get("result") or {}).get("success"):
            ok += 1
        else:
            fail += 1
            print(f"  ✗ {name}: {json.dumps(res.get('error') or res, ensure_ascii=False)[:100]}")
    print(f"\n注入成功 {ok} / 失败 {fail}")

    # 验证：读回 cookie
    got = c.call("Network.getAllCookies", {})
    all_ck = ((got.get("result") or {}).get("cookies")) or []
    fb_ck = [x["name"] for x in all_ck if "facebook" in (x.get("domain") or "")]
    print(f"页面当前 facebook cookie: {sorted(set(fb_ck))}")

    # 刷新看是否已登录
    print("\n刷新页面…")
    c.call("Page.enable")
    c.call("Page.reload", {"ignoreCache": False})
    time.sleep(8)

    js = """(() => ({url: location.href.slice(0,110), title: document.title,
            text: (document.body?document.body.innerText:'').slice(0,250)}))()"""
    c._id += 1
    c.ws.send(json.dumps({"id": c._id, "method": "Runtime.evaluate",
                          "params": {"expression": js, "returnByValue": True}}))
    deadline = time.time() + 20
    while time.time() < deadline:
        data = json.loads(c.ws.recv())
        if data.get("id") == c._id:
            val = (data.get("result") or {}).get("result", {}).get("value") or {}
            print(f"  URL  : {val.get('url')}")
            print(f"  Title: {val.get('title')}")
            print(f"  Text : {val.get('text', '')[:200]}")
            break
    c.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

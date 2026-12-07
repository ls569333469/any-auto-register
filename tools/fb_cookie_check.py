"""验证 FB 账号 cookie 并提取邮箱 / 基本信息。

用 cookie 访问 mbasic.facebook.com（轻量版，好解析）。
"""
import base64
import json
import re
import sys
from pathlib import Path

PROJECT = Path(r"D:/Axiangmu/Snow Auto Register")
sys.path.insert(0, str(PROJECT))

import requests  # noqa: E402

NO_PROXY = {"http": None, "https": None}

COOKIE_B64 = (
    "eyJjb29raWVzIjpbeyJkb21haW4iOiIuZmFjZWJvb2suY29tIiwiZXhwaXJlcyI6MTgyNzcwNDc2NywiaHR0cE9ubHkiOmZhbHNlLCJuYW1lIjoiZGF0ciIsInBhdGgiOiIvIiwicHJpb3JpdHkiOiJNZWRpdW0iLCJzYW1lUGFydHkiOmZhbHNlLCJzYW1lU2l0ZSI6Ik5vbmUiLCJzZWN1cmUiOnRydWUsInNlc3Npb24iOmZhbHNlLCJzaXplIjoyOSwic291cmNlUG9ydCI6NDQzLCJzb3VyY2VTY2hlbWUiOiJTZWN1cmUiLCJ2YWx1ZSI6ImFFc1BhMXgxOUotUWpobHhfUUlJRnR6SSJ9LHsiZG9tYWluIjoiLmZhY2Vib29rLmNvbSIsImV4cGlyZXMiOjE4Mjc3MDQ3NjcsImh0dHBPbmx5IjpmYWxzZSwibmFtZSI6InNiIiwicGF0aCI6Ii8iLCJwcmlvcml0eSI6Ik1lZGl1bSIsInNhbWVQYXJ0eSI6ZmFsc2UsInNhbWVTaXRlIjoiTm9uZSIsInNlY3VyZSI6dHJ1ZSwic2Vzc2lvbiI6ZmFsc2UsInNpemUiOjI3LCJzb3VyY2VQb3J0Ijo0NDMsInNvdXJjZVNjaGVtZSI6IlNlY3VyZSIsInZhbHVlIjoiYUVzUGE2RmFJTTZzSVZfYlpGLVI5UXp3In0seyJkb21haW4iOiIuZmFjZWJvb2suY29tIiwiZXhwaXJlcyI6MTgyNzcwNDc2NywiaHR0cE9ubHkiOmZhbHNlLCJuYW1lIjoibV9waXhlbF9yYXRpbyIsInBhdGgiOiIvIiwicHJpb3JpdHkiOiJNZWRpdW0iLCJzYW1lUGFydHkiOmZhbHNlLCJzYW1lU2l0ZSI6Ik5vbmUiLCJzZWN1cmUiOnRydWUsInNlc3Npb24iOmZhbHNlLCJzaXplIjoxNSwic291cmNlUG9ydCI6NDQzLCJzb3VyY2VTY2hlbWUiOiJTZWN1cmUiLCJ2YWx1ZSI6IjMifSx7ImRvbWFpbiI6Ii5mYWNlYm9vay5jb20iLCJleHBpcmVzIjoxODI3NzA0NzY3LCJodHRwT25seSI6ZmFsc2UsIm5hbWUiOiJ3ZCIsInBhdGgiOiIvIiwicHJpb3JpdHkiOiJNZWRpdW0iLCJzYW1lUGFydHkiOmZhbHNlLCJzYW1lU2l0ZSI6Ik5vbmUiLCJzZWN1cmUiOnRydWUsInNlc3Npb24iOmZhbHNlLCJzaXplIjoxMCwic291cmNlUG9ydCI6NDQzLCJzb3VyY2VTY2hlbWUiOiJTZWN1cmUiLCJ2YWx1ZSI6IjQwN3g5MDQifSx7ImRvbWFpbiI6Ii5mYWNlYm9vay5jb20iLCJleHBpcmVzIjoxODI3NzA0NzY3LCJodHRwT25seSI6ZmFsc2UsIm5hbWUiOiJjX3VzZXIiLCJwYXRoIjoiLyIsInByaW9yaXR5IjoiTWVkaXVtIiwic2FtZVBhcnR5IjpmYWxzZSwic2FtZVNpdGUiOiJOb25lIiwic2VjdXJlIjp0cnVlLCJzZXNzaW9uIjpmYWxzZSwic2l6ZSI6MjEsInNvdXJjZVBvcnQiOjQ0Mywic291cmNlU2NoZW1lIjoiU2VjdXJlIiwidmFsdWUiOiI2MTU5NjkxMjU2OTc4OCJ9LHsiZG9tYWluIjoiLmZhY2Vib29rLmNvbSIsImV4cGlyZXMiOjE4Mjc3MDQ3NjcsImh0dHBPbmx5IjpmYWxzZSwibmFtZSI6InhzIiwicGF0aCI6Ii8iLCJwcmlvcml0eSI6Ik1lZGl1bSIsInNhbWVQYXJ0eSI6ZmFsc2UsInNhbWVTaXRlIjoiTm9uZSIsInNlY3VyZSI6dHJ1ZSwic2Vzc2lvbiI6ZmFsc2UsInNpemUiOjQ5LCJzb3VyY2VQb3J0Ijo0NDMsInNvdXJjZVNjaGVtZSI6IlNlY3VyZSIsInZhbHVlIjoiNDIlM0F5eW12OEZJY3ZxdFgtZyUzQTIlM0ExNzk2MTY0NDc3JTNBLTElM0EtMSJ9LHsiZG9tYWluIjoiLmZhY2Vib29rLmNvbSIsImV4cGlyZXMiOjE4Mjc3MDQ3NjcsImh0dHBPbmx5IjpmYWxzZSwibmFtZSI6ImZyIiwicGF0aCI6Ii8iLCJwcmlvcml0eSI6Ik1lZGl1bSIsInNhbWVQYXJ0eSI6ZmFsc2UsInNhbWVTaXRlIjoiTm9uZSIsInNlY3VyZSI6dHJ1ZSwic2Vzc2lvbiI6ZmFsc2UsInNpemUiOjEyMywic291cmNlUG9ydCI6NDQzLCJzb3VyY2VTY2hlbWUiOiJTZWN1cmUiLCJ2YWx1ZSI6IjBvVkdZcVk5OXAwdnFEZTQwLkFXZUJ2MVJYZmp4WWs5bXJSY1MxUGdocGV1cW05cnBQaGh0dWhYOVRkU0JLc0NkMm1jUS5CckQwdG8uLkFBQS4wLjAuQnJEMHVDLkFXZVRCR011MzNTNlNVeE9WRHdpNmQ2R2JmZyJ9LHsiZG9tYWluIjoiLmZhY2Vib29rLmNvbSIsImV4cGlyZXMiOjE4Mjc3MDQ3NjcsImh0dHBPbmx5IjpmYWxzZSwibmFtZSI6ImxvY2FsZSIsInBhdGgiOiIvIiwicHJpb3JpdHkiOiJNZWRpdW0iLCJzYW1lUGFydHkiOmZhbHNlLCJzYW1lU2l0ZSI6Ik5vbmUiLCJzZWN1cmUiOnRydWUsInNlc3Npb24iOmZhbHNlLCJzaXplIjoxMiwic291cmNlUG9ydCI6NDQzLCJzb3VyY2VTY2hlbWUiOiJTZWN1cmUiLCJ2YWx1ZSI6ImVuX1VTIn0seyJkb21haW4iOiIuZmFjZWJvb2suY29tIiwiZXhwaXJlcyI6MTgyNzcwNDc2NywiaHR0cE9ubHkiOmZhbHNlLCJuYW1lIjoicGFzIiwicGF0aCI6Ii8iLCJwcmlvcml0eSI6Ik1lZGl1bSIsInNhbWVQYXJ0eSI6ZmFsc2UsInNhbWVTaXRlIjoiTm9uZSIsInNlY3VyZSI6dHJ1ZSwic2Vzc2lvbiI6ZmFsc2UsInNpemUiOjMxLCJzb3VyY2VQb3J0Ijo0NDMsInNvdXJjZVNjaGVtZSI6IlNlY3VyZSIsInZhbHVlIjoiNjE1OTY5MTI1Njk3ODglM0E4N0Q1TDlTQk12In0seyJkb21haW4iOiIuZmFjZWJvb2suY29tIiwiZXhwaXJlcyI6MTgyNzcwNDc2NywiaHR0cE9ubHkiOmZhbHNlLCJuYW1lIjoid2xfY2J2IiwicGF0aCI6Ii8iLCJwcmlvcml0eSI6Ik1lZGl1bSIsInNhbWVQYXJ0eSI6ZmFsc2UsInNhbWVTaXRlIjoiTm9uZSIsInNlY3VyZSI6dHJ1ZSwic2Vzc2lvbiI6ZmFsc2UsInNpemUiOjU4LCJzb3VyY2VQb3J0Ijo0NDMsInNvdXJjZVNjaGVtZSI6IlNlY3VyZSIsInZhbHVlIjoidjIlM0JjbGllbnRfdmVyc2lvbiUzQTMzNzglM0J0aW1lc3RhbXAlM0ExNzk2MTY0NDgyIn0seyJkb21haW4iOiIuZmFjZWJvb2suY29tIiwiZXhwaXJlcyI6MTgyNzcwNDc2NywiaHR0cE9ubHkiOmZhbHNlLCJuYW1lIjoicHNfbCIsInBhdGgiOiIvIiwicHJpb3JpdHkiOiJNZWRpdW0iLCJzYW1lUGFydHkiOmZhbHNlLCJzYW1lU2l0ZSI6Ik5vbmUiLCJzZWN1cmUiOnRydWUsInNlc3Npb24iOmZhbHNlLCJzaXplIjo2LCJzb3VyY2VQb3J0Ijo0NDMsInNvdXJjZVNjaGVtZSI6IlNlY3VyZSIsInZhbHVlIjoiMSJ9LHsiZG9tYWluIjoiLmZhY2Vib29rLmNvbSIsImV4cGlyZXMiOjE4Mjc3MDQ3NjcsImh0dHBPbmx5IjpmYWxzZSwibmFtZSI6InBzX24iLCJwYXRoIjoiLyIsInByaW9yaXR5IjoiTWVkaXVtIiwic2FtZVBhcnR5IjpmYWxzZSwic2FtZVNpdGUiOiJOb25lIiwic2VjdXJlIjp0cnVlLCJzZXNzaW9uIjpmYWxzZSwic2l6ZSI6Niwic291cmNlUG9ydCI6NDQzLCJzb3VyY2VTY2hlbWUiOiJTZWN1cmUiLCJ2YWx1ZSI6IjEifSx7ImRvbWFpbiI6Ii5mYWNlYm9vay5jb20iLCJleHBpcmVzIjoxODI3NzA0NzY3LCJodHRwT25seSI6ZmFsc2UsIm5hbWUiOiJmYmxfc3QiLCJwYXRoIjoiLyIsInByaW9yaXR5IjoiTWVkaXVtIiwic2FtZVBhcnR5IjpmYWxzZSwic2FtZVNpdGUiOiJOb25lIiwic2VjdXJlIjp0cnVlLCJzZXNzaW9uIjpmYWxzZSwic2l6ZSI6MzEsInNvdXJjZVBvcnQiOjQ0Mywic291cmNlU2NoZW1lIjoiU2VjdXJlIiwidmFsdWUiOiIxMDA0MTYyNzYlM0JUJTNBMjk5MzYwNzQifSx7ImRvbWFpbiI6Ii5mYWNlYm9vay5jb20iLCJleHBpcmVzIjoxODI3NzA0NzY3LCJodHRwT25seSI6ZmFsc2UsIm5hbWUiOiJ2cGQiLCJwYXRoIjoiLyIsInByaW9yaXR5IjoiTWVkaXVtIiwic2FtZVBhcnR5IjpmYWxzZSwic2FtZVNpdGUiOiJOb25lIiwic2VjdXJlIjp0cnVlLCJzZXNzaW9uIjpmYWxzZSwic2l6ZSI6MTgsInNvdXJjZVBvcnQiOjQ0Mywic291cmNlU2NoZW1lIjoiU2VjdXJlIiwidmFsdWUiOiJ2MSUzQjcyMHg0MDZ4MyJ9XX0="
)


def cookies_from_b64(b64: str) -> dict:
    data = json.loads(base64.b64decode(b64))
    return {c["name"]: c["value"] for c in data["cookies"]}


def main() -> int:
    jar = cookies_from_b64(COOKIE_B64)
    uid = jar.get("c_user", "")
    print(f"c_user = {uid}")
    print(f"cookie 项 = {', '.join(sorted(jar))}\n")

    headers = {
        "User-Agent": ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                       "AppleWebKit/537.36 (KHTML, like Gecko) "
                       "Chrome/131.0.0.0 Safari/537.36"),
        "Accept-Language": "en-US,en;q=0.9",
    }

    # 1) 验证登录态
    print("=" * 66)
    print("1) 验证登录态：GET https://mbasic.facebook.com/settings")
    print("=" * 66)
    r = requests.get("https://mbasic.facebook.com/settings", cookies=jar,
                     headers=headers, timeout=30, proxies=NO_PROXY,
                     allow_redirects=True)
    print(f"  HTTP {r.status_code}  final_url={r.url[:90]}")
    body = r.text
    if "login" in r.url.lower() and "settings" not in r.url.lower():
        print("  ❌ 未登录（被重定向到登录页）")
        return 0
    print(f"  页面长度 {len(body)}")

    # 2) 抓邮箱
    print()
    print("=" * 66)
    print("2) 提取邮箱")
    print("=" * 66)
    emails = sorted(set(re.findall(r"[\w.+-]+@[\w-]+\.[\w.]+", body)))
    emails = [e for e in emails if "facebook" not in e.lower()
              and "example" not in e.lower()]
    if emails:
        for e in emails[:5]:
            print(f"  ✅ {e}")
    else:
        print("  settings 页没直接给邮箱，试 /settings?tab=account")

    # 3) 抓名字
    m = re.search(r"<title>([^<]+)</title>", body)
    if m:
        print(f"\n  页面标题: {m.group(1)[:70]}")

    # 4) 尝试账号中心
    print()
    print("=" * 66)
    print("3) 账号中心联系方式")
    print("=" * 66)
    r2 = requests.get("https://accountscenter.facebook.com/personal_info/contact_points",
                      cookies=jar, headers=headers, timeout=30,
                      proxies=NO_PROXY, allow_redirects=True)
    print(f"  HTTP {r2.status_code}  final_url={r2.url[:90]}")
    em2 = sorted(set(re.findall(r"[\w.+-]+@[\w-]+\.[\w.]+", r2.text)))
    em2 = [e for e in em2 if "facebook" not in e.lower()][:5]
    for e in em2:
        print(f"  ✅ {e}")
    if not em2:
        print("  （这个页面是 JS 渲染，直接抓不到）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

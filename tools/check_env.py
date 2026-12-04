"""检查 .env 中 server_password 的原始形态（不打印明文）。"""
from pathlib import Path

raw = Path(r"D:/Axiangmu/Snow Auto Register/.env").read_text(encoding="utf-8")
for line in raw.splitlines():
    if not line.startswith("server_"):
        continue
    key, _, value = line.partition("=")
    if key == "server_password":
        print("server_password:")
        print("  长度      =", len(value))
        print("  含首尾空格=", value != value.strip())
        print("  首字符    =", repr(value[:1]))
        print("  末字符    =", repr(value[-1:]))
        print("  含单引号  =", "'" in value)
        print("  含双引号  =", '"' in value)
        print("  字母数    =", sum(ch.isalpha() for ch in value))
        print("  数字数    =", sum(ch.isdigit() for ch in value))
        print("  符号数    =", sum(not ch.isalnum() for ch in value))
    else:
        print(f"{key} = {value!r}")

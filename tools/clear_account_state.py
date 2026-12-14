# -*- coding: utf-8 -*-
"""0.2 清理上一账号的登录态与 VM 数据（备份后逐文件删除，绝不 pm clear）。"""
import subprocess
import tarfile
import time
from pathlib import Path

SERIAL = "127.0.0.1:16416"
PKG = "com.facebook.aura"
PREFS = f"/data/data/{PKG}/app_light_prefs/{PKG}"
STAMP = time.strftime("%Y%m%dT%H%M%S")
BACKUP = Path("outputs/device-reset") / STAMP

# 身份级（安装级标识）
IDENTITY = [
    "permanent:aura_device",
    "permanent:saved_aymh_info",
    "permanent:hatch_attribution",
    "permanent:native_login_remembered_accounts",
    "permanent:native_login_one_tap",
]
# 账号登录态
SESSION = [
    "device:user_ids",
    "device:aura_user_session",
    "device:user_session_store",
    "device:meta_token_storage",
    "device:aura_user_data_fetch",
]


def adb(*args, timeout=90):
    p = subprocess.run(["adb", "-s", SERIAL, *args], capture_output=True,
                       text=True, encoding="utf-8", errors="replace", timeout=timeout)
    return p.returncode, (p.stdout or "") + (p.stderr or "")


def sh(cmd, timeout=90):
    return adb("shell", f"su -c '{cmd}'", timeout=timeout)


def main() -> int:
    BACKUP.mkdir(parents=True, exist_ok=True)

    # 1) 列出当前所有 prefs
    code, listing = sh(f"ls {PREFS}")
    files = [n for n in listing.split() if n and not n.startswith("su:")]
    print(f"当前 prefs 文件数: {len(files)}")

    # 2) 分类：账号作用域（<uid>:*）与 VM 作用域（vm_*:*）全部清
    targets = list(IDENTITY) + list(SESSION)
    for name in files:
        if name.startswith("vm_") and ":" in name:
            targets.append(name)          # vm_<uuid>:xxx / vm_default:xxx
        elif ":" in name and not name.startswith(("device:", "permanent:")):
            targets.append(name)          # <uid>:xxx 账号作用域
    targets = sorted(set(t for t in targets if t in files))
    print(f"将清理 {len(targets)} 个文件")

    # 3) 备份（整目录打包，失败不阻断删除判断）
    tar_path = BACKUP / "prefs-before.tar"
    code, out = sh(f"cd {PREFS} && tar -cf /data/local/tmp/prefs-before.tar . 2>/dev/null; echo done")
    code2, out2 = adb("pull", "/data/local/tmp/prefs-before.tar", str(tar_path))
    backed = tar_path.exists() and tar_path.stat().st_size > 0
    print(f"备份: {'✅ ' + str(tar_path) + ' (' + str(tar_path.stat().st_size) + ' 字节)' if backed else '❌ 失败，已中止'}")
    if not backed:
        return 1

    # 4) 停 App 再删，避免运行中回写
    adb("shell", f"am force-stop {PKG}")
    time.sleep(1)

    deleted, failed = [], []
    for name in targets:
        code, _ = sh(f"rm -f {PREFS}/{name}")
        code2, check = sh(f"test -f {PREFS}/{name} && echo EXISTS || echo GONE")
        if "GONE" in check:
            deleted.append(name)
        else:
            failed.append(name)

    print(f"删除成功 {len(deleted)} 个，失败 {len(failed)} 个")
    for n in failed:
        print(f"  ❌ {n}")

    # 5) 复核
    code, listing2 = sh(f"ls {PREFS}")
    left = [n for n in listing2.split() if n and not n.startswith("su:")]
    leftover = [n for n in left if n in set(targets)]
    print()
    print(f"清理后文件数: {len(left)}")
    print(f"目标残留: {leftover if leftover else '✅ 无'}")
    print(f"关键检查 device:user_ids → {'❌ 仍存在' if 'device:user_ids' in left else '✅ 已删'}")
    vm_left = [n for n in left if n.startswith('vm_')]
    print(f"VM 相关残留: {len(vm_left)} 个 {vm_left[:3] if vm_left else ''}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

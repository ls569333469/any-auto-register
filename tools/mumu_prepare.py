# -*- coding: utf-8 -*-
"""MuMu 注册前置一键准备（P76 阶段 0 的 0.1–0.5）。

    python tools/mumu_prepare.py                 # 完整执行 0.1–0.5
    python tools/mumu_prepare.py --only 0.2,0.3  # 只做指定步骤
    python tools/mumu_prepare.py --keep-identity # 不换设备身份，只清数据

每一步都可单独跑；失败即停并打印原因。
"""
from __future__ import annotations

import argparse
import json
import random
import string
import subprocess
import sys
import tarfile
import time
from pathlib import Path

SERIAL = "127.0.0.1:16416"
PKG = "com.facebook.aura"
PREFS = f"/data/data/{PKG}/app_light_prefs/{PKG}"
SID_FILE = Path("outputs/shifter-session.txt")
MUMU = Path(r"D:\软件目录\MuMuPlayer\nx_main\MuMuManager.exe")
FORWARD_PORT = 18081
SHIFTER_PORT = 18900

IDENTITY_FILES = (
    "permanent:aura_device",
    "permanent:saved_aymh_info",
    "permanent:hatch_attribution",
    "permanent:native_login_remembered_accounts",
    "permanent:native_login_one_tap",
)
SESSION_FILES = (
    "device:user_ids",
    "device:aura_user_session",
    "device:user_session_store",
    "device:meta_token_storage",
    "device:aura_user_data_fetch",
    # 必须清 vm_ids：否则设备残留旧 VM ID，会被误判成本号已开 VM
    "device:vm_ids",
    "device:hatch_client_cvm_analytics",
    "device:hatch_install_referrer_logger",
    "device:aura_sessionless_mc_fetch",
)

PHONES = [
    ("vivo", "S18 Pro", "V2344A"),
    ("vivo", "V2329A", "V2329A"),
    ("HONOR", "荣耀 50", "NTH-AN00"),
    ("Xiaomi", "Redmi K60", "23013RK75C"),
    ("OPPO", "Find X7", "PHZ110"),
]


def run(cmd, timeout=180):
    p = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8",
                       errors="replace", timeout=timeout)
    return p.returncode, (p.stdout or "") + (p.stderr or "")


def adb(*args, timeout=180):
    return run(["adb", "-s", SERIAL, *args], timeout=timeout)


def sh(cmd, timeout=120):
    return adb("shell", f"su -c '{cmd}'", timeout=timeout)


def mumu(*args, timeout=180):
    """调用 MuMuManager 并尽力解析 JSON；解析失败时把原文放进 raw。"""
    code, out = run([str(MUMU), *args], timeout=timeout)
    text = out.strip()
    start = text.find("{")
    if start >= 0:
        try:
            return json.loads(text[start:])
        except Exception:  # noqa: BLE001
            pass
    return {"raw": text[:300]}


def ok(result) -> bool:
    return isinstance(result, dict) and str(result.get("errcode", "0")) in ("0", "")


def step(title):
    print(f"\n{'=' * 62}\n{title}\n{'=' * 62}")


def new_android_id() -> str:
    return "".join(random.choice("0123456789abcdef") for _ in range(16))


def luhn_imei() -> str:
    base = "86" + "".join(random.choice(string.digits) for _ in range(12))[:12]
    body = base[:14]
    total = 0
    for i, ch in enumerate(body):
        d = int(ch)
        if i % 2 == 1:
            d *= 2
            if d > 9:
                d -= 9
        total += d
    return body + str((10 - total % 10) % 10)


def new_mac() -> str:
    return "08" + "".join(random.choice("0123456789ABCDEF") for _ in range(10))


def new_uuid() -> str:
    h = "".join(random.choice("0123456789abcdef") for _ in range(32))
    return f"{h[:8]}-{h[8:12]}-{h[12:16]}-{h[16:20]}-{h[20:]}"


# ── 0.1 设备身份 ────────────────────────────────────────────
def step_01(index: int) -> bool:
    step("0.1 轮换设备身份（会关机 → 写入 → 重启）")
    android_id, imei, mac = new_android_id(), luhn_imei(), new_mac()
    vdid, oaid = new_uuid(), new_uuid()
    brand, model, miit = random.choice(PHONES)

    print(f"  android_id={android_id}  imei={imei}  mac={mac}")
    print(f"  机型={brand} {model} / {miit}")

    print("  关机…")
    mumu("control", "-v", str(index), "shutdown")
    time.sleep(3)

    cmds = [
        (["simulation", "-v", str(index), "-sk", "android_id", "-sv", android_id], "android_id"),
        (["simulation", "-v", str(index), "-sk", "imei", "-sv", imei], "imei"),
        (["simulation", "-v", str(index), "-sk", "mac_address", "-sv", mac], "mac"),
        (["simulation", "-v", str(index), "-sk", "vdid", "-sv", vdid], "vdid"),
        (["simulation", "-v", str(index), "-sk", "oaid", "-sv", oaid], "oaid"),
        # 注意：setting 用 -k/-val，不是 -sk/-sv（后者报 not handle cmd）
        (["setting", "-v", str(index), "-k", "phone_brand", "-val", brand], "brand"),
        (["setting", "-v", str(index), "-k", "phone_model", "-val", model], "model"),
        (["setting", "-v", str(index), "-k", "phone_miit", "-val", miit], "miit"),
        (["setting", "-v", str(index), "-k", "phone_imei", "-val", imei], "phone_imei"),
    ]
    bad = []
    for args, label in cmds:
        r = mumu(*args)
        good = ok(r) or (isinstance(r, dict) and label in r)
        print(f"    {'✅' if good else '❌'} {label}")
        if not good:
            bad.append((label, r))

    print("  启动实例…")
    mumu("control", "-v", str(index), "launch")
    if bad:
        print(f"  ⚠️ {len(bad)} 项写入失败：{[b[0] for b in bad]}")
        print("     phone_manufacturer 是只读键，写不进去属正常")
    return True


def wait_adb(timeout=240) -> bool:
    print("  等待 adb…", end="", flush=True)
    for _ in range(timeout // 3):
        code, out = run(["adb", "connect", SERIAL], timeout=20)
        if "connected" in out or "already" in out:
            code2, out2 = run(["adb", "-s", SERIAL, "shell", "echo up"], timeout=20)
            if "up" in out2:
                print(" ✅")
                return True
        time.sleep(3)
    print(" ❌ 超时")
    return False


def ensure_forward() -> bool:
    """实例重启后 adb forward 会丢失，必须重建。"""
    code, out = run(["adb", "forward", "--list"], timeout=30)
    if f"tcp:{FORWARD_PORT}" in out:
        print(f"  forward tcp:{FORWARD_PORT} 已存在")
        return True
    run(["adb", "-s", SERIAL, "forward", f"tcp:{FORWARD_PORT}", f"tcp:{FORWARD_PORT}"], timeout=30)
    code, out = run(["adb", "forward", "--list"], timeout=30)
    good = f"tcp:{FORWARD_PORT}" in out
    print(f"  {'✅ 已重建' if good else '❌ 重建失败'} forward tcp:{FORWARD_PORT}")
    return good


def wait_module(timeout=180) -> bool:
    import urllib.request
    print("  等待模块 18081…", end="", flush=True)
    for _ in range(timeout // 2):
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{FORWARD_PORT}/device", timeout=3) as r:
                if r.status == 200:
                    print(" ✅")
                    return True
        except Exception:  # noqa: BLE001
            pass
        time.sleep(2)
    print(" ❌ 超时")
    return False


# ── 0.2 清账号数据 ──────────────────────────────────────────
def step_02() -> bool:
    step("0.2 清理上一账号登录态与 VM 数据（备份后逐文件删除）")
    stamp = time.strftime("%Y%m%dT%H%M%S")
    backup = Path("outputs/device-reset") / stamp
    backup.mkdir(parents=True, exist_ok=True)

    code, listing = sh(f"ls {PREFS}")
    files = [n for n in listing.split() if n and not n.startswith("su:")]
    print(f"  当前 prefs {len(files)} 个文件")

    targets = list(IDENTITY_FILES) + list(SESSION_FILES)
    for n in files:
        if n.startswith("vm_") and ":" in n:
            targets.append(n)
        elif ":" in n and not n.startswith(("device:", "permanent:")):
            targets.append(n)
    targets = sorted(set(t for t in targets if t in files))

    sh(f"cd {PREFS} && tar -cf /data/local/tmp/prefs-before.tar . 2>/dev/null")
    tar_path = backup / "prefs-before.tar"
    adb("pull", "/data/local/tmp/prefs-before.tar", str(tar_path))
    if not (tar_path.exists() and tar_path.stat().st_size > 0):
        print("  ❌ 备份失败，已中止（不删任何文件）")
        return False
    print(f"  备份 → {tar_path}")

    adb("shell", f"am force-stop {PKG}")
    time.sleep(1)
    deleted = 0
    for n in targets:
        sh(f"rm -f {PREFS}/{n}")
        code, check = sh(f"test -f {PREFS}/{n} && echo E || echo G")
        if "G" in check:
            deleted += 1
    print(f"  删除 {deleted}/{len(targets)} 个文件")

    code, after = sh(f"ls {PREFS}")
    left = [n for n in after.split() if n and not n.startswith("su:")]
    print(f"  清理后 {len(left)} 个文件")
    print(f"  device:user_ids → {'❌ 仍在' if 'device:user_ids' in left else '✅ 已清'}")
    print(f"  VM 残留 → {len([n for n in left if n.startswith('vm_')])} 个")
    return "device:user_ids" not in left


# ── 0.3 出口 sid ───────────────────────────────────────────
def step_03() -> bool:
    step("0.3 设定本实例出口 sid（实例级，写入后热生效）")
    out = mumu("simulation", "-v", "1", "-aw")
    android_id = str(out.get("android_id", "")) if isinstance(out, dict) else ""
    # Shifter 不接受带连字符的 sid（实测返回 400），只用小写字母数字
    sid = f"mu1x{android_id[:10]}" if android_id else \
        "mu1x" + "".join(random.choice("0123456789abcdef") for _ in range(10))
    sid = "".join(c for c in sid if c.isalnum())
    SID_FILE.parent.mkdir(parents=True, exist_ok=True)
    SID_FILE.write_text(sid, encoding="ascii")
    print(f"  sid = {sid}  → {SID_FILE}")

    if not ensure_forwarder():
        return False

    # 立即验证出口
    import urllib.request
    for _ in range(3):
        code, ip = adb("shell", f"curl -s --max-time 15 --proxy http://10.0.2.2:{SHIFTER_PORT} http://ifconfig.me/ip")
        ip = ip.strip()
        if ip.count(".") == 3 and not ip.startswith("69.33."):
            print(f"  ✅ 设备出口 = {ip}")
            return True
        time.sleep(2)
        print(f"  ⚠️ 出口异常（{ip[:60]}），重试…")
    return False


def ensure_forwarder() -> bool:
    import socket
    s = socket.socket()
    try:
        s.connect(("127.0.0.1", SHIFTER_PORT))
        print(f"  转发器 {SHIFTER_PORT} 在监听")
        return True
    except OSError:
        print(f"  ❌ 转发器 {SHIFTER_PORT} 未监听 —— 后端可能没起来（转发器由后端进程托管）")
        return False
    finally:
        s.close()


# ── 0.4 冷启 App ───────────────────────────────────────────
def step_04() -> bool:
    step("0.4 冷启 App 到干净首页")
    adb("shell", f"am force-stop {PKG}")
    print("  已 force-stop")
    time.sleep(2)
    adb("shell", f"am start -n {PKG}/.main.AuraMainActivity")
    print("  已启动")
    if not ensure_forward():
        return False
    return wait_module()


# ── 0.5 清日志 ─────────────────────────────────────────────
def step_05() -> bool:
    step("0.5 清空 logcat 与模块 shapes")
    adb("logcat", "-c")
    print("  logcat 已清空")
    import urllib.request
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{FORWARD_PORT}/shapes/clear", timeout=6) as r:
            print(f"  shapes/clear → {r.status}")
        with urllib.request.urlopen(f"http://127.0.0.1:{FORWARD_PORT}/shapes", timeout=6) as r:
            print(f"  shapes 当前 = {r.read().decode()[:80]}")
    except Exception as exc:  # noqa: BLE001
        print(f"  ❌ {exc}")
        return False
    return True


def summary():
    step("前置状态汇总")
    import urllib.request
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{FORWARD_PORT}/device", timeout=6) as r:
            dev = json.loads(r.read().decode())
        print(f"  device_id : {dev.get('device_id')}")
        ua = dev.get("user_agent", "")
        print(f"  user_agent: {ua[:80]}")
    except Exception as exc:  # noqa: BLE001
        print(f"  模块不可达: {exc}")
    out = mumu("simulation", "-v", "1", "-aw")
    if isinstance(out, dict):
        print(f"  android_id: {out.get('android_id')}")
        print(f"  imei      : {out.get('imei')}")
        print(f"  mac       : {out.get('mac_address')}")
    print(f"  sid       : {SID_FILE.read_text(encoding='ascii') if SID_FILE.exists() else '(无)'}")
    adb("shell", "uiautomator dump /sdcard/_ui.xml")
    code, ui = sh("cat /sdcard/_ui.xml")
    ids = sorted(set(m for m in __import__("re").findall(r'resource-id="([^"]+)"', ui)))
    print(f"  当前界面 id: {ids[:8]}")


def main() -> int:
    ap = argparse.ArgumentParser(description="MuMu 注册前置一键准备（0.1–0.5）")
    ap.add_argument("--index", type=int, default=1, help="MuMu 实例号")
    ap.add_argument("--only", default="", help="只执行指定步骤，如 0.2,0.3")
    ap.add_argument("--keep-identity", action="store_true", help="跳过 0.1")
    args = ap.parse_args()

    wanted = {s.strip() for s in args.only.split(",") if s.strip()}
    def want(name: str) -> bool:
        return (not wanted) or name in wanted

    if want("0.1") and not args.keep_identity:
        if not step_01(args.index):
            return 1
        if not wait_adb():
            return 1
        ensure_forward()
        wait_module()
    elif want("0.1"):
        print("\n（--keep-identity：跳过 0.1）")

    if want("0.2") and not step_02():
        return 1
    if want("0.3") and not step_03():
        return 1
    if want("0.4") and not step_04():
        return 1
    if want("0.5") and not step_05():
        return 1

    summary()
    print("\n✅ 前置完成，可以在 MuMu 里手动注册了")
    return 0


if __name__ == "__main__":
    sys.exit(main())

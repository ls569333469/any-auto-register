"""批量注册 30 个账号：小批次 + 每轮轮换设备身份。

策略依据（2026-12-07 实测）：
  - 全新设备身份 -> created + ccv_status=not_required（2/2 成功）
  - 旧设备身份   -> registrationBlocked（2/2 失败）
  - Python 侧 device_identity 有缓存，所以身份只能在批次之间换

每轮：换身份 -> 跑 N 个 -> 记录 -> 判断是否继续
域名交给 mailtd 自动轮换（清空 mailtd_domain）
"""
import json
import random
import string
import subprocess
import sys
import time
import uuid
from pathlib import Path

PROJECT = Path(r"D:/Axiangmu/Snow Auto Register")
sys.path.insert(0, str(PROJECT))

import requests  # noqa: E402
from sqlmodel import Session, select  # noqa: E402

from core.config_store import config_store  # noqa: E402
from core.db import MuseAttempt, engine  # noqa: E402

API = "http://127.0.0.1:8000"
NO_PROXY = {"http": None, "https": None}
SERIAL = "127.0.0.1:16512"
MODULE = "http://127.0.0.1:18082"
TARGET = 30
PER_ROUND = 3
GAP_SECONDS = 60
LOG = Path(r"D:/systemCache/batch30.log")


def log(msg: str) -> None:
    line = f"[{time.strftime('%H:%M:%S')}] {msg}"
    print(line, flush=True)
    with LOG.open("a", encoding="utf-8") as fh:
        fh.write(line + "\n")


def adb(*args: str) -> str:
    proc = subprocess.run(["adb", "-s", SERIAL, *args], capture_output=True,
                          text=True, encoding="utf-8", errors="replace")
    return (proc.stdout or "") + (proc.stderr or "")


def rotate_identity() -> str:
    """生成全新设备身份写入模块（实时生效）。"""
    rnd = lambda n, abc=string.ascii_letters + string.digits: "".join(random.choices(abc, k=n))
    device_id = str(uuid.uuid4()).upper()
    machine = "P-" + rnd(22)
    fdid = (f"{rnd(8, string.hexdigits.upper())}-{rnd(4, string.hexdigits.upper())}-"
            f"{rnd(4, string.hexdigits.upper())}-{rnd(4, string.hexdigits.upper())}-"
            f"{rnd(12, string.hexdigits.upper())}")
    android_id = rnd(16, string.hexdigits.lower())
    ua = ("Dalvik/2.1.0 (Linux; U; Android 12; NTH-AN00 Build/6c68859.1) "
          "[FBAN/AuraForAndroid;FBAV/19.0.0.18.147;FBPN/com.facebook.aura;"
          "FBLC/ja_JP;FBMF/Xiaomi;FBBD/MuMu;FBDV/NTH-AN00;FBSV/12;FBOP/1;FBCA/arm64-v8a:]")
    payload = {
        "device_id": device_id, "user_agent": ua, "android_id": android_id,
        "headers": {
            "X-ANDROID-ID": android_id, "X-FB-Device-ID": device_id,
            "X-FB-Family-Device-Id": fdid, "X-FB-Integrity-Machine-Id": machine,
            "X-API-Version": "1.0.0", "User-Agent": ua, "X-Meta-USDID-Missing": "true",
        },
    }
    tmp = Path(r"D:/systemCache/attestor-build/dev-rot.json")
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    adb("push", str(tmp), "/data/local/tmp/dev-rot.json")
    adb("shell", "su", "0", "cp", "/data/local/tmp/dev-rot.json",
        "/data/data/com.dsh.attestor/files/device.json")
    adb("shell", "su", "0", "chmod", "644", "/data/data/com.dsh.attestor/files/device.json")
    adb("shell", "su", "0", "chown", "u0_a73:u0_a73",
        "/data/data/com.dsh.attestor/files/device.json")
    adb("shell", "su", "0", "settings", "put", "secure", "android_id", android_id)
    return device_id


def snapshot_count() -> int:
    with Session(engine) as session:
        rows = [r for r in session.exec(select(MuseAttempt)).all() if r.created_at]
    return len(rows)


def run_round(size: int) -> dict:
    resp = requests.post(f"{API}/api/muse/batches", json={"params": {
        "count": size, "interval_seconds": GAP_SECONDS, "transport": "tigon",
        "muse_module_url": MODULE,
        # 批量跑量：单次被拒不该终止整轮（旧身份/域名额度都会触发 blocked）
        "stop_on_registration_blocked": False,
        # 年龄门不终止，交给统计
        "stop_on_age_gate": False,
        "max_failures": 200,
    }, "autostart": True}, timeout=40, proxies=NO_PROXY)
    if resp.status_code != 200:
        return {"error": f"创建批次失败 {resp.status_code}"}
    batch_id = resp.json()["id"]
    deadline = time.time() + size * (GAP_SECONDS + 90) + 120
    while time.time() < deadline:
        time.sleep(10)
        info = requests.get(f"{API}/api/muse/batches/{batch_id}",
                            timeout=20, proxies=NO_PROXY).json()
        if info.get("state") in ("finished", "stopped", "failed"):
            return {"batch": batch_id, "success": info.get("success", 0),
                    "gated": info.get("gated", 0), "failed": info.get("failed", 0),
                    "error": info.get("last_error", "")}
    return {"batch": batch_id, "error": "超时未结束"}


def main() -> int:
    # 清空固定域名，让 mailtd 自动轮换
    config_store.set("mailtd_domain", "")
    baseline = snapshot_count()
    log(f"开始：目标 {TARGET} 个，每轮 {PER_ROUND} 个，间隔 {GAP_SECONDS}s，域名自动轮换")
    log(f"起始记录数 {baseline}")

    total_ok = total_gate = total_fail = 0
    round_no = 0
    stop_reason = ""

    while total_ok < TARGET:
        round_no += 1
        size = min(PER_ROUND, TARGET - total_ok)
        dev = rotate_identity()
        log(f"— 第 {round_no} 轮：新身份 {dev[:13]}…，投 {size} 个")
        result = run_round(size)
        if "error" in result:
            log(f"  轮次异常: {result['error']}")
            stop_reason = result["error"]
            break
        ok, gate, fail = result["success"], result["gated"], result["failed"]
        total_ok += ok
        total_gate += gate
        total_fail += fail
        log(f"  结果: 成功 {ok} / 命中 {gate} / 失败 {fail}  "
            f"| 累计 {total_ok}/{TARGET}  (age_gate {total_gate}, fail {total_fail})")

        if ok == 0 and gate == 0:
            # 连续无产出：可能是域名额度耗尽或被整体拦截
            log("  本轮零产出，再做一轮确认")
            if round_no >= 2 and total_ok == 0:
                stop_reason = "连续两轮零产出"
                break
        if round_no > 20:
            stop_reason = "轮次上限"
            break

    log("=" * 60)
    log(f"结束：成功 {total_ok} / 年龄门 {total_gate} / 失败 {total_fail}，共 {round_no} 轮")
    if stop_reason:
        log(f"停止原因: {stop_reason}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

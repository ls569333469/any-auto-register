"""Muse Android 验证码页：输入一次性验证码并提交一次确认，然后观察结果页。

验证码来自 otp-code.txt（二代公共邮箱取码脚本产物）。不重发验证码、不重试确认。
"""
import argparse
import hashlib
import json
import subprocess
import sys
import time
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from platforms.muse.android_control import (
    AndroidControlError, AndroidNodeLease, PAGE_OTP_ENTRY, detect_page,
)
from platforms.muse.android_ui import (
    input_otp, remember_device_state, tap_confirm,
)

CAPS = {
    "platformName": "Android", "appium:automationName": "UiAutomator2",
    "appium:appPackage": "com.facebook.aura",
    "appium:noReset": True, "appium:fullReset": False, "appium:autoLaunch": False,
    "appium:forceAppLaunch": False, "appium:shouldTerminateApp": False,
    "appium:dontStopAppOnReset": True, "appium:skipDeviceInitialization": True,
    "appium:skipUnlock": True, "appium:skipLogcatCapture": True,
    "appium:systemPort": 18201, "appium:newCommandTimeout": 90,
    "appium:adbExecTimeout": 20000,
    "appium:settings[disableIdLocatorAutocompletion]": True,
}


def snapshot(driver):
    source = driver.page_source
    page = detect_page(source, driver.current_package)
    return source, page, hashlib.sha256(source.encode()).hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runtime", type=Path, required=True)
    parser.add_argument("--serial", default="127.0.0.1:16384")
    args = parser.parse_args()

    from appium import webdriver
    from appium.options.android import UiAutomator2Options

    runtime = args.runtime
    code_file = runtime / "otp-code.txt"
    if not code_file.exists():
        raise SystemExit("缺少 otp-code.txt：先运行 scripts/muse_mailbox_otp.py")
    code = code_file.read_text(encoding="utf-8").strip()
    if not code.isdigit() or len(code) != 6:
        raise SystemExit("otp-code.txt 不是 6 位数字验证码")

    adb = runtime / "sdk/platform-tools/adb.exe"
    boot = subprocess.run([str(adb), "-s", args.serial, "shell", "cat",
                           "/proc/sys/kernel/random/boot_id"],
                          capture_output=True, check=True, timeout=10)
    node_key = str(uuid.UUID(boot.stdout.decode().strip()))
    caps = dict(CAPS, **{"appium:udid": args.serial})

    result = {"scope": "otp_and_confirm_once", "confirms": 1, "resends": 0, "retries": 0}
    driver = None
    try:
        with AndroidNodeLease(runtime / "node-state", node_key, "muse-android-otp") as lease:
            driver = webdriver.Remote("http://127.0.0.1:14723",
                                      options=UiAutomator2Options().load_capabilities(caps))
            source, page, token = snapshot(driver)
            result["initial_page"] = page
            if page != PAGE_OTP_ENTRY:
                raise AndroidControlError(f"OTP page expected, observed {page}")
            result["remember_device"] = remember_device_state(driver)

            lease.reviewed(token)
            with lease.action(token, "input_otp"):
                entry = input_otp(driver, code, token)
            result["otp_readback"] = entry["readback"]
            result["confirm_enabled"] = entry["confirm_enabled"]

            source, page, token = snapshot(driver)
            if page != PAGE_OTP_ENTRY:
                # The app advanced by itself; record it instead of failing.
                result.update(advanced_before_confirm=True, observed_page=page,
                              status="advanced_early")
            else:
                lease.reviewed(token)
                with lease.action(token, "tap_confirm"):
                    navigation = tap_confirm(driver, timeout=30.0)
                result["confirm_page_after"] = navigation["to_page"]
                if navigation.get("already_advanced"):
                    result["advanced_before_confirm"] = True

            time.sleep(3.0)
            source, page, token = snapshot(driver)
            stamp = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())
            page_file = runtime / f"otp-result-{stamp}.xml"
            page_file.write_text(source, encoding="utf-8")
            result.update(observed_page=page, page_xml=page_file.name,
                          status="stepped_forward")
    finally:
        if driver is not None:
            driver.quit()

    (runtime / "otp-result.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()

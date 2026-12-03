"""Muse Android 账户创建资料页：填写姓名并打开出生日期控件，观察选择器结构。

不提交“确认”，不创建账户。姓名与生日为占位资料，不含真实身份信息。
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
    AndroidControlError, AndroidNodeLease, PAGE_PROFILE_ENTRY, birthday_control,
    detect_page,
)
from platforms.muse.android_ui import input_profile_names, open_birthday_picker

FIRST_NAME = "Robin"
LAST_NAME = "Hayes"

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
    parser.add_argument("--first", default=FIRST_NAME)
    parser.add_argument("--last", default=LAST_NAME)
    args = parser.parse_args()

    from appium import webdriver
    from appium.options.android import UiAutomator2Options

    runtime = args.runtime
    adb = runtime / "sdk/platform-tools/adb.exe"
    boot = subprocess.run([str(adb), "-s", args.serial, "shell", "cat",
                           "/proc/sys/kernel/random/boot_id"],
                          capture_output=True, check=True, timeout=10)
    node_key = str(uuid.UUID(boot.stdout.decode().strip()))
    caps = dict(CAPS, **{"appium:udid": args.serial})

    result = {"scope": "profile_fill_and_open_birthday", "submits": 0, "clicks": 1}
    driver = None
    try:
        with AndroidNodeLease(runtime / "node-state", node_key, "muse-android-profile") as lease:
            driver = webdriver.Remote("http://127.0.0.1:14723",
                                      options=UiAutomator2Options().load_capabilities(caps))
            source, page, token = snapshot(driver)
            result["initial_page"] = page
            if page != PAGE_PROFILE_ENTRY:
                raise AndroidControlError(f"Profile page expected, observed {page}")
            result["birthday_control"] = birthday_control(source, driver.current_package)

            lease.reviewed(token)
            with lease.action(token, "input_profile_names"):
                names = input_profile_names(driver, args.first, args.last, token)
            result["name_readback"] = names["readback"]
            result["confirm_enabled_after_names"] = names["confirm_enabled"]

            source, page, token = snapshot(driver)
            lease.reviewed(token)
            with lease.action(token, "open_birthday_picker"):
                picker_source = open_birthday_picker(driver)
            stamp = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())
            picker_file = runtime / f"birthday-picker-{stamp}.xml"
            picker_file.write_text(picker_source, encoding="utf-8")
            result["picker_xml"] = picker_file.name
            result["picker_page"] = detect_page(picker_source, driver.current_package)
            result["status"] = "birthday_opened"
    finally:
        if driver is not None:
            driver.quit()

    (runtime / "profile-result.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()



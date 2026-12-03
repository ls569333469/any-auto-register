"""Muse Android 出生日期选择器：滚轮驱动到目标值并确认选择器。

目标生日按 1900 年基准换算（实测年轮 126.0 == 2026 年，月/日为 0 基）。
不提交账户创建。
"""
import argparse
import datetime
import hashlib
import json
import subprocess
import sys
import time
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from platforms.muse.android_control import (
    AndroidControlError, AndroidNodeLease, PAGE_PROFILE_ENTRY, detect_page,
)
from platforms.muse.android_ui import (
    BIRTHDAY_WHEEL_CLASS, open_birthday_picker, set_birthday, tap_birthday_done,
)

BIRTH_YEAR = 1995
BIRTH_MONTH = 6
BIRTH_DAY = 12
YEAR_BASE = 1900
MIN_AGE = 18


def assert_age(dob, today=None):
    """Refuse a birthdate that cannot satisfy the 18-year requirement."""
    today = today or datetime.date.today()
    age = today.year - dob.year - ((today.month, today.day) < (dob.month, dob.day))
    if age < MIN_AGE:
        raise SystemExit(
            f"生日 {dob.isoformat()} 只有 {age} 岁，不满足 {MIN_AGE} 周岁要求；未操作设备")
    return age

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


def picker_open(driver):
    from appium.webdriver.common.appiumby import AppiumBy
    return bool(driver.find_elements(AppiumBy.CLASS_NAME, BIRTHDAY_WHEEL_CLASS))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runtime", type=Path, required=True)
    parser.add_argument("--serial", default="127.0.0.1:16384")
    parser.add_argument("--year", type=int, default=BIRTH_YEAR)
    parser.add_argument("--month", type=int, default=BIRTH_MONTH)
    parser.add_argument("--day", type=int, default=BIRTH_DAY)
    args = parser.parse_args()

    dob = datetime.date(args.year, args.month, args.day)
    age = assert_age(dob)

    from appium import webdriver
    from appium.options.android import UiAutomator2Options

    runtime = args.runtime
    adb = runtime / "sdk/platform-tools/adb.exe"
    boot = subprocess.run([str(adb), "-s", args.serial, "shell", "cat",
                           "/proc/sys/kernel/random/boot_id"],
                          capture_output=True, check=True, timeout=10)
    node_key = str(uuid.UUID(boot.stdout.decode().strip()))
    caps = dict(CAPS, **{"appium:udid": args.serial})

    result = {"scope": "birthday_wheel_set", "submits": 0,
              "target": {"year": args.year, "month": args.month, "day": args.day},
              "age_years": age,
              "min_age_required": MIN_AGE}
    driver = None
    try:
        with AndroidNodeLease(runtime / "node-state", node_key, "muse-android-birthday") as lease:
            driver = webdriver.Remote("http://127.0.0.1:14723",
                                      options=UiAutomator2Options().load_capabilities(caps))
            source, page, token = snapshot(driver)
            result["initial_page"] = page
            already_open = picker_open(driver)
            result["picker_already_open"] = already_open

            if not already_open:
                if page != PAGE_PROFILE_ENTRY:
                    raise AndroidControlError(f"Profile page expected, observed {page}")
                lease.reviewed(token)
                with lease.action(token, "open_birthday_picker"):
                    open_birthday_picker(driver)
                result["picker_opened"] = True
            else:
                lease.reviewed(token)

            with lease.action(token, "set_birthday_wheels"):
                values = set_birthday(driver,
                                      args.year - YEAR_BASE,
                                      args.month - 1,
                                      args.day - 1)
            result["wheel_values"] = values

            # The wheels changed the tree, so re-read and re-review before the next action.
            source, page, token = snapshot(driver)
            lease.reviewed(token)
            with lease.action(token, "tap_birthday_done"):
                tap_birthday_done(driver)

            time.sleep(1.5)
            source, page, token = snapshot(driver)
            stamp = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())
            page_file = runtime / f"birthday-applied-{stamp}.xml"
            page_file.write_text(source, encoding="utf-8")
            result["page_after"] = page
            result["page_xml"] = page_file.name
            result["picker_still_open"] = picker_open(driver)
            result["status"] = "birthday_set"
    finally:
        if driver is not None:
            driver.quit()

    (runtime / "birthday-result.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()



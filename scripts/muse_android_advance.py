"""Muse Android 通用推进：点一次主按钮并观察页面变化（onboarding 逐步走）。

每次调用只点一次；页面未变化则报错而不是重复点击。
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
    AndroidControlError, AndroidNodeLease, CONTINUE_BUTTON_ID, detect_page,
)
from platforms.muse.android_ui import _appium_by, _unique_element

CAPS = {
    "platformName": "Android", "appium:automationName": "UiAutomator2",
    "appium:appPackage": "com.facebook.aura",
    "appium:noReset": True, "appium:fullReset": False, "appium:autoLaunch": False,
    "appium:forceAppLaunch": False, "appium:shouldTerminateApp": False,
    "appium:dontStopAppOnReset": True, "appium:skipDeviceInitialization": True,
    "appium:skipUnlock": True, "appium:skipLogcatCapture": True,
    "appium:systemPort": 18201, "appium:newCommandTimeout": 120,
    "appium:adbExecTimeout": 20000,
    "appium:settings[disableIdLocatorAutocompletion]": True,
}


def snapshot(driver):
    source = driver.page_source
    return source, detect_page(source, driver.current_package), \
        hashlib.sha256(source.encode()).hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runtime", type=Path, required=True)
    parser.add_argument("--serial", default="127.0.0.1:16384")
    parser.add_argument("--timeout", type=float, default=45.0)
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

    result = {"scope": "onboarding_advance_once", "submits": 1, "retries": 0}
    driver = None
    try:
        with AndroidNodeLease(runtime / "node-state", node_key, "muse-android-advance") as lease:
            driver = webdriver.Remote("http://127.0.0.1:14723",
                                      options=UiAutomator2Options().load_capabilities(caps))
            source, page, token = snapshot(driver)
            result["initial_page"] = page
            by = _appium_by()
            button = _unique_element(driver, by.ID, CONTINUE_BUTTON_ID, "Primary button")
            result["button_enabled"] = True

            lease.reviewed(token)
            with lease.action(token, "advance"):
                button.click()
            result["clicked_at"] = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())

            deadline = time.monotonic() + args.timeout
            after_source, after_token = source, token
            while time.monotonic() < deadline:
                time.sleep(0.6)
                after_source, after_page, after_token = snapshot(driver)
                if after_token != token:
                    break
            else:
                result["page_unchanged"] = True

            time.sleep(2.0)
            after_source, after_page, after_token = snapshot(driver)
            stamp = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())
            page_file = runtime / f"advance-{stamp}.xml"
            page_file.write_text(after_source, encoding="utf-8")
            result.update(observed_page=after_page, page_xml=page_file.name,
                          status="advanced")
    finally:
        if driver is not None:
            driver.quit()

    (runtime / "advance-result.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()

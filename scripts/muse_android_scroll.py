"""滚动当前页面一次并观察（纵向列表导航用）。

direction: up = 内容上移（看到下面的条目），down = 相反。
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
from platforms.muse.android_control import AndroidNodeLease, detect_page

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
    return source, detect_page(source, driver.current_package), \
        hashlib.sha256(source.encode()).hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runtime", type=Path, required=True)
    parser.add_argument("--serial", default="127.0.0.1:16384")
    parser.add_argument("--direction", default="up", choices=["up", "down"])
    parser.add_argument("--percent", type=float, default=0.6)
    parser.add_argument("--times", type=int, default=1)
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

    result = {"scope": "scroll_view_once", "scrolls": args.times}
    driver = None
    try:
        with AndroidNodeLease(runtime / "node-state", node_key, "muse-android-scroll") as lease:
            driver = webdriver.Remote("http://127.0.0.1:14723",
                                      options=UiAutomator2Options().load_capabilities(caps))
            source, page, token = snapshot(driver)
            result["initial_page"] = page
            lease.reviewed(token)
            with lease.action(token, "scroll"):
                for _ in range(args.times):
                    # scrollGesture did not move this settings page; a plain drag does.
                    start_y = 3200 if args.direction == "up" else 1200
                    end_y = 1200 if args.direction == "up" else 3200
                    driver.execute_script("mobile: dragGesture", {
                        "startX": 1080, "startY": start_y,
                        "endX": 1080, "endY": end_y, "speed": 900})
                    time.sleep(0.8)
            source, page, token = snapshot(driver)
            stamp = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())
            page_file = runtime / f"scroll-{stamp}.xml"
            page_file.write_text(source, encoding="utf-8")
            result.update(observed_page=page, page_xml=page_file.name, status="scrolled")
    finally:
        if driver is not None:
            driver.quit()

    (runtime / "scroll-result.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()

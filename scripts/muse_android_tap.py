"""点一次指定控件并观察结果页（导航用，不做业务提交）。

定位方式二选一：
  --xpath "//*[@content-desc='打开侧边面板'][@clickable='true']"
  --bounds "96,228,384,516"     # x1,y1,x2,y2，按中心点点击

只点一次；页面未变化只如实记录，不重复点击。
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
    AndroidControlError, AndroidNodeLease, detect_page,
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
    return source, detect_page(source, driver.current_package), \
        hashlib.sha256(source.encode()).hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runtime", type=Path, required=True)
    parser.add_argument("--serial", default="127.0.0.1:16384")
    parser.add_argument("--xpath", default="")
    parser.add_argument("--bounds", default="")
    parser.add_argument("--wait", type=float, default=3.0)
    args = parser.parse_args()
    if not args.xpath and not args.bounds:
        raise SystemExit("需要 --xpath 或 --bounds")

    from appium import webdriver
    from appium.options.android import UiAutomator2Options
    from appium.webdriver.common.appiumby import AppiumBy

    runtime = args.runtime
    adb = runtime / "sdk/platform-tools/adb.exe"
    boot = subprocess.run([str(adb), "-s", args.serial, "shell", "cat",
                           "/proc/sys/kernel/random/boot_id"],
                          capture_output=True, check=True, timeout=10)
    node_key = str(uuid.UUID(boot.stdout.decode().strip()))
    caps = dict(CAPS, **{"appium:udid": args.serial})

    result = {"scope": "single_tap_navigation", "clicks": 1, "submits": 0}
    driver = None
    try:
        with AndroidNodeLease(runtime / "node-state", node_key, "muse-android-tap") as lease:
            driver = webdriver.Remote("http://127.0.0.1:14723",
                                      options=UiAutomator2Options().load_capabilities(caps))
            source, page, token = snapshot(driver)
            result["initial_page"] = page
            lease.reviewed(token)
            with lease.action(token, "tap_navigation"):
                if args.xpath:
                    elements = driver.find_elements(AppiumBy.XPATH, args.xpath)
                    if len(elements) != 1:
                        raise AndroidControlError(
                            f"xpath matched {len(elements)} controls, expected 1")
                    elements[0].click()
                    result["via"] = "xpath"
                else:
                    parts = [int(v) for v in args.bounds.split(",")]
                    if len(parts) != 4:
                        raise SystemExit("--bounds 需要 x1,y1,x2,y2")
                    x = (parts[0] + parts[2]) // 2
                    y = (parts[1] + parts[3]) // 2
                    driver.execute_script("mobile: clickGesture", {"x": x, "y": y})
                    result["via"] = f"bounds_center({x},{y})"
            result["clicked_at"] = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())
            time.sleep(args.wait)
            source, page, token = snapshot(driver)
            stamp = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())
            page_file = runtime / f"tap-{stamp}.xml"
            page_file.write_text(source, encoding="utf-8")
            result.update(observed_page=page, page_xml=page_file.name,
                          page_changed=token != result.get("initial_page"),
                          status="tapped")
    finally:
        if driver is not None:
            driver.quit()

    (runtime / "tap-result.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()

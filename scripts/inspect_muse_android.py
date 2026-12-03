"""Inspect Muse under a local device lease. No click, input or launch commands."""
import argparse
import json
import subprocess
import sys
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from platforms.muse.android_control import (
    AndroidControlError, AndroidNodeLease, inspect_email_page,
)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runtime", type=Path, required=True)
    parser.add_argument("--serial", default="127.0.0.1:16384")
    args = parser.parse_args()
    from appium import webdriver
    from appium.options.android import UiAutomator2Options

    adb = args.runtime / "sdk/platform-tools/adb.exe"
    boot = subprocess.run([str(adb), "-s", args.serial, "shell", "cat",
                           "/proc/sys/kernel/random/boot_id"],
                          capture_output=True, check=True, timeout=10)
    # Same-boot alias exclusion, not a permanent Android identity.
    boot_key = str(uuid.UUID(boot.stdout.decode().strip()))
    caps = {
        "platformName": "Android", "appium:automationName": "UiAutomator2",
        "appium:udid": args.serial, "appium:appPackage": "com.facebook.aura",
        "appium:noReset": True, "appium:fullReset": False,
        "appium:autoLaunch": False, "appium:forceAppLaunch": False,
        "appium:shouldTerminateApp": False, "appium:dontStopAppOnReset": True,
        "appium:skipDeviceInitialization": True, "appium:skipUnlock": True,
        "appium:skipLogcatCapture": True, "appium:systemPort": 18201,
        "appium:newCommandTimeout": 45, "appium:adbExecTimeout": 15000,
        "appium:settings[disableIdLocatorAutocompletion]": True,
    }
    result = {"scope": "read_only_email_page", "clicks": 0, "inputs": 0}
    with AndroidNodeLease(args.runtime / "node-state", boot_key,
                          "email-page-inspection") as lease:
        driver = None
        try:
            driver = webdriver.Remote("http://127.0.0.1:14723",
                                      options=UiAutomator2Options().load_capabilities(caps))
            page = inspect_email_page(driver.page_source, driver.current_package)
            lease.reviewed(page["page_token"])
            with lease.inspection(page["page_token"]):
                fresh = inspect_email_page(driver.page_source, driver.current_package)
                if fresh["page_token"] != page["page_token"]:
                    raise RuntimeError("Page changed during inspection")
            lease.manual_takeover()
            try:
                with lease.inspection(page["page_token"]):
                    raise RuntimeError("Manual gate incorrectly allowed inspection")
            except AndroidControlError:
                result["manual_gate_rejected_inspection"] = True
            result.update(page=page["page"], controls=page["controls"],
                          alias_key_source="same Android boot ID; local use only",
                          state_file=lease.state_path.name, status="passed")
        finally:
            if driver is not None:
                driver.quit()
    result["lease_released"] = True
    (args.runtime / "guarded-email-inspection.json").write_text(
        json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()

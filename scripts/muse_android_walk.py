"""Guarded Muse navigation probe: account chooser -> contact page -> input readback.

Scope: one page transition, one non-submit text entry with readback, then clear.
No continue tap, no OTP request, no registration, no account removal, no data clear.

Every action needs a fresh page review; the module never reuses a stale page token.
"""
import argparse
import hashlib
import json
import subprocess
import sys
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from platforms.muse.android_control import (
    AndroidControlError, AndroidNodeLease, PAGE_ACCOUNT_CHOOSER, PAGE_CONTACT_ENTRY,
    detect_page,
)
from platforms.muse.android_ui import (
    clear_contact, input_contact, observe, tap_use_other_account,
)

PROBE_VALUE = "muse-probe@example.invalid"
PROBE_SERIAL = "127.0.0.1:16384"


def snapshot(driver, lease):
    source = driver.page_source
    page = detect_page(source, driver.current_package)
    token = hashlib.sha256(source.encode()).hexdigest()
    return page, token


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runtime", type=Path, required=True)
    parser.add_argument("--serial", default=PROBE_SERIAL)
    parser.add_argument("--state-dir", type=Path, default=None)
    parser.add_argument("--keep-open", action="store_true")
    args = parser.parse_args()

    from appium import webdriver
    from appium.options.android import UiAutomator2Options

    adb = args.runtime / "sdk/platform-tools/adb.exe"
    boot = subprocess.run([str(adb), "-s", args.serial, "shell", "cat",
                           "/proc/sys/kernel/random/boot_id"],
                          capture_output=True, check=True, timeout=10)
    node_key = str(uuid.UUID(boot.stdout.decode().strip()))
    caps = {
        "platformName": "Android",
        "appium:automationName": "UiAutomator2",
        "appium:udid": args.serial,
        "appium:appPackage": "com.facebook.aura",
        "appium:noReset": True,
        "appium:fullReset": False,
        "appium:autoLaunch": False,
        "appium:forceAppLaunch": False,
        "appium:shouldTerminateApp": False,
        "appium:dontStopAppOnReset": True,
        "appium:skipDeviceInitialization": True,
        "appium:skipUnlock": True,
        "appium:skipLogcatCapture": True,
        "appium:systemPort": 18201,
        "appium:newCommandTimeout": 45,
        "appium:adbExecTimeout": 15000,
        "appium:settings[disableIdLocatorAutocompletion]": True,
    }
    state_dir = args.state_dir or (args.runtime / "node-state")
    result = {"scope": "navigation_and_input_readback", "clicks": 0, "submits": 0,
              "otp_requests": 0, "probe_value_echoed": False}
    driver = None
    try:
        with AndroidNodeLease(state_dir, node_key, "account-chooser-walk") as lease:
            driver = webdriver.Remote("http://127.0.0.1:14723",
                                      options=UiAutomator2Options().load_capabilities(caps))
            page, token = snapshot(driver, lease)
            result["initial_page"] = page
            if page == PAGE_ACCOUNT_CHOOSER:
                lease.reviewed(token)
                with lease.action(token, "tap_use_other_account"):
                    navigation = tap_use_other_account(driver)
                result["clicks"] += 1
                result["navigation"] = navigation["to_page"]
                page, token = snapshot(driver, lease)
                if page != PAGE_CONTACT_ENTRY:
                    raise AndroidControlError(f"Contact page not reached, observed {page}")
                result["contact_page_token_matches_navigation"] = (
                    token == navigation["page_token"])
            elif page == PAGE_CONTACT_ENTRY:
                # Re-checked observation: no navigation this round.
                result["resumed_on_contact_page"] = True
            else:
                raise AndroidControlError(
                    f"Expected account chooser or contact page, observed {page}")

            lease.reviewed(token)
            with lease.action(token, "input_contact"):
                entry = input_contact(driver, PROBE_VALUE, token)
            result["input_readback"] = entry["input_readback"]
            result["continue_enabled_after_input"] = entry["continue_enabled"]

            page, token = snapshot(driver, lease)
            if page != PAGE_CONTACT_ENTRY:
                raise AndroidControlError(f"Contact page lost after input, observed {page}")
            lease.reviewed(token)
            with lease.action(token, "clear_contact"):
                cleared = clear_contact(driver)
            result["cleared"] = cleared["cleared"]

            page, token = snapshot(driver, lease)
            if page != PAGE_CONTACT_ENTRY:
                raise AndroidControlError(f"Contact page lost after clear, observed {page}")
            result["final_page"] = page
            result["final_token_state"] = json.loads(
                lease.state_path.read_text())["mode"]
            result["status"] = "passed"
    finally:
        if driver is not None and not args.keep_open:
            driver.quit()

    out = args.runtime / "guarded-navigation-result.json"
    out.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()

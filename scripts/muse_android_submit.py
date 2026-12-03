"""Muse Android 最后一次提交：在账户创建资料页按一次“确认”。

这是不可重试的业务提交。点击前确认姓名、生日与按钮状态，点击后只观察，
不重试、不返回、不重发。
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
    AndroidControlError, AndroidNodeLease, CONTINUE_BUTTON_ID, PAGE_AGE_GATE,
    PAGE_UNKNOWN, PAGE_ONBOARDING, PAGE_PROFILE_ENTRY, birthday_control, detect_page,
    profile_name_fields,
)

REGISTRATION_OUTCOMES = {PAGE_ONBOARDING: "created", PAGE_AGE_GATE: "age_gated"}
from platforms.muse.android_ui import _unique_element, _appium_by, wait_for_page_change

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
    adb = runtime / "sdk/platform-tools/adb.exe"
    boot = subprocess.run([str(adb), "-s", args.serial, "shell", "cat",
                           "/proc/sys/kernel/random/boot_id"],
                          capture_output=True, check=True, timeout=10)
    node_key = str(uuid.UUID(boot.stdout.decode().strip()))
    caps = dict(CAPS, **{"appium:udid": args.serial})

    result = {"scope": "single_account_creation_submit", "submits": 1, "retries": 0}
    driver = None
    try:
        with AndroidNodeLease(runtime / "node-state", node_key, "muse-android-submit") as lease:
            driver = webdriver.Remote("http://127.0.0.1:14723",
                                      options=UiAutomator2Options().load_capabilities(caps))
            source, page, token = snapshot(driver)
            result["initial_page"] = page
            if page != PAGE_PROFILE_ENTRY:
                raise AndroidControlError(f"Profile page expected, observed {page}")
            result["name_fields"] = [
                {"text_len": len(f["text"]), "bounds": f["bounds"]}
                for f in profile_name_fields(source, driver.current_package)]
            result["birthday"] = birthday_control(source, driver.current_package)["content_desc"]

            by = _appium_by()
            button = _unique_element(driver, by.ID, CONTINUE_BUTTON_ID, "Confirm button")
            result["confirm_enabled_before"] = True

            lease.reviewed(token)
            with lease.action(token, "create_account"):
                button.click()
            result["clicked_at"] = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())

            try:
                source, page = wait_for_page_change(driver, PAGE_PROFILE_ENTRY, timeout=60.0)
            except AndroidControlError:
                source, page, _ = snapshot(driver)
                result["page_change_timeout"] = True

            time.sleep(3.0)
            source, page, token = snapshot(driver)
            if page == PAGE_UNKNOWN:
                # The first read can land on a transient loading screen; re-observe once.
                time.sleep(6.0)
                source, page, token = snapshot(driver)
            stamp = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())
            page_file = runtime / f"create-result-{stamp}.xml"
            page_file.write_text(source, encoding="utf-8")
            result.update(observed_page=page, page_xml=page_file.name,
                          registration_outcome=REGISTRATION_OUTCOMES.get(page, "unknown"),
                          status="submitted")
    finally:
        if driver is not None:
            driver.quit()

    _record_ledger(runtime, result)

    (runtime / "create-result.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False, indent=2))


def _record_ledger(runtime, result):
    """Persist the account-level outcome so scheduling can skip unusable accounts."""
    from platforms.muse import android_ledger

    claim_path = runtime / "mailbox-claim.json"
    if not claim_path.exists():
        return
    try:
        claim = json.loads(claim_path.read_text(encoding="utf-8"))
        email = claim.get("email")
        if not email:
            return
        android_ledger.record(runtime / "muse-android-ledger.json",
                              email=email,
                              outcome=result.get("registration_outcome", "unknown"),
                              mailbox_source=claim.get("provider", ""),
                              run_ref=result.get("clicked_at", ""))
        result["ledger"] = android_ledger.summary(runtime / "muse-android-ledger.json")
    except Exception as exc:  # 账本失败不能掩盖本次注册结果
        result["ledger_error"] = type(exc).__name__


if __name__ == "__main__":
    main()


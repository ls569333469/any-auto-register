"""Muse Android 单次受控注册第一步：领取公共邮箱 → 输入 → 提交一次继续 → 观察下一页面。

Scope: one authorized single run. Uses the second-generation public mailbox pool
(core.base_mailbox.OutlookMailbox) and the guarded Android lease. Never retries a
submit, never resends OTP, never clears app data.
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
    AndroidControlError, AndroidNodeLease, PAGE_ACCOUNT_CHOOSER, PAGE_CONTACT_ENTRY,
    detect_page,
)
from platforms.muse.android_ui import (
    input_contact, tap_continue, tap_use_other_account,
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
    parser.add_argument("--state-dir", type=Path, default=None)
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
    state_dir = args.state_dir or (runtime / "node-state")

    result = {"scope": "single_authorized_android_run", "submits": 1,
              "otp_requests_triggered_by_ui": 1, "retries": 0, "steps": []}
    driver = None
    try:
        claim_path = runtime / "mailbox-claim.json"
        if not claim_path.exists():
            raise SystemExit("缺少 mailbox-claim.json：先运行 scripts/muse_mailbox_claim.py")
        claim = json.loads(claim_path.read_text(encoding="utf-8"))
        email = str(claim.get("email") or "")
        if not email:
            raise SystemExit("mailbox-claim.json 里没有邮箱地址")
        with AndroidNodeLease(state_dir, node_key, "muse-android-register") as lease:
            driver = webdriver.Remote("http://127.0.0.1:14723",
                                      options=UiAutomator2Options().load_capabilities(caps))
            source, page, token = snapshot(driver)
            result["initial_page"] = page

            if page == PAGE_ACCOUNT_CHOOSER:
                lease.reviewed(token)
                with lease.action(token, "tap_use_other_account"):
                    tap_use_other_account(driver)
                result["steps"].append("left_account_chooser")
                source, page, token = snapshot(driver)
            if page != PAGE_CONTACT_ENTRY:
                raise AndroidControlError(f"Contact page expected, observed {page}")

            mailbox_account = None
            result["email_claimed"] = True
            result["email_masked"] = claim.get("email_masked")
            result["email_domain"] = claim.get("domain")
            result["baseline_message_count"] = len(claim.get("baseline_ids") or [])
            if claim.get("baseline_error"):
                result["baseline_error"] = claim["baseline_error"]

            lease.reviewed(token)
            with lease.action(token, "input_contact"):
                input_contact(driver, email, token)
            result["steps"].append("contact_entered")
            source, page, token = snapshot(driver)
            if page != PAGE_CONTACT_ENTRY:
                raise AndroidControlError(f"Contact page lost after input, observed {page}")

            lease.reviewed(token)
            with lease.action(token, "tap_continue"):
                navigation = tap_continue(driver)
            result["steps"].append("continue_submitted_once")
            result["next_page_kind"] = navigation["to_page"]

            time.sleep(2.0)
            source, page, token = snapshot(driver)
            result["observed_page"] = page
            stamp = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())
            page_file = runtime / f"register-step-a-{stamp}.xml"
            page_file.write_text(source, encoding="utf-8")
            result["page_xml"] = page_file.name
            result["page_token_tail"] = token[-12:]
            result["status"] = "stepped_forward"
    finally:
        if driver is not None:
            driver.quit()

    out = runtime / "register-step-a.json"
    out.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False, indent=2))


def _mask(email):
    local, _, domain = email.partition("@")
    head = local[:2] if len(local) > 2 else local[:1]
    return f"{head}***@{domain}"


if __name__ == "__main__":
    main()

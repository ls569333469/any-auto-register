"""在主界面消息框输入一段文字，报告发送控件位置（不点发送）。

只用于验证"账号是否真能对话"的第一步；不发送时不会产生任何消息。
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
from platforms.muse.android_control import AndroidNodeLease, AndroidControlError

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
    return source, hashlib.sha256(source.encode()).hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runtime", type=Path, required=True)
    parser.add_argument("--serial", default="127.0.0.1:16384")
    parser.add_argument("--text", default="你好")
    args = parser.parse_args()

    from appium import webdriver
    from appium.options.android import UiAutomator2Options
    from appium.webdriver.common.appiumby import AppiumBy
    import xml.etree.ElementTree as ET

    runtime = args.runtime
    adb = runtime / "sdk/platform-tools/adb.exe"
    boot = subprocess.run([str(adb), "-s", args.serial, "shell", "cat",
                           "/proc/sys/kernel/random/boot_id"],
                          capture_output=True, check=True, timeout=10)
    node_key = str(uuid.UUID(boot.stdout.decode().strip()))
    caps = dict(CAPS, **{"appium:udid": args.serial})

    result = {"scope": "chat_input_only", "sent": False}
    driver = None
    try:
        with AndroidNodeLease(runtime / "node-state", node_key, "muse-android-chat") as lease:
            driver = webdriver.Remote("http://127.0.0.1:14723",
                                      options=UiAutomator2Options().load_capabilities(caps))
            source, token = snapshot(driver)
            lease.reviewed(token)
            with lease.action(token, "focus_message_input"):
                boxes = driver.find_elements(AppiumBy.ID, "hatch-message-input")
                if len(boxes) != 1:
                    raise AndroidControlError("Message input is absent or ambiguous")
                boxes[0].click()
                time.sleep(0.8)
                boxes[0].send_keys(args.text)
                time.sleep(1.2)
            after_source, _ = snapshot(driver)
            root = ET.fromstring(after_source)
            candidates = []
            for n in root.iter():
                if n.get("clickable") != "true":
                    continue
                b = n.get("bounds") or ""
                try:
                    x1 = int(b.split(",")[0].lstrip("["))
                except ValueError:
                    continue
                if x1 >= 1700:
                    candidates.append({"cd": (n.get("content-desc") or "").strip()[:30],
                                       "rid": n.get("resource-id") or "",
                                       "b": b})
            result.update(send_candidates=candidates,
                          input_len=len(args.text),
                          status="typed")
    finally:
        if driver is not None:
            driver.quit()

    (runtime / "chat-input-result.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()

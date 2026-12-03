"""Appium actions for verified Muse pages.

Scope: navigation between already-observed pages, single-field input with readback,
and clearing. No submit, no OTP request, no app launch, no data clearing, no account
removal. Callers must hold an AndroidNodeLease and pass the page token they reviewed.

This module imports Appium lazily so the rest of the platform package stays importable
without the isolated automation environment.
"""
import time

from .android_control import (
    AndroidControlError, BIRTHDAY_UNSET_DESC, CONTACT_INPUT_ID, CONTINUE_BUTTON_ID,
    OTP_INPUT_CLASS, PAGE_ACCOUNT_CHOOSER, PAGE_CONTACT_ENTRY, PAGE_OTP_ENTRY,
    PAGE_PROFILE_ENTRY, REMEMBER_DEVICE_ID, check_readback, detect_page,
    inspect_account_chooser,
)

NAVIGATION_TIMEOUT_SECONDS = 20.0
READBACK_TIMEOUT_SECONDS = 4.0
POLL_SECONDS = 0.4


def _appium_by():
    from appium.webdriver.common.appiumby import AppiumBy
    return AppiumBy


def _await_readback(box, expected, field, timeout=None, interval=None):
    """Poll the field until the observed value matches; Compose updates asynchronously."""
    limit = READBACK_TIMEOUT_SECONDS if timeout is None else timeout
    step = POLL_SECONDS if interval is None else interval
    deadline = time.monotonic() + limit
    while True:
        observed = box.get_attribute("text")
        if ("" if observed is None else str(observed)) == expected:
            return check_readback(observed, expected, field)
        if time.monotonic() >= deadline:
            check_readback(observed, expected, field)
        time.sleep(step)


def _unique_element(driver, by, value, label, require_enabled=True):
    elements = driver.find_elements(by, value)
    if len(elements) != 1:
        raise AndroidControlError(f"{label} is absent or ambiguous")
    element = elements[0]
    if not element.is_displayed():
        raise AndroidControlError(f"{label} is not displayed")
    if require_enabled and not element.is_enabled():
        raise AndroidControlError(f"{label} is not usable")
    return element


def observe(driver):
    """Classify the current page; never returns page text for unknown pages."""
    return detect_page(driver.page_source, driver.current_package)


def wait_for_page(driver, wanted, timeout=None, poll=None):
    """Block until the observed page equals wanted; return (source, page)."""
    limit = NAVIGATION_TIMEOUT_SECONDS if timeout is None else timeout
    interval = POLL_SECONDS if poll is None else poll
    deadline = time.monotonic() + limit
    while True:
        try:
            source = driver.page_source
            page = detect_page(source, driver.current_package)
        except AndroidControlError:
            source, page = None, None  # Muse left the foreground during transition
        if page == wanted:
            return source, page
        if time.monotonic() >= deadline:
            raise AndroidControlError(
                f"Expected page {wanted}, observed {page or 'Muse not foreground'}")
        time.sleep(interval)


def wait_for_page_change(driver, current, timeout=None, poll=None):
    """Block until the observed page differs from `current`; return (source, page)."""
    limit = NAVIGATION_TIMEOUT_SECONDS if timeout is None else timeout
    interval = POLL_SECONDS if poll is None else poll
    deadline = time.monotonic() + limit
    while True:
        source = driver.page_source
        page = detect_page(source, driver.current_package)
        if page != current:
            return source, page
        if time.monotonic() >= deadline:
            raise AndroidControlError(f"Page did not leave {current} within {limit}s")
        time.sleep(interval)


def tap_continue(driver, timeout=None):
    """Business submit: press continue once. Callers must hold a fresh action permit."""
    by = _appium_by()
    element = _unique_element(driver, by.ID, CONTINUE_BUTTON_ID, "Continue button")
    element.click()
    source, page = wait_for_page_change(driver, PAGE_CONTACT_ENTRY, timeout=timeout)
    return {"from_page": PAGE_CONTACT_ENTRY, "to_page": page,
            "page_token": _token(source)}


def input_otp(driver, code, page_token, timeout=None):
    """Type the one-time code once and read it back. Never presses confirm."""
    by = _appium_by()
    wait_for_page(driver, PAGE_OTP_ENTRY, timeout=timeout)
    boxes = driver.find_elements(by.CLASS_NAME, OTP_INPUT_CLASS)
    if len(boxes) != 1:
        raise AndroidControlError("OTP input is absent or ambiguous")
    box = boxes[0]
    # UiAutomator2 serialises an absent attribute as the literal string "null".
    rid = box.get_attribute("resource-id")
    if isinstance(rid, str) and rid.strip() and rid.strip().lower() != "null":
        raise AndroidControlError("OTP input carries an unexpected resource id")
    if not box.is_displayed() or not box.is_enabled():
        raise AndroidControlError("OTP input is not usable")
    box.send_keys(code)
    _await_readback(box, code, "OTP input")
    button = _unique_element(driver, by.ID, CONTINUE_BUTTON_ID, "Confirm button",
                             require_enabled=False)
    return {"page": PAGE_OTP_ENTRY, "readback": "matched",
            "confirm_enabled": bool(button.is_enabled()), "page_token": page_token}


def tap_confirm(driver, timeout=None, observe=None):
    """Business submit on the OTP page: press confirm once.

    The app auto-submits once six digits are present, so the page can advance before
    this function presses anything. Observe for a short window first, then fall back
    to an explicit tap only when the button is actually enabled.
    """
    by = _appium_by()
    window = 8.0 if observe is None else observe
    source = driver.page_source
    page = detect_page(source, driver.current_package)
    if page != PAGE_OTP_ENTRY:
        return {"from_page": PAGE_OTP_ENTRY, "to_page": page,
                "already_advanced": True, "page_token": _token(source)}
    try:
        source, page = wait_for_page_change(driver, PAGE_OTP_ENTRY, timeout=window,
                                            poll=0.5)
        return {"from_page": PAGE_OTP_ENTRY, "to_page": page,
                "auto_advanced": True, "page_token": _token(source)}
    except AndroidControlError:
        pass
    element = _unique_element(driver, by.ID, CONTINUE_BUTTON_ID, "Confirm button",
                             require_enabled=False)
    if not element.is_enabled():
        raise AndroidControlError("Confirm button is disabled and the page did not advance")
    element.click()
    source, page = wait_for_page_change(driver, PAGE_OTP_ENTRY, timeout=timeout)
    return {"from_page": PAGE_OTP_ENTRY, "to_page": page, "page_token": _token(source)}


def remember_device_state(driver):
    by = _appium_by()
    elements = driver.find_elements(by.ID, REMEMBER_DEVICE_ID)
    if len(elements) != 1:
        return {"present": False}
    element = elements[0]
    return {"present": True, "checked": element.get_attribute("checked") == "true",
            "enabled": element.is_enabled()}


def input_profile_names(driver, first, last, page_token=None, timeout=None):
    """Fill the two name fields. Both share the contact resource id, so order by x."""
    by = _appium_by()
    wait_for_page(driver, PAGE_PROFILE_ENTRY, timeout=timeout)
    boxes = driver.find_elements(by.ID, CONTACT_INPUT_ID)
    if len(boxes) != 2:
        raise AndroidControlError("Expected exactly two profile name inputs")
    boxes.sort(key=lambda element: element.rect["x"])
    first_box, last_box = boxes[0], boxes[1]
    if not all(b.is_displayed() and b.is_enabled() for b in (first_box, last_box)):
        raise AndroidControlError("Profile name input is not usable")
    first_box.send_keys(first)
    _await_readback(first_box, first, "First name")
    last_box.send_keys(last)
    _await_readback(last_box, last, "Last name")
    button = _unique_element(driver, by.ID, CONTINUE_BUTTON_ID, "Confirm button",
                             require_enabled=False)
    return {"page": PAGE_PROFILE_ENTRY, "readback": "matched",
            "confirm_enabled": bool(button.is_enabled()), "page_token": page_token}


def open_birthday_picker(driver, timeout=None):
    """Tap the 'birthdate not set' control once; returns the resulting page source."""
    by = _appium_by()
    elements = driver.find_elements(by.XPATH, f"//*[@content-desc='{BIRTHDAY_UNSET_DESC}']")
    if len(elements) != 1:
        raise AndroidControlError("Birthdate control is absent or ambiguous")
    element = elements[0]
    if not element.is_displayed() or not element.is_enabled():
        raise AndroidControlError("Birthdate control is not usable")
    element.click()
    time.sleep(1.0)
    return driver.page_source


BIRTHDAY_WHEEL_CLASS = "android.widget.SeekBar"


def wheel_step(delta, wheel_height=1080):
    """Map a required change into a drag length in pixels for the date wheels.

    Measured on a 2160x3840 device (wheel height 1080 px): 200 px moves one index,
    400-500 px moves two, anything under ~150 px is treated as a tap and ignored.
    Scaling by wheel height keeps the same feel on other screen sizes.
    """
    steps = min(2, max(1, int(abs(delta))))
    unit = max(60, int(0.185 * wheel_height))
    return -unit * steps if delta > 0 else unit * steps


def _wheel(driver, desc):
    by = _appium_by()
    for element in driver.find_elements(by.CLASS_NAME, BIRTHDAY_WHEEL_CLASS):
        if (element.get_attribute("content-desc") or "").strip() == desc:
            return element
    raise AndroidControlError(f"Birthday wheel '{desc}' is absent")


def _wheel_value(driver, desc):
    raw = _wheel(driver, desc).get_attribute("text")
    try:
        return float(raw)
    except (TypeError, ValueError):
        raise AndroidControlError(f"Birthday wheel '{desc}' has no numeric value") from None


def _drag_wheel(driver, desc, pixels, speed=400):
    element = _wheel(driver, desc)
    rect = element.rect
    center_x = rect["x"] + rect["width"] // 2
    center_y = rect["y"] + rect["height"] // 2
    driver.execute_script("mobile: dragGesture", {
        "startX": center_x, "startY": center_y,
        "endX": center_x, "endY": center_y + pixels, "speed": speed})


def set_birthday(driver, year, month, day, max_steps=80):
    """Drive the three date wheels to the requested 0-based index values."""
    targets = {"年": year, "月": month, "日": day}
    for desc, target in targets.items():
        wheel_height = _wheel(driver, desc).rect.get("height", 1080)
        stuck = 0
        for _ in range(max_steps):
            current = _wheel_value(driver, desc)
            delta = target - current
            if abs(delta) < 0.5:
                break
            _drag_wheel(driver, desc, wheel_step(delta, wheel_height))
            time.sleep(0.6)
            after = _wheel_value(driver, desc)
            if after == current:
                stuck += 1
                if stuck >= 2:
                    # A longer drag always registers; the next loop corrects overshoot.
                    firm = int(0.46 * wheel_height)
                    _drag_wheel(driver, desc, -firm if delta > 0 else firm, 600)
                    time.sleep(0.7)
                    stuck = 0
        else:
            raise AndroidControlError(f"Birthday wheel '{desc}' did not reach the target")
    return {desc: _wheel_value(driver, desc) for desc in targets}


def tap_birthday_done(driver):
    """Confirm the picker. The label node is not clickable; the parent is."""
    by = _appium_by()
    elements = driver.find_elements(by.XPATH, "//*[@text='完成']/..")
    if len(elements) != 1:
        raise AndroidControlError("Birthday picker done control is absent or ambiguous")
    element = elements[0]
    if not element.is_enabled():
        raise AndroidControlError("Birthday picker done control is disabled")
    element.click()
    time.sleep(1.0)
    return {"clicked": True}


def tap_use_other_account(driver, timeout=None):
    """Tap the verified 'use another account' control once and wait for the contact page."""
    by = _appium_by()
    source = driver.page_source
    package = driver.current_package
    chooser = inspect_account_chooser(source, package)
    target = _unique_element(driver, by.XPATH,
                             chooser["use_other_account"]["xpath"],
                             "Use-other-account control")
    target.click()
    source, page = wait_for_page(driver, PAGE_CONTACT_ENTRY, timeout=timeout)
    return {"from_page": chooser["page"], "to_page": page,
            "page_token": _token(source)}


def input_contact(driver, value, page_token, timeout=None):
    """Type the contact value once, then read it back. Never taps continue."""
    by = _appium_by()
    source, page = wait_for_page(driver, PAGE_CONTACT_ENTRY, timeout=timeout)
    if page != PAGE_CONTACT_ENTRY or not value:
        raise AndroidControlError("Contact input requires a non-empty value on the contact page")
    box = _unique_element(driver, by.ID, CONTACT_INPUT_ID, "Contact input")
    box.send_keys(value)
    _await_readback(box, value, "Contact input")
    button = _unique_element(driver, by.ID, CONTINUE_BUTTON_ID, "Continue button",
                             require_enabled=False)
    return {"page": PAGE_CONTACT_ENTRY,
            "input_readback": "matched",
            "continue_enabled": bool(button.is_enabled()),
            "page_token": page_token}


def clear_contact(driver, timeout=None):
    """Clear the contact field and verify it reads back empty."""
    by = _appium_by()
    wait_for_page(driver, PAGE_CONTACT_ENTRY, timeout=timeout)
    box = _unique_element(driver, by.ID, CONTACT_INPUT_ID, "Contact input")
    box.clear()
    _await_readback(box, "", "Contact input")
    return {"page": PAGE_CONTACT_ENTRY, "cleared": True}


def _token(source):
    import hashlib
    if source is None:
        raise AndroidControlError("Page source is unavailable after navigation")
    return hashlib.sha256(source.encode()).hexdigest()

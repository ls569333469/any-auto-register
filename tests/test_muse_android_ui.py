"""Unit checks for Muse page recognition, lease actions and UI readback helpers.

These use synthetic page trees and a fake driver: no Appium, no device, no network.
"""
import json

import pytest

from platforms.muse import android_ui
from platforms.muse.android_control import (
    AndroidControlError, AndroidNodeLease, check_readback, detect_page,
    inspect_account_chooser, PAGE_ACCOUNT_CHOOSER, PAGE_CONTACT_ENTRY, PAGE_UNKNOWN,
)

PKG = "com.facebook.aura"


def chooser_page(*accounts, label="使用其他账户"):
    cards = "".join(
        f'<node package="{PKG}" resource-id="lobster-native-auth-meta-account-{i}"'
        f' class="android.view.View" clickable="true" enabled="true" displayed="true"'
        f' bounds="[96,{1467 + i * 900}][2064,{2253 + i * 900}]"/>'
        for i in range(len(accounts))
    )
    names = "".join(
        f'<node package="{PKG}" class="android.widget.TextView" text="{name}"/>'
        for name in accounts
    )
    return f'''<hierarchy>
<node package="{PKG}" class="android.widget.TextView" text="选择 Meta 账户登录"/>
{cards}{names}
<node package="{PKG}" class="android.view.View" clickable="true" enabled="true" displayed="true"
 bounds="[770,3408][1391,3696]">
  <node package="{PKG}" class="android.widget.TextView" text="{label}"/>
</node>
</hierarchy>'''


def contact_page(input_text="", enabled="false", rid="AuraTextInput", extra=""):
    return f'''<hierarchy>
<node package="{PKG}" class="android.widget.TextView" text="欢迎加入Muse"/>
<node package="{PKG}" class="android.widget.TextView" text="手机号或邮箱"/>
<node package="{PKG}" resource-id="{rid}" class="android.widget.EditText"
 text="{input_text}" displayed="true" enabled="true"/>
<node package="{PKG}" resource-id="primary_button" displayed="true" enabled="{enabled}"/>
{extra}
</hierarchy>'''


def test_detect_page_separates_chooser_contact_and_unknown():
    assert detect_page(chooser_page("liu", "zhao"), PKG) == PAGE_ACCOUNT_CHOOSER
    assert detect_page(contact_page(), PKG) == PAGE_CONTACT_ENTRY
    # The placeholder label disappears once the field holds text; the page must
    # still be recognized from the title and control ids alone.
    assert detect_page(contact_page(input_text="someone@example.invalid", enabled="true"),
                       PKG) == PAGE_CONTACT_ENTRY
    assert detect_page(f'<hierarchy><node package="{PKG}" text="设置"/></hierarchy>',
                       PKG) == PAGE_UNKNOWN
    with pytest.raises(AndroidControlError):
        detect_page(contact_page(), "other.package")


def test_account_chooser_summary_hides_account_names():
    result = inspect_account_chooser(chooser_page("private-name-a", "private-name-b"), PKG)
    blob = json.dumps(result)
    assert result["account_card_count"] == 2
    assert "private-name" not in blob
    assert "xpath" in result["use_other_account"]


def test_account_chooser_requires_unique_use_other_account_control():
    with pytest.raises(AndroidControlError):
        inspect_account_chooser(chooser_page("a", label="其他文本"), PKG)
    duplicate = chooser_page("a").replace(
        "</hierarchy>",
        f'<node package="{PKG}" class="android.view.View" clickable="true" enabled="true">'
        f'<node package="{PKG}" class="android.widget.TextView" text="使用其他账户"/></node>'
        "</hierarchy>")
    with pytest.raises(AndroidControlError):
        inspect_account_chooser(duplicate, PKG)


def test_chooser_without_contact_labels_is_not_a_contact_page():
    assert detect_page(chooser_page("a").replace("使用其他账户", "退出"), PKG) == PAGE_UNKNOWN


def test_readback_helper_rejects_mismatch():
    assert check_readback("abc", "abc", "field") == "abc"
    assert check_readback(None, "", "field") == ""
    with pytest.raises(AndroidControlError):
        check_readback("abc", "abd", "field")


def test_action_permit_requires_fresh_review_after_each_action(tmp_path):
    with AndroidNodeLease(tmp_path, "node", "task") as lease:
        lease.reviewed("page1")
        with lease.action("page1", "scroll"):
            pass
        assert json.loads(lease.state_path.read_text())["mode"] == "needs_review"
        with pytest.raises(AndroidControlError):
            with lease.action("page1", "scroll"):
                pass
        lease.reviewed("page2")
        with pytest.raises(AndroidControlError):
            with lease.action("page1", "stale"):
                pass
        with lease.action("page2", "scroll"):
            pass


def test_failed_action_forces_review_and_keeps_action_name(tmp_path):
    with AndroidNodeLease(tmp_path, "node", "task") as lease:
        lease.reviewed("page1")
        with pytest.raises(RuntimeError):
            with lease.action("page1", "tap"):
                raise RuntimeError("driver died")
        state = json.loads(lease.state_path.read_text())
        assert state["mode"] == "needs_review"
        assert state["page_token"] is None
        assert state["last_action"] == "tap"


class FakeElement:
    def __init__(self, text="", enabled=True, displayed=True, x=0):
        self.text = text
        self.enabled = enabled
        self.displayed = displayed
        self.clicks = 0
        self.rect = {"x": x, "y": 0, "width": 900, "height": 300}

    def click(self):
        self.clicks += 1

    def is_displayed(self):
        return self.displayed

    def is_enabled(self):
        return self.enabled

    def get_attribute(self, name):
        return self.text if name == "text" else None

    def send_keys(self, value):
        self.text += value

    def clear(self):
        self.text = ""


def otp_page(code="", enabled="false", with_input=True):
    box = (f'<node package="{PKG}" class="android.widget.EditText" text="{code}"'
           ' displayed="true" enabled="true" bounds="[96,2023][2064,2331]"/>'
           if with_input else "")
    return f'''<hierarchy>
<node package="{PKG}" class="android.widget.TextView" text="输入验证码来注册"/>
<node package="{PKG}" class="android.widget.TextView" text="如需验证账户，请输入我们发送到 a***@example.com 的 6 位数验证码。"/>
{box}
<node package="{PKG}" resource-id="lobster-native-auth-remember-device"
 clickable="true" displayed="true" enabled="true"/>
<node package="{PKG}" resource-id="primary_button" displayed="true" enabled="{enabled}"/>
</hierarchy>'''


class FakeBy:
    XPATH = "xpath"
    ID = "id"
    CLASS_NAME = "class name"


class FakeDriver:
    def __init__(self, pages, elements, hold=1):
        self._pages = list(pages)
        self._elements = elements
        self._hold = hold
        self._reads = 0
        self.package = PKG

    @property
    def page_source(self):
        if self._reads < self._hold:
            self._reads += 1
            return self._pages[0]
        return self._pages[-1]

    @property
    def current_package(self):
        return self.package

    def find_elements(self, by, value):
        return self._elements.get((by, value), [])


@pytest.fixture
def fake_appium(monkeypatch):
    monkeypatch.setattr(android_ui, "_appium_by", lambda: FakeBy)


def test_tap_use_other_account_waits_for_contact_page(fake_appium):
    button = FakeElement()
    driver = FakeDriver([chooser_page("a", "b"), contact_page()],
                        {(FakeBy.XPATH,
                          "//*[@clickable='true'][.//android.widget.TextView[@text='使用其他账户']]",
                          ): [button]})
    result = android_ui.tap_use_other_account(driver)
    assert button.clicks == 1
    assert result["to_page"] == PAGE_CONTACT_ENTRY
    assert len(result["page_token"]) == 64


def test_tap_refuses_ambiguous_use_other_account(fake_appium):
    driver = FakeDriver([chooser_page("a", "b"), contact_page()],
                        {(FakeBy.XPATH,
                          "//*[@clickable='true'][.//android.widget.TextView[@text='使用其他账户']]",
                          ): [FakeElement(), FakeElement()]})
    with pytest.raises(AndroidControlError):
        android_ui.tap_use_other_account(driver)


def test_navigation_timeout_reports_observed_page(fake_appium):
    driver = FakeDriver([chooser_page("a", "b")],
                        {(FakeBy.XPATH,
                          "//*[@clickable='true'][.//android.widget.TextView[@text='使用其他账户']]",
                          ): [FakeElement()]})
    with pytest.raises(AndroidControlError) as error:
        android_ui.tap_use_other_account(driver, timeout=0.05)
    assert "account_chooser" in str(error.value)


def test_input_contact_reads_back_and_reports_continue_state(fake_appium):
    box = FakeElement()
    button = FakeElement(enabled=False)
    driver = FakeDriver([contact_page()],
                        {(FakeBy.ID, "AuraTextInput"): [box],
                         (FakeBy.ID, "primary_button"): [button]})
    result = android_ui.input_contact(driver, "probe@example.invalid", "token")
    assert box.text == "probe@example.invalid"
    assert result["input_readback"] == "matched"
    assert result["continue_enabled"] is False
    assert "probe@example.invalid" not in json.dumps(result)
    assert button.clicks == 0


def test_input_contact_rejects_missing_or_duplicate_field(fake_appium):
    driver = FakeDriver([contact_page()], {(FakeBy.ID, "AuraTextInput"): []})
    with pytest.raises(AndroidControlError):
        android_ui.input_contact(driver, "x@example.invalid", "token")
    duplicate = FakeDriver([contact_page()],
                           {(FakeBy.ID, "AuraTextInput"): [FakeElement(), FakeElement()]})
    with pytest.raises(AndroidControlError):
        android_ui.input_contact(duplicate, "x@example.invalid", "token")


class DelayedElement(FakeElement):
    """Returns queued values first, then its settled text: async Compose updates."""

    def __init__(self, text="", values=None):
        super().__init__(text)
        self.values = list(values or [])
        self.reads = 0

    def get_attribute(self, name):
        if name != "text":
            return None
        if self.reads < len(self.values):
            value = self.values[self.reads]
            self.reads += 1
            return value
        return self.text


def test_readback_polling_tolerates_async_field_updates(fake_appium):
    box = DelayedElement(text="target", values=["", "tar"])
    assert android_ui._await_readback(box, "target", "field", timeout=0.5) == "target"


def test_readback_polling_times_out_on_persistent_mismatch(fake_appium):
    box = FakeElement(text="wrong")
    with pytest.raises(AndroidControlError):
        android_ui._await_readback(box, "target", "field", timeout=0.05, interval=0.01)


def test_clear_contact_verifies_empty_readback(fake_appium):
    box = FakeElement(text="probe@example.invalid")
    driver = FakeDriver([contact_page()], {(FakeBy.ID, "AuraTextInput"): [box]})
    result = android_ui.clear_contact(driver)
    assert box.text == ""
    assert result["cleared"] is True


def test_detect_otp_page_requires_title_unnamed_input_and_button():
    assert detect_page(otp_page(), PKG) == "otp_entry"
    assert detect_page(otp_page(code="123456", enabled="true"), PKG) == "otp_entry"
    # A named input means this is the contact page, not the OTP page.
    assert detect_page(otp_page(with_input=False), PKG) == "unknown"
    assert detect_page(contact_page(), PKG) == "contact_entry"


def test_input_otp_reads_back_without_confirming(fake_appium):
    box = FakeElement()
    button = FakeElement(enabled=False)
    driver = FakeDriver([otp_page()],
                        {(FakeBy.CLASS_NAME, "android.widget.EditText"): [box],
                         (FakeBy.ID, "primary_button"): [button]})
    result = android_ui.input_otp(driver, "123456", "token")
    assert box.text == "123456"
    assert result["readback"] == "matched"
    assert result["confirm_enabled"] is False
    assert button.clicks == 0
    assert "123456" not in json.dumps(result)


def test_input_otp_refuses_duplicate_or_named_field(fake_appium):
    driver = FakeDriver([otp_page()],
                        {(FakeBy.CLASS_NAME, "android.widget.EditText"): [FakeElement(), FakeElement()]})
    with pytest.raises(AndroidControlError):
        android_ui.input_otp(driver, "123456", "token")

    class NamedBox(FakeElement):
        def get_attribute(self, name):
            return "AuraTextInput" if name == "resource-id" else super().get_attribute(name)

    named = FakeDriver([otp_page()],
                       {(FakeBy.CLASS_NAME, "android.widget.EditText"): [NamedBox()]})
    with pytest.raises(AndroidControlError):
        android_ui.input_otp(named, "123456", "token")


def test_tap_confirm_moves_off_the_otp_page(fake_appium):
    button = FakeElement()
    # Reads 1-2 still show the OTP page (the observe window expires), the read after
    # the click shows the next page.
    driver = FakeDriver([otp_page(), contact_page()],
                        {(FakeBy.ID, "primary_button"): [button]}, hold=2)
    result = android_ui.tap_confirm(driver, timeout=1.0, observe=0.0)
    assert button.clicks == 1
    assert result["to_page"] == "contact_entry"


def test_tap_confirm_reports_auto_advance_without_clicking(fake_appium):
    button = FakeElement()
    driver = FakeDriver([otp_page(), contact_page()],
                        {(FakeBy.ID, "primary_button"): [button]}, hold=1)
    result = android_ui.tap_confirm(driver, observe=0.05)
    assert result.get("auto_advanced") is True
    assert button.clicks == 0


def test_tap_confirm_refuses_when_button_stays_disabled(fake_appium):
    button = FakeElement(enabled=False)
    driver = FakeDriver([otp_page()],
                        {(FakeBy.ID, "primary_button"): [button]}, hold=50)
    with pytest.raises(AndroidControlError):
        android_ui.tap_confirm(driver, observe=0.05)
    assert button.clicks == 0


def test_remember_device_state_reports_without_toggling(fake_appium):
    toggle = FakeElement()
    driver = FakeDriver([otp_page()],
                        {(FakeBy.ID, "lobster-native-auth-remember-device"): [toggle]})
    state = android_ui.remember_device_state(driver)
    assert state["present"] is True
    assert toggle.clicks == 0


def profile_page():
    return f'''<hierarchy>
<node package="{PKG}" class="android.widget.TextView" text="完成账户创建"/>
<node package="{PKG}" class="android.widget.TextView" text="此信息不会公开显示。为什么需要提供我的出生日期？"/>
<node package="{PKG}" class="android.widget.TextView" text="姓名"/>
<node package="{PKG}" resource-id="AuraTextInput" class="android.widget.EditText"
 text="" displayed="true" enabled="true" bounds="[96,1919][1044,2258]"/>
<node package="{PKG}" resource-id="AuraTextInput" class="android.widget.EditText"
 text="" displayed="true" enabled="true" bounds="[1116,1919][2064,2258]"/>
<node package="{PKG}" class="android.widget.Button" content-desc="出生日期，未设置"
 clickable="true" displayed="true" enabled="true" bounds="[96,2378][2064,2865]"/>
<node package="{PKG}" resource-id="primary_button" displayed="true" enabled="false"/>
</hierarchy>'''


def test_detect_profile_page_requires_title_and_two_name_inputs():
    assert detect_page(profile_page(), PKG) == "profile_entry"
    single = profile_page().replace(
        '<node package="com.facebook.aura" resource-id="AuraTextInput" class="android.widget.EditText"\n'
        ' text="" displayed="true" enabled="true" bounds="[1116,1919][2064,2258]"/>', "")
    assert detect_page(single, PKG) == "unknown"


def test_profile_name_fields_order_left_to_right():
    from platforms.muse.android_control import profile_name_fields
    fields = profile_name_fields(profile_page(), PKG)
    assert fields[0]["bounds"] == "[96,1919][1044,2258]"
    assert fields[1]["bounds"] == "[1116,1919][2064,2258]"


def test_input_profile_names_orders_by_x_not_by_element_order(fake_appium):
    left = FakeElement(x=96)
    right = FakeElement(x=1116)
    button = FakeElement(enabled=False)
    # Deliberately hand them over in reverse order.
    driver = FakeDriver([profile_page()],
                        {(FakeBy.ID, "AuraTextInput"): [right, left],
                         (FakeBy.ID, "primary_button"): [button]})
    result = android_ui.input_profile_names(driver, "Alex", "Turner", "token")
    assert left.text == "Alex"
    assert right.text == "Turner"
    assert result["readback"] == "matched"
    assert button.clicks == 0


def test_input_profile_names_refuses_wrong_input_count(fake_appium):
    driver = FakeDriver([profile_page()],
                        {(FakeBy.ID, "AuraTextInput"): [FakeElement()]})
    with pytest.raises(AndroidControlError):
        android_ui.input_profile_names(driver, "A", "B", "token")


def test_open_birthday_picker_taps_once(fake_appium):
    control = FakeElement()
    driver = FakeDriver([profile_page()],
                        {(FakeBy.XPATH, "//*[@content-desc='出生日期，未设置']"): [control]})
    android_ui.open_birthday_picker(driver)
    assert control.clicks == 1


def test_open_birthday_picker_refuses_ambiguous_control(fake_appium):
    driver = FakeDriver([profile_page()],
                        {(FakeBy.XPATH, "//*[@content-desc='出生日期，未设置']"):
                         [FakeElement(), FakeElement()]})
    with pytest.raises(AndroidControlError):
        android_ui.open_birthday_picker(driver)


def age_gate_page():
    return f'''<hierarchy>
<node package="{PKG}" class="android.widget.TextView" text="验证你的年龄"/>
<node package="{PKG}" class="android.widget.TextView" text="选择一种安全的方式来验证你的年龄。"/>
<node package="{PKG}" class="android.widget.TextView" text="详细了解"/>
<node package="{PKG}" class="android.widget.TextView" text="使用信用卡"/>
<node package="{PKG}" class="android.widget.TextView" text="添加 Facebook 个人主页"/>
<node package="{PKG}" class="android.widget.TextView" text="添加 Instagram 主页"/>
</hierarchy>'''


def onboarding_page():
    return f'''<hierarchy>
<node package="{PKG}" class="android.widget.TextView" text="开始使用 Muse"/>
<node package="{PKG}" class="android.widget.TextView" text="你的个人 AI 智能体"/>
<node package="{PKG}" resource-id="primary_button" displayed="true" enabled="true"/>
</hierarchy>'''


def test_detect_age_gate_and_onboarding_pages():
    assert detect_page(age_gate_page(), PKG) == "age_gate"
    assert detect_page(onboarding_page(), PKG) == "onboarding_welcome"
    # Same title without the credit-card option is not the gate.
    assert detect_page(age_gate_page().replace("使用信用卡", "了解更多"),
                       PKG) == "unknown"
    # The onboarding page must not be mistaken for the contact page.
    assert detect_page(onboarding_page(), PKG) != "contact_entry"

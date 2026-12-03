import json
import subprocess
import sys
import threading

import pytest

from platforms.muse.android_control import (
    AndroidControlError, AndroidNodeLease, inspect_email_page,
)


def test_device_aliases_cannot_open_second_process_with_same_canonical_key(tmp_path):
    with AndroidNodeLease(tmp_path, "physical-node", "task-a"):
        code = """
import sys
from platforms.muse.android_control import AndroidNodeLease, AndroidControlError
try:
    with AndroidNodeLease(sys.argv[1], 'physical-node', 'task-b'): pass
except AndroidControlError:
    sys.exit(23)
"""
        result = subprocess.run([sys.executable, "-c", code, str(tmp_path)],
                                capture_output=True, timeout=10)
        assert result.returncode == 23, result.stderr.decode(errors="replace")
    with AndroidNodeLease(tmp_path, "physical-node", "task-b"):
        pass


def test_restart_manual_mode_stale_page_and_failure_require_review(tmp_path):
    with AndroidNodeLease(tmp_path, "node", "task") as lease:
        with pytest.raises(AndroidControlError):
            with lease.inspection("old"): pass
        lease.reviewed("page1")
        lease.manual_takeover()
        with pytest.raises(AndroidControlError):
            lease.reviewed("page2")
        lease.reviewed("page2", explicit=True)
        with pytest.raises(AndroidControlError):
            with lease.inspection("page1"): pass
        with pytest.raises(RuntimeError):
            with lease.inspection("page2"):
                raise RuntimeError("disconnected")
        with pytest.raises(AndroidControlError):
            with lease.inspection("page2"): pass
    with AndroidNodeLease(tmp_path, "node", "task") as lease:
        assert json.loads(lease.state_path.read_text())["mode"] == "needs_review"


def test_process_crash_releases_os_lock_but_not_permission_to_inspect(tmp_path):
    code = """
import os, sys
from platforms.muse.android_control import AndroidNodeLease
lease = AndroidNodeLease(sys.argv[1], 'node', 'task')
lease.__enter__()
lease.reviewed('old-page')
os._exit(24)
"""
    result = subprocess.run([sys.executable, "-c", code, str(tmp_path)],
                            capture_output=True, timeout=10)
    assert result.returncode == 24, result.stderr.decode(errors="replace")
    with AndroidNodeLease(tmp_path, "node", "task") as lease:
        with pytest.raises(AndroidControlError):
            with lease.inspection("old-page"): pass


def test_manual_takeover_waits_for_inflight_inspection(tmp_path):
    entered, release, requested, done = (threading.Event() for _ in range(4))
    with AndroidNodeLease(tmp_path, "node", "task") as lease:
        lease.reviewed("page")

        def inspect():
            with lease.inspection("page"):
                entered.set()
                assert release.wait(3)

        def take_over():
            requested.set()
            lease.manual_takeover()
            done.set()

        worker = threading.Thread(target=inspect)
        controller = threading.Thread(target=take_over)
        worker.start()
        assert entered.wait(3)
        controller.start()
        assert requested.wait(3)
        try:
            assert not done.wait(0.05)
        finally:
            release.set()
            worker.join(3)
            controller.join(3)
        assert done.is_set()
        with pytest.raises(AndroidControlError):
            with lease.inspection("page"): pass


def page(extra="", label="手机号或邮箱"):
    return f'''<hierarchy>
<node package="com.facebook.aura" text="欢迎加入Muse"/>
<node package="com.facebook.aura" text="{label}"/>
<node package="com.facebook.aura" resource-id="AuraTextInput"
 class="android.widget.EditText" text="private@example.com" displayed="true" enabled="true"/>
<node package="com.facebook.aura" resource-id="primary_button" displayed="true" enabled="false"/>
{extra}</hierarchy>'''


def test_page_guard_requires_labels_package_unique_controls_and_hides_contact():
    result = inspect_email_page(page(), "com.facebook.aura")
    assert result["controls"]["continue_button"]["enabled"] is False
    assert "private@example.com" not in json.dumps(result)
    with pytest.raises(AndroidControlError):
        inspect_email_page(page(), "other.package")
    with pytest.raises(AndroidControlError):
        inspect_email_page(page(label="验证码"), "com.facebook.aura")
    with pytest.raises(AndroidControlError):
        inspect_email_page(page('<node package="com.facebook.aura" resource-id="AuraTextInput"/>'),
                           "com.facebook.aura")

"""Exclusive local Android inspection lease; no Appium dependency or business actions.

All clients of one physical Android instance must share a canonical node_key and
state directory. This lock does not stop a person clicking the emulator window.
"""
import hashlib
import json
import os
import threading
from contextlib import contextmanager
from pathlib import Path
from uuid import uuid4


class AndroidControlError(RuntimeError):
    pass


class AndroidNodeLease:
    def __init__(self, state_dir, node_key, task_ref):
        if not node_key or not task_ref:
            raise ValueError("node_key and task_ref are required")
        self.directory = Path(state_dir)
        self.key = hashlib.sha256(node_key.encode()).hexdigest()
        self.task_ref = task_ref
        self.lock_path = self.directory / (self.key + ".lock")
        self.state_path = self.directory / (self.key + ".json")
        self._file = None
        self._mutex = threading.RLock()
        self._active = False
        self._state = {}

    def _save(self, **fields):
        updated = {**self._state, **fields}
        temporary = self.state_path.with_suffix("." + uuid4().hex + ".tmp")
        try:
            with temporary.open("x", encoding="utf-8") as output:
                json.dump(updated, output, ensure_ascii=False)
                output.flush()
                os.fsync(output.fileno())
            os.replace(temporary, self.state_path)
        finally:
            temporary.unlink(missing_ok=True)
        self._state = updated

    def __enter__(self):
        if self._file is not None:
            raise AndroidControlError("Android node lease is already held")
        self.directory.mkdir(parents=True, exist_ok=True)
        self._file = self.lock_path.open("a+b")
        try:
            if os.name == "nt":
                import msvcrt
                if self.lock_path.stat().st_size == 0:
                    self._file.write(b"0")
                    self._file.flush()
                self._file.seek(0)
                msvcrt.locking(self._file.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(self._file.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            self._file.close()
            self._file = None
            raise AndroidControlError("Android node is already reserved") from None
        try:
            if self.state_path.exists():
                self._state = json.loads(self.state_path.read_text(encoding="utf-8"))
                if not isinstance(self._state, dict):
                    raise AndroidControlError("Invalid Android node state")
            # A new process never inherits permission to act from persisted state.
            self._save(mode="needs_review", task_ref=self.task_ref,
                       lease_ref=uuid4().hex, pid=os.getpid(), page_token=None)
        except Exception:
            self._unlock()
            raise
        return self

    def _unlock(self):
        if self._file is None:
            return
        if os.name == "nt":
            import msvcrt
            self._file.seek(0)
            msvcrt.locking(self._file.fileno(), msvcrt.LK_UNLCK, 1)
        else:
            import fcntl
            fcntl.flock(self._file.fileno(), fcntl.LOCK_UN)
        self._file.close()
        self._file = None

    def __exit__(self, *exc):
        with self._mutex:
            try:
                self._save(mode="needs_review", page_token=None)
            finally:
                self._unlock()

    def _held(self):
        if self._file is None:
            raise AndroidControlError("Android node lease is not held")

    def reviewed(self, page_token, *, explicit=False):
        """Called only after a fresh page read; resume from manual mode is explicit."""
        with self._mutex:
            self._held()
            if self._active:
                raise AndroidControlError("Inspection still in flight")
            if self._state.get("mode") == "manual" and not explicit:
                raise AndroidControlError("Manual takeover requires explicit resume")
            if not page_token:
                raise AndroidControlError("Fresh page token is required")
            self._save(mode="inspection_ready", page_token=page_token)

    def manual_takeover(self):
        # Wait for the current bounded operation to finish before yielding control.
        with self._mutex:
            self._held()
            if self._active:
                raise AndroidControlError("Inspection still in flight")
            self._save(mode="manual", page_token=None)

    @contextmanager
    def action(self, page_token, action_name):
        """Permit exactly one declared UI action on a freshly reviewed page.

        A successful action always returns the node to needs_review so the next
        action must re-read the page instead of reusing stale controls.
        """
        with self._mutex:
            self._held()
            if self._active:
                raise AndroidControlError("Action still in flight")
            if self._state.get("mode") != "inspection_ready":
                raise AndroidControlError("Android node needs review or is in manual mode")
            if not page_token or page_token != self._state.get("page_token"):
                raise AndroidControlError("Page observation is stale")
            if not action_name:
                raise AndroidControlError("Action name is required")
            self._active = True
            try:
                yield
            except BaseException:
                self._save(mode="needs_review", page_token=None, last_action=action_name)
                raise
            finally:
                self._active = False
            self._save(mode="needs_review", page_token=None, last_action=action_name)

    @contextmanager
    def inspection(self, page_token):
        """Serialize read-only inspections; this is not a business-action permit."""
        with self._mutex:
            self._held()
            if self._active or self._state.get("mode") != "inspection_ready":
                raise AndroidControlError("Android node needs review or is in manual mode")
            if not page_token or page_token != self._state.get("page_token"):
                raise AndroidControlError("Page observation is stale")
            self._active = True
            try:
                yield
            except BaseException:
                self._save(mode="needs_review", page_token=None)
                raise
            finally:
                self._active = False


PAGE_ACCOUNT_CHOOSER = "account_chooser"
PAGE_CONTACT_ENTRY = "contact_entry"
PAGE_OTP_ENTRY = "otp_entry"
PAGE_PROFILE_ENTRY = "profile_entry"
PAGE_AGE_GATE = "age_gate"
PAGE_ONBOARDING = "onboarding_welcome"
PAGE_UNKNOWN = "unknown"

MUSE_PACKAGE = "com.facebook.aura"
ACCOUNT_RID_PREFIX = "lobster-native-auth-meta-account-"
CONTACT_PAGE_TITLE = "欢迎加入Muse"
CONTACT_INPUT_ID = "AuraTextInput"
CONTINUE_BUTTON_ID = "primary_button"
CONTACT_PAGE_LABELS = {CONTACT_PAGE_TITLE, "手机号或邮箱"}
OTP_PAGE_TITLE = "输入验证码来注册"
OTP_INPUT_CLASS = "android.widget.EditText"
REMEMBER_DEVICE_ID = "lobster-native-auth-remember-device"
PROFILE_PAGE_TITLE = "完成账户创建"
BIRTHDAY_UNSET_DESC = "出生日期，未设置"
BIRTHDAY_DESC_PREFIX = "出生日期"
AGE_GATE_TITLE = "验证你的年龄"
AGE_GATE_CREDIT_CARD = "使用信用卡"
ONBOARDING_TITLE = "开始使用 Muse"
USE_OTHER_ACCOUNT_TEXT = "使用其他账户"
USE_OTHER_ACCOUNT_XPATH = (
    "//*[@clickable='true'][.//android.widget.TextView[@text='"
    + USE_OTHER_ACCOUNT_TEXT + "']]"
)


def parse_page_nodes(source, foreground_package):
    """Structured nodes of the foreground package only; no parent identity leaks."""
    import xml.etree.ElementTree as ET
    if foreground_package != MUSE_PACKAGE:
        raise AndroidControlError("Muse is not foreground")
    root = ET.fromstring(source)
    nodes = []
    for n in root.iter():
        if n.get("package") != foreground_package:
            continue
        nodes.append({
            "class": n.get("class") or "",
            "resource_id": n.get("resource-id") or "",
            "text": (n.get("text") or "").strip(),
            "clickable": n.get("clickable") == "true",
            "enabled": n.get("enabled") == "true",
            "displayed": n.get("displayed") == "true",
            "bounds": n.get("bounds") or "",
        })
    return root, nodes


def detect_page(source, foreground_package):
    """Classify the currently observed page by structural evidence only.

    The contact page is identified by its stable title and control ids. The
    placeholder label "手机号或邮箱" disappears once the field holds text, so
    it must never be the sole discriminator.
    """
    root, nodes = parse_page_nodes(source, foreground_package)
    labels = {n["text"] for n in nodes if n["text"]}
    rids = {n["resource_id"] for n in nodes}
    cards = [n for n in nodes if n["resource_id"].startswith(ACCOUNT_RID_PREFIX)]
    if (CONTACT_PAGE_TITLE in labels and CONTACT_INPUT_ID in rids
            and CONTINUE_BUTTON_ID in rids):
        return PAGE_CONTACT_ENTRY
    if (OTP_PAGE_TITLE in labels and CONTINUE_BUTTON_ID in rids
            and any(n["class"] == OTP_INPUT_CLASS and not n["resource_id"]
                    for n in nodes)):
        return PAGE_OTP_ENTRY
    if (PROFILE_PAGE_TITLE in labels and CONTINUE_BUTTON_ID in rids
            and sum(1 for n in nodes if n["resource_id"] == CONTACT_INPUT_ID) >= 2):
        return PAGE_PROFILE_ENTRY
    if AGE_GATE_TITLE in labels and AGE_GATE_CREDIT_CARD in labels:
        return PAGE_AGE_GATE
    if ONBOARDING_TITLE in labels and CONTINUE_BUTTON_ID in rids:
        return PAGE_ONBOARDING
    if use_other_account_control(root) is not None and cards:
        return PAGE_ACCOUNT_CHOOSER
    return PAGE_UNKNOWN


def use_other_account_control(root, foreground_package=MUSE_PACKAGE):
    """Nearest clickable ancestor of the exact label, verified unique in this tree."""
    parents = {id(child): parent for parent in root.iter() for child in parent}
    labels = [n for n in root.iter()
              if (n.get("text") or "").strip() == USE_OTHER_ACCOUNT_TEXT
              and n.get("package") == foreground_package]
    if not labels:
        return None
    if len(labels) != 1:
        raise AndroidControlError("Use-other-account label is ambiguous")
    node = labels[0]
    while node is not None:
        if node.get("clickable") == "true":
            candidates = [n for n in root.iter()
                          if n.get("clickable") == "true"
                          and any((c.get("text") or "").strip() == USE_OTHER_ACCOUNT_TEXT
                                  for c in n.iter())]
            if len(candidates) != 1:
                raise AndroidControlError("Use-other-account location is ambiguous")
            if node.get("displayed") != "true" or node.get("enabled") != "true":
                raise AndroidControlError("Use-other-account control is not usable")
            return node
        node = parents.get(id(node))
    return None


def inspect_account_chooser(source, foreground_package):
    """Account chooser summary. Account display names never leave this module."""
    root, nodes = parse_page_nodes(source, foreground_package)
    if detect_page(source, foreground_package) != PAGE_ACCOUNT_CHOOSER:
        raise AndroidControlError("Account chooser page is not visible")
    control = use_other_account_control(root, foreground_package)
    if control is None:
        raise AndroidControlError("Use-other-account control is absent")
    cards = [n for n in nodes
             if n["resource_id"].startswith(ACCOUNT_RID_PREFIX) and n["clickable"]]
    return {"page": PAGE_ACCOUNT_CHOOSER,
            "account_card_count": len(cards),
            "account_card_indexes": [n["resource_id"][len(ACCOUNT_RID_PREFIX):]
                                     for n in cards],
            "use_other_account": {"strategy": "xpath",
                                  "xpath": USE_OTHER_ACCOUNT_XPATH,
                                  "bounds": control.get("bounds")},
            "page_token": hashlib.sha256(source.encode()).hexdigest()}


def check_readback(actual, expected, field):
    """Compare an observed field value against the intended one; values stay local."""
    observed = "" if actual is None else str(actual)
    if observed != expected:
        raise AndroidControlError(f"{field} readback does not match the intended value")
    return observed


def parse_bounds(value):
    """Parse a UiAutomator bounds string '[x1,y1][x2,y2]'; None when malformed."""
    import re
    match = re.fullmatch(r"\[(-?\d+),(-?\d+)\]\[(-?\d+),(-?\d+)\]", (value or "").strip())
    if not match:
        return None
    return tuple(int(group) for group in match.groups())


def clickable_ancestor(root, foreground_package, *, text=None, content_desc=None):
    """Nearest clickable ancestor of one uniquely labelled node."""
    if not text and not content_desc:
        raise AndroidControlError("A label is required")
    parents = {id(child): parent for parent in root.iter() for child in parent}
    matches = [n for n in root.iter()
               if n.get("package") == foreground_package
               and ((text and (n.get("text") or "").strip() == text)
                    or (content_desc and (n.get("content-desc") or "").strip() == content_desc))]
    if not matches:
        return None
    if len(matches) != 1:
        raise AndroidControlError("Label is ambiguous")
    node = matches[0]
    while node is not None:
        if node.get("clickable") == "true":
            return node
        node = parents.get(id(node))
    return None


def profile_name_fields(source, foreground_package):
    """The two name inputs share one resource id, so order them left to right."""
    root, nodes = parse_page_nodes(source, foreground_package)
    boxes = [n for n in nodes if n["resource_id"] == CONTACT_INPUT_ID]
    if len(boxes) != 2:
        raise AndroidControlError("Expected exactly two profile name inputs")
    boxes.sort(key=lambda n: (parse_bounds(n["bounds"]) or (0, 0, 0, 0))[0])
    return boxes


def birthday_control(source, foreground_package):
    """The birthdate button; its label lives in content-desc and changes once set."""
    root, _nodes = parse_page_nodes(source, foreground_package)
    parents = {id(child): parent for parent in root.iter() for child in parent}
    matches = [n for n in root.iter()
               if n.get("package") == foreground_package
               and (n.get("content-desc") or "").strip().startswith(BIRTHDAY_DESC_PREFIX)]
    if not matches:
        raise AndroidControlError("Birthdate control is absent")
    if len(matches) != 1:
        raise AndroidControlError("Birthdate control is ambiguous")
    node = matches[0]
    control = node
    while control is not None and control.get("clickable") != "true":
        control = parents.get(id(control))
    if control is None:
        raise AndroidControlError("Birthdate control has no clickable ancestor")
    return {"bounds": control.get("bounds"),
            "class": control.get("class"),
            "content_desc": (node.get("content-desc") or "").strip()}


def inspect_email_page(source, foreground_package):
    """Recognize the observed Chinese contact page without returning input values."""
    import xml.etree.ElementTree as ET
    if foreground_package != "com.facebook.aura":
        raise AndroidControlError("Muse is not foreground")
    root = ET.fromstring(source)
    nodes = [n for n in root.iter() if n.get("package") == foreground_package]
    labels = {n.get("text") for n in nodes}
    if not {"欢迎加入Muse", "手机号或邮箱"} <= labels:
        raise AndroidControlError("Expected contact entry page is not visible")
    controls = {}
    for name, resource_id in (("contact_input", "AuraTextInput"),
                              ("continue_button", "primary_button")):
        matches = [n for n in nodes if n.get("resource-id") == resource_id]
        if len(matches) != 1:
            raise AndroidControlError("Contact page control is absent or ambiguous")
        node = matches[0]
        if node.get("displayed") != "true":
            raise AndroidControlError("Contact page control is not displayed")
        if name == "contact_input" and (node.get("class") != "android.widget.EditText"
                                        or node.get("enabled") != "true"):
            raise AndroidControlError("Contact input is not usable")
        controls[name] = {"resource_id": resource_id,
                          "enabled": node.get("enabled") == "true"}
    return {"page": "contact_entry", "controls": controls,
            "page_token": hashlib.sha256(source.encode()).hexdigest()}

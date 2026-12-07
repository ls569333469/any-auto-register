"""Explicit handoff for login; maintenance never sends an unsolicited OTP."""


def request_relogin(attempt_id: str) -> dict:
    return {"step": "relogin", "ok": False, "http": None, "need_manual": True,
            "attempt_id": attempt_id, "error": "interactive_login_required",
            "note": "请在官方客户端完成重新登录；本操作不发验证码或重放注册"}

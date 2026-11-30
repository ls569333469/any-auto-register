"""Muse 真实注册插件。"""

from __future__ import annotations

from core.base_platform import Account, BasePlatform
from core.registry import register


@register
class MusePlatform(BasePlatform):
    name = "muse"
    display_name = "Muse"
    version = "0.2.0"
    supported_executors = ["headed", "headless"]
    # 候补只证明已加入候补，本阶段没有已证实的有效性探测。
    # 不能改成恒 True；调用方遇到不支持时应保持原状态，不得写 invalid。
    supports_validity_check = False

    def __init__(self, config=None, mailbox=None):
        super().__init__(config)
        self.mailbox = mailbox

    def register(self, email=None, password=None) -> Account:
        from .registration_engine import MuseRegistrationEngine

        return MuseRegistrationEngine(self).run(email=email)

    def check_valid(self, account: Account) -> bool:
        # 未实现探测。调用方必须先看 supports_validity_check，不得把 False 当成已确认无效。
        return False

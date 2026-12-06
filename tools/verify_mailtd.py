"""按真实调用方式验证 mail.td：create_mailbox(provider=mailtd, extra=合并配置)。"""
import sys
from pathlib import Path

PROJECT = Path(r"D:/Axiangmu/Snow Auto Register")
sys.path.insert(0, str(PROJECT))

from core.base_mailbox import create_mailbox  # noqa: E402
from core.config_store import config_store  # noqa: E402


def main() -> int:
    cfg = dict(config_store.get_all())
    provider = cfg.get("mail_provider") or ""
    print(f"mail_provider = {provider}")
    print(f"mailtd_domain = {cfg.get('mailtd_domain') or '(空=自动，优先 pro)'}\n")
    if provider != "mailtd":
        print(f"!! provider 不是 mailtd（是 {provider}）")
        return 1

    mailbox = create_mailbox(provider=provider, extra=cfg)
    print(f"mailbox 类型: {type(mailbox).__name__}")
    if type(mailbox).__name__ != "MailTdMailbox":
        print("!! 不是 MailTdMailbox")
        return 1

    account = mailbox.get_email()
    domain = account.email.split("@")[-1]
    print("建箱成功:")
    print(f"  邮箱      : {account.email}")
    print(f"  域名      : {domain}")
    print(f"  account_id: {account.account_id}")
    pro = domain == "dbker.com"
    print(f"  是否 pro  : {'是 ✅' if pro else '否（普通域名）'}")

    # 查收件箱确认 API 可读
    try:
        ids = mailbox.get_registration_message_ids(account)
        print(f"  收件箱可读: 是（当前 {len(ids)} 封）")
    except Exception as exc:  # noqa: BLE001
        print(f"  收件箱检查: {type(exc).__name__}: {str(exc)[:80]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

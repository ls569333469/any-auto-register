"""从二代公共邮箱来源领取 / 生成一个可用邮箱，供 Android 模式人工流程使用。

两种来源：
  --provider yyds    YYDS Mail / MaliAPI 临时邮箱（读全局设置的 maliapi_* 配置，生成新地址）
  --provider outlook 微软邮箱池（取一个 available 并标记 in_use）

与 Android 执行分离：本脚本用项目依赖运行，只负责领取和记录基线消息 ID，
不接触设备、不发验证码请求。
"""
import argparse
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runtime", type=Path, required=True)
    parser.add_argument("--provider", default="", help="yyds | outlook；空则读配置 mail_provider")
    args = parser.parse_args()

    from core.config_store import config_store
    from core.base_mailbox import OutlookMailbox, create_mailbox
    from core.db import init_db

    init_db()
    provider = (args.provider or config_store.get("mail_provider") or "maliapi").strip().lower()
    if provider in {"yyds", "maliapi"}:
        provider = "maliapi"
        extra = config_store.get_all()
        mailbox = create_mailbox(provider, extra)
        source = "yyds_maliapi"
    elif provider in {"outlook", "microsoft_oauth", "pool"}:
        mailbox = OutlookMailbox()
        source = "outlook_pool"
    else:
        raise SystemExit(f"不支持的邮箱来源: {provider}")

    account = mailbox.get_email()
    email = account.email
    extra_info = dict(getattr(account, "extra", None) or {})
    record = {
        "email": email,
        "email_masked": _mask(email),
        "domain": email.split("@")[-1],
        "provider": source,
        "account_id": str(getattr(account, "account_id", "") or ""),
        "account_type": extra_info.get("account_type", ""),
        "mailbox_extra": {k: v for k, v in extra_info.items() if isinstance(v, str)},
        "claimed_at_utc": time.strftime("%Y%m%dT%H%M%SZ", time.gmtime()),
        "baseline_ids": [],
        "baseline_error": None,
    }
    try:
        record["baseline_ids"] = sorted(str(i) for i in mailbox.get_current_ids(account))
    except Exception as exc:  # 基线失败不影响领取事实，后续按无基线处理
        record["baseline_error"] = type(exc).__name__

    args.runtime.mkdir(parents=True, exist_ok=True)
    (args.runtime / "mailbox-claim.json").write_text(
        json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({k: v for k, v in record.items()
                      if k not in {"email", "baseline_ids", "account_id"}},
                     ensure_ascii=False, indent=2))


def _mask(email):
    local, _, domain = email.partition("@")
    head = local[:2] if len(local) > 2 else local[:1]
    return f"{head}***@{domain}"


if __name__ == "__main__":
    main()


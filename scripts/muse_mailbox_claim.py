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
    elif provider in {"outlook", "microsoft", "microsoft_oauth", "pool"}:
        mailbox = OutlookMailbox()
        source = "outlook_pool"
    elif provider == "microsoft_reader":
        mailbox = create_mailbox(provider, config_store.get_all())
        source = "microsoft_reader"
    else:
        raise SystemExit(f"不支持的邮箱来源: {provider}")

    if (args.runtime / "mailbox-claim.json").exists():
        raise SystemExit("已有邮箱领取记录，请先核对本轮结果，未覆盖或重复领取")
    account = mailbox.get_email()
    email = account.email
    extra_info = dict(getattr(account, "extra", None) or {})
    record = {
        "email": email,
        "email_masked": _mask(email),
        "domain": email.split("@")[-1],
        "provider": source,
        "account_id": str(getattr(account, "account_id", "") or "") if source != "yyds_maliapi" else "",
        "account_type": extra_info.get("account_type", ""),
        "claim_id": extra_info.get("claim_id", ""),
        "config_revision": extra_info.get("config_revision", ""),
        "claimed_at_utc": time.strftime("%Y%m%dT%H%M%SZ", time.gmtime()),
        "baseline_ids": [],
        "baseline_error": None,
    }
    record["baseline_started_at"] = time.time()
    try:
        record["baseline_ids"] = sorted(str(i) for i in mailbox.get_registration_message_ids(account))
        if source == "microsoft_reader":
            record.update(mailbox.export_baseline(account))
    except Exception:
        # 严格基线失败时不保存可继续发码的 claim。
        raise SystemExit("邮箱基线建立失败，未生成可继续发码的领取记录") from None

    args.runtime.mkdir(parents=True, exist_ok=True)
    (args.runtime / "mailbox-claim.json").write_text(
        json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({k: v for k, v in record.items()
                      if k not in {"email", "baseline_ids", "account_id", "claim_id"}},
                     ensure_ascii=False, indent=2))


def _mask(email):
    local, _, domain = email.partition("@")
    head = local[:2] if len(local) > 2 else local[:1]
    return f"{head}***@{domain}"


if __name__ == "__main__":
    main()


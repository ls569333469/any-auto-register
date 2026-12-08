"""从二代公共邮箱来源取本次注册的验证码，基线消息 ID 来自 mailbox-claim.json。

支持 YYDS/MaliAPI 临时邮箱与微软邮箱池。只读邮件；不重发验证码、不重试提交。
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
    parser.add_argument("--timeout", type=int, default=180)
    parser.add_argument("--keyword", default="")
    args = parser.parse_args()

    from core.config_store import config_store
    from core.base_mailbox import MailboxAccount, OutlookMailbox, create_mailbox

    claim = json.loads((args.runtime / "mailbox-claim.json").read_text(encoding="utf-8"))
    email = claim["email"]
    provider = (claim.get("provider") or "").strip()
    if claim.get("baseline_error") or not isinstance(claim.get("baseline_ids"), list) or not claim.get("baseline_started_at"):
        raise SystemExit("邮箱领取记录没有有效基线，拒绝按空基线继续")
    baseline = set(claim["baseline_ids"])

    if provider == "yyds_maliapi":
        mailbox = create_mailbox("maliapi", config_store.get_all())
        account = MailboxAccount(email=email, extra={"provider": "maliapi"})
    elif provider in {"outlook_pool", "microsoft_reader"}:
        from core.microsoft_mailbox_pool import restore
        row = restore(claim.get("account_id"), claim.get("claim_id"))
        if row["email"].lower() != email.lower():
            raise SystemExit("领取邮箱与当前池记录不一致")
        if provider == "microsoft_reader":
            mailbox = create_mailbox(provider, config_store.get_all())
            if mailbox.config.revision != claim.get("config_revision"):
                raise SystemExit("Reader 配置版本已变化，未恢复旧流程")
            account = mailbox.restore_account(row["id"], row["claim_id"])
            mailbox.import_baseline(account, claim["baseline_ids"], claim["baseline_started_at"])
        else:
            mailbox = OutlookMailbox()
            account = MailboxAccount(row["email"], str(row["id"]), {**row, "provider": "microsoft"})
    else:
        raise SystemExit("不支持的邮箱服务，未回落至 Outlook")

    started = time.time()
    code = None
    error = None
    try:
        code = mailbox.wait_for_code(account, keyword=args.keyword,
                                     timeout=args.timeout, before_ids=baseline)
    except Exception as exc:
        error = f"{type(exc).__name__}: {exc}"
    elapsed = round(time.time() - started, 1)

    record = {
        "email_masked": claim.get("email_masked"),
        "provider": provider,
        "code_received": bool(code),
        "code_length": len(code) if code else 0,
        "elapsed_seconds": elapsed,
        "baseline_count": len(baseline),
        "error": error,
        "fetched_at_utc": time.strftime("%Y%m%dT%H%M%SZ", time.gmtime()),
    }
    if code:
        (args.runtime / "otp-code.txt").write_text(code, encoding="utf-8")
    (args.runtime / "otp-fetch.json").write_text(
        json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(record, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()


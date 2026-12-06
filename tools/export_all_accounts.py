"""完整导出所有 Muse 账号数据（含全部字段、凭据、设备、状态、时间线）。

输出：
  outputs/accounts-full-<时间戳>.json   完整结构化数据（含嵌套）
  outputs/accounts-full-<时间戳>.csv    一行一号，便于表格查看
  outputs/accounts-credentials-<时间戳>.txt  凭据清单（邮箱/密码/token）
"""
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

PROJECT = Path(r"D:/Axiangmu/Snow Auto Register")
sys.path.insert(0, str(PROJECT))

from sqlmodel import Session, select  # noqa: E402

from core.db import MuseAttempt, engine  # noqa: E402
from platforms.muse import app_storage  # noqa: E402

OUT = PROJECT / "outputs"
STAMP = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")


def flatten(record: dict, prefix: str = "") -> dict:
    out = {}
    for key, value in record.items():
        name = f"{prefix}{key}"
        if isinstance(value, dict):
            out.update(flatten(value, f"{name}."))
        elif isinstance(value, list):
            out[name] = json.dumps(value, ensure_ascii=False)
        else:
            out[name] = value
    return out


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    with Session(engine) as session:
        rows = session.exec(select(MuseAttempt)).all()
    rows.sort(key=lambda r: r.created_at or datetime.min.replace(tzinfo=timezone.utc))

    print(f"共 {len(rows)} 个账号")

    full, creds, flat_rows = [], [], []
    for row in rows:
        public = json.loads(row.public_json or "{}")
        credentials = app_storage.recoverable_credentials(row) or {}
        snapshot = public.get("activation_snapshot") or {}

        item = {
            "id": row.id,
            "email": row.email,
            "task_id": row.task_id,
            "created_at": row.created_at.isoformat() if row.created_at else None,
            "stage": row.stage,
            "completion_submitted": row.completion_submitted,
            # 关键状态（便于筛选）
            "result_code": public.get("result_code"),
            "ccv_status": snapshot.get("ccv_status"),
            "waitlist_status": snapshot.get("waitlist_status"),
            "has_cleared_acquisition": snapshot.get("has_cleared_acquisition"),
            "has_provisioned_vm": snapshot.get("has_provisioned_vm"),
            "device_id": public.get("device_id"),
            "region": public.get("send_otp_region"),
            # 全量原始数据
            "credentials": credentials,
            "public": public,
        }
        full.append(item)

        creds.append({
            "email": row.email,
            "password": credentials.get("password"),
            "abra_access_token": credentials.get("abra_access_token"),
            "refresh_token": credentials.get("refresh_token"),
            "cookie": credentials.get("cookie"),
            "created_at": item["created_at"],
            "result_code": item["result_code"],
            "vm": item["has_provisioned_vm"],
        })

        flat = {
            "email": row.email,
            "created_at": item["created_at"],
            "result_code": item["result_code"],
            "ccv_status": item["ccv_status"],
            "waitlist_status": item["waitlist_status"],
            "cleared": item["has_cleared_acquisition"],
            "vm": item["has_provisioned_vm"],
            "device_id": item["device_id"],
            "region": item["region"],
            "stage": item["stage"],
        }
        flat.update({f"p.{k}": v for k, v in flatten(public).items()})
        flat_rows.append(flat)

    json_path = OUT / f"accounts-full-{STAMP}.json"
    json_path.write_text(json.dumps(full, ensure_ascii=False, indent=2), encoding="utf-8")

    cred_path = OUT / f"accounts-credentials-{STAMP}.txt"
    with cred_path.open("w", encoding="utf-8") as handle:
        handle.write(f"# Muse 账号凭据导出 {STAMP}（共 {len(creds)} 个）\n")
        handle.write("# 格式：邮箱 | 密码 | 状态 | VM | abra_token\n\n")
        for item in creds:
            handle.write(
                f"{item['email']} | {item['password'] or '-'} | "
                f"{item['result_code'] or '-'} | {item['vm']} | "
                f"{item['abra_access_token'] or '-'}\n")

    csv_path = OUT / f"accounts-full-{STAMP}.csv"
    if flat_rows:
        import csv

        keys = []
        for row in flat_rows:
            for key in row:
                if key not in keys:
                    keys.append(key)
        with csv_path.open("w", newline="", encoding="utf-8-sig") as handle:
            writer = csv.DictWriter(handle, fieldnames=keys)
            writer.writeheader()
            writer.writerows(flat_rows)

    # 统计
    from collections import Counter
    codes = Counter(str(item["result_code"]) for item in full)
    usable = sum(1 for item in full if item["has_provisioned_vm"] is True)
    print(f"\n已导出：")
    print(f"  {json_path.name}  （完整数据）")
    print(f"  {cred_path.name}  （凭据清单）")
    print(f"  {csv_path.name}  （表格，{len(keys)} 列）")
    print(f"\n结果码分布：")
    for code, n in codes.most_common():
        print(f"  {code:38} {n} 个")
    print(f"\n可用（vm=True）：{usable} 个")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

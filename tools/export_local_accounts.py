"""导出本地批次账号明细（含速率、时间、姓名、年龄、各类 ID、状态）。

输出：
  outputs/muse-local-accounts-<时间>.csv
  outputs/muse-local-accounts-<时间>.xlsx
"""
from __future__ import annotations

import csv
import glob
import json
import sys
from datetime import datetime
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT))

import requests  # noqa: E402
from openpyxl import Workbook  # noqa: E402
from openpyxl.styles import Font, PatternFill  # noqa: E402

API = "http://127.0.0.1:8000"
NO_PROXY = {"http": None, "https": None}
OUT_DIR = PROJECT / "outputs"

FIELDS = [
    "批次", "序号", "提交时间", "距上一单(秒)", "任务ID", "任务状态",
    "邮箱", "姓名", "年龄", "性别来源", "device_id",
    "abra_user_id", "account_id", "frl_account_id",
    "年龄核验", "核验方式", "条款接受", "候补", "hatch", "vm",
    "激活是否成功", "激活步数", "备注",
]


def task_meta(task_id: str) -> dict:
    try:
        info = requests.get(f"{API}/api/tasks/{task_id}", timeout=25, proxies=NO_PROXY).json()
    except Exception:  # noqa: BLE001
        return {}
    attempts = (info.get("meta") or {}).get("muse_attempts") or []
    if not attempts:
        return {}
    a = attempts[0]
    activation = a.get("activation") or {}
    return {
        "abra_user_id": a.get("abra_user_id") or "",
        "account_id": a.get("account_id") or "",
        "frl_account_id": a.get("frl_account_id") or "",
        "activation_accepted": activation.get("accepted"),
        "activation_steps": len(activation.get("steps") or []),
        "profile_source": (a.get("profile_validation") or {}).get("source") or "",
    }


def main() -> int:
    rows = []
    for path in sorted(glob.glob(str(OUT_DIR / "muse-batch-*.csv"))):
        batch = Path(path).stem.replace("muse-batch-", "")
        with open(path, encoding="utf-8") as handle:
            for row in csv.DictReader(handle):
                rows.append((int(batch), row))
    rows.sort(key=lambda item: item[1]["time"])

    previous = None
    enriched = []
    for batch, row in rows:
        try:
            stamp = datetime.strptime(row["time"], "%Y-%m-%d %H:%M:%S")
        except ValueError:
            stamp = None
        delta = int((stamp - previous).total_seconds()) if (stamp and previous) else ""
        previous = stamp or previous
        meta = task_meta(row["task_id"]) if row.get("task_id") else {}
        enriched.append({
            "批次": batch,
            "序号": row.get("seq"),
            "提交时间": row.get("time"),
            "距上一单(秒)": delta,
            "任务ID": row.get("task_id"),
            "任务状态": row.get("task_status"),
            "邮箱": row.get("email"),
            "姓名": row.get("name"),
            "年龄": row.get("age_years"),
            "性别来源": meta.get("profile_source", ""),
            "device_id": row.get("device_id"),
            "abra_user_id": meta.get("abra_user_id", ""),
            "account_id": meta.get("account_id", ""),
            "frl_account_id": meta.get("frl_account_id", ""),
            "年龄核验": row.get("age_state"),
            "核验方式": row.get("age_methods"),
            "条款接受": row.get("tos_accepted"),
            "候补": row.get("waitlist"),
            "hatch": row.get("hatch"),
            "vm": row.get("vm"),
            "激活是否成功": meta.get("activation_accepted"),
            "激活步数": meta.get("activation_steps"),
            "备注": row.get("note"),
        })

    stamp = datetime.now().strftime("%Y%m%d-%H%M")
    csv_path = OUT_DIR / f"muse-local-accounts-{stamp}.csv"
    xlsx_path = OUT_DIR / f"muse-local-accounts-{stamp}.xlsx"

    with csv_path.open("w", newline="", encoding="utf-8-sig") as handle:
        writer = csv.DictWriter(handle, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows(enriched)

    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "本地账号明细"
    sheet.append(FIELDS)
    for cell in sheet[1]:
        cell.font = Font(bold=True)
        cell.fill = PatternFill("solid", fgColor="DDEBF7")
    for item in enriched:
        sheet.append([item.get(field) for field in FIELDS])
    sheet.freeze_panes = "A2"
    for column, width in zip("ABCDEFGHIJKLMNOPQRSTUVW",
                             [6, 6, 19, 12, 22, 10, 34, 10, 7, 10, 38, 20, 12, 20,
                              12, 12, 10, 10, 8, 8, 12, 10, 26]):
        sheet.column_dimensions[column].width = width
    workbook.save(xlsx_path)

    total = len(enriched)
    clean = sum(1 for r in enriched if r["年龄核验"] == "NOT_REQUIRED")
    gated = sum(1 for r in enriched if r["年龄核验"] == "REQUIRED")
    print(f"导出 {total} 条 | 干净 {clean} | 命中 {gated}")
    print("CSV :", csv_path)
    print("XLSX:", xlsx_path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

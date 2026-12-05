"""修正版：从库里加载邮箱→分组，一次性映射，再跑三组对比。"""
from __future__ import annotations

import collections
import glob
import json
from pathlib import Path

PROJECT = Path(r"D:/Axiangmu/Snow Auto Register")
import sys
sys.path.insert(0, str(PROJECT))

from sqlmodel import Session, select  # noqa: E402

from core.db import MuseAttempt, engine  # noqa: E402

NEW_DEVICE = "da5e34a5-2100-4b62-b541-17d187df4027"


def build_map() -> dict[str, str]:
    with Session(engine) as session:
        rows = session.exec(select(MuseAttempt)).all()
    mapping = {}
    for row in rows:
        email = (row.email or "").strip()
        if not email:
            continue
        public = json.loads(row.public_json or "{}")
        snapshot = public.get("activation_snapshot") or {}
        device = str(public.get("device_id") or row.device_id or "").lower()
        is_new = device == NEW_DEVICE
        if snapshot.get("has_provisioned_vm") is True:
            group = "A通过(旧)" if not is_new else "A通过(新)"
        elif str(snapshot.get("waitlist_status") or "").lower() in ("admitted", "activated"):
            group = "A通过(旧)"
        elif snapshot.get("ccv_status") and str(snapshot["ccv_status"]).lower() != "not_required":
            group = "C需核验(新)" if is_new else "C需核验(旧)"
        else:
            group = "B候补(新)" if is_new else "B候补(旧)"
        mapping[email] = group
    return mapping


def parse_har(path: str) -> list[dict]:
    data = json.load(open(path, encoding="utf-8"))
    out = []
    for entry in data["log"]["entries"]:
        url = entry["request"]["url"]
        if "/hatch/" not in url:
            continue
        key = "/hatch/" + url.split("/hatch/", 1)[1].split("?")[0].rstrip("/")
        headers = {h["name"]: h["value"] for h in entry["request"]["headers"]}
        text = (entry["request"].get("postData") or {}).get("text") or ""
        try:
            body = json.loads(text) if text else {}
        except ValueError:
            body = {}
        out.append({"path": key, "headers": headers, "body": body,
                    "status": entry["response"]["status"]})
    return out


def main() -> int:
    mapping = build_map()
    groups: dict[str, list[list[dict]]] = collections.defaultdict(list)
    matched = unmatched = 0
    for path in glob.glob(str(PROJECT / "outputs/har/*.har")):
        name = Path(path).stem
        email = next((e for e in mapping if e in name), None)
        if not email:
            unmatched += 1
            continue
        matched += 1
        groups[mapping[email]].append(parse_har(path))

    print(f"HAR 匹配 {matched}，未匹配 {unmatched}")
    for group, items in sorted(groups.items()):
        print(f"  {group:12} {len(items):3} 份")

    order = [g for g in ("A通过(旧)", "A通过(新)", "B候补(旧)", "B候补(新)", "C需核验(旧)", "C需核验(新)")
             if g in groups]

    paths = set()
    for items in groups.values():
        for har in items:
            for entry in har:
                paths.add(entry["path"])

    print("\n=== 接口覆盖（命中账号数/组内账号数） ===")
    print("接口".ljust(44) + "".join(f"{g:>12}" for g in order))
    for path in sorted(paths):
        row = path.ljust(44)
        for group in order:
            items = groups[group]
            hit = sum(1 for har in items if any(e["path"] == path for e in har))
            row += f"{hit}/{len(items)}".rjust(12)
        print(row)

    print("\n=== 设备身份头（每组首样本） ===")
    keys = ("User-Agent", "X-FB-Device-ID", "X-ANDROID-ID",
            "X-FB-Integrity-Machine-Id", "X-FB-Family-Device-Id", "X-Meta-USDID-Missing")
    for group in order:
        items = groups[group]
        first = next((har[0]["headers"] for har in items if har), {})
        print(f"\n[{group}]")
        for key in keys:
            print(f"  {key:32} = {str(first.get(key, '(无)'))[:70]}")

    print("\n=== 请求体字段差异 ===")
    for path in sorted(paths):
        sets = {}
        for group in order:
            fields = set()
            for har in groups[group]:
                for entry in har:
                    if entry["path"] == path:
                        fields |= set(entry["body"].keys())
            if fields:
                sets[group] = fields
        if len(sets) >= 2:
            union = set().union(*sets.values())
            diff = {g: sorted(union - f) for g, f in sets.items() if union - f}
            if diff:
                print(f"\n{path}")
                for group, missing in diff.items():
                    print(f"   {group} 缺: {missing}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

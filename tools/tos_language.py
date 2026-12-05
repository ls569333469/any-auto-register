"""对比各组 confirm_otp 响应里 TOS 文案的语言（推断服务端认定的地区）。"""
from __future__ import annotations

import collections
import glob
import json
import re
import sys
from pathlib import Path

PROJECT = Path(r"D:/Axiangmu/Snow Auto Register")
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
        tag = "(新)" if device == NEW_DEVICE else "(旧)"
        if snapshot.get("has_provisioned_vm") is True:
            group = "A通过"
        elif str(snapshot.get("ccv_status") or "").lower() not in ("", "not_required"):
            group = "C需核验"
        else:
            group = "B候补"
        mapping[email] = group + tag
    return mapping


def detect(text: str) -> str:
    if not text:
        return "无TOS"
    if re.search(r"[ぁ-んァ-ヶ]", text):
        return "日文"
    if re.search(r"[가-힣]", text):
        return "韩文"
    if re.search(r"[一-龥]", text):
        return "中文"
    return "英文/其它"


def main() -> int:
    mapping = build_map()
    result = collections.defaultdict(collections.Counter)
    for path in glob.glob(str(PROJECT / "outputs/har/*.har")):
        stem = Path(path).stem
        email = next((e for e in mapping if e in stem), None)
        if not email:
            continue
        data = json.load(open(path, encoding="utf-8"))
        for entry in data["log"]["entries"]:
            url = entry["request"]["url"]
            if "confirm_otp" not in url:
                continue
            text = (entry["response"].get("content") or {}).get("text") or ""
            if not text:
                continue
            try:
                body = json.loads(text)
            except ValueError:
                continue
            tos = json.dumps(body.get("tos") or {}, ensure_ascii=False)
            result[mapping[email]][detect(tos)] += 1
            result[mapping[email]]["有attestation_request" if body.get("attestation_request") else "无attestation_request"] += 1

    for group in sorted(result):
        print(f"\n== {group}")
        for key, count in result[group].most_common():
            print(f"   {key:24} {count}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
